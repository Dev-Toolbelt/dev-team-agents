"""Machine identity recovery: describe the machine subtrees, adopt one, or merge one in.

``adopt`` only repoints ``machine-id``. ``merge`` copies another subtree's registry entries
and ``projects/<id>/`` folders into this machine's subtree where they are absent. Neither
deletes, moves or overwrites a record under ``machines/`` (No-Destruction Rule).
"""

from __future__ import annotations

import os
import shutil
import tempfile

from . import jsonio, lock, paths, project, registry
from .errors import ConflictError, EnvError, UsageError

SESSION_FILE = "account-session.json"

#: Never taken from another subtree: a credential means nothing outside the host that set it
#: (ADR-0010), and an audit trail must not hold two hosts' reads. Casefolded basenames.
_NEVER_COPIED = ("qa-sessions", "audit.log")
_NEVER_COPIED_PREFIX = "credentials.local.json"


def _project_count(subtree):
    """Bound projects in a subtree's registry, or None when it cannot be read."""
    try:
        data = jsonio.read_json(subtree / "registry.json", default=None)
    except EnvError:
        return None
    if data is None:
        return 0
    projects = data.get("projects") if isinstance(data, dict) else None
    return len(projects) if isinstance(projects, dict) else None


def _recoverable_count(subtree):
    """Projects in ``subtree`` that are missing here and that `merge` would copy, or None when
    its registry, or this machine's while there is something to compare, cannot be read.

    No git worktree probe, and a network path is never touched: an unreachable share would
    stall `doctor`, so it is not counted. `merge` still checks it.
    """
    try:
        mine = registry.entries()
    except EnvError:
        mine = None
    try:
        source = _source_entries(subtree)
    except EnvError:
        return None
    if not source:
        return 0
    if mine is None:
        return None
    taken = _taken_paths(mine)
    count = 0
    for project_id, entry in sorted(source.items()):
        if _is_network_path(entry):
            continue
        if _entry_problem(project_id, entry, mine, taken) is None:
            taken[entry["path"]] = project_id
            count += 1
    return count


def _is_network_path(entry):
    path = entry.get("path") if isinstance(entry, dict) else None
    # The raw string, not splitdrive: it misses mixed slashes and, before Python 3.12, a triple one.
    # A local junction or symlink to a share is still followed, so this is not complete protection.
    return isinstance(path, str) and path.replace("/", "\\").startswith("\\\\")


def describe_subtree(machine_id, previous_ids=()):
    subtree = paths.machines_dir() / machine_id
    projects = _project_count(subtree)
    session = (subtree / SESSION_FILE).is_file()
    # An unreadable registry may hold projects, so it is never reported as empty.
    if projects != 0:
        kind = "projects"
    else:
        kind = "session-only" if session else "empty"
    return {
        "id": machine_id,
        "projects": projects,
        "session": session,
        "earlier_identity": machine_id in previous_ids,
        "kind": kind,
        "recoverable_projects": _recoverable_count(subtree),
    }


def subtree_summary(item):
    count = "unreadable registry" if item["projects"] is None else "{} project(s)".format(item["projects"])
    parts = [count, "holds a signed-in session" if item["session"] else "no session"]
    if item["recoverable_projects"]:
        parts.insert(1, "{} recoverable".format(item["recoverable_projects"]))
    if item["earlier_identity"]:
        parts.append("an earlier identity of this machine")
    return "{} ({})".format(item["id"], ", ".join(parts))


def adopt(target):
    """Make ``target`` this machine's id. Returns the --json payload."""
    value = (target or "").strip()
    if not paths.is_machine_id(value):
        raise UsageError(
            "{!r} is not a machine id".format(target),
            hint="Pass a lowercase UUID, one of the folders under {}.".format(paths.machines_dir()),
        )
    if os.environ.get(paths.MACHINE_ID_ENV):
        raise EnvError(
            "{} is set, so the recorded machine id is not in use".format(paths.MACHINE_ID_ENV),
            hint="Unset it, then run the command again.",
        )
    subtree = paths.machines_dir() / value
    if not subtree.is_dir():
        raise EnvError(
            "no machine record set {} in {}".format(value, paths.machines_dir()),
            hint="Run `devteam doctor` to list the machine record sets that exist.",
        )
    record_file = paths.machine_id_file()
    with lock.store_lock("machine-adopt"):
        recorded, host, history = paths.read_machine_record(record_file)
        if recorded == value:
            return _payload(value, None, False)
        previous = list(history)
        if recorded:
            previous.append(paths.replaced_entry(recorded, host))
        record = {"id": value, "created_on": paths.machine_host()}
        if previous:
            record["previous"] = previous
        jsonio.write_json_atomic(record_file, record)
        paths.reset_machine_id_cache()
    return _payload(value, recorded, True)


