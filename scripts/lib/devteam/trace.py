"""The execution trace: one span per agent spawn, the tree derived on read (ADR-0041).

Spec: ``docs/specs/execution-trace.md``. The trace sits beside the task board (ADR-0018) and
never touches its record: ``<state-dir>/task-board/trace/<session-key>.json``, one file per
session, written only by :func:`capture` and :func:`settle` under a per-session lock, atomically,
and never deleted. The board lists only the top level of ``task-board/``, so this subdirectory
is invisible to it.

Unlike the board, every agent type is a span — review/QA agents and provider built-ins too —
because cost is the point. The tree (session → turn → span → nested span) is built by
:func:`build` on read; a span's parent is the span whose ``agent_id`` equals its ``owner``.

A hook calls :func:`capture` and :func:`settle`, so neither raises.
"""

from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

from . import command_usage, jsonio, lock, model_pricing, review_triggers, tasks, usage, versions
from .errors import DevteamError

SCHEMA = 1
TRACE_DIR = "trace"
#: Most spans one session's trace keeps: a runaway loop must not grow the file without bound.
MAX_SPANS = 500
#: Child-session aliases kept (opencode child sessions, Codex child threads).
MAX_ALIASES = 200

#: Most ended spans one Stop tries to read usage for, and how often one span is retried: a Stop
#: must stay bounded however many agents a session ran (each read is capped by ``usage.READ_CAP``).
SETTLE_READS = 20
USAGE_TRIES = 3
#: Bytes of usage files one Stop reads at most, all spans together; the rest waits for the next Stop.
SETTLE_BYTES = 256 * 1024 * 1024
#: A span still running this long after it started is settled ``interrupted``: a background agent
#: whose hand-back never came, a Codex agent never waited on. Same age the board gives a review wait.
RUNNING_MAX_AGE = tasks.PENDING_MAX_AGE

ENDED = ("completed", "failed", "cancelled", "interrupted")
#: An agent name a span may carry; the same charset `insights` reads back (ADR-0042) and the board's
#: spawn names use (`review_triggers.AGENT_NAME_RE`).
_AGENT_NAME = review_triggers.AGENT_NAME_RE
#: The public name of that charset: insights.py reads trace content back through it.
SAFE_NAME = _AGENT_NAME
#: A semver version a trace may carry (a pre-release suffix allowed).
SAFE_VERSION = re.compile(r"^\d+\.\d+\.\d+(?:-[0-9A-Za-z.]{1,32})?$")
_HANDBACK_FAILED = ("failed", "killed", "error")

#: Characters a span's ``last_output`` keeps: a one-line excerpt of the agent's report, never the report.
LAST_OUTPUT_MAX = 140
PROMPT_EXCERPT_MAX = 120
#: Raw report characters :func:`last_output` looks at, and kept text it gathers before cutting: the
#: excerpt is the report's head, so the rest is never scanned (a report can be megabytes).
_LAST_OUTPUT_SCAN = 64 * 1024
_LAST_OUTPUT_GATHER = 1024
_HTML_COMMENT = re.compile(r"<!--.*?(?:-->|\Z)", re.DOTALL)
_TASK_RESULT = re.compile(r"<task_result>(.*?)(?:</task_result>|\Z)", re.DOTALL)
#: Lines that carry no prose: table rows (the run banner), headings, rules, fence markers.
_NOISE_LINE = re.compile(r"^\s*(?:\||#{1,6}(?:\s|$)|[-*_=]{3,}\s*$)")
_FENCE = re.compile(r"^\s*(?:```|~~~)")
_LIST_MARK = re.compile(r"^\s*(?:[-*+>]|\d{1,3}[.)])\s+")


def trace_dir(root, project_id):
    return tasks.tasks_dir(root, project_id) / TRACE_DIR


def trace_path(root, project_id, session_id):
    key = tasks.session_key(session_id)
    if key is None or key == "aliases":
        return None  # `aliases.json` is the child-session map, never a session's trace
    return trace_dir(root, project_id) / "{}.json".format(key)


def _lock(path):
    return lock.Lock(str(path)[: -len(".json")] + ".lock", timeout=tasks.LOCK_TIMEOUT, stale_after=30.0)


