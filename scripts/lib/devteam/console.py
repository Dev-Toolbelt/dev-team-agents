"""Standard input shared by the CLI: terminal detection, and moving a watched stdin out of children's reach."""

from __future__ import annotations

import os
import sys


def stdin_is_console():
    """Whether stdin is an interactive console a prompt can wait on.

    ``isatty()`` alone is not enough on Windows: the ``NUL`` device is a character device, so a
    command run with stdin from ``NUL`` (a hook, a script, ``subprocess.DEVNULL``) reports a tty
    and ``getpass`` then waits on a console that does not exist. Only a handle the console API
    accepts is one.
    """
    stream = sys.stdin
    if stream is None or not stream.isatty():
        return False
    if os.name != "nt":
        return True
    try:
        import ctypes
        import msvcrt

        mode = ctypes.c_uint32()
        handle = msvcrt.get_osfhandle(stream.fileno())
        return bool(ctypes.windll.kernel32.GetConsoleMode(handle, ctypes.byref(mode)))
    except (OSError, ValueError, AttributeError):
        return False


def detach_stdin():
    """Move stdin to a private descriptor, leave ``os.devnull`` in its place, return the private stream.

    A thread that waits on stdin while the process starts children calls this first. A child started
    without ``stdin=`` inherits standard input, and on Windows such a child can block at startup while a
    synchronous read is pending on that pipe
    (``docs/wiki/windows/a-child-hangs-on-a-watched-stdin-pipe.md``). ``os.dup`` returns a
    non-inheritable descriptor, so no child receives the pipe.

    ``sys.stdin`` itself is returned only when nothing was moved. Once the null device is in place the
    private stream is returned whatever happens next, since ``sys.stdin`` would then read as closed.
    """
    private = stream = null = None
    try:
        fd = sys.stdin.fileno()
        private = os.dup(fd)
        stream = open(private, "r", encoding=sys.stdin.encoding, errors=sys.stdin.errors)
        null = os.open(os.devnull, os.O_RDONLY)
        os.dup2(null, fd)
    except (AttributeError, OSError, ValueError):
        if stream is not None:
            stream.close()
        elif private is not None:
            os.close(private)
        return sys.stdin
    finally:
        if null is not None:
            os.close(null)
    if os.name == "nt" and fd == 0:
        _point_std_input_handle_at(fd)
    return stream


def _point_std_input_handle_at(fd):
    """Set the Win32 standard input handle, which ``subprocess`` passes on when ``stdin`` is ``None``.

    The C runtime's ``dup2`` updates it for console programs only, so it is set here explicitly. When
    that fails the handle is cleared, so no child is given a closed one, and the failure is reported on
    stderr. Never raises.
    """
    try:
        import ctypes
        import msvcrt
        from ctypes import wintypes

        set_std_handle = ctypes.windll.kernel32.SetStdHandle
        set_std_handle.argtypes = [wintypes.DWORD, wintypes.HANDLE]
        set_std_handle.restype = wintypes.BOOL
        std_input = wintypes.DWORD(-10)  # STD_INPUT_HANDLE
        try:
            if set_std_handle(std_input, msvcrt.get_osfhandle(fd)):
                return
        except OSError:
            pass
        outcome = "it was cleared" if set_std_handle(std_input, None) else "it could not be cleared either"
    except Exception:  # noqa: BLE001 - the watcher must still start
        outcome = "it was left as it was"
    try:
        sys.stderr.write("warning: the standard input handle could not be set to the null device; {}. "
                         "A program started by this command may not start.\n".format(outcome))
    except (AttributeError, OSError, ValueError):
        pass
