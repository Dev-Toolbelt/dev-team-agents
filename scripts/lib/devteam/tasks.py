"""The task board: per-session records hooks write and the CLI derives state from.

Why this exists (ADR-0018). Agents keep a todo list through their provider's native tool
(Claude Code `TodoWrite` / `TaskCreate` / `TaskUpdate`, Codex `update_plan`, opencode
`todowrite`). A hook captures every call into one record per session, so the desktop app
can show what is pending, in progress and done across every bound project.

One file per session, ``<state-dir>/task-board/<session-key>.json``, in the project's
machine-local state directory (ADR-0013). Per session, not per project, so two sessions
never contend for one lock. Written only by :func:`record` and :func:`mark`, under a
per-session lock and atomically; **never deleted** by anything here (No-Destruction Rule).

Everything a reader wants beyond the raw record — the session's status, a task's column,
stale/abandoned flags, time per status — is **derived on read**, never stored: a stored
"stale" would be wrong the moment the clock moved.

The hook payload shapes of `TodoWrite` and `Task*` are not publicly documented, so every
normalizer is defensive: unknown keys are ignored, and a payload that cannot be read is a
no-op, never an error.
"""

from __future__ import annotations

import collections
import copy
import datetime
import hashlib
import html
import json
import os
import re
import shlex
import signal
import stat
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import branch_overlap, console, jsonio, lock, paths, pr_refs, project, review_triggers
from .errors import ConflictError, DevteamError
from .shellwords import shell_words

SCHEMA = 1
TASKS_DIR = "task-board"
HISTORY_CAP = 50
#: Most PR/MR marks, issue references and observed merges one session record keeps (ADR-0018,
#: PR/MR Created amendment): a runaway loop must not grow a record without bound.
MAX_PRS = 20
MAX_REFS = 50
MAX_MERGES = 50
#: Most tasks one session record keeps. Past it the oldest *removed* tasks go first (:func:`_cap_tasks`);
#: an open task is never dropped, so a list that is genuinely longer than this still reads whole.
MAX_TASKS = 200

PROVIDERS = ("claude", "codex", "opencode")
STATUSES = ("pending", "in_progress", "completed", "cancelled")
MAIN_OWNER = "main"

DEFAULT_STALE_AFTER = 3600
DEFAULT_ENDED_AFTER = 6 * 3600
#: The shorter default for an idle session with nothing running (:func:`_session_status`).
IDLE_ENDED_AFTER = 3 * 3600
#: A review window still waiting on an agent this long after its last activity is settled as
#: unread instead of being joined: a lost result must not wedge the column forever.
PENDING_MAX_AGE = 6 * 3600

#: Per-provider command that reopens a session; emitted as `resume_command` in the `tasks` JSON contract.
RESUME = {
    "claude": "claude --resume",
    "codex": "codex resume",
    "opencode": "opencode --session",
}

_CLAUDE_TOOLS = ("TodoWrite", "TaskCreate", "TaskUpdate")
_CLAUDE_AGENT_TOOLS = ("Agent", "Task")
_CODEX_AGENT_TOOLS = ("spawn_agent", "wait_agent", "close_agent")
#: Codex 0.160 sends its collaboration tools as the namespace glued to the name, no separator
#: (``collaborationspawn_agent``); older builds and the docs write ``collaboration.spawn_agent``.
_CODEX_NAMESPACE = "collaboration"
#: Codex's own subagent lifecycle events. Claude Code's agent spawns arrive as `Agent`/`Task` tool calls
#: instead and opencode has no such event, so only Codex is given these (`_normalize_subagent`).
_SUBAGENT_EVENTS = ("SubagentStart", "SubagentStop")
#: A space-free token this long is an encrypted payload, not prose: a readable description has spaces.
_OPAQUE_MESSAGE_RE = re.compile(r"^[A-Za-z0-9_=-]{40,}$")
#: Longest first line of a Codex spawn message kept as a task's description.
AGENT_TEXT = 120
PLAN_STEP_RE = re.compile(r"^Step \d+:")

#: The one card a session's own work lands on when no plan step or agent covers it.
DIRECT_CONTENT = "Direct work"
#: Turns kept on that card, oldest dropped first.
DIRECT_TURNS_CAP = 20
#: Longest prompt excerpt kept per turn.
DIRECT_EXCERPT = 100
#: The tools that change something by definition, per provider; a shell call is read by
#: :func:`writes` first. Codex names come from its source, like ``update_plan`` (ADR-0018).
_DIRECT_EDIT_TOOLS = {
    "claude": ("Edit", "Write", "MultiEdit", "NotebookEdit"),
    "codex": ("apply_patch",),
    "opencode": ("edit", "write", "patch", "multiedit"),
}
_DIRECT_SHELL_TOOLS = {"claude": ("Bash",), "codex": ("Bash", "shell", "exec_command"), "opencode": ("bash",)}
#: Tools that are never the session's own work: the todo tools that read or drive a list of
#: their own (the ones that write it are recorded as native tasks before this is consulted).
_DIRECT_SKIP_TOOLS = ("TaskList", "TaskGet", "TaskOutput", "TaskStop", "todoread")
_SAFE_KEY = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


# ── session key ──────────────────────────────────────────────────────────────


def session_key(session_id):
    """A filename for ``session_id``, or ``None`` when the id must be refused.

    Path separators, NUL and dot-only names are refused outright — the id comes from a
    hook payload and becomes a path. Any other odd character is replaced and a digest
    appended, so two different ids never share a file.
    """
    if not isinstance(session_id, str) or not session_id or len(session_id) > 256:
        return None
    if "/" in session_id or "\\" in session_id or "\0" in session_id:
        return None
    if session_id in (".", ".."):
        return None
    if _SAFE_KEY.match(session_id):
        return session_id
    cleaned = re.sub(r"[^A-Za-z0-9._-]", "_", session_id).lstrip(".-_") or "session"
    digest = hashlib.sha1(session_id.encode("utf-8", "replace")).hexdigest()[:12]
    return "{}-{}".format(cleaned[:64], digest)


def tasks_dir(root, project_id=None):
    return Path(project.state_dir(root, project_id)) / TASKS_DIR


def record_path(root, project_id, session_id):
    key = session_key(session_id)
    if key is None:
        return None
    return tasks_dir(root, project_id) / "{}.json".format(key)


# ── payload normalizers ──────────────────────────────────────────────────────


def _text(value):
    return value.strip() if isinstance(value, str) else ""


#: Longest task text a record keeps — the bound the app already cuts to (`MAX_TASK_TEXT` in
#: `app/src/cli/operations.ts`), so nothing shown is lost, and every record on disk stays bounded.
MAX_TASK_TEXT = 2000


#: Raw characters :func:`_task_text` looks at: the kept text is cut to :data:`MAX_TASK_TEXT` after
#: whitespace collapses, so the slack covers collapsing and a secret straddling the cut.
_TASK_TEXT_SCAN = MAX_TASK_TEXT * 4


def _task_text(text):
    # Every task text gets the excerpt's treatment: invisible characters dropped, secrets masked.
    # Cut before the work (a tool payload can be megabytes), not after.
    if not text:
        return text
    return " ".join(redact(_INVISIBLE.sub(" ", text[:_TASK_TEXT_SCAN])).split())[:MAX_TASK_TEXT].rstrip()


def norm_content(text):
    """Identity of a task with no provider id: trimmed, whitespace-collapsed, case-folded."""
    return " ".join(str(text).split()).casefold()


def norm_status(value):
    text = _text(value).lower().replace("-", "_").replace(" ", "_")
    if text in ("inprogress", "in_progress", "active", "running"):
        return "in_progress"
    if text in ("completed", "complete", "done"):
        return "completed"
    if text in ("cancelled", "canceled"):
        return "cancelled"
    return "pending"


def _dict(value):
    return value if isinstance(value, dict) else {}


def _first_text(mapping, *names):
    for name in names:
        value = _text(mapping.get(name))
        if value:
            return value
    return ""


