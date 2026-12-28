"""Autopilot: an unattended in-session run with a decisions log (ADR-0089).

A run is armed by the user's own prompt or choice, started by the agent after an attended
pre-flight, and driven by hooks until it ends. Everything it keeps lives in the project's
machine-local state directory (``paths.MACHINE_LOCAL_RECORDS``, ``autopilot-runs``)::

    autopilot-runs/armed/<session>.json      an arming: who asked, until when (30 min)
    autopilot-runs/<run-id>/run.json         the run record (steps, counters, caps, budget)
    autopilot-runs/<run-id>/decisions.jsonl  one line per would-be interruption
    autopilot-runs/<run-id>/delegations.json grants for forked sprint runs (``autopilot_delegation``, ADR-0135)

The record holds no file content, prompt or tool output. Every text field passes
``tasks.clean_line`` / ``tasks.clean_block`` (secrets redacted, invisible characters removed) and is
capped. The one place a hook payload's text is kept is the question a denied question tool asked.

Hook-only entry points (``arm``, ``pause``, ``stop_check``, ``prime``, ``defer_from_hook``) never raise on
what they are fed: a hook must never fail loudly nor block on a malformed payload. They return their
documented default when anything is off. ``stop_check`` waits ``HOOK_LOCK_TIMEOUT`` for the lock; when it
is still busy, it reads the run without the lock and continues the session only for an active, unexpired
run of the same session, and only while the lock's holder is live and recorded within the last
``LOCKFREE_HOLDER_MAX_AGE`` seconds, whose loop counter is below its cap and whose no-progress counter
would still be below its cap after the increment the locked path makes. It writes nothing: lock-free
continuations are not counted (the holder-age rule is what bounds them), and a waiting stop seen
lock-free is not recorded.
Every write holds ``.autopilot-runs.lock`` and lands
atomically; a ``note`` or ``resolve`` rewrites only the line it changes, keeping every other line byte
for byte (a line this module cannot parse is never dropped).

Provider payload shapes this module reads, and which are not confirmed by a live session
(``docs/providers.md`` is where step 9 records them):

* UserPromptSubmit: ``prompt`` (Claude Code, Codex, and the opencode plugin's ``chat.message``).
* PostToolUse of the question tool: the questions asked are ``tool_input.questions`` on every provider
  (the opencode plugin forwards the ``question`` tool's args as ``tool_input``). The answer to each of
  those exact questions is read from its structured form only: Claude Code ``tool_response.answers``
  keyed by the question text, Codex ``tool_response.answers`` keyed by the question id, or the text
  ``User has answered your questions: "q"="a"`` (Claude Code, opencode ``output``) matched on the exact
  question text, and only when no question text carries a double quote. Echoed question text is never
  read as an answer; an answer arms only when it equals one of ``CHOSEN_LABELS`` that the same question
  offered.
* Stop: ``last_assistant_message`` (Codex, opencode plugin) or ``transcript_path`` (Claude Code).
"""

from __future__ import annotations

import calendar
import datetime
import functools
import contextlib
import hashlib
import json
import math
import os
import re
import secrets
import shutil
import subprocess
import time
from pathlib import Path

from . import detect, hooks, jsonio, lock, notifications, project, providers, tasks
from .errors import ConflictError, DevteamError, EnvError, UsageError

SCHEMA = 1
RUNS_DIR = "autopilot-runs"
ARMED_DIR = "armed"
RUN_FILE = "run.json"
DECISIONS_FILE = "decisions.jsonl"
LOCK_NAME = ".autopilot-runs.lock"
LOCK_TIMEOUT = 5.0
HOOK_LOCK_TIMEOUT = 2.0
#: Stop uses the same wait: the opencode plugin runs all of stop.sh within 12 s
#: (``TASK_BOARD_HOOK_TIMEOUT_MS``) and the task-board hook may already wait up to 10 s of it. Claude Code and
#: Codex Stop hook timeouts are not verified here.
#: A lock-free continuation needs a live holder recorded at most this many seconds ago.
LOCKFREE_HOLDER_MAX_AGE = 60.0
#: How long a ``devteam autopilot wait`` signal stays valid, in seconds: the agent runs it right before ending a
#: waiting turn, so a signal older than this was left by a turn that went on and never ends a later one.
WAIT_SIGNAL_TTL = 300.0
#: A signal stamped slightly ahead of the Stop's clock (a clock step between the two calls) still counts.
WAIT_SIGNAL_SKEW = 5.0
#: How long after a waiting stop its identical second delivery (a second Stop entry runs the dispatcher within
#: seconds) is still recognised; it is single-use, so a replayed final message cannot buy another stop.
STOP_REPEAT_WINDOW = 30.0

#: How long the guard's claim on an arming stays valid, in seconds: the guard stamps it on the PreToolUse of the
#: session's own ``devteam autopilot start`` shell call, which runs right after. A time slightly ahead of the
#: clock (``WAIT_SIGNAL_SKEW``) still counts.
CLAIM_TTL = 60.0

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
           "expired", "authorization_not_granted", "not_run_branch", "merge_conflict", "git_failed", "gh_missing",
           "gh_failed", "remote_changed", "no_remote", "config_changed", "not_claimed", "ambiguous_run",
           # ADR-0135, forked sprint runs (devteam.autopilot_delegation).
           "unknown_surface", "surface_unsupported", "surface_disabled", "surface_mismatch", "child_run", "child_live",
           "delegation_limit", "delegation_invalid", "delegation_mismatch", "delegation_head_moved",
           "delegated_head_moved", "parent_inactive", "source_not_branch", "no_such_delegation", "delegation_not_live")

COMMANDS = ("sprint", "architect", "fullstack", "autopilot", "backend", "frontend", "mobile", "refactor")
PROVIDERS = tasks.PROVIDERS
RUN_STATUSES = ("active", "paused-by-user", "ended")
END_REASONS = ("done", "blocked", "budget-exhausted", "stalled", "stopped", "expired")
STEP_STATUSES = ("pending", "running", "done", "parked", "failed")
SETTLED = ("done", "parked", "failed")
KINDS = ("question", "permission", "test-failure", "blocked-tool", "hook", "merge-conflict", "spec-drift",
         "review-blocking", "policy-park", "action")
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
#: ``/devteam:autopilot`` with one of these (or with nothing) reads or ends a run and never arms. In the
#: session of an active run it is the user coming back, so it pauses the run like any typed prompt.
NON_ARMING_SUBCOMMANDS = ("review", "stop", "status")
#: The first argument that makes ``/devteam:sprint`` read-only (see ``_sprint_status_mode`` for the full
#: form): it only reads the backlog, so it never arms either (it still pauses a run).
SPRINT_NON_ARMING_SUBCOMMANDS = ("status",)
#: The question tools: Claude Code and the opencode plugin's alias, then Codex and its async variant.
QUESTION_TOOLS = tasks.WAITING_QUESTION_TOOLS
#: A question offered autopilot when one of its options starts with this. The product name is never translated.
CHOSEN_PREFIX = "Autopilot"
#: The exact chosen-option labels that arm a session, and the authorizations each one records in the
#: arming (``start`` takes the run's authorizations from there). Matched exactly, never by prefix, and never
#: translated. A typed activation records none.
CHOSEN_LABELS = {
    "Autopilot — local commits only": (),
    "Autopilot — push the run branch": ("push",),
    "Autopilot — push the run branch and open a draft PR": ("push", "draft-pr"),
    "Autopilot — resume it": (),
    "Autopilot — resume parked steps": (),
}
ATTENDED_FLAG = "--attended"

#: The one list of prompts that are not the user coming back: what the provider injects on its own
#: (a background agent's completion or a subagent's hand-back message, a reminder, local command
#: output) plus what a scheduled wakeup or a Stop continuation delivers. A prompt starting with one
#: never pauses a run. Unconfirmed on a live
#: session: the scheduled-task, wakeup and cron shapes and whether a Stop continuation reaches
#: UserPromptSubmit at all (see "needs live check" in ADR-0089).
AUTOMATION_PROMPTS = tuple(tasks._INJECTED_PROMPTS) + (
    "<scheduled-task",
    "<scheduled-wakeup",
    "<<autonomous-loop",
    "<cron",
    "<background-task",
    "[DEVTEAM:AUTOPILOT]",
)

#: Legacy form of the waiting signal (``devteam autopilot wait`` is the current one): one line that is only the
#: waiting marker, in either form: the HTML comment (kept for runs and installs already out
#: there; a chat that renders HTML comments shows it as text) or the CommonMark link reference definition
#: `[//]: # (autopilot: waiting)` (renders as nothing); both take up to three leading spaces, since four spaces or a
#: tab make a Markdown code block. It counts only as the last
#: non-blank line of the last assistant message (``is_waiting``), so a mention, a quote or a marker followed by more
#: text never ends a session's turn. It can only let a session stop, never keep one going.
WAITING_MARKER = re.compile(r"^(?:[ ]{0,3}<!--\s*autopilot:\s*waiting\s*-->|[ ]{0,3}\[//\]:\s*#\s*\(\s*autopilot:\s*waiting\s*\))\s*$",
                            re.I)


def is_waiting(text):
    """Whether the last non-blank line of ``text`` is the waiting marker, in either form."""
    lines = [ln for ln in str(text or "").splitlines() if ln.strip()]
    return bool(lines) and WAITING_MARKER.match(lines[-1]) is not None


def _iso(epoch):
    return datetime.datetime.fromtimestamp(epoch).astimezone().isoformat(timespec="seconds")


def _wait_signal_fresh(run, now):
    """Whether ``devteam autopilot wait`` recorded a signal at most ``WAIT_SIGNAL_TTL`` seconds before ``now``.
    Anything but a finite number (a bool, NaN, a string, an int too large for a float) or a time more than
    ``WAIT_SIGNAL_SKEW`` seconds ahead of ``now`` counts as no signal."""
    at = run["counters"].get("wait_requested_at")
    if isinstance(at, bool) or not isinstance(at, (int, float)):
        return False
    try:
        at = float(at)
    except (OverflowError, ValueError):
        return False
    return math.isfinite(at) and -WAIT_SIGNAL_SKEW <= now - at <= WAIT_SIGNAL_TTL


def _stop_fingerprint(payload):
    """A hash naming one Stop event (session ids, transcript path, final assistant text), or ``""`` when the
    payload carries neither text nor a transcript to tell it apart. Only the hash is ever stored."""
    text = tasks.last_assistant_text(payload) or ""
    path = payload.get("transcript_path")
    if not text and not (isinstance(path, str) and path):
        return ""
    material = "\x00".join(["|".join(_session_ids(payload)), path if isinstance(path, str) else "", text])
    return hashlib.sha256(material.encode("utf-8", "replace")).hexdigest()


def _repeats_waiting_stop(run, payload, now):
    """Whether this Stop is a second delivery of the event just allowed as waiting: same fingerprint, within
    ``STOP_REPEAT_WINDOW`` of ``last_waiting_at`` (a project with two Stop entries runs the dispatcher twice); the
    locked path clears the fingerprint when it allows the repeat, so it is single-use. A stop
    allowing a waiting turn consumes the signal, so a fresh one means a newer ``wait``: a new turn, never a repeat."""
    if _wait_signal_fresh(run, now):
        return False
    counters = run["counters"]
    known = counters.get("last_waiting_fp")
    if not isinstance(known, str) or not known or counters.get("last_stop") != "waiting":
        return False
    try:
        at = datetime.datetime.fromisoformat(counters.get("last_waiting_at")).timestamp()
    except (TypeError, ValueError, OverflowError, OSError):
        return False
    if not -WAIT_SIGNAL_SKEW <= now - at <= STOP_REPEAT_WINDOW:
        return False
    return _stop_fingerprint(payload) == known


def _note_waiting(run, now, payload=None):
    """A stop the waiting marker allowed, recorded on the run (counted and reported, never a reason to continue)."""
    counters = run["counters"]
    stops = counters.get("waiting_stops")
    counters["waiting_stops"] = (stops if isinstance(stops, int) and stops >= 0 else 0) + 1
    counters["last_waiting_at"] = _iso(now)
    counters["last_stop"] = "waiting"
    counters["last_waiting_fp"] = _stop_fingerprint(payload) if isinstance(payload, dict) else ""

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
#: What a logged permission prompt or blocked tool call keeps of its command: no more than this.
CAP_COMMAND = 120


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


def _state_dir(root):
    """The machine-local state dir of the project as the main checkout sees it.

    On layout 1 the state dir sits inside the checkout, so a linked worktree has one of its own; the hooks
    resolve the main checkout first, and so does every call here, so ``start --path <worktree>`` and the
    hooks read and write the same run.
    """
    return Path(project.state_dir(project.main_checkout(root)))


def runs_dir(root):
    return _state_dir(root) / RUNS_DIR


def _armed_dir(root):
    return runs_dir(root) / ARMED_DIR


def _lock(root, timeout=LOCK_TIMEOUT):
    return lock.Lock(str(_state_dir(root) / LOCK_NAME), timeout=timeout, stale_after=30.0)


@contextlib.contextmanager
def _start_locks(root):
    """Acquire orchestration security before Autopilot state; cancellation uses the same order."""
    from . import sprint_consent
    with sprint_consent.admission_lock(root):
        with _lock(root):
            yield sprint_consent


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


def _real(path):
    try:
        return os.path.realpath(str(path))
    except (OSError, ValueError, TypeError):
        return ""


def checkout_top(path):
    """The realpath of the checkout (the git top level) ``path`` sits in, else the realpath of ``path`` itself."""
    if not path:
        return ""
    where = _real(path)
    lines = project.git_lines(where, "rev-parse", "--show-toplevel") if os.path.isdir(where) else None
    return _real(lines[0].strip()) if lines and lines[0].strip() else where


