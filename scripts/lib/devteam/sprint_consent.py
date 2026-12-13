"""Trusted consent and native-thread admission for forked sprint Autopilot runs.

The provider hooks are the only writers of user consent and native thread identity.  The scheduler
may prepare one fork intent after it has consumed a parent-session claim, but it cannot assert the
child id: that id is taken from the native ``fork_thread`` -> ``wait_threads`` -> ``read_thread``
results observed by PostToolUse.  A child start is admitted only when its hook ``session_id`` equals
that captured id and its verified checkout is on the branch bootstrapped by the parent.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import stat
import time
from pathlib import Path

from . import jsonio, lock, project, tasks
from .errors import DevteamError

SCHEMA = 1
DIRECTORY = "sprint-orchestrations"
SECURITY_FILE = "security.json"
LOCK_FILE = ".sprint-orchestration-security.lock"
GRANT_TTL = 30 * 60
CLAIM_TTL = 60
MAX_RECORDS = 200
MAX_BUDGET_HOURS = 24

LOCAL_MERGE_LABEL = "Autopilot forks — local commits; merge locally after quality gates"
ASK_MERGE_LABEL = "Autopilot forks — local commits; ask before each merge"
INTEGRATE_LABEL = "Integrate reviewed sprint locally"
CONSENT_LABELS = {
    LOCAL_MERGE_LABEL: "merge-after-gates",
    ASK_MERGE_LABEL: "ask-before-merge",
}

_SAFE = re.compile(r"^[A-Za-z0-9._:-]{1,256}$")
_FORK_TOOLS = ("fork_thread",)
_WAIT_TOOLS = ("wait_threads",)
_READ_TOOLS = ("read_thread",)


def _now():
    return int(time.time())


def _state_dir(root):
    return Path(project.state_dir(project.main_checkout(root)))


def security_path(root):
    return _state_dir(root) / DIRECTORY / SECURITY_FILE


def _lock(root):
    return lock.Lock(str(_state_dir(root) / LOCK_FILE), timeout=5.0, stale_after=30.0)


def admission_lock(root):
    """Outer lock for the child-admission -> Autopilot-start transaction."""
    return _lock(root)


def _empty():
    return {"schema": SCHEMA, "manifests": {}, "grants": {}, "intents": {}, "children": {}}


def _load(root):
    data = jsonio.read_json(security_path(root), default=None)
    if not isinstance(data, dict) or data.get("schema") != SCHEMA:
        return _empty() if data is None else None
    if not all(isinstance(data.get(k), dict) for k in ("manifests", "grants", "intents", "children")):
        return None
    return data


def _write(root, data):
    jsonio.write_json_atomic(security_path(root), data)


def _session(payload):
    return tasks._first_text(payload, "session_id", "sessionID", "sessionId") if isinstance(payload, dict) else ""


def _safe(value):
    value = tasks.clean_line(value, 256) or ""
    return value if _SAFE.fullmatch(value) else ""


def _tool(payload):
    raw = tasks._first_text(payload, "tool_name", "tool") if isinstance(payload, dict) else ""
    # Codex hook names have appeared as both MCP identifiers and slash-qualified transcript names.
    normalized = raw.replace(".", "/").replace("__", "/")
    allowed = {"mcp/codex_app/" + name: name for name in _FORK_TOOLS + _WAIT_TOOLS + _READ_TOOLS}
    allowed.update({"codex_app/" + name: name for name in _FORK_TOOLS + _WAIT_TOOLS + _READ_TOOLS})
    return allowed.get(normalized, "")


def _dicts(value, depth=0):
    """Structured JSON objects in a native tool result; never scan arbitrary prose."""
    if depth > 5:
        return
    if isinstance(value, str):
        if not value.lstrip().startswith("{"):
            return
        try:
            value = json.loads(value)
        except ValueError:
            return
    if isinstance(value, dict):
        yield value
        for key in ("structuredContent", "result", "data", "thread", "target"):
            if key in value:
                yield from _dicts(value[key], depth + 1)
        content = value.get("content")
        if isinstance(content, list):
            for item in content:
                if isinstance(item, dict) and item.get("type") == "text":
                    yield from _dicts(item.get("text"), depth + 1)
    elif isinstance(value, list):
        for item in value:
            yield from _dicts(item, depth + 1)


def _response(payload):
    for key in ("tool_response", "tool_output", "output"):
        if key in payload:
            yield from _dicts(payload.get(key))


def _first_value(payload, *keys):
    for body in _response(payload):
        for key in keys:
            value = body.get(key)
            if isinstance(value, str) and value:
                return value
    return ""


def _object_with(payload, *keys):
    """First structured response object carrying every requested string field."""
    for body in _response(payload):
        if all(isinstance(body.get(key), str) and body.get(key) for key in keys):
            return body
    return None


def _thread_metadata(payload):
    """The exact thread object returned by ``read_thread``, never an outer result id."""
    for body in _response(payload):
        thread = body.get("thread")
        if isinstance(thread, dict) and isinstance(thread.get("id"), str) and isinstance(thread.get("cwd"), str):
            return thread
        if isinstance(body.get("id"), str) and isinstance(body.get("cwd"), str):
            return body
    return None


def _session_meta_file(path):
    """Read only the bounded first line of one regular Codex rollout file."""
    if not isinstance(path, str) or not path:
        return None
    try:
        info = os.lstat(path)
        if not stat.S_ISREG(info.st_mode) or info.st_size > 1024 * 1024:
            return None
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
        descriptor = os.open(path, flags)
        try:
            line = os.read(descriptor, 16385)
        finally:
            os.close(descriptor)
        if len(line) > 16384 or b"\n" not in line:
            return None
        record = json.loads(line.split(b"\n", 1)[0].decode("utf-8"))
    except (OSError, ValueError, UnicodeError):
        return None
    meta = record.get("payload") if isinstance(record, dict) and record.get("type") == "session_meta" else None
    return meta if isinstance(meta, dict) else None


def _native_session_meta(payload):
    """Read session metadata from the provider-supplied rollout path."""
    path = payload.get("transcript_path") if isinstance(payload, dict) else None
    return _session_meta_file(path)


def _rollout_lineage(child, parent, worktree, created_at):
    """Find the exact child-id rollout after a successful parent ``read_thread`` result."""
    child = _safe(child)
    if not child:
        return None
    sessions = Path(os.environ.get("CODEX_HOME") or (Path.home() / ".codex")) / "sessions"
    try:
        root = os.path.realpath(sessions)
        candidates = list(sessions.glob("*/*/*/rollout-*{}.jsonl".format(child)))
    except (OSError, ValueError):
        return None
    if len(candidates) > 8:
        return None
    matched = []
    for candidate in candidates:
        try:
            resolved = os.path.realpath(candidate)
            if os.path.commonpath((resolved, root)) != root or os.lstat(resolved).st_mtime + 5 < created_at:
                continue
        except (OSError, ValueError):
            continue
        meta = _session_meta_file(resolved)
        checkout = _checkout(meta.get("cwd")) if isinstance(meta, dict) else ""
        if (meta and meta.get("id") == child and meta.get("forked_from_id") == parent
                and checkout == worktree):
            matched.append({"child_session_id": child, "origin_worktree": checkout})
    return matched[0] if len(matched) == 1 else None


def _git(root, *args):
    lines = project.git_lines(root, *args)
    return lines[0].strip() if lines and lines[0].strip() else ""


def _checkout(path):
    lines = project.git_lines(path, "rev-parse", "--show-toplevel") if path and os.path.isdir(path) else None
    return os.path.realpath(lines[0].strip()) if lines and lines[0].strip() else ""


def _same_repository(root, checkout):
    try:
        return os.path.realpath(str(project.main_checkout(checkout))) == os.path.realpath(str(project.main_checkout(root)))
    except (OSError, ValueError, TypeError):
        return False


def _prune(data, now):
    for ident, manifest in list(data["manifests"].items()):
        if not isinstance(manifest, dict) or (not manifest.get("consumed_at") and manifest.get("expires_at", 0) <= now):
            data["manifests"].pop(ident, None)
    for ident, grant in list(data["grants"].items()):
        if (not isinstance(grant, dict)
                or (not grant.get("consumed_at") and grant.get("expires_at", 0) <= now)
                or (grant.get("consumed_at") and grant.get("deadline_at", 0) <= now)):
            data["grants"].pop(ident, None)
    for key in ("intents", "children"):
        if len(data[key]) > MAX_RECORDS:
            ordered = sorted(data[key].items(), key=lambda item: item[1].get("updated_at", 0), reverse=True)
            data[key] = dict(ordered[:MAX_RECORDS])


def prepare_parent_manifest(root, *, scope, graph_revision, base_branch, base_head,
                            max_parallel, budget_hours, now=None):
    """Prepare the immutable execution summary the user must see in the consent chooser."""
    scope = tasks.clean_line(scope, 160) or "all"
    graph_revision = tasks.clean_line(graph_revision, 128) or ""
    base_branch = tasks.clean_line(base_branch, 256) or ""
    base_head = tasks.clean_line(base_head, 128) or ""
    if (not graph_revision or not base_branch or not base_head or type(max_parallel) is not int
            or not 1 <= max_parallel <= 16 or type(budget_hours) not in (int, float)
            or not 0 < budget_hours <= MAX_BUDGET_HOURS):
        return None
    now = _now() if now is None else now
    ident = "sm-{}-{}".format(now, secrets.token_hex(4))
    summary = ("Execution grant {}: scope {}; graph {}; base {}@{}; max parallel {}; budget {}h."
               .format(ident, scope, graph_revision, base_branch, base_head, max_parallel, budget_hours))
    manifest = {
        "manifest_id": ident, "scope": scope, "graph_revision": graph_revision,
        "base_branch": base_branch, "base_head": base_head, "max_parallel": max_parallel,
        "budget_hours": budget_hours, "chooser_text": summary,
        "created_at": now, "expires_at": now + GRANT_TTL, "consumed_at": None,
    }
    with _lock(root):
        data = _load(root)
        if data is None:
            return None
        _prune(data, now)
        data["manifests"][ident] = manifest
        _write(root, data)
    return dict(manifest)


def _manifest_for_choice(data, payload, label, autopilot):
    """Manifest whose exact immutable summary described the option the user selected."""
    found = []
    for question in autopilot._questions_asked(payload):
        visible = question.get("title") or question.get("question")
        options = question.get("options") if isinstance(question.get("options"), list) else ()
        for option in options:
            option_label = option.get("label") if isinstance(option, dict) else option
            if autopilot._bare_label(option_label) != label:
                continue
            description = option.get("description") if isinstance(option, dict) else None
            found.extend(manifest for manifest in data["manifests"].values()
                         if isinstance(manifest, dict) and not manifest.get("consumed_at")
                         and manifest.get("chooser_text") in (description, visible))
    return found[0] if len(found) == 1 else None


def _selected_description(payload, label, autopilot):
    descriptions = []
    for question in autopilot._questions_asked(payload):
        visible = question.get("title") or question.get("question")
        options = question.get("options") if isinstance(question.get("options"), list) else ()
        for option in options:
            option_label = option.get("label") if isinstance(option, dict) else option
            if autopilot._bare_label(option_label) != label:
                continue
            description = option.get("description") if isinstance(option, dict) else None
            if isinstance(description, str):
                descriptions.append(description)
            elif isinstance(visible, str):
                descriptions.append(visible)
    return descriptions[0] if len(descriptions) == 1 else None


def capture_parent_consent(root, payload, provider="auto", now=None):
    """Hook-only: capture one exact user-selected orchestration grant for the payload's session."""
    from . import autopilot  # avoids making Autopilot depend on this optional native surface

    result = {"captured": False, "grant_id": None, "mode": None}
    found = autopilot.chosen_consent_for(payload, CONSENT_LABELS, "Autopilot forks", provider)
    if found is None:
        return result
    resolved, label = found
    parent = _session(payload)
    if not parent:
        return result
    now = _now() if now is None else now
    with _lock(root):
        data = _load(root)
        if data is None:
            return result
        _prune(data, now)
        manifest = _manifest_for_choice(data, payload, label, autopilot) if label in CONSENT_LABELS else None
        # A later answer to the same orchestration chooser supersedes every unconsumed grant.
        for ident, grant in list(data["grants"].items()):
            if grant.get("parent_session_id") == parent and not grant.get("consumed_at"):
                data["grants"].pop(ident, None)
        if label in CONSENT_LABELS and manifest is not None and manifest.get("expires_at", 0) > now:
            ident = "sg-{}-{}".format(now, secrets.token_hex(4))
            data["grants"][ident] = {
                "grant_id": ident,
                "parent_session_id": parent,
                "provider": resolved,
                "label": label,
                "child_authorizations": [],
                "integration_mode": CONSENT_LABELS[label],
                "thread_actions": ["fork", "title", "message", "read", "wait", "group"],
                "manifest_id": manifest["manifest_id"],
                "manifest": {key: manifest[key] for key in (
                    "scope", "graph_revision", "base_branch", "base_head", "max_parallel", "budget_hours")},
                "created_at": now,
                "expires_at": now + GRANT_TTL,
                "deadline_at": None,
                "orchestration_id": None,
                "integration_approvals": {},
                "claim": None,
                "consumed_at": None,
                "reserved_at": None,
                "revoked_at": None,
                "finished_at": None,
                "revoked_sprints": [],
            }
            result.update(captured=True, grant_id=ident, mode=CONSENT_LABELS[label])
        _write(root, data)
    return result


