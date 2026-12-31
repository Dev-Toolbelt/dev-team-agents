"""Store location resolution.

Two stores with different lifetimes (ADR-0007):

* **core** — versioned canonical trees plus the ``current`` pointer. Disposable:
  an uninstall may remove it and ``devteam update`` rebuilds it.
* **data** — preferences, per-project memory, credential references, plus the
  machine-local records that describe *this* machine's binds. Survives uninstall,
  and on Windows lives in the roaming profile so it is covered by profile backup.

``data/`` is split by what the content *says*, not by how it is stored (ADR-0013):
records the user authored or decided are portable and live at the top, while
records this machine observed or built live under ``data/machines/<machine-id>/``.
Nothing here synchronises anything — the split is what makes a future sync, or an
``export`` restored on a second machine, possible at all.

``$DEVTEAM_HOME`` overrides every platform convention and is the seam the test
suite uses, so no test touches a real user directory.
"""

from __future__ import annotations

import datetime
import json
import os
import re
import socket
import stat
import sys
import uuid
from pathlib import Path, PurePosixPath, PureWindowsPath

from .errors import EnvError, UsageError

APP_NAME = "dev-team-agents"

#: Set to ``darwin``/``win32``/``linux`` to exercise another platform's layout.
PLATFORM_ENV = "DEVTEAM_PLATFORM"
HOME_ENV = "DEVTEAM_HOME"
#: Overrides the recorded machine identity. The seam that lets a test open the
#: same store "as another machine" without touching a real user directory.
MACHINE_ID_ENV = "DEVTEAM_MACHINE_ID"

MACHINE_ID_FILE = "machine-id"
MACHINES_DIR = "machines"

_MACHINE_ID_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
_MACHINE_ID_CACHE = {}


def platform_key():
    """``darwin``, ``win32`` or ``linux`` — overridable for tests."""
    override = os.environ.get(PLATFORM_ENV)
    raw = override if override else sys.platform
    if raw.startswith("darwin"):
        return "darwin"
    if raw.startswith("win"):
        return "win32"
    return "linux"


def devteam_home():
    """The explicit store root, or ``None`` when platform defaults apply."""
    raw = os.environ.get(HOME_ENV)
    if not raw:
        return None
    return Path(raw).expanduser()


def _home():
    return Path(os.path.expanduser("~"))


def _win_dir(env_name, fallback):
    raw = os.environ.get(env_name)
    if raw:
        return Path(raw)
    return _home() / fallback


def core_dir():
    override = devteam_home()
    if override:
        return override / "core"
    key = platform_key()
    if key == "darwin":
        return _home() / "Library" / "Application Support" / APP_NAME / "core"
    if key == "win32":
        return _win_dir("LOCALAPPDATA", Path("AppData") / "Local") / APP_NAME / "core"
    xdg = os.environ.get("XDG_DATA_HOME")
    base = Path(xdg) if xdg else _home() / ".local" / "share"
    return base / APP_NAME / "core"


def data_dir():
    override = devteam_home()
    if override:
        return override / "data"
    return default_data_dir()


def default_data_dir():
    """Where the data store is without ``$DEVTEAM_HOME``: what a command that changes access must stay out of."""
    key = platform_key()
    if key == "darwin":
        return _home() / "Library" / "Application Support" / APP_NAME / "data"
    if key == "win32":
        # Roaming, deliberately: this is the tree the user must not lose.
        return _win_dir("APPDATA", Path("AppData") / "Roaming") / APP_NAME / "data"
    xdg = os.environ.get("XDG_DATA_HOME")
    base = Path(xdg) if xdg else _home() / ".local" / "share"
    return base / APP_NAME / "data"


def cache_dir():
    override = devteam_home()
    if override:
        return override / "cache"
    key = platform_key()
    if key == "darwin":
        return _home() / "Library" / "Caches" / APP_NAME
    if key == "win32":
        return _win_dir("LOCALAPPDATA", Path("AppData") / "Local") / APP_NAME / "cache"
    xdg = os.environ.get("XDG_CACHE_HOME")
    base = Path(xdg) if xdg else _home() / ".cache"
    return base / APP_NAME


def versions_dir():
    return core_dir() / "versions"


def current_file():
    """Plain text file holding the active version.

    Deliberately not a symlink: a symlink here would put the Windows
    materialisation failure at the most load-bearing path in the design.
    """
    return core_dir() / "current"


#: A version name is a single semver-shaped path component. Same shape as
#: ``update.REF_RE``; kept here because ``paths`` cannot import ``update``. ASCII-only so it
#: agrees with the desktop app's check, which does not match non-ASCII digits.
_VERSION_RE = re.compile(r"v?\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.\-]+)?\Z", re.ASCII)


def is_version_name(version):
    """True when ``version`` is a plain version name that can safely become a path component."""
    return isinstance(version, str) and _VERSION_RE.match(version) is not None


