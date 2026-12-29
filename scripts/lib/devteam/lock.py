"""Cross-platform advisory lock for store mutations.

Directory creation is the primitive: ``os.mkdir`` is atomic on every platform we
target, needs no extra module, and leaves a visible artifact a user can inspect
or delete. ``fcntl`` would not work on Windows and ``msvcrt`` would not work
anywhere else.

Concurrency is real here, not theoretical: two Claude sessions in two bound
projects can both mutate ``registry.json``.
"""

from __future__ import annotations

import json
import math
import os
import secrets
import socket
import time
from pathlib import Path

from .errors import ConflictError

DEFAULT_TIMEOUT = 15.0
#: A lock older than this is treated as abandoned by a killed process.
DEFAULT_STALE_AFTER = 300.0


def _is_windows():
    return os.name == "nt"


def _windows_pid_alive(pid):
    """Whether ``pid`` is a running process, asked without touching it.

    ``os.kill(pid, 0)`` is a probe only on POSIX; on Windows it calls TerminateProcess
    and would kill the lock's holder.
    """
    try:
        import ctypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            # ERROR_ACCESS_DENIED means it exists; anything else, that it does not.
            return ctypes.get_last_error() == 5
        try:
            code = ctypes.c_ulong()
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                return True
            return code.value == 259  # STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)
    except (OSError, AttributeError):
        return True