def _id_text(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return str(value)
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def _items(raw, id_name=None, content_names=("content",)):
    """Normalized ``{id, content, status}`` items from a list, or ``None`` if unreadable."""
    if not isinstance(raw, list):
        return None
    if not raw:
        return []
    items = []
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        content = _task_text(_first_text(entry, *content_names))
        if not content:
            continue
        items.append(
            {
                "id": _id_text(entry.get(id_name)) if id_name else None,
                "content": content,
                "status": norm_status(entry.get("status")),
            }
        )
    # A non-empty list with nothing readable is a payload we misunderstood, not the
    # owner clearing their list: returning [] would mark every task removed.
    return items or None


def _created_id(payload):
    """The id a `TaskCreate` reported, from ``tool_response`` or ``tool_output``.

    Either may be an object (``{"task": {"id": "3"}}``, ``{"id": 3}``) or a string
    (``Task #3 created successfully: …``); both spellings are looked up, in that order.
    """
    for name in ("tool_response", "tool_output"):
        found = _find_id(payload.get(name), 0)
        if found:
            return found
    return None


def _find_id(value, depth):
    if depth > 3:
        return None
    if isinstance(value, dict):
        for name in ("id", "taskId", "task_id"):
            found = _id_text(value.get(name))
            if found:
                return found
        for name in ("task", "result", "data", "output"):
            found = _find_id(value.get(name), depth + 1)
            if found:
                return found
        return None
    if isinstance(value, str):
        match = re.match(r"\s*Task #(\w+)", value) or re.search(r"\bTask #(\w+) created", value)
        return match.group(1) if match else None
    if isinstance(value, list):
        for entry in value[:5]:
            found = _find_id(entry, depth + 1)
            if found:
                return found
    return None


def _json_objects(value):
    """Dicts in ``value``: itself, or any string inside it that parses as a JSON object."""
    if isinstance(value, dict):
        yield value
    for text in review_triggers._strings(value):
        if text.lstrip().startswith("{"):
            try:
                found = json.loads(text)
            except ValueError:
                continue
            if isinstance(found, dict):
                yield found


def codex_tool(tool_name):
    """The bare tool name of ``tool_name``: the last dotted segment, and for the one known Codex
    namespace also the glued form (``collaborationspawn_agent`` -> ``spawn_agent``).

    Any other prefix is left as it is, so ``foospawn_agent`` names no Codex tool.
    """
    last = tool_name.split(".")[-1] if isinstance(tool_name, str) else ""
    rest = last[len(_CODEX_NAMESPACE):] if last.startswith(_CODEX_NAMESPACE) else ""
    return rest if rest in _CODEX_AGENT_TOOLS else last


def _spawned_agent_id(response):
    """The agent id a Codex ``spawn_agent`` answered with, else ``""``."""
    for found in _json_objects(response):
        ident = _id_text(found.get("agent_id") or found.get("agentId"))
        if ident:
            return ident if _SAFE_KEY.fullmatch(ident) else ""
    return ""


#: A Codex multi-agent v2 task path, as `spawn_agent` answers it and a `FINAL_ANSWER` names its author.
_TASK_PATH = re.compile(r"^/[A-Za-z0-9_./-]{1,200}$")


def _spawned_task_path(response):
    """The task path a Codex multi-agent v2 ``spawn_agent`` answered with (``/root/<name>``), else ``""``.

    v2 answers ``{"task_name": …}`` and no agent id; the agent's end then reaches only the parent's
    rollout, as a ``FINAL_ANSWER`` message (:func:`_scan_codex_v2`).
    """
    for found in _json_objects(response):
        name = found.get("task_name")
        if isinstance(name, str) and _TASK_PATH.match(name) and ".." not in name:
            return name
    return ""


#: Codex's final agent states (`AgentStatus`, snake_case) -> (task status, failed).
_WAIT_FINAL = {
    "completed": ("completed", False),
    "errored": ("cancelled", True),
    "not_found": ("cancelled", True),
    "shutdown": ("cancelled", False),
}


def _wait_entries(response):
    """``[(agent id, state, status, failed)]`` for every agent a Codex ``wait_agent`` reports as finished."""
    out = []
    for found in _json_objects(response):
        statuses = found.get("status")
        if not isinstance(statuses, dict):
            continue
        for ident, state in statuses.items():
            if not _SAFE_KEY.fullmatch(str(ident)):
                continue
            if isinstance(state, str):
                word = state
            elif isinstance(state, dict) and len(state) == 1:
                word = next(iter(state))
            else:
                word = None
            if isinstance(word, str) and word in _WAIT_FINAL:
                out.append((str(ident), state) + _WAIT_FINAL[word])
        if out:
            break
    return out


def _wait_results(response):
    """``[(agent id, status, failed)]`` for every agent a Codex ``wait_agent`` reports as finished."""
    return [(ident, status, failed) for ident, _, status, failed in _wait_entries(response)]


def _wait_reports(response):
    """``[(slot id, marker or None)]``: each finished agent of a ``wait_agent`` with the review marker
    of its own report. A worker's report carries none."""
    out = []
    for ident, state, _, _ in _wait_entries(response):
        found = review_triggers.markers(state)
        out.append(("{}{}".format(_SUBAGENT_SLOT, ident), found[-1] if found else None))
    return out


def _result_agent_id(payload):
    """The runtime agent id a Claude ``Agent`` result names (``agentId``), else ``""``."""
    for found in _json_objects(payload.get("tool_response") or payload.get("tool_output")):
        ident = _id_text(found.get("agentId"))
        if ident:
            return ident
    return ""


def _agent_text(provider, name, inp):
    """``<agent>: <description>``; the agent's name alone when the call has no description."""
    if provider == "codex":
        described = _text(inp.get("task_name"))
        if described.startswith("/root/"):
            described = described[len("/root/"):]
        if not described:
            lines = _text(inp.get("message")).splitlines()
            described = lines[0].strip()[:AGENT_TEXT] if lines else ""
            # Codex encrypts a spawn's message: an opaque token is not a description.
            if described.startswith("gAAAA") or (" " not in described and _OPAQUE_MESSAGE_RE.match(described)):
                described = ""
    else:
        described = _text(inp.get("description"))
    return _task_text("{}: {}".format(name, described) if described else name)


def _agent_op(payload, provider, bare):
    """The op an agent spawn, its result, its failure or a Codex wait stands for, else ``None``.

    Review/QA agents and the provider's built-in agents are not tasks (their effect is the review
    window, or none). ``agent_wait`` carries no name: it settles whichever tasks it reports.
    """
    tool_input = _dict(payload.get("tool_input"))
    inp = tool_input or _dict(payload.get("args"))
    if bare == "wait_agent":
        results = _wait_results(payload.get("tool_response"))
        return ("agent_wait", results) if results else None
    if bare == "close_agent":
        # An agent the session closed ahead of its result will never report one.
        ident = _id_text(inp.get("target") or inp.get("id") or inp.get("agent_id"))
        return ("agent_wait", [(ident, "cancelled", False)]) if ident else None
    name = review_triggers.spawn_name(_first_text(inp, "subagent_type", "agent_type"))
    if not name or review_triggers.agent_name(name) or review_triggers.is_builtin(provider, name):
        return None
    use_id = _first_text(payload, "tool_use_id", "toolUseId")
    transcript = _first_text(payload, "transcript_path")
    event = _text(payload.get("hook_event_name"))
    failed = event == "PostToolUseFailure"
    after = failed or event == "PostToolUse" or any(k in payload for k in ("output", "tool_response", "tool_output"))
    background = inp.get("run_in_background") is True
    if not after:
        return ("agent_spawn", {
            "id": use_id, "agent": name, "content": _agent_text(provider, name, inp),
            "background": background, "transcript": transcript,
        })
    if failed:
        return ("agent_end", {"id": use_id, "agent": name, "status": "cancelled", "failed": True})
    if bare == "spawn_agent":
        ref = _spawned_agent_id(payload.get("tool_response")) or _spawned_task_path(payload.get("tool_response"))
        if ref:
            return ("agent_ref", {"id": use_id, "ref": ref, "transcript": transcript}) if use_id else None
        # The spawn answered with no agent id: no agent exists, and no wait can ever settle it.
        return ("agent_end", {"id": use_id, "agent": name, "status": "cancelled", "failed": True})
    runtime_id = _result_agent_id(payload) if provider == "claude" else ""
    if background or _async_launch(payload):
        return ("agent_bg", {"id": use_id, "agent": name, "transcript": transcript, "agent_id": runtime_id})
    return ("agent_end", {"id": use_id, "agent": name, "status": "completed", "failed": False, "agent_id": runtime_id})


def _normalize_subagent(payload, provider):
    """A Codex ``SubagentStart``/``SubagentStop`` as an agent op, else ``None``.

    The payload's ``session_id`` is the parent's and ``agent_id`` the child's. Review/QA agents
    (their window opens at the spawn) and Codex's built-in roles are not tasks. Neither event
    creates a task: the spawn's own hooks do, and these only link and settle it.
    """
    if provider not in ("auto", "codex"):
        return None
    session_id = _first_text(payload, "session_id", "sessionID", "sessionId")
    agent_id = _first_text(payload, "agent_id")
    if agent_id and not _SAFE_KEY.fullmatch(agent_id):
        return None  # a child id is written to disk: only a plain identifier is one
    name = review_triggers.spawn_name(_first_text(payload, "agent_type"))
    if not session_id or not agent_id or not name:
        return None
    if review_triggers.agent_name(name) or review_triggers.is_builtin("codex", name):
        return None
    kind = "agent_started" if _text(payload.get("hook_event_name")) == "SubagentStart" else "agent_stopped"
    return {
        "provider": "codex",
        "session_id": session_id,
        "cwd": _first_text(payload, "cwd"),
        "owner": MAIN_OWNER,
        "agent_type": None,
        "op": (kind, {"ref": agent_id, "agent": name}),
    }


def normalize(payload, provider="auto"):
    """Turn a hook payload into ``{provider, session_id, cwd, owner, agent_type, op}``.

    ``op`` is ``("replace", items)``, ``("create", item)`` or ``("update", item)``.
    Returns ``None`` for anything that is not a todo-tool call this module can read.
    """
    if not isinstance(payload, dict):
        return None
    if _text(payload.get("hook_event_name")) in _SUBAGENT_EVENTS:
        return _normalize_subagent(payload, provider)
    tool_name = payload.get("tool_name")
    tool_name = tool_name if isinstance(tool_name, str) else ""
    bare_tool = payload.get("tool")
    bare_tool = bare_tool if isinstance(bare_tool, str) else ""
    codex_bare = codex_tool(tool_name)

    detected = None
    if tool_name in _CLAUDE_TOOLS:
        detected = "claude"
    elif tool_name.split(".")[-1] == "update_plan":
        detected = "codex"
    elif bare_tool.lower() == "todowrite":
        detected = "opencode"
    elif tool_name in _CLAUDE_AGENT_TOOLS:
        detected = "claude"
    elif codex_bare in _CODEX_AGENT_TOOLS:
        detected = "codex"
    elif bare_tool.lower() == "task":
        detected = "opencode"
    else:
        return _normalize_direct(payload, provider, tool_name, bare_tool)
    if detected is None or provider not in ("auto", detected):
        return None
    if detected == "opencode" and _first_text(payload, "parent_id"):
        # A child session's todos and spawns are its agent task's: the same rule direct work applies.
        return None

    session_id = _first_text(payload, "session_id", "sessionID", "sessionId")
    agent_id = _first_text(payload, "agent_id")
    if agent_id and not _SAFE_KEY.fullmatch(agent_id):
        agent_id = ""
    call = {
        "provider": detected,
        "session_id": session_id,
        "cwd": _first_text(payload, "cwd"),
        "owner": agent_id or MAIN_OWNER,
        "agent_type": _first_text(payload, "agent_type") or None,
        "op": None,
    }

    if tool_name in _CLAUDE_AGENT_TOOLS or codex_bare in _CODEX_AGENT_TOOLS or bare_tool.lower() == "task":
        call["op"] = _agent_op(payload, detected, codex_bare)
    elif detected == "claude":
        tool_input = _dict(payload.get("tool_input"))
        if tool_name == "TodoWrite":
            items = _items(tool_input.get("todos"))
            call["op"] = ("replace", items) if items is not None else None
        elif tool_name == "TaskCreate":
            content = _task_text(_first_text(tool_input, "subject", "content", "description", "activeForm"))
            if content:
                call["op"] = (
                    "create",
                    {"id": _created_id(payload), "content": content, "status": "pending"},
                )
        else:
            task_id = _id_text(tool_input.get("taskId") or tool_input.get("task_id"))
            if task_id:
                raw_status = _text(tool_input.get("status")).lower()
                call["op"] = (
                    "update",
                    {
                        "id": task_id,
                        "content": _task_text(_first_text(tool_input, "subject", "content")) or None,
                        "status": "deleted" if raw_status == "deleted" else (
                            norm_status(raw_status) if raw_status else None
                        ),
                    },
                )
    elif detected == "codex":
        items = _items(_dict(payload.get("tool_input")).get("plan"), content_names=("step", "content"))
        call["op"] = ("replace", items) if items is not None else None
    else:
        items = _items(_dict(payload.get("args")).get("todos"), id_name="id")
        call["op"] = ("replace", items) if items is not None else None

    if call["op"] is None or not call["session_id"]:
        return None
    return call


# ── direct work ──────────────────────────────────────────────────────────────

#: A shell command that changes something: the verbs, git subcommands and package-manager
#: actions below, an in-place edit, or a redirect to a file. A heuristic, documented as one in
#: docs/specs/task-board.md § Direct work: a miss costs a card, never a wrong Done.
_WRITE_VERBS = frozenset(
    ("mv", "rm", "cp", "mkdir", "rmdir", "touch", "ln", "chmod", "chown", "tee", "truncate", "patch", "install", "dd",
     "scp", "rsync")
)
#: Tools whose subcommand decides: ``(options that take a value, subcommands that change something)``.
#: ``docker container rm`` / ``docker image prune`` read through their management command; a
#: ``compose`` subcommand and ``rollout`` take one more word (``rollout status`` only reads).
_CONTAINER_WRITES = frozenset((
    "rm", "rmi", "run", "exec", "stop", "start", "restart", "kill", "build", "pull", "push", "cp", "prune",
    "create", "tag", "load", "import", "commit", "update", "pause", "unpause", "rename",
))
_COMPOSE_WRITES = frozenset((
    "up", "down", "restart", "stop", "start", "rm", "run", "exec", "build", "pull", "push", "kill", "create", "cp",
))
_SUBCOMMAND_TOOLS = {
    "docker": (frozenset(("-H", "--host", "--context", "-c", "--config", "-l", "--log-level")), _CONTAINER_WRITES),
    "podman": (frozenset(("--url", "--connection", "-c", "--log-level")), _CONTAINER_WRITES),
    "docker-compose": (frozenset(("-f", "--file", "-p", "--project-name", "--env-file", "--profile", "--project-directory")), _COMPOSE_WRITES),
    "kubectl": (frozenset(("-n", "--namespace", "--context", "--kubeconfig", "--cluster", "--user", "-s", "--server")),
                frozenset(("apply", "delete", "create", "scale", "patch", "edit", "exec", "set", "replace", "label",
                           "annotate", "cordon", "uncordon", "drain", "taint", "cp", "run", "expose", "autoscale"))),
    "helm": (frozenset(("-n", "--namespace", "--kube-context", "--kubeconfig")),
             frozenset(("install", "upgrade", "uninstall", "delete", "rollback"))),
    "systemctl": (frozenset(("-H", "--host", "-M", "--machine")),
                  frozenset(("start", "stop", "restart", "reload", "try-restart", "reload-or-restart", "enable",
                             "disable", "mask", "unmask", "kill", "daemon-reload"))),
}
_CONTAINER_GROUPS = frozenset(("container", "image", "volume", "network", "system", "builder", "buildx", "service", "stack"))
_ROLLOUT_WRITES = frozenset(("restart", "undo", "pause", "resume"))
#: `ssh` options that take a value; the first other word is the host, the rest the remote command.
_SSH_VALUE_OPTIONS = frozenset("BbcDEeFIiJLlmOopQRSWw")
_GIT_WRITES = frozenset((
    "add", "am", "apply", "checkout", "cherry-pick", "commit", "merge", "mv", "pull", "push", "rebase",
    "reset", "restore", "revert", "rm", "stash", "switch", "tag", "worktree",
))
_PACKAGE_TOOLS = frozenset((
    "npm", "pnpm", "yarn", "bun", "pip", "pip3", "poetry", "uv", "cargo", "go", "bundle", "gem", "composer", "brew",
))
_PACKAGE_WRITES = frozenset(("install", "i", "add", "remove", "rm", "uninstall", "update", "upgrade", "get"))
_COMMAND_PREFIXES = frozenset(("sudo", "rtk", "command", "env", "time", "nohup", "exec"))
_OPERATORS = frozenset(("&&", "||", ";", "|", "&", "(", ")", ";;", "|&"))
_REDIRECTS = frozenset((">", ">>", ">|", "&>", "&>>"))
_SINKS = frozenset(("/dev/null", "/dev/stdout", "/dev/stderr"))
_ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")


def _shell_text(command):
    if isinstance(command, list):
        return " ".join(shlex.quote(str(part)) for part in command)
    return command if isinstance(command, str) else ""


def _shell_tokens(text):
    """Shell words and operators, quotes respected; ``None`` when the quoting does not close."""
    try:
        return shell_words(text.replace("\n", ";\n"), punctuation=True)
    except ValueError:
        return None


def _segments(tokens):
    """``(words, wrote)`` per simple command: ``wrote`` when it redirects output into a file."""
    words, wrote = [], False
    index = 0
    while index < len(tokens):
        token = tokens[index]
        if token in _OPERATORS or set(token) <= set(";&|()"):
            yield words, wrote
            words, wrote = [], False
        elif token in _REDIRECTS:
            target = tokens[index + 1] if index + 1 < len(tokens) else ""
            if target and target not in _SINKS and not target.startswith("&"):
                wrote = True
            index += 1
        elif token.startswith((">", "<")) or token in ("<", "<<", "<<<", ">&", "<&"):
            index += 1  # an input redirect, or a descriptor copy (`2>&1`): its operand is no word
        else:
            words.append(token)
        index += 1
    yield words, wrote


def _segment_writes(words):
    while words and (words[0] in _COMMAND_PREFIXES or _ASSIGNMENT.match(words[0])):
        words = words[1:]
    # A descriptor number left in front of a redirect (`cmd 2>/dev/null`) is not part of the command.
    if not words:
        return False
    verb = os.path.basename(words[0])
    rest = [w for w in words[1:] if not w.isdigit()] if verb not in _WRITE_VERBS else words[1:]
    if verb in _WRITE_VERBS:
        return True
    if verb in ("bash", "sh", "zsh") and len(rest) >= 2 and rest[0] in ("-c", "-lc"):
        # Codex wraps every command as `bash -lc '<command>'`: read the wrapped one.
        return writes(rest[1])
    if verb in ("sed", "perl") and any(w.startswith("--in-place") or (w.startswith("-") and not w.startswith("--") and "i" in w) for w in rest):
        return True
    if verb == "git":
        args = list(rest)
        while args and args[0].startswith("-"):
            # `-C <dir>` and `-c <key=value>` take the next word: it is not the subcommand.
            args = args[2:] if args[0] in ("-C", "-c") else args[1:]
        return bool(args) and args[0] in _GIT_WRITES
    if verb in _PACKAGE_TOOLS and rest and rest[0] in _PACKAGE_WRITES:
        return True
    if verb == "ssh":
        # `ssh host '<cmd>'` runs the command remotely: read it like `bash -lc`. No command is a login.
        # Its own words, not `rest`: a port (`-p 22`) is a number, not a descriptor to drop.
        # ssh joins them with spaces for the remote shell, exactly like this.
        return writes(" ".join(_ssh_command(words[1:])))
    if verb == "service":
        return len(rest) >= 2 and rest[1] in _SUBCOMMAND_TOOLS["systemctl"][1]
    if verb in _SUBCOMMAND_TOOLS:
        return _subcommand_writes(verb, rest)
    return verb in ("python", "python3") and rest[:3] == ["-m", "pip", "install"]


def _skip_options(args, valued):
    """``args`` from the first word that is not an option (nor the value of one in ``valued``)."""
    while args and args[0].startswith("-"):
        args = args[2:] if args[0] in valued else args[1:]
    return args


def _subcommand_writes(verb, rest):
    valued, changes = _SUBCOMMAND_TOOLS[verb]
    args = _skip_options(list(rest), valued)
    if not args:
        return False
    if verb in ("docker", "podman"):
        if args[0] == "compose":
            return _subcommand_writes("docker-compose", args[1:])
        if args[0] in _CONTAINER_GROUPS:
            args = _skip_options(args[1:], valued)
            return bool(args) and (args[0] in changes or args[0] in ("remove", "up", "deploy", "scale"))
    if verb == "kubectl" and args[0] == "rollout":
        return len(args) > 1 and args[1] in _ROLLOUT_WRITES
    return args[0] in changes


def _ssh_command(rest):
    """The remote command words of an ``ssh`` invocation (``rest`` is everything after ``ssh``)."""
    index = 0
    while index < len(rest) and rest[index].startswith("-") and rest[index] != "--":
        flag = rest[index]
        # `-p 22` takes the next word; `-p22`, `-tt` and `-oX=y` carry theirs or take none.
        index += 2 if len(flag) == 2 and flag[1] in _SSH_VALUE_OPTIONS else 1
    if index < len(rest) and rest[index] == "--":
        index += 1
    return rest[index + 1:]


def writes(command):
    """True when a shell command, by its text, changes files or repository state.

    The text is tokenized as a whole first, so an operator inside quotes (`bash -lc 'mv a b && x'`,
    `grep '=>'`, `jq '.a > 1'`) is part of a word, never a split or a redirect.
    """
    text = _shell_text(command)
    if not text.strip():
        return False
    tokens = _shell_tokens(text)
    if tokens is None:
        tokens = text.split()
    return any(wrote or _segment_writes(words) for words, wrote in _segments(tokens))


def _carries_result(payload):
    """Whether a hook payload was sent after its call ran (it holds the call's result)."""
    if _text(payload.get("hook_event_name")).startswith("PostToolUse"):
        return True
    return any(payload.get(k) is not None for k in ("tool_response", "tool_output", "output", "error"))


def _normalize_direct(payload, provider, tool_name, bare_tool):
    """Any call of the session's own, as ``("direct", {"write": bool})``, else ``None``.

    ``write`` is an edit tool or a write-shaped shell command (:func:`writes`); anything else —
    a read, a search, a fetch, an MCP tool — is still the session's work, only not a change.
    Only the main session's work: a subagent's (``agent_id``; opencode ``parent_id``, a child
    session) is its agent task's. A tool name shared by Claude Code and Codex is told apart by
    Codex's ``turn_id`` or its transcript path, and the stored record's provider wins.
    """
    if _first_text(payload, "agent_id", "parent_id"):
        return None
    name = bare_tool or tool_name
    if not name or name in _DIRECT_SKIP_TOOLS or name.split(".")[-1] in _DIRECT_SKIP_TOOLS:
        return None
    edit, shell, distinct = False, False, True
    if bare_tool:
        detected = "opencode"
        edit = bare_tool.lower() in _DIRECT_EDIT_TOOLS["opencode"]
        shell = bare_tool.lower() in _DIRECT_SHELL_TOOLS["opencode"]
    elif tool_name in _DIRECT_EDIT_TOOLS["claude"]:
        detected, edit = "claude", True
    elif tool_name in _DIRECT_EDIT_TOOLS["codex"]:
        detected, edit = "codex", True
    else:
        transcript = _first_text(payload, "transcript_path")
        codex = (
            tool_name in _DIRECT_SHELL_TOOLS["codex"] and tool_name != "Bash"
            or "turn_id" in payload
            or "/.codex/" in transcript.replace("\\", "/")
        )
        detected = "codex" if codex else "claude"
        shell = tool_name in _DIRECT_SHELL_TOOLS[detected]
        # A name both providers could send (`Bash`, `Read`, an MCP tool) is a guess.
        distinct = tool_name in ("shell", "exec_command")
    if provider not in ("auto", detected):
        return None
    write = edit
    if shell:
        args = _dict(payload.get("args")) if detected == "opencode" else _dict(payload.get("tool_input"))
        write = writes(args.get("command") or args.get("cmd"))
    session_id = _first_text(payload, "session_id", "sessionID", "sessionId")
    if not session_id:
        return None
    return {
        "provider": detected,
        # A guess for a shared name only: the record's own provider is kept when it has one.
        "provider_guessed": detected in ("claude", "codex") and not distinct,
        "session_id": session_id,
        "cwd": _first_text(payload, "cwd"),
        "owner": MAIN_OWNER,
        "agent_type": None,
        "op": ("direct", {"write": bool(write)}),
    }


_GIT_ID = re.compile(r"[0-9a-f]{40}")


def _long_token(match):
    """A long run is a secret when it mixes letters and digits; a 40-hex commit id is not one."""
    token = match.group(0)
    if _GIT_ID.fullmatch(token.rstrip("=")) or not (re.search(r"\d", token) and re.search(r"[A-Za-z]", token)):
        return token
    return "[redacted]"


def _bare_pass(match):
    """``pass is X`` / ``pwd is X``: masked only when X looks like a credential, not a word or a path.

    ``pass`` and ``pwd`` are ordinary words ("the pass is clear", "pwd is /home/me"), unlike
    ``password``, so X must hold a digit or symbol, or mix letter cases, and contain no ``/``.
    """
    value = match.group(3)
    bare = value.rstrip(".,;:!?)\"'")
    if "/" in value or not (re.search(r"[^A-Za-z]", bare) or (bare.lower() != bare and bare.upper() != bare)):
        return match.group(0)
    return "{}{}[redacted]".format(match.group(1), match.group(2))


_KEYWORD = r"(?:[A-Za-z0-9]+[-_]){0,4}(?:api[-_]?key|access[-_]key|private[-_]key|secret[-_]key|secret|token|password|passwd|pwd|pass|senha|credentials?)(?:[-_][A-Za-z0-9]+){0,4}"
#: Names whose value is a secret whatever it looks like: ``_KEYWORD`` and the ones its separators miss.
_NAMED = r"(?:passphrase|_authToken|_auth|AccountKey|SharedAccessKey|" + _KEYWORD + r")"
#: camelCase names (``accessToken``, ``dbPassword``). Matched with case, so ``maxTokens`` or ``secretary`` stay
#: readable; the bounded prefix starts after a non-alphanumeric, which keeps a long run linear.
_CAMEL = r"(?<![A-Za-z0-9])[A-Za-z0-9]{0,64}[a-z0-9](?:Token|Password|Passwd|Pwd|Secret|ApiKey|AccessKey|SecretKey|PrivateKey|Passphrase)(?![A-Za-z0-9])"
_KEY_MARK = r"PRIVATE KEY(?: BLOCK)?-----"
#: ``(pattern, replacement)``, applied in order. The app keeps the same list (``app/src/main/redact.ts``),
#: and both run ``tests/fixtures/redaction-samples.json``. Shapes of real credentials, then a value after a
#: secret-named key (``NAME=v``, ``"name": "v"``, ``NAME v`` for an env-style name, ``password is v``),
#: then any long mixed token. A path is never one token (``/`` and ``.`` end it), and a 40-hex git
#: commit id is not a secret.
_SECRET_PATTERNS = (
    (re.compile(r"-----BEGIN [A-Z ]*" + _KEY_MARK + r".*?(?:-----END [A-Z ]*" + _KEY_MARK + r"|\Z)", re.S), "[redacted]"),
    # An END with no BEGIN: the start of the key was cut off, so everything before it is the key.
    (re.compile(r"\A.*?-----END [A-Z ]*" + _KEY_MARK, re.S), "[redacted]"),
    (re.compile(r"(?i)(https://(?:hooks\.slack\.com/(?:services|workflows|triggers)|discord(?:app)?\.com/api/webhooks|[A-Za-z0-9-]{1,63}\.webhook\.office\.com/webhookb2)/)(?!\[redacted\])[^\s\"']+"), r"\1[redacted]"),
    # The whole value under any scheme, quoted name or not; a `key="value"` parameter goes with it.
    (re.compile(r"(?i)\b(Authorization(?:\\?[\"'])?\s*[:=]\s*(?:\\?[\"'])?(?:(?:Bearer|Basic|Token)\s+)?)(?!\s|(?:(?:Bearer|Basic|Token)\s+)?\[redacted\])(?:=\\\"(?:(?!\\\")[^\r\n])*\\\"|=\"[^\"\r\n]*\"|[^\r\n\"'\\])+"), r"\1[redacted]"),
    (re.compile(r"(?i)\bBearer\s+(?!\[redacted\])\S+"), "Bearer [redacted]"),
    (re.compile(r"(?i)\b((?:mysql|mysqldump|mysqladmin|mariadb)\b[^\n]{0,200}?\s-p)(?=\S)[^\s\"',;]+"), r"\1[redacted]"),
    # A password holding `/`, `?` or `#`: everything up to the last `@`. A number after the colon is a port,
    # so `host:8080/@scope` is left alone.
    (re.compile(r"://[^\s\"'/?#:@\[]*:(?!\d{1,5}(?:[/?#\s\"']|$))[^\s\"'/?#@]*[/?#][^\s\"']{0,500}@"), "://[redacted]@"),
    # Userinfo in the authority (a token alone, `:password`, a password holding `@`). A later `@` in the
    # path or query is not reached.
    (re.compile(r"://(?!\[redacted\]@)[^\s\"'/?#]*@"), "://[redacted]@"),
    (re.compile(r"(?i)([?&](?:sig|signature|x-amz-signature)=)(?!\[redacted\])[^&\s\"'#]+"), r"\1[redacted]"),
    (re.compile(r"(?i)\b(ConvertTo-SecureString(?:\s+-[A-Za-z]+)*\s+)(?!-|\[redacted\])(?:\"[^\"\r\n]*\"|'[^'\r\n]*'|[^\s\"';|]+)"), r"\1[redacted]"),
    (re.compile(r"\b(?:sk|pk|rk)[-_](?:live_|test_|proj-)?[A-Za-z0-9_-]{8,}"), "[redacted]"),
    (re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr|github_pat|glpat|xox[abprs])[-_][A-Za-z0-9_-]{8,}"), "[redacted]"),
    (re.compile(r"\bhf_[A-Za-z0-9]{30,}"), "[redacted]"),
    (re.compile(r"\bAKIA[0-9A-Z]{12,}\b"), "[redacted]"),
    (re.compile(r"\bAIza[A-Za-z0-9_-]{30,}"), "[redacted]"),
    (re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}(?:\.[A-Za-z0-9_-]+)?"), "[redacted]"),
    # A quoted value goes whole, spaces and all, also between escaped quotes (`\"` to the next `\"`); one never
    # closed goes to the end of its line.
    (re.compile(r"(?i)\b(" + _NAMED + r")((?:\\?[\"'])?\s*[=:]\s*)(\\?[\"'])(?!\[redacted\])(?:(?!\3)(?:\\.|[^\\\r\n]))+(?:\3)?"), r"\1\2\3[redacted]\3"),
    (re.compile(r"(?i)\b(" + _NAMED + r")((?:\\?[\"'])?\s*[=:]\s*(?:\\?[\"'])?)(?:(?!\\[\"'])[^\s\"',;])+"), r"\1\2[redacted]"),
    (re.compile(r"(" + _CAMEL + r")((?:\\?[\"'])?\s*[=:]\s*)(\\?[\"'])(?!\[redacted\])(?:(?!\3)(?:\\.|[^\\\r\n]))+(?:\3)?"), r"\1\2\3[redacted]\3"),
    (re.compile(r"(" + _CAMEL + r")((?:\\?[\"'])?\s*[=:]\s*(?:\\?[\"'])?)(?:(?!\\[\"'])[^\s\"',;])+"), r"\1\2[redacted]"),
    (re.compile(r"\b((?:[A-Z0-9]+_)+(?:KEY|TOKEN|SECRET|PASSWORD|PASS|PWD)(?:_[A-Z0-9]+)*|[a-z0-9]+(?:_[a-z0-9]+)*_(?:key|token|secret|password))\s+(?![=:])[^\s\"',;]+"), r"\1 [redacted]"),
    (re.compile(r"(?i)\b(password|passwd|senha)\s+(is|é|eh)\s+\S+"), r"\1 \2 [redacted]"),
    (re.compile(r"(?i)\b(pass|pwd)(\s+(?:is|é|eh)\s+)(\S+)"), _bare_pass),
    (re.compile(r"\b([A-Z][A-Z0-9_]*?(?:_(?:PASS|PASSWORD|SECRET|TOKEN|PWD)|(?<![A-Z0-9])PASS|PASSWORD|SECRET|TOKEN|PWD))(=[\"']?)(?:(?!\\[\"'])[^\s\"',;])+"), r"\1\2[redacted]"),
    (re.compile(r"(?i)\b(curl\b[^\n]{0,200}?\s(?:-u\s*|--user[\s=]+)[\"']?[^\s:\"']*:)[^\s\"']+"), r"\1[redacted]"),
    # A secret given to a command as a flag's value, a `gh secret set` body, a password piped to
    # `sudo -S`, and an env-style `…_KEY=value`: shapes that matter once a command line is shown.
    # A flag's value needs six characters, so "pass --token to the tool" stays a sentence.
    (re.compile(r"(?i)((?:^|\s)--?(?:password|passwd|pass|pwd|token|secret|api[-_]?key|access[-_]?key|auth[-_]?token)\s+)(?!-)(?:\"[^\"\n]*\"|'[^'\n]*'|[^\s\"',;]{6,})"), r"\1[redacted]"),
    (re.compile(r"(?i)\b(gh\s+secret\s+set\b[^\n]{0,200}?\s(?:--body|-b)[\s=]+)(?:\"[^\"\n]*\"|'[^'\n]*'|[^\s\"']+)"), r"\1[redacted]"),
    (re.compile(r"(?i)\b((?:echo|printf)\s+(?:-[neE]+\s+)?(?:[\"']%s[\"']\s+)?)(?:\"[^\"\n|]*\"|'[^'\n|]*'|[^\s\"'|]+)(\s*\|\s*(?:sudo\s+-S\b|gh\s+secret\s+set\b))"), r"\1[redacted]\2"),
    (re.compile(r"\b([A-Z][A-Z0-9_]*_KEY=)(?:\"[^\"\n]*\"|'[^'\n]*'|[^\s\"',;]+)"), r"\1[redacted]"),
    (re.compile(r"(?i)\b(sshpass\b[^\n]{0,200}?\s-p\s*)\S+"), r"\1[redacted]"),
    (re.compile(r"(?i)\b(redis-cli\b[^\n]{0,200}?\s(?:-a|--pass)\s+)\S+"), r"\1[redacted]"),
    (re.compile(r"(?i)\b(docker\s+login\b[^\n]{0,200}?\s(?:-p\s*|--password[\s=]+))\S+"), r"\1[redacted]"),
    (re.compile(r"(?i)\b((?:Set-)?Cookie\s*:\s*)[^\r\n\"']+"), r"\1[redacted]"),
    # A long run is matched plainly and judged in `_long_token`: look-aheads for "has a digit" and
    # "has a letter" re-scan the run from every start and made a run of `+a+a…` quadratic.
    (re.compile(r"(?<![\w/.+-])[A-Za-z0-9+_-]{32,}={0,2}(?![\w/.])"), _long_token),
)
#: Control, format and other invisible characters: zero-width and bidi marks, the line and paragraph
#: separators, variation selectors and Unicode tag characters (which can carry hidden text).
_INVISIBLE = re.compile(
    "[\u0000-\u001f\u007f-\u009f­؜᠎​-‏  ‪-‮"
    "⁠-⁤⁦-⁯︀-️﻿\U000e0000-\U000e007f]"
)


def redact(text):
    """``text`` with anything shaped like a secret replaced by ``[redacted]``."""
    for pattern, replacement in _SECRET_PATTERNS:
        text = pattern.sub(replacement, text)
    return text


def clean_line(value, limit):
    """``value`` as one redacted line of at most ``limit`` characters (``…`` when cut), else ``None``.

    Whitespace collapses to one space; every other invisible character is deleted, not spaced,
    before redaction, so a zero-width character cannot split a secret into unmatched halves. The
    one rule for a short excerpt of agent-written text (the trace's ``last_output``, the canvas).
    """
    if not isinstance(value, str):
        return None
    visible = _INVISIBLE.sub("", " ".join(value.split()))
    flat = " ".join(redact(visible).split())
    if not flat:
        return None
    return flat if len(flat) <= limit else flat[: limit - 1].rstrip() + "\u2026"


def clean_block(value, limit):
    """``value`` as redacted text of at most ``limit`` characters that keeps its line breaks, else ``None``.

    The multi-line sibling of ``clean_line``, for agent-written text shown whole when a person asks
    for it (the command behind a workflow's activity line). The same steps in the same order:
    invisible characters deleted, then secrets redacted, then cut with an ellipsis. Blank lines and
    the spaces around a line go; a tab becomes a space.
    """
    if not isinstance(value, str):
        return None
    lines = [_INVISIBLE.sub("", " ".join(line.split())) for line in value.splitlines()]
    text = "\n".join(" ".join(line.split()) for line in redact("\n".join(lines)).split("\n"))
    text = "\n".join(line for line in text.split("\n") if line)
    if not text:
        return None
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "\u2026"


#: A turn's marker files are removed by the hooks that end the turn; one a crashed or killed
#: session leaves behind is swept at a later Stop once it is this old (a live turn is never that old).
_MARKER_MAX_AGE = 24 * 3600
_MARKER_PREFIXES = (".prompt-", ".direct-", ".directw-")


def _sweep_turn_markers(directory, now, prefixes=_MARKER_PREFIXES):
    """Remove stale ``.prompt-``, ``.direct-`` and ``.directw-`` markers beside the records.

    These are this hook set's own transient turn markers, never user state or a record, so the
    No-Destruction Rule does not cover them. Age only, exact prefixes only: nothing else is touched.
    """
    try:
        names = os.listdir(directory)
    except OSError:
        return
    for name in names:
        if not name.startswith(prefixes):
            continue
        try:
            path = os.path.join(directory, name)
            if now - os.stat(path).st_mtime > _MARKER_MAX_AGE:
                if os.path.isdir(path) and not os.path.islink(path):
                    os.rmdir(path)
                else:
                    os.unlink(path)
        except OSError:
            continue


#: Per-session transient files of the context-hints channel and the repair ledger (ADR-0048, ADR-0051):
#: in the state directory beside ``task-board/``, and the repair sentinel in ``$TMPDIR``.
_STATE_TRANSIENT_PREFIXES = (".context-shown-", ".context-hints-", ".repair-window-")
_TMP_TRANSIENT_PREFIXES = ("devteam-repair-open-",)


def _sweep_session_transients(state_dir, now):
    tmp = (os.environ.get("TMPDIR") or "/tmp").rstrip("/") or "/tmp"
    _sweep_turn_markers(state_dir, now, _STATE_TRANSIENT_PREFIXES)
    _sweep_turn_markers(tmp, now, _TMP_TRANSIENT_PREFIXES)
    # Branch-overlap sentinels (ADR-0052) are shared by every repo, so a stale one sends them all down
    # the slow path; a live cache re-asserts its own at the next refresh.
    _sweep_private_dir(os.path.join(tmp, "devteam-branch-overlap"), now)


def _sweep_private_dir(directory, now):
    """Remove stale regular files from a directory this user owns and nobody else can write.

    The directory sits in a possibly shared ``$TMPDIR``, so it is opened without following a symlink
    and checked on the open descriptor, and every entry is removed relative to it: a directory planted
    or swapped in by another account is left alone. Windows cannot open a directory as a descriptor
    and its temp directory is per-user, so there the entries are checked and removed by path.
    """
    if os.name == "nt":
        _sweep_private_dir_by_path(directory, now)
        return
    flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(directory, flags)
    except OSError:
        return
    try:
        if not branch_overlap.private_dir_is_ours(os.fstat(fd)):
            return
        for name in os.listdir(fd):
            try:
                entry = os.stat(name, dir_fd=fd, follow_symlinks=False)
                if stat.S_ISREG(entry.st_mode) and now - entry.st_mtime > _MARKER_MAX_AGE:
                    os.unlink(name, dir_fd=fd)
            except OSError:
                continue
    except OSError:
        return
    finally:
        os.close(fd)


def _sweep_private_dir_by_path(directory, now):
    try:
        if os.path.islink(directory) or not branch_overlap.private_dir_is_ours(os.lstat(directory)):
            return
        names = os.listdir(directory)
    except OSError:
        return
    for name in names:
        path = os.path.join(directory, name)
        try:
            entry = os.lstat(path)
            if stat.S_ISREG(entry.st_mode) and now - entry.st_mtime > _MARKER_MAX_AGE:
                os.unlink(path)
        except OSError:
            continue


def _prompt_path(path):
    """The turn's prompt file the ``UserPromptSubmit`` hook writes beside the record."""
    return path.parent / ".prompt-{}".format(path.name[: -len(".json")])


def direct_marker(path, write=False):
    """The markers that tell the PreToolUse gate this turn's direct work is already recorded.

    ``.direct-<session>`` once any call of the turn is, ``.directw-<session>`` once a write is: a
    read after either forks nothing, a write only until the first one is recorded.
    """
    return path.parent / ".direct{}-{}".format("w" if write else "", path.name[: -len(".json")])


def _decode_prompt(raw):
    """The prompt's first line from the hook's raw slice: JSON-escaped, maybe cut mid-escape."""
    raw = raw.lstrip()
    if raw.startswith(":"):
        raw = raw[1:].lstrip()
    if raw.startswith('"'):
        raw = raw[1:]
    end, escaped = len(raw), False
    for index, char in enumerate(raw):
        if escaped:
            escaped = False
        elif char == "\\":
            escaped = True
        elif char == '"':
            end = index
            break
    body = raw[:end]
    # A slice can end inside an escape: drop the dangling part rather than refuse the line.
    for cut in range(0, 7):
        try:
            text = json.loads('"{}"'.format(body[: len(body) - cut] if cut else body))
            break
        except ValueError:
            continue
    else:
        text = ""
    return text


def _excerpt(text):
    line = next((ln.strip() for ln in text.splitlines() if ln.strip()), "")[:_TASK_TEXT_SCAN]
    line = " ".join(redact(_INVISIBLE.sub(" ", line)).split())
    if len(line) > DIRECT_EXCERPT:
        line = line[: DIRECT_EXCERPT - 1].rstrip() + "\u2026"
    return line


#: What the provider injects as a prompt on its own (a background agent's completion, a reminder, a
#: subagent's hand-back from another Claude session): not the user's turn, so it continues the one
#: before it — a closed list, never a generic leading tag.
_INJECTED_PROMPTS = ("<task-notification>", "<system-reminder>", "<local-command-stdout>",
                     "Another Claude session sent a message:", "<agent-message ")


def _turn(path):
    """``(started_at, excerpt)`` of the session's current turn, from its prompt file.

    ``(None, "")`` when the call continues the turn before it: no prompt file (a Stop hook asked the
    model to go on after the file was cleared) or a prompt the provider injected itself.
    """
    prompt = _prompt_path(path)
    try:
        started = int(prompt.stat().st_mtime)
        with open(str(prompt), "r", encoding="utf-8", errors="replace") as handle:
            raw = handle.read(4096)
    except OSError:
        return None, ""
    text = _decode_prompt(raw).lstrip()
    if text.startswith(_INJECTED_PROMPTS):
        return None, ""
    return started, _excerpt(text)


def _is_direct(task):
    return task.get("kind") == "direct"


def _is_native(task):
    """A task from the provider's own list, not one the hooks made (agent spawn, direct work)."""
    return task.get("kind") not in ("agent", "direct")


def _apply_direct(record, call, now, turn):
    """Fold the session's own work into its one direct card. Returns True when it changed something.

    The card follows the latest turn: a turn that only reads leaves it in To Do (``pending``), the
    first write of a turn moves it to In progress, and Stop finishes that (:func:`_settle_direct`).
    Covered work is not counted twice: nothing is recorded while the main session has a native task
    in progress (a plan step, its own list) or spawned an agent in this turn.
    """
    started, excerpt = turn
    write = bool(call["op"][1].get("write"))
    for task in record["tasks"]:
        if task["owner"] != MAIN_OWNER or not _shown(task) or _is_direct(task):
            continue
        if _is_native(task) and task["status"] == "in_progress":
            return False
        if _is_agent(task) and started is not None and task["created_at"] >= started:
            return False
    card = next((t for t in record["tasks"] if _is_direct(t) and t["owner"] == MAIN_OWNER), None)
    status = "in_progress" if write else "pending"
    if card is None:
        # A continuation that only reads asked nothing: no card To Do for a background agent's report.
        if started is None and not write:
            return False
        card = _add_task(record, call, {"id": None, "content": DIRECT_CONTENT, "status": status}, now)
        card.update(kind="direct", turns=[])
        new_turn = started is not None
    else:
        turns = card.get("turns") or []
        # Only a newer prompt of the user's starts a turn; a continuation (see `_turn`) never does.
        new_turn = started is not None and (not turns or turns[-1].get("at", 0) < started)
        card["removed_at"] = None
        # A write promotes the card; a read restarts it only on a new turn, never demoting a
        # write already made in this one.
        if card["status"] != status and (write or new_turn):
            _push(card, status, now)
    card["open_turn"] = True
    turns = card.setdefault("turns", [])
    if new_turn:
        turns.append({"text": excerpt, "at": started})
        del turns[: max(0, len(turns) - DIRECT_TURNS_CAP)]
    return True


def _settle_direct(record, now):
    """A finished turn finishes its direct work.

    A card In progress goes ``completed``. A card left in To Do stays there — a question asked is
    still something to do — unless the turn was covered after all: a plan or an agent that started
    after the card's last turn is that turn's work, and the card is retired, never deleted.
    """
    for task in record["tasks"]:
        # A card In progress with no `open_turn` predates the flag: it is still this turn's.
        if not _is_direct(task) or not (task.get("open_turn") or task["status"] == "in_progress"):
            continue
        task["open_turn"] = False
        if task["status"] == "in_progress":
            _push(task, "completed", now)
        elif task["status"] == "pending":
            since = (task.get("turns") or [{}])[-1].get("at", task["created_at"])
            if any(
                not _is_direct(other) and other["owner"] == MAIN_OWNER
                and other["created_at"] >= since
                for other in record["tasks"]
            ):
                task["removed_at"] = now


def _settle_ended_direct(record, until):
    """An ended session's turn is over, so its direct work is too: the view settles what Stop missed.

    A Stop that never ran (a hook that vanished mid-turn, a killed provider) left the card In
    progress for good. Applied to the view's copy only, finished at the session's last sign of
    life; the stored record still changes only through a hook call.
    """
    for task in record["tasks"]:
        if _is_direct(task) and task["status"] == "in_progress":
            task["open_turn"] = False
            _push(task, "completed", max(until, task["history"][-1]["at"] if task.get("history") else until))


def _is_waiting_direct(task):
    """A direct card in To Do: a turn that only read. Never abandoned work — see :func:`_open_count`."""
    return _is_direct(task) and task["status"] == "pending"


# ── the record ───────────────────────────────────────────────────────────────


def _new_record(call, project_id, now):
    return {
        "schema": SCHEMA,
        "session_id": call["session_id"],
        "project_id": project_id,
        "provider": call["provider"],
        "cwd": call["cwd"],
        "branch": None,
        "created_at": now,
        "updated_at": now,
        "last_seen_at": now,
        "idle_at": None,
        "ended_at": None,
        "tasks": [],
    }


def _empty_record(session_id, project_id, cwd, now):
    """A record with no task yet: what a session's first prompt starts when it carries an issue reference."""
    return dict(
        _new_record({"session_id": session_id, "provider": None, "cwd": cwd if isinstance(cwd, str) else ""}, project_id, now)
    )


def _load(path):
    """The record at ``path``, or ``None`` if absent, unreadable or of another schema."""
    try:
        with open(str(path), "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or data.get("schema") != SCHEMA or not isinstance(data.get("tasks"), list):
        return None
    if not _valid_record(data):
        return None
    return data


def _optional_number(value):
    return value is None or _number(value)


def _valid_record(data):
    """Structural check, so one damaged file is refused instead of poisoning every reader."""
    if not isinstance(data.get("session_id"), str):
        return False
    for name in ("created_at", "updated_at", "last_seen_at"):
        if not _number(data.get(name)):
            return False
    if not (_optional_number(data.get("idle_at")) and _optional_number(data.get("ended_at"))):
        return False
    for task in data["tasks"]:
        if not isinstance(task, dict):
            return False
        for name in ("key", "content", "status", "owner"):
            if not isinstance(task.get(name), str):
                return False
        if not _number(task.get("created_at")) or "removed_at" not in task:
            return False
        if not _optional_number(task["removed_at"]) or not isinstance(task.get("history", []), list):
            return False
        if not isinstance(task.get("refs", []), list):
            return False
    reviews = data.get("reviews", [])
    if not isinstance(reviews, list):
        return False
    for name in ("prs", "merges", "refs"):
        if not isinstance(data.get(name, []), list):
            return False
    for window in reviews:
        if not isinstance(window, dict) or not isinstance(window.get("id"), str):
            return False
        if not _number(window.get("opened_at")) or not isinstance(window.get("task_keys"), list):
            return False
        if not (_optional_number(window.get("result_at")) and _optional_number(window.get("resolved_at"))):
            return False
        if not (_optional_number(window.get("findings")) and _optional_number(window.get("fix_after"))):
            return False
        if not isinstance(window.get("pending", 0), int) or not isinstance(window.get("left", {}), dict):
            return False
        if not (isinstance(window.get("fg", []), list) and isinstance(window.get("bg", []), list)):
            return False
        if not _optional_number(window.get("last_at")):
            return False
    return True


def _push(task, status, now):
    task["status"] = status
    task["history"].append({"status": status, "at": now})
    if len(task["history"]) > HISTORY_CAP:
        del task["history"][: len(task["history"]) - HISTORY_CAP]


def _next_key(record):
    """``t<N>`` past every key in use: tasks can be dropped (:func:`_cap_tasks`), so a count would repeat one."""
    used = [int(t["key"][1:]) for t in record["tasks"] if t["key"][1:].isdigit()]
    return "t{}".format(max(used + [len(record["tasks"])]) + 1)


def _cap_tasks(record):
    """Keep at most :data:`MAX_TASKS` tasks: drop the oldest removed ones first, never an open or reviewed task."""
    excess = len(record["tasks"]) - MAX_TASKS
    if excess <= 0:
        return
    reviewed = {key for window in _windows(record) for key in window.get("task_keys", [])}
    for pr in record.get("prs") or []:
        reviewed.update(k for k in (pr.get("task_keys") or []) if isinstance(k, str))
    numbered = [t for t in record["tasks"] if t["key"][1:].isdigit()]
    if numbered:
        reviewed.add(max(numbered, key=lambda t: int(t["key"][1:]))["key"])
    droppable = sorted(
        (t for t in record["tasks"] if t["removed_at"] is not None and t["key"] not in reviewed),
        key=lambda t: (t["removed_at"], t["created_at"]),
    )
    gone = {id(t) for t in droppable[:excess]}
    if gone:
        record["tasks"] = [t for t in record["tasks"] if id(t) not in gone]


def _add_task(record, call, item, now):
    task = {
        "key": _next_key(record),
        "id": item.get("id"),
        "owner": call["owner"],
        "agent_type": call["agent_type"],
        "content": item["content"],
        "status": item["status"],
        "created_at": now,
        "removed_at": None,
        "history": [{"status": item["status"], "at": now}],
    }
    record["tasks"].append(task)
    return task


def _revive(task, item, now):
    """Bring a matched task in line with what the call says it is now."""
    task["removed_at"] = None
    if item.get("id") and item.get("content"):
        task["content"] = item["content"]
    if item["status"] != task["status"]:
        _push(task, item["status"], now)


def _identity_matches(task, item):
    if item.get("id") and task.get("id"):
        return item["id"] == task["id"]
    if item.get("id") or task.get("id"):
        return False
    return norm_content(task["content"]) == norm_content(item["content"])


def _apply_replace(record, call, items, now):
    """Diff ``items`` against the tasks of this call's owner only.

    A subagent's list never overwrites the main list, and vice versa: a task belonging to
    another owner is not even a candidate. A task absent from the new list is marked
    removed, not deleted. Duplicates are paired in order, live before removed.
    """
    mine = [t for t in record["tasks"] if t["owner"] == call["owner"] and _is_native(t)]
    # A task removed after it finished is history: a new item that reads the same is a
    # new task, not that one coming back to life as pending.
    revivable = [t for t in mine if t["removed_at"] is not None and t["status"] not in ("completed", "cancelled")]
    candidates = [t for t in mine if t["removed_at"] is None] + revivable
    matched = set()
    for item in items:
        found = None
        for task in candidates:
            if id(task) not in matched and _identity_matches(task, item):
                found = task
                break
        if found is None:
            matched.add(id(_add_task(record, call, item, now)))
        else:
            matched.add(id(found))
            _revive(found, item, now)
    for task in mine:
        if id(task) not in matched and task["removed_at"] is None:
            task["removed_at"] = now


def _next_sequential_id(record):
    # Session-wide on purpose: Claude numbers TaskCreate calls across the whole session,
    # main agent and subagents alike, so the next id is the max over every owner.
    numbers = [int(t["id"]) for t in record["tasks"] if isinstance(t.get("id"), str) and t["id"].isdigit()]
    return str(max(numbers) + 1) if numbers else "1"


def _apply_create(record, call, item, now):
    if not item.get("id"):
        # The tool output named no id: assume the session assigned the next integer.
        item = dict(item, id=_next_sequential_id(record))
    for task in record["tasks"]:
        if task.get("id") == item["id"] and task["owner"] == call["owner"] and _is_native(task):
            # A replayed create names a task that exists: refresh its text only, so a
            # started or finished task is never pushed back to pending.
            if item.get("content"):
                task["content"] = item["content"]
            task["removed_at"] = None
            return
    _add_task(record, call, item, now)


def _apply_update(record, call, item, now):
    same_id = [t for t in record["tasks"] if t.get("id") == item["id"] and _is_native(t)]
    # Same owner first; another owner's task only when this owner has none with that id
    # (Claude's task ids are shared by a session's main agent and its subagents).
    found = next((t for t in same_id if t["owner"] == call["owner"]), None) or (same_id[0] if same_id else None)
    if found is None:
        # Created before the hook existed (or its output was unreadable): keep the update.
        if item["status"] == "deleted":
            return
        _add_task(
            record,
            call,
            {
                "id": item["id"],
                "content": item["content"] or "Task {}".format(item["id"]),
                "status": item["status"] or "pending",
            },
            now,
        )
        return
    if item["content"]:
        found["content"] = item["content"]
    if item["status"] == "deleted":
        if found["removed_at"] is None:
            found["removed_at"] = now
    elif item["status"] and item["status"] != found["status"]:
        _push(found, item["status"], now)


def _is_agent(task):
    return task.get("kind") == "agent"


def _find_agent(record, item, statuses=("in_progress", "pending")):
    """The open agent task a result belongs to: by spawn id, by Codex agent id, else the oldest of its kind.

    The oldest-open fallback is for a result that names no spawn id; it needs the same owner
    and agent so two agents running side by side are not swapped.
    """
    agents = [t for t in record["tasks"] if _is_agent(t) and t["status"] in statuses]
    ident = item.get("id")
    if ident:
        for task in agents:
            if ident in (task.get("id"), task.get("agent_ref")):
                return task
        return None
    return next((t for t in agents if t.get("agent_type") == item.get("agent") and t["owner"] == item.get("owner")), None)


def _agent_scan(record, path, opened_at):
    """The record's transcript cursor for background agents' hand-backs, created on demand.

    It is shaped like a review window so :func:`_background_reports` reads both the same way.
    """
    scan = record.get("agent_scan")
    if not isinstance(scan, dict):
        scan = {"opened_at": opened_at, "tx_path": None, "tx_offset": None, "queue_ids": []}
        record["agent_scan"] = scan
    if scan.get("tx_path") is None and isinstance(path, str) and path and os.path.isfile(path):
        try:
            scan["tx_offset"] = os.path.getsize(path)
            scan["tx_path"] = path
        except OSError:
            pass
    return scan


def _follow_background(record, task, path, opened_at):
    """Start the background hand-back cursor for ``task`` where the transcript ends now.

    The cursor is shared by every background agent of the record. While another one is still
    running it keeps its place (its hand-back may sit anywhere after it); with none running it
    is stale, so it restarts at the transcript's end — a hand-back cannot precede the launch.
    """
    others = any(
        t is not task and _is_agent(t) and t.get("background") and t["status"] == "in_progress"
        for t in record["tasks"]
    )
    scan = _agent_scan(record, path, opened_at)
    if others or not (isinstance(path, str) and path and os.path.isfile(path)):
        return
    try:
        scan["tx_offset"] = os.path.getsize(path)
        scan["tx_path"] = path
        scan["opened_at"] = opened_at
    except OSError:
        pass


def _mark_rollout(task, path):
    """Keep where the parent rollout ends at this v2 spawn (``usage.rollout_mark``), once."""
    if task.get("rollout_path"):
        return
    from . import usage
    mark = usage.rollout_mark(path)
    if mark:
        task.update(mark)


def _is_open_ref(task):
    return _is_agent(task) and task["status"] == "in_progress" and bool(task.get("agent_ref"))


def _is_v2(task):
    return _is_agent(task) and task["status"] == "in_progress" and str(task.get("agent_ref", "")).startswith("/")


def _scan_codex_v2(rec, payload, now):
    """Settle the Codex v2 agent tasks: by their ``FINAL_ANSWER`` in the parent rollout, else by age.

    The matching rule is ``usage.codex_v2_matches``, shared with the execution trace. A v2
    ``wait_agent`` names no agent, so this scan is the only end signal. A task with no answer after
    :data:`PENDING_MAX_AGE` (an errored or killed child writes none; a resumed thread or a nested
    spawn writes to another rollout) is cancelled as ``interrupted``; the same age cap applies to a v1
    agent whose ``wait_agent`` never came. True when it changed something.
    """
    open_tasks = [t for t in rec["tasks"] if _is_v2(t)]
    changed = False
    pairs = []
    # A v2 task a `SubagentStop` already ended still owns its answer in the rollout: it takes part in
    # the matching so that answer is not handed to an open sibling of the same path, then drops out.
    claims = []
    for task in rec["tasks"]:
        if task.get("answer_claim") is not None:
            if now - task["answer_claim"] > PENDING_MAX_AGE:
                task.pop("answer_claim")
                changed = True
            elif _is_agent(task) and task["status"] != "in_progress":
                claims.append(task)
    if open_tasks:
        from . import usage
        path = payload.get("transcript_path") if isinstance(payload, dict) else None
        pairs, scan = usage.codex_v2_matches(open_tasks + claims, path, rec.get("codex_scan"), "agent_ref", "created_at")
        if scan is not None and scan is not rec.get("codex_scan"):
            rec["codex_scan"] = scan
            changed = True
    for task, answer in pairs:
        if task.get("answer_claim") is not None:
            task.pop("answer_claim")  # answered by the stop already: nothing left to settle
            changed = True
            continue
        last = task["history"][-1]["at"] if task.get("history") else task["created_at"]
        _end_agent(rec, task, "completed", False, max(last, min(now, answer["at"] or now)))
        changed = True
    # Every open agent that has a Codex agent id, a v1 one never waited on included: the trace
    # settles the same span after a bounded wait, and the board must not disagree with it.
    for task in rec["tasks"]:
        if _is_open_ref(task) and now - task["created_at"] > PENDING_MAX_AGE:
            _interrupt(rec, task, now)
            changed = True
    return changed


def _end_agent(record, task, status, failed, now):
    """Settle an agent task, and retire what its own agent left open.

    A subagent's todo list is the agent's own work: once it ends nothing will ever update it, so
    its owner's open native tasks are marked removed (as a replaced list does) instead of holding
    the session open forever.
    """
    if failed:
        task["failed"] = True
    _push(task, status, now)
    _retire_owned(record, task, now)


def _retire_owned(record, task, now):
    owner = task.get("agent_id") or task.get("agent_ref")
    if not owner or owner == MAIN_OWNER:
        return
    for other in record["tasks"]:
        if (
            other["owner"] == owner and _is_native(other) and other["removed_at"] is None
            and other["status"] in ("pending", "in_progress")
        ):
            other["removed_at"] = now


def _interrupt(record, task, now):
    task["interrupted"] = True
    _push(task, "cancelled", now)
    _retire_owned(record, task, now)


def _child_task(record, ref):
    """The agent task a Codex child id belongs to, of any status: linked by ``SubagentStart``, or
    the very id a v1 ``spawn_agent`` answered with."""
    return next(
        (t for t in record["tasks"] if _is_agent(t) and ref in (t.get("agent_id"), t.get("agent_ref"))), None
    )


def _unlinked_spawn(record, agent):
    """The oldest open spawn of ``agent`` no child id is linked to, the main session's first.

    A start names only the parent session, so a spawn the main session made is preferred over a
    nested one of the same type. A v1 spawn already holds its own agent id (a ref that is no task
    path): it belongs to that child, never to another.
    """
    open_spawns = [
        t for t in record["tasks"]
        if _is_agent(t) and t["status"] in ("in_progress", "pending") and t.get("agent_type") == agent
        and not t.get("agent_id") and (not t.get("agent_ref") or str(t["agent_ref"]).startswith("/"))
    ]
    return next((t for t in open_spawns if t["owner"] == MAIN_OWNER), open_spawns[0] if open_spawns else None)


def _apply_subagent(record, kind, body, now):
    """Fold a Codex ``SubagentStart``/``SubagentStop`` into the record. True when it changed something.

    Dedup against the other end signals (the rollout's ``FINAL_ANSWER`` for a v2 path, ``wait_agent``
    for a v1 id): a start never re-links, a stop only ends a task still open, and one that does end
    a v2 task leaves an ``answer_claim`` so its answer is never given to a sibling of the same path
    (:func:`_scan_codex_v2`). A start or stop with no linked task changes nothing.
    """
    ref = body["ref"]
    task = _child_task(record, ref)
    if kind == "agent_started":
        if task is not None:
            return False  # a replayed start, or a v1 task that already holds this id
        task = _unlinked_spawn(record, body["agent"])
        if task is None:
            return False
        task["agent_id"] = ref  # `_retire_owned` then finds the child's own todo items by owner
        return True
    if task is None or task["status"] not in ("in_progress", "pending"):
        return False
    _end_agent(record, task, "completed", False, now)
    if str(task.get("agent_ref", "")).startswith("/") and task.get("rollout_path"):
        task["answer_claim"] = now
    return True


def _apply_agent(record, call, now):
    """Fold an agent event into the record. Returns True when it changed something."""
    kind, body = call["op"]
    if kind == "agent_spawn":
        if body["id"]:
            replayed = any(_is_agent(t) and t.get("id") == body["id"] for t in record["tasks"])
        else:
            # No id to match: a replay is the same agent, text and owner still open without one.
            replayed = any(
                _is_agent(t) and not t.get("id") and t["status"] == "in_progress" and t["owner"] == call["owner"]
                and t.get("agent_type") == body["agent"] and t["content"] == body["content"]
                for t in record["tasks"]
            )
        if replayed:
            return False  # a replayed spawn names a task that exists
        task = _add_task(
            record, call, {"id": body["id"] or None, "content": body["content"], "status": "in_progress"}, now
        )
        task.update(kind="agent", agent_type=body["agent"], background=bool(body["background"]), failed=False)
        if call["provider"] == "codex":
            _mark_rollout(task, body.get("transcript"))
        if body["background"]:
            _follow_background(record, task, body.get("transcript"), now)
        return True
    if kind in ("agent_started", "agent_stopped"):
        return _apply_subagent(record, kind, body, now)
    if kind == "agent_wait":
        changed = False
        for ident, status, failed in body:
            task = _find_agent(record, {"id": ident})
            if task is not None:
                _end_agent(record, task, status, failed, now)
                changed = True
            elif failed:
                # A `SubagentStop` already ended it as done, yet the wait reports the agent errored:
                # the later word is the true one. Mark it failed; it is never ended a second time.
                done = _find_agent(record, {"id": ident}, statuses=("completed",))
                if done is not None and not done.get("failed"):
                    done["failed"] = True
                    changed = True
        return changed
    item = dict(body, owner=call["owner"])
    task = _find_agent(record, item)
    if task is None:
        return False
    if kind == "agent_ref":
        task["agent_ref"] = body["ref"]
        if body["ref"].startswith("/"):
            _mark_rollout(task, body.get("transcript"))  # only when the spawn carried no rollout
        return True
    if kind == "agent_bg":
        task["background"] = True
        if body.get("agent_id"):
            task["agent_id"] = body["agent_id"]
        _follow_background(record, task, body.get("transcript"), now)
        return True
    if body.get("agent_id"):
        task["agent_id"] = body["agent_id"]
    _end_agent(record, task, body["status"], body["failed"], now)
    return True


def _apply(record, call, now, turn=(None, "")):
    kind, body = call["op"]
    if kind == "direct":
        return _apply_direct(record, call, now, turn)
    if kind.startswith("agent_"):
        return _apply_agent(record, call, now)
    if kind == "replace":
        _apply_replace(record, call, body, now)
    elif kind == "create":
        _apply_create(record, call, body, now)
    else:
        _apply_update(record, call, body, now)


def _shown(task):
    """A removed task that never completed is not part of the board."""
    return task["removed_at"] is None or task["status"] == "completed"


def _column(status):
    return {"pending": "todo", "in_progress": "in_progress"}.get(status, "done")


def _task_column(task, members):
    """The board column: a task inside an unresolved review window is In Review."""
    return "in_review" if task["key"] in members else _column(task["status"])


def _hidden_keys(record):
    """Keys of the agent tasks the board leaves out: their owner also keeps a mirrored plan.

    The plan's ``Step N:`` tasks are the better grain; the agent tasks stay in the record.
    """
    owners = {
        t["owner"] for t in record["tasks"]
        if _is_native(t) and _shown(t) and PLAN_STEP_RE.match(t["content"])
    }
    if not owners:
        return set()
    return {t["key"] for t in record["tasks"] if _is_agent(t) and t["owner"] in owners}


def _visible(record):
    hidden = _hidden_keys(record)
    return [t for t in record["tasks"] if _shown(t) and t["key"] not in hidden]


def _open_keys(record, members):
    return {t["key"] for t in _visible(record) if _task_column(t, members) != "done"}


def _open_count(record):
    """Open tasks for ``tasks.session_abandoned``: a direct card left in To Do does not count."""
    waiting = {t["key"] for t in record["tasks"] if _is_waiting_direct(t)}
    return len(_open_keys(record, _review_members(record)) - waiting)


def _all_done(record, members, skip_direct=False):
    """Every visible task is Done. ``skip_direct`` leaves the direct card out: it is the session's
    own work, never a task to finish, so it neither withholds nor raises ``tasks.session_done``."""
    shown = [t for t in _visible(record) if not (skip_direct and _is_direct(t))]
    return bool(shown) and all(_task_column(t, members) == "done" for t in shown)


def _cleanly_done(record, members, skip_direct=False):
    """``_all_done`` with no task that failed or was cut off: those are not a finished session."""
    return _all_done(record, members, skip_direct) and not any(
        t.get("failed") or t.get("interrupted") for t in _visible(record)
    )


# ── review windows (In Review column) ────────────────────────────────────────


def _windows(record):
    return record.get("reviews") or []


def _completed_at(task):
    """When the task last entered ``completed``, or ``None`` if it is not completed."""
    if task["status"] != "completed":
        return None
    for entry in reversed(task.get("history") or []):
        if isinstance(entry, dict) and entry.get("status") == "completed" and _number(entry.get("at")):
            return entry["at"]
    return task["created_at"]


def _ended_at(task):
    """When the task last entered its current status: its last history entry, else its creation."""
    for entry in reversed(task.get("history") or []):
        if isinstance(entry, dict) and entry.get("status") == task["status"] and _number(entry.get("at")):
            return entry["at"]
    return task["created_at"]


def _window_state(window):
    """``pending`` | ``findings`` | ``unread``: what a task held by an unresolved window shows.

    A window with a zero result is resolved as ``passed`` the moment it arrives and holds nothing,
    so ``passed`` is never a state a task in review can show.
    """
    if window.get("result_at") is None:
        return "pending"
    findings = window.get("findings")
    if findings is None:
        return "unread"
    return "findings" if findings > 0 else "unread"


def _review_members(record):
    """``{task key: {"state", "findings", "since"}}`` for every task inside an unresolved window.

    A later window wins over an earlier one for the same task. A task leaves when the agent
    reopens it (``left``), when it is removed unfinished, or when it is no longer in progress or
    completed.
    """
    windows = _windows(record)
    if not windows:
        return {}
    by_key = {t["key"]: t for t in record["tasks"] if isinstance(t, dict)}
    members = {}
    for window in windows:
        if window.get("resolved_at") is not None:
            continue
        if window.get("result_at") is not None and window.get("findings") == 0:
            # A zero result that a record left unresolved (hand-edited, or written mid-update)
            # is a pass: it holds nothing.
            continue
        left = window.get("left") or {}
        for key in window["task_keys"]:
            task = by_key.get(key)
            if key in left or task is None or not _shown(task) or task["status"] not in ("in_progress", "completed"):
                continue
            members[key] = {
                "state": _window_state(window),
                "findings": window.get("findings"),
                "since": window["opened_at"],
            }
    return members


def _review_spans(record, until):
    """``{task key: [(start, end), ...]}`` inside a review window, overlapping windows merged."""
    spans = {}
    for window in _windows(record):
        end_of_window = window.get("resolved_at")
        left = window.get("left") or {}
        for key in window["task_keys"]:
            end = min(x for x in (left.get(key), end_of_window, until) if x is not None)
            if end > window["opened_at"]:
                spans.setdefault(key, []).append((window["opened_at"], end))
    merged = {}
    for key, items in spans.items():
        out = []
        for start, end in sorted(items):
            if out and start <= out[-1][1]:
                if end > out[-1][1]:
                    out[-1] = (out[-1][0], end)
            else:
                out.append((start, end))
        merged[key] = out
    return merged


def _review_seconds(record, until):
    """Seconds each task spent inside a review window, overlapping windows merged."""
    return {key: int(sum(end - start for start, end in items)) for key, items in _review_spans(record, until).items()}


def _resolve(window, now, resolution):
    window["resolved_at"] = now
    window["resolution"] = resolution


def _sweep_reviews(record, now):
    """Apply the fix rule to every recorded-but-unresolved window. Returns True on a change.

    The re-review rule lives in :func:`_finalize`, at the moment a zero result arrives; the fix
    rule depends on task state, so it is evaluated on every record and every view.
    """
    changed = False
    for window in _windows(record):
        if window.get("resolved_at") is not None or window.get("result_at") is None:
            continue
        fix_after = window.get("fix_after")
        if fix_after is None:
            continue
        # A fix task is one created at or after the result. Tasks that existed when the result
        # arrived (`known_keys`, else the window's own members) can never be fixes.
        excluded = set(window.get("known_keys") or window["task_keys"]) | set(window["task_keys"])
        fixes = [t for t in _visible(record) if t["key"] not in excluded and t["created_at"] >= fix_after]
        if fixes and all(_column(t["status"]) == "done" for t in fixes):
            # Never before the last fix finished: a result dated at its (earlier) hand-back would
            # otherwise close the window before work that was still being done when it arrived.
            # `_ended_at`, not `_completed_at`: a cancelled fix also counts as done, and also ends.
            _resolve(window, max([now] + [_ended_at(t) for t in fixes]), "fixed")
            changed = True
    return changed


def _strong(window):
    """True when an agent or a review command (not only a prompt keyword) is in the window."""
    return bool(window.get("strong", window.get("trigger") != "prompt"))


def _finalize(record, window, now, observed=None):
    """Record the result of a window whose sources have all answered."""
    if window.get("markers", 0) == 0:
        findings = None
    elif window.get("unread", 0) and window.get("found", 0) == 0:
        findings = None
    else:
        findings = window.get("found", 0)
    window["findings"] = findings
    window["result_at"] = now
    if findings == 0:
        _resolve(window, now, "passed")
        for earlier in _windows(record):
            if earlier is window:
                break
            if earlier.get("resolved_at") is None:
                _resolve(earlier, now, "fixed")
    elif findings is None and not _strong(window):
        # A keyword-only window that closed unread proves nothing about the work: nothing is held.
        _resolve(window, now, "unread-dismissed")
    else:
        window["fix_after"] = now
        # Tasks that existed when the result arrived. A background report read at a later Stop
        # (`observed`) is dated at its hand-back, so a task created after that is a fix candidate;
        # a live result keeps every task it can see, whatever a parallel hook stamped it.
        backdated = observed is not None and now < observed
        window["known_keys"] = [
            t["key"] for t in record["tasks"] if not backdated or (t.get("created_at") or 0) <= now
        ]
    _sweep_reviews(record, now)


def _reopen(record, before, now):
    """A task the agent moves out of the review leaves every window it is in.

    Out means: a completed task set back to work, or any task leaving ``in_progress`` /
    ``completed`` (to ``pending``, cancelled) or dropped while unfinished.
    """
    for window in _windows(record):
        if window.get("resolved_at") is not None:
            continue
        left = window.setdefault("left", {})
        for task in record["tasks"]:
            was = before.get(task["key"])
            if task["key"] not in window["task_keys"] or task["key"] in left:
                continue
            out = was in ("in_progress", "completed") and (
                task["status"] not in ("in_progress", "completed") or not _shown(task)
            )
            if out or (was == "completed" and task["status"] == "in_progress"):
                left[task["key"]] = now


def _tokens(window):
    """The window's outstanding work as ``(foreground ids, background ids)``, created on demand.

    A record written before tokens were tracked by kind only has ``pending``: each of its
    agent slots becomes a foreground token, which the next ``Stop`` retires as unread.
    """
    if "fg" not in window:
        window["fg"] = ["legacy:{}".format(i) for i in range(max(0, window.get("pending", 0) - (1 if window.get("scan") else 0)))]
        window.setdefault("bg", [])
    window.setdefault("bg", [])
    return window["fg"], window["bg"]


def _sync_pending(window):
    """``pending`` mirrors the tokens: foreground launches + background launches + the scan flag."""
    fg, bg = _tokens(window)
    window["pending"] = len(fg) + len(bg) + (1 if window.get("scan") else 0)


#: Prefix of the synthetic launch id a ``SubagentStop`` carries (followed by the child's agent id).
_SUBAGENT_SLOT = "anon:subagent:"


def _synthetic(ident):
    return not ident or ident.startswith(("anon:", "off:", "legacy:"))


def _take_slot(window, ident, kind):
    """Retire the launch ``ident``. True if one was.

    A missing or synthetic id (``anon:``, ``off:``) falls back to the oldest token of ``kind``;
    a real id the window never launched retires nothing.
    """
    fg, bg = _tokens(window)
    for tokens in (fg, bg):
        if ident and ident in tokens:
            tokens.remove(ident)
            return True
    if not _synthetic(ident):
        return False
    tokens = fg if kind == "fg" else bg
    if tokens:
        tokens.pop(0)
        return True
    return False


def _wait_base(window):
    """When the window's wait for its agents started: its last activity, else its opening."""
    last = window.get("last_at")
    return window["opened_at"] if last is None else last


def _expire(rec, now):
    """Settle every window that has waited too long for an agent. Returns every outcome."""
    outcomes = []
    for window in _windows(rec):
        if window.get("resolved_at") is not None or window.get("result_at") is not None:
            continue
        if now - _wait_base(window) <= PENDING_MAX_AGE:
            continue
        fg, bg = _tokens(window)
        window["unread"] = window.get("unread", 0) + len(fg) + len(bg)
        del fg[:], bg[:]
        window["scan"] = False
        outcomes.append(_finish(rec, window, now))
    return outcomes


def _open_window(record):
    for window in reversed(_windows(record)):
        if window.get("resolved_at") is None and window.get("result_at") is None:
            return window
    return None


def _alive(rec, now):
    """Clear ``ended_at``; when the session had ended, this is a resume: remember when."""
    if rec.get("ended_at"):
        rec["resumed_at"] = now
    rec["ended_at"] = None


def _entering_keys(record):
    resolved = [w["resolved_at"] for w in _windows(record) if _number(w.get("resolved_at"))]
    since = max(resolved) if resolved else None
    # With no earlier window, what counts as "completed since the last review" starts at the
    # session's own beginning: its creation, or its latest resume (`resumed_at`), whichever is later.
    floor = max(record.get("created_at") or 0, record.get("resumed_at") or 0)
    keys = []
    hidden = _hidden_keys(record)
    for task in sorted(record["tasks"], key=_task_order):
        if task["removed_at"] is not None or task["key"] in hidden:
            continue
        if task["status"] == "in_progress":
            keys.append(task["key"])
        elif task["status"] == "completed":
            done_at = _completed_at(task)
            if done_at is None:
                continue
            if (done_at > since) if since is not None else (done_at >= floor):
                keys.append(task["key"])
    return keys


def _async_launch(payload):
    """True when the tool response is a background launch ack, not a report."""
    for key in ("tool_response", "tool_output"):
        response = payload.get(key)
        if isinstance(response, dict) and (response.get("isAsync") is True or response.get("status") == "async_launched"):
            return True
    return False


#: Keys of a tool response that echo what the agent was asked, not what it answered.
_ECHO_KEYS = ("prompt", "description", "input", "tool_input", "instructions")


def _output(value):
    """An agent's answer without the fields that echo its input (Claude's ``Agent`` response)."""
    if isinstance(value, dict):
        return {k: v for k, v in value.items() if k not in _ECHO_KEYS}
    return value


def review_call(payload):
    """Normalize a hook payload into a review event, or ``None``.

    Returns ``{"kind": "open"|"result", "session_id", "cwd", "trigger", "source", "markers",
    "agent"}``. ``open`` comes from a review/QA agent spawn or a prompt; ``result`` from a
    finished agent (Claude ``PostToolUse`` on ``Agent``/``Task``, Codex ``wait_agent``, the
    opencode plugin's ``task`` output).
    """
    if not isinstance(payload, dict):
        return None
    session_id = _first_text(payload, "session_id", "sessionID", "sessionId")
    if not session_id:
        return None
    tool_name = payload.get("tool_name") if isinstance(payload.get("tool_name"), str) else ""
    bare = codex_tool(tool_name)
    tool = payload.get("tool") if isinstance(payload.get("tool"), str) else ""
    tool_input = _dict(payload.get("tool_input"))
    args = _dict(payload.get("args"))
    event = _text(payload.get("hook_event_name"))
    call = {
        "session_id": session_id,
        "cwd": _first_text(payload, "cwd"),
        "kind": None,
        "trigger": None,
        "source": None,
        "markers": [],
        "agent": False,
        "background": False,
        "tool_use_id": _first_text(payload, "tool_use_id", "toolUseId"),
        "transcript_path": _first_text(payload, "transcript_path"),
    }

    if event in _SUBAGENT_EVENTS:
        # Codex's own report of a child agent. The start opens nothing (the spawn opened the
        # window); the stop is the child's final message, the only place its marker appears. Only a
        # known review agent's stop is a result, as for every other provider.
        name = review_triggers.agent_name(_first_text(payload, "agent_type"))
        agent_id = _first_text(payload, "agent_id")
        if event != "SubagentStop" or not name or not agent_id or not _SAFE_KEY.fullmatch(agent_id):
            return None
        # No launch id here: a synthetic one takes the oldest foreground slot, and names the agent so
        # neither a replayed stop nor the same agent's `wait_agent` report counts it twice.
        call.update(
            kind="result", markers=review_triggers.markers(payload.get("last_assistant_message")), agent=True,
            source=name, subagent=True, tool_use_id="{}{}".format(_SUBAGENT_SLOT, agent_id),
        )
        return call

    if bare in ("Agent", "Task", "spawn_agent") or tool.lower() == "task":
        name = review_triggers.agent_name(
            _first_text(tool_input, "subagent_type", "agent_type") or _first_text(args, "subagent_type", "agent_type")
        )
        failed = event == "PostToolUseFailure"
        after = failed or event == "PostToolUse" or any(k in payload for k in ("output", "tool_response", "tool_output"))
        background = tool_input.get("run_in_background") is True or args.get("run_in_background") is True
        if after:
            if failed:
                # The launch died before it reported: retire it as unread, whatever its kind.
                if not name:
                    return None
                call.update(kind="result", markers=[], agent=True, source=name)
                return call
            # `spawn_agent` answers with an agent id, not a report; a background agent's
            # launch answers before it has run. Neither can carry a result.
            if bare == "spawn_agent" or background:
                return None
            if _async_launch(payload):
                # A foreground launch the tool then ran in the background (no
                # `run_in_background` in its input): its token moves from fg to bg.
                if name and call["tool_use_id"]:
                    call.update(kind="backgrounded", agent=True, source=name)
                    return call
                return None
            found = review_triggers.markers(
                [_output(payload.get("tool_response")), _output(payload.get("tool_output")), payload.get("output")]
            )
            # Only a known review agent's answer is a result: a `general-purpose` agent that
            # quotes the marker (in a report about it, a diff, a doc) must change nothing. The
            # marker-only shortcut is Codex's `wait_agent`, which does not name its agent.
            if not name:
                return None
            call.update(kind="result", markers=found, agent=True, source=name)
            return call
        if not name:
            return None
        call.update(kind="open", trigger="agent", source=name, background=background)
        return call

    if bare == "wait_agent":
        found = review_triggers.markers(_output(payload.get("tool_response")))
        if not found:
            return None
        # One wait can return several agents' reports: one slot and one marker each. Its own
        # tool-use id names the wait, not a launch, so it retires no launch token by id.
        call.update(
            kind="result", markers=found, per_marker=True, slot_id=None,
            agent_reports=_wait_reports(payload.get("tool_response")),
        )
        return call

    prompt = payload.get("prompt")
    if isinstance(prompt, str) and not tool_name and not tool:
        hit = review_triggers.prompt_trigger(prompt)
        if hit is None:
            return None
        call.update(kind="open", trigger=hit[0], source=hit[1])
        return call
    return None


def _review_store(root, payload, now, apply):
    """Run ``apply(record, call, now)`` on the session record under its lock. Never raises."""
    session_id = None
    try:
        call = review_call(payload)
        if call is None:
            return None
        session_id = call["session_id"]
        project_id = _bound_id(root)
        path = record_path(root, project_id, call["session_id"]) if project_id else None
        if path is None or not path.is_file():
            return None
        now = int(time.time() if now is None else now)
        with _session_lock(path):
            rec = _load(path)
            if rec is None:
                return None
            if call.get("subagent") and rec.get("provider") != "codex":
                # Only Codex is wired to the Subagent events (see `_normalize_subagent`).
                return None
            outcome = apply(rec, call, now)
            if outcome is None:
                return None
            rec["updated_at"] = max(rec["updated_at"], now)
            rec["last_seen_at"] = now
            rec["idle_at"] = None
            _alive(rec, now)
            jsonio.write_json_atomic(path, rec)
        outcome["session"] = call["session_id"]
        return outcome
    except ConflictError as exc:
        _warn_dropped("a review call", session_id, exc)
        return None
    except (DevteamError, OSError, ValueError, TypeError, KeyError, AttributeError):
        return None


def review_open(root, payload, now=None):
    """Open a review window for the payload's session, or join the one already open.

    Returns ``{"recorded", "session", "window", "joined"}``. Nothing is recorded when the payload
    is not a review trigger, the session has no record, or no task would enter the window.
    """
    def apply(rec, call, at):
        if call["kind"] != "open":
            return None
        _expire(rec, at)
        window = _open_window(rec)
        joined = window is not None
        if window is None:
            keys = _entering_keys(rec)
            if not keys:
                return None
            window = {
                "id": "r{}".format(len(_windows(rec)) + 1),
                "trigger": call["trigger"],
                "source": call["source"],
                "opened_at": at,
                "last_at": at,
                "pending": 0,
                "fg": [],
                "bg": [],
                "scan": False,
                "markers": 0,
                "unread": 0,
                "found": 0,
                "result_at": None,
                "findings": None,
                "resolved_at": None,
                "resolution": None,
                "task_keys": keys,
                "left": {},
                "fix_after": None,
                "strong": False,
            }
            rec.setdefault("reviews", []).append(window)
        fg, bg = _tokens(window)
        if call["trigger"] in ("agent", "command"):
            window["strong"] = True
        elif "strong" not in window:
            window["strong"] = window.get("trigger") != "prompt"
        if call["trigger"] != "agent":
            # One flag, not a counter: every prompt/command in the window shares one final
            # message, and `Stop` retires the flag once.
            window["scan"] = True
        else:
            window["anon"] = window.get("anon", 0) + 1
            ident = call.get("tool_use_id") or "anon:{}".format(window["anon"])
            if ident not in fg and ident not in bg:
                (bg if call.get("background") else fg).append(ident)
        window["last_at"] = at
        _sync_pending(window)
        _remember_transcript(window, call)
        return {"recorded": True, "window": window["id"], "joined": joined}

    result = {"recorded": False, "session": None, "window": None, "joined": False}
    result.update(_review_store(root, payload, now, apply) or {})
    return result


def _remember_transcript(window, call):
    """Start the window's background scan where the transcript ends when the window opens."""
    path = call.get("transcript_path")
    if window.get("tx_offset") is not None or not path or not os.path.isfile(path):
        return
    try:
        window["tx_offset"] = os.path.getsize(path)
        window["tx_path"] = path
    except OSError:
        pass


def _apply_result(rec, call, now, observed=None):
    """Fold one report into the open window: one report retires one slot and carries one marker.

    A report that carries several markers (an orchestrator's summary) counts its LAST one;
    only distinct reports add up. A Codex ``wait_agent`` (``per_marker``) returns several agents'
    reports at once: each marker is a report, so each takes a slot and adds up.
    """
    window = _open_window(rec)
    late = False
    if window is None:
        # A Codex `wait_agent` can return after `Stop` already retired its launch as unread.
        window = _late_window(rec, now) if call.get("per_marker") and call["markers"] else None
        if window is None:
            return None
        late = True
    launch = call.get("tool_use_id")
    if launch:
        if launch in window.get("consumed", []):
            return None
        window.setdefault("consumed", []).append(launch)
    markers = call["markers"]
    slot = False
    reports = call.get("agent_reports")
    if reports:
        # A `wait_agent` that names its agents: a report a `SubagentStop` already folded counts once.
        # Each marker is paired with its own agent, never by position: workers list no marker.
        # Review agents are never tasks, so a report from an agent tracked as a task (a worker, or
        # `seo-specialist`, which emits the marker without being a review agent) is not a result.
        workers = {
            "{}{}".format(_SUBAGENT_SLOT, ref)
            for task in rec.get("tasks", []) if _is_agent(task)
            for ref in (task.get("agent_id"), task.get("agent_ref")) if ref
        }
        reports = [(i, m) for i, m in reports if i not in workers]
        consumed = window.setdefault("consumed", [])
        fresh = [m for i, m in reports if m is not None and i not in consumed]
        if not fresh:
            return None
        consumed.extend(i for i, m in reports if m is not None and i not in consumed)
        markers = fresh
    if late:
        return _reread(rec, window, markers, now)
    if call.get("per_marker"):
        for _ in markers:
            _take_slot(window, None, "fg")
        window["markers"] = window.get("markers", 0) + len(markers)
        window["found"] = window.get("found", 0) + sum(markers)
        window["last_at"] = now
        return _finish(rec, window, now)
    if markers or call["agent"]:
        slot = _take_slot(window, call.get("slot_id") or launch, call.get("slot_kind", "fg"))
    if markers:
        window["markers"] = window.get("markers", 0) + 1
        window["found"] = window.get("found", 0) + markers[-1]
    elif slot:
        window["unread"] = window.get("unread", 0) + 1
    window["last_at"] = now
    return _finish(rec, window, now, observed)


def _late_window(rec, now):
    """The one window a late report may reattach to, else ``None``.

    The most recent window that is unresolved and closed unread (``findings`` null), and only
    while it is younger than :data:`PENDING_MAX_AGE`; an older window is never reopened.
    """
    for window in reversed(_windows(rec)):
        if window.get("resolved_at") is None and window.get("result_at") is not None and window.get("findings") is None:
            return window if now - window["result_at"] <= PENDING_MAX_AGE else None
    return None


def _reread(rec, window, markers, now):
    """Recompute an unread window from markers that arrived after it closed."""
    window["markers"] = window.get("markers", 0) + len(markers)
    window["found"] = window.get("found", 0) + sum(markers)
    window["unread"] = max(0, window.get("unread", 0) - len(markers))
    window["last_at"] = now
    before = (window.get("result_at"), window.get("fix_after"), window.get("known_keys"))
    _finalize(rec, window, now)
    if window.get("findings") is None:
        window["result_at"], window["fix_after"] = before[0], before[1]
        if before[2] is None:
            window.pop("known_keys", None)
        else:
            window["known_keys"] = before[2]
    return {
        "recorded": True,
        "window": window["id"],
        "result": window.get("findings") is not None,
        "findings": window.get("findings"),
        "resolved": window.get("resolved_at") is not None,
        "_all_done_now": _all_done(rec, _review_members(rec), skip_direct=True),
    }


def _apply_backgrounded(rec, call, now):
    """A foreground launch turned out to run in the background: move its token fg -> bg.

    Stop then leaves it alone and its later transcript hand-back resolves it by id.
    """
    window = _open_window(rec)
    if window is None:
        return None
    fg, bg = _tokens(window)
    launch = call["tool_use_id"]
    if launch not in fg:
        return None
    fg.remove(launch)
    bg.append(launch)
    window["last_at"] = now
    _sync_pending(window)
    done = _all_done(rec, _review_members(rec), skip_direct=True)
    return {
        "recorded": True, "window": window["id"], "result": False, "findings": None,
        "resolved": False, "all_done": done, "became_all_done": False,
    }


def _finish(rec, window, now, observed=None):
    _sync_pending(window)
    complete = window["pending"] <= 0
    if complete:
        window["pending"] = 0
        _finalize(rec, window, now, observed)
    return {
        "recorded": True,
        "window": window["id"],
        "result": complete,
        "findings": window.get("findings") if complete else None,
        "resolved": window.get("resolved_at") is not None,
        "_all_done_now": _all_done(rec, _review_members(rec), skip_direct=True),
    }


def review_result(root, payload, now=None):
    """Fold a finished review agent's output into the open window.

    Returns ``{"recorded", "session", "window", "result", "findings", "resolved",
    "all_done", "became_all_done", "title_short"}``; ``result`` is true when this call completed the window.
    """
    def apply(rec, call, at):
        if call["kind"] == "backgrounded":
            return _apply_backgrounded(rec, call, at)
        if call["kind"] != "result":
            return None
        was_done = _all_done(rec, _review_members(rec), skip_direct=True)
        outcome = _apply_result(rec, call, at)
        if outcome is None:
            return None
        done = outcome.pop("_all_done_now")
        outcome.update(
            all_done=done, became_all_done=done and not was_done and _cleanly_done(rec, _review_members(rec), skip_direct=True),
            title_short=title_short(rec.get("title")),
        )
        return outcome

    result = {
        "recorded": False, "session": None, "window": None, "result": False,
        "findings": None, "resolved": False, "all_done": False, "became_all_done": False,
        "title_short": None,
    }
    result.update(_review_store(root, payload, now, apply) or {})
    return result


# ── the Stop scan: a finished turn settles what it can ────────────────────────


def _content_text(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(
            block["text"] for block in content
            if isinstance(block, dict) and block.get("type") == "text" and isinstance(block.get("text"), str)
        )
    return ""


TRANSCRIPT_TAIL = 512 * 1024


def last_assistant_text(payload):
    """The final assistant message of the turn that just ended, or ``""``.

    Codex and the opencode plugin hand it over as ``last_assistant_message``; Claude Code's
    ``Stop`` gives a ``transcript_path`` (JSONL) whose last text-bearing assistant entry, after
    the last real user prompt, is the final text. Sub-agent (``isSidechain``) entries are skipped.
    """
    direct = payload.get("last_assistant_message")
    if isinstance(direct, str) and direct:
        return direct
    path = payload.get("transcript_path")
    if not isinstance(path, str) or not path or not os.path.isfile(path):
        return ""
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as handle:
            handle.seek(max(0, size - TRANSCRIPT_TAIL))
            lines = handle.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return ""
    for line in reversed(lines):
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if not isinstance(entry, dict) or entry.get("isSidechain"):
            continue
        message = entry.get("message") if isinstance(entry.get("message"), dict) else {}
        role = message.get("role") or entry.get("type")
        if role == "assistant":
            text = _content_text(message.get("content", entry.get("content")))
            if text.strip():
                return text
        elif role == "user":
            content = message.get("content", entry.get("content"))
            if isinstance(content, str) or (
                isinstance(content, list)
                and any(isinstance(b, dict) and b.get("type") != "tool_result" for b in content)
            ):
                return ""
    return ""


#: Bytes of transcript read per `Stop` for background hand-backs; the rest waits for the next one.
BACKGROUND_SCAN_BYTES = 2 * 1024 * 1024
#: One Stop reads this much of the transcript at most (in chunks of ``BACKGROUND_SCAN_BYTES``), so a
#: long gap is caught up in one go and a runaway transcript still cannot stall the hook.
BACKGROUND_SCAN_CAP = 64 * 1024 * 1024

_TAG_RE = {
    name: re.compile(r"<{0}>(.*?)</{0}>".format(name), re.DOTALL)
    for name in ("tool-use-id", "task-id", "status")
}
#: The agent's own answer: from the first ``<result>`` to the last ``</result>``. A notification
#: with no such section (a Bash background task reports a ``<summary>``) carries no report.
_RESULT_RE = re.compile(r"<result>(.*)</result>", re.DOTALL)


def _result_text(section):
    """The agent's answer as it wrote it. Claude Code HTML-escapes the ``<result>`` of a
    notification, so its closing ``<!-- review-result: findings=N -->`` arrives as
    ``&lt;!-- … --&gt;``; unescaped here, it is read by the same last-line rule as any report."""
    return html.unescape(section)


#: Task ids of the queue entries seen, kept per window so a later user entry can mirror one.
QUEUE_IDS_KEPT = 64


def _notification_ids(text):
    found = {name: (rx.search(text).group(1).strip() if rx.search(text) else "") for name, rx in _TAG_RE.items()}
    return found["tool-use-id"], found["task-id"]


def _notification_status(text):
    """The hand-back's own ``<status>`` word, lowercased, else ``""``."""
    found = _TAG_RE["status"].search(text)
    return found.group(1).strip().lower() if found else ""


def _entry_text(entry, queued=()):
    """Text of a transcript entry that is a harness-injected task notification, else ``""``.

    Two forms count: a ``queue-operation`` entry (top-level ``content``), and the ``user``-role
    entry that mirrors a queue entry with the same task id. A user entry that stands alone (typed
    or pasted by the user, a tool output, a file quoted back) is not a hand-back, and neither is a
    notification that does not open the entry's text. An assistant message that merely quotes the
    tag is never one.
    """
    kind = entry.get("type")
    message = entry.get("message") if isinstance(entry.get("message"), dict) else {}
    if kind == "queue-operation":
        content = entry.get("content")
        mirrored = True
    elif kind == "user" or message.get("role") == "user":
        content = message.get("content", entry.get("content"))
        if not isinstance(content, str):
            content = _content_text(content)
        mirrored = False
    else:
        return ""
    if not isinstance(content, str) or not content.lstrip().startswith("<task-notification>"):
        return ""
    if not mirrored:
        use_id, task_id = _notification_ids(content)
        if not ((task_id and task_id in queued) or (use_id and use_id in queued)):
            return ""
    return content


def _entry_epoch(entry):
    stamp = entry.get("timestamp")
    if isinstance(stamp, str):
        try:
            return datetime.datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp()
        except ValueError:
            return None
    return None


def _background_reports(window, path):
    """New background hand-backs in the transcript since the window's offset.

    Yields ``{"id", "at", "markers", "status", "text"}`` per notification (``status`` is the
    hand-back's own ``<status>``, else ``""``; ``text`` its ``<result>``), and advances
    ``window["tx_offset"]`` past the complete lines read, chunk by chunk up to ``BACKGROUND_SCAN_CAP``. The same notification appears as a queue entry
    and as a user entry, and a resumed agent may notify twice: the caller dedupes on ``id``. A
    notification with no ``tool-use-id`` and no ``task-id`` names nothing and is dropped. A line
    longer than the read cap is skipped, not waited for: the scan resumes at the next line.
    """
    reports = []
    for _ in range(max(1, BACKGROUND_SCAN_CAP // BACKGROUND_SCAN_BYTES)):
        found, more = _scan_chunk(window, path)
        reports.extend(found)
        if not more:
            break
    return reports


def _scan_chunk(window, path):
    """One read of at most ``BACKGROUND_SCAN_BYTES``: ``(reports, more)``, ``more`` when text remains."""
    try:
        size = os.path.getsize(path)
        offset = window.get("tx_offset")
        if window.get("tx_path") is None:
            offset = max(0, size - BACKGROUND_SCAN_BYTES)
            window["tx_path"] = path
        elif window["tx_path"] != path or not isinstance(offset, int) or offset > size:
            # A compacted or rotated transcript: what is there now is not ours to replay from
            # byte 0. Continue from its end; ids already consumed stay consumed.
            offset = size
            window["tx_path"] = path
        with open(path, "rb") as handle:
            handle.seek(offset)
            chunk = handle.read(BACKGROUND_SCAN_BYTES)
    except OSError:
        return [], False
    end = chunk.rfind(b"\n") + 1
    if end == 0 and len(chunk) < BACKGROUND_SCAN_BYTES:
        window["tx_offset"] = offset
        return [], False
    window["tx_offset"] = offset + (end or len(chunk))
    more = window["tx_offset"] < size
    queued = window.setdefault("queue_ids", [])
    reports = []
    for line in chunk[:end].decode("utf-8", "replace").splitlines():
        if "<task-notification>" not in line:
            continue
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if not isinstance(entry, dict):
            continue
        text = _entry_text(entry, queued)
        if not text:
            continue
        at = _entry_epoch(entry)
        if at is None or int(at) < window["opened_at"]:
            continue
        use_id, task_id = _notification_ids(text)
        if entry.get("type") == "queue-operation":
            for ident in (task_id, use_id):
                if ident and ident not in queued:
                    queued.append(ident)
            del queued[:-QUEUE_IDS_KEPT]
        if not (use_id or task_id):
            continue
        section = _RESULT_RE.search(text)
        reports.append({
            "id": use_id or task_id,
            "at": int(at),
            "markers": review_triggers.markers(_result_text(section.group(1)))[-1:] if section else [],
            "status": _notification_status(text),
            # The agent's report as handed back; the trace keeps only a redacted excerpt of it.
            "text": _result_text(section.group(1)) if section else "",
        })
    return reports, more


def _scan_background(rec, payload, now):
    """Fold background review agents' hand-backs from the transcript into the open window.

    Only a hand-back whose id is a background token this window launched counts: a notification
    from any other task (a Bash job, another agent) never touches it, whatever it quotes.
    Returns every outcome that completed a window.
    """
    path = payload.get("transcript_path")
    if not isinstance(path, str) or not path or not os.path.isfile(path):
        return []
    outcomes = []
    window = _open_window(rec)
    if window is None or window["pending"] <= 0:
        return []
    for report in _background_reports(window, path):
        window = _open_window(rec)
        if window is None:
            break
        if report["id"] in window.get("consumed", []) or report["id"] not in _tokens(window)[1]:
            continue
        base = _wait_base(window)
        if report["at"] - base > PENDING_MAX_AGE:
            # Handed back after the window's wait ran out: `_expire` settles it as unread, the
            # same as if this Stop had come in time.
            continue
        window.setdefault("consumed", []).append(report["id"])
        # The result counts from when it was handed back, not from this Stop: a turn that sat on
        # a question for hours must not make the fixes started meanwhile look older than it. Never
        # before the window's last activity, so `last_at` only moves forward.
        at = max(base, min(now, report["at"]))
        applied = _apply_result(
            rec, {"markers": report["markers"], "agent": True, "slot_id": report["id"], "slot_kind": "bg"}, at, now
        )
        if applied is not None and applied["result"]:
            outcomes.append(applied)
    return outcomes


#: A hand-back ``<status>`` that means the background agent did not finish its work.
_HANDBACK_FAILED = ("failed", "killed", "error")


def _scan_agent_tasks(rec, payload, now):
    """Complete the background agent tasks whose hand-back is in the transcript. True when it looked.

    A hand-back counts only for a task this record launched in the background, matched by the
    spawn's id or its runtime agent id: a notification from any other task (a Bash job) never
    touches one. The cursor advances every time, so a mutated record is always written.
    """
    pending = {}
    for t in rec["tasks"]:
        if _is_agent(t) and t.get("background") and t["status"] == "in_progress":
            # A hand-back names the spawn's id or only the runtime agent id (`task-id`).
            for ident in (t.get("id"), t.get("agent_id")):
                if ident:
                    pending[ident] = t
    path = payload.get("transcript_path")
    if not pending or not isinstance(path, str) or not path or not os.path.isfile(path):
        return False
    scan = _agent_scan(rec, path, min(t["created_at"] for t in pending.values()))
    for report in _background_reports(scan, path):
        task = pending.get(report["id"])
        if task is not None and task["status"] == "in_progress":
            # Ended when it handed back, not at this Stop, which may come hours later; never before
            # its own last event, so the history stays in order.
            last = task["history"][-1]["at"] if task.get("history") else task["created_at"]
            at = max(last, task["created_at"], min(now, report["at"]))
            if report["status"] in _HANDBACK_FAILED:
                _end_agent(rec, task, "cancelled", True, at)
            else:
                _end_agent(rec, task, "completed", False, at)
    return True


def _interrupt_agents(rec, now):
    """Settle the foreground agent tasks a finished turn left open as cancelled and ``interrupted``.

    A turn that ended cannot have a foreground agent running in front of it (the call was
    interrupted, or its end never reached a hook). A background agent survives, and so does a
    Codex agent whose spawn answered with an id: its ``wait_agent`` may come in a later turn.
    """
    changed = False
    for task in rec["tasks"]:
        if (
            _is_agent(task) and task["status"] == "in_progress"
            and not task.get("background") and not task.get("agent_ref")
        ):
            task["interrupted"] = True
            _push(task, "cancelled", now)
            changed = True
    return changed


def _retire_at_stop(rec, payload, now):
    """What a finished turn settles in every open window. Returns every outcome.

    * the prompt/command scan flag is read against the final message and cleared;
    * foreground agent launches still outstanding are retired as unread — a turn that ended
      cannot have an agent still running in front of it, so its result was lost (a failed
      launch, an interrupted turn, a wait that never returned it);
    * background launches survive: their hand-back arrives in a later turn.
    """
    outcomes = []
    text = None
    for window in _windows(rec):
        if window.get("resolved_at") is not None or window.get("result_at") is not None:
            continue
        fg, _ = _tokens(window)
        if not fg and not window.get("scan"):
            continue
        if window.get("scan"):
            if text is None:
                text = review_triggers.markers(last_assistant_text(payload))[-1:]
            if window.get("markers", 0) == 0 and text:
                window["markers"] = 1
                window["found"] = window.get("found", 0) + text[0]
            window["scan"] = False
        if fg:
            window["unread"] = window.get("unread", 0) + len(fg)
            del fg[:]
        outcomes.append(_finish(rec, window, now))
    return outcomes


def _git_head(cwd):
    """The branch ``HEAD`` names in ``cwd``, else ``None``."""
    try:
        result = subprocess.run(
            ["git", "-c", "core.fsmonitor=false", "-C", cwd, "rev-parse", "--abbrev-ref", "HEAD"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=3,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    branch = result.stdout.decode("utf-8", "replace").strip()
    return branch if result.returncode == 0 and branch else None


#: How much of a transcript's end is read for its title: the provider re-appends the line often.
_TITLE_TAIL_BYTES = 1024 * 1024
#: The notification shows this many characters of a title, then an ellipsis.
TITLE_SHORT_CHARS = 15
_TITLE_UNSAFE = re.compile(r'["\\\x00-\x1f\x7f]')


def _transcript_title(transcript_path):
    """The last ``custom-title`` in a Claude Code transcript's tail, or ``""``.

    Claude Code re-appends the line on every write and a rename appends the new value,
    so the last one wins. Only the tail is read: this runs on every Stop.
    """
    if not transcript_path:
        return ""
    try:
        with open(transcript_path, "rb") as handle:
            handle.seek(0, os.SEEK_END)
            size = handle.tell()
            handle.seek(max(0, size - _TITLE_TAIL_BYTES))
            tail = handle.read().decode("utf-8", errors="replace")
    except OSError:
        return ""
    for line in reversed(tail.splitlines()):
        if '"custom-title"' not in line:
            continue
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if isinstance(entry, dict) and entry.get("type") == "custom-title":
            title = _text(entry.get("customTitle"))
            if title:
                return title
    return ""


def _codex_title(session_id):
    """A Codex thread's name from ``$CODEX_HOME/session_index.jsonl`` (last entry wins), or ``""``.

    The rollout transcript does not carry the name; the index is append-only.
    """
    if not session_id:
        return ""
    home = os.environ.get("CODEX_HOME") or os.path.join(os.path.expanduser("~"), ".codex")
    title = ""
    try:
        with open(os.path.join(home, "session_index.jsonl"), encoding="utf-8", errors="replace") as handle:
            for line in handle:
                if session_id not in line:
                    continue
                try:
                    entry = json.loads(line)
                except ValueError:
                    continue
                if isinstance(entry, dict) and entry.get("id") == session_id:
                    title = _text(entry.get("thread_name")) or title
    except OSError:
        return ""
    return title


def session_title(payload, provider):
    """The title the provider's UI shows for this session, or ``""`` when it has none.

    opencode's plugin sends it as ``session_title``; Claude Code keeps it in the transcript;
    Codex keeps it in its session index. Never raises.
    """
    if not isinstance(payload, dict):
        return ""
    try:
        title = _first_text(payload, "session_title")
        if not title and provider in ("claude", None, ""):
            title = _transcript_title(_first_text(payload, "transcript_path"))
        if not title and provider == "codex":
            title = _codex_title(_first_text(payload, "session_id", "sessionID", "sessionId"))
        # A title is third-party text that reaches the record and the board: clean like a task text.
        return _task_text(title) or ""
    except (OSError, ValueError, TypeError):
        return ""


def _keep_transcript(rec, payload):
    """Remember a Claude Code transcript path, so the view can re-read a rename made between hooks."""
    path = _first_text(payload, "transcript_path") if isinstance(payload, dict) else ""
    if path and os.path.isabs(path):
        rec["transcript_path"] = path


#: `(kind, path) -> (stamp, value)`: a title source is re-read only when its file changed, so a
#: `tasks watch` tick costs one `stat` per session. Bounded: past :data:`_LIVE_CACHE_MAX` the least
#: recently used entry goes, so a busy board never re-reads every transcript at once.
_LIVE_CACHE = collections.OrderedDict()
_LIVE_CACHE_MAX = 512


def _cached(kind, path, read):
    try:
        info = os.stat(path)
    except (OSError, TypeError, ValueError):
        return None
    stamp = (info.st_mtime_ns, info.st_size)
    hit = _LIVE_CACHE.get((kind, path))
    if hit is not None and hit[0] == stamp:
        _LIVE_CACHE.move_to_end((kind, path))
        return hit[1]
    value = read(path)
    _LIVE_CACHE[(kind, path)] = (stamp, value)
    _LIVE_CACHE.move_to_end((kind, path))
    while len(_LIVE_CACHE) > _LIVE_CACHE_MAX:
        _LIVE_CACHE.popitem(last=False)
    return value


def _clean_transcript_title(path):
    return _task_text(_transcript_title(path)) or ""


def _codex_index():
    home = os.environ.get("CODEX_HOME") or os.path.join(os.path.expanduser("~"), ".codex")
    return os.path.join(home, "session_index.jsonl")


def _codex_titles(index_path):
    """Every thread's name in a Codex session index, last entry winning."""
    titles = {}
    try:
        with open(index_path, encoding="utf-8", errors="replace") as handle:
            for line in handle:
                try:
                    entry = json.loads(line)
                except ValueError:
                    continue
                if isinstance(entry, dict) and isinstance(entry.get("id"), str):
                    name = _text(entry.get("thread_name"))
                    if name:
                        titles[entry["id"]] = name
    except OSError:
        pass
    return titles


def live_title(rec):
    """The session's title as its provider shows it NOW, or ``""``. Never raises.

    A rename writes the provider's own file (Claude Code: a `custom-title` line in the transcript;
    Codex: its session index) without any hook running, so the board reads it at view time rather
    than waiting for the next Stop. opencode keeps it out of reach; its plugin pushes a rename
    through `tasks retitle` instead.
    """
    try:
        provider = rec.get("provider")
        if provider == "claude":
            path = rec.get("transcript_path")
            return (_cached("claude", path, _clean_transcript_title) or "") if isinstance(path, str) and path else ""
        if provider == "codex":
            titles = _cached("codex", _codex_index(), _codex_titles) or {}
            return _task_text(titles.get(rec.get("session_id"), "")) or ""
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    return ""


def retitle(root, payload, now=None):
    """Hook-only: write a renamed session's title into its record. Returns ``{"retitled": bool}``.

    Only the title changes: no status, no activity time, so a rename never makes a session look
    alive. Nothing happens when the session has no record or the title is unchanged. Never raises.
    """
    result = {"retitled": False}
    try:
        if not isinstance(payload, dict):
            return result
        session_id = _first_text(payload, "session_id", "sessionID", "sessionId")
        title = _task_text(_first_text(payload, "session_title"))
        project_id = _bound_id(root)
        path = record_path(root, project_id, session_id) if project_id and session_id else None
        if path is None or not title or not path.is_file():
            return result
        with _session_lock(path):
            rec = _load(path)
            if rec is None or rec.get("title") == title:
                return result
            rec["title"] = title
            jsonio.write_json_atomic(path, rec)
        result["retitled"] = True
    except (DevteamError, OSError, ValueError, TypeError, KeyError, AttributeError):
        pass
    return result


def label(root, payload):
    """How a notice names this payload's session. Returns ``{"label"}``. Called by :func:`waiting`
    and by the context notices of `stop/04-notifier.sh`, inside their own python fork.

    The title its record holds, else the one its provider shows (the payload's own
    ``session_title``, Claude Code's transcript, Codex's session index), cut by
    :func:`title_short` and quoted; else the first 8 characters of the session id, as the
    task-board notices do. ``""`` when the payload names no session. Never raises.
    """
    result = {"label": ""}
    try:
        if not isinstance(payload, dict):
            return result
        session_id = _first_text(payload, "session_id", "sessionID", "sessionId")
        if not session_id:
            return result
        title = ""
        project_id = _bound_id(root)
        path = record_path(root, project_id, session_id) if project_id else None
        if path is not None and path.is_file():
            title = (_load(path) or {}).get("title") or ""
        for provider in ("claude", "codex"):
            title = title or session_title(payload, provider)
        short = title_short(title)
        # The id's first characters are payload text too: cleaned like the title.
        result["label"] = '"{}"'.format(short) if short else _TITLE_UNSAFE.sub("", session_id)[:8]
    except (DevteamError, OSError, ValueError, TypeError, KeyError, AttributeError):
        pass
    return result


#: The tools a session asks its user a question with: Claude Code (and opencode, whose plugin
#: names its `question` tool `AskUserQuestion`), Codex and its async variant.
WAITING_QUESTION_TOOLS = frozenset({"AskUserQuestion", "request_user_input", "request_user_input_async"})
#: How much of a question or a command a `session.waiting` notice shows.
WAITING_TEXT_CHARS = 100


def _waiting_text(value):
    """``value`` through :func:`clean_line` (secrets redacted, invisible characters deleted), or ``""``.

    A command or a question goes to a queue line, an OS banner and its history: a token in a
    `curl -H` must not. ``clean_line`` also deletes every control character, so no field of the
    ``tasks waiting`` line can hold the separator it is joined with.
    """
    return clean_line(value, WAITING_TEXT_CHARS) or ""


def _waiting_key(*parts):
    return hashlib.sha1("\x1f".join(p or "" for p in parts).encode("utf-8")).hexdigest()[:16]


#: An approval prompt with no id of its own (Claude Code's `Notification`, Codex's
#: `PermissionRequest` asked twice in one turn) is told apart from an earlier one by the size of
#: the session's transcript, which grows between two prompts and not while one waits. Without a
#: readable transcript, by the minute it opened in.
WAITING_BUCKET_SECONDS = 60


def _waiting_mark(payload, now):
    """What tells two prompts with the same text apart: the transcript's size, else the minute."""
    path = _first_text(payload, "transcript_path")
    if path:
        try:
            return "t{}".format(os.path.getsize(path))
        except OSError:
            pass
    return "m{}".format(int((time.time() if now is None else now) // WAITING_BUCKET_SECONDS))
#: The tool in Claude Code's approval notice text ("Claude needs your permission to use Bash").
_CLAUDE_PERMISSION_RE = re.compile(r"permission to use (\S+)")


def waiting(root, payload, now=None):
    """Hook-only: what a session that stopped for its user is waiting on (ADR-0080).

    Returns ``{"kind", "label", "tool", "text", "more", "key"}``. ``kind`` is ``"question"``
    (a question tool), ``"permission"`` (an approval prompt) or ``None`` for any other payload;
    ``more`` counts the questions past the first; ``key`` is stable per prompt, for dedupe. Which
    provider event carries which case is ADR-0080's table. Never raises.
    """
    result = {"kind": None, "label": "", "tool": "", "text": "", "more": 0, "key": ""}
    try:
        if not isinstance(payload, dict):
            return result
        session_id = _first_text(payload, "session_id", "sessionID", "sessionId")
        if not session_id:
            return result
        event = _first_text(payload, "hook_event_name")
        tool = _first_text(payload, "tool_name")
        tool_input = payload.get("tool_input") if isinstance(payload.get("tool_input"), dict) else {}
        turn = _first_text(payload, "turn_id", "prompt_id")
        mark = _waiting_mark(payload, now)
        # opencode's plugin sends its PreToolUse payload without `hook_event_name`.
        if event in ("", "PreToolUse") and tool in WAITING_QUESTION_TOOLS:
            questions = tool_input.get("questions", payload.get("questions"))
            questions = [q for q in questions if isinstance(q, dict)] if isinstance(questions, list) else []
            if not questions:
                return result
            text = _waiting_text(_first_text(questions[0], "question", "title", "header"))
            call = _first_text(payload, "tool_use_id", "call_id", "request_id")
            result.update(kind="question", text=text, more=len(questions) - 1,
                          key=_waiting_key(session_id, call or turn, text))
        elif event == "Notification":
            if _first_text(payload, "notification_type") != "permission_prompt":
                return result
            message = _waiting_text(_first_text(payload, "message"))
            # A question is announced by its PreToolUse call: never a second notice for its dialog.
            if "AskUserQuestion" in message:
                return result
            # "Claude needs your permission to use Bash": the tool goes into the user's own
            # language; a message of another shape is shown as Claude wrote it.
            used = _CLAUDE_PERMISSION_RE.search(message)
            name, text = (_waiting_text(used.group(1)), "") if used else ("", message)
            result.update(kind="permission", tool=name, text=text,
                          key=_waiting_key(session_id, turn, mark, message))
        elif event == "PermissionRequest":
            text = _waiting_text(_first_text(tool_input, "command", "description") if tool_input else "")
            name = _waiting_text(tool)
            result.update(kind="permission", tool=name, text=text,
                          key=_waiting_key(session_id, turn, mark, name, text))
        elif event in ("permission.asked", "permission.v2.asked"):
            patterns = payload.get("patterns")
            patterns = [p for p in patterns if isinstance(p, str)] if isinstance(patterns, list) else []
            name = _waiting_text(_first_text(payload, "permission"))
            text = _waiting_text(" ".join(patterns))
            result.update(kind="permission", tool=name, text=text,
                          key=_waiting_key(session_id, _first_text(payload, "request_id"), name, text))
        else:
            return result
        # A subagent's child session (opencode sends `parent_id`) is named after the session the
        # user sees, as the plugin already does for an approval.
        parent = _first_text(payload, "parent_id")
        result["label"] = label(root, {"session_id": parent} if parent else payload)["label"]
    except (DevteamError, OSError, ValueError, TypeError, KeyError, AttributeError):
        result.update(kind=None)
    return result


def title_short(title):
    """``title`` cut to :data:`TITLE_SHORT_CHARS` with an ellipsis; ``None`` when empty.

    Quotes, backslashes and control characters are dropped, so the hook can read the value
    out of the JSON line with a plain pattern and put it inside quotes in a message.
    """
    if not isinstance(title, str):
        return None
    clean = " ".join(_TITLE_UNSAFE.sub(" ", title).split())
    if not clean:
        return None
    if len(clean) <= TITLE_SHORT_CHARS:
        return clean
    return clean[:TITLE_SHORT_CHARS].rstrip() + "\u2026"


def _git_location(cwd):
    """``(branch, worktree)`` for a working directory, from one ``git`` call.

    ``worktree`` is ``{"path", "branch"}`` when ``cwd`` is inside a linked worktree (its git dir is
    not the repository's common dir), else ``None``. ``path`` is the worktree's root relative to
    the main checkout when it lives under it (``.worktrees/feat/x``), else absolute.
    """
    if not cwd or not os.path.isdir(cwd):
        return None, None
    try:
        result = subprocess.run(
            ["git", "-c", "core.fsmonitor=false", "-C", cwd, "rev-parse", "--git-dir", "--git-common-dir", "--show-toplevel", "--abbrev-ref", "HEAD"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=3,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None, None
    # Options before `HEAD`: git prints each answer in order and stops at the first it cannot give.
    # A normal checkout or worktree answers all four. A repository with no commit yet answers the
    # paths but not `HEAD` (exit 128, the branch is unknown). A bare repository, or a `cwd` inside
    # `.git`, has no work tree: only the two git dirs, so no worktree, and the branch is asked alone.
    lines = [line.strip() for line in result.stdout.decode("utf-8", "replace").splitlines()]
    if len(lines) < 2:
        return None, None
    if len(lines) < 3:
        # No work tree: no worktree either, but `HEAD` alone still names the branch, as it did
        # before this call also asked for the worktree.
        return _git_head(cwd), None
    git_dir, common_dir = lines[:2]
    toplevel = lines[2] if len(lines) >= 3 else ""
    branch = lines[3] if result.returncode == 0 and len(lines) >= 4 else None
    branch = branch or None
    # `--git-dir`/`--git-common-dir` are relative to `cwd` outside a worktree.
    git_dir = os.path.realpath(os.path.join(cwd, git_dir))
    common_dir = os.path.realpath(os.path.join(cwd, common_dir))
    if git_dir == common_dir or not toplevel:
        return branch, None
    main = os.path.dirname(common_dir)
    top = os.path.realpath(toplevel)
    path = os.path.relpath(top, main) if top.startswith(main + os.sep) else top
    # A detached HEAD answers the literal `HEAD`: the worktree is on no branch.
    return branch, {"path": path.replace(os.sep, "/"), "branch": None if branch == "HEAD" else branch}


#: Long enough to outlast a concurrent hook's whole critical section (a read, a diff and an
#: atomic write, all local) yet well inside a hook's budget: a lock timeout loses the call.
LOCK_TIMEOUT = 10.0


def _warn(message):
    """One line on stderr. The hooks' own stderr goes to the provider, never to the user's way."""
    try:
        sys.stderr.write("devteam: {}\n".format(message))
        sys.stderr.flush()
    except (OSError, ValueError):
        pass


def _warn_dropped(what, session_id, exc):
    _warn("task board: {} for session {} was dropped ({})".format(what, session_id or "?", exc))


def _session_lock(path):
    return lock.Lock(str(path)[: -len(".json")] + ".lock", timeout=LOCK_TIMEOUT, stale_after=30.0)


def _bound_id(root):
    data = project.load(root)
    if isinstance(data, dict) and data.get("project_id"):
        return data["project_id"]
    return None


def _is_child_session(root, project_id, session_id):
    """Whether the trace's alias map names ``session_id`` a child (a Codex child thread, an opencode child
    session): it hooks under an id of its own, and its work belongs to the agent task of its parent."""
    from . import trace

    return trace.root_session(root, project_id, session_id)[1]


def record(root, payload, provider="auto", now=None):
    """Fold one hook payload into its session record. Never raises.

    Returns ``{"recorded", "session", "all_done", "became_all_done", "title_short", "event"}``;
    ``event`` names a PR/MR creation or merge, or an issue reference, folded in from a payload that
    is not a todo call (:func:`_record_event`), else ``None``.
    """
    result = {
        "recorded": False, "session": None, "all_done": False, "became_all_done": False,
        "title_short": None, "event": None,
    }
    session_id = None
    try:
        call = normalize(payload, provider)
        # Direct work is taken before the call runs: a payload that carries the call's result
        # (a finished `git merge`, a PR/MR command or MCP call) is an event or nothing, never a
        # second direct call folded in after the turn's PreToolUse already took it.
        if call is None or (call["op"][0] == "direct" and _carries_result(payload)):
            return _record_event(root, payload, now, result)
        session_id = call["session_id"]
        project_id = _bound_id(root)
        path = record_path(root, project_id, call["session_id"]) if project_id else None
        if path is None:
            return result
        if _is_child_session(root, project_id, call["session_id"]):
            return result
        now = int(time.time() if now is None else now)
        # Resolved before the lock: `git` can take seconds, and holding the lock across it
        # made a concurrent hook time out and its call vanish for good.
        stored = _load(path)
        branch, worktree = _git_location(call["cwd"] or (stored or {}).get("cwd"))
        # Looked up once per session here; Stop and SessionEnd (`mark`) refresh it after a rename.
        title = (stored or {}).get("title") or session_title(payload, call["provider"])
        direct = call["op"][0] == "direct"
        turn = _turn(path) if direct else (None, "")
        found_refs = _prefetch_refs(root, call, stored, branch)
        with _session_lock(path):
            rec = _load(path)
            if rec is None:
                if path.exists():
                    # Present but unreadable, or a schema this build does not know: never
                    # overwrite what we cannot read.
                    return result
                if call["op"][0] != "agent_spawn" and call["op"][0].startswith("agent_"):
                    # A result for a spawn this session never recorded: nothing to settle, no record to start.
                    return result
                rec = _new_record(call, project_id, now)
            open_before = _open_keys(rec, _review_members(rec))
            before = {t["key"]: t["status"] for t in rec["tasks"]}
            changed = _apply(rec, call, now, turn)
            _cap_tasks(rec)
            if direct:
                # Settled for this turn either way: the gate forks nothing more until the next prompt.
                try:
                    direct_marker(path).touch()
                    if call["op"][1].get("write"):
                        direct_marker(path, write=True).touch()
                except OSError:
                    pass
            if changed is False:
                # An agent event that matched no task (a replayed spawn, a result nobody launched):
                # the record is not touched, so a stray call cannot keep a session looking alive.
                return result
            _reopen(rec, before, now)
            # Where a task was started is fixed at its creation: the session may `cd` on later.
            for task in rec["tasks"]:
                if task["key"] not in before and worktree is not None:
                    task["worktree"] = dict(worktree)
            _sweep_reviews(rec, now)
            _apply_refs(rec, found_refs, before, now)
            if not (call.get("provider_guessed") and rec.get("provider") in PROVIDERS):
                rec["provider"] = call["provider"]
            if call["cwd"]:
                rec["cwd"] = call["cwd"]
            rec["branch"] = branch or rec.get("branch")
            # The title read before the lock is only a fallback: a retitle that committed since
            # then is newer than it.
            if title and not rec.get("title"):
                rec["title"] = title
            _keep_transcript(rec, payload)
            rec["updated_at"] = now
            # Activity after the last idle mark means the session is working again; without
            # this a same-second tie kept showing it idle.
            rec["idle_at"] = None
            rec["last_seen_at"] = now
            # A call proves the session is alive, even one resumed after `SessionEnd`.
            _alive(rec, now)
            members = _review_members(rec)
            # The direct card is left out of the notification decision, both ways (`_all_done`).
            done = _all_done(rec, members, skip_direct=True)
            # Dropping an unfinished task is abandonment, not completion: the transition counts
            # only when a task that was open is now actually completed or cancelled.
            finished = any(
                t["key"] in open_before and _shown(t) and not _is_direct(t) and _task_column(t, members) == "done"
                for t in rec["tasks"]
            )
            clean = _cleanly_done(rec, members, skip_direct=True)
            # An agent's end is raised at `Stop` (`mark`), never mid-turn: more agents may follow
            # it. The debt is kept on the record for that Stop to pay.
            mid_turn = call["op"][0].startswith("agent_")
            if not done:
                rec["done_pending"] = False
            elif finished and mid_turn and clean:
                rec["done_pending"] = True
            jsonio.write_json_atomic(path, rec)
        result.update(
            recorded=True, session=call["session_id"], all_done=done,
            became_all_done=done and finished and not mid_turn and clean,
            title_short=title_short(rec.get("title")),
        )
    except ConflictError as exc:
        _warn_dropped("a record call", session_id, exc)
        result["recorded"] = False
    except (DevteamError, OSError, ValueError, TypeError, KeyError, AttributeError):
        result["recorded"] = False
    return result


def mark(root, payload, state, now=None):
    """Mark a session ``idle`` or ``ended``. No-op when it has no record. Never raises."""
    result = {
        "marked": False, "open": 0,
        "review_result": False, "review_window": None, "review_findings": None,
        "review_results": [], "became_all_done": False, "title_short": None, "pr_marks": [],
    }
    session_id = None
    try:
        if state not in ("idle", "ended") or not isinstance(payload, dict):
            return result
        session_id = _first_text(payload, "session_id", "sessionID", "sessionId")
        project_id = _bound_id(root)
        path = record_path(root, project_id, session_id) if project_id else None
        if path is None or not path.is_file():
            return result
        now = int(time.time() if now is None else now)
        _sweep_turn_markers(path.parent, now)
        _sweep_session_transients(path.parent.parent, now)
        # Read before the lock, like `git` in `record`: the transcript tail is file I/O.
        stored = _load(path) or {}
        title = session_title(payload, stored.get("provider"))
        # The marks fixed at this Stop are checked against the project's remotes and integration
        # config, which are read here, outside the lock.
        unfixed = state == "idle" and any(
            isinstance(p, dict) and p.get("fixed_at") is None for p in _list_of(stored, "prs")
        )
        links = pr_refs.load_context(root) if unfixed else None
        with _session_lock(path):
            rec = _load(path)
            if rec is None:
                return result
            if title:
                rec["title"] = title
            _keep_transcript(rec, payload)
            rec["last_seen_at"] = now
            done = []
            # The turn is over, and so is its direct work. The card never counts toward
            # `tasks.session_done` (`skip_direct`): a turn of direct work alone finishes nothing,
            # and a plan or agent finished beside it still notifies.
            _settle_direct(rec, now)
            if state == "idle":
                rec["idle_at"] = now
                _alive(rec, now)
                was_done = _all_done(rec, _review_members(rec), skip_direct=True) and not rec.get("done_pending")
                # Hand-backs first: one that arrived within the window's wait counts even when this
                # Stop comes hours later (the turn sat on a question), and only then does the wait
                # expire what is still missing.
                for outcomes in (_scan_background(rec, payload, now), _expire(rec, now), _retire_at_stop(rec, payload, now)):
                    done.extend(o for o in outcomes if o["result"])
                _scan_agent_tasks(rec, payload, now)
                _scan_codex_v2(rec, payload, now)
                _interrupt_agents(rec, now)
                pr_marks = _fix_prs(rec, now, links) if links is not None else []
                done_now = _cleanly_done(rec, _review_members(rec), skip_direct=True)
                rec["done_pending"] = False
            else:
                rec["ended_at"] = now
            jsonio.write_json_atomic(path, rec)
        result.update(marked=True, open=_open_count(rec), title_short=title_short(rec.get("title")))
        if state == "idle":
            result["pr_marks"] = pr_marks
        if state == "idle" and done_now and not was_done:
            # A background agent's hand-back can finish the last task with no review window involved.
            result["became_all_done"] = True
        if done:
            # One entry per window that closed in this Stop; the flat keys mirror the last one.
            result.update(
                review_result=True,
                review_window=done[-1]["window"],
                review_findings=done[-1]["findings"],
                review_results=[{"window": o["window"], "findings": o["findings"]} for o in done],
                became_all_done=done_now and not was_done,
            )
    except ConflictError as exc:
        _warn_dropped("a mark", session_id, exc)
        result["marked"] = False
    except (DevteamError, OSError, ValueError, TypeError, KeyError, AttributeError):
        result["marked"] = False
    return result


# ── PR/MR marks, merges and issue references (PR/MR Created column) ──────────


def _list_of(rec, name):
    value = rec.get(name)
    return value if isinstance(value, list) else []


def _inside(path, base):
    """True when the real path ``path`` is ``base`` or below it."""
    return path == base or path.startswith(base.rstrip(os.sep) + os.sep)


def _linked_worktrees(root):
    """Real paths of the worktrees the project's own git directory lists; ``[]`` on any failure.

    Run against the project root, never a payload's directory.
    """
    try:
        result = subprocess.run(
            ["git", "-c", "core.fsmonitor=false", "-C", str(root), "worktree", "list", "--porcelain"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=3, check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return []
    if result.returncode != 0:
        return []
    return [
        os.path.realpath(line[len("worktree "):].strip())
        for line in result.stdout.decode("utf-8", "replace").splitlines() if line.startswith("worktree ")
    ]


def _branch_in_project(cwd, root):
    """The branch checked out in ``cwd`` when ``cwd`` belongs to the project at ``root``, else ``None``.

    A payload's directory is untrusted: it must resolve inside the project root or inside a worktree
    the project's own git directory lists BEFORE any git runs there, and its git directory must be
    the project's own. A detached ``HEAD`` is no branch.
    """
    if not cwd or not os.path.isdir(cwd):
        return None
    real_cwd = os.path.realpath(cwd)
    if not _inside(real_cwd, os.path.realpath(str(root))) and not any(
        _inside(real_cwd, wt) for wt in _linked_worktrees(root)
    ):
        return None
    try:
        result = subprocess.run(
            ["git", "-c", "core.fsmonitor=false", "-C", cwd, "rev-parse", "--git-common-dir", "--abbrev-ref", "HEAD"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=3, check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    lines = [line.strip() for line in result.stdout.decode("utf-8", "replace").splitlines()]
    if result.returncode != 0 or len(lines) < 2:
        return None
    common = os.path.realpath(os.path.join(cwd, lines[0]))
    if common != os.path.realpath(os.path.join(str(root), ".git")):
        return None
    return pr_refs.clean_branch(lines[1]) if lines[1] != "HEAD" else None


def _strip_remote(branch, remotes):
    """``branch`` without a leading remote name (``origin/feat/x`` is ``feat/x``)."""
    if branch and "/" in branch:
        first, rest = branch.split("/", 1)
        if first in {r["name"] for r in remotes} and rest:
            return rest
    return branch


def _other_projects(root):
    """``[(project_id, real root)]`` of every other project bound on this machine; ``[]`` on any failure.

    The registry is the trust anchor for a PR/MR in another repository: a repository counts only when
    a git remote of a project the user bound names it, never because a command or an output does.
    """
    try:
        from . import registry

        own = os.path.realpath(str(root))
        found = []
        for project_id, entry in sorted(registry.entries().items()):
            path = entry.get("path") if isinstance(entry, dict) else None
            if isinstance(path, str) and os.path.isdir(path) and os.path.realpath(path) != own:
                found.append((project_id, os.path.realpath(path)))
        return found
    except (DevteamError, OSError, ValueError, TypeError, AttributeError):
        return []


def _vouching_project(parts, ctx, root):
    """The id of the other bound project whose remotes name the mark ``parts``, else ``None``."""
    for project_id, path in _other_projects(root):
        if pr_refs.mark_valid(parts, dict(ctx, remotes=list(ctx["remotes"]) + pr_refs.git_remotes(path))):
            return project_id
    return None


def _action_dir(action, cwd):
    """Where a command's action ran: the ``cd`` target resolved against the hook's ``cwd``, else ``cwd``.

    ``None`` when a ``cd`` could not be resolved: the action ran somewhere unknown.
    """
    if "dir" not in action:
        return cwd or None
    target = action["dir"]
    if not target:
        return None
    # Git Bash on Windows writes `cd /c/Users/me/proj`; as written it would land on the current drive.
    target = paths.msys_drive_path(target)
    if not os.path.isabs(target):
        if not cwd or not os.path.isabs(cwd):
            return None
        target = os.path.join(cwd, target)
    return os.path.realpath(target)


def _project_of(directory, root):
    """``(project_id, real root)`` of the bound project ``directory`` is in: this project's id is
    ``None``. ``(None, None)`` when it is in none."""
    if not directory:
        return None, None
    real = os.path.realpath(directory)
    own = os.path.realpath(str(root))
    candidates = [(None, own)] + _other_projects(root)
    inside = [(pid, path) for pid, path in candidates if _inside(real, path)]
    if not inside:
        return None, None
    return max(inside, key=lambda item: len(item[1]))


def _mark_ok(entry, parts, ctx, cache):
    """True when a stored mark still validates: against this project's remotes, or, for a mark of
    another bound project (``via``), against that project's current remotes while it stays bound."""
    if pr_refs.mark_valid(parts, ctx):
        return True
    via = entry.get("via") if isinstance(entry, dict) else None
    if not isinstance(via, str):
        return False
    if via not in cache:
        cache[via] = _via_context(via, ctx)
    return cache[via] is not None and pr_refs.mark_valid(parts, cache[via])


def _via_context(project_id, ctx):
    """``ctx`` widened with the remotes of the bound project ``project_id``, else ``None``."""
    try:
        from . import registry

        entry = registry.get(project_id)
    except (DevteamError, OSError, ValueError, TypeError):
        return None
    path = entry.get("path") if isinstance(entry, dict) else None
    if not isinstance(path, str) or not os.path.isdir(path):
        return None
    return dict(ctx, remotes=list(ctx["remotes"]) + pr_refs.git_remotes(path))


def _mark_identity(entry):
    return (entry.get("kind"), entry.get("host"), str(entry.get("repo")).lower(), entry.get("number"))


KIND_OF_LINK = {"github_pr": pr_refs.KIND_PR, "gitlab_mr": pr_refs.KIND_MR}


def _pr_marks_from(event, root, ctx):
    """The mark parts (and head) a command or MCP create event confirms, else ``None``."""
    if event["event"] == "mcp_create":
        parts, head = event["created"]
        kind, source = KIND_OF_LINK[parts["kind"]], "mcp"
        head = head or event.get("head")
    else:
        action = next((a for a in event["actions"] if a["op"] == "create"), None)
        if action is None:
            return None
        parts = pr_refs.created_link(event["output"])
        if parts is None or KIND_OF_LINK.get(parts["kind"]) != action["kind"]:
            return None
        kind, source = action["kind"], action["tool"]
        head = action["head"] or _branch_at(_action_dir(action, event.get("cwd")), root)
    mark = {"kind": kind, "host": parts["host"], "repo": parts["repo"], "number": parts["number"]}
    if not pr_refs.mark_valid(mark, ctx):
        via = _vouching_project(mark, ctx, root)
        if via is None:
            return None
        mark["via"] = via
    return {"op": "pr", "mark": mark, "head": head, "source": source}


def _branch_at(directory, root):
    """The branch checked out at ``directory`` when it is inside this or another bound project."""
    _, project_root = _project_of(directory, root)
    return _branch_in_project(directory, project_root or str(root))


def _repo_host(repo, remotes):
    """The host of the one remote naming ``repo``, else ``None``."""
    hosts = {r["host"] for r in remotes if repo and r["repo"] == repo.lower()}
    return next(iter(hosts)) if len(hosts) == 1 else None


def _merges_from(event, root, ctx):
    """The merge entries a command or MCP merge event confirms; ``[]`` when none is confirmed."""
    remotes = ctx["remotes"]
    if event["event"] == "mcp_merge":
        merged = event["merged"]
        host = _repo_host(merged["repo"], remotes)
        if host is None:
            return []
        return [{"kind": pr_refs.KIND_PR, "number": merged["number"], "host": host, "repo": merged["repo"], "branch": None}]
    found = []
    for action in event["actions"]:
        where = _action_dir(action, event.get("cwd"))
        if action["op"] == "git_merge":
            if pr_refs.merge_confirmed(action, event["output"]):
                branch = _strip_remote(action["branch"], remotes)
                # This project's checkout only: a branch name means nothing across repositories.
                into = _branch_in_project(where, root)
                # Catching a branch up with its own remote (`git merge origin/feat/x` on `feat/x`) is
                # not a merge of that branch; neither is a merge whose target branch is unknown.
                if into and into != branch:
                    found.append({"kind": "git", "number": None, "host": None, "repo": None, "branch": branch, "into": into})
            continue
        if action["op"] != "merge":
            continue
        confirmed = pr_refs.merge_confirmed(action, event["output"])
        if confirmed is None:
            continue
        # A merge run in another bound project's checkout is resolved against that project.
        _, at_root = _project_of(where, root)
        at_root = at_root or str(root)
        at_remotes = ctx["remotes"] if at_root == os.path.realpath(str(root)) else pr_refs.git_remotes(at_root)
        target = action["target"] or {}
        link = target.get("link")
        number = link["number"] if link else target.get("number")
        if number is None and isinstance(confirmed, int) and not isinstance(confirmed, bool):
            number = confirmed
        branch = target.get("branch")
        if number is None and branch is None:
            branch = _branch_in_project(where, at_root)
        if number is None and branch is None:
            continue
        if link:
            host, repo = link["host"], link["repo"].lower()
            if not pr_refs.remote_matches(link, at_remotes) and _vouching_project(
                dict(link, kind=action["kind"]), ctx, root
            ) is None:
                continue
        elif action["repo"]:
            repo = action["repo"]
            host = _repo_host(repo, at_remotes)
            if host is None:
                continue
        elif "dir" in action and where is None:
            # It ran somewhere only a shell could name: no repository to credit the number to.
            continue
        else:
            unique = pr_refs.unique_repo(at_remotes)
            host, repo = unique if unique else (None, None)
        found.append({"kind": action["kind"], "number": number, "host": host, "repo": repo, "branch": branch})
    return found


def _prepare_event(root, event):
    """The operations an event stands for, resolved before the lock (git and configuration are read here)."""
    kind = event["event"]
    if kind == "prompt":
        ctx = pr_refs.load_context(root)
        refs = pr_refs.extract_refs(event["text"], ctx, "prompt")
        return [{"op": "refs", "refs": refs}] if refs else []
    ctx = pr_refs.load_context(root)
    ops = []
    if kind == "mcp_create" or (kind == "command" and any(a["op"] == "create" for a in event["actions"])):
        prepared = _pr_marks_from(event, root, ctx)
        if prepared is not None:
            ops.append(prepared)
    if kind == "mcp_merge" or (kind == "command" and not event.get("failed")):
        merges = _merges_from(event, root, ctx)
        if merges:
            ops.append({"op": "merges", "merges": merges})
    return ops


def _apply_event(rec, ops, now):
    """Fold prepared operations into ``rec``. Returns the first event name that changed it, else ``None``."""
    names = [name for name in (_apply_op(rec, op, now) for op in ops) if name]
    return names[0] if names else None


def _apply_op(rec, prepared, now):
    op = prepared["op"]
    if op == "pr":
        prs = _list_of(rec, "prs")
        mark = prepared["mark"]
        if len(prs) >= MAX_PRS or any(isinstance(p, dict) and _mark_identity(p) == _mark_identity(mark) for p in prs):
            return None
        rec.setdefault("prs", prs)
        prs.append(dict(
            mark, id="p{}".format(len(prs) + 1), head=prepared["head"], source=prepared["source"],
            seen_at=now, fixed_at=None, task_keys=[],
        ))
        return "pr_created"
    if op == "merges":
        merges = _list_of(rec, "merges")
        rec.setdefault("merges", merges)
        for merge in prepared["merges"]:
            merges.append(dict(merge, at=now))
        del merges[: max(0, len(merges) - MAX_MERGES)]
        return "pr_merged"
    refs = _list_of(rec, "refs")
    known = {pr_refs.ref_identity(r) for r in refs}
    added = False
    for ref in prepared["refs"]:
        if len(refs) >= MAX_REFS:
            break
        if pr_refs.ref_identity(ref) in known:
            continue
        known.add(pr_refs.ref_identity(ref))
        rec.setdefault("refs", refs)
        refs.append(dict(ref, seen_at=now))
        added = True
    return "refs" if added else None


def _record_event(root, payload, now, result):
    """The non-todo payloads ``record`` understands: a PR/MR creation or merge, or a prompt's issue refs.

    A PR/MR event only touches a session that already has a record. A prompt that carries a valid
    issue reference may start one: a session's first prompt comes before any todo, and the
    reference is the main thing to keep. That record holds no task, so no board shows it; the
    first task recorded later joins it and inherits the reference. Everything goes through
    :func:`pr_refs.classify`, the single authority for what such a payload means.
    """
    event = pr_refs.classify(payload)
    if event is None:
        return result
    session_id = _first_text(payload, "session_id", "sessionID", "sessionId")
    project_id = _bound_id(root)
    path = record_path(root, project_id, session_id) if project_id and session_id else None
    if path is None or (event["event"] != "prompt" and not path.is_file()):
        return result
    now = int(time.time() if now is None else now)
    # Git and the integration files are read before the lock, like everywhere else in this module.
    prepared = _prepare_event(root, event)
    if not prepared:
        return result
    with _session_lock(path):
        rec = _load(path)
        if rec is None:
            if path.exists():
                # Present but unreadable, or a schema this build does not know: never overwrite it.
                return result
            rec = _empty_record(session_id, project_id, payload.get("cwd"), now)
        name = _apply_event(rec, prepared, now)
        if name is None:
            return result
        rec["updated_at"] = max(rec["updated_at"], now)
        rec["last_seen_at"] = now
        rec["idle_at"] = None
        _alive(rec, now)
        jsonio.write_json_atomic(path, rec)
    result.update(recorded=True, session=session_id, event=name)
    return result


def _call_texts(call):
    """The task texts a todo/agent call carries, for the issue references in them."""
    kind, body = call["op"]
    if kind == "replace":
        return [item["content"] for item in body]
    if kind in ("create", "update"):
        return [body["content"]] if body.get("content") else []
    if kind == "agent_spawn":
        return [body["content"]]
    return []


def _prefetch_refs(root, call, stored, branch):
    """Issue references in a call's task texts and in a branch that just changed, read before the lock."""
    known = {t.get("content") for t in (stored or {}).get("tasks", []) if isinstance(t, dict)}
    texts = [t for t in _call_texts(call) if t not in known and pr_refs.maybe_ref(t)]
    branch_changed = bool(branch) and branch != (stored or {}).get("branch") and pr_refs.maybe_ref(branch)
    if not texts and not branch_changed:
        return {"branch": [], "texts": {}}
    ctx = pr_refs.load_context(root, with_remotes=False)
    if not ctx["github"] and not ctx["jira"]:
        return {"branch": [], "texts": {}}
    if ctx["github"] and texts:
        ctx = pr_refs.load_context(root)  # the bound repository is checked against the remotes
    return {
        "branch": pr_refs.extract_refs(branch, ctx, "branch") if branch_changed else [],
        "texts": {t: pr_refs.extract_refs(t, ctx, "task") for t in texts},
    }


def _apply_refs(rec, prefetched, before, now):
    """Attach the prefetched references: the branch's to the session, a new task's text to that task."""
    if prefetched["branch"]:
        refs = _list_of(rec, "refs")
        known = {pr_refs.ref_identity(r) for r in refs}
        for ref in prefetched["branch"]:
            if len(refs) < MAX_REFS and pr_refs.ref_identity(ref) not in known:
                rec.setdefault("refs", refs)
                refs.append(dict(ref, seen_at=now))
    for task in rec["tasks"]:
        found = prefetched["texts"].get(task["content"])
        if found and task["key"] not in before and not task.get("refs"):
            task["refs"] = [dict(ref) for ref in found]


def _fix_prs(rec, now, ctx):
    """Fix the membership of every unfixed PR/MR mark at this Stop. Returns the marks fixed (valid ones).

    Members: every completed, visible task of the session completed since the previous mark's
    ``fixed_at`` (else since the session began or last resumed), up to now, not already a member of
    another mark. The first mark in the Stop takes them; a later one in the same Stop has none.
    """
    prs = [p for p in _list_of(rec, "prs") if isinstance(p, dict)]
    pending = [p for p in prs if p.get("fixed_at") is None]
    if not pending:
        return []
    claimed = {k for p in prs for k in (p.get("task_keys") or []) if isinstance(k, str)}
    fixed = [p["fixed_at"] for p in prs if _number(p.get("fixed_at"))]
    since = max(fixed) if fixed else None
    floor = max(rec.get("created_at") or 0, rec.get("resumed_at") or 0)
    hidden = _hidden_keys(rec)
    keys = []
    for task in sorted(rec["tasks"], key=_task_order):
        if not _shown(task) or task["key"] in hidden or task["key"] in claimed or task["status"] != "completed":
            continue
        done_at = _completed_at(task)
        if done_at is None or done_at > now:
            continue
        if (done_at > since) if since is not None else (done_at >= floor):
            keys.append(task["key"])
    marks, vouched = [], {}
    for index, pr in enumerate(pending):
        pr["task_keys"] = list(keys) if index == 0 else []
        pr["fixed_at"] = now
        parts = pr_refs.mark_parts(pr)
        if parts and _mark_ok(pr, parts, ctx, vouched):
            marks.append({
                "kind": parts["kind"], "number": parts["number"],
                "url": pr_refs.build_link(pr_refs.LINK_KIND[parts["kind"]], parts["host"], parts["repo"], parts["number"]),
            })
    return marks


# ── derived state ────────────────────────────────────────────────────────────


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _has_running_work(rec):
    """A task or an agent is still going: an ``in_progress`` task, or a review window awaiting one."""
    return any(
        t.get("status") == "in_progress" and t.get("removed_at") is None for t in rec.get("tasks") or ()
    ) or any(w.get("resolved_at") is None and w.get("pending", 0) > 0 for w in _windows(rec))


def _session_status(rec, now, ended_after=None):
    """``ended``, ``idle`` or ``active``. ``ended_after=None`` takes the defaults, where an idle
    session with nothing running ends sooner; a number applies to every session."""
    idle_at = rec.get("idle_at")
    idle = _number(idle_at) and idle_at >= rec.get("updated_at", 0)
    if ended_after is None:
        ended_after = IDLE_ENDED_AFTER if idle and not _has_running_work(rec) else DEFAULT_ENDED_AFTER
    if rec.get("ended_at") or now - rec.get("last_seen_at", 0) > ended_after:
        return "ended"
    return "idle" if idle else "active"


def _durations(history, until, review_spans=()):
    """Seconds per provider status. Time inside a review window belongs to ``in_review`` only,
    so the columns partition the task's life instead of overlapping."""
    totals = {"pending": 0, "in_progress": 0, "completed": 0}
    for index, entry in enumerate(history):
        end = history[index + 1]["at"] if index + 1 < len(history) else until
        inside = sum(max(0, min(end, b) - max(entry["at"], a)) for a, b in review_spans)
        seconds = max(0, int(end - entry["at"] - inside))
        totals[entry["status"]] = totals.get(entry["status"], 0) + seconds
    return totals


def _worktree_view(value):
    """A stored worktree as the JSON contract shows it; anything malformed is null."""
    if not isinstance(value, dict) or not isinstance(value.get("path"), str) or not value["path"]:
        return None
    branch = value.get("branch")
    return {"path": value["path"], "branch": branch if isinstance(branch, str) and branch else None}


def _minus(start, end, spans):
    """``[(start, end)]`` with every span in ``spans`` cut out of it."""
    pieces = [(start, end)]
    for a, b in spans:
        cut = []
        for lo, hi in pieces:
            if b <= lo or a >= hi:
                cut.append((lo, hi))
                continue
            if a > lo:
                cut.append((lo, a))
            if b < hi:
                cut.append((b, hi))
        pieces = cut
    return pieces


def _pr_spans(history, pr, until, review_spans):
    """Where a task sat in the PR/MR Created column: from its mark's fix until the merge, the task
    leaving ``completed`` or ``until``, with any review window cut out (In Review wins)."""
    if pr is None or not _number(pr.get("fixed_at")):
        return []
    start = pr["fixed_at"]
    end = min(until, pr["merged_at"]) if _number(pr.get("merged_at")) else until
    for entry in history:
        if entry["at"] > start and entry["status"] != "completed":
            end = min(end, entry["at"])
            break
    return _minus(start, end, review_spans) if end > start else []


def _task_view(task, session_status, now, stale_after, until, member=None, review_spans=(), pr=None, refs=()):
    history = [h for h in task.get("history", []) if isinstance(h, dict) and _number(h.get("at"))]
    if not history:
        history = [{"status": task["status"], "at": task["created_at"]}]
    since = history[-1]["at"]
    column = "in_review" if member else _column(task["status"])
    if (column == "done" and task["status"] == "completed" and pr is not None and pr["state"] == "open"
            and _number(pr.get("fixed_at")) and since <= pr["fixed_at"]):
        column = "pr_created"
    pr_spans = _pr_spans(history, pr, until, review_spans)
    completed_at = None
    if task["status"] == "completed":
        completed_at = since
    return {
        "key": task["key"],
        "content": task["content"],
        "owner": task["owner"],
        "agent_type": task.get("agent_type"),
        "kind": "agent" if _is_agent(task) else "direct" if _is_direct(task) else "todo",
        # Additive: a direct card's turns (`{"text", "at"}`, oldest first); empty on any other kind.
        "turns": [dict(t) for t in task.get("turns") or [] if isinstance(t, dict)] if _is_direct(task) else [],
        "failed": bool(task.get("failed")),
        "interrupted": bool(task.get("interrupted")),
        # Additive: the linked worktree the task was started in (`{"path", "branch"}`), else null.
        "worktree": _worktree_view(task.get("worktree")),
        "status": task["status"],
        "column": column,
        "created_at": task["created_at"],
        "status_since": since,
        "completed_at": completed_at,
        "durations": dict(
            _durations(history, until, list(review_spans) + pr_spans),
            in_review=int(sum(end - start for start, end in review_spans)),
            pr_created=int(sum(end - start for start, end in pr_spans)),
        ),
        "review": dict(member) if member else None,
        "stale": task["status"] == "in_progress"
        and not member
        and session_status != "ended"
        and now - since > stale_after,
        "abandoned": column not in ("done", "pr_created") and session_status == "ended"
        and not _is_waiting_direct(task),
        # Additive: the PR/MR the task shipped in (`{"kind", "number", "url", "state"}`), else null.
        "pr": {k: pr[k] for k in ("kind", "number", "url", "state")} if pr is not None else None,
        # Additive: the issue references that apply to the task (`{"system", "key", "url"}`).
        "refs": list(refs),
    }


def _task_order(task):
    """Creation time, then creation sequence: ``t2`` before ``t10``, not after it."""
    match = re.search(r"(\d+)$", str(task.get("key", "")))
    return (task.get("created_at", 0), int(match.group(1)) if match else 0)


def resume_command(root, provider, session_id, cwd=None):
    """One line that reopens the session where it was started.

    Providers look a session up by working directory, so a session begun in a linked
    worktree or a subdirectory only resumes from there; the project root is the fallback
    when the recorded directory is gone or was never recorded.
    """
    base = RESUME.get(provider)
    if not base:
        return None
    if not isinstance(session_id, str) or session_id.startswith("-") or not _SAFE_KEY.match(session_id):
        return None
    where = cwd if isinstance(cwd, str) and cwd and os.path.isdir(cwd) else root
    if os.name == "nt":
        # `cd '<p>' && …` fails in PowerShell 5 (no `&&`) and cmd.exe cannot quote it; a
        # PowerShell literal path (single quotes doubled) joined with `;` is valid in 5 and 7.
        literal = str(where).replace("'", "''")
        return "Set-Location -LiteralPath '{}'; {} {}".format(literal, base, session_id)
    return "cd {} && {} {}".format(shlex.quote(str(where)), base, shlex.quote(session_id))


def _counts(views):
    counts = {"todo": 0, "in_progress": 0, "done": 0, "in_review": 0, "pr_created": 0}
    for view in views:
        counts[view["column"]] += 1
    counts["total"] = len(views)
    return counts


def _merge_entries(rec):
    """The well-formed merge entries of a record (malformed ones are skipped, never repaired)."""
    found = []
    for entry in _list_of(rec, "merges"):
        if not isinstance(entry, dict) or entry.get("kind") not in ("pr", "mr", "git") or not _number(entry.get("at")):
            continue
        number = entry.get("number")
        number = number if isinstance(number, int) and not isinstance(number, bool) else None
        text = lambda name: entry[name] if isinstance(entry.get(name), str) else None  # noqa: E731
        found.append({
            "kind": entry["kind"], "number": number, "host": text("host"), "repo": text("repo"),
            "branch": pr_refs.clean_branch(entry.get("branch")), "at": entry["at"],
        })
    return found


def _view_context(root, records):
    """What a view derives PR/MR state from: the links context and every merge of every session of the project.

    ``vouched`` holds, per other bound project a mark names (``via``), the links context widened with
    that project's remotes (``None`` once it is unbound); ``hosts`` is the context ``link_hosts`` is
    emitted from, so the app accepts a self-hosted GitLab of such a project too.
    """
    links = pr_refs.load_context(root)
    vouched = {}
    for rec in records:
        for entry in _list_of(rec, "prs"):
            via = entry.get("via") if isinstance(entry, dict) else None
            if isinstance(via, str) and via not in vouched:
                vouched[via] = _via_context(via, links)
    extra = [r for ctx in vouched.values() if ctx for r in ctx["remotes"]]
    return {
        "links": links,
        "vouched": vouched,
        "hosts": dict(links, remotes=list(links["remotes"]) + extra) if extra else links,
        "merges": [m for rec in records for m in _merge_entries(rec)],
    }


def _merged_at(pr, merges):
    """When a merge of ``pr`` was observed in any session of the project, else ``None``.

    A merge matches by repository and number, or by the branch the mark was created from when the
    merge was seen after the mark.
    """
    times = []
    for merge in merges:
        by_number = (
            merge["number"] == pr["number"] and merge["kind"] == pr["kind"] and merge["repo"] is not None
            and merge["repo"].lower() == pr["repo"].lower() and merge["host"] in (None, pr["host"])
        )
        by_branch = bool(merge["branch"]) and merge["branch"] == pr.get("head") and merge["at"] >= pr["seen_at"]
        if by_number or by_branch:
            times.append(merge["at"])
    return min(times) if times else None


def _session_prs(rec, context):
    """The session's PR/MR marks that still validate, URLs rebuilt from their parts, with merge state.

    A mark whose host, repository or shape no longer passes (the record is hand-editable JSON, the
    remotes and integrations change) is omitted from every view; the record keeps it.
    """
    found = []
    for entry in _list_of(rec, "prs"):
        parts = pr_refs.mark_parts(entry)
        seen = entry.get("seen_at") if isinstance(entry, dict) else None
        if parts is None or not _number(seen) or not _mark_ok(entry, parts, context["links"], context.setdefault("vouched", {})):
            continue
        head = pr_refs.clean_branch(entry.get("head"))
        mark = dict(parts, head=head, seen_at=seen)
        merged_at = _merged_at(mark, context["merges"])
        keys = [k for k in (entry.get("task_keys") or []) if isinstance(k, str)]
        found.append(dict(
            parts, head=head, fixed_at=entry.get("fixed_at"), task_keys=keys, merged_at=merged_at,
            state="merged" if merged_at is not None else "open",
            url=pr_refs.build_link(pr_refs.LINK_KIND[parts["kind"]], parts["host"], parts["repo"], parts["number"]),
        ))
    return found


def _task_refs(rec, task, context):
    """Issue references for a task: the session's seen at or before its creation, then its own, de-duplicated."""
    stored = [r for r in _list_of(rec, "refs") if isinstance(r, dict) and _number(r.get("seen_at"))]
    stored.sort(key=lambda r: r["seen_at"])
    entries = [r for r in stored if r["seen_at"] <= task["created_at"]]
    entries += [r for r in task.get("refs") or [] if isinstance(r, dict)]
    out, seen = [], set()
    for entry in entries:
        view = pr_refs.ref_view(entry, context["links"])
        if view is not None and view["url"] not in seen:
            seen.add(view["url"])
            out.append(view)
    return out


def session_view(rec, root, now, stale_after=DEFAULT_STALE_AFTER, ended_after=None, context=None):
    """One session as the board shows it, or ``None`` when it has no task to show.

    ``context`` is :func:`_view_context`; a caller showing a whole project builds it once. Alone, a
    session derives merge state from its own record only.
    """
    context = context or _view_context(root, [rec])
    status = _session_status(rec, now, ended_after)
    until = now
    if status == "ended":
        until = rec.get("ended_at") or rec.get("last_seen_at") or now
    # The fix rule depends on task state, so it is re-evaluated here on a copy; the stored
    # record only ever changes through a hook call.
    rec = copy.deepcopy(rec)
    _expire(rec, now)
    _sweep_reviews(rec, rec.get("updated_at") or now)
    if status == "ended":
        _settle_ended_direct(rec, until)
    members = _review_members(rec)
    spans = _review_spans(rec, until)
    shown = {t["key"] for t in _visible(rec)}
    prs = _session_prs(rec, context)
    pr_of = {}
    for pr in prs:
        for key in pr["task_keys"]:
            pr_of.setdefault(key, pr)
    views = [
        _task_view(
            task, status, now, stale_after, until, members.get(task["key"]), spans.get(task["key"], ()),
            pr_of.get(task["key"]), _task_refs(rec, task, context),
        )
        for task in sorted(rec["tasks"], key=_task_order)
        if isinstance(task, dict) and task["key"] in shown
    ]
    if not views:
        return None
    activity = max(v for v in (rec.get("updated_at"), rec.get("last_seen_at"), 0) if _number(v))
    # The provider's current title wins over the stored one: a rename between hooks shows up.
    title = live_title(rec) or rec.get("title")
    return {
        "session_id": rec["session_id"],
        # The title the provider shows for the session (see `session_title`); None until one is seen.
        "title": title if isinstance(title, str) and title else None,
        "provider": rec.get("provider"),
        "branch": rec.get("branch"),
        "cwd": rec.get("cwd"),
        "status": status,
        "created_at": rec.get("created_at"),
        "last_activity_at": activity,
        "ended_at": rec.get("ended_at"),
        "resume_command": resume_command(root, rec.get("provider"), rec["session_id"], rec.get("cwd")),
        "counts": _counts(views),
        # Additive: the session's PR/MR marks (`{"kind", "number", "url", "state", "head"}`).
        "prs": [{k: pr[k] for k in ("kind", "number", "url", "state", "head")} for pr in prs],
        "tasks": views,
    }


def _project_records(root, project_id):
    directory = tasks_dir(root, project_id)
    try:
        names = sorted(n for n in os.listdir(str(directory)) if n.endswith(".json") and not n.startswith("."))
    except OSError:
        return []
    records = []
    for name in names:
        rec = _load(directory / name)
        if rec is not None and isinstance(rec.get("session_id"), str):
            records.append(rec)
        else:
            _report_unreadable(directory / name)
    return records


#: ``(path, mtime)`` of every record already reported as unreadable by this process: a watcher
#: polls every second and must say it once, not forever.
_REPORTED_UNREADABLE = set()


def _report_unreadable(path):
    """Name a record this build cannot read. It stays on disk untouched and off the board."""
    try:
        stamp = (str(path), os.stat(str(path)).st_mtime_ns)
    except OSError:
        return
    if stamp in _REPORTED_UNREADABLE:
        return
    _REPORTED_UNREADABLE.add(stamp)
    _warn("task board: {} is unreadable or of an unknown schema and is left out of the board".format(path))


def project_view(root, project_id, now, since=None, stale_after=DEFAULT_STALE_AFTER, ended_after=None):
    """One project as the board shows it, or ``None`` when no session has a task."""
    sessions = []
    records = _project_records(root, project_id)
    context = _view_context(root, records) if records else None
    for rec in records:
        try:
            view = session_view(rec, root, now, stale_after, ended_after, context)
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
        if view is None:
            continue
        if since is not None and view["last_activity_at"] < since:
            continue
        sessions.append(view)
    if not sessions:
        return None
    sessions.sort(key=lambda s: (-s["last_activity_at"], s["session_id"]))
    all_tasks = [t for s in sessions for t in s["tasks"]]
    return {
        "project_id": project_id,
        "root": str(root),
        "providers": sorted({s["provider"] for s in sessions if s["provider"]}),
        # A session is "active" for the card while it is still open — active or idle.
        "sessions_total": len(sessions),
        "sessions_active": sum(1 for s in sessions if s["status"] != "ended"),
        "counts": _counts(all_tasks),
        # Additive: the hosts this project's links may point at, per link kind (`{"host", "kinds"}`).
        "link_hosts": pr_refs.link_hosts(context.get("hosts") or context["links"]),
        "with_findings": sum(1 for t in all_tasks if (t["review"] or {}).get("state") == "findings"),
        "stale": sum(1 for t in all_tasks if t["stale"]),
        "abandoned": sum(1 for t in all_tasks if t["abandoned"]),
        "last_activity_at": sessions[0]["last_activity_at"],
        # When this derived view was computed: the app renders live figures as
        # `durations[current] + (now - as_of)`.
        "as_of": now,
        "sessions": sessions,
    }


def _bound(project_ids):
    from . import notifications

    return notifications._bound_projects(project_ids)


def collect(project_ids=None, since=None, stale_after=DEFAULT_STALE_AFTER, ended_after=None, now=None):
    """The board: every bound project with at least one task, most recent first."""
    now = int(time.time() if now is None else now)
    projects = []
    for project_id, root in _bound(project_ids):
        try:
            view = project_view(root, project_id, now, since, stale_after, ended_after)
        except DevteamError:
            continue
        if view is not None:
            projects.append(view)
    projects.sort(key=lambda p: (-p["last_activity_at"], p["project_id"]))
    return {
        "generated_at": now,
        "stale_after": stale_after,
        "ended_after": DEFAULT_ENDED_AFTER if ended_after is None else ended_after,
        "idle_ended_after": IDLE_ENDED_AFTER if ended_after is None else ended_after,
        "projects": projects,
    }


# ── watch ────────────────────────────────────────────────────────────────────


class _Stop:
    def __init__(self):
        self.event = threading.Event()
        self.reason = None

    def set(self, reason):
        if self.reason is None:
            self.reason = reason
        self.event.set()


def _watch_stdin(stop, stream=None):
    # EOF means the app is gone; an Electron crash sends no SIGTERM, and a watcher that
    # outlives its reader would poll the disk forever for nobody.
    stream = sys.stdin if stream is None else stream
    try:
        while stream.read(4096):
            pass
    except (OSError, ValueError):
        pass
    stop.set("stdin-closed")


def _stamp(root, project_id):
    try:
        directory = tasks_dir(root, project_id)
        stamp = []
        for name in sorted(os.listdir(str(directory))):
            if name.endswith(".json") and not name.startswith("."):
                stat = os.stat(str(directory / name))
                stamp.append((name, stat.st_mtime_ns, stat.st_size))
        return tuple(stamp)
    except (OSError, DevteamError):
        return None


def watch(
    emit,
    project_ids=None,
    since=None,
    stale_after=DEFAULT_STALE_AFTER,
    ended_after=None,
    interval=1.0,
    heartbeat=30.0,
    rescan=10.0,
    refresh=30.0,
    stop=None,
    watch_stdin=True,
    clock=time.time,
):
    """Stream ``snapshot`` events per changed project until told to stop.

    Events: a ``snapshot`` for every project that already has tasks, ``ready`` once that
    backlog is out, then a ``snapshot`` whenever a project's view changes (or
    ``{"project_id", "removed": true}`` when it no longer has tasks), ``heartbeat`` every
    ``heartbeat`` seconds and ``end`` last — the lifecycle of `notifications.watch`.

    A file's mtime only says the *record* changed. "Stale" and "abandoned" move with the
    clock, so every ``refresh`` seconds each project is recomputed too, and a snapshot is
    emitted only when the view actually differs from the last one sent.
    """
    stop = stop or _Stop()
    if watch_stdin:
        # This loop starts git while the watcher reads: no child may inherit the pipe.
        threading.Thread(target=_watch_stdin, args=(stop, console.detach_stdin()), daemon=True).start()
    previous = None
    if threading.current_thread() is threading.main_thread():
        previous = signal.signal(signal.SIGTERM, lambda *_: stop.set("sigterm"))

    stamps = {}
    last_view = {}  # project id -> serialized view last emitted, or None once removed
    refreshed = {}
    projects = []
    last_rescan = -rescan
    last_beat = clock()

    def scan(project_id, root):
        now = clock()
        stamp = _stamp(root, project_id)
        if stamps.get(project_id, "unset") == stamp and now - refreshed.get(project_id, 0) < refresh:
            return
        stamps[project_id] = stamp
        refreshed[project_id] = now
        try:
            view = project_view(root, project_id, int(now), since, stale_after, ended_after)
        except DevteamError:
            return
        # `as_of` moves on every computation; it is not a change.
        serialized = json.dumps({k: v for k, v in view.items() if k != "as_of"}, sort_keys=True) if view is not None else None
        if project_id in last_view:
            if last_view[project_id] == serialized:
                return
        elif view is None:
            last_view[project_id] = None
            return
        last_view[project_id] = serialized
        if view is not None:
            emit({"event": "snapshot", "project": view})
        else:
            emit({"event": "snapshot", "project": {"project_id": project_id, "removed": True}})

    try:
        first = True
        while not stop.event.is_set():
            now = clock()
            if now - last_rescan >= rescan:
                projects = _bound(project_ids)
                last_rescan = now
                # A project unbound or gone from disk is no longer scanned, so its removal is
                # sent here: `tasks list` already leaves it out.
                bound = {project_id for project_id, _ in projects}
                for project_id in [p for p, view in last_view.items() if view is not None and p not in bound]:
                    last_view[project_id] = None
                    stamps.pop(project_id, None)
                    emit({"event": "snapshot", "project": {"project_id": project_id, "removed": True}})
            for project_id, root in projects:
                scan(project_id, root)
            if first:
                emit({"event": "ready"})
                first = False
            if now - last_beat >= heartbeat:
                emit({"event": "heartbeat", "ts": now})
                last_beat = now
            stop.event.wait(interval)
    except KeyboardInterrupt:
        stop.set("interrupted")
    finally:
        if previous is not None:
            signal.signal(signal.SIGTERM, previous)
    emit({"event": "end", "reason": stop.reason or "stopped"})
    return stop.reason


# ── shared surface ───────────────────────────────────────────────────────────
# What trace.py and insights.py read from this module. They use these names, never the private
# ones, so a change here is visible as a change to a public name.
CLAUDE_AGENT_TOOLS = _CLAUDE_AGENT_TOOLS
CODEX_AGENT_TOOLS = _CODEX_AGENT_TOOLS
as_dict = _dict
as_text = _text
first_text = _first_text
id_text = _id_text
json_objects = _json_objects
async_launch = _async_launch
agent_report = _output
invisible_chars = _INVISIBLE
spawned_agent_id = _spawned_agent_id
spawned_task_path = _spawned_task_path
wait_results = _wait_results
wait_entries = _wait_entries
background_reports = _background_reports
current_turn = _turn
bound_id = _bound_id
bound_projects = _bound
project_records = _project_records
view_context = _view_context
session_status = _session_status