def _load(path):
    try:
        with open(str(path), "rb") as handle:
            raw = handle.read(usage.READ_CAP + 1)
        if len(raw) > usage.READ_CAP:
            return None
        data = json.loads(raw.decode("utf-8"))
    except (OSError, UnicodeError, ValueError, RecursionError):
        return None
    if not isinstance(data, dict) or data.get("schema") != SCHEMA or not isinstance(data.get("spans"), list):
        return None
    if len(data["spans"]) > MAX_SPANS or not all(isinstance(s, dict) and isinstance(s.get("agent"), str) for s in data["spans"]):
        return None
    return data


def _aliases_path(root, project_id):
    return trace_dir(root, project_id) / "aliases.json"


def _read_aliases(path):
    """The alias map, ``{}`` when absent, ``None`` when unreadable (never overwritten then)."""
    try:
        data = jsonio.read_json(path, default={})
    except (DevteamError, OSError, ValueError):
        return None
    found = data.get("aliases", {}) if isinstance(data, dict) else None
    return found if isinstance(found, dict) else None


def _root_session(root, project_id, session_id):
    """The top session a child session (opencode) or child thread (Codex) belongs to, else itself."""
    found = (_read_aliases(_aliases_path(root, project_id)) or {}).get(session_id)
    return (found, True) if isinstance(found, str) and found else (session_id, False)


root_session = _root_session


def _write_alias(root, project_id, child, top):
    """Route ``child``'s later hook calls to ``top``'s trace. A bounded map: the oldest entry drops out."""
    if not child or child == top:
        return
    own = trace_path(root, project_id, child)
    if own is None or own.exists():
        return  # a session with a trace of its own is a top session, never someone's child
    path = _aliases_path(root, project_id)
    with _lock(path):
        aliases = _read_aliases(path)
        if aliases is None:
            return
        aliases.pop(child, None)
        aliases[child] = top
        while len(aliases) > MAX_ALIASES:
            aliases.pop(next(iter(aliases)))
        jsonio.write_json_atomic(path, {"schema": SCHEMA, "aliases": aliases})


def _provider_and_tool(payload):
    tool_name = payload.get("tool_name") if isinstance(payload.get("tool_name"), str) else ""
    bare_tool = payload.get("tool") if isinstance(payload.get("tool"), str) else ""
    bare = tasks.codex_tool(tool_name)
    if tool_name in tasks.CLAUDE_AGENT_TOOLS:
        return "claude", tool_name
    if bare in tasks.CODEX_AGENT_TOOLS:
        return "codex", bare
    if bare_tool.lower() == "task":
        return "opencode", "task"
    return None, None


def _kind(provider, name):
    if review_triggers.agent_name(name):
        return "review"
    if review_triggers.is_builtin(provider, name):
        return "builtin"
    return "agent"


def _response_fields(payload):
    """``(agent_id, model, duration_ms, tool_uses, async)`` from a Claude ``Agent`` result."""
    agent_id = model = duration = tools = None
    for found in tasks.json_objects(payload.get("tool_response") or payload.get("tool_output")):
        agent_id = agent_id or tasks.id_text(found.get("agentId"))
        model = model or (found.get("resolvedModel") if isinstance(found.get("resolvedModel"), str) else None)
        if duration is None and isinstance(found.get("totalDurationMs"), int):
            duration = found["totalDurationMs"]
        if tools is None and isinstance(found.get("totalToolUseCount"), int):
            tools = found["totalToolUseCount"]
    return agent_id, model, duration, tools, tasks.async_launch(payload)


def _findings(value):
    """A review's last ``<!-- review-result: findings=N -->`` in an agent's report, else ``None``.

    Read like the board reads it: the fields that echo the agent's prompt are dropped first, so a
    prompt that quotes a marker is never counted, and only the report's own last marker counts.
    """
    found = review_triggers.markers(tasks.agent_report(value))
    return found[-1] if found else None


def _finding_details(value):
    """Optional validated review details; malformed legacy text remains count-only."""
    details = []
    for item in review_triggers.finding_details(tasks.agent_report(value)):
        title = tasks.clean_line(item.get("title"), 240)
        if title is None:
            continue
        clean = {"severity": item["severity"], "disposition": item["disposition"], "title": title}
        for key in ("id", "location"):
            excerpt = tasks.clean_line(item.get(key), 240)
            if excerpt is not None:
                clean[key] = excerpt
        details.append(clean)
    return details


