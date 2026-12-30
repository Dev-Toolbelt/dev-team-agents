"""Durable control plane for dependency-driven sprint forks.

The record is deliberately machine-local.  It records native conversation ids and
absolute worktree paths, which are observations of this host, never portable
project configuration.  Native UI calls stay outside this module: callers first
record an intent, then attach the identity returned by the host tool.
"""

from __future__ import annotations

import hashlib
import os
import re
import subprocess
import time
import uuid
from pathlib import Path

from . import jsonio, lock, nocwd, project
from .errors import ConflictError, EnvError, UsageError

SCHEMA = 1
DIR = "sprint-orchestrations"
FILE = "run.json"
LOCK = ".sprint-orchestrations.lock"
STATES = ("planned", "ready", "creating-fork", "running", "reviewing", "ready-to-integrate", "integrating", "integrated", "blocked", "failed", "cancelled")
ACTIVE = frozenset(("creating-fork", "running", "reviewing", "ready-to-integrate", "integrating"))
TERMINAL = frozenset(("integrated", "blocked", "failed", "cancelled"))


def parent_fingerprint(action, root, scope=None, base=None, max_parallel=None, integration_mode=None, *, run_id=None, sprint=None, operation_key=None, reviewed_head=None, fields=()):
    """Canonical hook/CLI match material for the parent prepare transition.

    It intentionally contains no session id or free-form prompt.  The hook binds
    this exact bounded request to the session that supplied the user answer.
    """
    if action == "integrate":
        if not all(isinstance(value, str) and value for value in (run_id, sprint, operation_key, reviewed_head)):
            raise UsageError("integration fingerprint requires the exact run, sprint, operation and reviewed head")
        return "|".join((action, os.path.realpath(str(root)), run_id, sprint, operation_key, base or "", reviewed_head))
    if action in ("intent", "attach", "admit", "record-run", "review", "cancel", "finish"):
        values = (run_id, *fields)
        if any(not isinstance(value, str) or not value for value in values):
            raise UsageError("{} fingerprint has invalid fields".format(action))
        return "|".join((action, os.path.realpath(str(root)), *values))
    if action != "prepare":
        raise UsageError("unsupported orchestration parent action")
    return "|".join((action, os.path.realpath(str(root)), scope or "all", base or "", str(max_parallel), integration_mode or ""))


def root_dir(root):
    return project.state_dir(root) / DIR


def _path(root, run_id):
    if not isinstance(run_id, str) or not re.fullmatch(r"so-\d{8}-\d{6}-[0-9a-f]{8}", run_id):
        raise UsageError("invalid sprint orchestration id")
    base = root_dir(root).resolve()
    path = (base / run_id / FILE).resolve()
    if base not in path.parents:
        raise UsageError("invalid sprint orchestration id")
    return path


def _lock(root):
    return lock.Lock(project.state_dir(root) / LOCK, timeout=5.0)


def _read(root, run_id):
    data = jsonio.read_json(_path(root, run_id))
    if not isinstance(data, dict) or data.get("schema") != SCHEMA:
        raise EnvError("sprint orchestration {} is unreadable".format(run_id))
    return data


def _write(root, record):
    jsonio.write_json_atomic(_path(root, record["id"]), record)


def _now():
    return int(time.time())


def _git(root, *args):
    return subprocess.run(["git", *args], cwd=str(root), stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, check=False, text=True,
                          env=nocwd.user_env())  # a merge runs the project's hooks


def _base_worktree(root, branch):
    found = _git(root, "worktree", "list", "--porcelain")
    if found.returncode:
        raise EnvError("cannot inspect Git worktrees")
    current = None
    for line in found.stdout.splitlines() + [""]:
        if line.startswith("worktree "):
            current = line[9:]
        elif line == "" and current:
            # `branch refs/heads/<name>` occurs before the record terminator.
            # Re-read this one path rather than trusting output ordering from a caller.
            got = _git(current, "symbolic-ref", "--short", "-q", "HEAD")
            if got.returncode == 0 and got.stdout.strip() == branch:
                return os.path.realpath(current)
            current = None
    raise ConflictError("no checked-out worktree owns base branch {}".format(branch))