def _id_epoch(run_id):
    """The start time a run id encodes (``ap-YYYYMMDD-HHMMSS-xxxx``, UTC; runs recorded before that used local
    time, so callers allow a day of slack), else ``None``."""
    try:
        return calendar.timegm(time.strptime(run_id[3:18], "%Y%m%d-%H%M%S"))
    except (ValueError, OverflowError, TypeError):
        return None


def _past_hard_max(run, now):
    """Whether ``run`` has lived past its own hard maximum (by its recorded start, never by its id)."""
    started = run.get("started_at")
    caps = run.get("caps") if isinstance(run.get("caps"), dict) else {}
    hours = caps.get("hard_max_hours", HARD_MAX_HOURS)
    if isinstance(started, bool) or not isinstance(started, (int, float)) or isinstance(hours, bool) \
            or not isinstance(hours, (int, float)):
        return False
    return now >= started + hours * 3600


def _live_runs(root, now=None, expire=False, every=False, stale=False):
    """``[(run_dir, run)]`` of every active or paused run, newest first.

    The scan walks the run ids newest-first and stops at the first one older than the hard maximum plus a day of
    slack for the id's clock. A run past its own ``hard_max_hours`` (read from its record, not its id) is never
    live: with ``expire`` (callers hold the lock) it is ended as ``expired`` and ``autopilot.finished`` is queued,
    otherwise it is only left out. ``every`` reads the newest runs whatever their age (``start`` and ``status``
    sweep with it; ``resume`` must find a paused run past its hard maximum to end it). ``stale`` keeps a run past
    its hard maximum in the answer: the hooks see it so the Stop gate can end it as ``expired``.
    """
    now = _now() if now is None else now
    found = []
    for run_dir in (_run_dirs(root)[:50] if every else _run_dirs(root)):
        stamp = _id_epoch(run_dir.name)
        if not every and stamp is not None and stamp < now - (HARD_MAX_HOURS + 24) * 3600:
            break
        run = _read_run(run_dir)
        if run is None or run["status"] == "ended":
            continue
        if not stale and _past_hard_max(run, now):
            if expire:
                _finish(root, run_dir, run, "expired", now)
            if expire or not every:
                continue
        found.append((run_dir, run))
    if expire:
        # Ending an expired parent also ends its children (ADR-0135), which may already be in the list.
        found = [(d, r) for d, r in found if (_read_run(d) or {}).get("status") != "ended"]
    return found


def _run_worktrees(run):
    """The realpaths of every worktree ``run`` works in (each branch record's, and the primary one)."""
    found = [r.get("worktree") for r in run_branches(run)] + [run.get("worktree")]
    return {_real(w) for w in found if isinstance(w, str) and w}


def _by_worktree(live, path):
    """The runs of ``live`` that work in the checkout ``path`` sits in."""
    top = checkout_top(path) if path else ""
    return [item for item in live if top and top in _run_worktrees(item[1])]


def _payload_cwd(payload):
    return payload.get("cwd") if isinstance(payload, dict) and isinstance(payload.get("cwd"), str) else None


def _resolve_hook(root, payload, cwd=None, now=None):
    """``(run_dir, run)`` of the live run a hook payload belongs to, else ``(None, None)``: the run whose
    ``session_id`` is among the payload's ids, else the run whose worktrees contain its cwd, else the single live
    run. Callers still check the run's session against the payload's ids and its status."""
    live = _live_runs(root, now, stale=True)
    if not live:
        return None, None
    payload = payload if isinstance(payload, dict) else {}
    ids = _session_ids(payload)
    cwd = cwd or _payload_cwd(payload)
    mine = [item for item in live if ids and item[1].get("session_id") in ids]
    if len(mine) > 1:
        mine = _by_worktree(mine, cwd) or mine
    if mine:
        return mine[0]
    near = _by_worktree(live, cwd)
    if near:
        # Orchestration children are admitted by exact native session identity.  A parent hook can
        # legitimately report the child's cwd while coordinating it; cwd must never transfer ownership.
        if near[0][1].get("orchestration_id") and near[0][1].get("session_id") not in ids:
            return None, None
        return near[0]
    # A parent orchestration session must never become the owner of its sole remaining child run.
    # Native children have an exact captured session id; hooks without that identity may still resolve
    # them by their verified worktree above, but never by the single-live-run convenience fallback.
    if len(live) == 1 and live[0][1].get("orchestration_id"):
        return None, None
    return live[0] if len(live) == 1 else (None, None)


def hook_run(root, payload, cwd=None, now=None):
    """The ACTIVE run ``payload``'s session owns, else ``None`` (the guard's and the hooks' one answer)."""
    run = _resolve_hook(root, payload, cwd, now)[1]
    if run is None or run["status"] != "active":
        return None
    ids = _session_ids(payload) if isinstance(payload, dict) else []
    if ids and run.get("session_id") not in ids:
        return None
    return run


def _live_rows(live):
    return [{"run_id": r["run_id"], "branch": r.get("branch"), "status": r["status"]} for _d, r in live]


def _resolve(root, scope, payload=None, run_id=None, where=None, allow_paused=True, now=None):
    """The one resolver of the live run a call acts on. ``scope`` is ``"hook"`` (``payload``: see ``_resolve_hook``;
    ``(None, None)`` when nothing matches) or ``"agent"``: ``--run``, else the run that works in the checkout at
    ``where`` (default ``root``), else the single live run, else refused with ``ambiguous_run`` (``no_active_run``
    when none is live)."""
    if scope == "hook":
        return _resolve_hook(root, payload, now=now)
    if run_id:
        run_dir, run = _find(root, run_id)
        stale = _past_hard_max(run, _now() if now is None else now)
        picked = (run_dir, run) if run["status"] != "ended" and not stale else (None, None)
    else:
        live = _live_runs(root, now)
        near = _by_worktree(live, where or root)
        if near:
            picked = near[0]
        elif len(live) > 1:
            raise _refuse(ConflictError, "{} autopilot runs are live in {}".format(len(live), root), "ambiguous_run",
                          hint="Pass `--run <id>`, or `--path` of the run's worktree.", runs=_live_rows(live))
        else:
            picked = live[0] if live and not live[0][1].get("orchestration_id") else (None, None)
    run = picked[1]
    if run is None or (run["status"] != "active" and not allow_paused):
        raise _refuse(EnvError, "no autopilot run is active in {}".format(root), "no_active_run",
                      hint="A run starts with `devteam autopilot start` after the user armed the session.")
    return picked


def _need_run(root, run_id=None, where=None, allow_paused=True, now=None):
    return _resolve(root, "agent", run_id=run_id, where=where, allow_paused=allow_paused, now=now)


def _find(root, run_id):
    if not isinstance(run_id, str) or not _RUN_ID.match(run_id):
        raise UsageError("not a run id: {!r}".format(run_id), hint="Run ids look like ap-20261201-230501-a1f3.")
    run_dir = runs_dir(root) / run_id
    run = _read_run(run_dir) if run_dir.is_dir() else None
    if run is None:
        raise _refuse(EnvError, "no autopilot run {}".format(run_id), "no_such_run")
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

    The caller checks the full prompt for an opt-out before passing the bounded prefix here.
    """
    tokens = prompt.split()
    if not tokens:
        return None
    for provider in providers:
        prefix = TYPED_PREFIX[provider]
        first = tokens[0]
        command = first[len(prefix):] if first.startswith(prefix) else ""
        if command not in ACTIVATION_COMMANDS:
            continue
        if command == "autopilot" and (len(tokens) < 2 or tokens[1] in NON_ARMING_SUBCOMMANDS):
            return None
        if command == "sprint" and _sprint_status_mode(tokens[1:]):
            return None
        return provider, command
    return None


_SCOPE_SLUG = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


def _sprint_status_mode(args):
    """True when the arguments after ``/devteam:sprint`` are the read-only status form: ``status``
    alone, or ``status`` and one scope slug that is not all digits (``status 1`` is a sprint of
    scope ``status``). ``commands/sprint.md`` applies the same rule."""
    if not args or args[0] not in SPRINT_NON_ARMING_SUBCOMMANDS or len(args) > 2:
        return False
    return len(args) == 1 or (bool(_SCOPE_SLUG.match(args[1])) and not args[1].isdigit())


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


def _codex_mention(prompt, root):
    match = re.match(r"\[\$(devteam-[a-z]+)\]\(([^\r\n]+?)/\.codex/skills/\1/SKILL\.md\)(?=\s|$)", prompt)
    if not match:
        return prompt
    name, checkout = match.groups()
    expected = Path(root).as_posix()
    if checkout != expected:
        # On macOS the hook uses pwd -P, while a skill link can use /var or /tmp.
        if not (checkout.startswith(("/var/", "/tmp/")) and expected == "/private" + checkout
                and _real(checkout) == expected):
            return prompt
    return "$" + name + prompt[match.end():]


def typed_activation(payload, provider="auto", root=None):
    """``(provider, command)`` of a typed activation prompt, else ``None``."""
    prompt = _prompt_of(payload)
    if not prompt:
        return None
    # Only the activation prefix is bounded. The user can opt out anywhere.
    if re.search(r"(?<!\S)" + re.escape(ATTENDED_FLAG) + r"(?!\S)", payload["prompt"]):
        return None
    if root is not None and prompt.startswith("[$devteam-") and provider in ("auto", "codex"):
        prompt = _codex_mention(prompt, root)
    first = prompt.split(None, 1)[0] if prompt.split() else ""
    return _prompt_command(prompt, _typed_provider(payload, _forced(provider), first))


_CODEX_SKILL_LINK = re.compile(r"\[\$(devteam-[a-z]+)\]\(([^\r\n]+?)/\.codex/skills/\1/SKILL\.md\)")


def would_arm(prompt):
    """Whether ``prompt``, arriving as a session's user prompt, would arm it on any provider. For the guard
    that judges a prompt an agent sends to another session: it is :func:`typed_activation`, never a second rule.
    A Codex skill link is judged against the checkout it names, since the target may be another one."""
    if not isinstance(prompt, str):
        return False
    link = _CODEX_SKILL_LINK.match(prompt.lstrip())
    payload = {"hook_event_name": "UserPromptSubmit", "prompt": prompt}
    return any(typed_activation(payload, provider, link.group(2) if link else None) is not None
               for provider in PROVIDERS)


def _questions_asked(payload):
    """The questions of a question tool call, from ``tool_input`` (``args`` for an opencode payload)."""
    for name in ("tool_input", "args"):
        questions = _dict(payload.get(name)).get("questions")
        if isinstance(questions, list):
            return [q for q in questions if isinstance(q, dict)]
    return []


def _answer_values(value, depth=0):
    """The answer strings in one question's structured answer: a string, a list, or ``{"answers": …}``."""
    if depth > 3:
        return []
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [s for item in value for s in _answer_values(item, depth + 1)]
    if isinstance(value, dict):
        for key in ("answers", "answer", "selected", "label", "value"):
            if key in value:
                return _answer_values(value[key], depth + 1)
    return []


def _response_text(payload):
    """The question tool's result as text, when it came as text (Claude Code string form, opencode ``output``)."""
    parts = []
    for name in ("tool_response", "output"):
        value = payload.get(name)
        if isinstance(value, str):
            parts.append(value[:8192])
        elif isinstance(value, list):
            parts.extend(item["text"][:8192] for item in value if isinstance(item, dict) and isinstance(item.get("text"), str))
    return "\n".join(parts)


def _answer_map(payload):
    """The structured ``answers`` map of the question tool's result, else ``{}``."""
    response = payload.get("tool_response")
    if isinstance(response, dict) and isinstance(response.get("answers"), dict):
        return response["answers"]
    return {}


def _answers_to(question, answers, text, quoted_ok):
    """What the user answered to ``question`` (one of the asked questions), as strings."""
    found = []
    for key in (question.get("id"), question.get("question"), question.get("title")):
        if isinstance(key, str) and key in answers:
            found.extend(_answer_values(answers[key]))
    label = question.get("question") or question.get("title")
    if not found and text and quoted_ok and isinstance(label, str) and label:
        for offered in _option_labels(question):
            if '"{}"="{}"'.format(label, offered) in text:
                found.append(offered)
    return [s.strip() for s in found if isinstance(s, str)]


def _quoted(value, depth=0):
    """Whether a string inside ``value`` (a question, its options and their descriptions) holds a ``"``."""
    if depth > 4:
        return True
    if isinstance(value, str):
        return '"' in value
    if isinstance(value, dict):
        return any(_quoted(v, depth + 1) for v in value.values())
    if isinstance(value, list):
        return any(_quoted(v, depth + 1) for v in value)
    return False


#: The question-tool convention marks the recommended option with one trailing suffix; it is not part of the label.
_RECOMMENDED = re.compile(r"^(.*\S)\s+\((?:Recommended|Recomendado|Recomendada)\)$", re.S)


def _bare_label(label):
    """``label`` without ONE trailing recommendation suffix (a second one, or any other text, stays)."""
    found = _RECOMMENDED.match(label) if isinstance(label, str) else None
    return found.group(1) if found else label