def capture_integration_consent(root, payload, provider="auto", now=None):
    """Hook-only: capture one reviewed local merge choice for an ask-before-merge grant."""
    from . import autopilot, sprint_orchestration

    result = {"captured": False, "fingerprint": None}
    found = autopilot.chosen_consent_for(payload, {INTEGRATE_LABEL}, "Integrate reviewed sprint", provider)
    if found is None or found[1] != INTEGRATE_LABEL:
        return result
    parent, fingerprint = _session(payload), _selected_description(payload, INTEGRATE_LABEL, autopilot)
    parts = fingerprint.split("|") if isinstance(fingerprint, str) else ()
    if not parent or len(parts) != 7 or parts[0] != "integrate" or parts[1] != os.path.realpath(str(root)):
        return result
    now = _now() if now is None else now
    with _lock(root):
        data = _load(root)
        live = [grant for grant in data["grants"].values() if isinstance(grant, dict)
                and grant.get("parent_session_id") == parent and grant.get("integration_mode") == "ask-before-merge"
                and grant.get("orchestration_id") == parts[2] and grant.get("deadline_at", 0) > now] if data else []
        if len(live) != 1:
            return result
        try:
            record = sprint_orchestration.get(root, parts[2])
            state = record["sprints"][parts[3]]
        except (DevteamError, KeyError, TypeError):
            return result
        if record["base"]["branch"] != parts[5] or state.get("reviewed_head") != parts[6]:
            return result
        live[0].setdefault("integration_approvals", {})[fingerprint] = now + 5 * 60
        _write(root, data)
        result.update(captured=True, fingerprint=fingerprint)
    return result