def validate_version(version):
    """Return a version typed on the command line, or UsageError.

    For argv only. A bad name read back from the store (``current``, a registry pin) is
    a broken store, not a usage mistake — ``version_dir`` reports that as EnvError.
    """
    if not is_version_name(version):
        raise UsageError(
            "invalid version {!r}: expected a version such as 2.48.0".format(version),
            hint="Run `devteam store list` to see the installed versions.",
        )
    return version


def version_dir(version):
    """``versions_dir()/<version>``; refuses anything that is not a plain version name.

    EnvError, not UsageError: by the time a name gets here it is either already validated
    argv or state read from disk, and a hand-edited ``current`` or pin must surface as a
    doctor finding rather than abort it.
    """
    if not is_version_name(version):
        raise EnvError(
            "invalid version {!r} in the store: expected a version such as 2.48.0".format(version),
            hint="Re-pin the project with `devteam pin <version>` or `devteam pin --release`.",
        )
    root = versions_dir()
    target = root / version
    # Defence in depth: even a well-formed name must not resolve (e.g. through a
    # symlinked entry) to somewhere outside the versions directory. `commonpath` raises
    # on paths from different Windows drives, which is "outside" as well.
    real_root = os.path.realpath(str(root))
    real_target = os.path.realpath(str(target))
    try:
        inside = os.path.commonpath([real_root, real_target]) == real_root
    except ValueError:
        inside = False
    if not inside or real_target == real_root:
        raise EnvError(
            "version {!r} resolves outside the versions directory".format(version),
            hint="Remove the stray entry from {}.".format(root),
        )
    return target


#: Windows' NT device-namespace prefix on an absolute path. ``os.readlink`` on a
#: symlink with an absolute target always returns it prefixed this way — that is
#: how NTFS reparse points store an absolute substitute name — but
#: ``os.path.realpath`` on a plain path that never traverses a reparse point does
#: not reliably add the same prefix. ``pathlib`` parses ``\\?\C:\`` as a different
#: anchor than ``C:\``, so ``Path.relative_to`` raises ``ValueError`` even when
#: both sides name the identical directory. Harmless everywhere else: the prefix
#: never occurs in a POSIX path, so ``startswith`` is a no-op there.
_EXTENDED_PREFIX = "\\\\?\\"
_EXTENDED_UNC_PREFIX = "\\\\?\\UNC\\"


def is_absolute_on_any_platform(text):
    """True when ``text`` would be absolute, drive-rooted or UNC on POSIX *or* Windows.

    For untrusted input — an archive member's symlink target, a path recorded in
    ``project.json`` — validating against only the host's own flavour is not
    enough: ``PureWindowsPath("/etc").is_absolute()`` is ``False`` (no drive
    letter), so a validator running on Windows let a POSIX-absolute string
    through, and ``PurePosixPath("C:\\\\Windows").is_absolute()`` is ``False``
    too, so the reverse held running on POSIX. An archive extracted on one
    platform can carry a target written for the other — a tarball built on Linux
    but extracted on a Windows machine, or vice versa — so both flavours are
    checked regardless of which platform is doing the checking.

    ``PureWindowsPath(...).is_absolute()`` alone also misses a *drive-relative*
    path such as ``/etc`` or ``\\etc``: Windows resolves that against whatever
    the current drive happens to be, so pathlib does not call it absolute, but
    it is exactly as much an escape from "relative to this directory" as a
    fully qualified one — hence the explicit ``root`` check below rather than
    relying on ``is_absolute()`` for the Windows side.
    """
    if PurePosixPath(text).is_absolute():
        return True
    win = PureWindowsPath(text)
    return bool(win.drive) or win.root != ""


def msys_drive_path(target, windows=None):
    """``/c/proj/x`` as Windows reads it (``c:/proj/x``); unchanged elsewhere.

    Git Bash spells a drive as a one-letter root directory. Windows resolves that
    string against the current drive (``\\c\\proj\\x``), so a path written in a
    shell command or a symlink stub has to be translated before it is used.
    ``windows`` defaults to the host; tests pass it to exercise either side.
    """
    if windows is None:
        windows = os.name == "nt"
    if windows and re.match(r"^/[A-Za-z](/|$)", target):
        return "{}:/{}".format(target[1], target[3:])
    return target


def realpath_normalized(path):
    """``os.path.realpath(path)`` with the extended-length prefix stripped.

    Use this instead of a bare ``os.path.realpath`` wherever the result is about
    to be compared against — or checked for containment in — another path via
    ``pathlib`` (``relative_to``, ``==``). A raw ``os.path.realpath`` result is
    fine to display to a human; it is not safe to compare, because only one side
    of a comparison may have picked up the prefix.
    """
    resolved = os.path.realpath(str(path))
    if resolved.startswith(_EXTENDED_UNC_PREFIX):
        resolved = "\\\\" + resolved[len(_EXTENDED_UNC_PREFIX) :]
    elif resolved.startswith(_EXTENDED_PREFIX):
        resolved = resolved[len(_EXTENDED_PREFIX) :]
    return Path(resolved)


