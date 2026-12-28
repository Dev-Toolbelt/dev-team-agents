"""One user consent reaching one forked session per sprint (ADR-0133). Disabled on every surface.

A parent autopilot run issues a one-use grant for one of its own run branches (``delegate``). Only the
UserPromptSubmit hook redeems it, when the grant's marker is the first line of another session's prompt, and that
arms the session for one ``start`` on exactly the delegated branch and worktree. The child run records its parent,
has no authorizations, ends no later than the parent, and may not delegate or merge.

Grants live inside the parent's run directory (``autopilot-runs/<run-id>/delegations.json``), so they are
machine-local and protected by the guard like every run record. Only a hash of the token is stored. Every write
happens under the autopilot lock.

Like the rest of autopilot this is best effort inside one OS account, not a boundary against a determined agent.
"""

from __future__ import annotations

import hashlib
import os
import re
import secrets
import time
from pathlib import Path

from . import autopilot, jsonio, project, tasks
from .errors import ConflictError, DevteamError, EnvError, UsageError

SCHEMA = 1
DELEGATIONS_FILE = "delegations.json"
#: How long a grant stays redeemable, and how long the child's arming then waits for its ``start``.
GRANT_TTL = 10 * 60
ARMING_TTL = 10 * 60
MAX_GRANTS = 100
ARMING_SOURCE = "delegation"

#: Where a forked session could be armed. EVERY surface is disabled until its live probe passed with the user
#: (docs/development/plan-sprint-forks-on-autopilot.md, stage 5). This table is the only switch: no environment
#: variable, preference or flag enables a surface.
SURFACES = {
    "claude-desktop": {"provider": "claude", "supported": True, "enabled": False, "reason": "not probed live yet"},
    "claude-cli": {"provider": "claude", "supported": True, "enabled": False, "reason": "not probed live yet"},
    "opencode": {"provider": "opencode", "supported": True, "enabled": False, "reason": "not probed live yet"},
    "codex-desktop": {"provider": "codex", "supported": True, "enabled": False, "reason": "not probed live yet"},
    "codex-cli": {"provider": "codex", "supported": False, "enabled": False,
                  "reason": "a fork cannot launch or commit inside the Codex CLI sandbox (ADR-0130)"},
}

_MARKER = re.compile(r"\[DEVTEAM:DELEGATION ([A-Za-z0-9_-]{32,64})\]\r?\Z")
_SPRINT = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
#: Payload fields that mark a sub-agent (the guard's ``SUBAGENT_FIELDS``; a test keeps them equal).
SUBAGENT_FIELDS = ("agent_id", "agentId", "parent_id")
WAIT_DEFAULT = 540
WAIT_MAX = 3600
WAIT_POLL = 2.0
_OPEN = ("issued", "redeemed", "started")
_BROKEN = (DevteamError, OSError, ValueError, TypeError, KeyError, AttributeError)


def surfaces():
    """``{"surfaces": [...]}``: the gate table, read-only."""
    return {"surfaces": [dict(row, surface=name) for name, row in SURFACES.items()]}


def marker_line(token):
    """The exact first line of a child's brief."""
    return "[DEVTEAM:DELEGATION {}]".format(token)


def marker_token(payload):
    """The token when the marker is the FIRST line of the payload's own prompt, else ``""``. A marker anywhere
    else (a later line, quoted text, a tool payload) is nothing."""
    if not autopilot._prompt_of(payload):
        return ""
    found = _MARKER.match(payload["prompt"].split("\n", 1)[0])
    return found.group(1) if found else ""