def claim_parent_action(root, payload, action, fingerprint, now=None):
    """Hook-only: bind an exact parent CLI action to the user's live grant for one consumption."""
    parent, action, fingerprint = _session(payload), _safe(action), tasks.clean_line(fingerprint, 500) or ""
    result = {"claimed": False, "grant_id": None}
    if not parent or not action or not fingerprint:
        return result
    now = _now() if now is None else now
    with _lock(root):
        data = _load(root)
        if data is None:
            return result
        run_id = fingerprint.split("|", 3)[2] if action != "prepare" and fingerprint.count("|") >= 2 else None
        parts = fingerprint.split("|")
        sprint = (parts[3] if action in ("intent", "attach", "admit", "record-run", "review", "integrate")
                  and len(parts) > 3 else (parts[3] if action == "cancel" and len(parts) > 3
                                           and parts[3] != "all" else None))
        live = [(i, g) for i, g in data["grants"].items() if g.get("parent_session_id") == parent and (
            (not g.get("consumed_at") and g.get("expires_at", 0) > now
             and (not g.get("reserved_at") or (action == "prepare"
                                                and g.get("reservation_fingerprint") == fingerprint)))
            or (g.get("consumed_at") and g.get("deadline_at", 0) > now
                and g.get("orchestration_id") == run_id)) and not g.get("revoked_at") and not g.get("finished_at")]
        live = [(i, g) for i, g in live if not sprint or sprint not in set(g.get("revoked_sprints") or ())]
        if len(live) != 1:
            return result
        ident, grant = live[0]
        if (action == "integrate" and grant.get("integration_mode") == "ask-before-merge"
                and grant.get("integration_approvals", {}).get(fingerprint, 0) <= now):
            return result
        grant["claim"] = {"action": action, "fingerprint": fingerprint, "claimed_at": now}
        _write(root, data)
        result.update(claimed=True, grant_id=ident)
    return result


