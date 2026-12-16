"""Machine identity recovery: describe the machine subtrees, adopt one, or merge one in.

``adopt`` only repoints ``machine-id``. ``merge`` copies another subtree's registry entries
and ``projects/<id>/`` folders into this machine's subtree where they are absent. Neither
deletes, moves or overwrites a record under ``machines/`` (No-Destruction Rule).
"""

from __future__ import annotations

import os
import shutil
import tempfile

from . import jsonio, lock, paths, registry
from .errors import ConflictError, EnvError, UsageError

SESSION_FILE = "account-session.json"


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


def describe_subtree(machine_id, previous_ids=()):
    subtree = paths.machines_dir() / machine_id
    return {
        "id": machine_id,
        "projects": _project_count(subtree),
        "session": (subtree / SESSION_FILE).is_file(),
        "earlier_identity": machine_id in previous_ids,
    }


def subtree_summary(item):
    count = "unreadable registry" if item["projects"] is None else "{} project(s)".format(item["projects"])
    parts = [count, "holds a signed-in session" if item["session"] else "no session"]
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
            for project_id in plan["folders"]:
                _copy_folder(subtree / "projects" / project_id, paths.machine_project_dir(project_id, current))
            if plan["entries"]:
                data = registry.load()
                for project_id, entry in plan["entries"].items():
                    data["projects"].setdefault(project_id, entry)
                data["schema"] = registry.SCHEMA
                registry.save(data)
    return _merge_payload(value, current, plan, applied=True)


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


def _plan(subtree, current):
    """What a merge of ``subtree`` would copy and what it would skip. Reads only."""
    source = _source_entries(subtree)
    mine = registry.entries()
    taken = {
        entry.get("path"): project_id for project_id, entry in mine.items() if isinstance(entry, dict)
    }
    entries, folders, conflicts = {}, [], []

    def conflict(project_id, kind, reason):
        conflicts.append({"project_id": project_id, "kind": kind, "reason": reason})

    for project_id, entry in sorted(source.items()):
        path = entry.get("path") if isinstance(entry, dict) else None
        if project_id in mine:
            conflict(project_id, "registry", "already registered on this machine")
        elif not isinstance(path, str) or not path:
            conflict(project_id, "registry", "the entry has no usable path")
        elif path in taken:
            conflict(project_id, "registry", "{} is already registered as {}".format(path, taken[path]))
        else:
            entries[project_id] = entry
            taken[path] = project_id

    projects = subtree / "projects"
    names = sorted(os.listdir(str(projects))) if projects.is_dir() and not paths.is_link(projects) else []
    for project_id in names:
        folder = projects / project_id
        if project_id.startswith(".") or paths.is_link(folder) or not folder.is_dir():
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
    return {"entries": entries, "folders": folders, "conflicts": conflicts}


def _same_path(theirs, ours):
    if not isinstance(theirs, dict) or not isinstance(ours, dict):
        return False
    return bool(ours.get("path")) and theirs.get("path") == ours.get("path")


def _skip_links_and_locks(directory, names):
    return [
        name for name in names
        if name.endswith(".lock") or paths.is_link(os.path.join(directory, name))
    ]


def _copy_folder(source, target):
    """Copy into a staging sibling, then rename: the folder appears whole or not at all."""
    jsonio.ensure_dir(target.parent)
    staging = tempfile.mkdtemp(prefix=".incoming-", dir=str(target.parent))
    try:
        copied = os.path.join(staging, "folder")
        shutil.copytree(str(source), copied, ignore=_skip_links_and_locks)
        if os.path.lexists(str(target)):
            raise ConflictError(
                "{} appeared while copying".format(target),
                hint="Run the command again; the folder will be reported as a conflict.",
            )
        os.rename(copied, str(target))
    except (OSError, shutil.Error) as exc:
        raise EnvError("cannot copy {} to {}: {}".format(source, target, exc)) from exc
    finally:
        shutil.rmtree(staging, ignore_errors=True)


def _merge_payload(value, current, plan, applied):
    entries = [
        {"project_id": project_id, "path": entry["path"]} for project_id, entry in sorted(plan["entries"].items())
    ]
    return {
        "machine_id": current,
        "source_machine_id": value,
        "machine_dir": str(paths.machines_dir() / current) if current else None,
        "source_dir": str(paths.machines_dir() / value),
        "applied": applied,
        "changed": applied and bool(entries or plan["folders"]),
        "entries": entries,
        "folders": list(plan["folders"]),
        "conflicts": plan["conflicts"],
    }


def merge_human(payload):
    applied = payload["applied"]
    lines = []
    if not payload["entries"] and not payload["folders"]:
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
