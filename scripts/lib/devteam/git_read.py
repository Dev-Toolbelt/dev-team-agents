"""Read-only git views of a bound project for the desktop app's Git tab (ADR-0011).

``devteam git <worktrees|status|branches|log|commit|diff|prs> --json``. Every git call goes through
:func:`run_git`, the only place a ``git`` process is started: it accepts only the subcommands in
:data:`ALLOWED_SUBCOMMANDS`, never opens an index or lock for writing, never runs a program named by
repository config, and never takes a shell string. Nothing here fetches, checks out or writes.

An unavailable view (git missing, too old, not a repository, a timeout) is not an error for a read: the
command exits 0 with ``available: false`` and a ``reason``. A refused argument exits 2.
"""

from __future__ import annotations

import datetime
import json
import os
import re
import shutil
import signal
import subprocess
import tempfile
import threading
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor

from . import docker, integrations, nocwd, pr_refs, project, provider_binary
from .errors import EnvError, UsageError
from .integrations import github as github_integration
from .integrations import http as integration_http

ALLOWED_SUBCOMMANDS = frozenset({
    "status", "for-each-ref", "log", "diff-tree", "diff", "rev-parse", "symbolic-ref", "worktree", "config",
})
DIFF_SUBCOMMANDS = frozenset({"diff", "diff-tree"})
#: `rev-parse --end-of-options` (used to name a commit) needs git 2.30.
MIN_GIT = (2, 30)

#: When a list, every argv handed to git is appended to it (a test seam).
RECORD_ARGV = None

MAX_WORKTREES = 100
MAX_WORKTREE_STATUS = 30
MAX_STATUS_ENTRIES = 2000
MAX_BRANCHES = 2000
DEFAULT_LOG_LIMIT = 50
MAX_LOG_LIMIT = 200
MAX_SCAN = 5000
MAX_COMMIT_FILES = 1000
MAX_DIFF_BYTES = 512 * 1024
MAX_DIFF_LINES = 5000
GIT_TIMEOUT = 10
STATUS_TIMEOUT = 20
WORKTREE_STATUS_BUDGET = 90
GH_TIMEOUT = 15
#: Wall-clock budget of one command. Each is below the deadline the desktop app gives that command
#: (`gitOperations.ts`: 120 s worktrees and prs, 45 s log, 20 s the rest), so a slow repository
#: answers ``available: false, reason: timeout`` before the app kills the process.
COMMAND_BUDGET = {"worktrees": 100, "prs": 100, "log": 40}
DEFAULT_BUDGET = 16
MAX_OUTPUT = 64 * 1024 * 1024
MAX_PR_LIMIT = 100
MAX_PR_BODY = 20000
DEFAULT_PR_LIMIT = 50

EMPTY_TREE = {40: "4b825dc642cb6eb9a060e54bf8d69288fbee4904", 64: "6ef19b41225c5369f1c104d45d8d85efa9b057b53b14b4b9b939dd74decc5321"}
SHA_RE = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
HEX_QUERY_RE = re.compile(r"^[0-9a-fA-F]{4,40}$")
_CONTROL_RE = re.compile("[\x00-\x08\x0b-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]")
_VERSION_RE = re.compile(r"(\d+)\.(\d+)")
_TRACK_RE = re.compile(r"(ahead|behind) (\d+)")
_BINARY_RE = re.compile(r"(?m)^Binary files .* differ$")
#: The only ``GIT_*`` variables a view inherits: where the user's own configuration lives. Everything
#: else (``GIT_DIR``, ``GIT_CONFIG_PARAMETERS``, ``GIT_CONFIG_COUNT``, ``GIT_EXTERNAL_DIFF``…) is dropped.
_KEEP_GIT_ENV = frozenset({"GIT_CONFIG_GLOBAL", "GIT_CONFIG_SYSTEM", "GIT_CONFIG_NOSYSTEM", "GIT_EXEC_PATH"})
_VERSION_CACHE = {}
_DEADLINE = [None]

_EMPTY_STATUS = {
    "worktree": None, "head": None, "upstream": None, "operation": None,
    "staged": [], "unstaged": [], "untracked": [], "conflicted": [], "truncated": False,
}
_EMPTY = {
    "worktrees": {"common_dir": None, "worktree_root": None, "worktrees": [], "truncated": False},
    "status": _EMPTY_STATUS,
    "branches": {"current": None, "detached": False, "default_remote_head": None, "local": [], "remote": [],
                 "fetched_at": None, "truncated": False},
    "log": {"ref": None, "tip": None, "query": None, "commits": [], "next_skip": None, "scanned": 0, "has_more": False},
    "commit": {"sha": None, "short": None, "parents": [], "files": [], "truncated": False},
    "diff": {"path": None, "orig_path": None, "binary": False, "untracked": False, "text": "", "lines": 0,
             "truncated": False},
    "prs": {"source": None, "repository": None, "host": None, "prs": [], "truncated": False},
}


class Unavailable(Exception):
    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


class Result:
    def __init__(self, rc, data=b"", timed_out=False, missing=False, truncated=False):
        self.rc = rc
        self.data = data
        self.timed_out = timed_out
        self.missing = missing
        self.truncated = truncated

    @property
    def ok(self):
        return self.rc == 0 or (self.truncated and not self.timed_out)

    @property
    def out(self):
        return self.data.decode("utf-8", "replace")


def clean(text):
    return _CONTROL_RE.sub("", text) if isinstance(text, str) else text


def _env():
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_") or k.upper() in _KEEP_GIT_ENV}
    env.update({"GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C", "GIT_OPTIONAL_LOCKS": "0", "GIT_NO_LAZY_FETCH": "1", "GIT_ALLOW_PROTOCOL": "",
                "GIT_LITERAL_PATHSPECS": "1"})
    return env


def _which(name, avoid=()):
    """The executable ``name`` on PATH.

    On Windows the first ``.exe``/``.com`` outside the current folder and ``avoid``, so a planted one
    is neither run nor hides the real one behind it.
    """
    nocwd.protect()
    if not nocwd.is_windows():
        return shutil.which(name)
    hits, _blocked = provider_binary.exe_search(os.environ, [str(folder) for folder in avoid])
    return next(hits(name), None)