def _payload(value, replaced, changed):
    info = describe_subtree(value)
    return {
        "machine_id": value,
        "previous_machine_id": replaced,
        "changed": changed,
        "machine_dir": str(paths.machines_dir() / value),
        "projects": info["projects"],
        "session": info["session"],
    }


def human(payload):
    if not payload["changed"]:
        return "machine {} is already this machine's id; nothing changed".format(payload["machine_id"])
    lines = ["this machine now uses {}".format(payload["machine_id"])]
    if payload["previous_machine_id"]:
        lines.append(
            "the replaced record set {} was kept untouched in {}".format(
                payload["previous_machine_id"], paths.machines_dir()
            )
        )
    lines.append(
        "{} project(s); {}".format(
            "?" if payload["projects"] is None else payload["projects"],
            "signed-in session present" if payload["session"] else "no signed-in session",
        )
    )
    return "\n".join(lines)


def merge(source, apply=False):
    """Copy what this machine's subtree lacks from subtree ``source``. Returns the --json payload.

    Without ``apply`` it only reads: no lock (a lock is a directory in the store) and no
    machine id is minted.
    """
    value = (source or "").strip()
    if not paths.is_machine_id(value):
        raise UsageError(
            "{!r} is not a machine id".format(source),
            hint="Pass a lowercase UUID, one of the folders under {}.".format(paths.machines_dir()),
        )
    subtree = paths.machines_dir() / value
    if not subtree.is_dir():
        raise EnvError(
            "no machine record set {} in {}".format(value, paths.machines_dir()),
            hint="Run `devteam doctor` to list the machine record sets that exist.",
        )
    if not apply:
        current = paths.machine_id(create=False)
        _refuse_self(value, current)
        return _merge_payload(value, current, _plan(subtree, current), applied=False)
    with lock.store_lock("machine-adopt"):
        current = paths.machine_id()
        _refuse_self(value, current)
        with lock.store_lock("registry"):
            plan = _plan(subtree, current)
            _copy_folders(subtree, current, plan)
            if plan["entries"]:
                data = registry.load()
                for project_id, entry in plan["entries"].items():
                    data["projects"].setdefault(project_id, entry)
                data["schema"] = registry.SCHEMA
                registry.save(data)
    return _merge_payload(value, current, plan, applied=True)


def _copy_folders(subtree, current, plan):
    """Copy the planned folders. One that fails is reported and takes only its own entry with it."""
    for project_id in list(plan["folders"]):
        try:
            _copy_folder(subtree / "projects" / project_id, paths.machine_project_dir(project_id, current))
        except (ConflictError, EnvError) as exc:
            plan["folders"].remove(project_id)
            plan["conflicts"].append(_conflict(project_id, "folder", "could not be copied: {}".format(exc.message)))
            plan["problems"].append({"project_id": project_id, "error": exc.message, "reason": None})
            if plan["entries"].pop(project_id, None) is not None:
                plan["conflicts"].append(_conflict(project_id, "registry", "its folder could not be copied"))


def _conflict(project_id, kind, reason):
    return {"project_id": project_id, "kind": kind, "reason": reason}


def _is_project_id(value):
    return isinstance(value, str) and bool(project._UUID_RE.fullmatch(value))


