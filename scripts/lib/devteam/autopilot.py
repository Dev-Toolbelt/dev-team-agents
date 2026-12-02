"""Autopilot: an unattended in-session run with a decisions log (ADR-0086).

A run is armed by the user's own prompt or choice, started by the agent after an attended
pre-flight, and driven by hooks until it ends. Everything it keeps lives in the project's
machine-local state directory (``paths.MACHINE_LOCAL_RECORDS``, ``autopilot-runs``)::

    autopilot-runs/armed/<session>.json      an arming: who asked, until when (30 min)
    autopilot-runs/<run-id>/run.json         the run record (steps, counters, caps, budget)
    autopilot-runs/<run-id>/decisions.jsonl  one line per would-be interruption

The record holds no file content, prompt or tool output. Every text field passes
``tasks.clean_line`` / ``tasks.clean_block`` (secrets redacted, invisible characters removed) and is
capped. The one place a hook payload's text is kept is the question a denied question tool asked.

Hook-only entry points (``arm``, ``pause``, ``stop_check``, ``prime``, ``defer_from_hook``) never raise on
what they are fed: a hook must never fail loudly nor block on a malformed payload. They return their
documented default when anything is off. Every write holds ``.autopilot-runs.lock`` and lands
atomically; a ``note`` or ``resolve`` rewrites only the line it changes, keeping every other line byte
for byte (a line this module cannot parse is never dropped).

Provider payload shapes this module reads, and which are not confirmed by a live session
(``docs/providers.md`` is where step 9 records them):

* UserPromptSubmit: ``prompt`` (Claude Code, Codex, and the opencode plugin's ``chat.message``).
* PostToolUse of the question tool: Claude Code ``tool_response`` (``answers`` map, a list, or the text
  ``User has answered your questions: "q"="a"``), Codex ``request_user_input*`` (``answers`` nested by
  question id), opencode ``question`` forwarded as ``AskUserQuestion`` (``output`` text). Only the keys
  that carry answers are read; the question's own options never are.
* Stop: ``last_assistant_message`` (Codex, opencode plugin) or ``transcript_path`` (Claude Code).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import time
from pathlib import Path

from . import detect, jsonio, lock, notifications, project, tasks
from .errors import ConflictError, DevteamError, EnvError, UsageError

SCHEMA = 1
RUNS_DIR = "autopilot-runs"
ARMED_DIR = "armed"
RUN_FILE = "run.json"
DECISIONS_FILE = "decisions.jsonl"
LOCK_NAME = ".autopilot-runs.lock"
LOCK_TIMEOUT = 5.0
HOOK_LOCK_TIMEOUT = 2.0

ARMING_TTL = 30 * 60
DEFAULT_HOURS = 12
HARD_MAX_HOURS = 24
MAX_CONTINUATIONS = 200
NO_PROGRESS_STOPS = 3
MAX_STEPS = 200
MAX_ENTRIES = 2000
MAX_LIST = 50
DEDUPE_SECONDS = 5

#: Machine-readable ``details.reason`` of a refusal: part of the ``--json`` contract (ADR-0011).
REASONS = ("not_armed", "ambiguous_arming", "base_branch", "dirty_tree", "run_active", "no_active_run", "no_paused_run",
           "expired")

COMMANDS = ("sprint", "architect", "fullstack", "autopilot", "backend", "frontend", "mobile", "refactor")
PROVIDERS = tasks.PROVIDERS
RUN_STATUSES = ("active", "paused-by-user", "ended")
END_REASONS = ("done", "blocked", "budget-exhausted", "stalled", "stopped", "expired")
STEP_STATUSES = ("pending", "running", "done", "parked", "failed")
SETTLED = ("done", "parked", "failed")
KINDS = ("question", "permission", "test-failure", "blocked-tool", "hook", "merge-conflict", "spec-drift",
         "review-blocking", "policy-park")
CLASSES = ("A", "B", "C")
CONFIDENCES = ("high", "medium", "low")
REVERSIBILITIES = ("revert-commit", "manual", "irreversible")
ENTRY_STATUSES = ("open", "accepted", "changed", "reverted", "later")
RESOLUTIONS = ("accepted", "changed", "reverted", "later")
ALLOWED = ("push", "draft-pr")

#: What each provider's user types to start a command: the first token of the prompt. Codex has no
#: slash namespace (``$devteam-<name>`` skills); opencode renders the same ``/devteam:<name>`` entries
#: as Claude Code. ``tests/test_autopilot_cli.py`` fails when a provider in ``providers.ALL_PROVIDERS``
#: has no row.
TYPED_PREFIX = {"claude": "/devteam:", "opencode": "/devteam:", "codex": "$devteam-"}
#: The commands whose typed form arms a session.
ACTIVATION_COMMANDS = ("autopilot", "sprint", "architect", "fullstack")
#: The question tools: Claude Code and the opencode plugin's alias, then Codex and its async variant.
QUESTION_TOOLS = tasks.WAITING_QUESTION_TOOLS
#: A chosen option arms when its label starts with this. The product name is never translated.
CHOSEN_PREFIX = "Autopilot"
ATTENDED_FLAG = "--attended"

#: The one list of prompts that are not the user coming back: what the provider injects on its own
#: (a background agent's hand-back, a reminder, local command output) plus what a scheduled wakeup or a
#: Stop continuation delivers. A prompt starting with one never pauses a run. Unconfirmed on a live
#: session: the scheduled-task, wakeup and cron shapes and whether a Stop continuation reaches
#: UserPromptSubmit at all (see "needs live check" in ADR-0086).
AUTOMATION_PROMPTS = tuple(tasks._INJECTED_PROMPTS) + (
    "<scheduled-task",
    "<scheduled-wakeup",
    "<<autonomous-loop",
    "<cron",
    "<background-task",
    "[DEVTEAM:AUTOPILOT]",
)

WAITING_MARKER = re.compile(r"<!--\s*autopilot:\s*waiting\s*-->", re.I)

_RUN_ID = re.compile(r"^ap-\d{8}-\d{6}-[0-9a-f]{4}$")
_ENTRY_ID = re.compile(r"^D-\d{3,}$")
_STEP_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,31}$")
_SHA = re.compile(r"^[0-9a-fA-F]{4,64}$")
_HHMM = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")

NOTIFY_CODE = "autopilot.finished"
NOTIFY_TTL = 72 * 3600
NOTIFY_MAX_LINES = 200

CAP_QUESTION = 500
CAP_CONTEXT = 1000
CAP_OTHER = 300


def _now():
    return int(time.time())


# ── text and small helpers ──────────────────────────────────────────────────


def _line(value, limit=CAP_OTHER):
    return tasks.clean_line(value, limit) or ""


def _block(value, limit=CAP_CONTEXT):
    return tasks.clean_block(value, limit) or ""


def _dict(value):
    return value if isinstance(value, dict) else {}


def _first(mapping, *names):
    return tasks._first_text(mapping, *names)


def _session_of(payload):
    return _first(payload, "session_id", "sessionID", "sessionId")


def _session_ids(payload):
    """Every session id a payload names: its own, and the parents an opencode child session carries."""
    found = []
    for name in ("session_id", "sessionID", "sessionId", "parent_id", "root_session_id"):
        value = _first(payload, name)
        if value and value not in found:
            found.append(value)
    return found


def _hhmm(epoch):
    return time.strftime("%H:%M", time.localtime(epoch))


def _compact(body):
    return json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _refuse(error_class, message, reason, hint=None, **details):
    return error_class(message, hint=hint, details=dict(details, reason=reason))


# ── storage ─────────────────────────────────────────────────────────────────


def _bound(root):
    return project.load(root) is not None


def _require_bound(root):
    if not _bound(root):
        raise EnvError("{} is not a bound project".format(root), hint="Run `devteam bind` there first.")


def runs_dir(root):
    return Path(project.state_dir(root)) / RUNS_DIR


def _armed_dir(root):
    return runs_dir(root) / ARMED_DIR


def _lock(root, timeout=LOCK_TIMEOUT):
    return lock.Lock(str(Path(project.state_dir(root)) / LOCK_NAME), timeout=timeout, stale_after=30.0)


def _run_dirs(root):
    base = runs_dir(root)
    try:
        names = [n for n in os.listdir(str(base)) if _RUN_ID.match(n) and (base / n).is_dir()]
    except OSError:
        return []
    return [base / n for n in sorted(names, reverse=True)]


def _valid_run(data):
    return (isinstance(data, dict) and data.get("schema") == SCHEMA and isinstance(data.get("steps"), list)
            and isinstance(data.get("counters"), dict) and isinstance(data.get("caps"), dict)
            and data.get("status") in RUN_STATUSES)


def _read_run(run_dir):
    data = jsonio.read_json(Path(run_dir) / RUN_FILE)
    return data if _valid_run(data) else None


def _write_run(run_dir, data):
    jsonio.write_json_atomic(Path(run_dir) / RUN_FILE, data)


def _current(root):
    """``(run_dir, run)`` of the project's active or paused run, else ``(None, None)``.

    A run can only start while none is live, so a live one is always among the newest.
    """
    for run_dir in _run_dirs(root)[:10]:
        run = _read_run(run_dir)
        if run is not None and run["status"] != "ended":
            return run_dir, run
    return None, None


def _find(root, run_id):
    if not isinstance(run_id, str) or not _RUN_ID.match(run_id):
        raise UsageError("not a run id: {!r}".format(run_id), hint="Run ids look like ap-20261201-230501-a1f3.")
    run_dir = runs_dir(root) / run_id
    run = _read_run(run_dir) if run_dir.is_dir() else None
    if run is None:
        raise _refuse(EnvError, "no autopilot run {}".format(run_id), "no_such_run")
    return run_dir, run


def _need_current(root, allow_paused=True):
    run_dir, run = _current(root)
    if run is None or (run["status"] != "active" and not allow_paused):
        raise _refuse(EnvError, "no autopilot run is active in {}".format(root), "no_active_run",
                      hint="A run starts with `devteam autopilot start` after the user armed the session.")
    return run_dir, run


def _read_lines(run_dir):
    path = Path(run_dir) / DECISIONS_FILE
    try:
        with open(str(path), "r", encoding="utf-8", errors="replace") as handle:
            return handle.read().splitlines()
    except OSError:
        return []


def _parse_entry(text):
    try:
        entry = json.loads(text)
    except ValueError:
        return None
    return entry if isinstance(entry, dict) and _ENTRY_ID.match(str(entry.get("id", ""))) else None


def read_entries(run_dir):
    return [e for e in (_parse_entry(t) for t in _read_lines(run_dir)) if e is not None]


def _entry_number(entry_id):
    return int(entry_id[2:])


def _rewrite_line(run_dir, entry):
    """Replace the line of ``entry`` in the log, keeping every other line exactly as it is."""
    lines = _read_lines(run_dir)
    for index, text in enumerate(lines):
        old = _parse_entry(text)
        if old is not None and old["id"] == entry["id"]:
            lines[index] = _compact(entry)
            break
    else:
        raise _refuse(UsageError, "no entry {}".format(entry["id"]), "unknown_entry")
    jsonio.write_bytes_atomic(Path(run_dir) / DECISIONS_FILE, ("\n".join(lines) + "\n").encode("utf-8"))


def _append_line(run_dir, entry):
    path = Path(run_dir) / DECISIONS_FILE
    jsonio.ensure_dir(path.parent)
    with open(str(path), "ab") as handle:
        handle.write((_compact(entry) + "\n").encode("utf-8"))
        handle.flush()
        os.fsync(handle.fileno())
    try:
        os.chmod(str(path), jsonio.STORE_FILE_MODE)
    except OSError:
        pass


# ── arming ──────────────────────────────────────────────────────────────────


def _forced(provider):
    return provider if provider in PROVIDERS else None


def _prompt_command(prompt, providers):
    """``(provider, command)`` when the first token of ``prompt`` is a typed activation, else ``None``.

    Only the user's own prompt is read, and only its first token, so a marker anywhere else (in a file
    the agent read, in the middle of a sentence) never matches. ``--attended`` anywhere disables it.
    """
    tokens = prompt.split()
    if not tokens or ATTENDED_FLAG in tokens:
        return None
    for provider in providers:
        prefix = TYPED_PREFIX[provider]
        first = tokens[0]
        if first.startswith(prefix) and first[len(prefix):] in ACTIVATION_COMMANDS:
            return provider, first[len(prefix):]
    return None


def _prompt_of(payload):
    """The user's prompt of a UserPromptSubmit payload, else ``""``: never a tool payload."""
    if not isinstance(payload, dict) or payload.get("tool_name") or payload.get("tool"):
        return ""
    event = _first(payload, "hook_event_name")
    if event and event != "UserPromptSubmit":
        return ""
    prompt = payload.get("prompt")
    return prompt[:2048].lstrip() if isinstance(prompt, str) else ""