def _validate_branch(root, branch):
    if not isinstance(branch, str) or not branch or branch.startswith("-"):
        raise UsageError("invalid base branch")
    checked = _git(root, "check-ref-format", "--branch", branch)
    if checked.returncode:
        raise UsageError("invalid base branch")
    return branch


def _clean(worktree):
    return _git(worktree, "status", "--porcelain").returncode == 0 and not _git(worktree, "status", "--porcelain").stdout.strip()


def _base_head(root, branch):
    _validate_branch(root, branch)
    got = _git(root, "rev-parse", "{}^{{commit}}".format(branch))
    if got.returncode:
        raise UsageError("base branch {} is not a commit".format(branch))
    return got.stdout.strip()


def _head_at(worktree):
    got = _git(worktree, "rev-parse", "HEAD")
    if got.returncode:
        raise ConflictError("sprint worktree has no readable HEAD")
    return got.stdout.strip()


def _is_ancestor(root, ancestor, descendant):
    return _git(root, "merge-base", "--is-ancestor", ancestor, descendant).returncode == 0


def _admitted_checkout(root, state, expected_head=None):
    """Refuse a moved, detached, foreign, or regressed child checkout."""
    worktree, branch, starting = state.get("worktree"), state.get("branch"), state.get("starting_commit")
    if not all(isinstance(value, str) and value for value in (worktree, branch, starting)):
        raise ConflictError("sprint has no admitted checkout")
    if not os.path.isdir(worktree) or os.path.realpath(worktree) != worktree:
        raise ConflictError("admitted sprint checkout is no longer valid")
    child_root = _git(worktree, "rev-parse", "--show-toplevel")
    if child_root.returncode or os.path.realpath(child_root.stdout.strip()) != worktree:
        raise ConflictError("admitted sprint checkout is not a repository root")
    if os.path.realpath(str(project.main_checkout(worktree))) != os.path.realpath(str(project.main_checkout(root))):
        raise ConflictError("admitted sprint checkout belongs to another project")
    current_branch = _git(worktree, "symbolic-ref", "--short", "-q", "HEAD")
    if current_branch.returncode or current_branch.stdout.strip() != branch:
        raise ConflictError("admitted sprint branch changed")
    head = _head_at(worktree)
    if expected_head and head != expected_head:
        raise ConflictError("reviewed head no longer matches the admitted sprint checkout")
    if not _is_ancestor(root, starting, head):
        raise ConflictError("admitted sprint history no longer descends from its starting commit")
    return head


def _unique(values, label):
    values = list(values or ())
    if not values or any(not isinstance(value, str) or not value for value in values):
        raise UsageError("{} must name at least one sprint".format(label))
    if len(set(values)) != len(values):
        raise UsageError("{} has duplicate sprint ids".format(label))
    return sorted(values)