def _kill(proc):
    try:
        if os.name == "nt":
            proc.kill()
        else:
            os.killpg(proc.pid, signal.SIGKILL)
    except (OSError, ProcessLookupError):
        try:
            proc.kill()
        except OSError:
            pass


#: Fixed argv between the executable and the repository on every git call, read or write (ADR-0082 section 2).
GUARD_ARGV = ("--no-pager", "--no-optional-locks", "--literal-pathspecs", "-c", "core.fsmonitor=false",
              "-c", "log.showSignature=false", "-c", "protocol.allow=never")

FILTER_LIST = ["config", "--show-scope", "--name-only", "--get-regexp", "^filter\\."]


def check_argv(args):
    """Raise ``ValueError`` unless ``args`` is a read-only git invocation this module may make."""
    if list(args) == ["--version"]:
        return
    if not args or args[0] not in ALLOWED_SUBCOMMANDS:
        raise ValueError("git subcommand not allowed: {!r}".format(args[:1]))
    if args[0] == "worktree" and list(args[1:2]) != ["list"]:
        raise ValueError("only `git worktree list` is allowed")
    if args[0] == "config" and list(args[1:2]) != ["--get"] and list(args) != FILTER_LIST:
        raise ValueError("only `git config --get` is allowed")


def _filter_flags(directory):
    """``-c`` pairs that switch off every clean/smudge/process filter driver the repository's config names.

    Only a driver with an entry in ``local`` or ``worktree`` scope is switched off: those scopes are what a
    cloned repository controls. A driver the user's own global or system config defines (Git LFS) stays
    active, unless the repository redefines any of its keys, which blanks the whole driver.

    A filter runs a program while ``status`` or an unstaged ``diff`` re-hashes a file, so a view that
    reads the worktree must disable them. A driver name that ``-c`` cannot carry (it contains ``=``) is
    refused: ``Unavailable("git_failed")``.
    """
    result = run_git(list(FILTER_LIST), directory, worktree=False)
    if result.timed_out:
        raise Unavailable("timeout")
    flags = []
    drivers = set()
    for line in result.out.splitlines() if result.rc == 0 else ():
        scope, _, name = line.strip().partition("\t")
        if scope not in ("local", "worktree"):
            continue
        if not name.lower().startswith("filter.") or name.count(".") < 2:
            continue
        drivers.add(name[len("filter."):].rsplit(".", 1)[0])
    for driver in sorted(drivers):
        if "=" in driver or _CONTROL_RE.search(driver):
            raise Unavailable("git_failed")
        for key, value in (("clean", ""), ("smudge", ""), ("process", ""), ("required", "false")):
            flags += ["-c", "filter.{}.{}={}".format(driver, key, value)]
    return flags


def run_git(args, cwd, *, timeout=GIT_TIMEOUT, max_bytes=MAX_OUTPUT, worktree=False):
    """Run one allowlisted read-only git command in ``cwd`` and return a :class:`Result`; it never raises for a failed call.

    ``worktree`` marks a call that reads files of the working tree (``status``, an unstaged ``diff``):
    those get every filter driver disabled and submodules left alone.
    """
    args = list(args)
    check_argv(args)
    exe = _which("git", (cwd,))
    if exe is None:
        return Result(127, missing=True)
    if _DEADLINE[0] is not None:
        remaining = _DEADLINE[0] - time.monotonic()
        if remaining <= 0:
            return Result(-1, timed_out=True)
        timeout = min(timeout, remaining)
    if args[0] in DIFF_SUBCOMMANDS:
        args[1:1] = ["--no-ext-diff", "--no-textconv", "--no-color"]
    if args[0] == "log":
        args[1:1] = ["--no-show-signature"]
    if worktree:
        args[1:1] = ["--ignore-submodules=all"]
    extra = _filter_flags(cwd) if worktree else []
    argv = [exe, *GUARD_ARGV, *extra, "-C", str(cwd), *args]
    if RECORD_ARGV is not None:
        RECORD_ARGV.append(list(argv))
    popen = {"stdin": subprocess.DEVNULL, "stdout": subprocess.PIPE, "stderr": subprocess.DEVNULL, "env": _env()}
    if os.name != "nt":
        popen["start_new_session"] = True
    try:
        # nosemgrep: dangerous-subprocess-use-tainted-env-args -- an argv list with shell=False; the allowlist above bounds the subcommand
        proc = subprocess.Popen(argv, **popen)
    except OSError:
        return Result(127, missing=True)
    state = {"timed_out": False}

    def expire():
        state["timed_out"] = True
        _kill(proc)

    timer = threading.Timer(timeout, expire)
    timer.start()
    truncated = False
    try:
        data = proc.stdout.read(max_bytes + 1)
        if len(data) > max_bytes:
            data, truncated = data[:max_bytes], True
            _kill(proc)
    finally:
        timer.cancel()
        try:
            proc.stdout.close()
        except OSError:
            pass
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            _kill(proc)
            proc.wait()
    if state["timed_out"]:
        return Result(-1, timed_out=True)
    return Result(proc.returncode, data, truncated=truncated)


def _need(result):
    """The result's text, or :class:`Unavailable` when the call timed out or failed."""
    if result.timed_out:
        raise Unavailable("timeout")
    if result.missing:
        raise Unavailable("git_missing")
    if not result.ok:
        raise Unavailable("git_failed")
    return result.out


def _guard(name):
    def decorate(func):
        def wrapper(args, emitter):
            _DEADLINE[0] = time.monotonic() + COMMAND_BUDGET.get(name, DEFAULT_BUDGET)
            try:
                return func(args, emitter)
            except Unavailable as exc:
                body = json.loads(json.dumps(_EMPTY[name]))
                body.update({"available": False, "reason": exc.reason})
                return body, "git view unavailable: {}".format(exc.reason)
            finally:
                _DEADLINE[0] = None
        wrapper.__name__ = func.__name__
        wrapper.__doc__ = func.__doc__
        return wrapper
    return decorate