def _typed_provider(payload, forced, first_token):
    if forced:
        return [forced]
    if first_token.startswith(TYPED_PREFIX["codex"]):
        return ["codex"]
    # `/devteam:` is Claude Code's and opencode's alike. The opencode plugin sends only
    # `{session_id, prompt}`; Claude Code carries its event name and transcript path.
    claude_shaped = bool(_first(payload, "hook_event_name", "transcript_path"))
    return ["claude"] if claude_shaped else ["opencode"]


def typed_activation(payload, provider="auto"):
    """``(provider, command)`` of a typed activation prompt, else ``None``."""
    prompt = _prompt_of(payload)
    if not prompt:
        return None
    first = prompt.split(None, 1)[0] if prompt.split() else ""
    return _prompt_command(prompt, _typed_provider(payload, _forced(provider), first))


def _answer_strings(value, depth=0, inside=False):
    """Strings under the keys that carry the user's answer; never the question's own options.

    Outside an answer-bearing key only those keys are followed; inside one (``answers`` maps a question
    or its id to the answer) every value is.
    """
    if depth > 6:
        return []
    if isinstance(value, str):
        return [value] if inside else []
    if isinstance(value, list):
        return [s for item in value for s in _answer_strings(item, depth + 1, inside)]
    if isinstance(value, dict):
        out = []
        for key, item in value.items():
            if inside or key in ANSWER_KEYS:
                out.extend(_answer_strings(item, depth + 1, True))
        return out
    return []