def _safe_finding_details(value):
    """Re-sanitize stored details when reading old or manually edited trace files."""
    if not isinstance(value, list):
        return []
    details = []
    for item in value[:50]:
        if not isinstance(item, dict) or item.get("severity") not in ("BLOCKING", "SUGGESTION", "NITPICK", "QUESTION"):
            continue
        if item.get("disposition") not in ("open", "unknown", "resolved", "deferred", "not_done"):
            continue
        clean = {"severity": item["severity"], "disposition": item["disposition"]}
        for key in ("id", "title", "location"):
            excerpt = tasks.clean_line(item.get(key), 240)
            if excerpt is not None:
                clean[key] = excerpt
        if "id" in clean and "title" in clean:
            details.append(clean)
    return details


def _report_text(value, depth=0):
    """The prose of an agent's report in a tool result: Claude's ``content`` text parts, opencode's
    ``<task_result>``, a Codex final message; ``""`` when there is none."""
    if depth > 4:
        return ""
    if isinstance(value, str):
        stripped = value.lstrip()
        if stripped.startswith(("{", "[")):
            try:
                return _report_text(json.loads(value), depth + 1)
            except ValueError:
                pass
        found = _TASK_RESULT.search(value[:_LAST_OUTPUT_SCAN])
        return found.group(1) if found else value
    if isinstance(value, list):
        parts = [_report_text(v.get("text") if isinstance(v, dict) else v, depth + 1) for v in value[:20]]
        return "\n".join(p for p in parts if p)
    if isinstance(value, dict):
        value = tasks.agent_report(value)  # never the fields that echo the agent's prompt
        for key in ("content", "result", "text", "output", "message"):
            if key in value:
                found = _report_text(value[key], depth + 1)
                if found:
                    return found
    return ""


def last_output(value):
    """A one-line, redacted excerpt of an agent's report, at most :data:`LAST_OUTPUT_MAX` characters,
    else ``None``. Never raises.

    The report's head after the lines that carry no prose (run banner, headings, code, HTML comments)
    are dropped; whitespace collapses, invisible characters go, and secrets are masked before the
    cut. Only whole lines are kept, so a secret is never cut into a shorter, unmatched piece.
    """
    try:
        return _excerpt(_report_text(value))
    except (TypeError, ValueError, AttributeError, RecursionError):
        return None


def _excerpt(text):
    """:func:`last_output` of a report already reduced to text (also how a stored excerpt is read back)."""
    try:
        if not isinstance(text, str) or not text.strip():
            return None
        truncated = len(text) > _LAST_OUTPUT_SCAN
        lines = _HTML_COMMENT.sub(" ", text[:_LAST_OUTPUT_SCAN]).splitlines()
        if truncated and lines:
            lines.pop()  # possibly cut mid-line
        kept, size, fenced = [], 0, False
        for line in lines:
            if _FENCE.match(line):
                fenced = not fenced
                continue
            if fenced or not line.strip() or _NOISE_LINE.match(line):
                continue
            line = _LIST_MARK.sub("", line).strip()
            kept.append(line)
            size += len(line) + 1
            if size >= _LAST_OUTPUT_GATHER:
                break
        return tasks.clean_line(" ".join(kept), LAST_OUTPUT_MAX)
    except (TypeError, ValueError, AttributeError, RecursionError):
        return None


