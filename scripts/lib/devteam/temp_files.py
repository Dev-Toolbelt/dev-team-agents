"""``devteam temp list`` and ``devteam temp clean --apply`` (ADR-0125, ``docs/specs/teardown.md`` § E).

The temporary folders sessions leave behind. The only source of a folder is the structured field
``attachment.snapshot.scratchpadDirectory`` of a Claude Code transcript; a path mentioned in text is
never read. Codex and opencode keep no such record, so they are reported as not checked.

The read is fail closed: whatever cannot be proved (who is live, what a transcript records, what a
folder holds) leaves the folder out or keeps it. Every walk and every delete goes through directory
descriptors opened with ``O_NOFOLLOW``, so a symlink is never followed.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import stat
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

from . import docker, local_process, providers
from .errors import DevteamError, EnvError, UsageError
from .git_read import clean

DEADLINE = 60.0
IDLE = 24 * 3600
MAX_ENTRIES = 200000
MAX_DEPTH = 100
FOLDER_NAME = "scratchpad"
SESSION_ENV = "CLAUDE_CODE_SESSION_ID"

_MARK = b'"scratchpadDirectory"'
_CWD = b'"cwd"'
_SESSION_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}\Z")
_FOLDER_ARG = re.compile(r"([0-9a-f]{64}):(.+)\Z", re.DOTALL)
_DIR_FLAGS = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)


class Unavailable(local_process.Unavailable):
    pass


# ── where things are ─────────────────────────────────────────────────────────

def _config_dirs():
    """Every Claude Code config directory this process knows of that exists."""
    found = [os.environ.get("CLAUDE_CONFIG_DIR"), os.path.join(os.path.expanduser("~"), ".claude")]
    out = []
    for path in found:
        if path and os.path.isdir(path) and os.path.realpath(path) not in out:
            out.append(os.path.realpath(path))
    return out


def _temp_roots():
    """``<system temp>/claude-<uid>``, resolved; only a real directory the caller owns counts."""
    out = []
    for base in ("/tmp", tempfile.gettempdir()):
        root = os.path.join(os.path.realpath(base), "claude-{}".format(os.getuid()))
        try:
            found = os.lstat(root)
        except OSError:
            continue
        if stat.S_ISDIR(found.st_mode) and found.st_uid == os.getuid() and root not in out:
            out.append(root)
    return out


def _temp_path(recorded, roots):
    """``(root, path)`` when ``recorded`` is a ``scratchpad`` under a temp root with no link on the way down."""
    if not os.path.isabs(recorded) or "\0" in recorded or os.path.normpath(recorded) != recorded:
        return None
    if os.path.basename(recorded) != FOLDER_NAME:
        return None
    real = os.path.realpath(recorded)
    for root in roots:
        if not docker.within(real, root):
            continue
        parts = docker._parts(real)[len(docker._parts(root)):]
        # The recorded spelling may reach the root through a link (`/tmp` on macOS), nothing below it may.
        head = recorded
        for _ in parts:
            head = os.path.dirname(head)
        if os.path.realpath(head) == root and os.path.join(head, *parts) == recorded \
                and real == os.path.join(root, *parts):
            return root, real
    return None


# ── sessions and transcripts ─────────────────────────────────────────────────

def _live_sessions(configs):
    """``{session id: {pid, ...}}`` of the sessions whose process is running.

    Without a registry nobody can be proved to have ended, so its absence means "not checked".
    """
    live, seen = {}, False
    for config in configs:
        base = os.path.join(config, "sessions")
        try:
            names = os.listdir(base)
        except FileNotFoundError:
            continue
        except OSError:
            raise Unavailable("sessions_unreadable") from None
        seen = True
        for name in names:
            if not name.endswith(".json") or not name[:-len(".json")].isdigit():
                continue
            try:
                with open(os.path.join(base, name), "rb") as handle:
                    record = json.loads(handle.read().decode("utf-8", "replace"))
                pid, session = int(record["pid"]), record["sessionId"]
                if pid <= 1 or not isinstance(session, str):
                    raise ValueError("not a session record")
            except FileNotFoundError:
                continue   # the session ended while we looked
            except (OSError, ValueError, TypeError, KeyError):
                raise Unavailable("sessions_unreadable") from None
            if local_process._exists(pid):
                live.setdefault(session, set()).add(pid)
    if not seen:
        raise Unavailable("sessions_unreadable")
    return live


class Session:
    def __init__(self):
        self.folders = []     # recorded scratchpadDirectory values, latest last
        self.cwd = None
        self.seen = 0.0       # newest transcript mtime


def _record(line):
    try:
        found = json.loads(line.decode("utf-8", "replace"))
    except ValueError:
        return {}   # a line still being written
    return found if isinstance(found, dict) else {}


def _scratchpad(record):
    """The structured field, at its own place only: anywhere else the same key is data."""
    if record.get("type") != "attachment":
        return None
    attachment = record.get("attachment")
    snapshot = attachment.get("snapshot") if isinstance(attachment, dict) else None
    value = snapshot.get("scratchpadDirectory") if isinstance(snapshot, dict) else None
    return value if isinstance(value, str) else None


def _read_transcript(path, session, main, deadline):
    with open(path, "rb") as handle:
        session.seen = max(session.seen, os.fstat(handle.fileno()).st_mtime)
        for number, line in enumerate(handle):
            if number % 1000 == 0 and time.monotonic() > deadline:
                raise Unavailable("timeout")
            marked = _MARK in line
            if not marked and (session.cwd is not None or _CWD not in line):
                continue
            record = _record(line)
            cwd = record.get("cwd")
            if session.cwd is None and isinstance(cwd, str) and (main or os.path.isabs(cwd)):
                session.cwd = cwd
            folder = _scratchpad(record) if marked else None
            if folder is not None:
                if folder in session.folders:
                    session.folders.remove(folder)
                session.folders.append(folder)


def _transcripts(project_dir):
    """``(session id, path, is the main transcript)`` under one project folder of the config directory."""
    def fail(exc):
        if not isinstance(exc, FileNotFoundError):
            raise Unavailable("transcripts_unreadable")

    for directory, dirs, names in os.walk(project_dir, onerror=fail):
        dirs.sort()
        inside = os.path.relpath(directory, project_dir)
        for name in sorted(names):
            if not name.endswith(".jsonl"):
                continue
            main = inside == "."
            session = name[:-len(".jsonl")] if main else inside.split(os.sep)[0]
            if _SESSION_ID.match(session):
                yield session, os.path.join(directory, name), main


def _merge(session, found):
    session.seen = max(session.seen, found.seen)
    session.cwd = session.cwd if session.cwd is not None else found.cwd
    for folder in found.folders:
        if folder in session.folders:
            session.folders.remove(folder)
        session.folders.append(folder)


def _sessions(configs, deadline, cache):
    """``{session id: Session}``; ``cache`` spares re-reading a transcript that did not change."""
    out = {}
    for config in configs:
        base = os.path.join(config, "projects")
        try:
            names = sorted(os.listdir(base))
        except FileNotFoundError:
            continue
        except OSError:
            raise Unavailable("transcripts_unreadable") from None
        for name in names:
            project_dir = os.path.join(base, name)
            if not os.path.isdir(project_dir):
                continue
            # The main transcripts first: their `cwd` wins over a sub-agent's.
            for session_id, path, main in sorted(_transcripts(project_dir), key=lambda t: not t[2]):
                try:
                    found = os.stat(path)
                    stamp = (found.st_mtime_ns, found.st_size)
                    if path not in cache or cache[path][0] != stamp:
                        cache[path] = (stamp, Session())
                        _read_transcript(path, cache[path][1], main, deadline)
                    _merge(out.setdefault(session_id, Session()), cache[path][1])
                except FileNotFoundError:
                    continue
                except OSError:
                    raise Unavailable("transcripts_unreadable") from None
    return out


def _current_session(table, live, sessions):
    """``(session id, None)`` when this call provably runs inside that session, else ``(None, reason)``.

    The variable alone is not proof: a tool started from inside a session inherits it. The session's
    registered process must be the nearest agent above the caller.
    """
    session = os.environ.get(SESSION_ENV)
    if not session or not _SESSION_ID.match(session):
        return None, "session_unknown"
    me = local_process._caller_pid()
    nearest = next((pid for pid in local_process._chain(table, me)
                    if pid != me and local_process.classify(table[pid]) == "agent"), None)
    if nearest is None or nearest not in live.get(session, ()):
        return None, "session_unknown"
    if session not in sessions or not sessions[session].folders:
        return None, "no_record"
    return session, None


# ── walking a folder ─────────────────────────────────────────────────────────

class Kept(Exception):
    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


def _open_dir(root, path):
    """A descriptor for ``path``, opened one component at a time from ``root``."""
    fd = os.open(root, _DIR_FLAGS)
    try:
        for part in docker._parts(path)[len(docker._parts(root)):]:
            child = os.open(part, _DIR_FLAGS, dir_fd=fd)
            os.close(fd)
            fd = child
    except BaseException:
        os.close(fd)
        raise
    return fd


class Measure:
    def __init__(self, deadline):
        self.deadline = deadline
        self.bytes = self.files = self.entries = self.repositories = 0
        self.newest = 0.0

    def walk(self, fd, device, depth=0):
        """Count what is under ``fd``; raise :class:`Kept` for what must keep the folder."""
        if depth > MAX_DEPTH:
            raise Kept("too_large")
        names = os.listdir(fd)
        if "HEAD" in names and "worktrees" in names and self._holds(fd, "worktrees"):
            raise Kept("worktree_inside")   # a git directory with linked worktrees elsewhere
        for name in names:
            self.entries += 1
            if self.entries > MAX_ENTRIES:
                raise Kept("too_large")
            if self.entries % 500 == 0 and time.monotonic() > self.deadline:
                raise Kept("too_large")
            found = os.stat(name, dir_fd=fd, follow_symlinks=False)
            if found.st_uid != os.getuid():
                raise Kept("not_owned")
            if found.st_dev != device:
                raise Kept("mount_inside")
            self.newest = max(self.newest, found.st_mtime)
            is_dir = stat.S_ISDIR(found.st_mode)
            if name == ".git":
                if not is_dir:
                    raise Kept("worktree_inside")   # a linked worktree points at its repository with a file
                self.repositories += 1
            if is_dir:
                child = os.open(name, _DIR_FLAGS, dir_fd=fd)
                try:
                    self.walk(child, device, depth + 1)
                finally:
                    os.close(child)
            else:
                self.files += 1
                self.bytes += found.st_size

    @staticmethod
    def _holds(fd, name):
        try:
            child = os.open(name, _DIR_FLAGS, dir_fd=fd)
        except OSError:
            return False
        try:
            return bool(os.listdir(child))
        finally:
            os.close(child)


def _remove_children(fd, device):
    """Delete everything under ``fd``; a link is removed, never entered. Returns how many stayed."""
    left = 0
    for name in os.listdir(fd):
        try:
            found = os.stat(name, dir_fd=fd, follow_symlinks=False)
            if found.st_dev != device or name == ".git" and not stat.S_ISDIR(found.st_mode):
                left += 1   # appeared after the check
            elif stat.S_ISDIR(found.st_mode):
                child = os.open(name, _DIR_FLAGS, dir_fd=fd)
                try:
                    inner = _remove_children(child, device)
                finally:
                    os.close(child)
                if inner:
                    left += inner
                else:
                    os.rmdir(name, dir_fd=fd)
            else:
                os.unlink(name, dir_fd=fd)
        except FileNotFoundError:
            continue
        except (OSError, RecursionError):
            left += 1
    return left


def _process_cwds(table):
    """Where every process works; an agent or editor that cannot be placed could be in any folder."""
    uid = os.getuid()
    for proc in table.values():
        if proc.cwd or proc.zombie or proc.ruid != uid:
            continue
        if local_process.classify(proc) in ("agent", "editor"):
            raise Unavailable("process_unreadable")
    return [docker.norm(p.cwd) for p in table.values() if p.cwd and not p.zombie]


def _inside(places, target):
    return any(p is not None and (p == target or docker.within(p, target)) for p in places)


# ── listing ──────────────────────────────────────────────────────────────────

def _owner(cwd, checkouts):
    """The bound checkout a session's ``cwd`` belongs to, the deepest first; ``None`` when none."""
    here = docker.norm(cwd) if cwd else None
    if here is None:
        return None
    holding = [c for c in checkouts if c.norm and (
        here == c.norm or docker.within(here, c.norm) or docker.within(here, c.location))]
    return max(holding, key=lambda c: len(docker._parts(c.norm))) if holding else None


