"""``devteam process list`` and ``devteam process stop`` (ADR-0125, ``docs/specs/teardown.md`` § C).

A process is attributed by its working directory only, never by port or name. The read is fail
closed: what cannot be proved (another user's process, a recreated folder, an unreadable
directory) is left out. ``stop`` sends SIGTERM to single PIDs, never a group and never SIGKILL,
and compares each process with what was listed right before the signal.

Linux reads ``/proc``; macOS reads ``lsof`` and ``ps``; every other platform is reported as not
checked. Environments are never read.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from datetime import datetime, timezone

from . import docker
from .errors import DevteamError, EnvError, UsageError
from .git_read import clean

DEADLINE = 20.0
READ_TIMEOUT = 10.0
STOP_WAIT = 5.0
POLL = 0.1
MAX_PROCESSES = 200
COMMAND_LIMIT = 300
PROC = "/proc"

_PROCESS_ARG = re.compile(r"(\d{1,10}):([0-9a-f]{64})\Z")
# A flag's value is redacted whatever its length: `clean_line` needs six characters, so that prose
# survives, but this text is always a command line. A password may start with `-`; other values may not, so
# a bare `--token --watch` keeps the next flag.
_PASSWORD_FLAG = r"--?[a-z0-9_-]*(?:password|passwd|passphrase|requirepass)"
_SECRET_NAMES = r"--?[a-z0-9_-]*(?:token|secret|api[-_]?key|access[-_]?key|private[-_]?key|credentials?|auth)"
# In one joined string a value's end is unknown, so it runs to the next flag.
_REST = r"(?:\s+(?!-)\S+)*"
_JOINED_SECRETS = (
    re.compile(r"(?i)((?:^|\s)" + _PASSWORD_FLAG + r"(?:\s+|=))\S+" + _REST),
    re.compile(r"(?i)((?:^|\s)" + _SECRET_NAMES + r"(?:\s+|=))(?!-)\S+" + _REST),
)
_ONE_FLAG = re.compile(r"(?is)(?:(" + _PASSWORD_FLAG + r")|" + _SECRET_NAMES + r")(=.*)?\Z")

_AGENTS = frozenset({"claude", "claude-code", "codex", "opencode"})
_EDITORS = frozenset({
    "code", "code-insiders", "codium", "vscodium", "cursor", "cursor-agent", "windsurf", "zed", "vim", "nvim", "vi",
    "view", "vimdiff", "emacs", "emacsclient", "nano", "hx", "helix", "micro", "subl", "sublime_text", "kate", "gedit",
    "idea", "pycharm", "webstorm", "phpstorm", "goland", "rubymine", "clion", "rider", "datagrip", "rustrover",
    "fleet", "xcode", "xed", "code-server", "openvscode-server",
})
_TERMINALS = frozenset({
    "terminal", "iterm2", "alacritty", "kitty", "wezterm", "wezterm-gui", "wezterm-mux-server", "ghostty", "warp",
    "hyper", "gnome-terminal", "gnome-terminal-server", "konsole", "xterm", "tilix", "foot", "terminator",
    "xfce4-terminal", "tmux", "screen", "zellij", "ssh", "sshd", "ssh-agent", "mosh", "mosh-server", "login",
})
_SHELLS = frozenset({
    "sh", "bash", "zsh", "fish", "dash", "ash", "ksh", "tcsh", "csh", "nu", "pwsh", "powershell", "elvish", "xonsh",
})
_TOOLS = frozenset({"git", "gh", "docker", "docker-compose", "docker-buildx", "devteam", "sudo", "su"})
_INTERPRETER = re.compile(r"(?:node|nodejs|bun|deno|(?:python|pypy|ruby|perl)[0-9.]*)\Z")
_VALUE_FLAGS = frozenset({"-r", "--require", "--import", "--loader", "--experimental-loader", "-W", "-X", "-I"})
_PYTHON = re.compile(r"(?:python|pypy)[0-9.]*\Z")   # its `-I` takes no value
_SCRIPT_EXT = re.compile(r"\.(?:exe|js|cjs|mjs|ts|py|rb|pl|sh)\Z")
_SCRIPT_PATHS = (
    (re.compile(r"/(?:@anthropic-ai/claude-code|@openai/codex|opencode-ai|claude/versions)/"), "agent"),
    (re.compile(r"/\.(?:vscode|cursor|windsurf)-server(?:-insiders)?/"), "editor"),
    (re.compile(r"/(?:Claude|Codex)\.app/"), "agent"),
    (re.compile(r"/(?:Visual Studio Code[^/]*|Cursor|Windsurf|Zed|Xcode|Sublime Text|IntelliJ IDEA[^/]*|PyCharm[^/]*"
                r"|WebStorm|PhpStorm|GoLand)\.app/"), "editor"),
)
_SYSTEM_PREFIXES = ("/System/", "/usr/libexec/", "/usr/sbin/", "/sbin/")
# A macOS framework Python (Homebrew, python.org, the command line tools) runs from a `Python.app` of its own.
# Only that exact layout, and only outside another `.app`: a GUI app that bundles Python stays excluded.
_FRAMEWORK_PYTHON = re.compile(
    r"/Python[0-9]*\.framework/Versions/[^/]+/Resources/Python\.app/Contents/MacOS/Python[0-9.]*\Z")


class Unavailable(Exception):
    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


class Proc:
    """One process as read; ``cwd`` is ``None`` when it was not (or could not be) read."""

    def __init__(self, pid, ppid=0, ruid=-1, euid=-1, **fields):
        self.pid, self.ppid, self.ruid, self.euid = pid, ppid, ruid, euid
        self.started = fields.get("started")      # ISO 8601 UTC, to the second
        self.ticks = fields.get("ticks")          # finer start mark where the platform has one
        self.cwd = fields.get("cwd")
        self.deleted = fields.get("deleted", False)   # the platform says the folder was removed
        self.dev = fields.get("dev")
        self.ino = fields.get("ino")
        self.exe = fields.get("exe") or ""
        self.argv = list(fields.get("argv") or [])
        self.command = fields.get("command") or " ".join(self.argv)
        self.zombie = fields.get("zombie", False)
        self.service = fields.get("service", False)   # a system service or a container (Linux)

    def state(self):
        """What must not change between the listing and the signal."""
        return (self.ruid, self.euid, self.started, self.ticks, self.cwd, self.deleted, self.dev, self.ino,
                self.exe, self.command)


# ── classification ───────────────────────────────────────────────────────────

def _bare(path):
    name = os.path.basename(path.rstrip("/")).lstrip("-").rstrip(":").lower()
    return _SCRIPT_EXT.sub("", name)


def _script(argv):
    """The script or module an interpreter runs, else ``None``."""
    args = iter(argv[1:])
    for arg in args:
        if arg == "-m":
            return next(args, None)
        if arg in ("-c", "-e", "--eval", "-p", "--print"):
            return None
        if arg in _VALUE_FLAGS and not (arg == "-I" and _PYTHON.match(_bare(argv[0]))):
            next(args, None)
        elif not arg.startswith("-") and not (arg == "run" and _bare(argv[0]) in ("bun", "deno")):
            return arg
    return None


def _kind_of(name):
    for kind, names in (("agent", _AGENTS), ("editor", _EDITORS), ("terminal", _TERMINALS), ("shell", _SHELLS),
                        ("tool", _TOOLS)):
        if name in names:
            return kind
    return None


def classify(proc):
    """``agent``, ``editor``, ``terminal``, ``shell``, ``tool``, or ``None`` for an ordinary process."""
    paths = [p for p in (proc.exe, proc.argv[0] if proc.argv else "") if p]
    names = [_bare(p) for p in paths]
    if any(_INTERPRETER.match(n) for n in names):
        script = _script(proc.argv)
        if script:
            paths.append(script)
            names.append(_bare(script))
            if script.replace("\\", "/").endswith("devteam/cli.py"):
                return "tool"
    for name in names:
        kind = _kind_of(name)
        if kind:
            return kind
    for pattern, kind in _SCRIPT_PATHS:
        if any(pattern.search(p) for p in paths):
            return kind
    return None


def _in_app_bundle(path):
    found = _FRAMEWORK_PYTHON.search(path)
    return ".app/" in (path[:found.start()] if found else path)


def _machine_executable(proc):
    paths = [proc.exe] + proc.argv[:1]
    return proc.service or any(p.startswith(_SYSTEM_PREFIXES) or _in_app_bundle(p) for p in paths if p)


def _chain(table, pid):
    """``pid`` and its ancestors, nearest first."""
    seen = []
    while pid in table and pid not in seen:
        seen.append(pid)
        pid = table[pid].ppid
    return seen


def _caller_pid():
    return os.getpid()


def _own_tree(table):
    """The caller, its ancestors and every descendant of its nearest agent ancestor."""
    me = _caller_pid()
    chain = _chain(table, me)
    out = set(chain) | {me}
    agent = next((pid for pid in chain if pid != me and classify(table[pid]) == "agent"), None)
    for pid, proc in table.items():
        ancestors = _chain(table, pid)
        # Our own helpers (lsof, ps, git) are children of the caller.
        if (agent is not None and agent in ancestors) or proc.ppid == os.getpid():
            out.add(pid)
    return out


def _hosted(table, pid):
    """Whether an agent or editor started ``pid`` with no shell in between."""
    for ancestor in _chain(table, pid)[1:]:
        kind = classify(table[ancestor])
        if kind == "shell":
            return False
        if kind in ("agent", "editor"):
            return True
    return False


def _offerable(table, proc, uid, own):
    return (proc.pid > 1 and proc.ruid == uid and proc.euid == uid and proc.pid not in own and not proc.zombie
            and classify(proc) is None and not _machine_executable(proc) and not _hosted(table, proc.pid))


# ── reading the platform ─────────────────────────────────────────────────────

def _left(deadline):
    left = READ_TIMEOUT if deadline is None else min(READ_TIMEOUT, deadline - time.monotonic())
    if left <= 0:
        raise Unavailable("timeout")
    return left


def _tool(name, fallback):
    return shutil.which(name) or (fallback if os.path.exists(fallback) else None)


def _output(args, deadline, locale="C"):
    env = dict(os.environ, LC_ALL=locale)
    try:
        done = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
                              env=env, timeout=_left(deadline))
    except subprocess.TimeoutExpired:
        raise Unavailable("timeout") from None
    except OSError:
        raise Unavailable("proc_unavailable") from None
    return done.returncode, done.stdout.decode("utf-8", "replace")


_LSOF_ESCAPE = re.compile(rb"\\(x[0-9a-fA-F]{2}|[\\bfnrt])")
_LSOF_PLAIN = {b"\\": b"\\", b"b": b"\b", b"f": b"\f", b"n": b"\n", b"r": b"\r", b"t": b"\t"}


def _unescape(name):
    def one(match):
        code = match.group(1)
        return bytes([int(code[1:], 16)]) if code[:1] == b"x" else _LSOF_PLAIN[code]
    return _LSOF_ESCAPE.sub(one, name.encode("utf-8", "replace")).decode("utf-8", "replace")


def parse_lsof(text):
    """``{pid: {cwd, dev, ino}}`` from ``lsof -FpnDi`` output."""
    out, current = {}, None
    for line in text.splitlines():
        tag, value = line[:1], line[1:]
        if tag == "p" and value.isdigit():
            current = out.setdefault(int(value), {})
        elif current is None:
            continue
        elif tag == "n":
            current["cwd"] = _unescape(value)
        elif tag == "D":
            try:
                current["dev"] = int(value, 16)
            except ValueError:
                pass
        elif tag == "i" and value.isdigit():
            current["ino"] = int(value)
    return out


def _mac_started(text):
    try:
        local = time.strptime(" ".join(text), "%a %b %d %H:%M:%S %Y")
    except ValueError:
        return None
    return datetime.fromtimestamp(time.mktime(local), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class MacReader:
    source = "lsof"

    def __init__(self):
        self.lsof = _tool("lsof", "/usr/sbin/lsof")
        if not self.lsof:
            raise Unavailable("lsof_missing")
        self.ps = _tool("ps", "/bin/ps") or "ps"

    def _ps(self, select, columns, deadline):
        code, text = _output([self.ps] + select + ["-ww", "-o", columns], deadline)
        rows = {}
        for line in text.splitlines():
            parts = line.strip().split(None, 1)
            if len(parts) == 2 and parts[0].isdigit():
                rows[int(parts[0])] = parts[1]
        return code, rows

    def _read(self, pid, deadline):
        select = ["-ax"] if pid is None else ["-p", str(pid)]
        code, base = self._ps(select, "pid=,ppid=,ruid=,uid=,stat=,lstart=", deadline)
        if pid is None and (code != 0 or not base):
            raise Unavailable("proc_unavailable")
        comm_code, comms = self._ps(select, "pid=,comm=", deadline)
        command_code, commands = self._ps(select, "pid=,command=", deadline)
        if pid is None and (comm_code != 0 or command_code != 0 or not comms or not commands):
            raise Unavailable("proc_unavailable")
        cwd_args = [self.lsof, "-w", "-a", "-u", str(os.getuid()), "-d", "cwd", "-FpnDi"]
        if pid is not None:
            cwd_args[3:3] = ["-p", str(pid)]
        code, text = _output(cwd_args, deadline, locale="en_US.UTF-8")
        cwds = parse_lsof(text)
        if pid is None and code != 0 and not cwds:
            raise Unavailable("proc_unavailable")
        table = {}
        for found, row in base.items():
            fields = row.split()
            exe = comms.get(found, "").strip()
            if len(fields) < 9 or not exe:   # without its executable a process cannot be classified
                continue
            command = commands.get(found, "").strip()
            rest = command[len(exe):] if exe and command.startswith(exe) else " ".join(command.split()[1:])
            table[found] = Proc(found, int(fields[0]), int(fields[1]), int(fields[2]), zombie=fields[3].startswith("Z"),
                                started=_mac_started(fields[4:9]), exe=exe, argv=[exe] + rest.split(),
                                command=command, **cwds.get(found, {}))
        return table

    def table(self, deadline):
        return self._read(None, deadline)

    def one(self, pid, deadline):
        return self._read(pid, deadline).get(pid)

    def ports(self, pids, deadline):
        code, text = _output([self.lsof, "-w", "-nP", "-a", "-u", str(os.getuid()), "-iTCP", "-sTCP:LISTEN", "-Fpn"],
                             deadline)
        if code != 0 and not text:
            return None if code != 1 else {pid: [] for pid in pids}
        out, current = {pid: set() for pid in pids}, None
        for line in text.splitlines():
            if line[:1] == "p":
                current = int(line[1:]) if line[1:].isdigit() else None
            elif line[:1] == "n" and current in out:
                port = line.rsplit(":", 1)[-1]
                if port.isdigit():
                    out[current].add(int(port))
        return {pid: sorted(found) for pid, found in out.items()}


def _read_text(path):
    with open(path, "rb") as handle:
        return handle.read().decode("utf-8", "replace")


class LinuxReader:
    source = "proc"

    def __init__(self):
        try:
            os.readlink("{}/self/cwd".format(PROC))
            boot = next(line for line in _read_text("{}/stat".format(PROC)).splitlines() if line.startswith("btime "))
            self.boot = int(boot.split()[1])
            self.hz = os.sysconf("SC_CLK_TCK")
        except (OSError, StopIteration, ValueError, IndexError):
            raise Unavailable("proc_unavailable") from None
        self.namespace = self._link("self/ns/mnt")

    def _link(self, name):
        try:
            return os.readlink("{}/{}".format(PROC, name))
        except OSError:
            return None

    def one(self, pid, deadline):
        base = "{}/{}".format(PROC, pid)
        try:
            status = _read_text(base + "/status")
            raw = _read_text(base + "/stat")
            uids = next(line for line in status.splitlines() if line.startswith("Uid:")).split()
            # The name in parentheses may hold spaces and parentheses; the fields start after the last one.
            fields = raw[raw.rindex(")") + 2:].split()
            ppid, ticks = int(fields[1]), int(fields[19])
        except (OSError, StopIteration, ValueError, IndexError):
            return None
        proc = Proc(pid, ppid, int(uids[1]), int(uids[2]), ticks=ticks, zombie=fields[0] == "Z",
                    started=datetime.fromtimestamp(self.boot + ticks // self.hz, timezone.utc)
                    .strftime("%Y-%m-%dT%H:%M:%SZ"))
        try:
            proc.argv = [a for a in _read_text(base + "/cmdline").split("\0") if a]
        except OSError:
            pass
        proc.command = "\0".join(proc.argv)
        proc.exe = (self._link("{}/exe".format(pid)) or "").replace(" (deleted)", "")
        if not proc.exe:
            proc.exe = raw[raw.index("(") + 1:raw.rindex(")")]
        cwd = self._link("{}/cwd".format(pid))
        if cwd and cwd.endswith(" (deleted)") and not os.path.lexists(cwd):
            cwd, proc.deleted = cwd[:-len(" (deleted)")], True
        proc.cwd = cwd
        try:
            groups = _read_text(base + "/cgroup")
        except OSError:
            groups = ""
        service = "/system.slice/" in groups and ".service" in groups
        namespace = self._link("{}/ns/mnt".format(pid))
        proc.service = service or bool(self.namespace and namespace and namespace != self.namespace)
        return proc

    def table(self, deadline):
        try:
            names = os.listdir(PROC)
        except OSError:
            raise Unavailable("proc_unavailable") from None
        table = {}
        for name in names:
            if name.isdigit():
                _left(deadline)
                proc = self.one(int(name), deadline)
                if proc is not None:
                    table[proc.pid] = proc
        return table

    def ports(self, pids, deadline):
        listening, read = {}, False
        for name in ("net/tcp", "net/tcp6"):
            try:
                rows = _read_text("{}/{}".format(PROC, name)).splitlines()[1:]
            except OSError:
                continue
            read = True
            for row in rows:
                fields = row.split()
                if len(fields) > 9 and fields[3] == "0A":
                    listening["socket:[{}]".format(fields[9])] = int(fields[1].rsplit(":", 1)[1], 16)
        if not read:
            return None
        out = {}
        for pid in pids:
            try:
                fds = os.listdir("{}/{}/fd".format(PROC, pid))
            except OSError:
                out[pid] = None
                continue
            links = (self._link("{}/fd/{}".format(pid, fd)) for fd in fds)
            out[pid] = sorted({listening[link] for link in links if link in listening})
        return out


def _platform():
    return sys.platform


def _reader():
    platform = _platform()
    if platform != "darwin" and not platform.startswith("linux"):
        raise Unavailable("unsupported_platform")
    if os.geteuid() == 0:
        raise Unavailable("running_as_root")
    return MacReader() if platform == "darwin" else LinuxReader()


# ── attribution ──────────────────────────────────────────────────────────────

def _folder(proc):
    """``present``, ``gone``, or ``doubt`` for the folder a process works in."""
    try:
        found = os.lstat(proc.cwd)
    except FileNotFoundError:
        return "gone"
    except OSError:
        return "doubt"
    if proc.deleted:
        return "doubt"   # recreated at the same path
    if proc.dev is not None or proc.ino is not None or _platform() == "darwin":
        try:
            found = os.stat(proc.cwd)
        except OSError:
            return "doubt"
        if (proc.dev, proc.ino) != (found.st_dev, found.st_ino):
            return "doubt"
    return "present"


class Partial(dict):
    """Hosts found while another could not be placed: what is here holds, an absent path proves nothing."""

    complete = False


def hosts_in(paths, deadline=None):
    """``{realpath: ["agent"|"editor", ...]}`` for the paths one works in; ``None`` when not checked.

    An agent or editor whose directory cannot be read could be in any path: nothing found then reads as not
    checked, and what was found comes back as :class:`Partial` so those paths still count as in use.
    """
    wanted = {os.path.realpath(str(p)): docker.norm(str(p)) for p in paths}
    deadline = deadline if deadline is not None else time.monotonic() + DEADLINE
    try:
        table = _reader().table(deadline)
    except Unavailable:
        return None
    uid = os.getuid()
    out, unplaced = {}, False
    for proc in table.values():
        if proc.ruid != uid or proc.zombie:
            continue
        kind = classify(proc)
        if kind not in ("agent", "editor"):
            continue
        if not proc.cwd:
            unplaced = True
            continue
        cwd = docker.norm(proc.cwd)
        for real, path in wanted.items():
            if cwd is not None and (cwd == path or docker.within(cwd, path)):
                out.setdefault(real, set()).add(kind)
    found = {path: sorted(kinds) for path, kinds in out.items()}
    if unplaced:
        return Partial(found) if found else None
    return found


def _evidence(root, paths, deadline):
    from . import worktree_use   # inside the function: it calls `hosts_in` back

    return worktree_use.evidence(root, paths, deadline=deadline)


class Scopes:
    """The folders the flags of one call name, resolved once."""

    def __init__(self, args, deadline):
        use_all = bool(args.all)
        worktrees = list(args.worktree or [])
        current = bool(args.current)
        try:
            ctx = docker._open(argparse.Namespace(path=args.path), need_bound=True, probe_engine=False,
                               deadline=deadline)
        except DevteamError:
            if not use_all or worktrees or current:
                raise
            ctx = None
        self.orphan_checkouts = docker.all_checkouts(deadline) if use_all else [ctx.checkout]
        self.project_id = ctx.project_id if ctx else None
        self.worktrees, self.roots, self.busy = [], {}, set()
        if worktrees:
            self._worktrees(ctx.checkout, worktrees, deadline)
        self.current, self.current_excluded = None, []
        if current:
            self.current = docker.norm(str(ctx.root))
            listed = ctx.checkout.git_worktrees()
            if listed is None:
                raise EnvError("git could not list the worktrees of this project",
                               details={"reason": "worktrees_unreadable"})
            self.current_excluded = [w for w in listed if docker.within(w, self.current)]
            self.current_excluded.append(ctx.checkout.location)

    def _worktrees(self, checkout, requested, deadline):
        listed = checkout.git_worktrees() or {}
        linked = {}
        for raw in requested:
            path = docker.norm(os.path.abspath(raw))
            valid = path in listed and path != checkout.norm and not listed[path]
            reason = None if valid else "not_a_worktree"
            if not docker.safe_path(raw):
                reason = "unsafe_name"
            entry = {"path": clean(path or raw), "reason": reason, "detail": None}
            self.worktrees.append(entry)
            if reason is None:
                linked[path] = entry
        if not linked:
            return
        in_use = _evidence(checkout.path, sorted(linked), deadline) or {}
        for path, entry in linked.items():
            reason = in_use.get(os.path.realpath(path))
            if reason:
                entry["reason"], entry["detail"] = reason
                self.busy.add(path)
            self.roots[path] = checkout

    def attribute(self, proc):
        """``(scope, project_id, root)``, ``"uncertain"``, or ``None`` when no flag covers the process."""
        cwd = docker.norm(proc.cwd)
        if cwd is None:
            return None
        folder = _folder(proc)
        for root, checkout in self.roots.items():
            located = checkout.locate(cwd)
            if located is not None and located[1] == root:
                return "uncertain" if folder == "doubt" else ("worktree", checkout.project_id, root)
        if self.current and (cwd == self.current or docker.within(cwd, self.current)):
            if not any(cwd == w or docker.within(cwd, w) for w in self.current_excluded):
                return "uncertain" if folder == "doubt" else ("checkout", self.project_id, self.current)
        return self._orphan(cwd, folder)

    def _orphan(self, cwd, folder):
        holding = [c for c in self.orphan_checkouts if docker.within(cwd, c.location)]
        if not holding or folder == "present":
            return None
        if folder == "doubt":
            return "uncertain"
        checkout = max(holding, key=lambda c: len(docker._parts(c.location)))
        if not checkout.readable() or not checkout.location_readable():
            return "uncertain"
        listed = checkout.git_worktrees()
        if listed is None:
            return "uncertain"
        live = (w for w, prunable in listed.items() if not prunable and w != checkout.norm)
        if any(cwd == w or docker.within(cwd, w) for w in live):
            return None
        # The root shown is the highest folder under the location that is gone.
        root = checkout.location
        for part in docker._parts(cwd)[len(docker._parts(root)):]:
            root = os.path.join(root, part)
            if not os.path.lexists(root):
                break
        return "orphan", checkout.project_id, root


# ── listing ──────────────────────────────────────────────────────────────────

def _redact_joined(text):
    for pattern in _JOINED_SECRETS:
        text = pattern.sub(r"\1[redacted]", text)
    return text


def _redact_argv(argv):
    """Where the arguments are known apart, a value is one whole argument, spaces and all."""
    out, value_of = [], None
    for arg in argv:
        if value_of is not None and (value_of == "password" or not arg.startswith("-")):
            out.append("[redacted]")
            value_of = None
            continue
        value_of = None
        flag = _ONE_FLAG.match(arg)
        if flag is None:
            out.append(_redact_joined(arg))
        elif flag.group(2) is not None:
            out.append(arg.split("=", 1)[0] + "=[redacted]")
        else:
            out.append(arg)
            value_of = "password" if flag.group(1) else "other"
    return " ".join(out)


def redact_command(proc):
    separated = proc.command == "\0".join(proc.argv)   # Linux; macOS gives one joined string
    text = _redact_argv(proc.argv) if separated else _redact_joined(proc.command)
    lines, _count = docker.mask_log_lines([text])
    text = lines[0] if lines else ""
    return text if len(text) <= COMMAND_LIMIT else text[:COMMAND_LIMIT - 1] + "\u2026"


def _identity(proc, command):
    parts = [proc.pid, proc.started, proc.cwd, proc.exe, command]
    return hashlib.sha256(json.dumps(parts, separators=(",", ":")).encode("utf-8", "replace")).hexdigest()


def _item(proc, scope, project_id, root):
    command = redact_command(proc)
    return {"pid": proc.pid, "ppid": proc.ppid, "id": _identity(proc, command), "scope": scope,
            "project_id": project_id, "root": clean(root), "cwd": clean(proc.cwd),
            "name": clean(os.path.basename(proc.exe or (proc.argv[0] if proc.argv else ""))), "command": command,
            "started_at": proc.started, "ports": None}


class Listing:
    def __init__(self, args, reader, deadline):
        scopes = Scopes(args, deadline)
        table = reader.table(deadline)
        uid, own = os.getuid(), _own_tree(table)
        self.table = table
        self.worktrees = scopes.worktrees
        self.items, self.procs, self.in_use = [], {}, set()
        self.unreadable = self.uncertain = 0
        self.skipped = []
        for pid in sorted(table):
            proc = table[pid]
            if not _offerable(table, proc, uid, own):
                continue
            if not proc.cwd:
                self.unreadable += 1
                continue
            found = scopes.attribute(proc)
            if found == "uncertain":
                self.uncertain += 1
            elif found is not None:
                if found[2] in scopes.busy:
                    self.in_use.add(pid)
                    continue
                if not (docker.safe_path(found[2]) and docker.safe_path(proc.cwd)):
                    self.skipped.append({"pid": pid, "root": clean(found[2]), "reason": "unsafe_name"})
                    continue
                self.items.append(_item(proc, *found))
                self.procs[pid] = proc


def _body(reader=None, reason=None):
    return {"available": reader is not None, "reason": reason, "platform": _platform(),
            "source": reader.source if reader else None, "processes": [], "worktrees": [], "skipped": [],
            "unchecked": {"unreadable": 0, "uncertain": 0}, "truncated": False}


def cmd_list(args, emitter):
    deadline = time.monotonic() + DEADLINE
    try:
        reader = _reader()
        listing = Listing(args, reader, deadline)
    except Unavailable as exc:
        return _body(reason=exc.reason), "processes not checked: {}".format(exc.reason)
    body = _body(reader)
    body["processes"] = listing.items[:MAX_PROCESSES]
    body["truncated"] = len(listing.items) > MAX_PROCESSES
    body["worktrees"] = listing.worktrees
    body["skipped"] = listing.skipped
    body["unchecked"] = {"unreadable": listing.unreadable, "uncertain": listing.uncertain}
    if body["processes"]:
        try:
            ports = reader.ports([p["pid"] for p in body["processes"]], deadline)
        except Unavailable:
            ports = None
        for item in body["processes"]:
            item["ports"] = None if ports is None else ports.get(item["pid"])
    human = ["{:>7}  {:<8} {}  {}".format(p["pid"], p["scope"], p["cwd"], p["command"]) for p in body["processes"]]
    human += ["kept {}: {}".format(s["pid"], s["reason"]) for s in body["skipped"]]
    human += ["worktree {}: {}".format(w["path"], w["reason"]) for w in body["worktrees"] if w["reason"]]
    return body, "\n".join(human) if human else "no processes to stop"


# ── stopping ─────────────────────────────────────────────────────────────────

def _selection(args):
    if list(getattr(args, "raw_argv", None) or [])[:2] != ["process", "stop"]:
        raise UsageError("a process write must be written as `devteam process stop ...`",
                         hint="devteam process stop --path <dir> --process <pid>:<id>",
                         details={"reason": "non_canonical"})
    if not args.process:
        raise UsageError("nothing selected: pass at least one --process PID:ID from `process list`",
                         details={"reason": "nothing_selected"})
    selected = {}
    for value in args.process:
        match = _PROCESS_ARG.match(value)
        if not match:
            raise UsageError("--process takes PID:ID as printed by `process list`",
                             details={"reason": "invalid_process"})
        selected[int(match.group(1))] = match.group(2)
    return selected


def _still_running(reader, proc):
    """Whether the signalled process is still there (a zombie or a reused PID is not it)."""
    try:
        now = reader.one(proc.pid, time.monotonic() + READ_TIMEOUT)
    except Unavailable:
        return _exists(proc.pid)
    if now is None:   # a failed read is not proof that it left
        return _exists(proc.pid)
    return not now.zombie and (now.started, now.ticks) == (proc.started, proc.ticks)


def _exists(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:
        return True
    return True


def _signal(reader, proc):
    """Recheck and SIGTERM one PID; ``(status, reason)``, ``(None, None)`` when the signal was sent."""
    pidfd = None
    try:
        # Opened before the recheck, so the PID cannot be reused between the check and the signal.
        if reader.source == "proc" and hasattr(os, "pidfd_open") and hasattr(signal, "pidfd_send_signal"):
            try:
                pidfd = os.pidfd_open(proc.pid)
            except ProcessLookupError:
                return "done", "already_exited"
            except OSError:
                pidfd = None
        try:
            now = reader.one(proc.pid, time.monotonic() + READ_TIMEOUT)
        except Unavailable:
            return "skipped", "identity_changed"
        if now is None or now.zombie:
            return ("skipped", "identity_changed") if now is None and _exists(proc.pid) else ("done", "already_exited")
        if now.state() != proc.state():
            return "skipped", "identity_changed"
        try:
            if pidfd is not None:
                signal.pidfd_send_signal(pidfd, signal.SIGTERM)
            else:
                os.kill(proc.pid, signal.SIGTERM)
        except ProcessLookupError:
            return "done", "already_exited"
        except PermissionError:
            return "failed", "permission_denied"
        return None, None
    finally:
        if pidfd is not None:
            os.close(pidfd)


def cmd_stop(args, emitter):
    selected = _selection(args)
    deadline = time.monotonic() + DEADLINE
    try:
        reader = _reader()
        listing = Listing(args, reader, deadline)
    except Unavailable as exc:
        raise EnvError("processes cannot be checked: {}".format(exc.reason),
                       details={"reason": exc.reason}) from None
    ids = {item["pid"]: item["id"] for item in listing.items}
    results, send = {}, []
    for pid, wanted in selected.items():
        if pid in listing.in_use:
            results[pid] = ("skipped", "in_use")
        elif pid not in ids:
            results[pid] = ("skipped", "not_in_preview")
        elif ids[pid] != wanted:
            results[pid] = ("skipped", "identity_changed")
        else:
            send.append(pid)
    waiting = []
    for pid in sorted(send, key=lambda p: (len(_chain(listing.table, p)), p)):
        status, reason = _signal(reader, listing.procs[pid])
        if status is None:
            waiting.append(pid)
        else:
            results[pid] = (status, reason)
    until = time.monotonic() + STOP_WAIT
    while waiting:
        for pid in list(waiting):
            if not _still_running(reader, listing.procs[pid]):
                results[pid] = ("done", None)
                waiting.remove(pid)
        if not waiting or time.monotonic() >= until:
            break
        time.sleep(POLL)
    for pid in waiting:
        results[pid] = ("failed", "still_running")
    rows = [{"pid": pid, "status": results[pid][0], "reason": results[pid][1]} for pid in selected]
    counts = {status: sum(r["status"] == status for r in rows) for status in ("done", "skipped", "failed")}
    human = ["{:>7}  {}{}".format(r["pid"], r["status"], " ({})".format(r["reason"]) if r["reason"] else "")
             for r in rows]
    return {"results": rows, "counts": counts}, "\n".join(human)