def _event(payload):
    """What an agent-tool payload stands for: ``(provider, op, body)``, else ``None``."""
    provider, tool = _provider_and_tool(payload)
    if provider is None:
        return None
    inp = tasks.as_dict(payload.get("tool_input")) or tasks.as_dict(payload.get("args"))
    event = tasks.as_text(payload.get("hook_event_name"))
    after = event in ("PostToolUse", "PostToolUseFailure") or any(
        k in payload for k in ("output", "tool_response", "tool_output")
    )
    use_id = tasks.first_text(payload, "tool_use_id", "toolUseId")
    if tool == "wait_agent":
        # A finished v1 agent's state is `{"completed": <its final message>}`: the report itself.
        results = [
            (ident, status, failed, last_output(state.get("completed")) if isinstance(state, dict) else None)
            for ident, state, status, failed in tasks.wait_entries(payload.get("tool_response"))
        ]
        return (provider, "wait", results) if results else None
    if tool == "close_agent":
        ident = tasks.id_text(inp.get("target") or inp.get("id") or inp.get("agent_id"))
        return (provider, "wait", [(ident, "cancelled", False, None)]) if ident else None
    name = review_triggers.spawn_name(tasks.first_text(inp, "subagent_type", "agent_type"))
    if name is not None and not SAFE_NAME.match(name):
        return None  # a name no agent carries: recorded before the provider checks it, so never trusted
    if not after:
        if not name or not use_id:
            return None
        return provider, "spawn", {
            "id": use_id, "agent": name, "kind": _kind(provider, name),
            "background": inp.get("run_in_background") is True,
        }
    if not use_id:
        return None
    if event == "PostToolUseFailure":
        return provider, "end", {"id": use_id, "status": "failed"}
    if tool == "spawn_agent":
        ref = tasks.spawned_agent_id(payload.get("tool_response"))
        if ref:
            return provider, "ref", {"id": use_id, "agent_id": ref}
        task_path = tasks.spawned_task_path(payload.get("tool_response"))
        if task_path:
            # Multi-agent v2: no agent id, only a task path; its end is the parent rollout's
            # FINAL_ANSWER, read by `settle`.
            return provider, "ref", {"id": use_id, "agent_path": task_path}
        # No agent at all: failed, as the board records it (`tasks._agent_op`).
        return provider, "end", {"id": use_id, "status": "failed"}
    report = payload.get("tool_response") or payload.get("tool_output") or payload.get("output")
    findings = _findings(report)
    details = _finding_details(report)
    if provider == "opencode":
        return provider, "end", {
            "id": use_id, "status": "completed", "findings": findings, "finding_details": details, "last_output": last_output(report),
            "agent_id": tasks.id_text(payload.get("agent_session_id")),
            "usage": usage.from_payload(payload.get("agent_usage")),
            "usage_segments": payload.get("agent_usage_segments") if isinstance(payload.get("agent_usage_segments"), list) else None,
            "model": payload.get("agent_model") if isinstance(payload.get("agent_model"), str) else None,
        }
    agent_id, model, duration, tools, launched = _response_fields(payload)
    body = {"id": use_id, "agent_id": agent_id, "model": model, "duration_ms": duration, "tool_uses": tools}
    if launched:
        return provider, "background", body
    body["findings"] = findings
    body["finding_details"] = details
    body["last_output"] = last_output(report)
    return provider, "end", dict(body, status="completed")


def _turn_of(root, project_id, session_id, spans):
    """Current turn data, retaining only an explicitly recorded user prompt excerpt."""
    record = tasks.record_path(root, project_id, session_id)
    started, excerpt = tasks.current_turn(record) if record is not None else (None, "")
    if started is None:
        last = max((s for s in spans if s.get("turn_at")), key=lambda s: s["turn_at"], default=None)
        if last:
            return (last["turn_at"], last.get("command"), last.get("prompt_excerpt"),
                    last.get("prompt_origin") if last.get("prompt_origin") in ("user", "model", "unknown") else "unknown")
        return (None, None, None, "unknown")
    return started, command_usage.invocation(excerpt), tasks.clean_line(excerpt, PROMPT_EXCERPT_MAX), "user"


#: The tree this module runs from; its version is the harness that produced the trace.
#: The tree this module runs from; its version is the harness that produced the trace.
TREE = Path(__file__).resolve().parents[3]


def harness_version():
    """The dev-team-agents version this code is: the installed version directory's name
    (``core/versions/<v>/``, pre-releases included), else the newest CHANGELOG heading."""
    if TREE.parent.name == "versions" and SAFE_VERSION.match(TREE.name):
        return TREE.name
    return versions.version_from_tree(TREE)


def _new_trace(session_id, provider, now):
    return {
        "schema": SCHEMA, "session_id": session_id, "provider": provider,
        # Lets the optimization loop compare cost before and after a harness change.
        "harness_version": harness_version(),
        "created_at": now, "updated_at": now,
        "scan": {"opened_at": now, "tx_path": None, "tx_offset": None, "queue_ids": []},
        "spans": [],
    }


def _find(spans, ident):
    return next((s for s in spans if ident and ident in (s.get("id"), s.get("agent_id"))), None)


