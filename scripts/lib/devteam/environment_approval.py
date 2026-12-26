"""The remembered approval of a project's start and stop (ADR-0127).

``environment-approvals.json`` holds what the user of this machine approved, and the requests waiting for an
answer. No CLI leaf, argument or environment variable stores an approval: ``request`` only writes what may be
asked, ``forget`` only removes, and :func:`capture` stores one from the user's own answer to the question tool.
It is called by ``scripts/hooks/post-tool-use/06c-environment-approval.sh`` and by nothing else.

``docs/specs/local-environment-catalog-contract.md`` is the authority on shapes, names and errors.
"""

from __future__ import annotations

import argparse
import calendar
import json
import os
import re
import stat
import sys
import time

from . import autopilot, jsonio, paths, project, tasks
from .errors import ConflictError, DevteamError, EnvError
from .lock import Lock

RECORD_NAME = "environment-approvals.json"
LOCK_NAME = ".environment-approvals.lock"
SCHEMA = 1
LABELS = {"start": "Run and remember on this machine", "stop": "Stop and remember on this machine"}
PENDING_TTL = 30 * 60
MAX_APPROVALS = 20
MAX_OPTION_TEXT = 600
MAX_RECORD_BYTES = 4 * 1024 * 1024
MAX_PAYLOAD_BYTES = 4 * 1024 * 1024
#: Payload fields that mark an answer as a sub-agent's, whatever their value.
SUBAGENT_FIELDS = ("agent_id", "agentId", "parent_id")

_DIGEST = re.compile(r"[0-9a-f]{64}\Z")
_STAMP = "%Y-%m-%dT%H:%M:%SZ"


def _stamp(epoch):
    return time.strftime(_STAMP, time.gmtime(epoch))


def _epoch(value):
    try:
        return calendar.timegm(time.strptime(value, _STAMP))
    except (TypeError, ValueError, OverflowError):
        return None


def _checkout_key(root):
    return os.path.realpath(str(root))


def _same_checkout(a, b):
    return isinstance(a, str) and os.path.normcase(a) == os.path.normcase(b)


# ── the record ───────────────────────────────────────────────────────────────

def record_path(root, machine=None):
    """The record of ``root``'s project, shared by the main checkout and its worktrees.

    Always in the store's machine-local folder: ``project.state_dir`` of an old layout lies inside the checkout,
    where a clone could carry someone else's approval. A reader passes ``machine``, so that no id is created.
    """
    data = project.load(project.main_checkout(root)) or project.load(root)
    if not data:
        raise EnvError("{} is not a bound project".format(root), details={"reason": "not_bound"})
    return paths.machine_project_dir(data["project_id"], machine) / RECORD_NAME


def _empty():
    return {"schema": SCHEMA, "approvals": {}, "pending": []}


def _read(path):
    """The record, an empty one when there is none, or ``None`` when it cannot be trusted."""
    try:
        info = os.stat(str(path))
    except FileNotFoundError:
        return _empty()
    except (OSError, ValueError):
        return None
    if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_RECORD_BYTES:
        return None
    try:
        data = jsonio.read_json(path)
    except (DevteamError, OSError, ValueError, RecursionError):
        return None
    if not isinstance(data, dict) or type(data.get("schema")) is not int or data["schema"] != SCHEMA:
        return None
    approvals, pending = data.get("approvals"), data.get("pending")
    if not isinstance(approvals, dict) or not isinstance(pending, list):
        return None
    if not all(isinstance(v, list) and all(isinstance(e, dict) for e in v) for v in approvals.values()):
        return None
    return data if all(isinstance(p, dict) for p in pending) else None


def _locked(path):
    return Lock(path.parent / LOCK_NAME, timeout=5.0, stale_after=30.0)


def _live(entry, now):
    expires = _epoch(entry.get("expires_at"))
    return expires is not None and now < expires <= now + PENDING_TTL


def _plan_key(entry):
    return entry.get("action"), entry.get("mode"), entry.get("services")