def consume_parent_claim(root, action, fingerprint, now=None):
    """CLI-side: consume only the fresh claim whose exact action and canonical call match."""
    action, fingerprint = _safe(action), tasks.clean_line(fingerprint, 500) or ""
    now = _now() if now is None else now
    with _lock(root):
        data = _load(root)
        if data is None:
            return None
        found = []
        for ident, grant in data["grants"].items():
            claim = grant.get("claim") if isinstance(grant, dict) else None
            parts = fingerprint.split("|")
            sprint = (parts[3] if action in ("intent", "attach", "admit", "record-run", "review", "integrate")
                      and len(parts) > 3 else (parts[3] if action == "cancel" and len(parts) > 3
                                               and parts[3] != "all" else None))
            eligible = ((action == "prepare" and not grant.get("consumed_at")
                         and (not grant.get("reserved_at")
                              or grant.get("reservation_fingerprint") == fingerprint)
                         and grant.get("expires_at", 0) > now)
                        or (action != "prepare" and grant.get("consumed_at") and grant.get("deadline_at", 0) > now))
            eligible = (eligible and not grant.get("revoked_at") and not grant.get("finished_at")
                        and (not sprint or sprint not in set(grant.get("revoked_sprints") or ())))
            if (eligible and isinstance(claim, dict)
                    and claim.get("action") == action and claim.get("fingerprint") == fingerprint
                    and now - claim.get("claimed_at", 0) <= CLAIM_TTL):
                found.append((ident, grant))
        if len(found) != 1:
            return None
        _ident, grant = found[0]
        if action == "prepare":
            if not grant.get("reserved_at"):
                grant["reserved_at"] = now
                grant["reservation_fingerprint"] = fingerprint
        elif action == "integrate":
            grant.get("integration_approvals", {}).pop(fingerprint, None)
        grant["claim"] = None
        _write(root, data)
        return dict(grant)