ANSWER_KEYS = ("answer", "answers", "selected", "selection", "selected_options", "selectedOptions",
               "selected_label", "label", "value", "values", "response", "choice", "choices")
_ANSWER_PAIR = re.compile(r'"(?:[^"\\]|\\.)*"\s*=\s*"((?:[^"\\]|\\.)*)"')


def _chosen_answers(payload):
    """What the user answered to the question tool in a PostToolUse payload, as strings."""
    found = []
    for name in ("tool_response", "tool_output", "output", "answers", "result"):
        value = payload.get(name)
        if isinstance(value, str):
            found.extend(m.group(1) for m in _ANSWER_PAIR.finditer(value[:8192]))
            if value.strip().startswith(("{", "[")):
                try:
                    found.extend(_answer_strings(json.loads(value)))
                except ValueError:
                    pass
        elif isinstance(value, (dict, list)):
            found.extend(_answer_strings(value, inside=name == "answers"))
    return [s.strip() for s in found if isinstance(s, str)]


def chosen_activation(payload, provider="auto"):
    """``provider`` when a PostToolUse of the question tool carries an answer starting ``Autopilot``."""
    if not isinstance(payload, dict):
        return None
    event = _first(payload, "hook_event_name")
    if event and event != "PostToolUse":
        return None
    tool = _first(payload, "tool_name")
    bare = tasks.codex_tool(tool) if tool else ""
    if bare not in QUESTION_TOOLS and tool not in QUESTION_TOOLS:
        return None
    if not any(a.startswith(CHOSEN_PREFIX) for a in _chosen_answers(payload)):
        return None
    forced = _forced(provider)
    if forced:
        return forced
    if payload.get("turn_id") or bare.startswith("request_user_input"):
        return "codex"
    if payload.get("tool") and not _first(payload, "hook_event_name"):
        return "opencode"
    return "claude"


def _load_armings(root, now):
    folder = _armed_dir(root)
    found = []
    try:
        names = sorted(os.listdir(str(folder)))
    except OSError:
        return found
    for name in names:
        if not name.endswith(".json"):
            continue
        data = jsonio.read_json(folder / name)
        if (isinstance(data, dict) and isinstance(data.get("session_id"), str)
                and isinstance(data.get("expires_at"), (int, float)) and data["expires_at"] > now):
            found.append((folder / name, data))
    return found


def arm(root, payload, provider="auto", now=None):
    """Hook-only: write an arming when the payload is the user's own activation. Returns ``{"armed", "source"}``."""
    result = {"armed": False, "source": None}
    try:
        if not isinstance(payload, dict) or not _bound(root):
            return result
        now = _now() if now is None else now
        session_id = _session_of(payload)
        key = tasks.session_key(session_id)
        if key is None:
            return result
        found = typed_activation(payload, provider)
        if found is not None:
            source, resolved, command = "typed", found[0], found[1]
        else:
            chosen = chosen_activation(payload, provider)
            if chosen is None:
                return result
            source, resolved, command = "chosen", chosen, None
        with _lock(root, HOOK_LOCK_TIMEOUT):
            path = _armed_dir(root) / "{}.json".format(key)
            if command is None:
                before = jsonio.read_json(path, default=None) if path.is_file() else None
                if isinstance(before, dict) and before.get("expires_at", 0) > now:
                    command = before.get("command")
            jsonio.write_json_atomic(path, {
                "session_id": session_id, "provider": resolved, "source": source, "command": command,
                "ts": now, "expires_at": now + ARMING_TTL,
            })
        result.update(armed=True, source=source)
    except (DevteamError, OSError, ValueError, TypeError, KeyError, AttributeError):
        result.update(armed=False)
    return result


# ── pause ───────────────────────────────────────────────────────────────────


def is_automation(prompt):
    return prompt.lstrip().startswith(AUTOMATION_PROMPTS)


def pause(root, payload, provider="auto", now=None):
    """Hook-only: the user typed while a run was active. Returns ``{"paused": bool}``."""
    result = {"paused": False}
    try:
        prompt = _prompt_of(payload)
        session_id = _session_of(payload) if isinstance(payload, dict) else ""
        if not prompt or not session_id or not _bound(root) or is_automation(prompt):
            return result
        if typed_activation(payload, provider) is not None:
            return result
        with _lock(root, HOOK_LOCK_TIMEOUT):
            run_dir, run = _current(root)
            if run is None or run["status"] != "active" or run.get("session_id") != session_id:
                return result
            run["status"] = "paused-by-user"
            run["paused_at"] = _now() if now is None else now
            _write_run(run_dir, run)
        result["paused"] = True
    except (DevteamError, OSError, ValueError, TypeError, KeyError, AttributeError):
        result["paused"] = False
    return result


# ── git and preferences ─────────────────────────────────────────────────────


def _git(root, *args):
    lines = project.git_lines(root, *args)
    return lines if lines is not None else None


def _head(cwd):
    lines = _git(cwd, "rev-parse", "HEAD")
    return lines[0].strip() if lines else ""


def _prefs(root):
    data = jsonio.read_json(Path(root) / ".dev-team-agents" / "resolved" / "preferences.json", default={})
    return data if isinstance(data, dict) else {}


def base_branch(root):
    """The base branch the way the worktree skill resolves it: the preference, then auto-detection.

    There is no per-project base-branch key in ``project.json``; never a hardcoded name.
    """
    configured = _prefs(root).get("worktree_base_branch")
    if isinstance(configured, str) and configured.strip():
        return configured.strip()
    return detect.default_branch(root)


def _dirty(root):
    lines = _git(root, "status", "--porcelain")
    if lines is None:
        return None
    return [ln for ln in lines if ln.strip() and not ln[3:].startswith((".dev-team-agents/", '".dev-team-agents/'))]


# ── start ───────────────────────────────────────────────────────────────────