def _digest(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _read(run_dir):
    data = jsonio.read_json(Path(run_dir) / DELEGATIONS_FILE, default={})
    if not (isinstance(data, dict) and isinstance(data.get("grants"), list)):
        data = {"schema": SCHEMA, "grants": []}
    data["grants"] = [g for g in data["grants"] if isinstance(g, dict) and isinstance(g.get("id"), str)]
    return data


def _write(run_dir, data):
    jsonio.write_json_atomic(Path(run_dir) / DELEGATIONS_FILE, data)


def _grant(data, grant_id):
    return next((g for g in data["grants"] if g["id"] == grant_id), None)


def _child_run(root, grant):
    run_id = grant.get("child_run_id")
    if not isinstance(run_id, str) or not autopilot._RUN_ID.match(run_id):
        return None
    return autopilot._read_run(autopilot.runs_dir(root) / run_id)


def _state(root, grant, now):
    """What the grant is now: ``issued``, ``redeemed``, ``started``, ``ended``, ``revoked`` or ``expired``.
    A child past its deadline stays ``started`` until it is ended and its head recorded (``settle``)."""
    state = grant.get("state")
    if state == "issued" and not now < grant.get("expires_at", 0):
        return "expired"
    if state == "redeemed" and not now < grant.get("arming_expires_at", 0):
        return "expired"
    if state == "started":
        run = _child_run(root, grant)
        if run is None or run["status"] == "ended":
            return "ended"
    return state


def _lapsed(root, grant, now):
    """Whether the grant's child run passed its deadline and was never ended."""
    run = _child_run(root, grant) if grant.get("state") == "started" else None
    return run is not None and run["status"] != "ended" and now >= run.get("until", 0)


def live_children(root, run_dir, now):
    """The grants of a run whose child is redeemed or running inside its time: what a parent has to wait for."""
    return [g for g in _read(run_dir)["grants"]
            if _state(root, g, now) in ("redeemed", "started") and not _lapsed(root, g, now)]


def _branch_commit(root, branch):
    lines = autopilot._git(root, "rev-parse", "--verify", "-q", "refs/heads/{}".format(branch))
    return lines[0].strip() if lines else ""


def _checked_out(worktree):
    lines = autopilot._git(worktree, "symbolic-ref", "--short", "-q", "HEAD")
    return lines[0].strip() if lines else ""


def _refuse(message, reason, hint=None, error=EnvError, **details):
    return autopilot._refuse(error, message, reason, hint=hint, **details)


# ── a child that is over ────────────────────────────────────────────────────


def _end_child(root, child_id, detail, reason, now):
    """End one child run that is still live (lock held)."""
    if not autopilot._RUN_ID.match(str(child_id)):
        return
    child_dir = autopilot.runs_dir(root) / child_id
    child = autopilot._read_run(child_dir)
    if child is None or child["status"] == "ended":
        return
    child["end_detail"] = detail
    autopilot._finish(root, child_dir, child, reason, now)


def _unrecorded(root, grant, now):
    """Whether a started child is over (ended, lost or past its deadline) without its end on the grant."""
    return grant.get("state") == "started" and (_state(root, grant, now) == "ended" or _lapsed(root, grant, now))


def _settle(root, run_dir, now):
    """End every lapsed child and record the head of every child that is over (lock held), so a branch never reads
    as finished without the commit it finished at."""
    over = [g for g in _read(run_dir)["grants"] if _unrecorded(root, g, now)]
    if not over:
        return
    for grant in over:
        _end_child(root, grant.get("child_run_id"), "ran past its deadline", "expired", now)
    data = _read(run_dir)
    for grant in data["grants"]:
        if _unrecorded(root, grant, now):
            run = _child_run(root, grant)
            grant.update(state="ended", result=run.get("end_reason") if run else None, ended_at=now,
                         head_end=_branch_commit(root, grant["branch"]), parked=_parked(run) if run else [])
    _write(run_dir, data)


def settle(root, run_dir, now=None):
    """``_settle`` under the lock, which is taken only when a child is over and not yet recorded."""
    now = autopilot._now() if now is None else now
    if any(_unrecorded(root, g, now) for g in _read(run_dir)["grants"]):
        with autopilot._lock(root):
            _settle(root, run_dir, now)


# ── delegate and revoke ─────────────────────────────────────────────────────


def claim_delegate(root, payload, run_id=None, now=None):
    """Hook-only (the PreToolUse guard, for the parent session's own ``delegate`` shell call): stamp a claim on the
    active run of the payload's session, which ``delegate`` consumes. Returns ``{"claimed": bool}``."""
    result = {"claimed": False}
    try:
        if not isinstance(payload, dict) or not autopilot._bound(root):
            return result
        session_id = autopilot._session_of(payload)
        if not session_id or any(autopilot._first(payload, name) for name in SUBAGENT_FIELDS):
            return result
        now = autopilot._now() if now is None else now
        with autopilot._lock(root, autopilot.HOOK_LOCK_TIMEOUT):
            for run_dir, run in autopilot._live_runs(root, now, every=True):
                # A paused run too: `--revoke` works then, and `delegate` itself still needs an active one.
                if (run["status"] not in ("active", "paused-by-user") or run.get("session_id") != session_id
                        or run.get("parent_run_id")):
                    continue
                if run_id and run["run_id"] != run_id:
                    continue
                data = _read(run_dir)
                data["claim"] = {"ts": now, "session_id": session_id}
                _write(run_dir, data)
                result["claimed"] = True
    except _BROKEN:
        result["claimed"] = False
    return result


def _consume_claim(run_dir, run, now):
    """Take the guard's claim off the run; refused ``not_claimed`` without a fresh one of the run's session."""
    data = _read(run_dir)
    claim = data.pop("claim", None)
    fresh = (isinstance(claim, dict) and claim.get("session_id") == run.get("session_id")
             and isinstance(claim.get("ts"), (int, float))
             and -autopilot.WAIT_SIGNAL_SKEW <= now - claim["ts"] <= autopilot.CLAIM_TTL)
    _write(run_dir, data)
    if not fresh:
        raise _refuse("no hook claim shows that this run's own session made the call", "not_claimed",
                      hint="Run `devteam autopilot delegate` as one plain command in the run's main session, "
                           "with literal arguments and no sub-agent. Check PreToolUse in the hooks.")


def _surface(name):
    row = SURFACES.get(name)
    if row is None:
        raise _refuse("unknown surface {!r}".format(name), "unknown_surface", error=UsageError,
                      hint="Surfaces: {}.".format(", ".join(SURFACES)))
    if not row["supported"]:
        raise _refuse("forks on autopilot are not supported on {}: {}".format(name, row["reason"]),
                      "surface_unsupported", surface=name)
    if not row["enabled"]:
        raise _refuse("forks on autopilot are disabled on {}: {}".format(name, row["reason"]), "surface_disabled",
                      surface=name, hint="Run the sprints in this session, or fork with the user present.")
    return row


def _parent_run(root, run_id, where, now, allow_paused=False):
    """The run a ``delegate`` (active only) or ``--revoke`` call acts on, never a forked one (lock held)."""
    run_dir, run = autopilot._need_run(root, run_id, where, allow_paused=allow_paused, now=now)
    if run.get("parent_run_id"):
        raise _refuse("a forked sprint run cannot delegate", "child_run", run_id=run["run_id"])
    _consume_claim(run_dir, run, now)
    _settle(root, run_dir, now)
    return run_dir, run


def delegate(root, branch, sprint, surface, run_id=None, where=None, now=None):
    """Issue a one-use grant for ``branch`` of the active run. The token is returned once and only here."""
    autopilot._require_bound(root)
    now = autopilot._now() if now is None else now
    row = _surface(surface)
    if not isinstance(sprint, str) or not _SPRINT.match(sprint):
        raise UsageError("--sprint takes the sprint id (letters, digits, `.`, `_`, `-`), got {!r}".format(sprint))
    with autopilot._lock(root):
        run_dir, run = _parent_run(root, run_id, where, now)
        data = _read(run_dir)
        if row["provider"] != run.get("provider"):
            raise _refuse("surface {} belongs to {}, the run to {}".format(surface, row["provider"], run.get("provider")),
                          "surface_mismatch", surface=surface)
        record = autopilot._run_branch(run, branch)
        branch, worktree = record["branch"], record.get("worktree")
        if not worktree or not os.path.isdir(str(worktree)) or _checked_out(worktree) != branch:
            raise _refuse("the worktree of {} no longer has it checked out".format(branch), "not_run_branch",
                          branch=branch)
        dirty = autopilot._dirty(worktree)
        if dirty is None or dirty:
            raise _refuse("{} has uncommitted changes".format(worktree), "dirty_tree",
                          hint="Commit them before delegating the branch.", branch=branch)
        head = _branch_commit(worktree, branch)
        if not head:
            raise _refuse("the branch {} has no commit".format(branch), "git_failed", branch=branch)
        for grant in data["grants"]:
            if grant.get("branch") == branch and _state(root, grant, now) in ("redeemed", "started"):
                raise _refuse("a forked session already works on {}".format(branch), "child_live",
                              error=ConflictError, branch=branch, delegation=grant["id"])
        if len(data["grants"]) >= MAX_GRANTS:
            raise _refuse("this run issued {} grants".format(MAX_GRANTS), "delegation_limit", error=ConflictError)
        for grant in data["grants"]:
            if grant.get("branch") == branch and grant.get("state") == "issued":
                grant.update(state="revoked", revoked_reason="replaced by a newer grant")
        token = secrets.token_urlsafe(32)
        grant = {"id": "dg-{}".format(secrets.token_hex(4)), "hash": _digest(token), "state": "issued",
                 "parent_run_id": run["run_id"], "parent_session_id": run["session_id"], "sprint": sprint,
                 "branch": branch, "worktree": autopilot.checkout_top(worktree), "head": head,
                 "provider": run["provider"], "surface": surface, "created_at": now,
                 "expires_at": min(now + GRANT_TTL, run["until"])}
        data["grants"].append(grant)
        _write(run_dir, data)
    return {"run_id": run["run_id"], "delegation_id": grant["id"], "token": token, "marker": marker_line(token),
            "sprint": sprint, "branch": branch, "worktree": grant["worktree"], "head": head, "surface": surface,
            "expires_at": grant["expires_at"]}


def _drop_arming(root, grant):
    key = tasks.session_key(grant.get("child_session_id") or "")
    if key is not None:
        try:
            os.unlink(str(autopilot._armed_dir(root) / "{}.json".format(key)))
        except OSError:
            pass


def revoke(root, delegation_id, run_id=None, where=None, now=None):
    """``delegate --revoke``: end ONE running child of the active run, or revoke one unused grant. The child's
    commits stay. Same ownership rules as ``delegate``; no surface gate, since it only takes away."""
    autopilot._require_bound(root)
    now = autopilot._now() if now is None else now
    with autopilot._lock(root):
        run_dir, run = _parent_run(root, run_id, where, now, allow_paused=True)
        data = _read(run_dir)
        grant = _grant(data, delegation_id)
        if grant is None:
            raise _refuse("no delegation {} in this run".format(delegation_id), "no_such_delegation",
                          hint="`devteam autopilot children` lists them.")
        state = _state(root, grant, now)
        if state not in _OPEN:
            raise _refuse("delegation {} is already {}".format(delegation_id, state), "delegation_not_live",
                          delegation=delegation_id)
        detail = "stopped by the parent run {}".format(run["run_id"])
        if state == "started":
            _end_child(root, grant.get("child_run_id"), detail, "stopped", now)
        else:
            _drop_arming(root, grant)
            grant.update(state="revoked", revoked_reason=detail)
            _write(run_dir, data)
        grant = _grant(_read(run_dir), delegation_id)
    return {"run_id": run["run_id"], "delegation_id": delegation_id, "state": _state(root, grant, now),
            "branch": grant.get("branch"), "head_end": grant.get("head_end")}


# ── redemption (UserPromptSubmit hook only) ─────────────────────────────────


def _find_hash(root, digest):
    """``(run_dir, data, grant)`` of the grant with this token hash among the recent runs, else ``None``."""
    for run_dir in autopilot._run_dirs(root)[:50]:
        data = _read(run_dir)
        grant = next((g for g in data["grants"] if g.get("hash") == digest), None)
        if grant is not None:
            return run_dir, data, grant
    return None


def is_issued_marker(root, payload):
    """Whether the prompt's first line is the marker of a grant this project issued, in any state: such a prompt
    is a fork's brief, never the user coming back."""
    token = marker_token(payload)
    return bool(token) and _find_hash(root, _digest(token)) is not None


def _provider_of(payload, provider):
    if autopilot._forced(provider):
        return provider
    if payload.get("turn_id"):
        return "codex"
    return "claude" if autopilot._first(payload, "hook_event_name", "transcript_path") else "opencode"


def redeem(root, payload, provider="auto", now=None):
    """Hook-only: arm the payload's session from a grant's marker. Returns ``{"armed", "source"}``; a failed
    redemption writes nothing."""
    result = {"armed": False, "source": None}
    try:
        token = marker_token(payload)
        if not token or not autopilot._bound(root):
            return result
        session_id = autopilot._session_of(payload)
        key = tasks.session_key(session_id)
        if key is None or any(autopilot._first(payload, name) for name in SUBAGENT_FIELDS):
            return result
        cwd = autopilot._payload_cwd(payload)
        if cwd and Path(project.main_checkout(cwd)).resolve() != Path(project.main_checkout(root)).resolve():
            return result
        now = autopilot._now() if now is None else now
        with autopilot._lock(root, autopilot.HOOK_LOCK_TIMEOUT):
            found = _find_hash(root, _digest(token))
            if found is None:
                return result
            run_dir, data, grant = found
            run = autopilot._read_run(run_dir)
            surface = SURFACES.get(grant.get("surface"))
            if (_state(root, grant, now) != "issued" or surface is None or not surface["enabled"]
                    or run is None or run["status"] != "active" or now >= run["until"]
                    or autopilot._past_hard_max(run, now) or run.get("parent_run_id")
                    or session_id in (run.get("session_id"), grant.get("parent_session_id"))
                    or _provider_of(payload, provider) != grant.get("provider")):
                return result
            worktree = grant.get("worktree")
            if (not worktree or not os.path.isdir(worktree) or _checked_out(worktree) != grant["branch"]
                    or _branch_commit(worktree, grant["branch"]) != grant["head"]):
                return result
            if any(other.get("session_id") == session_id for _d, other in autopilot._live_runs(root, now)):
                return result
            path = autopilot._armed_dir(root) / "{}.json".format(key)
            if any(p == path and a.get("source") != ARMING_SOURCE for p, a in autopilot._load_armings(root, now)):
                return result
            # The grant is consumed before the arming exists: a failure in between loses it and arms nothing.
            expires = min(now + ARMING_TTL, run["until"])
            grant.update(state="redeemed", child_session_id=session_id, redeemed_at=now, arming_expires_at=expires)
            _write(run_dir, data)
            jsonio.write_json_atomic(path, {
                "session_id": session_id, "provider": grant["provider"], "source": ARMING_SOURCE,
                "command": "sprint", "label": None, "authorizations": [], "ts": now, "expires_at": expires,
                "parent_run_id": run["run_id"], "delegation_id": grant["id"],
            })
        result.update(armed=True, source=ARMING_SOURCE)
    except _BROKEN:
        result.update(armed=False, source=None)
    return result


# ── the child's start ───────────────────────────────────────────────────────


def active_parent(root, run_id, now):
    """``(run_dir, run)`` of the parent run when it is active and inside its time, else refused."""
    run_dir = autopilot.runs_dir(root) / str(run_id)
    run = autopilot._read_run(run_dir) if autopilot._RUN_ID.match(str(run_id)) else None
    if run is None or run["status"] != "active" or now >= run["until"] or autopilot._past_hard_max(run, now):
        raise _refuse("the parent run {} is not active".format(run_id), "parent_inactive",
                      hint="A forked sprint starts only while its parent run is active. Report to the parent.",
                      parent_run_id=run_id)
    return run_dir, run


def admit(root, arming, now):
    """``(parent_run_dir, parent_run, grant)`` behind a delegated arming (the caller holds the lock)."""
    run_dir, run = active_parent(root, arming.get("parent_run_id"), now)
    grant = _grant(_read(run_dir), arming.get("delegation_id"))
    surface = SURFACES.get(grant.get("surface")) if grant else None
    if (grant is None or grant.get("state") != "redeemed" or grant.get("child_session_id") != arming.get("session_id")
            or surface is None or not surface["enabled"]):
        raise _refuse("the delegation of this session was revoked, used or changed", "delegation_invalid")
    return run_dir, run, grant


def check_child_pairs(pairs, grant):
    """A delegated ``start`` names exactly the delegated branch and worktree, at the delegated commit."""
    if (len(pairs) != 1 or pairs[0][0] != grant["branch"]
            or autopilot._real(pairs[0][1]) != autopilot._real(grant["worktree"])):
        raise _refuse("this session is delegated {} in {} and nothing else".format(grant["branch"], grant["worktree"]),
                      "delegation_mismatch", branch=grant["branch"], worktree=grant["worktree"])
    if _branch_commit(pairs[0][1], grant["branch"]) != grant["head"]:
        raise _refuse("{} moved since it was delegated".format(grant["branch"]), "delegation_head_moved",
                      hint="Report to the parent; it delegates again.", branch=grant["branch"], head=grant["head"])


def mark_started(run_dir, grant_id, child_run_id, now):
    data = _read(run_dir)
    grant = _grant(data, grant_id)
    if grant is not None:
        grant.update(state="started", child_run_id=child_run_id, started_at=now)
        _write(run_dir, data)


# ── endings ─────────────────────────────────────────────────────────────────


def _parked(run):
    return [{"id": s["id"], "title": s["title"], "parked_by": s["parked_by"]}
            for s in run["steps"] if s["status"] == "parked"]


def _record_child_end(root, run, reason, now):
    parent_dir = autopilot.runs_dir(root) / str(run["parent_run_id"])
    if not autopilot._RUN_ID.match(str(run["parent_run_id"])) or not parent_dir.is_dir():
        return
    data = _read(parent_dir)
    grant = _grant(data, run.get("delegation_id"))
    if grant is None:
        return
    grant.update(state="ended", result=reason, end_detail=run.get("end_detail"), ended_at=now,
                 head_end=_branch_commit(root, grant["branch"]), parked=_parked(run))
    _write(parent_dir, data)


def _stop_children(root, run_dir, run, reason, now):
    data = _read(run_dir)
    detail = "parent run {} ended ({})".format(run["run_id"], reason)
    running = []
    if data["grants"]:
        data.pop("claim", None)
        for grant in data["grants"]:
            if grant.get("state") in ("issued", "redeemed"):
                _drop_arming(root, grant)
                grant.update(state="revoked", revoked_reason=detail)
            elif grant.get("state") == "started":
                running.append(grant.get("child_run_id"))
        _write(run_dir, data)
    # A child whose grant never read `started` is found by its own record.
    running += [r["run_id"] for _d, r in autopilot._live_runs(root, now, every=True, stale=True)
                if r.get("parent_run_id") == run["run_id"]]
    for child_id in dict.fromkeys(running):
        try:
            _end_child(root, child_id, detail, "stopped", now)
        except _BROKEN:
            continue


def on_run_finished(root, run_dir, run, reason, now):
    """Called by ``autopilot._finish`` (lock held) once the run is recorded as ended. A child's result lands on its
    parent's grant; an ending parent revokes its open grants and ends its live children, whose commits stay.
    Never raises: ending a run must succeed."""
    try:
        if run.get("parent_run_id"):
            _record_child_end(root, run, reason, now)
        else:
            _stop_children(root, run_dir, run, reason, now)
    except _BROKEN:
        pass


# ── the parent's limits while children live ─────────────────────────────────


def refuse_live(root, run_dir, branch, now=None):
    """The parent writes no branch through its verbs while a grant for it is open or its child is running."""
    now = autopilot._now() if now is None else now
    for grant in _read(run_dir)["grants"]:
        if grant.get("branch") == branch and _state(root, grant, now) in _OPEN:
            raise _refuse("{} is delegated to a forked session ({})".format(branch, _state(root, grant, now)),
                          "child_live", error=ConflictError,
                          hint="Wait with `devteam autopilot children --wait`, or end it with "
                               "`devteam autopilot delegate --revoke {}`.".format(grant["id"]),
                          branch=branch, delegation=grant["id"])


def writable(root, run_dir, branch, now=None):
    """Settle the children, then refuse ``child_live`` for a branch a forked session holds."""
    settle(root, run_dir, now)
    refuse_live(root, run_dir, branch, now)


def _recorded(data, branch):
    """The last grant of ``branch`` that has the head its child finished at, else ``None``."""
    ended = [g for g in data["grants"] if g.get("branch") == branch and g.get("head_end")]
    return ended[-1] if ended else None


def check_branch(root, run_dir, branch, now=None):
    """What a delegated branch needs before it leaves the parent (merge source, push, draft PR): no live child, and
    the commit recorded at the child's end, or one the parent's own ``merge`` put on top of it."""
    writable(root, run_dir, branch, now)
    grant = _recorded(_read(run_dir), branch)
    if grant and _branch_commit(root, branch) != _settled_head(root, grant):
        raise _refuse("{} moved after its forked session ended".format(branch), "delegated_head_moved",
                      hint="Have the user look at what moved it.", branch=branch, recorded=grant["head_end"])


def _commits(root, *args):
    lines = autopilot._git(root, "rev-list", *args)
    if lines is None:
        raise _refuse("git could not list the commits to check", "git_failed")
    return {ln.strip() for ln in lines if ln.strip()}


def check_source(root, run_dir, source, base, now=None):
    """The commit ``merge`` may merge, for a run that delegated (``None`` for one that did not). ``source`` must be
    an exact local branch name, resolved here once so the check and the merge see the same commit."""
    if not _read(run_dir)["grants"]:
        return None
    name = source[len("refs/heads/"):] if source.startswith("refs/heads/") else source
    # Listed, not resolved: a case-insensitive disk resolves `SPRINT/A-1`, and `rev-parse` takes `x~0`.
    names = autopilot._git(root, "for-each-ref", "--format=%(refname)", "refs/heads/") or []
    if "refs/heads/{}".format(name) not in [n.strip() for n in names]:
        raise _refuse("this run delegated a sprint: merge takes an exact local branch name, got {!r}".format(source),
                      "source_not_branch", source=source)
    head = _branch_commit(root, name)
    check_branch(root, run_dir, name, now)
    now = autopilot._now() if now is None else now
    known = ["^refs/heads/{}".format(base)] if base and _branch_commit(root, base) else []
    for grant in _read(run_dir)["grants"]:
        if _state(root, grant, now) not in ("redeemed", "started"):
            continue
        tips = [_branch_commit(root, grant["branch"])]
        if os.path.isdir(str(grant.get("worktree"))):
            tips.append(autopilot._head(grant["worktree"]))
        tips = [t for t in tips if t]
        if not tips:
            continue
        # The child's own line of work: not what it merged in from elsewhere, and not what the base already has.
        work = _commits(root, "--first-parent", *tips, "^" + grant["head"], *known)
        if work & _commits(root, head, "^" + grant["head"]):
            raise _refuse("{} carries the unfinished work of the forked session on {}".format(name, grant["branch"]),
                          "child_live", error=ConflictError, branch=grant["branch"], delegation=grant["id"],
                          hint="Wait with `devteam autopilot children --wait`.")
    return head


def _settled_head(root, grant):
    """The recorded head of a delegated branch, moved on by the merge the parent announced and then made: the
    branch then sits on the merged commit (fast-forward) or on the merge of the two."""
    intent = grant.get("merging")
    if isinstance(intent, dict) and intent.get("before") == grant.get("head_end"):
        head = _branch_commit(root, grant["branch"])
        lines = autopilot._git(root, "rev-list", "--parents", "-n", "1", head) if head else None
        parents = lines[0].split()[1:] if lines else []
        if head and (head == intent.get("source") or parents == [intent["before"], intent.get("source")]):
            return head
    return grant.get("head_end")


def announce_merge(root, run_dir, branch, before, source):
    """Record, before the parent's ``merge`` runs, what it is about to put on a delegated branch: the recorded head
    is then known even if ``record_merge`` cannot take the lock afterwards."""
    if not _read(run_dir)["grants"]:
        return
    with autopilot._lock(root):
        data = _read(run_dir)
        grant = _recorded(data, branch)
        if grant is None:
            return
        grant["head_end"] = _settled_head(root, grant)
        grant.pop("merging", None)
        if grant["head_end"] == before:
            grant["merging"] = {"before": before, "source": source}
        _write(run_dir, data)


def record_merge(root, run_dir, branch, before, after):
    """The parent's own ``merge`` into a delegated branch moves its recorded head, and only from that head. The
    merge already happened, so a busy lock is not an error: ``announce_merge`` covers it."""
    if not _read(run_dir)["grants"]:
        return
    try:
        with autopilot._lock(root):
            data = _read(run_dir)
            grant = _recorded(data, branch)
            if grant and grant["head_end"] == before:
                grant["head_end"] = after
                grant.pop("merging", None)
                _write(run_dir, data)
    except ConflictError:
        pass


# ── reads ───────────────────────────────────────────────────────────────────


def _row(root, grant, now):
    run = _child_run(root, grant)
    steps = run["steps"] if run else []
    state = _state(root, grant, now)
    return {
        "delegation_id": grant["id"], "sprint": grant.get("sprint"), "branch": grant.get("branch"),
        "worktree": grant.get("worktree"), "surface": grant.get("surface"), "provider": grant.get("provider"),
        "state": state, "created_at": grant.get("created_at"), "expires_at": grant.get("expires_at"),
        "head_start": grant.get("head"), "head_end": grant.get("head_end"),
        "child_session_id": grant.get("child_session_id"), "child_run_id": grant.get("child_run_id"),
        "run_status": run["status"] if run else None,
        "result": (run.get("end_reason") if run else None) or grant.get("result"),
        "detail": grant.get("revoked_reason") or (run.get("end_detail") if run else None) or grant.get("end_detail"),
        "steps": {"total": len(steps), "settled": sum(1 for s in steps if s["status"] in autopilot.SETTLED)},
        "decisions": run["counters"].get("decisions", 0) if run else 0,
        "parked": _parked(run) if run else grant.get("parked", []),
    }


def rows(root, run_dir, now=None):
    """Every grant of a run with its child's state (read-only)."""
    now = autopilot._now() if now is None else now
    grants = _read(run_dir)["grants"]
    # A grant reads `started` just before its child's record is written, both under the lock: a child not readable
    # here is read again under it, so a fork that is starting is never reported ended.
    if any(g.get("state") == "started" and _child_run(root, g) is None for g in grants):
        with autopilot._lock(root):
            return [_row(root, grant, now) for grant in _read(run_dir)["grants"]]
    return [_row(root, grant, now) for grant in grants]


def _parent_dir(root, run_id, where):
    """``(run_dir, run)`` of the run whose children are asked for: ``--run``, else the newest run with grants,
    a live one before an ended one and the one working in ``where`` first. An ended parent stays readable."""
    if run_id:
        return autopilot._find(root, run_id)
    found = []
    for run_dir in autopilot._run_dirs(root)[:50]:
        run = autopilot._read_run(run_dir)
        if run is not None and _read(run_dir)["grants"]:
            found.append((run_dir, run))
    live = [item for item in found if item[1]["status"] != "ended"]
    picked = autopilot._by_worktree(live, where or root) or live or found
    if not picked:
        raise _refuse("no run of this project delegated a sprint", "no_such_run")
    if len(live) > 1 and len(picked) > 1:
        raise _refuse("{} parent runs are live".format(len(picked)), "ambiguous_run", error=ConflictError,
                      hint="Pass `--run <id>`.", runs=autopilot._live_rows(picked))
    return picked[0]


def _marks(found):
    return [(r["delegation_id"], r["state"], r["run_status"], r["result"], r["steps"]["settled"]) for r in found]


def children(root, run_id=None, where=None, wait=False, timeout=None, sleep=time.sleep, clock=time.monotonic):
    """``{run_id, run_status, children, changed, timed_out}``. ``wait`` blocks until a child changes state, settles a
    step or the timeout passes, comparing with what this call first read; with no open grant or live child it returns
    at once. The only write is ending a child that passed its deadline (``settle``)."""
    autopilot._require_bound(root)
    limit = WAIT_DEFAULT if timeout is None else timeout
    if not 0 <= limit <= WAIT_MAX:
        raise UsageError("--timeout takes 0 to {} seconds".format(WAIT_MAX))
    run_dir, run = _parent_dir(root, run_id, where)
    settle(root, run_dir)
    found = rows(root, run_dir)
    changed = timed_out = False
    if wait and any(r["state"] in _OPEN for r in found):
        first, deadline = _marks(found), clock() + limit
        while True:
            left = deadline - clock()
            if left <= 0:
                timed_out = True
                break
            sleep(min(WAIT_POLL, left))
            settle(root, run_dir)
            found = rows(root, run_dir)
            if _marks(found) != first:
                changed = True
                break
        run = autopilot._read_run(run_dir) or run
    return {"run_id": run["run_id"], "run_status": run["status"], "children": found, "changed": changed,
            "timed_out": timed_out}