def git_version():
    if "version" in _VERSION_CACHE:
        return _VERSION_CACHE["version"]
    result = run_git(["--version"], os.getcwd())
    if result.missing:
        raise Unavailable("git_missing")
    if result.timed_out:
        raise Unavailable("timeout")
    match = _VERSION_RE.search(result.out) if result.rc == 0 else None
    if not match:
        raise Unavailable("git_missing")
    version = (int(match.group(1)), int(match.group(2)))
    if version < MIN_GIT:
        raise Unavailable("git_too_old")
    _VERSION_CACHE["version"] = version
    return version


class Ctx:
    def __init__(self):
        self.root = None
        self.common = None
        self.workdir = None
        self.entries = None
        self.deadline = None


def _common_dir(directory):
    result = run_git(["rev-parse", "--git-common-dir"], directory)
    if result.timed_out:
        raise Unavailable("timeout")
    if result.rc != 0:
        return None
    text = result.out.strip()
    return os.path.realpath(os.path.join(directory, text)) if text else None


def _resolve_root(path):
    base = os.path.abspath(path) if path else os.getcwd()
    if not os.path.isdir(base):
        raise Unavailable("not_a_repository")
    return os.path.realpath(str(project.resolve_root(base)))


def _worktree_root(root):
    pref = docker.worktree_path_for_root(root)
    return os.path.normpath(os.path.join(root, os.path.expanduser(pref)))


def _within(child, parent):
    child, parent = os.path.normcase(child), os.path.normcase(parent)
    return child != parent and child.startswith(parent.rstrip(os.sep) + os.sep)


def _display(path, root):
    real = os.path.realpath(path)
    if real == root:
        return "."
    if _within(real, root):
        return os.path.relpath(real, root).replace(os.sep, "/")
    home = os.path.realpath(os.path.expanduser("~"))
    if home and _within(real, home):
        return "~/" + os.path.relpath(real, home).replace(os.sep, "/")
    return path


def _parse_worktree_list(text, nul):
    entries, current = [], None
    for line in text.split("\0" if nul else "\n"):
        if not line:
            if current:
                entries.append(current)
                current = None
            continue
        key, _, value = line.partition(" ")
        if key == "worktree":
            if current:
                entries.append(current)
            current = {"path": value, "head": None, "branch": None, "detached": False, "bare": False,
                       "locked": False, "locked_reason": None, "prunable": False, "prunable_reason": None}
        elif current is None:
            continue
        elif key == "HEAD":
            current["head"] = value if value and set(value) != {"0"} else None
        elif key == "branch":
            current["branch"] = value[len("refs/heads/"):] if value.startswith("refs/heads/") else value
        elif key == "detached":
            current["detached"] = True
        elif key == "bare":
            current["bare"] = True
        elif key == "locked":
            current["locked"], current["locked_reason"] = True, clean(value) or None
        elif key == "prunable":
            current["prunable"], current["prunable_reason"] = True, clean(value) or None
    if current:
        entries.append(current)
    return entries


def list_worktrees(root):
    result = run_git(["worktree", "list", "--porcelain", "-z"], root)
    nul = True
    if not result.timed_out and result.rc != 0:
        result = run_git(["worktree", "list", "--porcelain"], root)
        nul = False
    entries = _parse_worktree_list(_need(result), nul)
    for index, entry in enumerate(entries):
        entry["main"] = index == 0
        if not entry["prunable"] and not os.path.isdir(entry["path"]):
            entry["prunable"], entry["prunable_reason"] = True, "directory is missing"
    return entries


def _open(args, *, with_worktree=True):
    git_version()
    ctx = Ctx()
    ctx.root = _resolve_root(getattr(args, "path", None))
    ctx.common = _common_dir(ctx.root)
    if ctx.common is None:
        raise Unavailable("not_a_repository")
    ctx.workdir = ctx.root
    wanted = getattr(args, "worktree", None) if with_worktree else None
    if wanted is not None:
        ctx.entries = list_worktrees(ctx.root)
        ctx.workdir = _select_worktree(ctx, wanted)
    return ctx


def _refuse(message, reason):
    return UsageError(message, details={"reason": reason})


def _select_worktree(ctx, wanted):
    if not wanted or "\0" in wanted:
        raise _refuse("--worktree is empty", "worktree_invalid")
    target = os.path.realpath(wanted)
    for entry in ctx.entries:
        if os.path.realpath(entry["path"]) != target:
            continue
        if entry["prunable"]:
            raise _refuse("that worktree is prunable and cannot be viewed", "worktree_prunable")
        if entry["bare"]:
            raise _refuse("a bare repository has no files to view", "worktree_bare")
        if not os.path.isdir(target):
            raise _refuse("that worktree directory does not exist", "worktree_missing")
        if _common_dir(target) != ctx.common:
            raise _refuse("that worktree does not belong to this repository", "worktree_foreign")
        return target
    raise _refuse("that path is not a worktree of this project", "worktree_not_listed")


# ── status ───────────────────────────────────────────────────────────────────

def _entry(path, change, orig=None):
    return {"path": path, "orig_path": orig, "change": change, "additions": None, "deletions": None, "binary": False}