def is_inside(candidate, root):
    """Whether ``candidate`` resolves to ``root`` or below it, by whole path components.

    Both sides go through `realpath_normalized`, so a symlink on either side (macOS ``/var``) or a
    Windows extended-length prefix cannot make an inside path look foreign or a sibling look inside.
    """
    try:
        resolved = realpath_normalized(candidate)
        resolved.relative_to(realpath_normalized(root))
        return True
    except (ValueError, OSError):
        return False


# ── links: symlinks and Windows junctions ─────────────────────────────────────
# Windows without Developer Mode refuses `os.symlink`, but lets any user create an NTFS
# junction to a directory. Every link a bind makes is to a directory, so link mode falls back
# to a junction there. Python sees a junction as a directory, not a symlink, so anything that
# asks "is this a link?" must ask `is_link`: treating a junction as real content would move it
# to quarantine, or delete the store's files through it.

_REPARSE_POINT = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
_MOUNT_POINT_TAG = getattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", 0xA0000003)


#: Set in the tag of a reparse point that stands for another path (a symlink, a junction); a cloud
#: file's placeholder does not set it.
_NAME_SURROGATE = 0x20000000


def redirects(info):
    """True when the ``lstat`` result ``info`` is a reparse point that leads elsewhere. Never off Windows."""
    attributes = getattr(info, "st_file_attributes", 0)
    return bool(attributes & _REPARSE_POINT and getattr(info, "st_reparse_tag", 0) & _NAME_SURROGATE)


def is_junction(path):
    """True for an NTFS junction (a mount-point reparse point). Never True off Windows."""
    try:
        info = os.lstat(str(path))
    except (OSError, ValueError):
        return False
    attributes = getattr(info, "st_file_attributes", 0)
    return bool(attributes & _REPARSE_POINT) and getattr(info, "st_reparse_tag", None) == _MOUNT_POINT_TAG


def is_link(path):
    """A symlink or a junction: something that points elsewhere and holds no content."""
    return os.path.islink(str(path)) or is_junction(path)


def has_git_entry(folder, ceiling=None):
    """Whether ``folder`` or a parent holds a ``.git`` file or folder, stopping before ``ceiling``.

    Asked of the disk, not of git: git says "not a git repository" also for one it refuses to open
    (``safe.directory``), and says nothing at all when it is missing.
    """
    start = Path(os.path.realpath(str(folder)))
    stop = os.path.normcase(os.path.realpath(str(ceiling))) if ceiling else None
    for each in (start, *start.parents):
        if os.path.normcase(str(each)) == stop:
            return False
        if os.path.lexists(str(each / ".git")):
            return True
    return False


def read_link(path):
    """The target of a symlink or a junction (``os.readlink`` reads both on Windows), without the
    ``\\\\?\\`` prefix Windows stores an absolute target with, so it reads as the path it was made from."""
    target = os.readlink(str(path))
    if os.name != "nt":
        return target
    if target.startswith(_EXTENDED_UNC_PREFIX):
        return "\\\\" + target[len(_EXTENDED_UNC_PREFIX):]
    if target.startswith(_EXTENDED_PREFIX):
        return target[len(_EXTENDED_PREFIX):]
    return target


def remove_link(path):
    """Remove the link itself, never what it points to. Refuses anything that is not a link."""
    path = str(path)
    if os.path.islink(path):
        os.unlink(path)
    elif is_junction(path):
        # RemoveDirectoryW on a junction deletes the reparse point, not the target's files.
        os.rmdir(path)
    else:
        raise OSError("not a link: {}".format(path))


def create_junction(target, link):
    """Make ``link`` an NTFS junction to the directory ``target``; needs no privilege.

    Through ``_winapi.CreateJunction`` only, never ``cmd /c mklink``: cmd parses ``&``, ``^``
    and ``%`` inside a path as syntax, and a bare ``cmd`` is looked up in the current folder.
    """
    try:
        import _winapi  # CPython on Windows only
    except ImportError as exc:
        raise OSError("junctions are only available on Windows") from exc
    _winapi.CreateJunction(os.path.abspath(str(target)), os.path.abspath(str(link)))


#: ``ERROR_PRIVILEGE_NOT_HELD``: Windows refused the symlink for want of Developer Mode.
_NO_SYMLINK_PRIVILEGE = 1314


def make_dir_link(target, link):
    """Link the directory ``link`` to ``target``: a symlink, else (Windows) a junction.

    Returns ``"symlink"`` or ``"junction"``. A junction needs an absolute target on a
    local volume, so it is only tried on Windows and only after the symlink is refused.
    """
    try:
        os.symlink(str(target), str(link), target_is_directory=True)
        return "symlink"
    except OSError as exc:
        # The real host, not the overridable platform_key(); and only for the missing
        # privilege, so an existing path or a missing parent keeps its own error.
        if os.name != "nt" or getattr(exc, "winerror", None) != _NO_SYMLINK_PRIVILEGE:
            raise
    create_junction(target, link)
    return "junction"