def _usage_source(span, provider, transcript, session_id):
    """``(path, model_hint, agent_id)``: the file holding an ended span's usage, else ``(None, …)``.

    Pure lookup, no lock held: the Claude subagent transcript, the Codex child rollout (v1 by agent
    id, v2 by the child's first line naming its parent thread and task path).
    """
    if provider == "claude":
        agent_id = span.get("agent_id") or usage.claude_agent_id_for(transcript, span.get("id"))
        return usage.claude_subagent_path(transcript, agent_id), agent_id
    if provider == "codex" and span.get("agent_id"):
        return usage.codex_rollout(span["agent_id"], span.get("started_at")), None
    if provider == "codex" and span.get("agent_path"):
        parent = usage.codex_thread_id(span.get("rollout_path") or transcript) or session_id
        return usage.codex_child_rollout(parent, span["agent_path"], span.get("started_at")), None
    return None, None


def _read_usage(span, provider, transcript, session_id, budget):
    """``{"usage", "model", "agent_id"}`` read for one ended span, ``{}`` when not readable yet, or
    ``None`` when the Stop's byte budget is spent (the span is not charged a try then)."""
    path, agent_id = _usage_source(span, provider, transcript, session_id)
    found = {"agent_id": agent_id} if agent_id and not span.get("agent_id") else {}
    if path is None or not os.path.isfile(str(path)):
        return found
    size = os.path.getsize(str(path))
    if size > budget["left"]:
        return None
    budget["left"] -= size
    if provider == "claude":
        found["usage"] = usage.claude_transcript_usage(path)
        found["usage_segments"] = usage.claude_transcript_segments(path)
    else:
        found["usage"], found["model"] = usage.codex_rollout_usage(path)
        found["usage_segments"] = usage.codex_rollout_segments(path)
    return found


def _is_v2(span):
    return span.get("status") == "running" and bool(span.get("agent_path"))


def _mark_rollout(span, transcript):
    """Keep where the parent rollout ends at this v2 spawn (``usage.rollout_mark``), once."""
    if not span.get("rollout_path"):
        span.update(usage.rollout_mark(transcript) or {})


def _settle_v2(trace, transcript, now):
    """End v2 spans at their FINAL_ANSWER, by the rule the board uses (``usage.codex_v2_matches``).

    A span with none is left to :data:`RUNNING_MAX_AGE`; spans whose spawn wrote to another rollout
    (a nested spawn from a child thread, a resumed thread) are not read here.
    """
    open_spans = [s for s in trace["spans"] if _is_v2(s)]
    pairs, scan = usage.codex_v2_matches(open_spans, transcript, trace.get("codex_scan"), "agent_path", "started_at")
    if scan is not None:
        trace["codex_scan"] = scan
    for span, answer in pairs:
        _end(span, "completed", max(span["started_at"], min(now, answer["at"] or now)))
        span["findings"] = _findings(answer["text"])
        span["finding_details"] = _finding_details(answer["text"])
        span["last_output"] = last_output(answer["text"])


def _end(span, status, now):
    if span.get("status") in ENDED:
        return False
    span["status"] = status
    span["ended_at"] = max(int(now), span.get("started_at") or 0)
    return True


def _apply(trace, provider, op, body, owner, turn, now, transcript):
    spans = trace["spans"]
    if op == "spawn":
        if _find(spans, body["id"]) is not None or len(spans) >= MAX_SPANS:
            return False
        if body["background"] and not any(s.get("background") and s.get("status") == "running" for s in spans):
            trace["scan"] = {"opened_at": now, "tx_path": None, "tx_offset": None, "queue_ids": []}
            if transcript and os.path.isfile(transcript):
                trace["scan"].update(tx_path=transcript, tx_offset=os.path.getsize(transcript))
        spans.append({
            "id": body["id"], "agent": body["agent"], "kind": body["kind"], "owner": owner,
            "agent_id": None, "background": body["background"],
            "turn_at": turn[0], "command": turn[1], "prompt_excerpt": turn[2], "prompt_origin": turn[3],
            "started_at": now, "ended_at": None, "status": "running",
            "model": None, "usage": None, "tool_uses": None, "duration_ms": None, "findings": None, "finding_details": [],
            "last_output": None, "pricing_schema": 1, "usage_segments": [],
        })
        if provider == "codex":
            _mark_rollout(spans[-1], transcript)
        return True
    if op == "wait":
        changed = False
        for ident, status, failed, excerpt in body:
            span = _find(spans, ident)
            if span is not None and _end(span, "failed" if failed else status, now):
                changed = True
                if excerpt:
                    span["last_output"] = excerpt
        return changed
    span = _find(spans, body["id"])
    if span is None:
        return False
    captured_usage = isinstance(span.get("usage"), dict) and bool(span.get("usage_segments"))
    for key in ("agent_id", "agent_path", "model", "duration_ms", "tool_uses", "usage", "findings", "finding_details", "last_output", "usage_segments"):
        if body.get(key) is not None and not (captured_usage and key in ("usage", "usage_segments", "model")):
            span[key] = body[key]
    if op == "ref" and body.get("agent_path"):
        _mark_rollout(span, transcript)  # only when the spawn carried no rollout
    if op == "background":
        span["background"] = True
        return True
    if op == "end":
        # Its usage is read at Stop (`settle`), outside any lock: never on the hook's hot path.
        _end(span, body["status"], now)
    if not captured_usage and span.get("pricing_schema") == 1 and isinstance(span.get("usage"), dict):
        span["usage_segments"] = model_pricing.segments(provider, span.get("model"), span["usage"], span.get("usage_segments"), capture=True)
    return True