def parse_status(text):
    head = {"branch": None, "sha": None, "detached": False}
    upstream, ahead_behind = None, None
    out = {"staged": [], "unstaged": [], "untracked": [], "conflicted": []}
    tokens = text.split("\0")
    index = 0
    while index < len(tokens):
        token = tokens[index]
        index += 1
        if not token:
            continue
        kind = token[0]
        if token.startswith("# "):
            key, _, value = token[2:].partition(" ")
            if key == "branch.oid":
                head["sha"] = None if value == "(initial)" else value
            elif key == "branch.head":
                head["detached"] = value == "(detached)"
                head["branch"] = None if head["detached"] else clean(value)
            elif key == "branch.upstream":
                upstream = clean(value)
            elif key == "branch.ab":
                nums = re.findall(r"\d+", value)
                if len(nums) == 2:
                    ahead_behind = (int(nums[0]), int(nums[1]))
        elif kind == "1" or kind == "2":
            parts = token.split(" ", 8 if kind == "1" else 9)
            if len(parts) < (9 if kind == "1" else 10):
                continue
            xy, path = parts[1], parts[-1]
            orig = None
            if kind == "2":
                orig = tokens[index] if index < len(tokens) else None
                index += 1
            for side, letter in (("staged", xy[0]), ("unstaged", xy[1])):
                if letter != ".":
                    out[side].append(_entry(path, letter, orig if letter in "RC" else None))
        elif kind == "u":
            parts = token.split(" ", 10)
            if len(parts) == 11:
                out["conflicted"].append(_entry(parts[10], "U"))
        elif kind == "?":
            out["untracked"].append(_entry(token[2:], "?"))
    up = None
    if upstream is not None:
        ahead, behind = ahead_behind if ahead_behind else (None, None)
        up = {"name": upstream, "ahead": ahead, "behind": behind}
    return {"head": head, "upstream": up, **out}


def _status_raw(directory):
    result = run_git(["status", "--porcelain=v2", "--branch", "-z", "--untracked-files=normal"], directory,
                     timeout=STATUS_TIMEOUT, worktree=True)
    return parse_status(_need(result))


def _numstat(directory, args):
    result = run_git(["diff", *args, "-M", "--numstat", "-z"], directory, worktree="--cached" not in args)
    return parse_numstat(_need(result))


def parse_numstat(text):
    stats = {}
    tokens = text.split("\0")
    index = 0
    while index < len(tokens):
        token = tokens[index]
        index += 1
        if not token:
            continue
        parts = token.split("\t", 2)
        if len(parts) < 3:
            continue
        added, deleted, path = parts
        if path == "":
            if index + 1 >= len(tokens):
                break
            path = tokens[index + 1]
            index += 2
        binary = added == "-"
        stats[path] = (None if binary else int(added), None if binary else int(deleted), binary)
    return stats


def _apply_stats(entries, stats):
    for entry in entries:
        found = stats.get(entry["path"])
        if found:
            entry["additions"], entry["deletions"], entry["binary"] = found


def _operation(directory):
    result = run_git(["rev-parse", "--git-dir"], directory)
    if result.timed_out or result.rc != 0:
        return None
    git_dir = os.path.join(directory, result.out.strip())
    for name, op in (("rebase-merge", "rebase"), ("rebase-apply", "rebase"), ("MERGE_HEAD", "merge"),
                     ("CHERRY_PICK_HEAD", "cherry-pick"), ("REVERT_HEAD", "revert"), ("BISECT_LOG", "bisect")):
        if os.path.exists(os.path.join(git_dir, name)):
            return op
    return None


def _clean_entries(entries):
    for entry in entries:
        entry["path"] = clean(entry["path"])
        entry["orig_path"] = clean(entry["orig_path"])
    return entries


def _capped(entries):
    return _clean_entries(entries[:MAX_STATUS_ENTRIES]), len(entries) > MAX_STATUS_ENTRIES


def full_status(directory):
    raw = _status_raw(directory)
    _apply_stats(raw["staged"], _numstat(directory, ["--cached"]))
    _apply_stats(raw["unstaged"], _numstat(directory, []))
    return raw


@_guard("status")
def cmd_status(args, emitter):
    ctx = _open(args)
    raw = full_status(ctx.workdir)
    raw["head"]["branch"] = clean(raw["head"]["branch"])
    if raw["upstream"]:
        raw["upstream"]["name"] = clean(raw["upstream"]["name"])
    body = {"available": True, "reason": None, "worktree": clean(ctx.workdir), "head": raw["head"],
            "upstream": raw["upstream"], "operation": _operation(ctx.workdir), "truncated": False}
    for key in ("staged", "unstaged", "untracked", "conflicted"):
        body[key], cut = _capped(raw[key])
        body["truncated"] = body["truncated"] or cut
    head = raw["head"]
    label = "detached" if head["detached"] else (head["branch"] or "no commits")
    count = sum(len(raw[k]) for k in ("staged", "unstaged", "untracked", "conflicted"))
    return body, "{} ({}): {} changed".format(clean(ctx.workdir), clean(label), count)


# ── worktrees ────────────────────────────────────────────────────────────────

@_guard("worktrees")
def cmd_worktrees(args, emitter):
    ctx = _open(args, with_worktree=False)
    entries = list_worktrees(ctx.root)
    task_root = _worktree_root(ctx.root)
    truncated = len(entries) > MAX_WORKTREES
    entries = entries[:MAX_WORKTREES]
    checkable = [e for e in entries if not e["prunable"] and not e["bare"]]
    checkable.sort(key=lambda e: (not e["main"], os.path.realpath(e["path"]) != ctx.root, e["path"]))
    chosen = {id(e) for e in checkable[:MAX_WORKTREE_STATUS]}
    deadline = time.monotonic() + WORKTREE_STATUS_BUDGET

    def probe(entry):
        if id(entry) not in chosen or time.monotonic() > deadline:
            return None
        try:
            if _common_dir(entry["path"]) != ctx.common:
                return None
            return _status_raw(entry["path"])
        except Unavailable:
            return None

    with ThreadPoolExecutor(max_workers=4) as pool:
        statuses = list(pool.map(probe, entries))
    rows = []
    for entry, status in zip(entries, statuses):
        count = upstream = None
        ahead = behind = None
        if status is not None:
            count = len({e["path"] for k in ("staged", "unstaged", "untracked", "conflicted") for e in status[k]})
            if status["upstream"]:
                upstream = clean(status["upstream"]["name"])
                ahead, behind = status["upstream"]["ahead"], status["upstream"]["behind"]
        real = os.path.realpath(entry["path"])
        rows.append({
            "path": clean(entry["path"]), "display_path": clean(_display(entry["path"], ctx.root)),
            "main": entry["main"], "branch": clean(entry["branch"]), "head": entry["head"],
            "detached": entry["detached"], "locked": entry["locked"], "locked_reason": entry["locked_reason"],
            "prunable": entry["prunable"], "prunable_reason": entry["prunable_reason"],
            "devteam_task": _within(real, task_root), "dirty_count": count, "ahead": ahead, "behind": behind,
            "upstream": upstream,
        })
    body = {"available": True, "reason": None, "common_dir": clean(ctx.common), "worktree_root": clean(task_root),
            "worktrees": rows, "truncated": truncated}
    return body, "\n".join("{}  {}".format(r["display_path"], r["branch"] or "detached") for r in rows)


