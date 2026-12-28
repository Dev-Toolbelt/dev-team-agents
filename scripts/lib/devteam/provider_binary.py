"""How to launch a provider CLI: the one resolver for the probe, the sign-in check and the run.

The walk over PATH is done here on every platform, never by ``shutil.which`` alone, because the
project folder may be an untrusted clone and a run starts the tool outside the project's own
bounds. Before any lookup a PATH entry is skipped when it is empty or relative, is the current
folder, or lies inside a folder in ``avoid`` (the run folder). Each is compared by text (the
literal and the real path, ``fs.realpath``: junctions, symlinks, 8.3 names, mapped drives) and by
identity (``st_dev``/``st_ino`` of the entry and each parent, which catches another letter case,
Unicode form or ``/System/Volumes/Data`` on macOS); an entry that cannot be resolved is skipped.
A hit whose real path is inside an ``avoid`` folder (a symlink into the project) or whose folder is
the current folder is refused too, for the ``.exe``, the shim target and ``node.exe`` alike.
``with_filtered_path`` gives the child the same kept entries, so ``#!/usr/bin/env node`` cannot
find a planted ``node`` either. Limit: an ``avoid`` folder that contains the home folder (home
itself, an ancestor, a root that holds it) is ignored, because it would also hold the user's own
tool folders (``%APPDATA%\\npm``, ``~/.local/bin``); the current folder itself is still skipped. A
project at another drive root or a share root keeps the filter. A provider CLI installed only inside
the project is therefore never used.

On POSIX the lookup in each kept entry is ``shutil.which``. On Windows an npm install leaves no
``.exe`` on PATH, only an extensionless POSIX script, ``<name>.cmd`` and ``<name>.ps1``:
``CreateProcess`` appends only ``.exe`` to a bare name, and running the ``.cmd`` would hand every
argument to ``cmd.exe``, which reinterprets ``% & "`` and newlines in prompts and settings and cuts
the line at 8191 characters. So on Windows ``<name>.exe`` wins; a ``<name>.cmd`` is only *read*
(npm's cmd-shim format) and resolved to the program it starts, an ``.exe`` or a script (``.js``,
``.cjs``, ``.mjs`` or an extensionless node script) run by an absolute ``node.exe``. The
extensionless file and the ``.ps1`` are never taken.
"""

from __future__ import annotations

import ntpath
import os
import posixpath
import re
import shutil
import sys

from . import nocwd

NOT_FOUND = "not-found"
UNSUPPORTED = "unsupported-launcher"

#: A real cmd-shim is about 1 KB; a longer file is not one.
SHIM_MAX_BYTES = 16384

_DP0 = r"(?:%dp0%|%~dp0)"
_EXE_LINE = re.compile(r'^@?"' + _DP0 + r'\\([^"%&|<>^]+\.exe)"\s*%\*\s*$', re.IGNORECASE)
_PROG_LINE = re.compile(r'&\s*"%_prog%"\s+"' + _DP0 + r'\\([^"%&|<>^]+)"\s*%\*\s*$', re.IGNORECASE)
_PROG_NODE = re.compile(r'^\s*SET\s+"_prog=node"\s*$', re.IGNORECASE | re.MULTILINE)
#: What a node shim may run: a script by extension, or a bare file (the older opencode layout; current releases ship an .exe).
_NODE_TARGET_EXT = (".js", ".cjs", ".mjs", "")
_HOST_ALIASES = ("localhost", "127.0.0.1", "::1", ".", "?")


class _RealFs:
    """The file system the resolver reads; a test passes anything with ``isfile``, ``realpath`` and ``read`` (``identity`` is optional)."""

    @staticmethod
    def isfile(path):
        return os.path.isfile(path)

    @staticmethod
    def realpath(path):
        return os.path.realpath(path)

    @staticmethod
    def identity(path):
        """``(st_dev, st_ino)``: the same folder under another spelling has the same identity."""
        info = os.stat(path)
        return (info.st_dev, info.st_ino) if info.st_ino else None

    @staticmethod
    def read(path, limit):
        """Up to ``limit`` bytes of the file, or None when it is longer or cannot be read."""
        try:
            with open(path, "rb") as stream:
                data = stream.read(limit + 1)
        except OSError:
            return None
        return data if len(data) <= limit else None