def approved_at(checkout, action, mode, services, plan_digest):
    """When this machine approved that exact plan of that checkout, or ``None``. Reads only."""
    if not plan_digest:
        return None
    try:
        machine = paths.confirmed_machine_id()
        if not machine:
            return None
        record = _read(record_path(checkout, machine))
    except (DevteamError, OSError, ValueError):
        return None
    if record is None:
        return None
    key = _checkout_key(checkout)
    for name, entries in record["approvals"].items():
        if not _same_checkout(name, key):
            continue
        for entry in entries:
            if _plan_key(entry) == (action, mode, list(services)) and entry.get("plan_digest") == plan_digest \
                    and entry.get("machine_id") == machine and _epoch(entry.get("approved_at")) is not None:
                return entry["approved_at"]
    return None


# ── request ──────────────────────────────────────────────────────────────────

def _one_line(text):
    return tasks.clean_line(str(text), 100000) or ""


def _option_text(body):
    """One line that names everything the user is asked to remember."""
    commands = []
    for command in body["commands"]:
        run = command["run"]
        run = "stop the process this session started" if run is None else _one_line(run)
        commands.append("{} (in {})".format(run, _one_line(command["cwd"] or ".")))
    preview = body["preview"]
    text = "{} {} in {} mode{}{}: {}".format(
        "Start" if body["action"] == "start" else "Stop", _one_line(body["path"]), body["mode"],
        ", compose project {}".format(_one_line(preview["project"])) if preview else "",
        ", services {}".format(", ".join(body["services"])) if body["services"] else "", "; then ".join(commands))
    flags = ["{} {}{}".format(_one_line(f["service"] or "project"), f["flag"],
                              " ({})".format(_one_line(f["detail"])) if f["detail"] else "")
             for f in body["flags"]]
    if flags:
        text += ". Flags: " + "; ".join(flags)
    return "{}. ref {}".format(text, body["plan_digest"][:12])


def _refuse_unreadable(path):
    return EnvError("the approval record cannot be read",
                    hint="`devteam environment forget` replaces it with an empty one.",
                    details={"reason": "record_unreadable"})


def cmd_request(args, emitter):
    """Write the pending request the user may answer. Stores no approval."""
    from . import environment

    ctx = environment._open(args)
    root = str(ctx.root)
    body = environment.show_body(ctx, args.action, args.mode, args.service or [])
    if body["state"] != "fresh":
        raise ConflictError("the catalog is not fresh, so nothing can be remembered",
                            details={"reason": "catalog_not_fresh", "state": body["state"]})
    if any(a["reason"] != "not_approved" for a in body["ask"]) or not body["plan_digest"]:
        raise ConflictError("this run always needs a question, so it cannot be remembered",
                            details={"reason": "not_rememberable", "ask": body["ask"]})
    result = {k: body[k] for k in ("path", "action", "mode", "services", "plan_digest")}
    path = record_path(root)
    if body["approved"]:
        result.update(already_approved=True, label=None, option_text=None, expires_at=None)
        return result, "already approved on this machine on {}".format(body["approved_at"])
    text = _option_text(body)
    if len(text) > MAX_OPTION_TEXT:
        raise ConflictError("the commands and flags do not fit in one option",
                            details={"reason": "option_too_long"})
    now = int(time.time())
    entry = {
        "checkout": _checkout_key(root), "action": body["action"], "mode": body["mode"],
        "services": body["services"], "plan_digest": body["plan_digest"], "flags": body["flags"],
        "machine_id": paths.machine_id(), "label": LABELS[body["action"]], "option_text": text,
        "created_at": _stamp(now), "expires_at": _stamp(now + PENDING_TTL),
    }
    with _locked(path):
        record = _read(path)
        if record is None:
            raise _refuse_unreadable(path)
        record["pending"] = [p for p in record["pending"] if _live(p, now) and not (
            _same_checkout(p.get("checkout"), entry["checkout"]) and _plan_key(p) == _plan_key(entry))] + [entry]
        jsonio.write_json_atomic(path, record)
    result.update(already_approved=False, label=entry["label"], option_text=text, expires_at=entry["expires_at"])
    return result, "{}\n  {}".format(entry["label"], text)