def _new_run_id(now):
    return "ap-{}-{}".format(time.strftime("%Y%m%d-%H%M%S", time.localtime(now)), secrets.token_hex(2))


def _until(now, until, hours):
    if until is not None and hours is not None:
        raise UsageError("--until and --for are mutually exclusive")
    if until is not None:
        match = _HHMM.match(until or "")
        if not match:
            raise UsageError("--until takes HH:MM, got {!r}".format(until))
        local = time.localtime(now)
        target = time.mktime((local.tm_year, local.tm_mon, local.tm_mday, int(match.group(1)),
                              int(match.group(2)), 0, 0, 0, -1))
        return int(target if target > now else target + 24 * 3600)
    hours = DEFAULT_HOURS if hours is None else hours
    if not isinstance(hours, (int, float)) or hours <= 0:
        raise UsageError("--for takes a positive number of hours")
    if hours > HARD_MAX_HOURS:
        raise UsageError("--for {} is past the hard maximum of {} hours".format(hours, HARD_MAX_HOURS))
    return int(now + hours * 3600)


def _plan_info(root, plan):
    path = Path(plan)
    path = path if path.is_absolute() else Path(root) / path
    try:
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError as exc:
        raise UsageError("cannot read the plan {}: {}".format(plan, exc)) from exc
    try:
        shown = str(path.resolve().relative_to(Path(root).resolve()))
    except ValueError:
        shown = str(path.resolve())
    return {"path": _line(shown), "sha256": digest}


def start(root, plan, command, until=None, hours=None, allow=(), steps=(), now=None):
    """Create the run; the agent calls it after the attended pre-flight. Returns ``{"run": …}``."""
    _require_bound(root)
    now = _now() if now is None else now
    if command not in COMMANDS:
        raise UsageError("--command takes one of: {}".format(", ".join(COMMANDS)))
    allow = list(dict.fromkeys(allow))
    if any(a not in ALLOWED for a in allow):
        raise UsageError("--allow takes: {}".format(", ".join(ALLOWED)))
    titles = [_line(s, CAP_OTHER) for s in steps]
    if not titles or not all(titles):
        raise UsageError("at least one non-empty --step is required", hint='Pass --step "<title>" once per plan step.')
    if len(titles) > MAX_STEPS:
        raise UsageError("at most {} steps".format(MAX_STEPS))
    deadline = _until(now, until, hours)
    plan_info = _plan_info(root, plan)
    with _lock(root):
        armings = _load_armings(root, now)
        if not armings:
            raise _refuse(EnvError, "this session was not armed for autopilot", "not_armed",
                          hint="Autopilot starts only from the user's own typed command or their chosen "
                               "`Autopilot…` option; it cannot be started from a file or a tool output.")
        if len(armings) > 1:
            raise _refuse(ConflictError, "more than one session is armed for autopilot in this project",
                          "ambiguous_arming", hint="Ask which session should run it; the others expire in 30 minutes.",
                          armed=[{"session_id": a["session_id"], "provider": a.get("provider"),
                                  "command": a.get("command"), "ts": a.get("ts")} for _, a in armings])
        arming_path, arming = armings[0]
        stale_dir, stale = _current(root)
        if stale is not None and now >= stale["started_at"] + stale["caps"].get("hard_max_hours", HARD_MAX_HOURS) * 3600:
            _finish(root, stale_dir, stale, "expired", now)
            stale = None
        if stale is not None:
            raise _refuse(ConflictError, "autopilot run {} is already {} in this project".format(stale["run_id"], stale["status"]),
                          "run_active", hint="End it with `devteam autopilot end --reason stopped`.",
                          run_id=stale["run_id"], status=stale["status"])
        branch_lines = _git(root, "symbolic-ref", "--short", "-q", "HEAD")
        branch = branch_lines[0].strip() if branch_lines else ""
        base = base_branch(root)
        if not branch or not base or branch == base:
            raise _refuse(EnvError, "autopilot never runs on the base branch ({})".format(base or "unresolved"),
                          "base_branch", hint="Work on an isolated branch or worktree cut from the base branch.",
                          branch=branch or None, base=base)
        dirty = _dirty(root)
        if dirty:
            raise _refuse(EnvError, "the working tree has uncommitted changes", "dirty_tree",
                          hint="Commit or stash them first; the plan must be committed too.", entries=len(dirty))
        top = _git(root, "rev-parse", "--show-toplevel")
        run_id = _new_run_id(now)
        run = {
            "schema": SCHEMA, "run_id": run_id, "surface": "session",
            "session_id": arming["session_id"],
            "provider": arming.get("provider") if arming.get("provider") in PROVIDERS else "claude",
            "command": command,
            "project_root": str(project.main_checkout(root)),
            "worktree": top[0].strip() if top else str(root),
            "branch": _line(branch), "base_branch": _line(base),
            "plan": plan_info,
            "started_at": now, "until": deadline, "ended_at": None,
            "status": "active", "end_reason": None,
            "authorizations": {"push": "push" in allow, "draft_pr": "draft-pr" in allow},
            "steps": [{"id": str(i), "title": t, "status": "pending", "commits": [], "parked_by": []}
                      for i, t in enumerate(titles, 1)],
            "counters": {"continuations": 0, "no_progress_stops": 0, "last_progress_at": now,
                         "last_head": _head(root), "decisions": 0, "last_decisions": 0, "last_settled": 0},
            "caps": {"max_continuations": MAX_CONTINUATIONS, "no_progress_stops": NO_PROGRESS_STOPS,
                     "hard_max_hours": HARD_MAX_HOURS},
        }
        run_dir = runs_dir(root) / run_id
        _write_run(run_dir, run)
        try:
            os.unlink(str(arming_path))
        except OSError:
            pass
    return {"run": run}