def create(root, *, parent_session, base_branch, graph, grant_id, integration_mode="ask-before-each-merge", max_parallel=3):
    """Create a scheduler record from a previously validated graph and parent grant.

    This validates only data supplied by trusted caller layers.  Consent validation
    is owned by the hook/Autopilot layer; a caller cannot turn arbitrary text into a
    grant by invoking this function.
    """
    if not isinstance(parent_session, str) or not parent_session:
        raise UsageError("a trusted parent session is required")
    if not isinstance(grant_id, str) or not grant_id:
        raise UsageError("a captured orchestration grant is required")
    if integration_mode not in ("ask-before-each-merge", "merge-locally-after-quality-gate"):
        raise UsageError("invalid integration mode")
    if type(max_parallel) is not int or not 1 <= max_parallel <= 16:
        raise UsageError("max parallel sprints must be between 1 and 16")
    if not isinstance(graph, dict) or graph.get("errors"):
        raise ConflictError("the sprint graph has errors and cannot be orchestrated", details={"graph": graph})
    # Graph includes out-of-scope ancestors.  Keep them as read-only evidence so
    # a dependency cannot disappear and accidentally make its dependent runnable.
    nodes = [node for node in (graph.get("nodes") or []) if isinstance(node, dict)]
    if not isinstance(nodes, list) or not nodes:
        raise UsageError("the sprint graph has no sprints")
    ids = _unique((node.get("id") for node in nodes if isinstance(node, dict)), "graph")
    node_by_id = {node["id"]: node for node in nodes}
    now = _now()
    run_id = "so-{}-{}".format(time.strftime("%Y%m%d-%H%M%S", time.localtime(now)), uuid.uuid4().hex[:8])
    base_branch = _validate_branch(root, base_branch)
    base_head = _base_head(root, base_branch)
    record = {
        "schema": SCHEMA, "id": run_id, "created_at": now, "updated_at": now,
        "parent_session": parent_session, "grant_id": grant_id,
        "base": {"branch": base_branch, "head": base_head},
        "graph": {"revision": graph.get("approval_revision", graph.get("revision")), "scope": graph.get("scope"), "ids": ids},
        "integration": {"mode": integration_mode, "granted": False, "lock": None},
        "max_parallel": max_parallel, "cancelled": False, "operations": {}, "sprints": {},
        "parent_control": {"continuations": 0, "no_progress": 0, "last_signature": None},
    }
    for ident in ids:
        node = node_by_id[ident]
        executable = bool(node.get("in_scope", node.get("selected", True)))
        record["sprints"][ident] = {"state": "planned", "prerequisites": sorted(node.get("prerequisites") or []),
            "conflicts": [], "thread": None, "worktree": None, "branch": None, "run_id": None,
            "reviewed_head": None, "quality": None, "integrated_commit": None, "blocked_by": [],
            "executable": executable}
        if not executable or node.get("status") == "done":
            record["sprints"][ident].update(state="blocked", blocked_by=["integration verification required"],
                                               missing_integration_ids=[ident])
        if node.get("metadata_state") == "legacy":
            record["sprints"][ident]["legacy_unknown"] = True
    for item in graph.get("conflicts") or []:
        if not isinstance(item, dict):
            continue
        left, right = item.get("left"), item.get("right")
        if left in record["sprints"] and right in record["sprints"]:
            record["sprints"][left]["conflicts"].append(right)
            record["sprints"][right]["conflicts"].append(left)
    with _lock(root):
        _write(root, record)
    return record


def get(root, run_id):
    return _read(root, run_id)


def find_by_grant(root, grant_id):
    """Return the sole durable record created for ``grant_id``, for prepare reconciliation."""
    matches = []
    base = root_dir(root)
    if not base.exists():
        return None
    for path in base.glob("so-*/run.json"):
        try:
            record = _read(root, path.parent.name)
        except (EnvError, UsageError):
            continue
        if record.get("grant_id") == grant_id:
            matches.append(record)
    if len(matches) > 1:
        raise ConflictError("more than one orchestration record uses the same consent grant")
    return matches[0] if matches else None


def _touch(record):
    record["updated_at"] = _now()


def _grant_live(root, record):
    """Whether the hook-owned parent grant is still within its approved budget."""
    from . import sprint_consent
    grant = sprint_consent.grant_for_orchestration(root, record["grant_id"])
    return bool(grant and grant.get("orchestration_id") == record["id"] and grant.get("deadline_at", 0) > _now()
                and not grant.get("revoked_at"))


def _sprint_live(root, record, sprint):
    if not _grant_live(root, record):
        return False
    from . import sprint_consent
    grant = sprint_consent.grant_for_orchestration(root, record["grant_id"])
    return not isinstance(grant, dict) or sprint not in (grant.get("revoked_sprints") or ())


def _operation(record, key, kind, sprint):
    current = record["operations"].get(key)
    if current:
        if current["kind"] != kind or current["sprint"] != sprint:
            raise ConflictError("operation key belongs to another action")
        return current
    current = {"key": key, "kind": kind, "sprint": sprint, "state": "intended", "at": _now()}
    record["operations"][key] = current
    return current


