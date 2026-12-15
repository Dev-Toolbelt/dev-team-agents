"""Machine identity recovery: describe the machine subtrees and adopt an earlier one.

``adopt`` only repoints ``machine-id``; it never deletes, moves or rewrites anything
under ``machines/`` (No-Destruction Rule).
"""

from __future__ import annotations

import os

from . import jsonio, lock, paths
from .errors import EnvError, UsageError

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