def is_windows(platform=None):
    return (platform or sys.platform).startswith("win")


def is_absolute(path, platform=None):
    if is_windows(platform):
        return _win_absolute(path)
    return posixpath.isabs(path)


def _win_absolute(path):
    drive, rest = ntpath.splitdrive(path)
    return bool(drive) and rest[:1] in ("\\", "/")


def _win_alias(path):
    """A Windows path without the spellings that name the same place: ``\\\\?\\``, ``\\\\localhost\\c$``, trailing dots."""
    text = path.replace("/", "\\")
    lowered = text.lower()
    if lowered.startswith("\\\\?\\unc\\"):
        text = "\\\\" + text[8:]
    elif lowered.startswith(("\\\\?\\", "\\\\.\\")):
        text = text[4:]
    parts = text.split("\\")
    if len(parts) > 3 and not parts[0] and not parts[1] and parts[2].lower() in _HOST_ALIASES:
        share = parts[3]
        if len(share) == 2 and share[1] == "$" and share[0].isalpha():
            parts = [share[0] + ":"] + parts[4:]
            if len(parts) == 1:
                parts.append("")
    cleaned = [p if p in ("", ".", "..") or p.endswith(":") else (p.rstrip(". ") or p) for p in parts]
    return "\\".join(cleaned)


def _norm(path, win=True):
    if not win:
        return posixpath.normpath(path)
    return ntpath.normcase(ntpath.normpath(_win_alias(path)))


def _within(path, folder, win=True):
    sep = "\\" if win else "/"
    path, folder = _norm(path, win), _norm(folder, win).rstrip(sep)
    return path == folder or path.startswith(folder + sep)


def _spellings(path, fs):
    """``[path, realpath(path)]``, or None when it cannot be resolved."""
    try:
        return [path, fs.realpath(path)]
    except (OSError, ValueError, RuntimeError, TypeError):
        return None


def _forms(path, fs, win):
    """The literal and the real spelling of ``path``, normalized, or None when it cannot be resolved."""
    spelled = _spellings(path, fs)
    return None if spelled is None else {_norm(item, win) for item in spelled}


def _identity(fs, path):
    """``(device, inode)`` of the folder or file, or None when the file system cannot say (a test seam may lack it)."""
    read = getattr(fs, "identity", None)
    if read is None:
        return None
    try:
        return read(path)
    except (OSError, ValueError, TypeError):
        return None


def _chain(path, win):
    """``path`` and each of its parents, nearest first."""
    module = ntpath if win else posixpath
    current = path
    while current:
        yield current
        parent = module.dirname(current)
        if not parent or parent == current:
            return
        current = parent


def _home_forms(home, fs, win):
    try:
        folder = home if home is not None else os.path.expanduser("~")
    except (OSError, RuntimeError):
        return None
    if not folder or folder == "~":
        return None
    spelled = _spellings(folder, fs)
    return None if spelled is None else (folder, spelled)