def intent(root, run_id, sprint, kind, key):
    if kind not in ("fork", "start", "merge") or not isinstance(key, str) or not key:
        raise UsageError("invalid orchestration operation")
    fork_reservation = None
    with _lock(root):
        record = _read(root, run_id)
        if record["cancelled"]:
            raise ConflictError("orchestration is cancelled")
        if not _grant_live(root, record):
            raise ConflictError("the approved orchestration budget has expired; existing work was preserved")
        if sprint not in record["sprints"]:
            raise UsageError("unknown sprint {}".format(sprint))
        op = _operation(record, key, kind, sprint)
        state = record["sprints"][sprint]
        if kind == "fork":
            if op.get("native_intent"):
                return {"operation": op, "record": record}
            if op.get("state") != "intended":
                return {"operation": op, "record": record}
            if state["state"] == "creating-fork" and op.get("reserved_at"):
                return {"operation": op, "record": record}
            if state["state"] not in ("planned", "ready"):
                raise ConflictError("sprint already has a fork or cannot be forked")
            frontier = _ready_record(record)["ready"]
            if sprint not in frontier:
                raise ConflictError("sprint is not in the current dependency/conflict frontier")
            # Reserve capacity atomically before callers make an external fork call.
            state["state"] = "creating-fork"
            op["reserved_at"] = _now()
            fork_reservation = (record["grant_id"], record["id"], sprint)
        _touch(record); _write(root, record)
    if fork_reservation is None:
        return {"operation": op, "record": record}
    from . import sprint_consent
    native = sprint_consent.prepare_fork_intent(root, *fork_reservation)
    if native is None:
        raise ConflictError("native fork intent could not be reserved; do not create a child")
    with _lock(root):
        record = _read(root, run_id)
        op = _operation(record, key, kind, sprint)
        if op.get("native_intent") not in (None, native["intent_id"]):
            raise ConflictError("native fork intent changed during reconciliation")
        op.update(native_intent=native["intent_id"], native_state=native.get("state"))
        _touch(record); _write(root, record)
        return {"operation": op, "record": record}


def attach_fork(root, run_id, sprint, operation_key, *, thread_id, worktree, branch=None):
    """Acknowledge a native fork result after the host adapter verified it.

    ``thread_id`` must originate from the fork-tool result, never a child prompt.
    The caller supplies an already realpath-verified local worktree.
    """
    if not isinstance(thread_id, str) or not thread_id or not isinstance(worktree, str) or not worktree:
        raise UsageError("verified native thread id and worktree are required")
    resolved = os.path.realpath(worktree)
    if not os.path.isdir(resolved):
        raise UsageError("fork worktree does not exist")
    with _lock(root):
        record = _read(root, run_id); state = record["sprints"].get(sprint)
        if state is None:
            raise UsageError("unknown sprint {}".format(sprint))
        if (record.get("cancelled") or record.get("finished_at") or not _sprint_live(root, record, sprint)
                or state.get("state") == "cancelled"):
            raise ConflictError("orchestration is no longer accepting a fork attachment")
        op = _operation(record, operation_key, "fork", sprint)
        prior = state["thread"]
        if prior and (prior != thread_id or state["worktree"] != resolved):
            raise ConflictError("sprint already has a different native fork")
        for ident, other in record["sprints"].items():
            if ident != sprint and other["thread"] == thread_id:
                raise ConflictError("native fork is already assigned to another sprint")
        state.update({"thread": thread_id, "worktree": resolved, "branch": branch, "state": "creating-fork"})
        op.update({"state": "acknowledged", "thread": thread_id, "worktree": resolved, "branch": branch, "ack_at": _now()})
        _touch(record); _write(root, record)
        return record


def attach_captured_fork(root, run_id, sprint, operation_key):
    """Copy a fork identity exclusively from the trusted native-tool capture."""
    from . import sprint_consent
    record = _read(root, run_id)
    child = sprint_consent.verified_child_for_sprint(root, record["grant_id"], run_id, sprint)
    if child is None or child.get("state") != "verified":
        raise ConflictError("no verified native fork is available for this sprint")
    return attach_fork(root, run_id, sprint, operation_key, thread_id=child["child_session_id"],
                       worktree=child["worktree"], branch=None)