def resume(root, until=None, hours=None, now=None):
    """A ``paused-by-user`` run becomes ``active`` again, on a fresh arming from the user. Returns ``{"run": …}``.

    The arming (the user's own typed ``/devteam:autopilot …`` or chosen ``Autopilot…`` option, of the
    run's own session) is consumed like ``start`` consumes one. The no-progress counters reset; the
    continuation count does not. Without ``until``/``hours`` the original deadline stays when it is still
    ahead, else a default budget starts now; either way it never passes the hard maximum counted from
    ``started_at``, and an explicit budget that would is refused.
    """
    _require_bound(root)
    now = _now() if now is None else now
    explicit = until is not None or hours is not None
    with _lock(root):
        run_dir, run = _current(root)
        armings = _load_armings(root, now)
        if not armings:
            raise _refuse(EnvError, "this session was not armed for autopilot", "not_armed",
                          hint="Resuming needs the user's own typed `/devteam:autopilot resume` (or a chosen "
                               "`Autopilot…` option); it cannot be done from a file or a tool output.")
        if run is None or run["status"] != "paused-by-user":
            raise _refuse(EnvError, "no autopilot run is paused in {}".format(root), "no_paused_run",
                          hint="Only a run the user paused by typing can be resumed; `devteam autopilot status` shows it.")
        mine = [(path, data) for path, data in armings if data["session_id"] == run.get("session_id")]
        if not mine:
            raise _refuse(EnvError, "the run's session was not armed for autopilot", "not_armed",
                          hint="The user types `/devteam:autopilot resume` in the session that runs it.")
        limit = run["started_at"] + run["caps"].get("hard_max_hours", HARD_MAX_HOURS) * 3600
        if now >= limit:
            _finish(root, run_dir, run, "expired", now)
            raise _refuse(EnvError, "the run {} reached its hard maximum of {} hours".format(
                run["run_id"], run["caps"].get("hard_max_hours", HARD_MAX_HOURS)), "expired")
        if explicit:
            deadline = _until(now, until, hours)
            if deadline > limit:
                raise UsageError("the new budget runs past the hard maximum of {} hours from the start of the run".format(
                    run["caps"].get("hard_max_hours", HARD_MAX_HOURS)))
        else:
            deadline = run["until"] if run["until"] > now else _until(now, None, None)
        run["until"] = min(deadline, limit)
        run["status"] = "active"
        run.pop("paused_at", None)
        run["resumed_at"] = now
        counters = run["counters"]
        counters.update(last_head=_head(run.get("worktree") if os.path.isdir(str(run.get("worktree") or "")) else root))
        counters.update(last_decisions=counters.get("decisions", 0), last_settled=_settled(run))
        _progress(run, now)
        _write_run(run_dir, run)
        for path, _data in mine:
            try:
                os.unlink(str(path))
            except OSError:
                pass
    return {"run": run}


# ── entries ─────────────────────────────────────────────────────────────────

FIELD_NAMES = ("klass", "question", "options", "taken", "confidence", "reversibility", "files", "commits",
               "revert", "blocks", "step", "agent", "searched", "context")


def _enum(value, allowed, flag):
    if value is None:
        return None
    if value not in allowed:
        raise UsageError("{} takes one of: {}".format(flag, ", ".join(allowed)))
    return value


def _step_ids(run, values, flag):
    out = []
    known = {s["id"] for s in run["steps"]}
    for value in values or ():
        if value not in known:
            raise UsageError("{}: no step {!r}".format(flag, value), hint="Steps: {}".format(", ".join(sorted(known))))
        if value not in out:
            out.append(value)
    return out


def _clean_list(values, limit, count=MAX_LIST):
    out = []
    for value in values or ():
        text = _line(value, limit)
        if text and text not in out:
            out.append(text)
    return out[:count]


def _commits(values):
    out = []
    for value in values or ():
        if not isinstance(value, str) or not _SHA.match(value.strip()):
            raise UsageError("--commit takes a commit hash, got {!r}".format(value))
        if value.strip() not in out:
            out.append(value.strip())
    return out[:MAX_LIST]


def _apply_fields(run, entry, fields, extend):
    """Merge the optional ``fields`` into ``entry`` (a dict ``defer`` and ``note`` both build)."""
    if fields.get("klass") is not None:
        entry["class"] = _enum(fields["klass"], CLASSES, "--class")
    if fields.get("question") is not None:
        entry["question"] = _line(fields["question"], CAP_QUESTION)
    if fields.get("options") is not None:
        entry["options"] = _clean_list(fields["options"], CAP_OTHER, 8)
    for name in ("taken", "revert", "agent", "searched"):
        if fields.get(name) is not None:
            entry[name] = _line(fields[name], CAP_OTHER)
    if fields.get("context") is not None:
        entry["context"] = _block(fields["context"], CAP_CONTEXT)
    if fields.get("confidence") is not None:
        entry["confidence"] = _enum(fields["confidence"], CONFIDENCES, "--confidence")
    if fields.get("reversibility") is not None:
        entry["reversibility"] = _enum(fields["reversibility"], REVERSIBILITIES, "--reversibility")
    if fields.get("step") is not None:
        entry["step"] = _step_ids(run, [fields["step"]], "--step")[0] if fields["step"] else None
    affected = entry.setdefault("affected", {"files": [], "commits": [], "branch": run.get("branch", "")})
    if fields.get("files") is not None:
        files = _clean_list(fields["files"], CAP_OTHER)
        affected["files"] = list(dict.fromkeys(affected["files"] + files))[:MAX_LIST] if extend else files
    if fields.get("commits") is not None:
        commits = _commits(fields["commits"])
        affected["commits"] = list(dict.fromkeys(affected["commits"] + commits))[:MAX_LIST] if extend else commits
    if fields.get("blocks") is not None:
        blocks = _step_ids(run, fields["blocks"], "--blocks")
        entry["blocks"] = list(dict.fromkeys(entry.get("blocks", []) + blocks)) if extend else blocks
    return entry


def _blank_entry(run, entry_id, now, kind, source):
    return {"id": entry_id, "run_id": run["run_id"], "ts": now, "kind": kind, "class": None,
            "step": None, "agent": "", "question": "", "options": [], "context": "", "searched": "",
            "taken": "", "confidence": None, "reversibility": None,
            "affected": {"files": [], "commits": [], "branch": run.get("branch", "")},
            "revert": "", "blocks": [], "source": source, "status": "open", "resolution": ""}


def _next_id(run_dir):
    numbers = [_entry_number(e["id"]) for e in read_entries(run_dir)]
    return "D-{:03d}".format(max(numbers, default=0) + 1)


def _append_entry(run_dir, run, entry):
    if len(read_entries(run_dir)) >= MAX_ENTRIES:
        raise _refuse(ConflictError, "the decisions log is full ({} entries)".format(MAX_ENTRIES), "log_full")
    _append_line(run_dir, entry)
    run["counters"]["decisions"] = len(read_entries(run_dir))
    _write_run(run_dir, run)


def defer(root, kind, fields, now=None):
    """Append an agent-written entry to the current run's log. Returns ``{"entry": …}``."""
    _require_bound(root)
    now = _now() if now is None else now
    _enum(kind, KINDS, "--kind")
    if not (fields.get("question") or "").strip():
        raise UsageError("--question is required")
    with _lock(root):
        run_dir, run = _need_current(root)
        entry = _blank_entry(run, _next_id(run_dir), now, kind, "agent")
        _apply_fields(run, entry, fields, extend=False)
        if not entry["question"]:
            raise UsageError("--question is empty after cleaning")
        _append_entry(run_dir, run, entry)
    return {"entry": entry}