def chosen_consent_for(payload, labels, prefix=CHOSEN_PREFIX, provider="auto"):
    """The user's answer to a question offering ``prefix``, limited to exact ``labels``.

    The question-tool payload is trusted only for provenance: the selected label still has to be one
    the same question offered.  Sprint orchestration uses this parser too, so its one parent grant has
    exactly the same anti-echo and quoted-text rules as an ordinary Autopilot arming.

    Returns ``None`` when this is not the matching question-tool result, otherwise ``(provider, label)``;
    ``label`` is ``None`` when the user chose another option or the answer was ambiguous.
    """
    labels = set(labels)
    if not isinstance(payload, dict) or not labels:
        return None
    event = _first(payload, "hook_event_name")
    if event and event != "PostToolUse":
        return None
    tool = _first(payload, "tool_name")
    bare = tasks.codex_tool(tool) if tool else ""
    if bare not in QUESTION_TOOLS and tool not in QUESTION_TOOLS:
        return None
    questions = _questions_asked(payload)
    offered = [q for q in questions if any(o.startswith(prefix) for o in _option_labels(q))]
    if not offered:
        return None
    answers, text = _answer_map(payload), _response_text(payload)
    quoted_ok = not answers and not any(_quoted(q) for q in questions)
    chosen = set()
    for question in offered:
        offered_labels = {_bare_label(o) for o in _option_labels(question)}
        picks = [_bare_label(p) for p in _answers_to(question, answers, text, quoted_ok)]
        chosen.update(p for p in picks if p in labels and p in offered_labels)
        if not any(p in labels and p in offered_labels for p in picks):
            chosen.add(None)
    label = chosen.pop() if len(chosen) == 1 else None
    forced = _forced(provider)
    if forced:
        resolved = forced
    elif payload.get("turn_id") or bare.startswith("request_user_input"):
        resolved = "codex"
    elif payload.get("tool") and not _first(payload, "hook_event_name"):
        resolved = "opencode"
    else:
        resolved = "claude"
    return resolved, label


def chosen_consent(payload, provider="auto"):
    """The user's answer, in a PostToolUse of the question tool, to every question that offered autopilot.

    Returns ``None`` when the payload is not such an answer or no asked question offered an ``Autopilot…``
    option; else ``(provider, label)`` where ``label`` is the one ``CHOSEN_LABELS`` entry the user chose,
    or ``None`` when they chose anything else (which disarms the session).
    """
    return chosen_consent_for(payload, CHOSEN_LABELS, CHOSEN_PREFIX, provider)


def chosen_activation(payload, provider="auto"):
    """``provider`` when the user chose one of ``CHOSEN_LABELS`` in answer to the question tool, else ``None``."""
    found = chosen_consent(payload, provider)
    return found[0] if found and found[1] else None


def _load_armings(root, now):
    """The live armings, as ``(path, data)``. An expired arming is unlinked here (callers hold the lock)."""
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
        elif isinstance(data, dict) and isinstance(data.get("expires_at"), (int, float)):
            try:
                os.unlink(str(folder / name))
            except OSError:
                pass
    return found


def _granted(arming):
    """The authorizations an arming records, in ``ALLOWED`` spelling; ``[]`` for a typed or older arming."""
    value = arming.get("authorizations") if isinstance(arming, dict) else None
    return [a for a in ALLOWED if isinstance(value, list) and a in value]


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
        from . import autopilot_delegation
        if autopilot_delegation.marker_token(payload):
            return autopilot_delegation.redeem(root, payload, provider, now)
        label = None
        found = typed_activation(payload, provider, root)
        if found is not None:
            source, resolved, command = "typed", found[0], found[1]
        else:
            chosen = chosen_consent(payload, provider)
            if chosen is None:
                return result
            source, resolved, command, label = "chosen", chosen[0], None, chosen[1]
        with _lock(root, HOOK_LOCK_TIMEOUT):
            path = _armed_dir(root) / "{}.json".format(key)
            if source == "chosen" and label is None:
                # An async acknowledgement is not a choice. No previous grant survives an unanswered offer.
                try:
                    os.unlink(str(path))
                except OSError:
                    pass
                return result
            if command is None:
                before = jsonio.read_json(path, default=None) if path.is_file() else None
                if isinstance(before, dict) and before.get("expires_at", 0) > now:
                    command = before.get("command")
            granted = list(CHOSEN_LABELS[label]) if label else []
            jsonio.write_json_atomic(path, {
                "session_id": session_id, "provider": resolved, "source": source, "command": command,
                "label": label, "authorizations": granted, "ts": now, "expires_at": now + ARMING_TTL,
            })
        result.update(armed=True, source=source)
    except (DevteamError, OSError, ValueError, TypeError, KeyError, AttributeError):
        result.update(armed=False)
    return result


def arm_orchestration_child(root, payload, admission, path, now=None):
    """Hook-only: create a local-only arming for one trusted native sprint child.

    ``admission`` comes from :func:`devteam.sprint_consent.claim_child_start`, which has already
    matched the hook session id to the native thread id captured from the provider's tool results.
    The arming carries no remote authorization and is claimed for this exact checkout immediately.
    """
    result = {"armed": False}
    try:
        session_id = _session_of(payload)
        if not isinstance(admission, dict) or admission.get("child_session_id") != session_id:
            return result
        key = tasks.session_key(session_id)
        top = checkout_top(path)
        required = ("admission_id", "orchestration_id", "sprint_id", "parent_session_id")
        if key is None or not top or not all(isinstance(admission.get(k), str) and admission.get(k) for k in required):
            return result
        now = _now() if now is None else now
        with _lock(root, HOOK_LOCK_TIMEOUT):
            jsonio.write_json_atomic(_armed_dir(root) / "{}.json".format(key), {
                "session_id": session_id,
                "provider": "codex",
                "source": "sprint-orchestration",
                "command": "sprint",
                "label": None,
                "authorizations": [],
                "ts": now,
                "expires_at": now + ARMING_TTL,
                "claim": {"ts": now, "path": top},
                "admission_id": _line(admission["admission_id"]),
                "orchestration_id": _line(admission["orchestration_id"]),
                "sprint_id": _line(admission["sprint_id"]),
                "parent_session_id": _line(admission["parent_session_id"]),
            })
        result["armed"] = True
    except (DevteamError, OSError, ValueError, TypeError, KeyError, AttributeError):
        result["armed"] = False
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
        from . import autopilot_delegation
        if autopilot_delegation.is_issued_marker(root, payload):
            return result
        activation = typed_activation(payload, provider, root)
        with _lock(root, HOOK_LOCK_TIMEOUT):
            # A typed activation lifts a fence too: it is the user. It pauses nothing. A sub-agent's prompt is
            # written by an agent and lifts nothing.
            if not any(_first(payload, name) for name in autopilot_delegation.SUBAGENT_FIELDS):
                _release_fence(root, session_id, _now() if now is None else now)
            if activation is not None:
                return result
            # The user came back to this session: every active run it owns pauses, and no other session's does.
            for run_dir, run in _live_runs(root):
                if run["status"] != "active" or run.get("session_id") != session_id:
                    continue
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


def _branch_head(cwd, branch):
    """The commit the run branch points at (refs are shared by every worktree), else ``HEAD`` of ``cwd``."""
    if branch:
        lines = _git(cwd, "rev-parse", "--verify", "-q", "refs/heads/{}".format(branch))
        if lines:
            return lines[0].strip()
    return _head(cwd)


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


# ── run branches and their remotes ──────────────────────────────────────────


def _git_out(cwd, *args):
    """``git -C cwd <args>`` stdout lines through the delivery environment (``_git_run``), else ``None``."""
    code, out, _err = _git_run(cwd, *args, timeout=30)
    return out.splitlines() if code == 0 else None


def _safe_url(url):
    """``url`` without credentials: an http(s) URL loses its whole user part (a token can sit there alone),
    another scheme its password; the ``git@host:`` form is kept. A token never lands in the record."""
    if not url:
        return None
    url = re.sub(r"^(https?://)[^@/]*@", r"\1", url.strip(), flags=re.I)
    return re.sub(r"^([a-z][a-z0-9+.-]*://)[^@/]*:[^@/]*@", r"\1", url, flags=re.I)


_REMOTE_URL = re.compile(r"^(?:[a-z][a-z0-9+.-]*://(?:[^@/]*@)?(?P<host>[^/:]+)(?::\d+)?/|(?:[^@/:]+@)?(?P<scp>[^/:]+):(?!/))?"
                         r"(?P<path>.+)$", re.I)


#: A Windows local path (``C:\\x``, ``C:/x``, UNC ``\\\\server\\share\\x``): never a ``host:path`` URL, so ``C:`` is no host.
_WINDOWS_PATH = re.compile(r"^(?:[A-Za-z]:[\\/]|\\\\)")


def _repo_of(url):
    """``(owner/name, host)`` of a remote URL (``host`` is ``None`` for a local path), else ``(None, None)``.

    A local path, POSIX or Windows (backslashes and UNC are normalised to ``/``), yields its last two segments
    with no host, the drive letter never counted: ``C:\\r\\o\\name.git`` is ``o/name`` and ``C:\\name.git`` has none.
    """
    url = url or ""
    if _WINDOWS_PATH.match(url):
        url = re.sub(r"^[A-Za-z]:", "", url.replace("\\", "/"))
    match = _REMOTE_URL.match(url)
    if not match:
        return None, None
    path = re.sub(r"\.git$", "", match.group("path").rstrip("/"))
    parts = [p for p in path.split("/") if p and p != "."]
    if len(parts) < 2 or ".." in parts:
        return None, None
    return "/".join(parts[-2:]), match.group("host") or match.group("scp")


def remote_of(cwd, branch):
    """Where a push of ``branch`` goes, as git resolves it now: ``{"remote", "push_url", "repo", "repo_host"}``.

    The remote is ``branch.<b>.remote`` when it names a remote ``git remote`` lists, else ``origin`` when
    listed, else none; its push URL is ``git remote get-url --push`` (URL rewrites applied).
    """
    names = [n.strip() for n in (_git_out(cwd, "remote") or []) if n.strip()]
    configured = _git_out(cwd, "config", "--get", "branch.{}.remote".format(branch)) or []
    name = configured[0].strip() if configured else ""
    if name not in names:
        name = "origin" if "origin" in names else ""
    url = None
    if name:
        lines = _git_out(cwd, "remote", "get-url", "--push", name)
        url = _safe_url(lines[0]) if lines else None
    repo, host = _repo_of(url)
    return {"remote": name or None, "push_url": url, "repo": repo, "repo_host": host}


#: The config that decides where a push or a draft PR goes and what runs while it does (remotes, URL
#: rewrites, includes, ssh/askpass/proxy commands, credential helpers, protocols). ``start`` keeps a hash.
_DELIVERY_CONFIG = r"^(remote\.|url\.|include|core\.(sshcommand|askpass|gitproxy)|credential\.|protocol\.)"


def config_digest(cwd):
    """sha256 of ``git config --show-origin --get-regexp <_DELIVERY_CONFIG>`` in ``cwd`` (values never stored)."""
    code, out, err = _git_run(cwd, "config", "--show-origin", "--get-regexp", _DELIVERY_CONFIG, timeout=30)
    errors = [ln for ln in err.splitlines() if ln.strip() and not ln.strip().startswith("warning:")]
    if code not in (0, 1) or (code == 1 and errors):
        raise _refuse(EnvError, "git could not read the delivery config in {}: {}".format(cwd, _tail(err) or "no output"),
                      "git_failed", hint="Nothing was sent. Fix the git error, then retry.", exit_code=code,
                      stderr_tail=_tail(err))
    return hashlib.sha256((out if code == 0 else "").encode("utf-8")).hexdigest()


def _branch_record(cwd, branch):
    record = {"branch": _line(branch), "worktree": str(cwd)}
    record.update(remote_of(cwd, branch))
    record["config_digest"] = config_digest(cwd)
    return record


def run_branches(run):
    """Every branch of ``run``, the primary one first (a record written before ``branches`` existed has one)."""
    found = run.get("branches") if isinstance(run, dict) else None
    if isinstance(found, list) and found and all(isinstance(b, dict) and isinstance(b.get("branch"), str) for b in found):
        return found
    if isinstance(run, dict) and run.get("branch"):
        return [{"branch": run["branch"], "worktree": run.get("worktree"), "remote": None, "push_url": None,
                 "repo": None, "repo_host": None}]
    return []


def _run_branch(run, branch=None):
    """The recorded branch ``branch`` (default: the primary one); never the base branch."""
    records, base = run_branches(run), run.get("base_branch") or ""
    if branch is not None and (not branch.strip() or branch == base):
        raise _refuse(EnvError, "autopilot never delivers the base branch ({})".format(base), "base_branch",
                      branch=branch, base=base)
    if branch is None:
        record = records[0] if records else None
    else:
        record = next((r for r in records if r["branch"] == branch), None)
        if record is None:
            raise _refuse(EnvError, "{} is not a branch of this run".format(branch), "not_run_branch",
                          hint="Pass one of the run's branches with --branch; `devteam autopilot status` lists them.",
                          branch=branch, branches=[r["branch"] for r in records])
    if record is None or not record["branch"] or record["branch"] == base or record["branch"].startswith("-"):
        shown = record["branch"] if record else ""
        raise _refuse(EnvError, "the run branch {!r} is the base branch".format(shown), "base_branch", branch=shown, base=base)
    return record


def _branch_cwd(record, run, root):
    worktree = record.get("worktree")
    return worktree if worktree and os.path.isdir(str(worktree)) else _run_cwd(run, root)


def _checked_remote(record, cwd):
    """Where ``record``'s branch pushes now, refused unless it is exactly what ``start`` recorded."""
    if not record.get("remote") or not record.get("push_url"):
        raise _refuse(EnvError, "no remote was recorded for {} when the run started".format(record["branch"]), "no_remote",
                      hint="Park the delivery; the morning report lists it.", branch=record["branch"])
    current = remote_of(cwd, record["branch"])
    keys = ("remote", "push_url", "repo", "repo_host")
    if any(current.get(k) != record.get(k) for k in keys):
        raise _refuse(EnvError, "the remote of {} changed since the run started".format(record["branch"]), "remote_changed",
                      hint="Nothing was sent. Park the delivery and log it for the morning review: a remote, a push "
                           "URL or a URL rewrite changed during the run.",
                      branch=record["branch"], recorded={k: record.get(k) for k in keys}, current=current)
    if record.get("config_digest") != config_digest(cwd):
        raise _refuse(EnvError, "the git config that delivers {} changed since the run started".format(record["branch"]),
                      "config_changed",
                      hint="Nothing was sent. Park the delivery and log it for the morning review: a remote, URL, "
                           "include, ssh, askpass, credential or protocol setting changed during the run.",
                      branch=record["branch"])
    return current