# ── branches ─────────────────────────────────────────────────────────────────

_BRANCH_FORMAT = "%(refname)%1f%(objectname)%1f%(committerdate:iso-strict)%1f%(contents:subject)%1f%(upstream:short)%1f%(upstream:track)%1f%(worktreepath)"


def _ref_names(directory):
    out = _need(run_git(["for-each-ref", "--format=%(refname)%00", "refs/heads", "refs/remotes"], directory))
    return {name.strip("\n") for name in out.split("\0") if name.strip("\n")}


def _fetched_at(common):
    try:
        stamp = os.stat(os.path.join(common, "FETCH_HEAD")).st_mtime
    except OSError:
        return None
    return datetime.datetime.fromtimestamp(stamp, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@_guard("branches")
def cmd_branches(args, emitter):
    ctx = _open(args)
    out = _need(run_git(["for-each-ref", "--format=" + _BRANCH_FORMAT + "%00", "refs/heads", "refs/remotes"],
                        ctx.workdir))
    local, remote = [], []
    for record in out.split("\0"):
        parts = record.lstrip("\n").split("\x1f")
        if len(parts) != 7:
            continue
        refname, sha, when, subject, upstream, track, worktree = parts
        if refname.startswith("refs/heads/"):
            ahead = behind = None
            gone = "gone" in track
            if upstream:
                counts = dict((k, int(v)) for k, v in _TRACK_RE.findall(track))
                ahead, behind = (None, None) if gone else (counts.get("ahead", 0), counts.get("behind", 0))
            local.append({
                "name": clean(refname[len("refs/heads/"):]), "sha": sha, "subject": clean(subject),
                "committed_at": when or None, "upstream": clean(upstream) or None, "ahead": ahead,
                "behind": behind, "gone": gone, "worktree": clean(worktree) or None,
            })
        elif refname.startswith("refs/remotes/"):
            name_remote, _, name = refname[len("refs/remotes/"):].partition("/")
            if not name or name == "HEAD":
                continue
            remote.append({"remote": clean(name_remote), "name": clean(name), "sha": sha, "subject": clean(subject),
                           "committed_at": when or None})
    local.sort(key=lambda r: r["name"])
    remote.sort(key=lambda r: (r["remote"], r["name"]))
    truncated = len(local) > MAX_BRANCHES or len(remote) > MAX_BRANCHES
    current = run_git(["symbolic-ref", "-q", "HEAD"], ctx.workdir)
    branch = None
    if current.rc == 0 and current.out.strip().startswith("refs/heads/"):
        branch = current.out.strip()[len("refs/heads/"):]
    default_head = run_git(["symbolic-ref", "-q", "refs/remotes/origin/HEAD"], ctx.workdir)
    default = None
    if default_head.rc == 0 and default_head.out.strip().startswith("refs/remotes/"):
        default = clean(default_head.out.strip()[len("refs/remotes/"):])
    body = {"available": True, "reason": None, "current": clean(branch), "detached": branch is None,
            "default_remote_head": default, "local": local[:MAX_BRANCHES], "remote": remote[:MAX_BRANCHES],
            "fetched_at": _fetched_at(ctx.common), "truncated": truncated}
    return body, "{} local, {} remote".format(len(local), len(remote))


# ── log ──────────────────────────────────────────────────────────────────────

_LOG_FIELDS = "%H%x1f%P%x1f%an%x1f%aI%x1f%cI%x1f%s"
_COMMIT_FIELDS = "%H%x1f%P%x1f%an%x1f%aI%x1f%cn%x1f%cI%x1f%B"


def _parse_commit(record, with_body):
    parts = record.split("\x1f", 6 if with_body else 5)
    if len(parts) < 6 or not SHA_RE.fullmatch(parts[0]):
        return None
    commit = {
        "sha": parts[0], "short": parts[0][:7], "parents": [p for p in parts[1].split(" ") if p],
        "author_name": clean(parts[2]), "authored_at": parts[3], "committed_at": parts[4],
        "subject": clean(parts[5]),
    }
    return commit, (parts[6] if with_body and len(parts) == 7 else "")


def _validate_sha(ctx, sha):
    if not isinstance(sha, str) or not SHA_RE.fullmatch(sha):
        raise _refuse("a full 40 or 64 character lowercase commit id is required", "sha_invalid")
    result = run_git(["rev-parse", "--verify", "--quiet", "--end-of-options", sha + "^{commit}"], ctx.workdir)
    if result.timed_out:
        raise Unavailable("timeout")
    if result.rc != 0 or result.out.strip() != sha:
        raise _refuse("no such commit in this repository", "sha_unknown")
    return sha


def _resolve_ref(ctx, ref):
    """The commit a ref names, or ``None`` for an unborn HEAD; only a branch name this repository lists is accepted."""
    if ref is None:
        full = "HEAD"
    else:
        names = _ref_names(ctx.workdir)
        full = next((c for c in ("refs/heads/" + ref, "refs/remotes/" + ref) if ref and c in names), None)
        if full is None:
            raise _refuse("unknown branch", "ref_unknown")
    result = run_git(["rev-parse", "--verify", "--quiet", "--end-of-options", full + "^{commit}"], ctx.workdir)
    if result.timed_out:
        raise Unavailable("timeout")
    text = result.out.strip()
    return text if result.rc == 0 and SHA_RE.fullmatch(text) else None


def _validate_query(query):
    if query is None:
        return None
    text = query.strip()
    if not 1 <= len(text) <= 200:
        raise UsageError("--query must be 1 to 200 characters")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in text):
        raise UsageError("--query must not contain control characters")
    return text