def bind_orchestration(root, grant_id, orchestration_id):
    """Bind a consumed grant once to the durable orchestration created from its manifest."""
    grant_id, orchestration_id = _safe(grant_id), _safe(orchestration_id)
    if not grant_id or not orchestration_id:
        return False
    with _lock(root):
        data = _load(root)
        grant = data["grants"].get(grant_id) if data else None
        if not isinstance(grant, dict) or (not grant.get("reserved_at") and not grant.get("consumed_at")):
            return False
        if grant.get("orchestration_id") not in (None, orchestration_id):
            return False
        grant["orchestration_id"] = orchestration_id
        if not grant.get("consumed_at"):
            grant["consumed_at"] = grant["reserved_at"]
            grant["deadline_at"] = grant["consumed_at"] + int(float(grant["manifest"]["budget_hours"]) * 3600)
            manifest = data["manifests"].get(grant.get("manifest_id"))
            if isinstance(manifest, dict):
                manifest["consumed_at"] = grant["consumed_at"]
        grant["reserved_at"] = None
        grant["reservation_fingerprint"] = None
        _write(root, data)
        return True


def release_parent_reservation(root, grant_id):
    """Release a prepare reservation only while no orchestration was bound to it."""
    grant_id = _safe(grant_id)
    with _lock(root):
        data = _load(root)
        grant = data["grants"].get(grant_id) if data else None
        if (not isinstance(grant, dict) or not grant.get("reserved_at")
                or grant.get("consumed_at") or grant.get("orchestration_id")):
            return False
        grant["reserved_at"] = None
        grant["reservation_fingerprint"] = None
        _write(root, data)
        return True


def revoke_orchestration(root, orchestration_id, sprint_id=None, sprint_ids=(), now=None):
    """Revoke future fork and child admissions while preserving worktree contents."""
    orchestration_id, sprint_id = _safe(orchestration_id), _safe(sprint_id) if sprint_id else None
    targets = {_safe(value) for value in sprint_ids if _safe(value)}
    if sprint_id:
        targets.add(sprint_id)
    if not orchestration_id:
        return False
    now = _now() if now is None else now
    with _lock(root):
        data = _load(root)
        grants = [grant for grant in data["grants"].values() if isinstance(grant, dict)
                  and grant.get("orchestration_id") == orchestration_id] if data else []
        if len(grants) != 1:
            return False
        grant = grants[0]
        if targets:
            grant["revoked_sprints"] = sorted(set(grant.get("revoked_sprints") or ()) | targets)
        else:
            grant["revoked_at"] = now
        grant["claim"] = None
        for intent in data["intents"].values():
            if intent.get("orchestration_id") == orchestration_id and (not targets or intent.get("sprint_id") in targets):
                if intent.get("state") == "pending":
                    intent.update(state="revoked", updated_at=now)
        for child in data["children"].values():
            if child.get("orchestration_id") == orchestration_id and (not targets or child.get("sprint_id") in targets):
                if child.get("state") in ("verified", "ready", "admitted", "started"):
                    child.update(state="revoked", updated_at=now)
        _write(root, data)
    from . import autopilot
    autopilot.revoke_orchestration_runs(root, orchestration_id, sprint_ids=targets, now=now)
    return True


def finish_orchestration(root, orchestration_id, now=None):
    """Mark a parent grant terminal so later parent claims and child starts refuse."""
    orchestration_id = _safe(orchestration_id)
    now = _now() if now is None else now
    with _lock(root):
        data = _load(root)
        grants = [grant for grant in data["grants"].values() if isinstance(grant, dict)
                  and grant.get("orchestration_id") == orchestration_id] if data else []
        if len(grants) != 1:
            return False
        grants[0]["finished_at"] = now
        grants[0]["claim"] = None
        _write(root, data)
        return True