# ── machine identity ──────────────────────────────────────────────────────────
# A single UUID per machine, created on first use. It exists so the store can say
# *which* machine wrote a record, which is the one thing that cannot be recovered
# retroactively: without it, two machines' registries are indistinguishable.


def machine_id_file():
    return data_dir() / MACHINE_ID_FILE


#: What ``machine_host`` answers when the OS gives no host name.
_UNKNOWN_HOST = "unknown"


def machine_host():
    """The name recorded as ``created_on``: ``DEVTEAM_HOSTNAME``, else the OS host name.

    Deliberately not ``COMPUTERNAME``/``HOSTNAME``: an app that runs the CLI with an
    allowlisted environment would otherwise record a different spelling than a terminal.
    """
    return _lookup_host() or _UNKNOWN_HOST


def _lookup_host():
    """``machine_host`` before the placeholder: None when the lookup failed, so that a host
    really named ``unknown`` is not taken for a failure."""
    value = os.environ.get("DEVTEAM_HOSTNAME")
    if value and value.strip():
        return value.strip()
    try:
        return socket.gethostname() or None
    except OSError:
        return None


#: Windows NetBIOS names are cut to this many characters.
_NETBIOS_LENGTH = 15


def machine_host_aliases():
    """Every spelling under which this machine's recorded ``created_on`` still matches.

    One host has several names: the DNS name in its original case, the short form, the
    NetBIOS form (upper case, 15 characters) and whatever ``COMPUTERNAME``/``HOSTNAME``
    say. ``DEVTEAM_HOSTNAME`` is an explicit override and is then the only alias.
    """
    override = os.environ.get("DEVTEAM_HOSTNAME")
    if override and override.strip():
        return {override.strip().casefold()}
    names = []
    try:
        full = socket.gethostname()
    except OSError:
        full = ""
    if full and full.strip():
        short = full.strip().split(".")[0]
        names.extend([full.strip(), short, short[:_NETBIOS_LENGTH]])
    for key in ("COMPUTERNAME", "HOSTNAME"):
        value = os.environ.get(key)
        if value and value.strip():
            names.append(value.strip())
    aliases = {name.casefold() for name in names if name}
    return aliases or {machine_host().casefold()}


def machine_id(create=True):
    """This machine's id, creating it on first use unless ``create`` is false.

    The id is recorded **with the host that created it**, and a mismatch re-issues a
    new one. Without that, the id identifies the *store* rather than the machine, and
    the store is reachable from two machines in cases this design actively invites:
    ADR-0007 deliberately places ``data/`` in the Windows **roaming** profile, which
    is replicated between machines by policy — so the documented Windows layout would
    otherwise guarantee that two machines answer with one id. A restored disk image, a
    VM clone and a shared ``$DEVTEAM_HOME`` on a network mount are the same failure.

    Concurrent first uses converge on one value: the file is created with ``O_EXCL``,
    and the process that loses the race reads the winner's id rather than overwriting
    it. No lock is taken here on purpose — ``locks_dir()`` resolves through this
    function, so locking would be circular.
    """
    override = os.environ.get(MACHINE_ID_ENV)
    if override:
        value = override.strip()
        if not _MACHINE_ID_RE.fullmatch(value):
            raise EnvError(
                "{} must be a lowercase UUID, got {!r}".format(MACHINE_ID_ENV, override),
                hint="Unset it to use this machine's recorded id.",
            )
        return value

    path = machine_id_file()
    key = str(path)
    cached = _MACHINE_ID_CACHE.get(key)
    if cached:
        return cached
    recorded, host, history = read_machine_record(path)
    if recorded and (host is None or host == _UNKNOWN_HOST):
        # A record written when the host name lookup failed, or a bare-UUID one from before the
        # host was tracked. It cannot be judged to
        # have travelled, so it is adopted, not re-issued — re-issuing would orphan the
        # records this id already names. The host is filled in so the next open can
        # judge it.
        if create:
            try:
                _write_machine_record(path, recorded, exclusive=False, previous=history)
            except OSError:
                pass
        _MACHINE_ID_CACHE[key] = recorded
        return recorded
    if recorded and isinstance(host, str) and host.strip().casefold() in machine_host_aliases():
        _MACHINE_ID_CACHE[key] = recorded
        return recorded
    if recorded and _lookup_host() is None:
        # A failed lookup is not evidence that the record came from another host. Not cached,
        # so a later call in this process can still judge it.
        return recorded
    if not create:
        # A read-only caller gets the recorded id even when the host does not match;
        # it must not mint one as a side effect of being asked a question.
        return recorded
    value = _reissue_machine_id(path, previous=recorded, previous_host=host, history=history)
    _MACHINE_ID_CACHE[key] = value
    return value