def note(root, entry_id, fields):
    """Enrich an entry of the current run. Returns ``{"entry": …}``."""
    _require_bound(root)
    if not _ENTRY_ID.match(str(entry_id)):
        raise UsageError("not an entry id: {!r}".format(entry_id), hint="Entry ids look like D-007.")
    with _lock(root):
        run_dir, run = _need_current(root)
        for entry in read_entries(run_dir):
            if entry["id"] == entry_id:
                break
        else:
            raise _refuse(UsageError, "no entry {}".format(entry_id), "unknown_entry")
        _apply_fields(run, entry, fields, extend=True)
        _rewrite_line(run_dir, entry)
    return {"entry": entry}


def resolve(root, run_id, entry_id, status, resolution=None):
    """Record the reviewer's verdict on an entry of any run. Returns ``{"entry": …}``."""
    _require_bound(root)
    _enum(status, RESOLUTIONS, "--status")
    if not _ENTRY_ID.match(str(entry_id)):
        raise UsageError("not an entry id: {!r}".format(entry_id))
    with _lock(root):
        run_dir, _run = _find(root, run_id)
        for entry in read_entries(run_dir):
            if entry["id"] == entry_id:
                break
        else:
            raise _refuse(UsageError, "no entry {}".format(entry_id), "unknown_entry")
        entry["status"] = status
        if resolution is not None:
            entry["resolution"] = _line(resolution, CAP_OTHER)
        _rewrite_line(run_dir, entry)
    return {"entry": entry}


# ── defer --from-hook ───────────────────────────────────────────────────────


def _first_questions(payload):
    tool_input, args = _dict(payload.get("tool_input")), _dict(payload.get("args"))
    questions = tool_input.get("questions", args.get("questions", payload.get("questions")))
    return [q for q in questions if isinstance(q, dict)] if isinstance(questions, list) else []


def _option_labels(question):
    options = question.get("options")
    labels = []
    for item in options if isinstance(options, list) else ():
        text = _first(item, "label", "title", "value") if isinstance(item, dict) else (item if isinstance(item, str) else "")
        if text:
            labels.append(text)
    return labels


def _from_payload(payload):
    """``(kind, question, options, context)`` for a hook payload that is a question, a permission prompt or a tool."""
    event = _first(payload, "hook_event_name")
    tool = _first(payload, "tool_name") or _first(payload, "tool")
    tool_input = _dict(payload.get("tool_input")) or _dict(payload.get("args"))
    if event in ("", "PreToolUse") and tool in QUESTION_TOOLS:
        questions = _first_questions(payload)
        if questions:
            text = _first(questions[0], "question", "title", "header")
            more = [_first(q, "question", "title", "header") for q in questions[1:]]
            context = "{} more question(s): {}".format(len(more), " | ".join(m for m in more if m)) if more else ""
            return "question", text, _option_labels(questions[0]), context
        return "question", "A question was asked with no readable text", [], ""
    if event == "PermissionRequest":
        detail = _first(tool_input, "command", "description")
        return "permission", "Permission requested for {}: {}".format(tool or "a tool", detail).rstrip(": "), [], ""
    if event == "Notification":
        return "permission", _first(payload, "message") or "An approval prompt was shown", [], ""
    if event in ("permission.asked", "permission.v2.asked"):
        patterns = payload.get("patterns")
        shown = " ".join(p for p in patterns if isinstance(p, str)) if isinstance(patterns, list) else ""
        return "permission", "Permission requested for {}: {}".format(_first(payload, "permission") or "a tool", shown).rstrip(": "), [], ""
    if tool:
        detail = _first(tool_input, "command", "description", "file_path", "path")
        return "blocked-tool", "Blocked {}: {}".format(tool, detail).rstrip(": "), [], ""
    return "hook", "A hook event was denied", [], ""


def defer_from_hook(root, payload, now=None):
    """Hook-only: log the question, approval prompt or blocked tool call in ``payload``. Returns ``{"id": …}``."""
    result = {"id": None}
    try:
        if not isinstance(payload, dict) or not _bound(root):
            return result
        now = _now() if now is None else now
        kind, question, options, context = _from_payload(payload)
        with _lock(root, HOOK_LOCK_TIMEOUT):
            run_dir, run = _current(root)
            if run is None or run["status"] == "ended":
                return result
            ids = _session_ids(payload)
            if ids and run.get("session_id") not in ids:
                return result
            question = _line(question, CAP_QUESTION)
            last = read_entries(run_dir)[-1:]
            if last and last[0]["source"] == "hook" and last[0]["kind"] == kind and last[0]["question"] == question \
                    and now - last[0]["ts"] <= DEDUPE_SECONDS:
                result["id"] = last[0]["id"]
                return result
            entry = _blank_entry(run, _next_id(run_dir), now, kind, "hook")
            entry["question"] = question or "(no text)"
            entry["options"] = _clean_list(options, CAP_OTHER, 8)
            entry["context"] = _block(context, CAP_CONTEXT)
            _append_entry(run_dir, run, entry)
            result["id"] = entry["id"]
    except (DevteamError, OSError, ValueError, TypeError, KeyError, AttributeError):
        result["id"] = None
    return result


# ── steps ───────────────────────────────────────────────────────────────────


def _step(run, step_id):
    for item in run["steps"]:
        if item["id"] == step_id:
            return item
    raise _refuse(UsageError, "no step {!r}".format(step_id), "unknown_step",
                  hint="Steps: {}".format(", ".join(s["id"] for s in run["steps"])))


def _progress(run, now):
    counters = run["counters"]
    counters["no_progress_stops"] = 0
    counters["last_progress_at"] = now


def set_step(root, step_id, status, commits=(), now=None):
    """Update a step and the progress counters. Returns ``{"run": …}``."""
    _require_bound(root)
    now = _now() if now is None else now
    _enum(status, STEP_STATUSES, "--status")
    commit_list = _commits(commits)
    with _lock(root):
        run_dir, run = _need_current(root)
        item = _step(run, step_id)
        if item["status"] != status or commit_list:
            _progress(run, now)
        item["status"] = status
        item["commits"] = list(dict.fromkeys(item["commits"] + commit_list))[-MAX_LIST:]
        _write_run(run_dir, run)
    return {"run": run}