def prepare_fork_intent(root, grant_id, orchestration_id, sprint_id, now=None):
    """Scheduler-side: prepare the sole native fork the grant's parent may create next.

    The scheduler calls this only inside a parent-owned, hook-claimed transition.  Serial creation is
    deliberate: ``fork_thread`` has no caller-supplied idempotency or intent key.
    """
    grant_id, orchestration_id, sprint_id = map(_safe, (grant_id, orchestration_id, sprint_id))
    if not all((grant_id, orchestration_id, sprint_id)):
        return None
    now = _now() if now is None else now
    with _lock(root):
        data = _load(root)
        grant = data["grants"].get(grant_id) if data else None
        if (not isinstance(grant, dict) or not grant.get("consumed_at")
                or grant.get("deadline_at", 0) <= now or grant.get("orchestration_id") != orchestration_id
                or grant.get("revoked_at") or sprint_id in (grant.get("revoked_sprints") or ())):
            return None
        parent = grant.get("parent_session_id")
        if any(i.get("parent_session_id") == parent and i.get("state") == "pending"
               for i in data["intents"].values()):
            return None
        ident = "si-{}-{}".format(now, secrets.token_hex(4))
        data["intents"][ident] = {
            "intent_id": ident, "grant_id": grant_id, "orchestration_id": orchestration_id,
            "sprint_id": sprint_id, "parent_session_id": parent, "state": "pending",
            "client_thread_id": None, "child_session_id": None, "worktree": None,
            "fork_observed": False, "lineage": None, "read": None, "expected_worktree": None,
            "created_at": now, "updated_at": now,
        }
        _write(root, data)
        return dict(data["intents"][ident])


def set_expected_checkout(root, grant_id, orchestration_id, sprint_id, worktree, now=None):
    """Record the separately created and bound checkout a same-directory native child must attach."""
    grant_id, orchestration_id, sprint_id = map(_safe, (grant_id, orchestration_id, sprint_id))
    checkout = _checkout(worktree)
    required = (Path(checkout) / ".codex" / "hooks.json", Path(checkout) / ".codex" / "config.toml",
                Path(checkout) / ".dev-team-agents" / "state-dir") if checkout else ()
    if (not all((grant_id, orchestration_id, sprint_id)) or not checkout
            or not _same_repository(root, checkout) or not all(path.exists() for path in required)):
        return False
    now = _now() if now is None else now
    with _lock(root):
        data = _load(root)
        if data is None:
            return False
        found = [intent for intent in data["intents"].values()
                 if intent.get("grant_id") == grant_id and intent.get("orchestration_id") == orchestration_id
                 and intent.get("sprint_id") == sprint_id and intent.get("state") == "pending"]
        if len(found) != 1 or found[0].get("expected_worktree") not in (None, checkout):
            return False
        found[0].update(expected_worktree=checkout, updated_at=now)
        _write(root, data)
        return True


def verified_child_for_sprint(root, grant_id, orchestration_id, sprint_id):
    """Return the sole hook-verified child for a scheduler assignment, if one exists."""
    grant_id, orchestration_id, sprint_id = map(_safe, (grant_id, orchestration_id, sprint_id))
    if not all((grant_id, orchestration_id, sprint_id)):
        return None
    with _lock(root):
        data = _load(root)
        if data is None:
            return None
        found = [dict(child) for child in data["children"].values()
                 if child.get("grant_id") == grant_id
                 and child.get("orchestration_id") == orchestration_id
                 and child.get("sprint_id") == sprint_id
                 and child.get("state") in ("verified", "ready", "admitted")]
        return found[0] if len(found) == 1 else None


def native_diagnostic_for_sprint(root, grant_id, orchestration_id, sprint_id):
    """Explain which trusted native observations are still missing without granting authority."""
    grant_id, orchestration_id, sprint_id = map(_safe, (grant_id, orchestration_id, sprint_id))
    result = {"ready": False, "missing": ["intent"]}
    if not all((grant_id, orchestration_id, sprint_id)):
        return result
    with _lock(root):
        data = _load(root)
        found = [intent for intent in data["intents"].values() if intent.get("grant_id") == grant_id
                 and intent.get("orchestration_id") == orchestration_id and intent.get("sprint_id") == sprint_id]
        if len(found) != 1:
            return result
        intent = found[0]
        missing = []
        if not intent.get("fork_observed"):
            missing.append("fork_post_tool_use")
        if not intent.get("lineage"):
            missing.append("child_session_meta")
        if not intent.get("read"):
            missing.append("parent_read_thread")
        if intent.get("state") != "verified" and not missing:
            missing.append("identity_mismatch")
        return {"ready": intent.get("state") == "verified", "missing": missing,
                "intent_id": intent.get("intent_id"), "child_session_id": intent.get("child_session_id")}


def grant_for_orchestration(root, grant_id):
    """Return one activated parent grant without exposing a way to create or alter it."""
    grant_id = _safe(grant_id)
    if not grant_id:
        return None
    with _lock(root):
        data = _load(root)
        grant = data["grants"].get(grant_id) if data else None
        return (dict(grant) if isinstance(grant, dict) and grant.get("consumed_at")
                and not grant.get("revoked_at") and not grant.get("finished_at")
                and grant.get("deadline_at", 0) > _now() else None)