def confirmed_machine_id():
    """The recorded id when this host is the one that recorded it, else ``None``. Creates nothing.

    ``machine_id(create=False)`` also answers with an id recorded by another host (a carried store); a reader that
    grants something on the strength of the id must not accept that one.
    """
    known = machine_id(create=False)
    if not known or os.environ.get(MACHINE_ID_ENV):
        return known
    host = read_machine_record(machine_id_file())[1]
    if host is None or host == _UNKNOWN_HOST or _lookup_host() is None:
        return known
    return known if str(host).strip().casefold() in machine_host_aliases() else None


def is_machine_id(value):
    return bool(_MACHINE_ID_RE.fullmatch(value or ""))


def reset_machine_id_cache():
    """Forget the resolved id. Called after anything replaces the data store."""
    _MACHINE_ID_CACHE.clear()


def _read_machine_id(path):
    """``(id, host)`` from the record, or ``(None, None)``."""
    recorded, host, _ = read_machine_record(path)
    return recorded, host


def read_machine_record(path):
    """``(id, host, previous)`` from the record, or ``(None, None, [])``.

    Reads both the current object form and the bare-UUID form the first
    implementation wrote, so a store created by it keeps its id. A leading UTF-8
    byte-order mark is tolerated: Windows PowerShell 5 writes one.
    """
    try:
        raw = path.read_text(encoding="utf-8-sig").strip()
    except (OSError, UnicodeDecodeError):
        return None, None, []
    if not raw:
        return None, None, []
    if raw.startswith("{"):
        try:
            data = json.loads(raw)
        except ValueError:
            return None, None, []
        if not isinstance(data, dict):
            return None, None, []
        value = str(data.get("id", "")).strip()
        host = data.get("created_on")
        history = data.get("previous")
        history = [e for e in history if isinstance(e, dict)] if isinstance(history, list) else []
        return (value if _MACHINE_ID_RE.fullmatch(value) else None), host, history
    # Bare UUID: no host was recorded, so it cannot be judged to have travelled.
    return (raw if _MACHINE_ID_RE.fullmatch(raw) else None), None, []


def replaced_entry(old_id, old_host, now=None):
    """The ``previous`` entry that records an identity this machine stopped using."""
    stamp = now or datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {"id": old_id, "host": old_host, "replaced_at": stamp}


def _write_machine_record(path, value, exclusive, previous=None):
    record = {"id": value, "created_on": machine_host()}
    if previous:
        record["previous"] = previous
    payload = json.dumps(record, indent=2, sort_keys=True) + "\n"
    flags = os.O_CREAT | os.O_WRONLY | (os.O_EXCL if exclusive else os.O_TRUNC)
    handle = os.open(str(path), flags, 0o600)
    with os.fdopen(handle, "w", encoding="utf-8") as fh:
        fh.write(payload)
    try:
        # os.open's mode is masked by umask; the store's files are owner-only by
        # contract (jsonio.STORE_FILE_MODE), not by whatever the shell was set to.
        os.chmod(str(path), 0o600)
    except OSError:
        pass


def _reissue_machine_id(path, previous=None, previous_host=None, history=None):
    _mkdir_owner_only(path.parent)
    if previous is None and path.exists():
        raise EnvError(
            "{} exists but does not hold a machine record".format(path),
            hint=(
                "Fix or move the file by hand. dev-team-agents will not replace it: a "
                "new id would point at a machine subtree your existing records are not in."
            ),
        )
    value = str(uuid.uuid4())
    if previous is None:
        try:
            _write_machine_record(path, value, exclusive=True)
        except FileExistsError:
            existing, _ = _read_machine_id(path)
            if existing:
                return existing
            raise EnvError(
                "{} exists but does not hold a machine record".format(path),
                hint="Fix or move the file by hand.",
            )
        return value
    # The record came from another host: this machine takes a new identity rather
    # than adopting records that describe a different one. Nothing is deleted — the
    # other host's subtree stays where it is, inert.
    _write_machine_record(
        path,
        value,
        exclusive=False,
        previous=list(history or []) + [replaced_entry(previous, previous_host)],
    )
    return value


def _mkdir_owner_only(path):
    """``mkdir -p`` with owner-only permissions on each directory it creates.

    Duplicates the narrow part of ``jsonio.ensure_dir`` deliberately: importing
    jsonio here would put a module that writes files underneath the module that
    tells it where to write.
    """
    missing = []
    current = Path(path)
    while not current.exists():
        missing.append(current)
        if current.parent == current:
            break
        current = current.parent
    Path(path).mkdir(parents=True, exist_ok=True)
    for created in missing:
        try:
            os.chmod(str(created), 0o700)
        except OSError:
            pass
    return Path(path)


def machines_dir():
    return data_dir() / MACHINES_DIR


def machine_dir(machine=None):
    """The subtree holding records that describe one machine."""
    return machines_dir() / (machine or machine_id())


def known_machine_dir():
    """The machine subtree when this machine already has an id, else ``None``.

    For read-only callers (the account gate): asking a question must not mint an identity or
    create anything under ``data/``.
    """
    known = machine_id(create=False)
    return machines_dir() / known if known else None


