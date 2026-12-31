"""Atomic JSON reads and writes.

Every store mutation goes through here. A half-written ``registry.json`` would
orphan every bound project, so writes land in a sibling temporary file and are
promoted with ``os.replace``, which is atomic on POSIX and on Windows.
"""

from __future__ import annotations

import json
import os
import tempfile
import time
from pathlib import Path

from .errors import EnvError


def _is_windows():
    return os.name == "nt"


_READ_ATTEMPTS = 40
_READ_DELAY = 0.025


class SharingRetry:
    """Run a call again while Windows refuses it with ``PermissionError``, as it does while another
    program holds the file. One instance is one budget of ``attempts - 1`` waits, shared by every
    call made through it. On POSIX a ``PermissionError`` is a real denial and raises at once.
    """

    def __init__(self, attempts=_READ_ATTEMPTS):
        self._left = attempts - 1 if _is_windows() else 0

    def __call__(self, call):
        while True:
            try:
                return call()
            except PermissionError:
                if not self._left:
                    raise
                self._left -= 1
                time.sleep(_READ_DELAY)


def _load_with_retry(p):
    """Parse ``p``, retrying a Windows sharing violation (a writer replacing the file as we open it).

    On POSIX a ``PermissionError`` is a real denial and raises at once.
    """
    # On Windows any PermissionError (a real denial, or opening a directory) waits out the retry budget before EnvError.
    def load():
        with p.open("r", encoding="utf-8") as handle:
            return json.load(handle)

    return SharingRetry()(load)


def read_json(path, default=None):
    """Parse ``path``; return ``default`` when it does not exist.

    A malformed file is an environment error, never a reason to overwrite: the
    caller is told which file to fix instead of losing its contents.
    """
    p = Path(path)
    if not p.exists():
        return default
    try:
        return _load_with_retry(p)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise EnvError(
            "{} is not valid JSON ({})".format(p, exc),
            hint="Fix the file by hand. dev-team-agents never rewrites a malformed file.",
        ) from exc
    except OSError as exc:
        raise EnvError("cannot read {}: {}".format(p, exc)) from exc


#: Store files may end up holding credential references (ADR-0010), so they are
#: owner-only. Project files like `project.json` and `.claude/settings.json` are
#: committed and must be readable by anyone who checks the repository out —
#: relying on NamedTemporaryFile's 0600 made every file the CLI wrote 0600,
#: including those two.
STORE_FILE_MODE = 0o600
PROJECT_FILE_MODE = 0o644
STORE_DIR_MODE = 0o700


def mkdir_run_folder(path):
    """An exclusive ``mkdir`` of a run folder, a pre-run check folder or the folder probe of
    ``store access``; ``FileExistsError`` when it exists.

    POSIX: mode 0700, for its owner alone. Windows: no mode, so the folder inherits its parent's
    access list and is as private as that parent, not owner-only. Python 3.12.15 and 3.14.8 turn
    0700 into a protected list naming no user account, and what Codex's sandbox account then creates
    inside is closed to this user. ``paths._mkdir_owner_only`` is another thing: it makes the store's
    own folders, with their parents.
    """
    if _is_windows():
        os.mkdir(str(path))
    else:
        os.mkdir(str(path), STORE_DIR_MODE)


def ensure_dir(path, mode=STORE_DIR_MODE):
    """Create ``path`` and its missing parents, each with ``mode`` when given."""
    target = Path(path)
    missing = []
    current = target
    while not current.exists():
        missing.append(current)
        if current.parent == current:
            break
        current = current.parent
    target.mkdir(parents=True, exist_ok=True)
    if mode is not None:
        for created in missing:
            try:
                os.chmod(str(created), mode)
            except OSError:
                # A directory we could create but not chmod is still usable.
                pass
    return target


_REPLACE_ATTEMPTS = 5
_REPLACE_DELAY = 0.02
_REPLACE_ATTEMPTS_WINDOWS = 40
_REPLACE_DELAY_WINDOWS = 0.025


def _replace_with_retry(src, dst):
    """``os.replace``, retrying a Windows sharing violation (a reader holding the target open)."""
    windows = _is_windows()
    attempts = _REPLACE_ATTEMPTS_WINDOWS if windows else _REPLACE_ATTEMPTS
    delay = _REPLACE_DELAY_WINDOWS if windows else _REPLACE_DELAY
    for attempt in range(attempts):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == attempts - 1:
                raise
            time.sleep(delay)


def write_json_atomic(path, data, mode=STORE_FILE_MODE, dir_mode=STORE_DIR_MODE):
    """Write ``data`` as pretty JSON, atomically, creating parent directories."""
    p = Path(path)
    ensure_dir(p.parent, mode=dir_mode)
    payload = json.dumps(data, indent=2, ensure_ascii=False, sort_keys=True) + "\n"
    handle = tempfile.NamedTemporaryFile(
        "w",
        encoding="utf-8",
        dir=str(p.parent),
        prefix=p.name + ".",
        suffix=".tmp",
        delete=False,
    )
    tmp_name = handle.name
    try:
        with handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        if mode is not None:
            os.chmod(tmp_name, mode)
        _replace_with_retry(tmp_name, str(p))
    except OSError as exc:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise EnvError("cannot write {}: {}".format(p, exc)) from exc
    return p


def write_bytes_atomic(path, payload, mode=STORE_FILE_MODE, dir_mode=STORE_DIR_MODE):
    """Write ``payload`` (bytes) atomically, creating parent directories.

    For a store record that is not JSON, or whose exact bytes matter to the caller
    (a merged file verified by digest afterwards).
    """
    p = Path(path)
    ensure_dir(p.parent, mode=dir_mode)
    handle = tempfile.NamedTemporaryFile(
        "wb", dir=str(p.parent), prefix=p.name + ".", suffix=".tmp", delete=False
    )
    tmp_name = handle.name
    try:
        with handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        if mode is not None:
            os.chmod(tmp_name, mode)
        _replace_with_retry(tmp_name, str(p))
    except OSError as exc:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise EnvError("cannot write {}: {}".format(p, exc)) from exc
    return p