def authorize_captured_child(root, run_id, sprint):
    """Record branch/head derived by consent after the parent bootstraps the checkout."""
    from . import sprint_consent
    record = _read(root, run_id)
    child = sprint_consent.verified_child_for_sprint(root, record["grant_id"], run_id, sprint)
    if child is None:
        raise ConflictError("no captured native child is available for this sprint")
    admitted = sprint_consent.authorize_child_checkout(root, child["child_session_id"])
    if admitted is None:
        raise ConflictError("captured child checkout is not ready for admission")
    with _lock(root):
        record = _read(root, run_id); state = record["sprints"].get(sprint)
        if (state is None or record.get("cancelled") or record.get("finished_at")
                or not _sprint_live(root, record, sprint) or state.get("state") == "cancelled"):
            raise ConflictError("orchestration is no longer accepting child admission")
        if state is None or state.get("thread") != admitted["child_session_id"] or state.get("worktree") != admitted["worktree"]:
            raise ConflictError("captured child does not match the sprint record")
        if os.path.realpath(admitted["worktree"]) == os.path.realpath(str(project.main_checkout(root))):
            raise ConflictError("a native child must attach an isolated worktree before admission")
        # The consent layer has verified the native child identity.  Mirror its
        # one-shot intent id so the child Autopilot hook and the parent record
        # bind the same admission, without accepting a user-supplied session.
        state.update({"branch": admitted["branch"], "starting_commit": admitted["starting_commit"],
                      "session": admitted["child_session_id"], "admission": admitted["intent_id"],
                      "state": "running"})
        _touch(record); _write(root, record)
        return record


def admit_child(root, run_id, sprint, *, session_id, thread_id, worktree, branch):
    """Bind one exact child session; no path-only fallback is accepted."""
    with _lock(root):
        record = _read(root, run_id); state = record["sprints"].get(sprint)
        if state is None or record["cancelled"]:
            raise ConflictError("sprint cannot be admitted")
        if session_id == record["parent_session"] or not session_id or session_id != thread_id or thread_id != state["thread"]:
            raise ConflictError("child identity does not match the verified native fork")
        if os.path.realpath(worktree) != state["worktree"] or branch != state["branch"]:
            raise ConflictError("child checkout does not match the verified native fork")
        existing = state.get("session")
        if existing and existing != session_id:
            raise ConflictError("sprint is already admitted to another child session")
        token = state.get("admission") or hashlib.sha256((run_id + sprint + session_id).encode()).hexdigest()[:24]
        state.update({"session": session_id, "admission": token, "state": "running"})
        _touch(record); _write(root, record)
        return {"orchestration_id": run_id, "sprint_id": sprint, "admission_id": token, "authorizations": []}


def record_run(root, run_id, sprint, admission_id, child_run_id):
    if not isinstance(child_run_id, str) or not child_run_id:
        raise UsageError("a child autopilot run id is required")
    with _lock(root):
        record = _read(root, run_id); state = record["sprints"].get(sprint)
        if not state or state.get("admission") != admission_id:
            raise ConflictError("invalid sprint admission")
        if state["run_id"] and state["run_id"] != child_run_id:
            raise ConflictError("sprint already has a different autopilot run")
        # A run id is not a capability.  Read the local child record and bind it
        # to the admitted session/worktree before accepting it.
        from . import autopilot
        try:
            child = autopilot.show(Path(state["worktree"]), child_run_id)["run"]
        except (EnvError, UsageError, OSError, KeyError):
            raise ConflictError("child autopilot run cannot be verified")
        expected = {
            "session_id": state.get("session"), "worktree": state.get("worktree"), "branch": state.get("branch"),
            "orchestration_id": run_id, "sprint_id": sprint, "admission_id": admission_id,
        }
        if any(child.get(name) != value for name, value in expected.items()) or child.get("status") != "active":
            raise ConflictError("child autopilot run does not match the admitted local sprint")
        state["run_id"] = child_run_id; state["state"] = "running"
        _touch(record); _write(root, record)
        return record