# ── machine-local records ─────────────────────────────────────────────────────


def registry_file(machine=None):
    """Bound projects. Machine-local: every entry is an absolute path."""
    return machine_dir(machine) / "registry.json"


def machine_projects_dir(machine=None):
    return machine_dir(machine) / "projects"


def machine_project_dir(project_id, machine=None):
    """Per-project machine-local records: ``bind-manifest.json``, ``state.json``."""
    return machine_projects_dir(machine) / project_id


#: The folder one standalone tool run writes in lives under this name in the machine subtree
#: (ADR-0092). It is not a ``MACHINE_LOCAL_RECORDS`` entry: that matcher works on a basename at any
#: depth, where this is one folder at one place.
TOOL_OUTPUTS_DIR = "tool-outputs"


def tool_outputs_dir(machine=None):
    """``<machine dir>/tool-outputs/``: a ``<tool>/<run>/`` folder per run with no project."""
    return machine_dir(machine) / TOOL_OUTPUTS_DIR


#: The throwaway folders `devteam workflow clarify` runs its read-only sessions in (ADR-0120). Beside
#: ``tool-outputs/``, never inside it: ``workflow.is_workspace`` asks for a folder exactly two levels
#: below ``tool-outputs/``, so a clarify folder is never taken for a run folder. Not a
#: ``MACHINE_LOCAL_RECORDS`` entry, for the same reason as ``TOOL_OUTPUTS_DIR``.
TOOL_CLARIFY_DIR = "tool-clarify"


def tool_clarify_dir(machine=None):
    """``<machine dir>/tool-clarify/``: a ``<tool>/<id>/`` folder per pre-run check, removed when it ends."""
    return machine_dir(machine) / TOOL_CLARIFY_DIR


def locks_dir():
    """Lock files. Machine-local: a lock carries the pid that holds it."""
    return machine_dir() / "locks"