# ── forget ───────────────────────────────────────────────────────────────────

def cmd_forget(args, emitter):
    """Remove approvals and pending requests. Adds nothing."""
    from . import docker

    # Its own `--all` means every checkout of this project, not the registry-wide one of `devteam docker`.
    ctx = docker._open(argparse.Namespace(path=args.path), need_bound=True, probe_engine=False)
    root = str(ctx.root)
    path = record_path(root)
    everything = bool(args.all)
    removed = pending_removed = 0
    if os.path.lexists(str(path)):
        key = _checkout_key(root)
        with _locked(path):
            record = _read(path)
            if record is None:
                jsonio.write_json_atomic(path, _empty())
            else:
                names = [n for n in record["approvals"] if everything or _same_checkout(n, key)]
                removed = sum(len(record["approvals"].pop(n)) for n in names)
                kept = [] if everything else [p for p in record["pending"] if not _same_checkout(p.get("checkout"), key)]
                pending_removed = len(record["pending"]) - len(kept)
                record["pending"] = kept
                if names or pending_removed:
                    jsonio.write_json_atomic(path, record)
    body = {"path": root, "all": everything, "removed": removed, "pending_removed": pending_removed}
    return body, "removed {} approval(s) and {} pending request(s)".format(removed, pending_removed)


# ── capture ──────────────────────────────────────────────────────────────────

def _offered(question):
    """``[(label, text)]`` of a question's options: the text is the description, or the title for bare strings."""
    out = []
    options = question.get("options")
    for option in options if isinstance(options, list) else ():
        if isinstance(option, dict):
            labels = autopilot._option_labels({"options": [option]})
            if labels:
                out.append((autopilot._bare_label(labels[0]), (option.get("description"),)))
        elif isinstance(option, str) and option:
            out.append((autopilot._bare_label(option), (question.get("title"), question.get("question"))))
    return out


def _answer_keys(question):
    return {question[k] for k in ("id", "question", "title") if isinstance(question.get(k), str)}


def _judge(payload, question, others_quoted, pending, provider):
    """``(shown, chosen, provider)`` for one asked question.

    ``shown``: the pending requests whose text the question carried. ``chosen``: the one the user picked to
    remember, or ``None``. ``provider`` is ``None`` when the question has no final answer.
    """
    offered = _offered(question)
    shown = [p for p in pending
             if isinstance(p.get("option_text"), str) and any(p["option_text"] in texts for _, texts in offered)]
    if not shown:
        return [], None, None
    # The same reading `autopilot.chosen_consent_for` does, plus: exactly one answer.
    single = dict(payload, tool_input={"questions": [question]})
    found = autopilot.chosen_consent_for(single, LABELS.values(), "", provider)
    if found is None:
        return [], None, None
    answers = autopilot._answer_map(payload)
    quoted_ok = not answers and not others_quoted
    picks = [autopilot._bare_label(p) for p in
             autopilot._answers_to(question, answers, autopilot._response_text(payload), quoted_ok)]
    if not picks:
        return [], None, None
    name, label = found
    chosen = None
    if label and picks == [label]:
        texts = [t for offered_label, t in offered if offered_label == label]
        if len(texts) == 1:
            matches = [p for p in shown if p.get("label") == label and p["option_text"] in texts[0]]
            if len(matches) == 1:
                chosen = matches[0]
    return shown, chosen, name


def _usable(entry):
    services = entry.get("services")
    return (entry.get("action") in LABELS and entry.get("label") == LABELS[entry["action"]]
            and isinstance(entry.get("mode"), str) and isinstance(entry.get("checkout"), str)
            and isinstance(services, list) and all(isinstance(s, str) for s in services)
            and isinstance(entry.get("plan_digest"), str) and bool(_DIGEST.match(entry["plan_digest"])))