def capture(root, payload, now=None):
    """Fold one agent-tool hook payload into its session's trace. Never raises."""
    result = {"recorded": False, "session": None}
    try:
        if not isinstance(payload, dict):
            return result
        found = _event(payload)
        if found is None:
            return result
        provider, op, body = found
        project_id = tasks.bound_id(root)
        session_id = tasks.first_text(payload, "session_id", "sessionID", "sessionId")
        if not project_id or not session_id:
            return result
        top, child = _root_session(root, project_id, session_id)
        parent = tasks.first_text(payload, "parent_id") if provider == "opencode" else ""
        own = trace_path(root, project_id, session_id)
        if not child and parent and parent != session_id and own is not None and not own.exists():
            # opencode names a child session's parent on every call: route it before its agent ends.
            top, child = _root_session(root, project_id, parent)[0], True
            _write_alias(root, project_id, session_id, top)
        path = trace_path(root, project_id, top)
        if path is None:
            return result
        now = int(time.time() if now is None else now)
        owner = tasks.first_text(payload, "agent_id") or (session_id if child else tasks.MAIN_OWNER)
        transcript = tasks.first_text(payload, "transcript_path") or None
        jsonio.ensure_dir(path.parent)
        with _lock(path):
            trace = _load(path)
            if trace is None:
                if path.exists() or op != "spawn":
                    return result
                trace = _new_trace(top, provider, now)
            turn = _turn_of(root, project_id, top, trace["spans"]) if op == "spawn" else (None, None)
            if not _apply(trace, provider, op, body, owner, turn, now, transcript):
                return result
            trace["updated_at"] = now
            if transcript and provider in ("claude", "codex") and not child:
                trace["transcript_path"] = transcript
            jsonio.write_json_atomic(path, trace)
            # A child session's or thread's own spawns belong to this trace (opencode, Codex). Inside
            # the trace lock, so the child's next call finds it; the alias lock is only ever taken
            # inside this one or alone, never around it.
            if provider in ("opencode", "codex") and op in ("end", "ref") and body.get("agent_id"):
                _write_alias(root, project_id, body["agent_id"], top)
        result.update(recorded=True, session=top)
    except (DevteamError, OSError, ValueError, TypeError, KeyError, AttributeError):
        result["recorded"] = False
    return result