#: Per-project record names that describe this machine rather than the user's work.
#: Everything else in a project's memory is portable.
#:
#: `credentials.local.json` is here on purpose: its **values** are secrets, and a
#: secret that travels with a portable export is a secret in one more place. Its
#: location is the project tree, `.dev-team-agents/credentials.local.json`, on every
#: layout (ADR-0024); the entry stays so the export filter and the legacy store copy
#: are still classified machine-local. ADR-0010
#: replaces the file with non-secret references in `data/credentials/`, which are
#: portable precisely because they hold no value.
#:
#: `integrations-status.json` is the last connection test of each integration: a token
#: that worked from this machine says nothing about another one. The account config and
#: the token reference beside it (`data/integrations/`, `data/credentials/`) stay portable.
#:
#: `entitlement.json` is the signed account entitlement (ADR-0029) cached with this
#: machine's clock skew and highest observed time; both describe this host only.
#:
#: `account-session.json` is the non-secret half of the signed-in session (ADR-0029): which
#: account this machine is signed in as, which secret backend holds its refresh token and
#: when the entitlement was last fetched. A session is a fact about this machine.
#:
#: `command-usage.json` counts how often this machine's user ran each devteam command
#: (ADR-0030); it decides which commands the session-start banner reveals.
#:
#: `global-skills-lock.json` records what `devteam skills install` put into this machine's
#: user-level skill roots, from which source, with which content hash (ADR-0040).
#:
#: `backlog-claims.json` records which orchestrator on this machine is working which sprint
#: task right now (ADR-0044). A claim expires and names an owner token minted here.
#:
#: `repair-ledger.json` records shell commands that failed on this machine and the delta
#: (env var, flag, wrapper, step) that made the same signature succeed (ADR-0051). The fix
#: belongs to this host's toolchain.
#:
#: `workflow-run.json` is the last workflow run of a project on this machine (ADR-0073): step
#: states, timestamps, provider, repository and the input paths as copied into the project.
#:
#: `tool-runs/` holds one record per standalone tool run in the project (ADR-0092), `<tool>.json`,
#: the schema of `workflow-run.json` with no repository: a live fact about this host.
#:
#: `qa-sessions/` holds the browser sessions `devteam qa auth` signed in for a release QA run
#: (ADR-0054): one 0600 Playwright storageState file per credentials group, a credential
#: that means nothing on another host.
#:
#: `autopilot-runs/` holds the runs of `devteam autopilot` (ADR-0089): a run record and a decisions
#: log per run, plus the short-lived armings of the sessions that asked for one. A run names a
#: session, a worktree and a deadline of this host, so none of it travels.
#:
#: `run-history.jsonl` indexes every workflow or tool run on this machine and `workflow-runs/` keeps one
#: record per finished run (ADR-0094): folder paths, providers and project ids of this host.
#:
#: `environment-approvals.json` holds what this machine's user approved to start and stop, per checkout path, and
#: the requests waiting for an answer (ADR-0127). Consent given here never travels.
MACHINE_LOCAL_RECORDS = (
    "state.json",
    "bind-manifest.json",
    "telemetry-queue.json",
    "credentials.local.json",
    # Records credential reads that happened on THIS machine (ADR-0010). Two machines
    # appending to one portable log would need merge semantics nothing here has, and an
    # audit trail that silently interleaves two hosts is worse than two separate ones.
    "audit.log",
    # What a hook on THIS machine noticed about a session on THIS machine, and which of
    # those this machine's app has already shown. A context warning or an unseen mark
    # means nothing on another host.
    "notifications.jsonl",
    "notifications-seen.json",
    # One record per agent session on THIS machine (ADR-0018): the todo lists the
    # session's provider tools produced. A directory, so everything under it is
    # machine-local (`path_is_machine_local`); a session id means nothing elsewhere.
    # The name is matched at any depth, so it must be one no user directory would carry
    # (a generic `tasks` would capture a user's own `wiki/tasks/`).
    "task-board",
    # The last connection test per integration (ADR-0014 schema `integrations`): whether a
    # token worked against an API from THIS machine, at that moment. The token and the
    # account config that produced the result are not portable proof of it elsewhere.
    "integrations-status.json",
    # How often THIS machine's user ran each devteam command in this project (ADR-0030):
    # `{"<command>": {"count": n, "last_used": iso8601}}`, which decides the "Also try:"
    # commands the session-start banner reveals. A count means nothing on another host.
    "command-usage.json",
    # The signed account entitlement cached on THIS machine (ADR-0029): a token bound to
    # this machine's clock skew and to the highest time it has observed. Tamper-evident
    # by signature, not a secret, but meaningless on another host.
    "entitlement.json",
    "account-session.json",
    # What `devteam skills install` put into THIS machine's user-level skill roots, from
    # which absolute source, with the content hash at install time. Source paths and
    # hashes of directories under this host's home mean nothing on another host.
    "global-skills-lock.json",
    # Which orchestrator on THIS machine holds which sprint task, until when (ADR-0044). The
    # sprint file in git carries the status; a claim is a live fact about this host only.
    "backlog-claims.json",
    # What the user of THIS machine approved to run for each checkout's start and stop (ADR-0127), and the
    # requests not yet answered. Keyed by absolute checkout paths; consent never travels to another host.
    "environment-approvals.json",
    # Shell commands that failed on THIS machine and the delta that made the same command
    # signature succeed (ADR-0051): an env var, a flag, a wrapper, a step. The fix belongs to
    # this host's toolchain, so it is neither committed nor carried to another machine.
    "repair-ledger.json",
    # The last workflow run of THIS project on THIS machine (ADR-0073): which step each ran,
    # when, with which provider and which copied input paths. No token, no file content; a run
    # in progress is a live fact about this host only.
    "workflow-run.json",
    # The last run of each standalone tool (logo kit, SEO guide, design system) in THIS project on
    # THIS machine (ADR-0092): `tool-runs/<tool>.json`, the schema of `workflow-run.json`. A
    # directory, so everything under it is machine-local; it never replaces the project's own run.
    "tool-runs",
    # Browser sessions `devteam qa auth` signed in for a release QA run (ADR-0054): one 0600
    # Playwright storageState file per credentials group. A directory, so everything under it
    # is machine-local. A cookie jar from this host's run means nothing, and is a credential,
    # elsewhere.
    "qa-sessions",
    # The runs of `devteam autopilot` in THIS project on THIS machine (ADR-0089): one directory per
    # run with its run record, its decisions log and, beside them, the armings of the sessions that
    # asked for one. A directory, so everything under it is machine-local. A run is a live fact
    # about this host (a session id, a worktree path, a deadline), and the log is written only by
    # the CLI; no committed Markdown copy of it exists.
    "autopilot-runs",
    # Native sprint-fork orchestration records: parent/child session ids, absolute
    # worktree paths and live integration receipts describe this machine only.
    "sprint-orchestrations",
    # The index of every workflow or tool run on THIS machine (ADR-0094): append-only JSON Lines at
    # `data/machines/<machine-id>/run-history.jsonl`, one `start` and one `end` line per run. A run
    # is a fact about this host (a folder path, a provider, a project id), so nothing here is portable.
    "run-history.jsonl",
    # The kept record of each finished run (ADR-0094): `workflow-runs/<run_id>.json` beside `workflow-run.json`
    # and `tool-runs/`, the schema of the live record, never deleted or rotated. A directory, so
    # everything under it is machine-local.
    "workflow-runs",
    # Machine-wide plugin activation/configuration. The selected binary and the set of
    # local bound checkouts it projects into belong to this host, never to a repository.
    "global-plugin-settings",
)