def _matches(commit, body, needle, hex_prefix):
    if hex_prefix and commit["sha"].startswith(needle):
        return True
    return needle in commit["subject"].lower() or needle in body.lower() or needle in commit["author_name"].lower()


@_guard("log")
def cmd_log(args, emitter):
    limit = DEFAULT_LOG_LIMIT if args.limit is None else args.limit
    skip = 0 if args.skip is None else args.skip
    if not 1 <= limit <= MAX_LOG_LIMIT:
        raise UsageError("--limit must be between 1 and {}".format(MAX_LOG_LIMIT))
    if not 0 <= skip <= 10 ** 9:
        raise UsageError("--skip must be 0 or more")
    query = _validate_query(args.query)
    ctx = _open(args)
    tip = _validate_sha(ctx, args.tip) if args.tip else _resolve_ref(ctx, args.ref)
    if args.tip and args.ref:
        _resolve_ref(ctx, args.ref)
    ref = args.ref
    if ref is None and not args.tip:
        head = run_git(["symbolic-ref", "-q", "--short", "HEAD"], ctx.workdir)
        ref = clean(head.out.strip()) or None if head.rc == 0 else None
    body = {"available": True, "reason": None, "ref": ref, "tip": tip, "query": query, "commits": [],
            "next_skip": None, "scanned": 0, "has_more": False}
    if tip is None:
        return body, "no commits"
    if query is None:
        out = _need(run_git(["log", "-z", "--format=" + _LOG_FIELDS, "--skip=%d" % skip, "-n", str(limit + 1),
                             "--end-of-options", tip], ctx.workdir))
        rows = [r for r in (_parse_commit(rec, False) for rec in out.split("\0") if rec) if r]
        body["has_more"] = len(rows) > limit
        body["commits"] = [c for c, _ in rows[:limit]]
        body["scanned"] = len(body["commits"])
        body["next_skip"] = skip + limit if body["has_more"] else None
    else:
        result = run_git(["log", "-z", "--format=" + _LOG_FIELDS + "%x1f%b", "--skip=%d" % skip, "-n",
                          str(MAX_SCAN + 1), "--end-of-options", tip], ctx.workdir, timeout=STATUS_TIMEOUT)
        records = [rec for rec in _need(result).split("\0") if rec]
        cut = result.truncated
        if cut and records:
            records.pop()
        needle = query.lower()
        hex_prefix = bool(HEX_QUERY_RE.match(query))
        matched, examined = [], 0
        for rec in records[:MAX_SCAN]:
            examined += 1
            parsed = _parse_commit(rec, True)
            if parsed and _matches(parsed[0], parsed[1], needle, hex_prefix):
                matched.append(parsed[0])
                if len(matched) == limit:
                    break
        body["commits"] = matched
        body["scanned"] = examined
        body["has_more"] = examined < len(records) or cut
        body["next_skip"] = skip + examined if body["has_more"] else None
    return body, "\n".join("{} {}".format(c["short"], c["subject"]) for c in body["commits"])


# ── commit ───────────────────────────────────────────────────────────────────

def parse_name_status(text):
    items, tokens, index = [], text.split("\0"), 0
    while index < len(tokens):
        status = tokens[index]
        index += 1
        if not status:
            continue
        if status[0] in "RC":
            if index + 1 >= len(tokens):
                break
            items.append((status[0], tokens[index + 1], tokens[index]))
            index += 2
        else:
            if index >= len(tokens):
                break
            items.append((status[0], tokens[index], None))
            index += 1
    return items


def commit_files(ctx, sha, parents):
    if not parents:
        base = ["--root", "--no-commit-id", sha]
    else:
        base = [parents[0], sha]
    names = parse_name_status(_need(run_git(["diff-tree", "-r", "-z", "-M", "--name-status", *base], ctx.workdir)))
    stats = parse_numstat(_need(run_git(["diff-tree", "-r", "-z", "-M", "--numstat", *base], ctx.workdir)))
    files = []
    for letter, path, orig in names:
        entry = _entry(path, letter, orig)
        found = stats.get(path)
        if found:
            entry["additions"], entry["deletions"], entry["binary"] = found
        files.append(entry)
    return files


@_guard("commit")
def cmd_commit(args, emitter):
    ctx = _open(args)
    sha = _validate_sha(ctx, args.sha)
    out = _need(run_git(["log", "-1", "--format=" + _COMMIT_FIELDS,
                         "--end-of-options", sha], ctx.workdir))
    parts = out.split("\x1f", 6)
    if len(parts) != 7:
        raise Unavailable("git_failed")
    parents = [p for p in parts[1].split(" ") if p]
    files = commit_files(ctx, sha, parents)
    body = {
        "available": True, "reason": None, "sha": sha, "short": sha[:7], "parents": parents,
        "author_name": clean(parts[2]), "authored_at": parts[3], "committer_name": clean(parts[4]),
        "committed_at": parts[5], "message": clean(parts[6]).rstrip("\n"),
        "compared_to": "root" if not parents else ("first_parent" if len(parents) > 1 else "parent"),
        "files": _clean_entries(files[:MAX_COMMIT_FILES]), "truncated": len(files) > MAX_COMMIT_FILES,
    }
    return body, "{} {} file(s)".format(sha[:7], len(files))


# ── diff ─────────────────────────────────────────────────────────────────────

def _find_file(entries, wanted):
    """The entry whose raw or sanitized path equals ``wanted``; a sanitized match must be unique."""
    exact = [e for e in entries if e["path"] == wanted]
    if exact:
        return exact[0]
    loose = [e for e in entries if clean(e["path"]) == wanted]
    return loose[0] if len(loose) == 1 else None


def _cut_diff(data, truncated):
    text = data.decode("utf-8", "replace")
    if len(data) > MAX_DIFF_BYTES:
        text, truncated = data[:MAX_DIFF_BYTES].decode("utf-8", "replace"), True
        text = text[:text.rfind("\n") + 1] if "\n" in text else text
    lines = text.split("\n")
    if len(lines) > MAX_DIFF_LINES + 1:
        text, truncated = "\n".join(lines[:MAX_DIFF_LINES]) + "\n", True
    return text, truncated