def _identity(*parts):
    return hashlib.sha256(json.dumps(parts, separators=(",", ":")).encode("utf-8", "replace")).hexdigest()


def _iso(moment):
    return datetime.fromtimestamp(moment, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Listing:
    def __init__(self, args, deadline):
        if not hasattr(os, "getuid") or os.listdir not in os.supports_fd or os.unlink not in os.supports_dir_fd:
            raise Unavailable("unsupported_platform")
        ctx = None
        try:
            ctx = docker._open(argparse.Namespace(path=args.path), need_bound=True, probe_engine=False,
                               deadline=deadline)
        except DevteamError:
            if not args.all:
                raise
        self.deadline = deadline
        self.checkouts = docker.all_checkouts(deadline)
        self.scope = None if args.all else ctx.checkout.norm
        self.reader = local_process._reader()
        self.configs = _config_dirs()
        self.roots = _temp_roots()
        self.cache = {}
        self.live = _live_sessions(self.configs)
        self.sessions = _sessions(self.configs, deadline, self.cache)
        table = self.reader.table(deadline)
        self.cwds = _process_cwds(table)
        self.worktrees = self._worktrees()
        self.current_id, self.current_reason = None, "not_requested"
        if args.current:
            self.current_id, self.current_reason = _current_session(table, self.live, self.sessions)
        self.items, self.kept, self.targets = [], [], {}
        self._build()

    def _worktrees(self):
        out = set()
        for checkout in self.checkouts:
            listed = checkout.git_worktrees()
            # A folder that is gone, or was never in a repository, has no worktrees to lose.
            if listed is None and self._in_repository(checkout.path):
                raise Unavailable("worktrees_unreadable")
            out.update(listed or {})
            out.add(checkout.norm)
        return {w for w in out if w}

    @staticmethod
    def _in_repository(path):
        here = os.path.realpath(path)
        if not os.path.isdir(here):
            return False
        while not os.path.lexists(os.path.join(here, ".git")):
            if os.path.dirname(here) == here:
                return False
            here = os.path.dirname(here)
        return True

    def recheck(self, path):
        """Why ``path`` must now be left alone, from a fresh read; ``None`` when nothing changed."""
        _root, item, (_dev, _ino, ids) = self.targets[path]
        deadline = time.monotonic() + DEADLINE
        try:
            live = _live_sessions(self.configs)
            sessions = _sessions(self.configs, deadline, self.cache)
            cwds = _process_cwds(self.reader.table(deadline))
        except local_process.Unavailable as exc:
            return exc.reason
        now_ids = {i for i, s in sessions.items()
                   if any((_temp_path(f, self.roots) or ("", ""))[1] == path for f in s.folders)}
        others = now_ids - {self.current_id} if item["kind"] == "current" else now_ids
        if any(i in live for i in others):
            return "session_live"
        if any(time.time() - sessions[i].seen <= IDLE for i in others):
            return "recent_activity"
        if now_ids != ids:
            return "identity_changed"
        if _inside(cwds, docker.norm(path)):
            return "process_inside"
        return None

    def _recorded(self):
        """``{real path: (root, {session id, ...})}`` for every recorded folder that is still there."""
        out = {}
        for session_id, session in self.sessions.items():
            for recorded in session.folders:
                found = _temp_path(recorded, self.roots)
                if found is not None and os.path.isdir(found[1]):
                    out.setdefault(found[1], (found[0], set()))[1].add(session_id)
        return out

    def _current_folder(self):
        if self.current_id is None:
            return None
        found = _temp_path(self.sessions[self.current_id].folders[-1], self.roots)
        return found[1] if found else None

    def _build(self):
        recorded = self._recorded()
        current = self._current_folder()
        if self.current_id is not None and current not in recorded:
            self.current_reason = "no_record"
        now = time.time()
        for path in sorted(recorded):
            root, ids = recorded[path]
            owners = [_owner(self.sessions[i].cwd, self.checkouts) for i in sorted(ids)]
            if path == current:
                kind, owner = "current", _owner(self.sessions[self.current_id].cwd, self.checkouts)
            else:
                # Every session that records it must belong to a project in scope, else it is not listed.
                if any(o is None or (self.scope and o.norm != self.scope) for o in owners):
                    continue
                kind, owner = "ended", owners[0]
            try:
                item, pin = self._judge(kind, root, path, ids, now)
            except Kept as exc:
                self.kept.append({"path": clean(path), "reason": exc.reason})
                continue
            except (OSError, RecursionError):
                self.kept.append({"path": clean(path), "reason": "unreadable"})
                continue
            if item is not None:
                item["project_id"] = owner.project_id if owner else None
                self.items.append(item)
                self.targets[path] = (root, item, pin)

    def _judge(self, kind, root, path, ids, now):
        if not docker.safe_path(path):
            raise Kept("unsafe_name")
        others = ids - {self.current_id} if kind == "current" else ids
        if any(i in self.live for i in others):
            raise Kept("session_live")
        last = max(self.sessions[i].seen for i in ids)
        # For the current folder only the other sessions count: this one is active by definition.
        if any(now - self.sessions[i].seen <= IDLE for i in others):
            raise Kept("recent_activity")
        target = docker.norm(path)
        if _inside(self.cwds, target):
            raise Kept("process_inside")
        if _inside(self.worktrees, target):
            raise Kept("worktree_inside")
        fd = _open_dir(root, path)
        try:
            found = os.fstat(fd)
            if found.st_uid != os.getuid():
                raise Kept("not_owned")
            measure = Measure(self.deadline)
            measure.walk(fd, found.st_dev)
        finally:
            os.close(fd)
        if not measure.entries:
            return None, None   # nothing to clean
        if kind == "ended":
            # A session without a record may share the folder: what was just written is in use.
            if now - measure.newest <= IDLE:
                raise Kept("recent_activity")
            identity = _identity(kind, path, found.st_dev, found.st_ino, sorted(ids), measure.newest)
        else:
            # The running session writes there all the time: only the folder itself is pinned.
            identity = _identity(kind, path, found.st_dev, found.st_ino)
        item = {"path": clean(path), "id": identity, "kind": kind, "bytes": measure.bytes, "files": measure.files,
                "repositories": measure.repositories, "sessions": len(ids), "last_activity": _iso(last),
                "project_id": None}
        return item, (found.st_dev, found.st_ino, set(ids))


def _providers():
    return {name: "checked" if name == "claude" else "not_checked" for name in providers.ALL_PROVIDERS}


def _body(listing=None, reason=None):
    current = {"offered": False, "reason": reason}
    if listing is not None:
        offered = any(item["kind"] == "current" for item in listing.items)
        current = {"offered": offered, "reason": None if offered else listing.current_reason}
    return {"available": listing is not None, "reason": reason, "providers": _providers(),
            "folders": listing.items if listing else [], "kept": listing.kept if listing else [],
            "current_session": current, "bytes_total": sum(i["bytes"] for i in listing.items) if listing else 0}


def cmd_list(args, emitter):
    try:
        listing = Listing(args, time.monotonic() + DEADLINE)
    except local_process.Unavailable as exc:
        return _body(reason=exc.reason), "temporary folders not checked: {}".format(exc.reason)
    body = _body(listing)
    human = ["{:>12}  {:<7} {}".format(i["bytes"], i["kind"], i["path"]) for i in body["folders"]]
    human += ["kept {}: {}".format(k["path"], k["reason"]) for k in body["kept"]]
    return body, "\n".join(human) if human else "no temporary folders to clean"


# ── cleaning ─────────────────────────────────────────────────────────────────

def _selection(args):
    if list(getattr(args, "raw_argv", None) or [])[:3] != ["temp", "clean", "--apply"]:
        raise UsageError("a temp write must be written as `devteam temp clean --apply ...`",
                         hint="devteam temp clean --apply --path <dir> --folder <id>:<path>",
                         details={"reason": "non_canonical"})
    if not args.folder:
        raise UsageError("nothing selected: pass at least one --folder ID:PATH from `temp list`",
                         details={"reason": "nothing_selected"})
    selected = {}
    for value in args.folder:
        match = _FOLDER_ARG.match(value)
        if not match:
            raise UsageError("--folder takes ID:PATH as printed by `temp list`",
                             details={"reason": "invalid_folder"})
        selected[match.group(2)] = match.group(1)
    return selected


def _clean_one(root, item, pin):
    """``(status, reason)`` after emptying (current) or removing (ended) one listed folder."""
    path = item["path"]
    try:
        parent = _open_dir(root, os.path.dirname(path))
        try:
            fd = os.open(FOLDER_NAME, _DIR_FLAGS, dir_fd=parent)
            try:
                found = os.fstat(fd)
                if (found.st_dev, found.st_ino) != pin[:2]:
                    return "skipped", "identity_changed"
                left = _remove_children(fd, found.st_dev)
            finally:
                os.close(fd)
            if not left and item["kind"] == "ended":
                os.rmdir(FOLDER_NAME, dir_fd=parent)
        finally:
            os.close(parent)
    except (OSError, RecursionError):
        return "failed", "remove_failed"
    return ("failed", "remove_failed") if left else ("done", None)


def cmd_clean(args, emitter):
    selected = _selection(args)
    try:
        listing = Listing(args, time.monotonic() + DEADLINE)
    except local_process.Unavailable as exc:
        raise EnvError("temporary folders cannot be checked: {}".format(exc.reason),
                       details={"reason": exc.reason}) from None
    kept = {entry["path"]: entry["reason"] for entry in listing.kept}
    rows, removed = [], 0
    # The current session's own folder last: the caller may still be using it.
    for path in sorted(selected, key=lambda p: (listing.targets.get(p, ("", {}))[1].get("kind") == "current", p)):
        if path in kept:
            status, reason = "skipped", kept[path]
        elif path not in listing.targets:
            status, reason = "skipped", "not_in_preview"
        elif listing.targets[path][1]["id"] != selected[path]:
            status, reason = "skipped", "identity_changed"
        else:
            root, item, pin = listing.targets[path]
            changed = listing.recheck(path)
            status, reason = ("skipped", changed) if changed else _clean_one(root, item, pin)
            if status == "done":
                removed += item["bytes"]
        rows.append({"path": clean(path), "status": status, "reason": reason})
    counts = {status: sum(r["status"] == status for r in rows) for status in ("done", "skipped", "failed")}
    human = ["{}  {}{}".format(r["path"], r["status"], " ({})".format(r["reason"]) if r["reason"] else "")
             for r in rows]
    return {"results": rows, "counts": counts, "bytes_removed": removed}, "\n".join(human)