#: Records that belong to the **project**, not to the user's personal memory:
#: committed, shared by every developer on the repository, and therefore not moved
#: into a per-user store at all. `plugin-settings/` (ADR-0019) is the directory form of
#: the same idea: which integrations a project uses, and over which paths, describes the
#: project. `graphify.json` protects a file a project kept from the retired Graphify plugin
#: (ADR-0075 § 4): it stays listed so nothing the project owns is moved or deleted, and it
#: carries its own gitignore exception (`!.dev-team-agents/user-data/graphify.json`) so the
#: file stays tracked for the team.
#: `integration-settings/` is the same idea for integrations (GitHub, Jira): which
#: repository or project key this project works against is committed, shared config.
#: The two directory entries are documentation: `upgrade` matches *file* basenames under
#: `user-data/`, so they never match there. They are listed so the tuple stays the one
#: answer to "what does the project own", and nothing in bind/sync/unbind/upgrade/doctor
#: touches either directory.
PROJECT_OWNED_RECORDS = ("graphify.json", "plugin-settings", "integration-settings")

#: Top-level entries of ``data/`` that never leave this machine.
MACHINE_LOCAL_STORE_ENTRIES = (MACHINE_ID_FILE, MACHINES_DIR, "locks")

#: Portable by content, but not part of a portable export: an unbounded recovery bin
#: that is also where both the upgrade and the relocation deposit retired
#: machine-local records — secrets included. `--all` takes it; the default does not.
LOCAL_ONLY_STORE_ENTRIES = ("quarantine",)


def is_machine_local_record(name):
    """True for a record that belongs in the machine subtree.

    Dot-prefixed names are machine-local as a class: every one of them is a cache,
    an ETag, a once-per-day stamp or a session marker — state this machine observed.

    Takes the **basename**, case-folded, so the answer cannot depend on where the
    caller found the file or on how the user typed it. Both mattered: a review found
    that `Credentials.local.json` classified as portable while macOS APFS and Windows
    hand the very same file to anything opening `credentials.local.json`, and that a
    record nested one directory deeper escaped the check entirely.
    """
    base = os.path.basename(str(name)).lower()
    return is_marker_record(base) or base in MACHINE_LOCAL_RECORDS


def is_marker_record(name):
    """True for a dot-prefixed basename: a cache, an ETag, a stamp or a session marker.

    The class `is_machine_local_record` calls machine-local as a whole, named on its
    own for the caller that needs to know a record is regenerable and not merely which
    subtree it lands in (`upgrade` replaces a stale marker and merges nothing into it).
    """
    return os.path.basename(str(name)).startswith(".")


def path_is_machine_local(relative):
    """True when **any** component of a relative path is a machine-local record.

    The single answer for a path rather than a name: a machine-local directory makes
    everything under it machine-local, which is what keeps `.cache/state.json` and
    `env/credentials.local.json` on the right side.
    """
    return any(is_machine_local_record(part) for part in Path(relative).parts)


# ── portable records ─────────────────────────────────────────────────────────


def global_preferences_file():
    return data_dir() / "preferences.json"


def credentials_dir():
    """Credential **references** (ADR-0010). Portable: no entry holds a value."""
    return data_dir() / "credentials"


def credentials_file(project_id=None):
    """``global.json``, or a project's own reference layer when given an id."""
    if project_id is None:
        return credentials_dir() / "global.json"
    return credentials_dir() / "{}.json".format(project_id)


def secrets_dir():
    """Where a backend that must keep a value on disk keeps it.

    Machine-local, and separate from ``credentials/`` on purpose: the reference layer
    is portable precisely because it holds no value, and a value store must never end
    up in an archive that the reference layer's portability makes routine.
    """
    return machine_dir() / "secrets"


def audit_log(project_id):
    """Append-only credential audit for this project, on this machine."""
    return machine_project_dir(project_id) / "audit.log"


def projects_dir():
    return data_dir() / "projects"


def project_data_dir(project_id):
    """Per-project portable records: preferences, session summary."""
    return projects_dir() / project_id


def quarantine_dir(stamp):
    return data_dir() / "quarantine" / stamp


def render_cache_dir(version, provider):
    return cache_dir() / "render" / version / provider


def describe():
    """Everything ``devteam path`` reports, as plain strings. Creates nothing."""
    _reported = machine_id(create=False) or "<unassigned>"
    return {
        "platform": platform_key(),
        "devteam_home": str(devteam_home()) if devteam_home() else None,
        "core": str(core_dir()),
        "data": str(data_dir()),
        "cache": str(cache_dir()),
        "versions": str(versions_dir()),
        "current_file": str(current_file()),
        # `create=False`, and the resolved id is threaded into every machine-local
        # path below: `devteam path` and `devteam doctor` are questions, and a
        # diagnostic that mutates what it diagnoses reports on a world it just made.
        # `registry_file()` with no argument would mint one through `machine_dir()`.
        "machine_id": _reported,
        "machine": str(machine_dir(_reported)),
        "registry": str(registry_file(_reported)),
        "global_preferences": str(global_preferences_file()),
        "credentials": str(credentials_dir()),
        "secrets": str(machine_dir(_reported) / "secrets"),
        "projects": str(projects_dir()),
    }
