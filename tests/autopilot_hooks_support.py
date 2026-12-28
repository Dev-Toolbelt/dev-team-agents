"""Fixtures and helpers shared by the test_autopilot_hooks_*.py modules (ADR-0089).

Not named `test*`, so discovery does not collect it. The hook modules run the real bash scripts against a
bound project and iterate `providers.ALL_PROVIDERS` over the per-provider fixture maps below (`CASES`,
`SHELL_SHAPES`); `FixtureParityTest` in test_autopilot_hooks_run.py fails when a provider has no case.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

from devteam_support import BASH, REPO_ROOT, requires_bash
from autopilot_cli_support import PROMPT_PAYLOADS, SESSION, AutopilotCase

from devteam import autopilot, project, providers

sys.path.insert(0, str(REPO_ROOT / "scripts" / "lib"))
import autopilot_guard  # noqa: E402
import codex_hooks_merge  # noqa: E402

HOOKS = REPO_ROOT / "scripts" / "hooks"


QUESTION = "Which database should the new service use?"


OPTIONS = [{"label": "Postgres"}, {"label": "MySQL"}]


LOGGED = re.compile(r"^\[DEVTEAM:AUTOPILOT\] Logged as (D-\d{3,})\. ")


#: Both forms of the waiting marker: the invisible link reference definition and the older HTML comment.
WAITING_MARKERS = {"invisible": "All steps wait on you.\n\n[//]: # (autopilot: waiting)",
                   "html comment": "All steps wait on you.\n<!-- autopilot: waiting -->"}


#: Looks like the new form but is not a whole line, so the stop is still blocked.
NOT_WAITING = {"inline": "All steps wait on you. [//]: # (autopilot: waiting) as I said.",
               "backticks": "Write `<!-- autopilot: waiting -->` when idle.",
               "followed by text": "[//]: # (autopilot: waiting)\nAnd one more thing.",
               "four-space code block": "Example:\n\n    <!-- autopilot: waiting -->",
               "tab code block": "Example:\n\n\t<!-- autopilot: waiting -->"}


def _text(provider):
    """Per-provider text: the CLI folds an identical question within seconds into one entry."""
    return "{} ({})".format(QUESTION, provider)


def _question(provider):
    questions = [{"question": _text(provider), "options": OPTIONS}]
    if provider == "claude":
        return {"session_id": SESSION, "hook_event_name": "PreToolUse", "tool_name": "AskUserQuestion",
                "tool_use_id": "t1", "tool_input": {"questions": questions}}
    if provider == "codex":
        return {"session_id": SESSION, "turn_id": "t1", "hook_event_name": "PreToolUse", "tool_name": "request_user_input",
                "tool_input": {"questions": [dict(questions[0], id="q1")]}}
    return {"sessionID": SESSION, "tool": "question", "tool_name": "AskUserQuestion", "tool_use_id": "c1",
            "tool_input": {"questions": questions}, "args": {"questions": questions}}


def _permission(provider):
    if provider == "claude":
        return {"session_id": SESSION, "hook_event_name": "PermissionRequest", "tool_name": "Bash",
                "tool_input": {"command": "pip install requests-claude", "description": "install"}}
    if provider == "codex":
        return {"session_id": SESSION, "turn_id": "t2", "hook_event_name": "PermissionRequest", "tool_name": "Bash",
                "tool_input": {"command": "pip install requests-codex", "description": None}}
    return {"sessionID": SESSION, "session_id": SESSION, "hook_event_name": "permission.asked", "request_id": "per_1",
            "permission": "bash", "patterns": ["pip install requests-opencode"]}


def _bash(provider, command):
    if provider == "claude":
        return {"session_id": SESSION, "hook_event_name": "PreToolUse", "tool_name": "Bash",
                "tool_input": {"command": command, "description": "x"}}
    if provider == "codex":
        return {"session_id": SESSION, "turn_id": "t1", "hook_event_name": "PreToolUse", "tool_name": "Bash",
                "tool_input": {"command": command}}
    return {"sessionID": SESSION, "tool": "bash", "tool_name": "Bash", "tool_use_id": "c1",
            "tool_input": {"command": command}, "args": {"command": command}}


def _shell(shape, command):
    """A shell call in one of a provider's spellings (``SHELL_SHAPES``): Codex also runs ``exec_command``."""
    if shape == "codex-exec":
        return {"session_id": SESSION, "turn_id": "t1", "hook_event_name": "PreToolUse", "tool_name": "exec_command",
                "tool_input": {"cmd": ["bash", "-lc", command], "workdir": "."}}
    if shape == "codex-exec-string":
        return {"session_id": SESSION, "turn_id": "t1", "hook_event_name": "PreToolUse", "tool_name": "exec_command",
                "tool_input": {"cmd": command}}
    return _bash(shape, command)


#: Every shell-call spelling per provider; a provider added to `ALL_PROVIDERS` without one fails
#: `FixtureParityTest` (pattern: tests/test_staged_secret_guard.py).
SHELL_SHAPES = {"claude": ["claude"], "codex": ["codex", "codex-exec", "codex-exec-string"], "opencode": ["opencode"]}


def _shapes():
    return [(provider, shape) for provider in providers.ALL_PROVIDERS for shape in SHELL_SHAPES[provider]]