def settle(root, payload, now=None):
    """What a finished turn settles in the trace. Never raises.

    Background hand-backs in the transcript end their spans (at the hand-back's time); a
    foreground span still running cannot be, so it is ``interrupted``; ended spans whose usage
    was not readable yet are read again.
    """
    result = {"settled": False}
    try:
        project_id = tasks.bound_id(root)
        session_id = tasks.first_text(payload, "session_id", "sessionID", "sessionId") if isinstance(payload, dict) else ""
        if not project_id or not session_id:
            return result
        top, child = _root_session(root, project_id, session_id)
        path = trace_path(root, project_id, top)
        if child or path is None or not path.is_file():
            return result
        now = int(time.time() if now is None else now)
        transcript = tasks.first_text(payload, "transcript_path") or None
        with _lock(path):
            trace = _load(path)
            if trace is None:
                return result
            before = json.dumps(trace, sort_keys=True)
            provider = trace.get("provider")
            transcript = transcript or trace.get("transcript_path")
            spans = trace["spans"]
            pending = {}
            for span in spans:
                if span.get("background") and span.get("status") == "running":
                    # A hand-back names the spawn's id, or only the runtime agent id (`task-id`).
                    for ident in (span.get("id"), span.get("agent_id")):
                        if ident:
                            pending[ident] = span
            if pending and provider == "claude" and transcript and os.path.isfile(transcript):
                scan = trace.setdefault("scan", {"opened_at": now, "tx_path": None, "tx_offset": None, "queue_ids": []})
                scan["opened_at"] = min(s["started_at"] for s in pending.values())
                for report in tasks.background_reports(scan, transcript):
                    span = pending.get(report["id"])
                    if span is not None and span["status"] == "running":
                        status = "failed" if report["status"] in _HANDBACK_FAILED else "completed"
                        _end(span, status, max(span["started_at"], min(now, report["at"])))
                        if report.get("markers"):
                            span["findings"] = report["markers"][-1]
                        span["finding_details"] = _finding_details(report.get("text"))
                        span["last_output"] = last_output(report.get("text"))
            if provider == "codex":
                _settle_v2(trace, transcript, now)
            for span in spans:
                if span.get("status") == "running" and (
                    now - (span.get("started_at") or now) > RUNNING_MAX_AGE
                    or (not span.get("background")
                        and not (provider == "codex" and (span.get("agent_id") or span.get("agent_path"))))
                ):
                    _end(span, "interrupted", now)
            wanted = [
                dict(s) for s in spans
                if s.get("usage") is None and s.get("status") in ENDED and (s.get("usage_tries") or 0) < USAGE_TRIES
            ][:SETTLE_READS]
            if json.dumps(trace, sort_keys=True) != before:
                trace["updated_at"] = now
                jsonio.write_json_atomic(path, trace)
            session = trace.get("session_id")
        # Usage files can be large: they are read with no lock held, then merged under it again.
        budget = {"left": SETTLE_BYTES}
        reads = {}
        for span in wanted:
            found = _read_usage(span, provider, transcript, session, budget)
            if found is None:
                break
            reads[span["id"]] = found
        if reads:
            with _lock(path):
                trace = _load(path)
                if trace is None:
                    return result
                for span in trace["spans"]:
                    found = reads.get(span.get("id"))
                    if found is None or span.get("usage") is not None:
                        continue
                    span["usage_tries"] = (span.get("usage_tries") or 0) + 1
                    if found.get("agent_id") and not span.get("agent_id"):
                        span["agent_id"] = found["agent_id"]
                    if found.get("usage") is not None:
                        span["usage"] = found["usage"]
                        if found.get("model") and not span.get("model"):
                            span["model"] = found["model"]
                        if span.get("pricing_schema") == 1:
                            span["usage_segments"] = model_pricing.segments(provider, span.get("model"), span["usage"], found.get("usage_segments") or span.get("usage_segments"), capture=True)
                trace["updated_at"] = now
                jsonio.write_json_atomic(path, trace)
        result["settled"] = True
    except (DevteamError, OSError, ValueError, TypeError, KeyError, AttributeError):
        result["settled"] = False
    return result


def _safe(value):
    """A recorded name or id as it may be shown, else ``None``: the file is read back as data."""
    return value if isinstance(value, str) and SAFE_NAME.match(value) else None


def _node(span, now, provider):
    end = span.get("ended_at") or now
    own = usage.total(span.get("usage"))
    cost = model_pricing.cost(span, provider)
    return {
        "id": _safe(span.get("id")), "agent": _safe(span.get("agent")),
        "kind": span.get("kind") if span.get("kind") in ("agent", "review", "builtin") else None,
        "agent_id": _safe(span.get("agent_id")),
        "status": span.get("status") if span.get("status") in ("running",) + ENDED else None,
        "background": bool(span.get("background")),
        "started_at": span.get("started_at"), "ended_at": span.get("ended_at"),
        "duration_s": max(0, int(end) - int(span.get("started_at") or end)),
        "duration_ms": span.get("duration_ms"), "tool_uses": span.get("tool_uses"),
        "model": _safe(span.get("model")), "usage": span.get("usage"), "findings": span.get("findings"),
        "finding_details": _safe_finding_details(span.get("finding_details")),
        # Read back as data: the stored excerpt is re-redacted and re-capped, never trusted.
        "last_output": _excerpt(span.get("last_output")),
        "tokens": own, "subtree_tokens": own, "usage_complete": usage.valid(span.get("usage")) and not any(
            segment.get("incomplete") is True for segment in span.get("usage_segments", []) if isinstance(segment, dict)
        ),
        "cost": cost, "subtree_cost": None, "model_costs": cost["model_costs"], "children": [],
    }