def _apply_answer(path, payload, questions, provider, now, machine):
    """Store or drop what the answer says about this record's pending requests."""
    with _locked(path):
        record = _read(path)
        if record is None:
            return 0
        pending = [p for p in record["pending"] if _live(p, now) and _usable(p) and p.get("machine_id") == machine]
        keys = [_answer_keys(q) for q in questions]
        others_quoted = any(autopilot._quoted(q) for q in questions)
        spent, approved = [], []
        for index, question in enumerate(questions):
            # One answer must belong to one question only.
            if any(keys[index] & other for i, other in enumerate(keys) if i != index):
                continue
            shown, chosen, name = _judge(payload, question, others_quoted, pending, provider)
            spent += shown
            if chosen is not None:
                approved.append((chosen, name))
        if not spent:
            return 0
        for chosen, name in approved:
            entry = {k: chosen[k] for k in ("action", "mode", "services", "plan_digest")}
            entry.update(flags=chosen.get("flags") or [], provider=name, approved_at=_stamp(now),
                         machine_id=machine)
            checkout = chosen["checkout"]
            entries = [e for e in record["approvals"].get(checkout, [])
                       if (_plan_key(e), e.get("plan_digest")) != (_plan_key(entry), entry["plan_digest"])]
            record["approvals"][checkout] = (entries + [entry])[-MAX_APPROVALS:]
        record["pending"] = [p for p in record["pending"] if _live(p, now) and p not in spent]
        jsonio.write_json_atomic(path, record)
        return len(approved)


def capture(payload, roots, provider="auto", now=None):
    """Store the approval the user's own final answer grants; return how many were stored.

    ``roots`` are directories of the session; the first whose record has a pending request shown by the
    question is the one judged. A record that cannot be read is left as it is.
    """
    if not isinstance(payload, dict) or any(payload.get(f) is not None for f in SUBAGENT_FIELDS):
        return 0
    # The opencode plugin could not tell whether the session has a parent.
    if "parent_unresolved" in payload:
        return 0
    # An opencode payload (the dispatcher's marker, or its camel-case `sessionID`) must state that the session
    # has no parent: silence is what a plugin that never looked, an older one included, sends for a child.
    if (provider == "opencode" or "sessionID" in payload) and payload.get("parent_known") is not True:
        return 0
    questions = autopilot._questions_asked(payload)
    if not questions:
        return 0
    try:
        machine = paths.confirmed_machine_id()
    except DevteamError:
        return 0
    if not machine:
        return 0
    now = int(time.time()) if now is None else now
    texts = [text for q in questions for _, group in _offered(q) for text in group if isinstance(text, str)]
    seen = set()
    for root in roots:
        if not root or not os.path.isdir(root):
            continue
        try:
            path = record_path(project.resolve_root(root), machine)
        except (DevteamError, OSError, ValueError):
            continue
        if str(path) in seen:
            continue
        seen.add(str(path))
        record = _read(path)
        if record and any(p.get("option_text") in texts and p.get("machine_id") == machine for p in record["pending"]):
            return _apply_answer(path, payload, questions, provider, now, machine)
    return 0


def capture_hook():
    """The PostToolUse hook's entry point: the payload on stdin. Prints nothing and never fails."""
    try:
        data = sys.stdin.buffer.read(MAX_PAYLOAD_BYTES + 1)
        if len(data) > MAX_PAYLOAD_BYTES:
            return
        payload = json.loads(data.decode("utf-8-sig"))
        cwd = payload.get("cwd") if isinstance(payload, dict) else None
        roots = [os.getcwd(), os.environ.get("CLAUDE_PROJECT_DIR"), cwd if isinstance(cwd, str) else None]
        capture(payload, roots, provider=os.environ.get("DEVTEAM_PROVIDER") or "auto")
    except Exception:  # noqa: BLE001 - a hook never disturbs the provider; no approval means asking again
        return