# ── start ───────────────────────────────────────────────────────────────────


def _new_run_id(now):
    return "ap-{}-{}".format(time.strftime("%Y%m%d-%H%M%S", time.gmtime(now)), secrets.token_hex(2))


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
        shown = path.resolve().relative_to(Path(root).resolve()).as_posix()
    except ValueError:
        shown = str(path.resolve())
    return {"path": _line(shown), "sha256": digest}


def _pairs(root, branches, base):
    """``[(branch, worktree)]`` of ``start --branch/--worktree``, each checked out, clean and of this project."""
    found, seen = [], set()
    main = Path(project.main_checkout(root)).resolve()
    for branch, worktree in branches:
        if not isinstance(branch, str) or not branch.strip() or branch.startswith("-") or _line(branch) != branch:
            raise UsageError("--branch takes a branch name, got {!r}".format(branch))
        if branch == base:
            raise _refuse(EnvError, "autopilot never runs on the base branch ({})".format(base), "base_branch",
                          hint="Each --branch is an isolated integration branch cut from the base branch.",
                          branch=branch, base=base)
        if branch in seen:
            raise UsageError("--branch {} is given twice".format(branch))
        seen.add(branch)
        path = Path(worktree)
        path = (path if path.is_absolute() else Path(root) / path)
        if not path.is_dir():
            raise UsageError("--worktree {} is not a directory".format(worktree))
        top = _git(path, "rev-parse", "--show-toplevel")
        if not top or Path(project.main_checkout(path)).resolve() != main:
            raise UsageError("--worktree {} is not a checkout of this project".format(worktree))
        head = _git(path, "symbolic-ref", "--short", "-q", "HEAD")
        if not head or head[0].strip() != branch:
            raise _refuse(EnvError, "{} has {} checked out, not {}".format(worktree, head[0].strip() if head else "no branch",
                                                                          branch),
                          "not_run_branch", hint="Pass each integration branch with the worktree that has it checked out.",
                          target=head[0].strip() if head else None, branch=branch)
        dirty = _dirty(path)
        if dirty:
            raise _refuse(EnvError, "{} has uncommitted changes".format(worktree), "dirty_tree",
                          hint="Commit or stash them first.", entries=len(dirty), worktree=str(path))
        found.append((branch, top[0].strip()))
    return found


#: Per provider whose hook config has a matcher: where its PostToolUse matchers are read, the question tools that
#: matcher has to take so a chosen option reaches `post-tool-use/06-autopilot-consent.sh`, and which matcher
#: semantics the provider applies (`_routes`). Both are confirmed upstream: Claude Code from the matcher table of
#: https://code.claude.com/docs/en/hooks, Codex from `codex-rs/hooks/src/engine/matcher.rs` in openai/codex (same
#: content at tag rust-v0.170.0). opencode has no row: it has no matcher. Its question tool reaches the hooks through
#: the plugin copy in the project, and a copy from before ADR-0089 fails the same way; `devteam doctor` reports a
#: plugin copy that differs from the resolved version's.
CONSENT_ROUTES = {
    "claude": (lambda root: hooks.post_tool_use_matchers(root), ".claude/settings.json", ("AskUserQuestion",), "claude"),
    "codex": (lambda root: providers.codex_hook_matchers(root, "PostToolUse"), providers.CODEX_HOOKS_FILE,
              ("request_user_input", "request_user_input_async"), "codex"),
}
#: Matchers are read from the repository and Python's backtracking regex engine could stall on a hostile one. Three
#: guards, each taking the matcher as routing the tool (advisory: never reported unrouted), and each covering a
#: different shape: a matcher longer than `MAX_MATCHER` is not evaluated (length alone); neither is one with a
#: quantified group (`_QUANTIFIED_GROUP`: nested repetition such as `(\\w+)+!`); nor one with more than
#: `MAX_QUANTIFIERS` unescaped quantifier characters (`_QUANTIFIER`: side-by-side repetition such as `.*` twelve
#: times, which is short and has no group). Length does not bound either of the other two.
MAX_MATCHER = 512
MAX_QUANTIFIERS = 4
_QUANTIFIED_GROUP = re.compile(r"\)[*+?{]")
_QUANTIFIER = re.compile(r"(?<!\\)[*+?{]")
#: A matcher made only of these characters is a list of exact tool names, not a regex; the second pattern splits it.
_EXACT_MATCHER = {"claude": (re.compile(r"[A-Za-z0-9_\- ,|]+"), re.compile(r"[|,]")),
                  "codex": (re.compile(r"[A-Za-z0-9_|]+"), re.compile(r"\|"))}


def _routes(matcher, tool, mode):
    """Whether ``matcher`` takes ``tool`` under the ``mode`` provider's semantics. Advisory: it only explains a
    refusal, never arms or wires anything.

    Both providers: ``*``, an empty or a missing matcher takes everything; a matcher of plain name characters is a
    list of exact names, each compared to the whole tool name; anything else is a regex searched **unanchored**
    (Claude's ``Edit.*`` matches ``NotebookEdit``). Python's ``re.search`` stands in for Claude's JavaScript regex
    and Codex's ``regex`` crate; a syntax difference at the edges only changes a hint.
    """
    if matcher in (None, "", "*"):
        return True
    if not isinstance(matcher, str):
        return False
    if len(matcher) > MAX_MATCHER:
        return True
    plain, split = _EXACT_MATCHER[mode]
    if plain.fullmatch(matcher):
        return tool in [name.strip() for name in split.split(matcher)]
    if _QUANTIFIED_GROUP.search(matcher) or len(_QUANTIFIER.findall(matcher)) > MAX_QUANTIFIERS:
        return True
    try:
        return bool(re.search(matcher, tool))
    except re.error:
        # Python rejects it; the provider's engine may not: fall back to the literal alternatives.
        return tool in [name.strip() for name in matcher.split("|")]


def unrouted_question_tools(checkout):
    """Providers whose hook config at ``checkout`` carries our PostToolUse entry but leaves a question tool out of
    its matcher — written before ADR-0089 and never synced since — as ``[{"provider", "file", "tool"}]``.

    A provider with no entry of ours there is not listed (``doctor`` reports a missing hook). Only the config bind
    writes is read, not ``settings.local.json`` or the user's own settings.
    """
    found = []
    for provider, (read, rel, tools, mode) in CONSENT_ROUTES.items():
        try:
            matchers = read(checkout)
        except Exception:  # noqa: BLE001 — advisory read of repository content: unreadable means "no finding"
            continue
        if not matchers:
            continue
        missing = [tool for tool in tools if not any(_routes(m, tool, mode) for m in matchers)]
        if missing:
            found.append({"provider": provider, "file": rel, "tool": missing[0]})
    return found


def _unrouted_question_tools(root):
    """``unrouted_question_tools`` for the checkout targeted and the main one, where the session may run.

    Read only to explain a ``not_armed`` refusal; it never arms anything, and a config it cannot read is skipped.
    """
    checkouts = []
    try:
        checkouts.append(Path(root).resolve())
        main = Path(project.main_checkout(root)).resolve()
        if main not in checkouts:
            checkouts.append(main)
    except Exception:  # noqa: BLE001 — the refusal is already in flight; never replace it with a crash
        pass
    found = []
    for checkout in checkouts:
        try:
            found.extend(dict(item, checkout=str(checkout)) for item in unrouted_question_tools(checkout))
        except Exception:  # noqa: BLE001 — same: an advisory read
            continue
    return found


def _explain_not_armed(call):
    """Wrap ``start`` / ``resume``: a ``not_armed`` refusal gains ``details.unrouted`` and a ``devteam sync`` hint
    when a hook config leaves the question tool out of its matcher, so a chosen option never reached the consent hook.

    Runs after the call returned, so the project lock is already released while repository matchers are evaluated.
    The refusal itself is unchanged.
    """
    @functools.wraps(call)
    def wrapper(root, *args, **kwargs):
        try:
            return call(root, *args, **kwargs)
        except EnvError as exc:
            if exc.details.get("reason") == "not_armed":
                unrouted = _unrouted_question_tools(root)
                if unrouted:
                    exc.details["unrouted"] = unrouted
                    where = ", ".join(sorted({"{} in {} ({})".format(u["file"], u["checkout"], u["provider"])
                                              for u in unrouted}))
                    exc.hint = ("A chosen `Autopilot…` option cannot arm this session: the consent hook's matcher "
                                "in {} does not take the question tool. Run `devteam sync` in that checkout first "
                                "(start a new session if the provider does not pick the change up). {}"
                                ).format(where, exc.hint or "").strip()
            raise
    return wrapper


@_explain_not_armed
def start(root, plan, command, until=None, hours=None, allow=(), steps=(), branches=(), now=None):
    """Create the run; the agent calls it after the attended pre-flight. Returns ``{"run": …}``.

    ``branches`` is ``[(branch, worktree)]``, the primary first (a multi-sprint run: one integration
    branch per sprint); empty means the branch checked out at ``root``. Each branch records the remote and
    push URL it delivers to, and the run records the ``gh`` it opens a draft PR with.
    """
    _require_bound(root)
    now = _now() if now is None else now
    try:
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
    except DevteamError:
        _release_claims(root, now)
        raise
    with _start_locks(root) as sprint_security:
        armings = _load_armings(root, now)
        if not armings:
            raise _refuse(EnvError, "this session was not armed for autopilot", "not_armed",
                          hint="Autopilot needs the user's own command or a verified answer. On Codex, opening "
                               "an async chooser does not confirm an answer. Check UserPromptSubmit and "
                               "PostToolUse in /hooks. For local commits only, the user can type "
                               "`$devteam-autopilot start` in this session.")
        top = checkout_top(root)
        claimed = [(p, a) for p, a in armings if _claim_path(a, now) == top]
        _clear_claims(armings)
        if not claimed:
            raise _refuse(EnvError, "no session claimed this start for {}".format(top), "not_claimed",
                          hint="Check PreToolUse. Run `devteam autopilot start` directly in the same session "
                               "and checkout, with a literal absolute --path and no variables, wrapper or "
                               "sub-agent. Retry within a minute.",
                          armed=len(armings))
        if len(claimed) > 1:
            raise _refuse(ConflictError, "more than one session claimed this start for {}".format(top),
                          "ambiguous_arming", hint="Ask which session should run it; the others expire in 30 minutes.",
                          armed=[{"session_id": a["session_id"], "provider": a.get("provider"),
                                  "command": a.get("command"), "ts": a.get("ts")} for _, a in claimed])
        arming_path, arming = claimed[0]
        child_admission = sprint_security.validate_child_arming_locked(root, arming, top, now)
        if arming.get("source") == "sprint-orchestration" and child_admission is None:
            raise _refuse(EnvError, "the sprint child admission was revoked, expired, or changed",
                          "sprint_admission_invalid")
        from . import autopilot_delegation
        delegated = None
        if arming.get("source") == autopilot_delegation.ARMING_SOURCE:
            delegated = autopilot_delegation.admit(root, arming, now)
            deadline = min(deadline, delegated[1]["until"])
        granted = _granted(arming)
        refused = [a for a in allow if a not in granted]
        if refused:
            raise _refuse(EnvError, "--allow {} was not granted by the user's chosen option".format(", ".join(refused)),
                          "authorization_not_granted",
                          hint="Authorizations come only from the option the user chose (`Autopilot — push the run "
                               "branch`, `… and open a draft PR`); a typed command grants none.",
                          requested=allow, granted=granted)
        live = _live_runs(root, now, expire=True, every=True)
        _refuse_if_git_fails(root)
        base = base_branch(root)
        if branches:
            if not base:
                raise _refuse(EnvError, "autopilot never runs on the base branch (unresolved)", "base_branch", base=base)
            pairs = _pairs(root, branches, base)
        else:
            branch_lines = _git(root, "symbolic-ref", "--short", "-q", "HEAD")
            branch = branch_lines[0].strip() if branch_lines else ""
            if not branch or not base or branch == base:
                raise _refuse(EnvError, "autopilot never runs on the base branch ({})".format(base or "unresolved"),
                              "base_branch", hint="Work on an isolated branch or worktree cut from the base branch.",
                              branch=branch or None, base=base)
            top = _git(root, "rev-parse", "--show-toplevel")
            pairs = [(branch, top[0].strip() if top else str(root))]
        wanted_names = {name for name, _w in pairs}
        wanted_trees = {_real(w) for _n, w in pairs}
        if delegated is not None:
            autopilot_delegation.check_child_pairs(pairs, delegated[2])
        for _dir, other in live:
            # The one run that may already hold them: the parent that delegated exactly this pair to this session.
            if delegated is not None and other["run_id"] == delegated[1]["run_id"]:
                continue
            held = {r["branch"] for r in run_branches(other)}
            if (held & wanted_names) or (_run_worktrees(other) & wanted_trees):
                raise _refuse(ConflictError, "autopilot run {} already holds a branch or worktree of this run".format(
                    other["run_id"]), "run_active",
                    hint="One live run per branch and worktree: use another worktree or branch, or end that run from its own "
                         "session with `devteam autopilot end --run {} --reason stopped`.".format(other["run_id"]),
                    run_id=other["run_id"], status=other["status"], branch=other.get("branch"))
        dirty = _dirty(root)
        if dirty:
            raise _refuse(EnvError, "the working tree has uncommitted changes", "dirty_tree",
                          hint="Commit or stash them first; the plan must be committed too.", entries=len(dirty))
        records = [_branch_record(worktree, name) for name, worktree in pairs]
        branch = records[0]["branch"]
        gh = shutil.which("gh")
        run_id = _new_run_id(now)
        run = {
            "schema": SCHEMA, "run_id": run_id, "surface": "session",
            "session_id": arming["session_id"],
            "provider": arming.get("provider") if arming.get("provider") in PROVIDERS else "claude",
            "command": command,
            "project_root": str(project.main_checkout(root)),
            "worktree": records[0]["worktree"],
            "branch": branch, "base_branch": _line(base),
            "branches": records,
            "gh": os.path.abspath(gh) if gh else None,
            "plan": plan_info,
            "started_at": now, "until": deadline, "ended_at": None,
            "status": "active", "end_reason": None,
            "authorizations": {"push": "push" in granted, "draft_pr": "draft-pr" in granted},
            "steps": [{"id": str(i), "title": t, "status": "pending", "commits": [], "parked_by": []}
                      for i, t in enumerate(titles, 1)],
            "counters": {"continuations": 0, "no_progress_stops": 0, "last_progress_at": now,
                         "last_head": _branch_head(root, branch), "decisions": 0, "last_decisions": 0, "last_settled": 0,
                         "last_agent_decisions": 0, "last_step_commits": 0, "settled_ever": [], "settled_seen": 0,
                         "last_heads": {r["branch"]: _branch_head(root, r["branch"]) for r in records}},
            "caps": {"max_continuations": MAX_CONTINUATIONS, "no_progress_stops": NO_PROGRESS_STOPS,
                     "hard_max_hours": HARD_MAX_HOURS},
        }
        if arming.get("source") == "sprint-orchestration":
            run["orchestration_id"] = _line(arming.get("orchestration_id")) or None
            run["sprint_id"] = _line(arming.get("sprint_id")) or None
            run["admission_id"] = _line(arming.get("admission_id")) or None
            run["parent_session_id"] = _line(arming.get("parent_session_id")) or None
        if delegated is not None:
            _parent_dir, parent, grant = delegated
            run.update(parent_run_id=parent["run_id"], parent_session_id=parent["session_id"],
                       sprint=grant["sprint"], delegation_id=grant["id"])
        run_dir = runs_dir(root) / run_id
        # The grant is marked before the run exists: a crash in between leaves a grant with no run, never a run its
        # parent cannot stop.
        if delegated is not None:
            autopilot_delegation.mark_started(delegated[0], delegated[2]["id"], run_id, now)
        _write_run(run_dir, run)
        if child_admission is not None:
            sprint_security.mark_child_started_locked(root, child_admission, run_id, now)
        try:
            os.unlink(str(arming_path))
        except OSError:
            pass
    return {"run": run, "run_id": run_id}