def _edit(provider, path):
    """A file write to ``path`` in each provider's own tool and argument shape."""
    if provider == "claude":
        return {"session_id": SESSION, "hook_event_name": "PreToolUse", "tool_name": "Write",
                "tool_input": {"file_path": path, "content": "{}"}}
    if provider == "codex":
        patch = "*** Begin Patch\n*** Add File: {}\n+{{}}\n*** End Patch\n".format(path)
        return {"session_id": SESSION, "turn_id": "t1", "hook_event_name": "PreToolUse", "tool_name": "apply_patch",
                "tool_input": {"command": patch}}
    return {"sessionID": SESSION, "tool": "write", "tool_name": "Write", "tool_input": {"filePath": path, "content": "{}"},
            "args": {"filePath": path, "content": "{}"}}


def _mcp(provider, name, server="github", **fields):
    """An MCP tool call: ``mcp__server__tool`` on Claude Code and Codex, ``server_tool`` on opencode."""
    arguments = dict({"pullNumber": 1}, **fields)
    if provider == "opencode":
        return {"sessionID": SESSION, "tool": "{}_{}".format(server, name), "tool_use_id": "c1", "args": arguments}
    return {"session_id": SESSION, "hook_event_name": "PreToolUse", "tool_name": "mcp__{}__{}".format(server, name),
            "tool_input": arguments}


def _deny_message(provider, stdout):
    """The deny decision of a permission script's stdout, per provider, and the message it carries."""
    body = json.loads(stdout)
    if provider == "opencode":
        assert body["status"] == "deny", body
        return body["message"]
    assert body["hookSpecificOutput"]["hookEventName"] == "PermissionRequest", body
    assert body["hookSpecificOutput"]["decision"]["behavior"] == "deny", body
    return body["hookSpecificOutput"]["decision"]["message"]


#: One case per provider; a provider added to `ALL_PROVIDERS` without one fails `FixtureParityTest`.
CASES = {
    "claude": {"env": {}, "question": _question, "permission": _permission, "bash": _bash, "edit": _edit, "mcp": _mcp,
               "stop": lambda marker=None: {"session_id": SESSION, "hook_event_name": "Stop", "stop_hook_active": False,
                                            "transcript_path": "TRANSCRIPT"}},
    "codex": {"env": {}, "question": _question, "permission": _permission, "bash": _bash, "edit": _edit, "mcp": _mcp,
              "stop": lambda marker=None: {"session_id": SESSION, "turn_id": "t3", "hook_event_name": "Stop",
                                           "stop_hook_active": False, "last_assistant_message": marker or "step done"}},
    "opencode": {"env": {"DEVTEAM_PROVIDER": "opencode"}, "question": _question, "permission": _permission, "bash": _bash,
                 "edit": _edit, "mcp": _mcp,
                 "stop": lambda marker=None: {"session_id": SESSION, "last_assistant_message": marker or "step done"}},
}


@requires_bash()
class HookCase(AutopilotCase):
    """A bound, committed project on a feature branch; the hooks run against the real store."""

    #: Absolute, so a subclass that also runs on Windows never reaches WSL's launcher. None only without bash.
    bash_exe = BASH

    def setUp(self):
        super().setUp()
        # The hooks read the wall clock, so the run and its armings are made with it too.
        self.t0 = int(time.time())
        self.state = project.state_dir(self.root)

    def run_hook(self, script, payload, provider="claude", env=None, as_file=False, cwd=None, hooks=HOOKS):
        environ = {k: v for k, v in os.environ.items()
                   if k not in ("DEVTEAM_UNATTENDED_RUN", "DEVTEAM_PROVIDER", "DEVTEAM_HOOK_PAYLOAD", "CLAUDE_PROJECT_DIR")}
        environ.update(GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_SYSTEM="/dev/null",
                       XDG_CONFIG_HOME=str(self.tmp / "xdg"))
        environ.update(CASES[provider]["env"])
        environ.update(env or {})
        text = payload if isinstance(payload, str) else json.dumps(payload)
        if as_file:
            path = self.tmp / "stop-payload.json"
            path.write_text(text, encoding="utf-8")
            environ["DEVTEAM_HOOK_PAYLOAD"] = str(path)
            text = ""
        return subprocess.run([self.bash_exe, str(Path(hooks) / script)], input=text, capture_output=True, text=True,
                              cwd=str(cwd or self.root), env=environ, timeout=120)

    def entries(self, run):
        return autopilot.read_entries(self.run_dir(run))

    def armed_file(self, session):
        return autopilot._armed_dir(self.root) / "{}.json".format(session)

    def transcript(self, text):
        path = self.tmp / "transcript.jsonl"
        path.write_text(json.dumps({"type": "assistant", "message": {"role": "assistant",
                                    "content": [{"type": "text", "text": text}]}}) + "\n", encoding="utf-8")
        return str(path)

    def stop_payload(self, provider, marker=None):
        payload = CASES[provider]["stop"](marker)
        if payload.get("transcript_path"):
            payload["transcript_path"] = self.transcript(marker or "step done")
        return payload

    def pause(self):
        self.assertTrue(autopilot.pause(self.root, PROMPT_PAYLOADS["claude"]("hello"))["paused"])


#: What marks a tool call as a sub-agent's, per provider: Claude Code and Codex send `agent_id` / `agent_type`
#: (Codex keeps the parent's `session_id`), opencode a child session with a `parent_id`.
SUBAGENT_MARKS = {"claude": {"agent_id": "a-1", "agent_type": "Explore"},
                  "codex": {"agent_id": "a-1", "agent_type": "scratch-writer"},
                  "opencode": {"parent_id": SESSION}}


def git(root, *args):
    return subprocess.run(["git", *args], cwd=str(root), check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          env=dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@e", GIT_COMMITTER_NAME="t",
                                   GIT_COMMITTER_EMAIL="t@e")).stdout.decode().strip()


PUSH = "git push origin feat/overnight"