class _Filter:
    """Which PATH entries and hits are the run folder or the current folder, by text and by identity.

    Text (``_forms``) catches the spellings a path has on its own; identity (``st_dev``, ``st_ino``
    of the entry and each of its parents) catches the ones only the file system knows: another
    letter case, composed or decomposed Unicode, ``/System/Volumes/Data`` on macOS.
    """

    def __init__(self, cwd, avoid, fs, win, home):
        self.fs, self.win = fs, win
        spelled = _spellings(cwd, fs) if cwd else None
        self.here = {_norm(item, win) for item in spelled} if spelled else None
        self.here_id = _identity(fs, cwd) if cwd else None
        wide_forms, wide_ids = set(), set()
        found = _home_forms(home, fs, win)
        if found is not None:
            folder, spelled_home = found
            wide_forms = {_norm(item, win) for item in spelled_home}
            wide_ids = {_identity(fs, part) for item in spelled_home for part in _chain(item, win)} - {None}
        self.avoided = []
        for folder in avoid:
            if not folder:
                continue
            spelled_avoid = _spellings(folder, fs) or [folder]
            forms = {_norm(item, win) for item in spelled_avoid}
            ident = _identity(fs, folder)
            # A folder that contains the home folder would also drop the user's own tool folders.
            if any(_within(h, f, win) for h in wide_forms for f in forms) or (ident is not None and ident in wide_ids):
                continue
            self.avoided.append((forms, ident))
        self.avoid_ids = {ident for _, ident in self.avoided if ident is not None}

    def _inside_avoid(self, spelled, forms):
        win = self.win
        if any(_within(e, a, win) for e in forms for group, _ in self.avoided for a in group):
            return True
        if self.avoid_ids:
            return any(_identity(self.fs, part) in self.avoid_ids for item in spelled for part in _chain(item, win))
        return False

    def entry_blocked(self, entry):
        """True for an entry that is the current folder or lies inside the run folder, or cannot be resolved."""
        spelled = _spellings(entry, self.fs)
        if spelled is None:
            return True
        forms = {_norm(item, self.win) for item in spelled}
        if self.here and forms & self.here:
            return True
        if self.here_id is not None and any(_identity(self.fs, item) == self.here_id for item in spelled):
            return True
        return self._inside_avoid(spelled, forms)

    def hit_blocked(self, path):
        """The same test for a program that was found: its real path or its folder is a refused place."""
        spelled = _spellings(path, self.fs)
        if spelled is None:
            return True
        module = ntpath if self.win else posixpath
        forms = {_norm(item, self.win) for item in spelled}
        folders = [module.dirname(item) for item in spelled]
        if self.here and {_norm(item, self.win) for item in folders} & self.here:
            return True
        if self.here_id is not None and any(_identity(self.fs, item) == self.here_id for item in folders):
            return True
        return self._inside_avoid(spelled, forms)


def current_folder():
    """The current folder, or None when it was deleted or cannot be read."""
    try:
        return os.getcwd()
    except OSError:
        return None


def _path_entries(path, cwd, avoid, fs, win=True, home=None):
    """The directories of a PATH worth searching, in order (the one filter every launch goes through)."""
    gate = _Filter(cwd, avoid, fs, win, home)
    kept = []
    for raw in (path or "").split(";" if win else ":"):
        # Every quote goes before the filter, as in the opencode plugin: `C:\"Program Files"\x` is one folder.
        entry = raw.strip().replace('"', "") if win else raw
        if not entry or not (_win_absolute(entry) if win else posixpath.isabs(entry)):
            continue
        if gate.entry_blocked(entry):
            continue
        kept.append(entry)
    return kept, gate


def exe_search(environ, avoid=(), win=True, cwd=None, fs=None, home=None):
    """``(hits, blocked)`` for a caller with its own preference among hits, such as ``devteam.shells``.

    ``hits(name)`` yields every ``<name>.com`` or ``<name>.exe`` (what starts without a shell) on
    ``environ``'s PATH that passes the launch filter, in PATH order; ``blocked(path)`` applies the
    same refusal to a program found another way. ``win`` False reads the PATH as a POSIX one (an
    MSYS or Cygwin Python).
    """
    platform = "win32" if win else "linux"
    win, fs, entries, gate = _setup(platform, None, environ, cwd, avoid, fs, home)
    join = ntpath.join if win else posixpath.join

    def hits(name):
        for folder in entries:
            for extension in (".com", ".exe"):  # PATHEXT's own order
                found = join(folder, name + extension)
                if fs.isfile(found) and not gate.hit_blocked(found):
                    yield found

    return hits, gate.hit_blocked