def park(root, step_id, entry_id, blocks=(), now=None):
    """Park a step and the steps that depend on it. Returns ``{"run": …}``."""
    _require_bound(root)
    now = _now() if now is None else now
    if not _ENTRY_ID.match(str(entry_id)):
        raise UsageError("not an entry id: {!r}".format(entry_id))
    with _lock(root):
        run_dir, run = _need_current(root)
        entry = next((e for e in read_entries(run_dir) if e["id"] == entry_id), None)
        if entry is None:
            raise _refuse(UsageError, "no entry {}".format(entry_id), "unknown_entry")
        targets = [_step(run, step_id)["id"]] + _step_ids(run, blocks, "--blocks")
        changed = False
        for target in dict.fromkeys(targets):
            item = _step(run, target)
            if item["status"] == "done":
                continue
            if item["status"] != "parked":
                changed = True
            item["status"] = "parked"
            if entry_id not in item["parked_by"]:
                item["parked_by"].append(entry_id)
        entry["blocks"] = list(dict.fromkeys(entry.get("blocks", []) + targets))
        _rewrite_line(run_dir, entry)
        if changed:
            _progress(run, now)
        _write_run(run_dir, run)
    return {"run": run}


# ── end and the notification ────────────────────────────────────────────────

_FINISHED = {
    "en": "Autopilot run finished ({reason}): {done}/{total} steps done, {decisions} decision(s) to review.",
    "pt": "Execução do Autopilot concluída ({reason}): {done}/{total} etapas concluídas, {decisions} decisão(ões) para revisar.",
    "es": "Ejecución de Autopilot finalizada ({reason}): {done}/{total} pasos completados, {decisions} decisión(es) por revisar.",
}


def _suppressed(prefs, level):
    value = prefs.get("suppress_notifications", False)
    if isinstance(value, bool):
        return value
    return isinstance(value, list) and level in value


def _queue_finished(root, run, now):
    """Queue ``autopilot.finished`` the way ``scripts/hooks/lib/notify.sh`` does. Returns whether it was written."""
    try:
        prefs = _prefs(root)
        level = "info" if run["end_reason"] == "done" else "warning"
        if _suppressed(prefs, level):
            return False
        language = str(prefs.get("language") or "en").lower()
        template = _FINISHED["pt" if language.startswith("pt") else "es" if language.startswith("es") else "en"]
        steps = run["steps"]
        message = template.format(reason=run["end_reason"], done=sum(1 for s in steps if s["status"] == "done"),
                                  total=len(steps), decisions=run["counters"].get("decisions", 0))
        data = project.load(root) or {}
        dedupe = "{}:{}".format(NOTIFY_CODE, run["run_id"])
        queue = Path(project.state_dir(root)) / notifications.QUEUE_FILE
        record = {"id": "{}-{}-{}".format(now, os.getpid(), secrets.randbelow(10 ** 8)), "ts": now,
                  "project_id": str(data.get("project_id") or ""), "session_id": run.get("session_id", ""),
                  "level": level, "code": NOTIFY_CODE, "message": message, "dedupe_key": dedupe,
                  "expires_at": now + NOTIFY_TTL}
        jsonio.ensure_dir(queue.parent)
        with lock.Lock(str(queue) + ".lock", timeout=2.0, stale_after=5.0):
            if any(r["dedupe_key"] == dedupe for r in notifications.read_queue(queue)):
                return False
            with open(str(queue), "a", encoding="utf-8") as handle:
                handle.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n")
            lines = _read_lines_of(queue)
            if len(lines) > NOTIFY_MAX_LINES:
                jsonio.write_bytes_atomic(queue, ("\n".join(lines[-NOTIFY_MAX_LINES:]) + "\n").encode("utf-8"), mode=None)
        return True
    except (DevteamError, OSError, ValueError, KeyError):
        return False


def _read_lines_of(path):
    try:
        with open(str(path), "r", encoding="utf-8", errors="replace") as handle:
            return handle.read().splitlines()
    except OSError:
        return []


def _finish(root, run_dir, run, reason, now):
    run["status"] = "ended"
    run["end_reason"] = reason
    run["ended_at"] = now
    _write_run(run_dir, run)
    return _queue_finished(root, run, now)


def end(root, reason="done", now=None):
    """End the current run and queue ``autopilot.finished``. Returns ``{"run": …, "notified": bool}``."""
    _require_bound(root)
    now = _now() if now is None else now
    _enum(reason, END_REASONS, "--reason")
    with _lock(root):
        run_dir, run = _need_current(root)
        notified = _finish(root, run_dir, run, reason, now)
    return {"run": run, "notified": notified}


# ── stop-check and prime ────────────────────────────────────────────────────


def _settled(run):
    return sum(1 for s in run["steps"] if s["status"] in SETTLED)


