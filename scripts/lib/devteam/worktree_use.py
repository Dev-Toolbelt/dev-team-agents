"""Which linked worktrees are in use right now (ADR-0125): the guard ``git cleanup`` and ``process list`` share.

Read-only. A worktree is in use when a live autopilot run, an unfinished sprint orchestration, a session that
has not ended, or an agent or editor process works in it. A record that cannot be read and could still be live
counts as in use; one older than that record type's live window is ignored, so a corrupt file does not block
forever.
"""

from __future__ import annotations

import os
import time
from pathlib import Path

from . import autopilot, docker, jsonio, project, sprint_orchestration, tasks
from .errors import DevteamError

#: How long an unseen session, or an unreadable record, still protects a worktree.
#: Longer than the board's `tasks.DEFAULT_ENDED_AFTER` on purpose: a display threshold must not widen cleanup.
SESSION_WINDOW = 6 * 3600
RUN_WINDOW = 48 * 3600

_READ_ERRORS = (DevteamError, OSError, ValueError, TypeError, AttributeError, KeyError)


def evidence(root, paths, deadline=None):
    """``{realpath: (reason, detail)}`` for each of ``paths`` that is in use; a path that is free is absent."""
    return inspect(root, paths, deadline)[0]


def hosts_in(paths, deadline=None):
    """``local_process.hosts_in``: ``{realpath: ["agent"|"editor", ...]}``, or ``None`` when not checked."""
    try:
        from . import local_process  # imported here: it reads this module too
    except ImportError:
        return None
    return local_process.hosts_in(paths, deadline=deadline)


def inspect(root, paths, deadline=None):
    """``(evidence, processes_checked)``; the second is true when the process check returned a result.

    One path may match several sources; the first of autopilot run, sprint run, session, unreadable record
    is reported.
    """
    reals = list(dict.fromkeys(os.path.realpath(str(p)) for p in paths))
    targets = {real: docker.norm(real) for real in reals}
    now = time.time()
    found = {}
    directories, unknown = _state_dirs(root, reals)
    unknown = _autopilot_runs(directories, targets, now, found) or unknown
    unknown = _sprint_runs(directories, targets, now, found) or unknown
    unknown = _sessions(directories, targets, now, found) or unknown
    hosts = hosts_in(reals, deadline=deadline)
    if hosts is not None:
        by_norm = {docker.norm(path): kinds for path, kinds in hosts.items()}
        for real, target in targets.items():
            kinds = by_norm.get(target)
            if kinds:
                found.setdefault(real, ("session_active", ", ".join(sorted(set(kinds)))))
    if unknown:
        for real in reals:
            found.setdefault(real, ("use_unknown", None))
    return found, hosts is not None and getattr(hosts, "complete", True)


def _state_dirs(root, reals):
    """``(directories, unknown)``: the machine-local state directories that may hold records about ``reals``.

    On layout 1 a checkout has a state directory of its own, so the main checkout, ``root`` and each worktree
    are all asked. A worktree that cannot be resolved adds nothing; the project's own root failing is unknown.
    """
    directories, unknown = [], False
    candidates = [(root, True)]
    try:
        candidates.insert(0, (project.main_checkout(root), True))
    except _READ_ERRORS:
        unknown = True
    for candidate, required in candidates + [(real, False) for real in reals]:
        try:
            directory = Path(project.state_dir(candidate))
        except _READ_ERRORS:
            unknown = unknown or required
            continue
        if directory not in directories:
            directories.append(directory)
    return directories, unknown


def _listing(directory):
    """``(names, unknown)`` of ``directory``; a directory that is not there holds nothing."""
    try:
        return sorted(os.listdir(str(directory))), False
    except (FileNotFoundError, NotADirectoryError):
        return [], False
    except OSError:
        return [], True


def _recent(file, window, now):
    """Whether the unreadable ``file`` changed within ``window``; a file that is gone is not recent."""
    try:
        return now - os.stat(str(file)).st_mtime <= window
    except (FileNotFoundError, NotADirectoryError):
        return False
    except OSError:
        return True


def _mark(found, targets, worked, reason, detail):
    """Record ``reason`` for every target that is, or contains, one of the ``worked`` directories."""
    places = [docker.norm(os.path.realpath(w)) for w in worked if isinstance(w, str) and os.path.isabs(w)]
    for real, target in targets.items():
        if any(place is not None and (place == target or docker.within(place, target)) for place in places):
            found.setdefault(real, (reason, detail))


def _autopilot_runs(directories, targets, now, found):
    unknown = False
    for directory in directories:
        base = directory / autopilot.RUNS_DIR
        names, failed = _listing(base)
        unknown = unknown or failed
        for name in names:
            if not autopilot._RUN_ID.match(name):
                continue
            file = base / name / autopilot.RUN_FILE
            try:
                os.stat(str(file))
                run = jsonio.read_json(file)
                if not autopilot._valid_run(run):
                    raise ValueError("not a run record")
                if run["status"] == "ended" or autopilot._past_hard_max(run, now):
                    continue
                _mark(found, targets, autopilot._run_worktrees(run), "autopilot_run_active", name)
            except FileNotFoundError:
                continue  # no run written yet
            except _READ_ERRORS:
                unknown = unknown or _recent(file, RUN_WINDOW, now)
    return unknown


def _sprint_runs(directories, targets, now, found):
    unknown = False
    for directory in directories:
        base = directory / sprint_orchestration.DIR
        names, failed = _listing(base)
        unknown = unknown or failed
        for name in names:
            if not name.startswith("so-"):
                continue
            file = base / name / sprint_orchestration.FILE
            try:
                os.stat(str(file))
                record = jsonio.read_json(file)
                if not isinstance(record, dict) or record.get("schema") != sprint_orchestration.SCHEMA:
                    raise ValueError("not an orchestration record")
                if record.get("finished_at"):
                    continue
                worked = [s.get("worktree") for s in record["sprints"].values()
                          if s.get("state") not in sprint_orchestration.TERMINAL]
                _mark(found, targets, worked, "sprint_run_active", name)
            except FileNotFoundError:
                continue
            except _READ_ERRORS:
                unknown = unknown or _recent(file, RUN_WINDOW, now)
    return unknown


def _sessions(directories, targets, now, found):
    unknown = False
    for directory in directories:
        base = directory / tasks.TASKS_DIR
        names, failed = _listing(base)
        unknown = unknown or failed
        for name in names:
            if not name.endswith(".json") or name.startswith("."):
                continue
            file = base / name
            try:
                record = tasks._load(file)
                if record is None:
                    raise ValueError("not a session record")
                if tasks._session_status(record, now, SESSION_WINDOW) == "ended":
                    continue
                worked = [record.get("cwd")]
                for task in record["tasks"]:
                    if task.get("status") == "in_progress":
                        worktree = tasks._worktree_view(task.get("worktree"))
                        worked.append(worktree["path"] if worktree else None)
                provider = record.get("provider")
                _mark(found, targets, worked, "session_active", provider if isinstance(provider, str) else None)
            except _READ_ERRORS:
                unknown = unknown or _recent(file, SESSION_WINDOW, now)
    return unknown