def parent_orchestration(root, payload, now=None):
    """Active orchestration id owned by the exact hook parent session, else ``None``."""
    parent = _session(payload)
    if not parent:
        return None
    now = _now() if now is None else now
    with _lock(root):
        data = _load(root)
        found = [grant.get("orchestration_id") for grant in data["grants"].values()
                 if isinstance(grant, dict) and grant.get("parent_session_id") == parent
                 and grant.get("orchestration_id") and grant.get("deadline_at", 0) > now
                 and not grant.get("revoked_at") and not grant.get("finished_at")] if data else []
        return found[0] if len(found) == 1 else None


def _reconcile_child(data, intent, now):
    lineage, read = intent.get("lineage"), intent.get("read")
    if not intent.get("fork_observed") or not isinstance(lineage, dict) or not isinstance(read, dict):
        return None
    if intent.get("fork_environment") == "same-directory" and not intent.get("expected_worktree"):
        return None
    target = intent.get("expected_worktree") or lineage.get("origin_worktree")
    if (lineage.get("child_session_id") != read.get("child_session_id")
            or intent.get("child_session_id") not in (None, read.get("child_session_id"))
            or target != read.get("worktree")):
        return None
    child = lineage["child_session_id"]
    intent.update(state="verified", child_session_id=child, worktree=target, updated_at=now)
    data["children"][child] = {
        "child_session_id": child, "parent_session_id": intent["parent_session_id"],
        "grant_id": intent["grant_id"], "intent_id": intent["intent_id"],
        "orchestration_id": intent["orchestration_id"], "sprint_id": intent["sprint_id"],
        "worktree": target, "branch": None, "starting_commit": None,
        "state": "verified", "updated_at": now,
    }
    return child


def capture_native_event(root, payload, now=None):
    """Hook-only: reconcile fork result, child rollout lineage and parent read in any order."""
    result = {"captured": False, "stage": None, "child_session_id": None}
    if not isinstance(payload, dict):
        return result
    event, session = payload.get("hook_event_name"), _session(payload)
    if not session or event not in (None, "PostToolUse", "SessionStart"):
        return result
    now = _now() if now is None else now
    with _lock(root):
        data = _load(root)
        if data is None:
            return result
        stage = None
        if event == "SessionStart":
            meta = _native_session_meta(payload)
            parent = meta.get("forked_from_id") if isinstance(meta, dict) else None
            checkout = _checkout(meta.get("cwd")) if isinstance(meta, dict) else ""
            mine = [intent for intent in data["intents"].values()
                    if intent.get("parent_session_id") == parent and intent.get("state") == "pending"]
            if (len(mine) != 1 or meta.get("id") != session or not checkout
                    or not _same_repository(root, checkout)):
                return result
            intent = mine[0]
            intent["lineage"] = {"child_session_id": session, "origin_worktree": checkout, "observed_at": now}
            stage = "lineage"
        else:
            tool = _tool(payload)
            if tool not in _FORK_TOOLS + _WAIT_TOOLS + _READ_TOOLS:
                return result
            mine = [intent for intent in data["intents"].values()
                    if intent.get("parent_session_id") == session and intent.get("state") == "pending"]
            if len(mine) != 1:
                return result
            intent = mine[0]
            inp = payload.get("tool_input") if isinstance(payload.get("tool_input"), dict) else {}
            if tool in _FORK_TOOLS:
                environment = inp.get("environment") if isinstance(inp.get("environment"), dict) else {}
                kind = environment.get("type")
                forked = (_object_with(payload, "sourceThreadId", "threadId") if kind == "same-directory"
                          else _object_with(payload, "clientThreadId", "sourceThreadId"))
                if kind not in ("worktree", "same-directory") or not forked or forked.get("sourceThreadId") != session:
                    return result
                intent.update(fork_observed=True, client_thread_id=forked.get("clientThreadId"),
                              child_session_id=forked.get("threadId") or intent.get("child_session_id"),
                              fork_environment=kind, updated_at=now)
                stage = "fork"
            elif tool in _WAIT_TOOLS:
                targets = inp.get("targets")
                if (not intent.get("fork_observed") or not isinstance(targets, list) or len(targets) != 1
                        or not isinstance(targets[0], dict)
                        or targets[0].get("clientThreadId") != intent.get("client_thread_id")):
                    return result
                stage = "wait"
            else:
                requested = inp.get("threadId") or inp.get("thread_id")
                metadata = _thread_metadata(payload)
                returned = metadata.get("id") if metadata else ""
                checkout = _checkout(metadata.get("cwd")) if metadata else ""
                if (not requested or requested != returned or not checkout
                        or not _same_repository(root, checkout)):
                    return result
                target = intent.get("expected_worktree")
                if target and checkout != target:
                    return result
                intent["read"] = {"child_session_id": returned, "worktree": checkout, "observed_at": now}
                if intent.get("lineage") is None:
                    intent["lineage"] = _rollout_lineage(
                        returned, session, checkout, intent.get("created_at", now))
                stage = "read"
        child = _reconcile_child(data, intent, now)
        _write(root, data)
        result.update(captured=True, stage=stage, child_session_id=child)
    return result