class Lock:
    """Context manager holding ``<name>.lock`` under the data store."""

    def __init__(self, path, timeout=DEFAULT_TIMEOUT, stale_after=DEFAULT_STALE_AFTER, break_dead=False):
        #: Also free, at any age, a lock whose recorded owner is a dead process of this host.
        self.break_dead = break_dead
        self.path = Path(path)
        self.timeout = timeout
        self.stale_after = stale_after
        self._held = False
        self.stolen_from = None
        self.lost = False
        self._token = None

    @property
    def _owner_file(self):
        return self.path / "owner.json"

    def _write_owner(self):
        body = {
            "pid": os.getpid(),
            "host": socket.gethostname(),
            "acquired_at": time.time(),
            # A nonce, so `release` can tell "my lock" from "the lock someone else
            # took after mine was judged stale". Without it, the victim's release
            # tore down the new holder's directory and admitted a third writer.
            "token": self._token,
        }
        try:
            with self._owner_file.open("w", encoding="utf-8") as handle:
                json.dump(body, handle)
        except OSError:
            # The lock itself is held; losing the descriptive file is harmless.
            pass

    def _owner_age(self):
        """Seconds since the holder recorded itself, or ``None`` if unknown."""
        try:
            with self._owner_file.open("r", encoding="utf-8") as handle:
                acquired = json.load(handle).get("acquired_at")
        except (OSError, ValueError):
            # No readable owner file — fall back to the directory's own mtime so
            # a crash between mkdir and the owner write still ages out.
            try:
                acquired = self.path.stat().st_mtime
            except OSError:
                return None
        if not isinstance(acquired, (int, float)):
            return None
        return max(0.0, time.time() - acquired)

    def _owner_field(self, name):
        try:
            with self._owner_file.open("r", encoding="utf-8") as handle:
                return json.load(handle).get(name)
        except (OSError, ValueError):
            return None

    def _owner_is_dead(self):
        """True only for a recorded process of this host that is gone. Another host's lock and one
        with no readable record are never dead: neither can be asked about."""
        pid = self._owner_field("pid")
        return (self._owner_field("host") == socket.gethostname() and type(pid) is int
                and 0 < pid <= 2 ** 31 - 1 and not self._holder_is_alive())

    def holder_age(self):
        """Read-only: seconds since a live, real holder recorded itself, else ``None``.

        ``None`` when the record is unreadable, the pid is not above 1, the holder is not alive, or the
        timestamp is not a finite number in the past; changes nothing on disk.
        """
        acquired, pid = self._owner_field("acquired_at"), self._owner_field("pid")
        if type(pid) is not int or pid <= 1 or isinstance(acquired, bool) or not isinstance(acquired, (int, float)):
            return None
        if not math.isfinite(acquired):
            return None
        age = time.time() - acquired
        if not math.isfinite(age) or age < 0 or not self._holder_is_alive():
            return None
        return age

    def _holder_is_alive(self):
        """True when the recorded pid is a live process on this host.

        A lock whose owner is still running is never stale, however long it has
        been held — `install_from_tree` legitimately holds `core` for a full tree
        copy, and `update` holds it across a download.
        """
        if self._owner_field("host") != socket.gethostname():
            return False
        pid = self._owner_field("pid")
        # A real process id only: 0 and negative values address a process group to `kill`,
        # which would answer for a lock no single process holds.
        if type(pid) is not int or not 0 < pid <= 2 ** 31 - 1:
            return False
        try:
            if os.name == "nt":
                return _windows_pid_alive(pid)
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        except PermissionError:
            return True
        except (OSError, OverflowError, ValueError):
            return False
        except Exception:  # noqa: BLE001 - an owner file is read on every bind; never a traceback
            return False
        return True

    def holder(self):
        """``{"pid", "host", "path", "age"}`` of the live process holding this lock, or ``None``
        (``age`` in seconds since it took the lock).

        ``None`` when the lock is free, when its holder is gone, when it is held from another
        host (which cannot be asked from here), and for the instant between a holder creating
        the lock and recording itself. A read: it never takes, breaks or releases the lock.
        """
        if not self.path.is_dir() or not self._holder_is_alive():
            return None
        return {"pid": self._owner_field("pid"), "host": self._owner_field("host"), "path": str(self.path),
                "age": self._owner_age()}

    @staticmethod
    def _identity(folder):
        """What tells one taking of the lock from another: its owner record, else the folder's time."""
        try:
            return (folder / "owner.json").read_bytes()
        except OSError:
            try:
                return os.stat(str(folder)).st_mtime_ns
            except OSError:
                return None

    def _break_if_stale(self):
        judged = self._identity(self.path)  # read before judging: a lock that changes after is kept
        age = self._owner_age()
        if age is None or (age < self.stale_after and not (self.break_dead and self._owner_is_dead())):
            return False
        if self._holder_is_alive():
            return False
        if judged is None or self._identity(self.path) != judged:
            return False
        # Another taker may have judged the same lock, removed it and taken a new one. Only a folder
        # moved aside can be checked and deleted as one thing.
        aside = self.path.with_name("{}.broken-{}".format(self.path.name, secrets.token_hex(8)))
        try:
            os.rename(str(self.path), str(aside))
        except OSError:
            return False
        if self._identity(aside) != judged:
            self._restore(aside)
            return False
        self._delete(aside)
        self.stolen_from = age
        return True

    def _restore(self, aside):
        """Put back a lock that was moved aside and turned out not to be the one judged.

        When a third taker has the path by now, the moved lock is dropped: its holder finds out from
        the token (:meth:`check_still_held`, :attr:`lost`).
        """
        for _attempt in range(40):
            if os.path.lexists(str(self.path)):
                break
            try:
                os.rename(str(aside), str(self.path))
                return
            except PermissionError:
                time.sleep(0.05)  # Windows: a reader has the owner file open
            except OSError:
                break
        if os.path.lexists(str(self.path)):
            self._delete(aside)

    @staticmethod
    def _delete(folder):
        try:
            if (folder / "owner.json").exists():
                (folder / "owner.json").unlink()
            folder.rmdir()
        except OSError:
            pass  # a leftover moved-aside folder is never read and blocks nothing

    def acquire(self):
        self._token = secrets.token_hex(16)
        from . import jsonio

        jsonio.ensure_dir(self.path.parent)
        deadline = time.monotonic() + self.timeout
        denied = None
        while True:
            try:
                self.path.mkdir()
            except OSError as exc:
                # Windows answers mkdir on a directory another process is deleting
                # (delete-pending) with access denied: contention, not a real denial.
                pending = isinstance(exc, PermissionError) and _is_windows()
                if not isinstance(exc, FileExistsError) and not pending:
                    raise ConflictError(
                        "cannot create lock {}: {}".format(self.path, exc)
                    ) from exc
                denied = exc if pending else None
                if self._break_if_stale():
                    continue
                if time.monotonic() >= deadline:
                    if denied is not None:
                        raise ConflictError(
                            "cannot create lock {}: {}".format(self.path, denied)
                        ) from denied
                    raise ConflictError(
                        "timed out after {:.0f}s waiting for {}".format(
                            self.timeout, self.path
                        ),
                        hint=(
                            "Another dev-team-agents process is writing to the store. "
                            "If none is running, remove that directory."
                        ),
                    )
                time.sleep(0.05)
                continue
            self._held = True
            self._write_owner()
            return self

    def release(self):
        """Release only if this instance still owns the lock.

        If the token no longer matches, the lock was broken and re-taken while we
        held it: removing it here would free a lock someone else is holding. The
        caller is told through :attr:`lost` so it can abort instead of continuing
        to write.
        """
        if not self._held:
            return
        current_token = self._owner_field("token")
        if current_token is not None and current_token != self._token:
            self.lost = True
            self._held = False
            return
        self._remove()
        self._held = False

    def _remove(self):
        """Delete the lock directory, retrying a Windows sharing violation.

        On Windows a file another process has open cannot be deleted: a waiter reading
        ``owner.json`` to age the lock at the instant we release made the delete fail, the
        error was swallowed, and the directory stayed behind until every waiter timed out.
        """
        for _attempt in range(40):
            try:
                if self._owner_file.exists():
                    self._owner_file.unlink()
                self.path.rmdir()
                return
            except FileNotFoundError:
                return
            except PermissionError:
                time.sleep(0.05)
            except OSError:
                return

    def check_still_held(self):
        """Raise when the lock was stolen mid-operation."""
        if not self._held:
            return
        current_token = self._owner_field("token")
        if current_token is not None and current_token != self._token:
            self.lost = True
            raise ConflictError(
                "lock {} was taken over by another process".format(self.path),
                hint="Re-run the command; this run stopped before writing further.",
            )

    def __enter__(self):
        return self.acquire()

    def __exit__(self, exc_type, exc, tb):
        self.release()
        return False


def store_lock(name, timeout=DEFAULT_TIMEOUT, break_dead=False):
    """Named lock under the data store's ``locks/`` directory."""
    from . import paths

    return Lock(paths.locks_dir() / "{}.lock".format(name), timeout=timeout, break_dead=break_dead)
