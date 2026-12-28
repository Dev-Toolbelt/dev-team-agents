"""Which ``bash`` to run a shell script with.

On POSIX it is whatever ``bash`` is on PATH. On Windows a bare ``bash`` is a trap: Windows
ships ``System32\\bash.exe``, the WSL launcher, which runs the script inside a Linux
distribution (or prints that none is installed) rather than in Git Bash, and whose children a
``taskkill /T`` of the launcher does not reach. The Microsoft Store alias under
``WindowsApps`` is the same kind of stub. So on Windows only an absolute Git Bash is used.

PATH is walked here, not by ``shutil.which``, which on Windows may look in the current folder first
and stops at one hit: a ``bash.exe`` or ``git.exe`` shipped by a cloned project must be neither run
nor allowed to hide the real one behind it. The filter is ``provider_binary``'s.
"""

from __future__ import annotations

import ntpath
import os
import posixpath
import shutil
import sys

from . import provider_binary

_WSL_STUBS = ("\\windows\\system32\\", "\\windowsapps\\")
_GIT_BASH_DEFAULTS = (
    ("ProgramFiles", "Git", "bin", "bash.exe"),
    ("ProgramFiles(x86)", "Git", "bin", "bash.exe"),
    # The 64-bit Program Files as seen from a 32-bit process, whose ProgramFiles is the x86 one.
    ("ProgramW6432", "Git", "bin", "bash.exe"),
    ("LOCALAPPDATA", "Programs", "Git", "bin", "bash.exe"),
)


def is_windows():
    return sys.platform.startswith(("win", "msys", "cygwin"))


def _is_absolute(path):
    """A drive, UNC or extended path, or an MSYS/Cygwin ``/…`` one; never relative to the cwd."""
    return ntpath.isabs(path) or path.startswith("/")


def _is_wsl_stub(path):
    norm = path.replace("/", "\\").lower()
    return any(stub in norm for stub in _WSL_STUBS)


#: Folders Git for Windows puts ``git.exe`` in, relative to its install root. Its installer adds
#: ``cmd`` to PATH, never ``bin``, so ``bash`` is usually not on PATH while ``git`` is.
_GIT_EXE_DIRS = (("cmd",), ("bin",), ("mingw64", "bin"), ("mingw32", "bin"))


def _bash_beside_git(git, isfile):
    """``<root>\\bin\\bash.exe`` of the Git for Windows that ``git`` belongs to, or None.

    Any ``git.exe`` in one of these layouts qualifies, so a ``bash.exe`` beside a Cygwin or MSYS2
    ``git`` in a ``bin`` folder is taken too; both run the installers as Git Bash does.
    """
    if not _is_absolute(git) or _is_wsl_stub(git):
        return None
    folder = ntpath.dirname(git)
    for parts in _GIT_EXE_DIRS:
        root = folder
        matched = True
        for part in reversed(parts):
            if ntpath.basename(root).lower() != part:
                matched = False
                break
            root = ntpath.dirname(root)
        if matched and root:
            join = posixpath.join if root.startswith("/") else ntpath.join
            candidate = join(root, "bin", "bash.exe")
            if isfile(candidate) and not _is_wsl_stub(candidate):
                return candidate
    return None


def _repositories_of(folder):
    """Every folder at or above ``folder`` that holds a ``.git`` entry: a nested clone's outer one too."""
    current = os.path.abspath(folder)
    while True:
        if os.path.exists(os.path.join(current, ".git")):
            yield current
        parent = os.path.dirname(current)
        if parent == current:
            return
        current = parent


def avoided_folders(avoid):
    """``avoid`` plus every repository around each of its folders: what a lookup for a project stays out of."""
    folders = [str(folder) for folder in avoid if folder]
    return folders + [root for folder in folders for root in _repositories_of(folder)]