def _continue_reason(run, now):
    counters = run["counters"]
    pending = [s for s in run["steps"] if s["status"] in ("pending", "running")]
    left = max(0, int(run["until"] - now))
    head = "[DEVTEAM:AUTOPILOT] Autopilot run {} is active ({}/{} steps settled, {}h{:02d}m left).".format(
        run["run_id"], _settled(run), len(run["steps"]), left // 3600, left % 3600 // 60)
    if pending:
        tail = " Continue with the next independent step ({}) per skills/shared/autopilot/SKILL.md.".format(
            _line(pending[0]["title"], 80))
    else:
        tail = (" Every step is settled: write the morning report and run `devteam autopilot end`; "
                "see skills/shared/autopilot/SKILL.md.")
    if counters["continuations"] > 0 and not pending:
        tail += " Do not stop before the run is ended."
    return head + tail


def stop_check(root, payload, now=None):
    """Hook-only: whether a Stop must become "continue". Returns ``{"block": bool, "reason": str}``."""
    result = {"block": False, "reason": ""}
    try:
        if not isinstance(payload, dict) or not _bound(root):
            return result
        now = _now() if now is None else now
        with _lock(root, HOOK_LOCK_TIMEOUT):
            run_dir, run = _current(root)
            if run is None or run["status"] != "active":
                return result
            ids = _session_ids(payload)
            if ids and run.get("session_id") not in ids:
                return result
            caps, counters = run["caps"], run["counters"]
            if now >= run["started_at"] + caps["hard_max_hours"] * 3600:
                _finish(root, run_dir, run, "expired", now)
                return result
            if now >= run["until"]:
                _finish(root, run_dir, run, "budget-exhausted", now)
                return result
            if WAITING_MARKER.search(tasks.last_assistant_text(payload) or ""):
                return result
            if counters["continuations"] >= caps["max_continuations"]:
                _finish(root, run_dir, run, "stalled", now)
                return result
            cwd = run.get("worktree") if os.path.isdir(str(run.get("worktree") or "")) else run.get("project_root")
            head, settled = _head(cwd or root), _settled(run)
            if head != counters.get("last_head") or counters["decisions"] != counters.get("last_decisions") \
                    or settled != counters.get("last_settled"):
                counters.update(last_head=head, last_decisions=counters["decisions"], last_settled=settled)
                _progress(run, now)
            else:
                counters["no_progress_stops"] += 1
                if counters["no_progress_stops"] >= caps["no_progress_stops"]:
                    _finish(root, run_dir, run, "stalled", now)
                    return result
            counters["continuations"] += 1
            _write_run(run_dir, run)
            result.update(block=True, reason=_continue_reason(run, now))
    except (DevteamError, OSError, ValueError, TypeError, KeyError, AttributeError):
        result.update(block=False, reason="")
    return result


def prime(root, payload=None, now=None):
    """Hook-facing: up to five lines re-priming a session after compaction or resume. Returns ``{"active", "lines"}``."""
    result = {"active": False, "lines": []}
    try:
        if not _bound(root):
            return result
        now = _now() if now is None else now
        _dir, run = _current(root)
        if run is None or run["status"] != "active":
            return result
        ids = _session_ids(payload) if isinstance(payload, dict) else []
        if ids and run.get("session_id") not in ids:
            return result
        pending = [s for s in run["steps"] if s["status"] in ("pending", "running")]
        lines = [
            "[DEVTEAM:AUTOPILOT] Run {} is active until {} on branch {} ({} decision(s) logged, {}/{} steps settled).".format(
                run["run_id"], _hhmm(run["until"]), run["branch"], run["counters"]["decisions"], _settled(run), len(run["steps"])),
            "Never ask: classify, take the policy action, and log with `devteam autopilot defer`; see skills/shared/autopilot/SKILL.md.",
            "Push, merge, publish and deploy stay denied unless authorized (push: {}, draft PR: {}).".format(
                "yes" if run["authorizations"]["push"] else "no", "yes" if run["authorizations"]["draft_pr"] else "no"),
        ]
        lines.append("Next step: {} ({}).".format(_line(pending[0]["title"], 80), pending[0]["id"]) if pending
                     else "Every step is settled: write the morning report and run `devteam autopilot end`.")
        result.update(active=True, lines=lines[:5])
    except (DevteamError, OSError, ValueError, TypeError, KeyError, AttributeError):
        result.update(active=False, lines=[])
    return result


# ── reads ───────────────────────────────────────────────────────────────────


def status(root):
    if not _bound(root):
        return {"run": None}
    return {"run": _current(root)[1]}


def list_runs(root, limit=100):
    if not _bound(root):
        return {"runs": []}
    rows = []
    for run_dir in _run_dirs(root)[:limit]:
        run = _read_run(run_dir)
        if run is None:
            continue
        rows.append({"run_id": run["run_id"], "command": run.get("command"), "status": run["status"],
                     "end_reason": run.get("end_reason"), "started_at": run.get("started_at"),
                     "ended_at": run.get("ended_at"), "decisions": run["counters"].get("decisions", 0)})
    return {"runs": rows}


def show(root, run_id):
    _require_bound(root)
    run_dir, run = _find(root, run_id)
    return {"run": run, "decisions": read_entries(run_dir)}


def _summary(run, entries):
    steps, classes, statuses, commits = {}, {}, {}, []
    for item in run["steps"]:
        steps[item["status"]] = steps.get(item["status"], 0) + 1
        commits.extend(c for c in item["commits"] if c not in commits)
    for entry in entries:
        key = entry.get("class") or "unclassified"
        classes[key] = classes.get(key, 0) + 1
        statuses[entry.get("status", "open")] = statuses.get(entry.get("status", "open"), 0) + 1
        commits.extend(c for c in _dict(entry.get("affected")).get("commits", []) if c not in commits)
    parked = [{"id": s["id"], "title": s["title"], "parked_by": s["parked_by"]} for s in run["steps"] if s["status"] == "parked"]
    return {"steps": steps, "decisions": {"class": classes, "status": statuses}, "parked": parked, "commits": commits}


def report(root, run_id=None):
    """``{run, summary, decisions}`` for a run (default: the live one, else the newest)."""
    _require_bound(root)
    if run_id is None:
        run_dir, run = _current(root)
        if run is None:
            for candidate in _run_dirs(root):
                run = _read_run(candidate)
                if run is not None:
                    run_dir = candidate
                    break
        if run is None:
            raise _refuse(EnvError, "no autopilot run recorded in {}".format(root), "no_such_run")
    else:
        run_dir, run = _find(root, run_id)
    entries = read_entries(run_dir)
    return {"run": run, "summary": _summary(run, entries), "decisions": entries}


def _when(epoch):
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(epoch)) if isinstance(epoch, (int, float)) else "-"


def _cell(text):
    return str(text).replace("|", "\\|")


def render_report(body):
    """The morning report in Markdown, from the record alone."""
    run, summary, entries = body["run"], body["summary"], body["decisions"]
    lines = ["# Autopilot report — {}".format(run["run_id"]), "",
             "- Command: `{}` ({}) on branch `{}` (base `{}`)".format(run["command"], run["provider"], run["branch"], run["base_branch"]),
             "- Window: {} to {} — {}{}".format(_when(run["started_at"]), _when(run.get("ended_at") or run["until"]), run["status"],
                                              " ({})".format(run["end_reason"]) if run.get("end_reason") else ""),
             "- Plan: `{}`".format(run["plan"]["path"]),
             "- Decisions logged: {} — to review: {}".format(len(entries), sum(1 for e in entries if e.get("status") == "open")),
             "", "## Steps", "", "| # | Step | Status | Commits |", "|---|---|---|---|"]
    for item in run["steps"]:
        lines.append("| {} | {} | {} | {} |".format(item["id"], _cell(item["title"]), item["status"],
                                                   ", ".join(c[:9] for c in item["commits"]) or "-"))
    if summary["parked"]:
        lines += ["", "## Parked work", ""]
        lines += ["- Step {} — {} (see {})".format(p["id"], p["title"], ", ".join(p["parked_by"]) or "no entry") for p in summary["parked"]]
    order = {"C": 0, None: 1, "B": 2, "A": 3}
    shown = sorted(entries, key=lambda e: (e.get("status") != "open", order.get(e.get("class"), 1), e["id"]))
    lines += ["", "## Decisions", ""]
    if not shown:
        lines.append("None.")
    for entry in shown:
        lines += ["### {} — class {} — {} ({})".format(entry["id"], entry.get("class") or "unclassified", entry["kind"], entry["status"]),
                  "", "- Question: {}".format(entry["question"])]
        for key, label in (("taken", "Taken"), ("confidence", "Confidence"), ("reversibility", "Reversibility"),
                           ("revert", "Revert"), ("searched", "Searched")):
            if entry.get(key):
                lines.append("- {}: {}".format(label, entry[key]))
        if entry.get("blocks"):
            lines.append("- Blocks steps: {}".format(", ".join(entry["blocks"])))
        if entry.get("resolution"):
            lines.append("- Resolution: {}".format(entry["resolution"]))
        lines.append("")
    lines += ["## Review", "",
              "Run `devteam autopilot resolve {} <D-id> --status accepted|changed|reverted|later` for each entry.".format(run["run_id"])]
    return "\n".join(lines)