def quality(root, run_id, sprint, reviewed_head, passed, evidence=()):
    evidence = list(evidence or ())
    if (not isinstance(reviewed_head, str) or len(reviewed_head) < 7 or type(passed) is not bool
            or (passed and not evidence) or any(not isinstance(item, str) or not item for item in evidence)):
        raise UsageError("reviewed commit, quality verdict and evidence are required")
    with _lock(root):
        record = _read(root, run_id); state = record["sprints"].get(sprint)
        if not state:
            raise UsageError("unknown sprint {}".format(sprint))
        if (record.get("cancelled") or record.get("finished_at") or not _sprint_live(root, record, sprint)
                or state["state"] == "cancelled"):
            raise ConflictError("orchestration is no longer accepting quality results")
        if state["state"] == "integrated":
            raise ConflictError("an integrated sprint cannot be reviewed again")
        if passed:
            _admitted_checkout(root, state, reviewed_head)
        state["reviewed_head"] = reviewed_head; state["quality"] = {"passed": passed, "evidence": evidence, "at": _now()}
        state["state"] = "ready-to-integrate" if passed else "blocked"
        if not passed:
            for ident in _dependent_ids(record, sprint) - {sprint}:
                dependent = record["sprints"][ident]
                if dependent["state"] in ("planned", "ready"):
                    dependent["state"] = "blocked"
                    dependent["blocked_by"] = [sprint]
        _touch(record); _write(root, record)
        return record


def _integrated(state):
    receipt = state.get("integration_receipt")
    return (state["state"] == "integrated" and bool(state.get("integrated_commit"))
            and isinstance(receipt, dict) and receipt.get("commit") == state.get("integrated_commit")
            and receipt.get("target") == state.get("integrated_commit") and bool(receipt.get("expected_base")))


def _verify_integrations(root, record):
    base = _base_head(root, record["base"]["branch"])
    for state in record["sprints"].values():
        if state["state"] == "integrated":
            if not _integrated(state) or not _is_ancestor(root, state["integrated_commit"], base):
                raise ConflictError("integration receipt is missing or no longer belongs to the current base")


def _ready_record(record):
    running = {ident for ident, item in record["sprints"].items() if item["state"] in ACTIVE}
    if len(running) >= record["max_parallel"]:
        return {"id": record["id"], "ready": [], "capacity": 0, "record": record}
    out = []
    ordered = sorted(record["sprints"].items(), key=lambda item: (
        -len([x for x in record["sprints"].values() if item[0] in x["prerequisites"]]), item[0],
    ))
    for ident, state in ordered:
        if state["state"] not in ("planned", "ready"):
            continue
        if state.get("legacy_unknown"):
            state["blocked_by"] = ["legacy_metadata"]
            continue
        blockers = [p for p in state["prerequisites"] if p not in record["sprints"] or not _integrated(record["sprints"][p])]
        state["blocked_by"] = blockers
        if blockers or set(state["conflicts"]) & (running | set(out)):
            continue
        out.append(ident)
        if len(running) + len(out) >= record["max_parallel"]:
            break
    return {"id": record["id"], "ready": out, "capacity": max(0, record["max_parallel"] - len(running)), "record": record}


def ready(root, run_id):
    record = _read(root, run_id)
    if record.get("cancelled"):
        return {"id": record["id"], "ready": [], "capacity": 0, "record": record}
    if not _grant_live(root, record):
        return {"id": record["id"], "ready": [], "capacity": 0, "record": record}
    _verify_integrations(root, record)
    from . import backlog
    graph = backlog.sprint_graph(root, record["graph"].get("scope"))
    if graph.get("errors") or graph.get("approval_revision", graph.get("revision")) != record["graph"].get("revision"):
        raise ConflictError("sprint graph changed since approval; prepare a new orchestration")
    return _ready_record(record)