def authorize_child_checkout(root, child_session_id, now=None):
    """Scheduler-side after bootstrap: record the verified checkout's actual branch and head."""
    child_session_id = _safe(child_session_id)
    now = _now() if now is None else now
    with _lock(root):
        data = _load(root)
        child = data["children"].get(child_session_id) if data else None
        if not isinstance(child, dict) or child.get("state") != "verified":
            return None
        where = child.get("worktree")
        branch = _git(where, "symbolic-ref", "--short", "-q", "HEAD")
        head = _git(where, "rev-parse", "HEAD")
        if not branch or not head or _checkout(where) != where:
            return None
        child.update(branch=branch, starting_commit=head, state="ready", updated_at=now)
        _write(root, data)
        return dict(child)


def claim_child_start(root, payload, path, now=None):
    """Hook-only: consume the exact captured child admission for its first Autopilot start."""
    session = _session(payload)
    result = {"expected": False, "admitted": False, "reason": None, "admission": None}
    if not session:
        return result
    now = _now() if now is None else now
    with _lock(root):
        data = _load(root)
        child = data["children"].get(session) if data else None
        if not isinstance(child, dict):
            return result
        result["expected"] = True
        grant = data["grants"].get(child.get("grant_id"))
        where = _checkout(path)
        branch = _git(where, "symbolic-ref", "--short", "-q", "HEAD") if where else ""
        head = _git(where, "rev-parse", "HEAD") if where else ""
        if (not isinstance(grant, dict) or grant.get("revoked_at")
                or child.get("sprint_id") in (grant.get("revoked_sprints") or ())
                or grant.get("deadline_at", 0) <= now):
            result["reason"] = "the parent orchestration grant or sprint admission was revoked or expired"
        elif child.get("state") != "ready":
            result["reason"] = "the native child admission is not ready or was already consumed"
        elif child.get("parent_session_id") == session:
            result["reason"] = "the parent session cannot consume a child admission"
        elif where != child.get("worktree") or branch != child.get("branch") or head != child.get("starting_commit"):
            result["reason"] = "the native child checkout, branch, or starting commit does not match its admission"
        else:
            admission = {
                "admission_id": child["intent_id"], "orchestration_id": child["orchestration_id"],
                "sprint_id": child["sprint_id"], "parent_session_id": child["parent_session_id"],
                "child_session_id": session,
            }
            child.update(state="admitted", admitted_at=now, updated_at=now)
            _write(root, data)
            result.update(admitted=True, admission=admission)
    return result


def validate_child_arming_locked(root, arming, path, now):
    """Validate a derived child arming while ``admission_lock`` is held."""
    if not isinstance(arming, dict) or arming.get("source") != "sprint-orchestration":
        return None
    data = _load(root)
    child = data["children"].get(arming.get("session_id")) if data else None
    grant = data["grants"].get(child.get("grant_id")) if isinstance(child, dict) else None
    where = _checkout(path)
    branch = _git(where, "symbolic-ref", "--short", "-q", "HEAD") if where else ""
    head = _git(where, "rev-parse", "HEAD") if where else ""
    if (not isinstance(grant, dict) or grant.get("revoked_at") or grant.get("finished_at")
            or grant.get("deadline_at", 0) <= now
            or child.get("sprint_id") in (grant.get("revoked_sprints") or ())
            or child.get("state") != "admitted"
            or child.get("intent_id") != arming.get("admission_id")
            or child.get("orchestration_id") != arming.get("orchestration_id")
            or child.get("sprint_id") != arming.get("sprint_id")
            or child.get("parent_session_id") != arming.get("parent_session_id")
            or where != child.get("worktree") or branch != child.get("branch")
            or head != child.get("starting_commit")):
        return None
    return child["child_session_id"]


def mark_child_started_locked(root, child_session_id, run_id, now):
    """Finish the admission transaction while ``admission_lock`` remains held."""
    data = _load(root)
    child = data["children"].get(child_session_id) if data else None
    if not isinstance(child, dict) or child.get("state") != "admitted":
        raise ValueError("sprint child admission changed before start completed")
    child.update(state="started", autopilot_run_id=run_id, started_at=now, updated_at=now)
    _write(root, data)