def build(trace, now=None):
    """The session's trace as a tree: ``{session_id, provider, totals, turns}``."""
    now = int(time.time() if now is None else now)
    spans = [s for s in trace.get("spans", []) if isinstance(s, dict)]
    provider = trace.get("provider")
    nodes = {id(s): _node(s, now, provider) for s in spans}
    by_agent = {s["agent_id"]: s for s in spans if s.get("agent_id")}

    def parent_of(span):
        """The span's parent, unless the span sits on a cycle of owners: a cycle member hangs from
        its turn, and whatever hangs below it keeps its place."""
        parent = by_agent.get(span.get("owner"))
        seen = set()
        walk = parent
        while walk is not None and id(walk) not in seen:
            if walk is span:
                return None
            seen.add(id(walk))
            walk = by_agent.get(walk.get("owner"))
        return parent

    roots = []
    for span in spans:
        parent = parent_of(span)
        if parent is not None:
            nodes[id(parent)]["children"].append(nodes[id(span)])
        else:
            roots.append(span)

    def total(node):
        subtotal = usage.safe_sum([node["tokens"]] + [total(c) for c in node["children"]])
        node["subtree_tokens"] = subtotal if subtotal is not None else 0
        node["usage_complete"] = subtotal is not None and node["usage_complete"] and all(c["usage_complete"] for c in node["children"])
        node["subtree_cost"] = model_pricing.combine([node["cost"]] + [c["subtree_cost"] for c in node["children"]])
        return node["subtree_tokens"]

    turns = {}
    for span in roots:
        key = span.get("turn_at")
        turn = turns.setdefault(key, {"turn_at": key, "command": _safe(span.get("command")),
                                     "prompt_excerpt": tasks.clean_line(span.get("prompt_excerpt"), PROMPT_EXCERPT_MAX),
                                     "prompt_origin": span.get("prompt_origin") if span.get("prompt_origin") in ("user", "model", "unknown") else "unknown", "spans": []})
        turn["command"] = turn["command"] or _safe(span.get("command"))
        node = nodes[id(span)]
        total(node)
        turn["spans"].append(node)
    ordered = sorted(turns.values(), key=lambda t: (t["turn_at"] is None, t["turn_at"] or 0))
    for turn in ordered:
        subtotal = usage.safe_sum(n["subtree_tokens"] for n in turn["spans"])
        turn["tokens"] = subtotal if subtotal is not None else 0
        turn["usage_complete"] = subtotal is not None and all(n["usage_complete"] for n in turn["spans"])
        turn["cost"] = model_pricing.combine([n["subtree_cost"] for n in turn["spans"]])
    session_tokens = usage.safe_sum(usage.total(s.get("usage")) for s in spans)
    starts = [s.get("started_at") for s in spans if isinstance(s.get("started_at"), int)]
    ends = [s.get("ended_at") or now for s in spans]
    return {
        "session_id": trace.get("session_id"), "provider": trace.get("provider"),
        "harness_version": trace.get("harness_version"),
        "totals": {
            "spans": len(spans),
            "tokens": session_tokens if session_tokens is not None else 0,
            "duration_s": max(0, max(ends) - min(starts)) if starts else 0,
            "usage_complete": session_tokens is not None and all(usage.valid(s.get("usage")) and not any(
                segment.get("incomplete") is True for segment in s.get("usage_segments", []) if isinstance(segment, dict)
            ) for s in spans),
            "cost": model_pricing.combine([nodes[id(s)]["cost"] for s in spans]),
        },
        "turns": ordered,
    }


def show(root, session_id, now=None):
    """The built trace of ``session_id`` in the project at ``root``, else ``None``."""
    project_id = tasks.bound_id(root)
    if not project_id:
        return None
    session_id = _root_session(root, project_id, session_id)[0]
    path = trace_path(root, project_id, session_id)
    trace = _load(path) if path is not None and path.is_file() else None
    return build(trace, now) if trace is not None else None


#: The public name for reading a trace file (insights.py reads traces through it).
load = _load
safe_name = _safe
read_aliases = _read_aliases
aliases_path = _aliases_path