def _claim_path(arming, now):
    """The checkout path of the arming's claim when it is fresh, else ``None``. A claim older than ``CLAIM_TTL``,
    more than ``WAIT_SIGNAL_SKEW`` ahead of ``now``, or not a finite time and a string path counts as no claim."""
    claim = arming.get("claim") if isinstance(arming, dict) else None
    if not isinstance(claim, dict) or not isinstance(claim.get("path"), str):
        return None
    at = claim.get("ts")
    if isinstance(at, bool) or not isinstance(at, (int, float)):
        return None
    try:
        at = float(at)
    except (OverflowError, ValueError):
        return None
    return claim["path"] if math.isfinite(at) and -WAIT_SIGNAL_SKEW <= now - at <= CLAIM_TTL else None


def _clear_claims(armings):
    """Drop the claim of every arming, so a claim serves one ``start`` attempt whatever its outcome."""
    for arming_path, arming in armings:
        if isinstance(arming, dict) and "claim" in arming:
            cleared = {k: v for k, v in arming.items() if k != "claim"}
            try:
                jsonio.write_json_atomic(arming_path, cleared)
            except OSError:
                pass


def _release_claims(root, now):
    """Drop the claims of every live arming, taking the lock briefly: a ``start`` refused before it reads the armings
    still consumes the claim its guard stamped."""
    try:
        with _lock(root):
            _clear_claims(_load_armings(root, now))
    except (DevteamError, OSError):
        pass


def claim_start(root, payload, path, now=None):
    """Hook-only (the PreToolUse guard calls it for the session's own ``devteam autopilot start`` shell call):
    stamp ``claim: {ts, path}`` on the payload session's live arming, ``path`` being the checkout top of ``path``.
    ``start`` takes the arming whose fresh claim names its own checkout. Returns ``{"claimed": bool}``."""
    result = {"claimed": False}
    try:
        if not isinstance(payload, dict) or not _bound(root):
            return result
        session_id = _session_of(payload)
        key = tasks.session_key(session_id)
        top = checkout_top(path)
        if key is None or not top:
            return result
        now = _now() if now is None else now
        with _lock(root, HOOK_LOCK_TIMEOUT):
            arming_path = _armed_dir(root) / "{}.json".format(key)
            data = jsonio.read_json(arming_path, default=None) if arming_path.is_file() else None
            if not (isinstance(data, dict) and data.get("session_id") == session_id
                    and isinstance(data.get("expires_at"), (int, float)) and data["expires_at"] > now):
                return result
            data["claim"] = {"ts": now, "path": top}
            jsonio.write_json_atomic(arming_path, data)
        result["claimed"] = True
    except (DevteamError, OSError, ValueError, TypeError, KeyError, AttributeError):
        result["claimed"] = False
    return result


#: What a refused resume asks for: the chosen option, in the owning session. It names no command (ADR-0089).
RESUME_CHOICE = ("Resuming needs the user's choice of `Autopilot — resume it`, asked in the session that owns the run "
                 "(.dev-team-agents/skills/shared/autopilot/SKILL.md § Next-step Questions)")


@_explain_not_armed
def resume(root, until=None, hours=None, now=None, run_id=None, where=None):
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
        # A delegated arming is good for one child `start` only, never a resume (ADR-0135).
        armings = [(p, a) for p, a in _load_armings(root, now) if a.get("source") != "delegation"]
        if not armings:
            raise _refuse(EnvError, "this session was not armed for autopilot", "not_armed",
                          hint=RESUME_CHOICE + "; it cannot be done from a file or a tool output.")
        armed_sessions = {a["session_id"] for _p, a in armings}
        paused = [item for item in _live_runs(root, now, every=True) if item[1]["status"] == "paused-by-user"]
        if run_id:
            paused = [item for item in paused if item[1]["run_id"] == run_id]
        elif len(paused) > 1:
            paused = (_by_worktree(paused, where or root)
                      or [item for item in paused if item[1].get("session_id") in armed_sessions] or paused)
        if not paused:
            raise _refuse(EnvError, "no autopilot run is paused in {}".format(root), "no_paused_run",
                          hint="Only a run the user paused by typing can be resumed; `devteam autopilot status` shows it.")
        if len(paused) > 1:
            raise _refuse(ConflictError, "{} paused runs belong to armed sessions".format(len(paused)), "ambiguous_run",
                          hint="Pass `--run <id>`.", runs=_live_rows(paused))
        run_dir, run = paused[0]
        mine = [(path, data) for path, data in armings if data["session_id"] == run.get("session_id")]
        if not mine:
            raise _refuse(EnvError, "the run's session was not armed for autopilot", "not_armed",
                          hint=RESUME_CHOICE + ".")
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
        if run.get("parent_run_id"):
            from . import autopilot_delegation
            limit = min(limit, autopilot_delegation.active_parent(root, run["parent_run_id"], now)[1]["until"])
        run["until"] = min(deadline, limit)
        run["status"] = "active"
        run.pop("paused_at", None)
        run["resumed_at"] = now
        _mark_progress_seen(run_dir, run, _run_cwd(run, root))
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


def defer(root, kind, fields, now=None, run_id=None, where=None):
    """Append an agent-written entry to the current run's log. Returns ``{"entry": …}``."""
    _require_bound(root)
    now = _now() if now is None else now
    _enum(kind, KINDS, "--kind")
    if not (fields.get("question") or "").strip():
        raise UsageError("--question is required")
    with _lock(root):
        run_dir, run = _need_run(root, run_id, where, now=now)
        entry = _blank_entry(run, _next_id(run_dir), now, kind, "agent")
        _apply_fields(run, entry, fields, extend=False)
        if not entry["question"]:
            raise UsageError("--question is empty after cleaning")
        _append_entry(run_dir, run, entry)
    return {"entry": entry}


def note(root, entry_id, fields, run_id=None, where=None):
    """Enrich an entry of the current run. Returns ``{"entry": …}``."""
    _require_bound(root)
    if not _ENTRY_ID.match(str(entry_id)):
        raise UsageError("not an entry id: {!r}".format(entry_id), hint="Entry ids look like D-007.")
    with _lock(root):
        run_dir, run = _need_run(root, run_id, where)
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


def _brief(command):
    """At most ``CAP_COMMAND`` characters of a command: the log keeps what was asked for, not the whole call."""
    text = _line(command, CAP_OTHER)
    return text if len(text) <= CAP_COMMAND else text[:CAP_COMMAND - 1] + "…"


def _from_payload(payload):
    """``(kind, question, options, context)`` for a hook payload that is a question, a permission prompt or a tool."""
    event = _first(payload, "hook_event_name")
    tool = _first(payload, "tool_name") or _first(payload, "tool")
    tool_input = _dict(payload.get("tool_input")) or _dict(payload.get("args"))
    if event in ("", "PreToolUse") and tasks.codex_tool(tool) in QUESTION_TOOLS:
        questions = _first_questions(payload)
        if questions:
            text = _first(questions[0], "question", "title", "header")
            more = [_first(q, "question", "title", "header") for q in questions[1:]]
            context = "{} more question(s): {}".format(len(more), " | ".join(m for m in more if m)) if more else ""
            return "question", text, _option_labels(questions[0]), context
        return "question", "A question was asked with no readable text", [], ""
    if event == "PermissionRequest":
        detail = _brief(_first(tool_input, "command", "description"))
        return "permission", "Permission requested for {}: {}".format(tool or "a tool", detail).rstrip(": "), [], ""
    if event == "Notification":
        return "permission", _first(payload, "message") or "An approval prompt was shown", [], ""
    if event in ("permission.asked", "permission.v2.asked"):
        patterns = payload.get("patterns")
        shown = _brief(" ".join(p for p in patterns if isinstance(p, str)) if isinstance(patterns, list) else "")
        return "permission", "Permission requested for {}: {}".format(_first(payload, "permission") or "a tool", shown).rstrip(": "), [], ""
    if tool:
        detail = _brief(_first(tool_input, "command", "description", "file_path", "path"))
        return "blocked-tool", "Blocked {}: {}".format(tool, detail).rstrip(": "), [], ""
    return "hook", "A hook event was denied", [], ""


#: What the entry of a deferred tracker write says was taken (ADR-0116): the guard refused the remote write and the
#: sprint's attended Step 2 offers it.
TRACKER_DEFERRED_TAKEN = "refused by the guard; the remote write is offered at the start of the next attended sprint"


def defer_from_hook(root, payload, now=None, lock_timeout=HOOK_LOCK_TIMEOUT, deferred=None, deferred_detail=""):
    """Hook-only: log the question, approval prompt or blocked tool call in ``payload``. Returns ``{"id": …}``;
    ``lock_timeout`` is how long it waits for the run lock before giving up with ``{"id": None}``.

    ``deferred`` is the label of a tracker write the guard refused: the entry is then a class B ``action`` that
    reads ``Tracker write deferred: <label> — <brief>`` (``deferred_detail`` is the call, redacted and capped like any
    logged command; the blocked call stays in its context), not a ``blocked-tool`` park. Two different deferred writes
    are two entries: the dedupe of a repeated hook event does not apply to them."""
    result = {"id": None}
    try:
        if not isinstance(payload, dict) or not _bound(root):
            return result
        now = _now() if now is None else now
        kind, question, options, context = _from_payload(payload)
        if deferred:
            kind, context = "action", "\n".join(part for part in (question, context) if part)
            question = "Tracker write deferred: {}".format(deferred)
            brief = _brief(deferred_detail) if deferred_detail else ""
            if brief:
                question = "{} — {}".format(question, brief)
        with _lock(root, lock_timeout):
            run_dir, run = _resolve(root, "hook", payload=payload, now=now)
            if run is None or run["status"] == "ended":
                return result
            ids = _session_ids(payload)
            if ids and run.get("session_id") not in ids:
                return result
            question = _line(question, CAP_QUESTION)
            last = read_entries(run_dir)[-1:]
            if not deferred and last and last[0]["source"] == "hook" and last[0]["kind"] == kind and last[0]["question"] == question \
                    and now - last[0]["ts"] <= DEDUPE_SECONDS:
                result["id"] = last[0]["id"]
                return result
            entry = _blank_entry(run, _next_id(run_dir), now, kind, "hook")
            entry["question"] = question or "(no text)"
            entry["options"] = _clean_list(options, CAP_OTHER, 8)
            entry["context"] = _block(context, CAP_CONTEXT)
            if deferred:
                entry["class"], entry["taken"] = "B", TRACKER_DEFERRED_TAKEN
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
    counters.pop("wait_requested_at", None)
    counters["no_progress_stops"] = 0
    counters["last_progress_at"] = now


def set_step(root, step_id, status, commits=(), now=None, run_id=None, where=None):
    """Update a step and the progress counters. Returns ``{"run": …}``."""
    _require_bound(root)
    now = _now() if now is None else now
    _enum(status, STEP_STATUSES, "--status")
    commit_list = _commits(commits)
    with _lock(root):
        run_dir, run = _need_run(root, run_id, where, now=now)
        item = _step(run, step_id)
        new_commits = [c for c in commit_list if c not in item["commits"]]
        # A pending↔running flip is not progress; a new commit or a step settled for the first time is
        # (``settled_ever``, the high-water mark the Stop gate keeps: done→running→done is not new).
        first = item["id"] not in (run["counters"].get("settled_ever") or ())
        if new_commits or (status in SETTLED and item["status"] not in SETTLED and first):
            _progress(run, now)
        item["status"] = status
        if status in SETTLED and first:
            run["counters"]["settled_ever"] = sorted(set(run["counters"].get("settled_ever") or ()) | {item["id"]})
        item["commits"] = list(dict.fromkeys(item["commits"] + commit_list))[-MAX_LIST:]
        _write_run(run_dir, run)
    return {"run": run}