def _identity_problem(project_id, path):
    """Why ``path`` is not this machine's checkout of ``project_id``, or None when it is.

    The path was recorded by another record set: `sync --all` would bind whatever folder sits
    there now, so only the folder's own ``project.json`` can vouch for it.
    """
    if not os.path.isabs(path) or not os.path.isdir(path):
        return "{} does not exist on this machine".format(path)
    try:
        data = project.load(path)
    except (EnvError, OSError) as exc:
        return "the project.json in {} cannot be read: {}".format(path, getattr(exc, "message", exc))
    if data is None:
        return "{} has no {}/{}".format(path, project.PROJECT_DIR, project.PROJECT_FILE)
    if data["project_id"] != project_id:
        return "{} belongs to project {}".format(path, data["project_id"])
    return None


def _with_own_worktrees(project_id, entry, conflicts):
    """``entry`` without the recorded worktrees its repository does not vouch for."""
    if "worktrees" not in entry and "worktree_versions" not in entry:
        return entry
    recorded = entry.get("worktrees")
    kept = []
    for worktree in recorded if isinstance(recorded, list) else []:
        if isinstance(worktree, str) and os.path.isabs(worktree) and project.is_worktree_of(entry["path"], worktree):
            kept.append(worktree)
        else:
            conflicts.append(
                _conflict(project_id, "worktree", "{} is not a worktree of {}".format(worktree, entry["path"]))
            )
    cleaned = dict(entry)
    if "worktrees" in entry:
        cleaned["worktrees"] = kept
    if "worktree_versions" in entry:
        versions = entry["worktree_versions"]
        cleaned["worktree_versions"] = {
            worktree: version
            for worktree, version in (versions.items() if isinstance(versions, dict) else ())
            if worktree in kept
        }
    return cleaned


def _refuse_self(value, current):
    if value == current:
        raise UsageError(
            "{} is this machine's own record set".format(value),
            hint="Pass the id of another folder under {}.".format(paths.machines_dir()),
        )


def _source_entries(subtree):
    path = subtree / "registry.json"
    data = jsonio.read_json(path, default=None)
    if data is None:
        return {}
    if not isinstance(data, dict) or not isinstance(data.get("projects"), dict):
        raise EnvError(
            "{} is not a valid registry".format(path),
            hint="Fix the file by hand, then run the command again. Nothing was copied.",
        )
    schema = data.get("schema")
    if isinstance(schema, int) and schema > registry.SCHEMA:
        raise EnvError(
            "registry schema {} in {} is newer than this CLI understands (max {})".format(
                schema, path, registry.SCHEMA
            ),
            hint="Update dev-team-agents.",
        )
    return data["projects"]


def _taken_paths(mine):
    return {entry.get("path"): project_id for project_id, entry in mine.items() if isinstance(entry, dict)}


def _entry_problem(project_id, entry, mine, taken):
    """Why this registry entry of another subtree cannot be taken, or None when it proves itself."""
    path = entry.get("path") if isinstance(entry, dict) else None
    if not _is_project_id(project_id):
        return "the key is not a project id"
    if project_id in mine:
        return "already registered on this machine"
    if not isinstance(path, str) or not path:
        return "the entry has no usable path"
    if entry.get("mode") not in registry.VALID_MODES:
        return "unknown bind mode: {!r}".format(entry.get("mode"))
    if path in taken:
        return "{} is already registered as {}".format(path, taken[path])
    return _identity_problem(project_id, path)


def _plan(subtree, current):
    """What a merge of ``subtree`` would copy and what it would skip. Reads only."""
    source = _source_entries(subtree)
    mine = registry.entries()
    taken = _taken_paths(mine)
    entries, folders, conflicts = {}, [], []

    def conflict(project_id, kind, reason):
        conflicts.append(_conflict(project_id, kind, reason))

    for project_id, entry in sorted(source.items()):
        problem = _entry_problem(project_id, entry, mine, taken)
        if problem:
            conflict(project_id, "registry", problem)
        else:
            entries[project_id] = _with_own_worktrees(project_id, entry, conflicts)
            taken[entry["path"]] = project_id

    projects = subtree / "projects"
    names = sorted(os.listdir(str(projects))) if projects.is_dir() and not paths.is_link(projects) else []
    for project_id in names:
        folder = projects / project_id
        if paths.is_link(folder) or not folder.is_dir():
            continue
        if not _is_project_id(project_id):
            conflict(project_id, "folder", "the folder name is not a project id")
            continue
        theirs, ours = source.get(project_id), mine.get(project_id)
        if current is not None and os.path.lexists(str(paths.machine_project_dir(project_id, current))):
            conflict(project_id, "folder", "projects/{} already exists on this machine".format(project_id))
        elif project_id in source and project_id not in entries and not _same_path(theirs, ours):
            # Its bind manifest describes a bind this machine is not taking.
            conflict(project_id, "folder", "its registry entry was not copied")
        elif project_id not in source and ours is not None:
            conflict(project_id, "folder", "registered on this machine, and the other set has no entry to compare")
        else:
            folders.append(project_id)
    return {"entries": entries, "folders": folders, "conflicts": conflicts, "problems": []}