def integrate(root, run_id, sprint, operation_key, integration_authorized=False):
    with _lock(root):
        record = _read(root, run_id); state = record["sprints"].get(sprint)
        if record.get("cancelled") or record.get("finished_at") or not _sprint_live(root, record, sprint):
            raise ConflictError("the approved orchestration budget has expired; integration was not attempted")
        from . import backlog
        graph = backlog.sprint_graph(root, record["graph"].get("scope"))
        if graph.get("errors") or graph.get("approval_revision", graph.get("revision")) != record["graph"].get("revision"):
            raise ConflictError("sprint graph changed since approval; integration was not attempted")
        _verify_integrations(root, record)
        if not state:
            raise UsageError("unknown sprint {}".format(sprint))
        existing = record["operations"].get(operation_key)
        if state.get("integrated_commit") and existing and existing.get("kind") == "merge" and existing.get("sprint") == sprint:
            return _ready_record(record)
        if state["state"] not in ("ready-to-integrate", "integrating") or not state.get("quality", {}).get("passed"):
            raise ConflictError("sprint is not ready for integration")
        if record["integration"]["mode"] == "ask-before-each-merge" and not integration_authorized:
            raise ConflictError("this orchestration requires a fresh parent integration authorization")
        base_worktree = _base_worktree(root, record["base"]["branch"])
        if not _clean(base_worktree):
            raise ConflictError("the checked-out base worktree is dirty")
        base_head = _base_head(base_worktree, record["base"]["branch"])
        _admitted_checkout(root, state, state["reviewed_head"])
        if not _is_ancestor(root, record["base"]["head"], state["reviewed_head"]):
            raise ConflictError("reviewed sprint no longer descends from its approved base")
        op = _operation(record, operation_key, "merge", sprint)
        if base_head != record["base"]["head"]:
            # A write failure after `merge --ff-only` is recoverable only when
            # the checked-out base equals the target commit exactly.
            if base_head == state["reviewed_head"] and op.get("expected_target") == state["reviewed_head"]:
                state.update({"integrated_commit": base_head, "state": "integrated",
                              "integration_receipt": {"expected_base": op.get("expected_base"),
                                                      "target": state["reviewed_head"], "commit": base_head}})
                op.update({"state": "acknowledged", "commit": base_head, "ack_at": _now()})
                record["base"]["head"] = base_head
                _touch(record); _write(root, record)
                return _ready_record(record)
            raise ConflictError("base_changed: rebase and revalidate the sprint before integration")
        if not _is_ancestor(root, state["reviewed_head"], base_head):
            # Fast-forward needs the inverse ancestry relation: current base must
            # be contained in the reviewed child head.
            if not _is_ancestor(root, base_head, state["reviewed_head"]):
                raise ConflictError("reviewed sprint is not rebased onto the current base")
        if state["integrated_commit"]:
            return _ready_record(record)
        op.update({"state": "executing", "expected_base": base_head, "expected_target": state["reviewed_head"], "at": _now()})
        state["state"] = "integrating"
        _touch(record); _write(root, record)
        merged = _git(base_worktree, "merge", "--ff-only", state["reviewed_head"])
        if merged.returncode:
            raise ConflictError("fast-forward integration failed", details={"stderr": merged.stderr.strip()[:500]})
        integrated_commit = _base_head(base_worktree, record["base"]["branch"])
        if integrated_commit != state["reviewed_head"]:
            raise ConflictError("fast-forward completed at an unexpected base head")
        state.update({"integrated_commit": integrated_commit, "state": "integrated",
                      "integration_receipt": {"expected_base": base_head, "target": state["reviewed_head"],
                                              "commit": integrated_commit}})
        op.update({"state": "acknowledged", "commit": integrated_commit, "ack_at": _now()})
        record["base"]["head"] = integrated_commit
        _touch(record); _write(root, record)
        return _ready_record(record)


def _dependent_ids(record, sprint):
    pending, cancelled = [sprint], set()
    while pending:
        current = pending.pop()
        if current in cancelled:
            continue
        cancelled.add(current)
        pending.extend(ident for ident, state in record["sprints"].items() if current in state["prerequisites"])
    return cancelled


def cancel(root, run_id, sprint=None):
    with _lock(root):
        record = _read(root, run_id)
        if sprint is not None and sprint not in record["sprints"]:
            raise UsageError("unknown sprint {}".format(sprint))
        targets = set(record["sprints"]) if sprint is None else _dependent_ids(record, sprint)
        if sprint is None:
            record["cancelled"] = True
        for ident in targets:
            state = record["sprints"][ident]
            if state["state"] not in TERMINAL:
                state["state"] = "cancelled"
        _touch(record); _write(root, record)
    from . import sprint_consent
    sprint_consent.revoke_orchestration(root, run_id, sprint_ids=() if sprint is None else targets)
    return record