def _shim_target(shim_dir, text, entries, fs, gate):
    """The launch prefix a cmd-shim's last line stands for, or None when it is not a shape we run."""
    lines = [line for line in text.replace("\r\n", "\n").split("\n") if line.strip()]
    if not lines:
        return None
    last = lines[-1].strip()
    exe = _EXE_LINE.match(last)
    match = exe or _PROG_LINE.search(last)
    if not match:
        return None
    relative = match.group(1)
    if not exe and ntpath.splitext(ntpath.basename(relative))[1].lower() not in _NODE_TARGET_EXT:
        return None
    if ntpath.splitdrive(relative)[0] or relative.startswith(("\\", "/")):
        return None
    target = ntpath.join(shim_dir, relative)
    if not _within(fs.realpath(target), fs.realpath(shim_dir)) or not _within(target, shim_dir):
        return None
    if not fs.isfile(target) or gate.hit_blocked(target):
        return None
    if exe:
        return [target]
    if not _PROG_NODE.search(text):
        return None
    for folder in [shim_dir] + entries:
        node = ntpath.join(folder, "node.exe")
        if fs.isfile(node) and not gate.hit_blocked(node):
            return [node, target]
    return None


def _resolve_windows(name, entries, fs, gate):
    unsupported = False
    for folder in entries:
        exe = ntpath.join(folder, name + ".exe")
        if fs.isfile(exe):
            if gate.hit_blocked(exe):
                continue
            return [exe], None
        shim = ntpath.join(folder, name + ".cmd")
        if not fs.isfile(shim):
            continue
        data = fs.read(shim, SHIM_MAX_BYTES)
        prefix = (_shim_target(folder, data.decode("utf-8", "replace"), entries, fs, gate)
                  if data is not None else None)
        if prefix:
            return prefix, None
        unsupported = True
    return None, UNSUPPORTED if unsupported else NOT_FOUND


def _resolve_posix(name, entries, gate):
    for folder in entries:
        found = shutil.which(name, path=folder)
        # A symlink in an outside folder that points into the run folder is the same planted file.
        if found and not gate.hit_blocked(found):
            return [found], None
    return None, NOT_FOUND


def _setup(platform, path, environ, cwd, avoid, fs, home):
    win = is_windows(platform)
    fs = fs or _RealFs
    env = os.environ if environ is None else environ
    if path is None:
        path = next((value for key, value in env.items() if (key.upper() if win else key) == "PATH"),
                    "" if win else os.defpath)
    here = current_folder() if cwd is None else cwd
    entries, gate = _path_entries(path, here, tuple(avoid), fs, win, home)
    return win, fs, entries, gate


def resolve(name, platform=None, path=None, environ=None, cwd=None, avoid=(), fs=None, home=None):
    """``(prefix, failure)``: the argv prefix that launches ``name`` (``[exe]`` or ``[node_exe, script]``).

    ``failure`` is None, ``NOT_FOUND`` or ``UNSUPPORTED`` (a Windows ``.cmd`` that was found but is
    not a launcher this module can resolve and no later directory has an ``.exe``). The prefix is
    always absolute. ``platform``, ``path``, ``environ``, ``cwd`` (the current folder, never
    searched; None means the process's own, and a deleted one counts as none), ``avoid`` (folders
    whose PATH entries are skipped; see the module docstring for the home-folder limit), ``fs`` and
    ``home`` are test seams.
    """
    win, fs, entries, gate = _setup(platform, path, environ, cwd, avoid, fs, home)
    if win:
        return _resolve_windows(name, entries, fs, gate)
    return _resolve_posix(name, entries, gate)


def with_filtered_path(env, avoid=(), platform=None, cwd=None, fs=None, home=None):
    """A copy of ``env`` whose PATH holds only the entries ``resolve`` would search, in their order.

    The launcher is not the only program a run starts: ``#!/usr/bin/env node`` finds ``node`` through
    this PATH, and a ``node`` planted in the project must not be found. One PATH key is kept, whatever
    the case of the name on Windows.
    """
    win = is_windows(platform)
    env = nocwd.user_env(env)  # a provider runs the user's commands
    keys = [key for key in env if (key.upper() if win else key) == "PATH"]
    result = {key: value for key, value in env.items() if key not in keys}
    if not keys:
        return result
    here = current_folder() if cwd is None else cwd
    entries, _ = _path_entries(env[keys[0]], here, tuple(avoid), fs or _RealFs, win, home)
    result[keys[0]] = (";" if win else ":").join(entries)
    return result