@_guard("diff")
def cmd_diff(args, emitter):
    targets = [bool(args.sha), bool(args.staged), bool(args.unstaged)]
    if sum(targets) != 1:
        raise UsageError("give exactly one of --sha, --staged or --unstaged")
    if not args.file:
        raise UsageError("--file is required")
    ctx = _open(args)
    body = {"available": True, "reason": None, "path": None, "orig_path": None, "binary": False,
            "untracked": False, "text": "", "lines": 0, "truncated": False}
    if args.sha:
        sha = _validate_sha(ctx, args.sha)
        parents = [p for p in _need(run_git(["log", "-1", "--format=%P", "--end-of-options", sha], ctx.workdir)).split()]
        entry = _find_file(commit_files(ctx, sha, parents), args.file)
        if entry is None:
            raise _refuse("that file is not in this commit", "file_unknown")
        base = parents[0] if parents else EMPTY_TREE[len(sha)]
        command = ["diff", "-M", base, sha]
    else:
        raw = _status_raw(ctx.workdir)
        if args.staged:
            entry = _find_file(raw["staged"], args.file)
            command = ["diff", "--cached", "-M"]
        else:
            entry = _find_file(raw["unstaged"] + raw["conflicted"], args.file)
            command = ["diff", "-M"]
            if entry is None:
                found = _find_file(raw["untracked"], args.file)
                if found is not None:
                    body.update({"path": clean(found["path"]), "untracked": True})
                    return body, "untracked file, no earlier version"
        if entry is None:
            raise _refuse("that file is not in the list of changes", "file_unknown")
    body["path"], body["orig_path"] = clean(entry["path"]), clean(entry["orig_path"])
    paths = [entry["path"]] + ([entry["orig_path"]] if entry["orig_path"] else [])
    result = run_git([*command, "--", *paths], ctx.workdir, timeout=STATUS_TIMEOUT, max_bytes=MAX_DIFF_BYTES + 1,
                     worktree=not args.sha and not args.staged)
    if result.timed_out:
        raise Unavailable("timeout")
    if result.rc not in (0, 1) and not result.truncated:
        raise Unavailable("git_failed")
    text, truncated = _cut_diff(result.data, result.truncated)
    if _BINARY_RE.search(text) and "\n@@" not in text:
        body.update({"binary": True, "text": ""})
        return body, "binary file, no text diff"
    text = clean(text)
    body.update({"text": text, "lines": text.count("\n") + (0 if text.endswith("\n") or not text else 1),
                 "truncated": truncated})
    return body, text


# ── pull requests ────────────────────────────────────────────────────────────

_PR_STATES = ("open", "merged", "closed", "all")


def _origin_repo(origin, hosts):
    """``(host, "owner/name")`` for the first of ``hosts`` the remote URL points at, else ``(None, None)``."""
    for host in hosts:
        repo = github_integration.parse_remote(origin, host)
        if repo is not None:
            return host, repo
    return None, None


def _pr_body(text):
    """A pull request description as plain text: sanitized and cut to :data:`MAX_PR_BODY` characters."""
    return clean(text)[:MAX_PR_BODY] if isinstance(text, str) else ""


def _norm_pr(number, title, author, state, draft, head, base, created, updated, body=None):
    if not isinstance(number, int) or isinstance(number, bool) or number < 1 or not isinstance(title, str):
        return None
    return {
        "number": number, "title": clean(title), "author": clean(author) if isinstance(author, str) else None,
        "state": state, "draft": bool(draft), "head": clean(head) if isinstance(head, str) else None,
        "base": clean(base) if isinstance(base, str) else None,
        "created_at": created if isinstance(created, str) else None,
        "updated_at": updated if isinstance(updated, str) else None, "url": None, "body": _pr_body(body),
    }


def _with_url(pr, host, repo):
    """``pr`` with its url rebuilt from validated parts, or ``None`` when the parts do not round-trip."""
    pr["url"] = pr_refs.build_link("github_pr", host, repo, pr["number"])
    return pr if pr["url"] else None


def _evidence(pr, head_sha, same_repo):
    """Adds what a cleanup needs (the head commit and whether the branch lives in this repository)."""
    pr["head_sha"] = head_sha if isinstance(head_sha, str) and SHA_RE.fullmatch(head_sha) else None
    pr["same_repo"] = same_repo is True
    return pr


def _prs_via_integration(link, host, repo, state, limit, evidence=False):
    web = github_integration.web_origin(link["account"].get("api_url", ""))
    if (urllib.parse.urlsplit(web).hostname or "").lower() != host:
        return None
    try:
        adapter, values, token = integrations.ready("github", None)
        owner, name = repo.split("/", 1)
        api_state = "open" if state == "open" else ("all" if state == "all" else "closed")
        data, more = adapter.pull_requests(values, token, owner, name, api_state)
    except (UsageError, EnvError):
        return None
    except integration_http.FetchError as exc:
        return {"error": "rate_limited" if exc.state == "rate_limited" else "unreachable"}
    except Exception:  # noqa: BLE001 - an adapter failure only removes one source
        return {"error": "unreachable"}
    prs = []
    for row in data:
        if not isinstance(row, dict):
            continue
        merged = bool(row.get("merged_at"))
        current = "merged" if merged else ("closed" if row.get("state") == "closed" else "open")
        if state in ("open", "closed", "merged") and current != state:
            continue
        head, base, user = row.get("head"), row.get("base"), row.get("user")
        pr = _norm_pr(row.get("number"), row.get("title"), user.get("login") if isinstance(user, dict) else None,
                      current, row.get("draft"), head.get("ref") if isinstance(head, dict) else None,
                      base.get("ref") if isinstance(base, dict) else None, row.get("created_at"), row.get("updated_at"),
                      row.get("body"))
        if pr and evidence:
            head_repo = head.get("repo") if isinstance(head, dict) else None
            _evidence(pr, head.get("sha") if isinstance(head, dict) else None,
                      isinstance(head_repo, dict) and isinstance(head_repo.get("full_name"), str)
                      and head_repo["full_name"].lower() == repo.lower())
        if pr and _with_url(pr, host, repo):
            prs.append(pr)
    return {"prs": prs[:limit], "truncated": len(prs) > limit or more}