def _same_path(theirs, ours):
    if not isinstance(theirs, dict) or not isinstance(ours, dict):
        return False
    return bool(ours.get("path")) and theirs.get("path") == ours.get("path")


def _skipped_names(directory, names):
    return [
        name for name in names
        if name.endswith(".lock")
        or name.casefold() in _NEVER_COPIED
        or name.casefold().startswith(_NEVER_COPIED_PREFIX)
        or paths.is_link(os.path.join(directory, name))
    ]


def _copy_folder(source, target):
    """Copy into a staging sibling, then rename: the folder appears whole or not at all."""
    staging = None
    try:
        jsonio.ensure_dir(target.parent)
        staging = tempfile.mkdtemp(prefix=".incoming-", dir=str(target.parent))
        copied = os.path.join(staging, "folder")
        shutil.copytree(str(source), copied, ignore=_skipped_names)
        if os.path.lexists(str(target)):
            raise ConflictError(
                "{} appeared while copying".format(target),
                hint="Run the command again; the folder will be reported as a conflict.",
            )
        os.rename(copied, str(target))
    except (OSError, shutil.Error) as exc:
        raise EnvError("cannot copy {} to {}: {}".format(source, target, exc)) from exc
    finally:
        if staging is not None:
            shutil.rmtree(staging, ignore_errors=True)


def _is_earlier_identity(value):
    _, _, history = paths.read_machine_record(paths.machine_id_file())
    return any(str(entry.get("id")) == value for entry in history)


def _merge_payload(value, current, plan, applied):
    entries = [
        {"project_id": project_id, "path": entry["path"]} for project_id, entry in sorted(plan["entries"].items())
    ]
    return {
        "machine_id": current,
        "source_machine_id": value,
        "source_is_earlier_identity": _is_earlier_identity(value),
        "machine_dir": str(paths.machines_dir() / current) if current else None,
        "source_dir": str(paths.machines_dir() / value),
        "applied": applied,
        "changed": applied and bool(entries or plan["folders"]),
        "entries": entries,
        "folders": list(plan["folders"]),
        "conflicts": plan["conflicts"],
        "problems": plan["problems"],
    }


def merge_human(payload):
    applied = payload["applied"]
    lines = [
        "{} is {} earlier identity of this machine".format(
            payload["source_machine_id"],
            "an" if payload["source_is_earlier_identity"] else "not a recorded",
        )
    ]
    failed = len(payload["problems"])
    if not payload["entries"] and not payload["folders"]:
        if failed:
            lines.append(
                "nothing was copied from {}: {} folder(s) could not be copied".format(
                    payload["source_machine_id"], failed
                )
            )
        else:
            lines.append("nothing to copy from {}".format(payload["source_machine_id"]))
    else:
        verb = "copied" if applied else "would copy"
        for item in payload["entries"]:
            lines.append("{} registry entry {} ({})".format(verb, item["project_id"], item["path"]))
        for project_id in payload["folders"]:
            lines.append("{} folder projects/{}".format(verb, project_id))
    for item in payload["conflicts"]:
        lines.append("conflict, skipped: {} {} ({})".format(item["kind"], item["project_id"], item["reason"]))
    if payload["changed"]:
        lines.append("{} was left untouched".format(payload["source_dir"]))
        lines.append("run `devteam sync --all` to point the copied projects at this machine's records")
    elif not applied and (payload["entries"] or payload["folders"]):
        lines.append("dry run; nothing was written. Run again with --apply to copy")
    return "\n".join(lines)