def park(root, step_id, entry_id, blocks=(), now=None, run_id=None, where=None):
    """Park a step and the steps that depend on it. Returns ``{"run": …}``."""
    _require_bound(root)
    now = _now() if now is None else now
    if not _ENTRY_ID.match(str(entry_id)):
        raise UsageError("not an entry id: {!r}".format(entry_id))
    with _lock(root):
        run_dir, run = _need_run(root, run_id, where, now=now)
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
        # The queue's reader keeps a fixed set of keys, so the run and its branch also ride in the text.
        message += " [{}, {}]".format(run["run_id"], _line(run.get("branch") or "", 80))
        data = project.load(root) or {}
        dedupe = "{}:{}".format(NOTIFY_CODE, run["run_id"])
        queue = _state_dir(root) / notifications.QUEUE_FILE
        record = {"id": "{}-{}-{}".format(now, os.getpid(), secrets.randbelow(10 ** 8)), "ts": now,
                  "project_id": str(data.get("project_id") or ""), "session_id": run.get("session_id", ""),
                  "level": level, "code": NOTIFY_CODE, "message": message, "dedupe_key": dedupe,
                  "run_id": run["run_id"], "branch": _line(run.get("branch") or ""),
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


# ── the fence of an ended forked run (ADR-0135) ─────────────────────────────

#: Beside the run records, so the guard protects it like them. One file per fenced session, named by the session id
#: so the shell gates can match it without forking; an id that is not a safe file name is stored as ``any.<key>``,
#: which the gates always hand on.
FENCES_DIR = "fences"


def _fence_path(root, session_id):
    key = tasks.session_key(session_id)
    if key is None:
        return None
    return runs_dir(root) / FENCES_DIR / "{}.json".format(key if key == session_id else "any." + key)


def _read_fence(path, now):
    """The fence at ``path`` while its run's deadline is ahead, else ``None``; a lapsed one is removed."""
    data = jsonio.read_json(path, default=None) if path is not None and path.is_file() else None
    if not isinstance(data, dict) or not isinstance(data.get("until"), (int, float)):
        return None
    if now < data["until"]:
        return data
    try:
        os.unlink(str(path))
    except OSError:
        pass
    return None


def fence(root, payload, now=None):
    """The fence over the session of ``payload`` (its sub-agents carry the same id, or it as their parent): the
    forked run it ran has ended, and no user has typed there since. ``None`` for every other session."""
    now = _now() if now is None else now
    for session_id in _session_ids(payload if isinstance(payload, dict) else {}):
        data = _read_fence(_fence_path(root, session_id), now)
        if data is not None and data.get("session_id") == session_id:
            return data
    return None


def _raise_fence(root, run, now):
    """Fence the session of a forked run that just ended, until its deadline (lock held)."""
    path = _fence_path(root, run.get("session_id"))
    if path is None or not now < run["until"]:
        return
    jsonio.write_json_atomic(path, {"session_id": run["session_id"], "run_id": run["run_id"],
                                    "parent_run_id": run["parent_run_id"], "until": run["until"], "ts": now})


def _release_fence(root, session_id, now):
    """The user typed in this session: lift its fence and record it on the run (lock held)."""
    path = _fence_path(root, session_id)
    data = _read_fence(path, now)
    if data is None or data.get("session_id") != session_id:
        return
    os.unlink(str(path))
    run_id = str(data.get("run_id"))
    run = _read_run(runs_dir(root) / run_id) if _RUN_ID.match(run_id) else None
    if run is not None:
        run["fence_released_at"] = now
        _write_run(runs_dir(root) / run_id, run)


def _finish(root, run_dir, run, reason, now):
    # A forked run that ends leaves its session fenced until its deadline, unless the user is already there (the run
    # is paused). Raised before the record changes, so no moment has the run ended and the session free.
    if run.get("parent_run_id") and run["status"] != "paused-by-user":
        try:
            _raise_fence(root, run, now)
        except (OSError, DevteamError, KeyError, TypeError, ValueError):
            pass  # ending a run must succeed
    run["status"] = "ended"
    run["end_reason"] = reason
    run["ended_at"] = now
    _write_run(run_dir, run)
    from . import autopilot_delegation
    autopilot_delegation.on_run_finished(root, run_dir, run, reason, now)
    return _queue_finished(root, run, now)


def end(root, reason="done", now=None, run_id=None, where=None):
    """End the current run and queue ``autopilot.finished``. Returns ``{"run": …, "notified": bool}``."""
    _require_bound(root)
    now = _now() if now is None else now
    _enum(reason, END_REASONS, "--reason")
    with _lock(root):
        run_dir, run = _need_run(root, run_id, where, now=now)
        notified = _finish(root, run_dir, run, reason, now)
    return {"run": run, "notified": notified}


def revoke_orchestration_runs(root, orchestration_id, sprint_ids=(), now=None):
    """End active local-only child runs after the consent record has been revoked."""
    now = _now() if now is None else now
    targets = set(sprint_ids or ())
    ended = []
    with _lock(root):
        for run_dir, run in _live_runs(root, now, every=True):
            if run.get("orchestration_id") != orchestration_id:
                continue
            if targets and run.get("sprint_id") not in targets:
                continue
            _finish(root, run_dir, run, "stopped", now)
            ended.append(run["run_id"])
    return ended


# ── push, merge and draft-pr: the only ways a run delivers ──────────────────
#
# While a run is active the PreToolUse guard denies every shell command that names push, merge, publish,
# deploy, release, upload or update-ref (``scripts/lib/autopilot_guard.py``). These three subcommands are
# the exception it lets through, and each one does exactly one narrow thing, checked here: push only the
# run branch to its own name, merge only into the run branch, open only a draft PR. None of them merges a
# PR, pushes the base branch or forces anything. Each logs an ``action`` entry for the morning review.


#: Config injected or redirected through the environment would change where a push goes, or what runs
#: during it, without touching any file the run watches: dropped, and the system file is not read.
_GIT_CONFIG_ENV = re.compile(r"^GIT_CONFIG_(?:COUNT|PARAMETERS|KEY_\d+|VALUE_\d+|GLOBAL|SYSTEM)$")


#: git's own messages are parsed (``CONFLICT (...)``) and quoted (``stderr_tail``): pinned to the C locale so a
#: translated install reads the same as any other.
_GIT_LOCALE = {"LC_ALL": "C", "LANGUAGE": "C"}


def _git_run(cwd, *args, timeout=300):
    env = {k: v for k, v in os.environ.items() if k not in project._GIT_ENV_OVERRIDES and not _GIT_CONFIG_ENV.match(k)}
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    env.update(_GIT_LOCALE)
    try:
        done = subprocess.run(["git", "-C", str(cwd)] + list(args), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              stdin=subprocess.DEVNULL, env=env, timeout=timeout, check=False)
    except (OSError, subprocess.SubprocessError) as exc:
        return 1, "", str(exc)
    return done.returncode, done.stdout.decode("utf-8", "replace"), done.stderr.decode("utf-8", "replace")


def _plain_run(cwd, *args):
    """``git -C cwd <args>`` in the plain environment the non-delivery reads use (``project.git_lines``): the user's
    system, global and repository config all apply."""
    env = {k: v for k, v in os.environ.items() if k not in project._GIT_ENV_OVERRIDES}
    env.update(_GIT_LOCALE)
    try:
        done = subprocess.run(["git", "-C", str(cwd)] + list(args), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              stdin=subprocess.DEVNULL, env=env, timeout=30, check=False)
    except (OSError, subprocess.SubprocessError) as exc:
        return 1, "", str(exc)
    return done.returncode, done.stdout.decode("utf-8", "replace"), done.stderr.decode("utf-8", "replace")


def _plain_git(cwd):
    """``rev-parse --git-dir`` in the plain environment."""
    return _plain_run(cwd, "rev-parse", "--git-dir")


#: The line-ending settings the user's git applies when it compares a worktree with the index (``status``, which
#: ``_dirty`` uses) and when a merge writes files. Git for Windows' installer sets ``core.autocrlf=true`` in the SYSTEM
#: config, which the delivery environment does not read: without it a CRLF worktree file looks modified against its LF
#: index entry and the merge refuses ("Please commit your changes or stash them"). Only these known values are forwarded.
_LINE_ENDING_VALUES = {"core.autocrlf": ("true", "false", "input"), "core.eol": ("lf", "crlf", "native")}


def _line_ending_flags(cwd):
    """``["-c", "core.autocrlf=<v>", ...]`` for the line-ending settings the user's own git resolves in ``cwd``
    (system, global and repository config), each only when it is one of git's known values. ``core.autocrlf`` also
    takes git's boolean synonyms (``yes``, ``on``, ``1``, a bare key): git itself normalises those
    (``--type=bool``), so what is forwarded is still only ``true``, ``false`` or ``input``."""
    flags = []
    for key, allowed in _LINE_ENDING_VALUES.items():
        code, out, _err = _plain_run(cwd, "config", "--get", key)
        if code != 0:
            continue
        value = out.strip().lower()
        if key == "core.autocrlf" and value != "input":
            code, out, _err = _plain_run(cwd, "config", "--type=bool", "--get", key)
            value = out.strip().lower() if code == 0 else ""
        if value in allowed:
            flags += ["-c", "{}={}".format(key, value)]
    return flags


def _refuse_if_git_fails(cwd):
    """Refuse with ``git_failed`` and git's own error when git cannot read the repository at ``cwd``, in the
    delivery environment or the plain one: a broken config is then reported as that, not as an unresolved base
    branch or a missing run branch."""
    for code, _out, err in (_git_run(cwd, "rev-parse", "--git-dir", timeout=30), _plain_git(cwd)):
        if code != 0:
            raise _refuse(EnvError, "git failed in {}: {}".format(cwd, _tail(err) or "no output"), "git_failed",
                          hint="Fix the git error (`fatal: bad config line` means a config file is malformed), then retry.",
                          exit_code=code, stderr_tail=_tail(err))


_URL_USERINFO = re.compile(r"://[^@/\s]+@")


def _tail(text):
    """The last three non-empty lines of git's output, one line, capped; a URL's user part (a token) is removed."""
    lines = [ln for ln in (text or "").splitlines() if ln.strip()]
    return _line(_URL_USERINFO.sub("://", " ".join(lines[-3:])), CAP_OTHER)


def _active_for_delivery(root, needs=None, run_id=None, where=None):
    """The active run, checked for the authorization ``needs`` and a run branch that is not the base."""
    with _lock(root):
        run_dir, run = _need_run(root, run_id, where, allow_paused=False)
    if needs and not run["authorizations"].get(needs.replace("-", "_")):
        raise _refuse(EnvError, "this run is not authorized to {}".format("push" if needs == "push" else "open a draft PR"),
                      "authorization_not_granted",
                      hint="Only the option the user chose before the run grants it; park this work instead.",
                      needs=needs)
    branch, base = run.get("branch") or "", run.get("base_branch") or ""
    if not branch or branch == base or branch.startswith("-"):
        raise _refuse(EnvError, "the run branch {!r} is the base branch".format(branch), "base_branch", branch=branch, base=base)
    return run_dir, run


def _refuse_delegated(root, run_dir, branch, now):
    """``child_live`` or ``delegated_head_moved`` before ``branch`` of this run is delivered (ADR-0135)."""
    from . import autopilot_delegation
    autopilot_delegation.check_branch(root, run_dir, branch, now)


def _log_action(root, run_id, question, taken, commits=(), now=None):
    """Append an ``action`` entry to run ``run_id``'s log; ``None`` when the run is gone by now."""
    now = _now() if now is None else now
    with _lock(root):
        run_dir = runs_dir(root) / run_id
        run = _read_run(run_dir)
        if run is None or run["status"] == "ended":
            return None
        entry = _blank_entry(run, _next_id(run_dir), now, "action", "agent")
        entry["question"] = _line(question, CAP_QUESTION)
        entry["taken"] = _line(taken, CAP_OTHER)
        entry["affected"]["commits"] = [c for c in commits if c][:MAX_LIST]
        _append_entry(run_dir, run, entry)
    return entry


def push(root, branch=None, now=None, run_id=None, where=None):
    """Push one run branch (default: the primary one), and only it, to the remote recorded at ``start``.

    Refused with ``remote_changed`` when the remote name or its push URL (URL rewrites applied) is not the
    one recorded, and with ``config_changed`` when the delivery config (``config_digest``) is not. Runs with no
    hooks (``core.hooksPath=/dev/null``, ``--no-verify``), no tags, the stock ``git-receive-pack`` and no
    system config. Returns ``{"pushed", "entry"}``.
    """
    _require_bound(root)
    run_dir, run = _active_for_delivery(root, "push", run_id, where)
    record = _run_branch(run, branch)
    branch, cwd = record["branch"], _branch_cwd(record, run, root)
    _refuse_delegated(root, run_dir, branch, now)
    _refuse_if_git_fails(cwd)
    head = _branch_head(cwd, branch)
    if not head or not _git(cwd, "rev-parse", "--verify", "-q", "refs/heads/{}".format(branch)):
        raise _refuse(EnvError, "the run branch {} does not exist".format(branch), "git_failed")
    current = _checked_remote(record, cwd)
    remote = current["remote"]
    refspec = "refs/heads/{0}:refs/heads/{0}".format(branch)
    # --receive-pack wins over every remote.<r>.receivepack (git keeps the first config value it reads).
    code, _out, err = _git_run(cwd, "-c", "core.hooksPath=/dev/null", "push", "--no-verify", "--no-follow-tags",
                               "--receive-pack=git-receive-pack", remote, refspec)
    if code != 0:
        raise _refuse(EnvError, "git push of {} to {} failed: {}".format(branch, remote, _tail(err) or "no output"),
                      "git_failed", remote=remote, branch=branch)
    entry = _log_action(root, run["run_id"], "Push the run branch {} to {}".format(branch, remote),
                        "pushed {} ({})".format(refspec, head[:12]), commits=[head], now=now)
    return {"pushed": {"remote": remote, "branch": branch, "refspec": refspec, "head": head,
                       "push_url": current["push_url"]}, "entry": entry}


#: What a failed merge's follow-up reads get: longer than a plain read, because a loaded machine (a Windows runner
#: with a scanner on every file) can take more than 30 s to answer, and a timeout there must not hide a conflict.
POST_MERGE_TIMEOUT = 120

_CONFLICT_IN = re.compile(r"^CONFLICT \([^)]*\):.*?[Mm]erge conflict in (?P<path>.+?)\s*$")
_CONFLICT_DELETED = re.compile(r"^CONFLICT \([^)]*\): (?P<path>.+?) (?:deleted|renamed|added|modified) in ")


def _unmerged(cwd, out, err, flags=()):
    """``(files, conflicted)`` of a failed merge, from every signal git gives: the unmerged index entries
    (``diff --diff-filter=U``, ``ls-files -u``) and the ``CONFLICT (...)`` lines of the merge's own output.
    ``conflicted`` is true when any of them says conflict, even if no path could be read."""
    found, conflicted = [], False
    code, diff, _e = _git_run(cwd, *flags, "-c", "core.quotePath=false", "diff", "--name-only", "--diff-filter=U",
                              timeout=POST_MERGE_TIMEOUT)
    if code == 0:
        found += [f.strip() for f in diff.splitlines() if f.strip()]
    code, staged, _e = _git_run(cwd, *flags, "-c", "core.quotePath=false", "ls-files", "-u", timeout=POST_MERGE_TIMEOUT)
    if code == 0:
        found += [ln.split("\t", 1)[1].strip() for ln in staged.splitlines() if "\t" in ln]
    for text in (out, err):
        for ln in (text or "").splitlines():
            ln = ln.strip()
            if ln.startswith("CONFLICT ("):
                conflicted = True
                match = _CONFLICT_IN.match(ln) or _CONFLICT_DELETED.match(ln)
                if match:
                    found.append(match.group("path"))
    files = list(dict.fromkeys(found))
    return files, conflicted or bool(files)


def merge(root, source, branch=None, now=None, run_id=None, where=None):
    """Merge ``source`` into one run branch, in the worktree that has it checked out; never the base.

    The branch is ``branch``, else the one checked out at ``root`` when it is a run branch, else the
    primary one when the run has only one (``not_run_branch`` otherwise). Runs with no hooks. Refused on a
    dirty worktree; a failed merge is aborted, with the unmerged files in
    ``details.files`` (``merge_conflict``) or, when there are none, ``git_failed``. Returns ``{"merged", "entry"}``.
    """
    _require_bound(root)
    if not isinstance(source, str) or not source.strip() or source.startswith("-"):
        raise UsageError("merge takes a branch name, got {!r}".format(source))
    source = source.strip()
    run_dir, run = _active_for_delivery(root, None, run_id, where)
    if run.get("parent_run_id"):
        raise _refuse(EnvError, "a forked sprint run does not merge", "child_run",
                      hint="Commit on the delegated branch and report to the parent.", run_id=run["run_id"])
    lines = _git(root, "symbolic-ref", "--short", "-q", "HEAD")
    here = lines[0].strip() if lines else ""
    records = run_branches(run)
    if branch is None and here in {r["branch"] for r in records}:
        branch = here
    elif branch is None and len(records) > 1:
        raise _refuse(EnvError, "this run has {} branches: name the one to merge into".format(len(records)), "not_run_branch",
                      hint="Pass --branch, or --path pointing at the worktree that has the run branch checked out.",
                      branch=None, target=here or None, branches=[r["branch"] for r in records])
    record = _run_branch(run, branch)
    from . import autopilot_delegation
    autopilot_delegation.writable(root, run_dir, record["branch"], now)
    pinned = autopilot_delegation.check_source(root, run_dir, source, run.get("base_branch"), now)
    merging = [source] if pinned is None else ["-m", "Merge {} into {}".format(source, record["branch"]), pinned]
    cwd = root if here == record["branch"] else _branch_cwd(record, run, root)
    lines = _git(cwd, "symbolic-ref", "--short", "-q", "HEAD")
    target = lines[0].strip() if lines else ""
    if not target or target == run["base_branch"]:
        raise _refuse(EnvError, "autopilot never merges into the base branch ({})".format(run["base_branch"]), "base_branch",
                      target=target or None)
    if target != record["branch"]:
        raise _refuse(EnvError, "{} has {} checked out, not the run branch {}".format(cwd, target, record["branch"]),
                      "not_run_branch", hint="Run it with --branch, or --path pointing at the run branch's own worktree.",
                      target=target, branch=record["branch"])
    dirty = _dirty(cwd)
    if dirty:
        raise _refuse(EnvError, "{} has uncommitted changes".format(cwd), "dirty_tree",
                      hint="Commit or stash them before merging.", entries=len(dirty), branch=target)
    if not _git(cwd, "rev-parse", "--verify", "-q", "{}^{{commit}}".format(source)):
        raise UsageError("no branch or commit {!r}".format(source))
    # The same line-ending view `_dirty` has (it reads the user's full config), so a worktree it calls clean is one the
    # merge calls clean too.
    flags = _line_ending_flags(cwd)
    before = _head(cwd)
    if pinned is not None:
        autopilot_delegation.announce_merge(root, run_dir, target, before, pinned)
    code, out, err = _git_run(cwd, *flags, "-c", "core.hooksPath=/dev/null", "merge", "--no-verify", "--no-edit", *merging)
    if code != 0:
        try:
            unmerged, conflicted = _unmerged(cwd, out, err, flags)
        finally:
            _git_run(cwd, *flags, "merge", "--abort", timeout=POST_MERGE_TIMEOUT)
        files = [_line(f, CAP_OTHER) for f in unmerged[:MAX_LIST]]
        if files or conflicted:
            raise _refuse(EnvError, "merging {} into {} conflicted and was aborted: {}".format(source, target, ", ".join(files)),
                          "merge_conflict", hint="Log it with `devteam autopilot defer --kind merge-conflict` and park the step.",
                          source=source, target=target, files=files)
        raise _refuse(EnvError, "merging {} into {} failed: {}".format(source, target, _tail(err) or _tail(out) or "no output"),
                      "git_failed", source=source, target=target, files=[], exit_code=code,
                      stderr_tail=_tail(err), stdout_tail=_tail(out))
    head = _head(cwd)
    autopilot_delegation.record_merge(root, run_dir, target, before, head)
    entry = _log_action(root, run["run_id"], "Merge {} into the run branch {}".format(source, target), "merged ({})".format(head[:12]),
                        commits=[head], now=now)
    return {"merged": {"source": source, "into": target, "head": head}, "entry": entry}


def _repo_arg(record):
    host = record.get("repo_host")
    return "{}/{}".format(host, record["repo"]) if host and host.lower() != "github.com" else record["repo"]


def draft_pr(root, title=None, body=None, branch=None, now=None, run_id=None, where=None):
    """Open a draft PR of one run branch against its base with the ``gh`` recorded at ``start``; never merges.

    The repository is the one recorded for the branch (``--repo``, never ``GH_REPO``/``GH_HOST``); refused
    with ``remote_changed`` when the branch's remote no longer resolves to it and ``config_changed`` when its
    delivery config moved. Returns ``{"pr", "entry"}``.
    """
    _require_bound(root)
    run_dir, run = _active_for_delivery(root, "draft-pr", run_id, where)
    record = _run_branch(run, branch)
    _refuse_delegated(root, run_dir, record["branch"], now)
    _refuse_if_git_fails(_branch_cwd(record, run, root))
    gh = run.get("gh")
    if not gh or not os.path.isfile(str(gh)) or not os.access(str(gh), os.X_OK):
        raise _refuse(EnvError, "the GitHub CLI (gh) was not found when the run started", "gh_missing",
                      hint="Park the draft PR; the morning report lists it.")
    branch, base, cwd = record["branch"], run["base_branch"], _branch_cwd(record, run, root)
    current = _checked_remote(record, cwd)
    if not current.get("repo") or not current.get("repo_host"):
        raise _refuse(EnvError, "no hosted repository could be read from the remote of {} (a local path cannot host a PR)"
                      .format(branch), "no_remote", hint="Park the draft PR; the morning report lists it.", branch=branch)
    repo = _repo_arg(current)
    args = [str(gh), "pr", "create", "--repo", repo, "--draft", "--head={}".format(branch), "--base={}".format(base)]
    if title:
        args += ["--title={}".format(_line(title, CAP_OTHER)), "--body={}".format(_block(body or "", 4000))]
    else:
        args.append("--fill")
    env = {k: v for k, v in os.environ.items() if k not in ("GH_REPO", "GH_HOST")}
    env.update(GH_PROMPT_DISABLED="1", GIT_TERMINAL_PROMPT="0")
    try:
        done = subprocess.run(args, cwd=str(cwd), stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL,
                              env=env, timeout=120, check=False)
        code, out, err = done.returncode, done.stdout.decode("utf-8", "replace"), done.stderr.decode("utf-8", "replace")
    except (OSError, subprocess.SubprocessError) as exc:
        code, out, err = 1, "", str(exc)
    if code != 0:
        raise _refuse(EnvError, "gh pr create --draft failed: {}".format(_tail(err) or "no output"), "gh_failed")
    urls = [ln.strip() for ln in out.splitlines() if ln.strip().startswith("http")]
    url = _line(urls[-1], CAP_OTHER) if urls else ""
    entry = _log_action(root, run["run_id"], "Open a draft PR of {} against {}".format(branch, base), "opened {}".format(url or "a draft PR"),
                        now=now)
    return {"pr": {"url": url, "head": branch, "base": base, "draft": True, "repo": repo}, "entry": entry}


# ── stop-check and prime ────────────────────────────────────────────────────


def _settled(run):
    return sum(1 for s in run["steps"] if s["status"] in SETTLED)


def _run_cwd(run, root):
    for candidate in (run.get("worktree"), run.get("project_root")):
        if candidate and os.path.isdir(str(candidate)):
            return candidate
    return root


def _progress_marks(run_dir, run, cwd):
    """What counts as progress, as of now: each run branch's commit, the commits recorded with
    ``step --commit`` (any sprint worktree's), the steps ever settled and the entries the agent wrote.
    Hook-logged entries do not count: a run that only gets its questions denied is not moving. Settled
    steps are a high-water mark (``settled_ever``): a step flipped back to running and settled again is
    not new progress."""
    agent = sum(1 for e in read_entries(run_dir) if e.get("source") == "agent")
    commits = sum(len(s["commits"]) for s in run["steps"])
    settled = {s["id"] for s in run["steps"] if s["status"] in SETTLED}
    heads = {r["branch"]: _branch_head(_branch_cwd(r, run, cwd), r["branch"]) for r in run_branches(run)}
    return {"last_head": _branch_head(cwd, run.get("branch")), "last_step_commits": commits,
            "last_settled": len(settled), "last_agent_decisions": agent,
            "settled_ever": sorted(settled | set(run["counters"].get("settled_ever") or ())), "last_heads": heads}


def _mark_progress_seen(run_dir, run, cwd):
    counters = run["counters"]
    counters.update(_progress_marks(run_dir, run, cwd))
    counters["settled_seen"] = len(counters["settled_ever"])
    counters["last_decisions"] = counters.get("decisions", 0)


def _progressed(run_dir, run, cwd):
    """Whether the run moved since the last Stop, and record what it is at now."""
    counters, marks = run["counters"], _progress_marks(run_dir, run, cwd)
    moved = (marks["last_head"] != counters.get("last_head")
             or any(head != (counters.get("last_heads") or {}).get(name) for name, head in marks["last_heads"].items())
             or marks["last_step_commits"] != counters.get("last_step_commits")
             or marks["last_agent_decisions"] != counters.get("last_agent_decisions")
             or len(marks["settled_ever"]) > counters.get("settled_seen", 0))
    _mark_progress_seen(run_dir, run, cwd)
    return moved


def _continue_reason(run, now):
    counters = run["counters"]
    pending = [s for s in run["steps"] if s["status"] in ("pending", "running")]
    left = max(0, int(run["until"] - now))
    head = "[DEVTEAM:AUTOPILOT] Autopilot run {} is active ({}/{} steps settled, {}h{:02d}m left).".format(
        run["run_id"], _settled(run), len(run["steps"]), left // 3600, left % 3600 // 60)
    if pending:
        tail = " Continue with the next independent step ({}) per .dev-team-agents/skills/shared/autopilot/SKILL.md.".format(
            _line(pending[0]["title"], 80))
    else:
        tail = (" Every step is settled: write the morning report and run `devteam autopilot end`; "
                "see .dev-team-agents/skills/shared/autopilot/SKILL.md.")
    if counters["continuations"] > 0 and not pending:
        tail += " Do not stop before the run is ended."
    return head + tail


def _children_hint(run):
    return (" Forked sprints are still working: wait with `devteam autopilot children --run {} --wait` instead of "
            "stopping.".format(run["run_id"]))


def request_wait(root, session=None, now=None, run_id=None, where=None):
    """Agent-facing: record that this turn ends because it waits on a background agent or a wakeup, so the next
    Stop is allowed to end (one-shot, valid for ``WAIT_SIGNAL_TTL``). Returns ``{"run", "wait_requested_at"}``."""
    _require_bound(root)
    now = _now() if now is None else now
    with _lock(root):
        run_dir, run = _need_run(root, run_id, where, allow_paused=False, now=now)
        if session and run.get("session_id") != session:
            raise _refuse(EnvError, "this autopilot run belongs to another session", "session_mismatch",
                          hint="Only the session the run was armed in can signal that it is waiting.")
        run["counters"]["wait_requested_at"] = now
        _write_run(run_dir, run)
    return {"run": run, "wait_requested_at": now}


def _stop_gate(run, payload, now):
    """Pure: what a Stop means for ``run``. One of ``skip``, ``expired``, ``budget-exhausted``, ``waiting``,
    ``repeat`` (a second delivery of a stop already allowed as waiting), ``stalled`` (loop cap reached) or ``go``
    (continue, subject to the no-progress cap)."""
    if run is None or run["status"] != "active":
        return "skip"
    ids = _session_ids(payload)
    if ids and run.get("session_id") not in ids:
        return "skip"
    caps = run["caps"]
    if now >= run["started_at"] + caps["hard_max_hours"] * 3600:
        return "expired"
    if now >= run["until"]:
        return "budget-exhausted"
    if _repeats_waiting_stop(run, payload, now):
        return "repeat"
    if _wait_signal_fresh(run, now) or is_waiting(tasks.last_assistant_text(payload) or ""):
        return "waiting"
    if run["counters"]["continuations"] >= caps["max_continuations"]:
        return "stalled"
    return "go"


def _stop_check_unlocked(root, payload, now):
    """Read-only fallback when the run lock stays busy. Writes nothing; blocks only for the session's own run
    (a payload without a session id is never enough) when the gate says ``go``, the lock's holder is live and
    fresh (a planted or stuck lock never qualifies) and the no-progress counter plus one stays below its cap,
    as the locked path would. Continuations here are not counted and a waiting stop is not recorded."""
    age = _lock(root).holder_age()
    if age is None or not (age <= LOCKFREE_HOLDER_MAX_AGE):
        return {"block": False, "reason": ""}
    run = _resolve(root, "hook", payload=payload, now=now)[1]
    if (run is not None and _session_ids(payload) and _stop_gate(run, payload, now) == "go"
            and run["counters"]["no_progress_stops"] + 1 < run["caps"]["no_progress_stops"]):
        return {"block": True,
                "reason": _continue_reason(run, now) + " (The run lock was busy, so this check read the run without it.)"}
    return {"block": False, "reason": ""}


def _closing_reason(run):
    """One line: the opencode plugin forwards only the lines that start ``[DEVTEAM:AUTOPILOT]``."""
    if run.get("parent_run_id"):
        return ("[DEVTEAM:AUTOPILOT] Forked sprint run {0} ended ({1}) and takes no further steps. Start no new work "
                "and ask nothing: end your turn with your report for the parent run {2}.".format(
                    run["run_id"], run["end_reason"], run["parent_run_id"]))
    return ("[DEVTEAM:AUTOPILOT] Autopilot run {0} ended ({1}) and takes no further steps. The user may be away: start no "
            "new work before they answer (no file change, commit, push, merge, pull request, deploy or spawned agent). "
            "Print the morning report (`devteam autopilot report {0}`), then ask question 5 of § Next-step Questions in "
            ".dev-team-agents/skills/shared/autopilot/SKILL.md.".format(run["run_id"], run["end_reason"]))


def _end_from_stop(root, run_dir, run, payload, reason, now):
    """End ``run`` from a Stop and give its own session one closing turn (ADR-0089). The record is ``ended``
    before the block is returned, so a later or repeated delivery finds no live run and never blocks again. A
    run of an orchestration is not blocked (its root session asks), nor is a Stop that names no session."""
    _finish(root, run_dir, run, reason, now)
    # A forked run ended before its deadline is fenced, and a fenced session is never continued.
    if (run.get("orchestration_id") or run.get("session_id") not in _session_ids(payload)
            or fence(root, payload, now) is not None):
        return {"block": False, "reason": ""}
    return {"block": True, "reason": _closing_reason(run)}


def stop_check(root, payload, now=None):
    """Hook-only: whether a Stop must give the session one more turn: to continue the run or, once, to close a
    run this Stop ended. Returns ``{"block": bool, "reason": str}``."""
    result = {"block": False, "reason": ""}
    try:
        if not isinstance(payload, dict) or not _bound(root):
            return result
        now = _now() if now is None else now
        # A fenced session is never continued, and never stands in for the run of the worktree it sits in.
        if fence(root, payload, now) is not None:
            return result
        try:
            guard = _lock(root, HOOK_LOCK_TIMEOUT).acquire()
        except ConflictError:
            return _stop_check_unlocked(root, payload, now)
        try:
            run_dir, run = _resolve(root, "hook", payload=payload, now=now)
            gate = _stop_gate(run, payload, now)
            if gate == "skip":
                return result
            caps, counters = run["caps"], run["counters"]
            if gate in ("expired", "budget-exhausted"):
                return _end_from_stop(root, run_dir, run, payload, gate, now)
            if gate == "repeat":
                counters["last_waiting_fp"] = ""
                _write_run(run_dir, run)
                return result
            if gate == "waiting":
                _note_waiting(run, now, payload)
                counters.pop("wait_requested_at", None)
                _write_run(run_dir, run)
                return result
            if gate == "stalled":
                return _end_from_stop(root, run_dir, run, payload, "stalled", now)
            from . import autopilot_delegation
            waits_on = autopilot_delegation.live_children(root, run_dir, now)
            if _progressed(run_dir, run, _run_cwd(run, root)):
                _progress(run, now)
            elif not waits_on:
                # A parent with live children is not stalled: ending it would stop them. The loop cap still holds.
                counters["no_progress_stops"] += 1
                if counters["no_progress_stops"] >= caps["no_progress_stops"]:
                    return _end_from_stop(root, run_dir, run, payload, "stalled", now)
            counters["continuations"] += 1
            counters["last_stop"] = "continued"
            _write_run(run_dir, run)
            result.update(block=True, reason=_continue_reason(run, now) + (_children_hint(run) if waits_on else ""))
        finally:
            guard.release()
    except (DevteamError, OSError, ValueError, TypeError, KeyError, AttributeError, ArithmeticError):
        result.update(block=False, reason="")
    return result


def prime(root, payload=None, now=None):
    """Hook-facing: up to five lines re-priming a session after compaction or resume. Returns ``{"active", "lines"}``."""
    result = {"active": False, "lines": [], "run_id": None}
    try:
        if not _bound(root):
            return result
        now = _now() if now is None else now
        run = hook_run(root, payload, now=now)
        if run is None:
            return result
        pending = [s for s in run["steps"] if s["status"] in ("pending", "running")]
        lines = [
            "[DEVTEAM:AUTOPILOT] Run {} is active until {} on branch {} ({} decision(s) logged, {}/{} steps settled).".format(
                run["run_id"], _hhmm(run["until"]), run["branch"], run["counters"]["decisions"], _settled(run), len(run["steps"])),
            "Pass `--run {}` on every `devteam autopilot` call: several runs can be live in this project.".format(run["run_id"]),
            "Never ask: classify, take the policy action, and log with `devteam autopilot defer`; see .dev-team-agents/skills/shared/autopilot/SKILL.md.",
            "Push, merge, publish and deploy stay denied unless authorized (push: {}, draft PR: {}).".format(
                "yes" if run["authorizations"]["push"] else "no", "yes" if run["authorizations"]["draft_pr"] else "no"),
        ]
        lines.append("Next step: {} ({}).".format(_line(pending[0]["title"], 80), pending[0]["id"]) if pending
                     else "Every step is settled: write the morning report and run `devteam autopilot end`.")
        result.update(active=True, lines=lines[:5], run_id=run["run_id"])
    except (DevteamError, OSError, ValueError, TypeError, KeyError, AttributeError):
        result.update(active=False, lines=[], run_id=None)
    return result


# ── reads ───────────────────────────────────────────────────────────────────


def status(root, run_id=None, where=None):
    """``{"run", "runs"}``: ``runs`` is every live run (newest first); ``run`` the one ``--run`` or the worktree at
    ``where`` names, else the single or newest live one, else ``None``."""
    if not _bound(root):
        return {"run": None, "runs": []}
    try:
        with _lock(root, HOOK_LOCK_TIMEOUT):
            _live_runs(root, expire=True, every=True)
    except (DevteamError, OSError):
        pass
    live = _live_runs(root)
    runs = [run for _d, run in live]
    if run_id:
        picked = _find(root, run_id)[1]
    else:
        near = _by_worktree(live, where or root)
        picked = near[0][1] if near else (runs[0] if runs else None)
    body = {"run": picked, "runs": runs}
    if picked is not None:
        from . import autopilot_delegation
        forked = autopilot_delegation.rows(root, runs_dir(root) / picked["run_id"])
        if forked:
            body["children"] = forked
    return body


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
    counters = _dict(run.get("counters"))
    stops = counters.get("waiting_stops")
    last_at = counters.get("last_waiting_at")
    waiting = {"stops": stops if isinstance(stops, int) and stops > 0 else 0,
               "last_at": last_at if isinstance(last_at, str) else None,
               "idle": run.get("status") == "active" and counters.get("last_stop") == "waiting"}
    return {"steps": steps, "decisions": {"class": classes, "status": statuses}, "parked": parked, "commits": commits,
            "waiting": waiting}


def report(root, run_id=None, where=None):
    """``{run, summary, decisions}`` for a run (default: the live one, else the newest)."""
    _require_bound(root)
    if run_id is None:
        run_dir, run = _resolve(root, "agent", where=where) if _live_runs(root) else (None, None)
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
    body = {"run": run, "summary": _summary(run, entries), "decisions": entries}
    from . import autopilot_delegation
    forked = autopilot_delegation.rows(root, run_dir)
    if forked:
        body["children"] = forked
    return body


def _when(epoch):
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(epoch)) if isinstance(epoch, (int, float)) else "-"


def _safe(text):
    """Text of the record as Markdown that no reader takes for a marker: an HTML comment such as
    ``<!-- autopilot: waiting -->``, a link reference definition such as ``[//]: # (autopilot: waiting)`` or a
    ``[DEVTEAM:…]`` hook line is shown, never acted on."""
    return str(text).replace("<!--", "&lt;!--").replace("[//]:", "&#91;//]:").replace("[DEVTEAM:", "&#91;DEVTEAM:")


def _cell(text):
    return _safe(text).replace("|", "\\|")


def render_report(body):
    """The morning report in Markdown, from the record alone. Every recorded text passes ``_safe``."""
    run, summary, entries = body["run"], body["summary"], body["decisions"]
    s = _safe
    lines = ["# Autopilot report — {}".format(s(run["run_id"])), "",
             "- Command: `{}` ({}) on branch `{}` (base `{}`)".format(s(run["command"]), s(run["provider"]), s(run["branch"]),
                                                                  s(run["base_branch"])),
             "- Window: {} to {} — {}{}".format(_when(run["started_at"]), _when(run.get("ended_at") or run["until"]), s(run["status"]),
                                              " ({})".format(s(run["end_reason"])) if run.get("end_reason") else ""),
             "- Plan: `{}`".format(s(run["plan"]["path"])),
             "- Decisions logged: {} — to review: {}".format(len(entries), sum(1 for e in entries if e.get("status") == "open")),
             "", "## Steps", "", "| # | Step | Status | Commits |", "|---|---|---|---|"]
    waiting = _dict(summary.get("waiting"))
    if waiting.get("stops"):
        extra = ["- Waiting stops: {}, last at {}".format(waiting["stops"], s((waiting.get("last_at") or "")[11:16] or "-"))]
        if waiting.get("idle"):
            extra.append("- Idle since {} on the waiting marker".format(s((waiting.get("last_at") or "")[11:16] or "-")))
        at = lines.index("## Steps") - 1
        lines[at:at] = extra
    for item in run["steps"]:
        lines.append("| {} | {} | {} | {} |".format(_cell(item["id"]), _cell(item["title"]), _cell(item["status"]),
                                                   _cell(", ".join(c[:9] for c in item["commits"]) or "-")))
    if summary["parked"]:
        lines += ["", "## Parked work", ""]
        lines += ["- Step {} — {} (see {})".format(s(p["id"]), s(p["title"]), s(", ".join(p["parked_by"]) or "no entry"))
                  for p in summary["parked"]]
    if body.get("children"):
        lines += ["", "## Forked sprints", "", "| Sprint | Branch | State | Result | Run | Head | Parked | Decisions |",
                  "|---|---|---|---|---|---|---|---|"]
        lines += ["| {} |".format(" | ".join(_cell(value or "-") for value in (
            c["sprint"], c["branch"], c["state"], " — ".join(x for x in (c["result"], c["detail"]) if x),
            c["child_run_id"], (c["head_end"] or "")[:9], len(c["parked"]), c["decisions"]))) for c in body["children"]]
        lines.append("")
        lines.append("Each forked run has its own decisions: `devteam autopilot report <run>`.")
    order = {"C": 0, None: 1, "B": 2, "A": 3}
    shown = sorted(entries, key=lambda e: (e.get("status") != "open", order.get(e.get("class"), 1), e["id"]))
    lines += ["", "## Decisions", ""]
    if not shown:
        lines.append("None.")
    for entry in shown:
        lines += ["### {} — class {} — {} ({})".format(s(entry["id"]), s(entry.get("class") or "unclassified"), s(entry["kind"]),
                                                     s(entry["status"])),
                  "", "- Question: {}".format(s(entry["question"]))]
        for key, label in (("taken", "Taken"), ("confidence", "Confidence"), ("reversibility", "Reversibility"),
                           ("revert", "Revert"), ("searched", "Searched")):
            if entry.get(key):
                lines.append("- {}: {}".format(label, s(entry[key])))
        if entry.get("blocks"):
            lines.append("- Blocks steps: {}".format(s(", ".join(entry["blocks"]))))
        if entry.get("resolution"):
            lines.append("- Resolution: {}".format(s(entry["resolution"])))
        lines.append("")
    return "\n".join(lines)