def _prs_via_gh(host, repo, state, limit, evidence=False):
    exe = _which("gh")
    if exe is None:
        return None
    target = repo if host == "github.com" else "{}/{}".format(host, repo)
    env = dict(os.environ)
    env.update({"GH_PROMPT_DISABLED": "1", "NO_COLOR": "1", "GH_NO_UPDATE_NOTIFIER": "1", "GH_SPINNER_DISABLED": "1"})
    argv = [exe, "pr", "list", "-R", target, "--state", state, "--limit", str(limit + 1), "--json",
            "number,title,author,state,isDraft,headRefName,baseRefName,createdAt,updatedAt,url,body"
            + (",headRefOid,isCrossRepository" if evidence else "")]
    timeout = GH_TIMEOUT if _DEADLINE[0] is None else max(1, min(GH_TIMEOUT, _DEADLINE[0] - time.monotonic()))
    try:
        # An empty directory: `-R` names the repository, so gh needs none of the project's files or git config.
        with tempfile.TemporaryDirectory() as neutral:
            # nosemgrep: dangerous-subprocess-use-tainted-env-args -- an argv list with shell=False; gh was found on PATH
            done = subprocess.run(argv, cwd=neutral, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, timeout=timeout, check=False)
    except subprocess.TimeoutExpired:
        return {"error": "timeout"}
    except OSError:
        return None
    if done.returncode != 0:
        err = done.stderr.decode("utf-8", "replace").lower()
        if done.returncode == 4 or "gh auth login" in err or "not logged in" in err or "authentication" in err:
            return {"error": "gh_unauthenticated"}
        return {"error": "unreachable"}
    try:
        data = json.loads(done.stdout.decode("utf-8", "replace"))
    except ValueError:
        return {"error": "unreachable"}
    if not isinstance(data, list):
        return {"error": "unreachable"}
    prs = []
    for row in data:
        if not isinstance(row, dict):
            return {"error": "unreachable"}
        author = row.get("author")
        raw_state = row.get("state")
        pr = _norm_pr(row.get("number"), row.get("title"), author.get("login") if isinstance(author, dict) else None,
                      raw_state.lower() if isinstance(raw_state, str) else None, row.get("isDraft"),
                      row.get("headRefName"), row.get("baseRefName"), row.get("createdAt"), row.get("updatedAt"),
                      row.get("body"))
        if pr is None or pr["state"] not in ("open", "merged", "closed"):
            return {"error": "unreachable"}
        if evidence:
            _evidence(pr, row.get("headRefOid"), row.get("isCrossRepository") is False)
        if _with_url(pr, host, repo):
            prs.append(pr)
    return {"prs": prs[:limit], "truncated": len(prs) > limit}


def pr_target(root):
    """Where the origin remote's pull requests live: ``{"reason", "host_label", "link", "host", "repo"}``.

    ``reason`` is ``"no_remote"``, ``"not_github"`` or ``None``; ``link`` is the connected GitHub
    integration's project link or ``None``. Raises :class:`Unavailable` on a timeout.
    """
    url = run_git(["config", "--get", "remote.origin.url"], root)
    if url.timed_out:
        raise Unavailable("timeout")
    origin = url.out.strip() if url.rc == 0 else ""
    if not origin:
        return {"reason": "no_remote", "host_label": None, "link": None, "host": None, "repo": None}
    remote = pr_refs.parse_remote_url(origin)
    label = clean(remote[0]) if remote else None
    try:
        link = integrations.link_config(root, "github")
    except Exception:  # noqa: BLE001 - an unreadable integration file only removes one source
        link = None
    hosts = ["github.com"]
    if link is not None:
        web_host = (urllib.parse.urlsplit(github_integration.web_origin(link["account"].get("api_url", ""))).hostname or "").lower()
        if web_host and web_host not in hosts:
            hosts.append(web_host)
    host, repo = _origin_repo(origin, hosts)
    if repo is None:
        return {"reason": "not_github", "host_label": label, "link": link, "host": None, "repo": None}
    return {"reason": None, "host_label": label, "link": link, "host": host, "repo": repo}


@_guard("prs")
def cmd_prs(args, emitter):
    state = args.state or "open"
    limit = DEFAULT_PR_LIMIT if args.limit is None else args.limit
    if state not in _PR_STATES:
        raise UsageError("--state must be one of {}".format(", ".join(_PR_STATES)))
    if not 1 <= limit <= MAX_PR_LIMIT:
        raise UsageError("--limit must be between 1 and {}".format(MAX_PR_LIMIT))
    ctx = _open(args, with_worktree=False)
    body = dict(_EMPTY["prs"], available=False, reason=None, prs=[])
    target = pr_target(ctx.root)
    body["host"] = target["host_label"]
    if target["reason"] == "no_remote":
        body["reason"] = "no_remote"
        return body, "no origin remote"
    if target["reason"] == "not_github":
        body["reason"] = "not_github"
        return body, "origin is not a GitHub repository"
    link, host, repo = target["link"], target["host"], target["repo"]
    body["host"] = clean(host)
    body["repository"] = repo
    failure = None
    sources = (("integration", lambda: _prs_via_integration(link, host, repo, state, limit) if link is not None else None),
               ("gh", lambda: _prs_via_gh(host, repo, state, limit)))
    for source, fetch in sources:
        found = fetch()
        if found is None:
            continue
        if "error" in found:
            failure = failure or found["error"]
            continue
        body.update({"available": True, "source": source, "prs": found["prs"], "truncated": found["truncated"]})
        return body, "{} pull request(s) via {}".format(len(found["prs"]), source)
    body["reason"] = failure or "no_source"
    return body, "pull requests unavailable: {}".format(body["reason"])