def _path_search(which, environ, avoid, platform, cwd, fs, home):
    """``(hits, blocked)`` as ``provider_binary.exe_search``; a ``which`` seam gives one hit, unfiltered."""
    if which is not None:
        def hits(name):
            found = which(name)
            if found:
                yield found

        return hits, lambda path: False
    folders = avoided_folders(avoid)
    # An MSYS or Cygwin Python sees a ``:``-separated PATH of ``/c/...`` entries.
    win = not (platform or sys.platform).startswith(("msys", "cygwin"))
    return provider_binary.exe_search(environ, folders, win, cwd, fs, home)


#: Where `find_git_bash` looks, for an error message that says so.
GIT_BASH_SEARCH = (
    "bash on PATH (not WSL's launcher), bin\\bash.exe beside the git.exe on PATH, and "
    "Git\\bin\\bash.exe under %ProgramFiles%, %ProgramFiles(x86)%, %ProgramW6432% and %LOCALAPPDATA%\\Programs; "
    "PATH entries in the current folder or the project are skipped"
)
#: The hint of every "Git Bash is required" error.
GIT_BASH_HINT = "Looked for {}. Install Git for Windows (or put its cmd or bin folder on PATH) and retry.".format(
    GIT_BASH_SEARCH
)


def _wrapper_of(bash, isfile):
    """``<root>\\bin\\bash.exe`` for a ``<root>\\usr\\bin\\bash.exe`` that has one, else ``bash``.

    Started directly, the ``usr\\bin`` one does not put the MSYS tools on PATH, so from
    PowerShell or cmd a script finds no ``cat``, and its ``bash`` is WSL's. The ``bin`` one does.
    """
    folder = ntpath.dirname(bash)
    usr = ntpath.dirname(folder)
    names = (ntpath.basename(bash), ntpath.basename(folder), ntpath.basename(usr))
    if tuple(n.lower() for n in names) != ("bash.exe", "bin", "usr"):
        return bash
    root = ntpath.dirname(usr)
    join = posixpath.join if root.startswith("/") else ntpath.join
    candidate = join(root, "bin", "bash.exe")
    return candidate if isfile(candidate) else bash


def find_git_bash(which=None, environ=None, isfile=os.path.isfile, avoid=(), platform=None, cwd=None,
                  fs=None, home=None):
    """An absolute Git Bash, or None. Never WSL's launcher or the Store alias.

    ``avoid`` holds the project folder(s): nothing on PATH inside them, or inside their repository,
    is used. A folder that contains the home folder is not filtered, and the default install folders
    never are. ``which``, ``platform``, ``cwd``, ``fs`` and ``home`` are test seams.

    ``findGitBash`` in ``opencode/plugin/dev-team-agents.ts`` ports this; ``tests/fixtures/git_bash_resolution.json`` pins both.
    """
    environ = os.environ if environ is None else environ
    hits, blocked = _path_search(which, environ, avoid, platform, cwd, fs, home)

    def is_usable_wrapper(path):
        return isfile(path) and not blocked(path)

    for found in hits("bash"):
        # A ``.bat`` or ``.cmd`` (only a ``which`` seam can give one) cannot be started without a shell.
        if _is_absolute(found) and not _is_wsl_stub(found) and not found.lower().endswith((".bat", ".cmd")):
            return _wrapper_of(found, is_usable_wrapper)
    for git in hits("git"):
        beside_git = _bash_beside_git(git, isfile)
        if beside_git and not blocked(beside_git):
            return beside_git
    for parts in _GIT_BASH_DEFAULTS:
        base = environ.get(parts[0])
        if base:
            candidate = ntpath.join(base, *parts[1:])  # always a Windows path
            if _is_absolute(candidate) and isfile(candidate):
                return candidate
    return None


def bash_path(windows=None, which=None, environ=None, isfile=os.path.isfile, avoid=(), **seams):
    """The ``bash`` to run a script with, or None when there is none to use (``avoid``: Windows only)."""
    windows = is_windows() if windows is None else windows
    if not windows:
        which = shutil.which if which is None else which
        return which("bash")
    return find_git_bash(which=which, environ=environ, isfile=isfile, avoid=avoid, **seams)