def wait(root, run_id):
    """Return a bounded scheduler signal; callers decide when to poll again."""
    result = ready(root, run_id)
    record = result["record"]
    active = sorted(ident for ident, state in record["sprints"].items() if state["state"] in ACTIVE)
    return {"id": record["id"], "ready": result["ready"], "active": active,
            "complete": not active and not result["ready"], "record": record}


def parent_prime(root, payload):
    """Compact bounded context for the exact parent session; empty when it owns no live grant."""
    from . import sprint_consent
    run_id = sprint_consent.parent_orchestration(root, payload)
    if not run_id:
        return []
    try:
        signal = wait(root, run_id)
    except (ConflictError, EnvError, UsageError):
        return []
    lines = ["[DEVTEAM:SPRINTS] Orchestration {} is active.".format(run_id)]
    if signal["ready"]:
        lines.append("Dispatch ready sprint(s): {}.".format(", ".join(signal["ready"])))
    elif signal["active"]:
        lines.append("Wait for active sprint(s): {}. Do not poll continuously.".format(", ".join(signal["active"])))
    elif signal["complete"]:
        lines.append("No sprint is active or ready; reconcile terminal states and finish the orchestration.")
    return lines[:5]


def parent_stop_check(root, payload):
    """Request a bounded parent continuation only when immediate scheduler work exists."""
    from . import sprint_consent
    run_id = sprint_consent.parent_orchestration(root, payload)
    if not run_id:
        return {"block": False, "reason": ""}
    try:
        signal = wait(root, run_id)
    except (ConflictError, EnvError, UsageError):
        return {"block": False, "reason": ""}
    if signal["active"] and not signal["ready"]:
        return {"block": False, "reason": ""}
    signature = "{}|{}|{}".format(",".join(signal["ready"]), ",".join(signal["active"]), signal["complete"])
    with _lock(root):
        record = _read(root, run_id)
        control = record.setdefault("parent_control", {"continuations": 0, "no_progress": 0,
                                                       "last_signature": None})
        control["continuations"] += 1
        control["no_progress"] = control.get("no_progress", 0) + 1 if control.get("last_signature") == signature else 0
        control["last_signature"] = signature
        _touch(record)
        _write(root, record)
        if control["continuations"] > 200 or control["no_progress"] >= 3:
            return {"block": False, "reason": ""}
    action = ("dispatch ready sprint(s): {}".format(", ".join(signal["ready"])) if signal["ready"] else
              "reconcile terminal states and finish the orchestration")
    return {"block": True, "reason": "[DEVTEAM:SPRINTS] Continue {}: {}.".format(run_id, action)}


def finish(root, run_id):
    with _lock(root):
        record = _read(root, run_id)
        if any(state["state"] in ACTIVE for state in record["sprints"].values()):
            raise ConflictError("orchestration still has active sprints")
        changed = True
        while changed:
            changed = False
            for ident, state in record["sprints"].items():
                if state["state"] in ("planned", "ready"):
                    blockers = [p for p in state["prerequisites"] if record["sprints"].get(p, {}).get("state") in ("blocked", "failed", "cancelled")]
                    if blockers:
                        state.update(state="blocked", blocked_by=blockers)
                        changed = True
        if not record["cancelled"] and any(state["state"] in ("planned", "ready") for state in record["sprints"].values()):
            raise ConflictError("orchestration still has undispatched sprints")
        record["finished_at"] = _now()
        _touch(record); _write(root, record)
    from . import sprint_consent
    sprint_consent.finish_orchestration(root, run_id, now=record["finished_at"])
    return record


def status_text(result):
    record = result.get("record", result)
    lines = ["{}  {} sprint(s)".format(record["id"], len(record["sprints"]))]
    for ident, state in sorted(record["sprints"].items()):
        lines.append("  {}  {}".format(ident, state["state"]))
    return "\n".join(lines)
