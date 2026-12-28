"""Base case, helpers and fixtures shared by the autopilot CLI and hook test modules.

Not named `test*`, so discovery does not collect it.
"""

from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path

from devteam_support import StoreTestCase

from devteam import autopilot
from devteam.errors import DevteamError

SESSION = "sess-1"

WINDOWS = os.name == "nt"


def same_path(left, right):
    """Two paths as git may print them: `\\` or `/`, any case on Windows, 8.3 short names resolved."""
    def norm(value):
        return os.path.normcase(os.path.realpath(str(value))).replace("\\", "/")
    return norm(left) == norm(right)


def conf_path(path):
    """A path as a gitconfig value: forward slashes, because a backslash there is an escape (`\\U` is a fatal error)."""
    return Path(path).as_posix()


GIT_ENV = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@e", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@e")

#: A typed activation as each provider's user writes it, and the payload shape each provider's
#: UserPromptSubmit hook sends around it. One entry per provider in `providers.ALL_PROVIDERS`.
PROMPT_PAYLOADS = {
    "claude": lambda prompt, session=SESSION: {
        "hook_event_name": "UserPromptSubmit", "session_id": session, "transcript_path": "/t.jsonl", "prompt": prompt},
    "codex": lambda prompt, session=SESSION: {
        "hook_event_name": "UserPromptSubmit", "session_id": session, "turn_id": "t1", "transcript_path": "/t.jsonl",
        "prompt": prompt},
    "opencode": lambda prompt, session=SESSION: {"session_id": session, "prompt": prompt},
}
TYPED = {"claude": "/devteam:sprint build it", "codex": "$devteam-sprint build it", "opencode": "/devteam:sprint build it"}

CHOSEN_LABEL = "Autopilot — local commits only"
PUSH_LABEL = "Autopilot — push the run branch"
PR_LABEL = "Autopilot — push the run branch and open a draft PR"
OTHER_LABEL = "Run attended"
#: The pre-flight close: the three run labels and `Run attended` (ADR-0089, skills/shared/autopilot).
OPTIONS = [{"label": CHOSEN_LABEL, "description": "Recommended"}, {"label": PUSH_LABEL}, {"label": PR_LABEL},
           {"label": OTHER_LABEL}]


def _chosen(provider, label, question="Run mode?", options=None):
    asked = [{"question": question, "options": options or OPTIONS}]
    if provider == "claude":
        return {"hook_event_name": "PostToolUse", "session_id": SESSION, "tool_name": "AskUserQuestion",
                "tool_input": {"questions": asked},
                "tool_response": {"questions": asked, "answers": {question: label}}}
    if provider == "codex":
        return {"hook_event_name": "PostToolUse", "session_id": SESSION, "turn_id": "t1", "tool_name": "request_user_input",
                "tool_input": {"questions": [dict(asked[0], id="mode")]},
                "tool_response": {"answers": {"mode": {"answers": [label]}}}}
    return {"session_id": SESSION, "tool": "question", "tool_name": "AskUserQuestion", "tool_input": {"questions": asked},
            "output": 'User has answered your questions: "{}"="{}". You can now continue.'.format(question, label)}


CHOSEN_PAYLOADS = {name: (lambda label, name=name, **kw: _chosen(name, label, **kw)) for name in ("claude", "codex", "opencode")}


def git(root, *args):
    return subprocess.run(["git", *args], cwd=str(root), env=GIT_ENV, check=True, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE).stdout.decode().strip()


def claim_all(root, path=None, now=None):
    """What the PreToolUse guard does for each session's own `start` call: stamp a claim on every live arming."""
    now = autopilot._now() if now is None else now
    for _path, arming in autopilot._load_armings(root, now):
        autopilot.claim_start(root, {"session_id": arming["session_id"]}, path or root, now=now)


class AutopilotCase(StoreTestCase):
    def setUp(self):
        super().setUp()
        self.install_version("3.0.0", activate=True)
        self.root = self.new_project()
        code, _out, err = self.run_cli("bind", str(self.root), "--json")
        self.assertEqual(code, 0, err)
        (self.root / "docs" / "plan.md").write_text("# plan\n", encoding="utf-8")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "bind and plan")
        git(self.root, "checkout", "-qb", "feat/overnight")
        # The CLI runs in a subprocess on the real clock, so the run scan and the tests share it: no test depends
        # on the wall clock passing a fixed date.
        self.t0 = int(time.time())

    def arm(self, provider="claude", session=SESSION, now=None):
        return autopilot.arm(self.root, PROMPT_PAYLOADS[provider](TYPED[provider], session), provider=provider,
                             now=now or self.t0)

    def claim(self, path=None, now=None):
        """What the PreToolUse guard does for the session's own `start` call: stamp a claim on every live arming."""
        for _path, arming in self.armings():
            autopilot.claim_start(self.root, {"session_id": arming["session_id"]}, path or self.root, now=now or self.t0)

    def start(self, steps=("one", "two", "three"), claim=True, **kwargs):
        kwargs.setdefault("now", self.t0)
        if claim:
            self.claim(now=kwargs["now"])
        return autopilot.start(self.root, "docs/plan.md", "sprint", steps=steps, **kwargs)["run"]

    def armings(self):
        return autopilot._load_armings(self.root, self.t0)

    def run_dir(self, run):
        return autopilot.runs_dir(self.root) / run["run_id"]

    def stored(self, run):
        return json.loads((self.run_dir(run) / "run.json").read_text())

    def reason(self, call, *args, **kwargs):
        with self.assertRaises(DevteamError) as caught:
            call(*args, **kwargs)
        return caught.exception.details.get("reason"), caught.exception

    def commit(self, name="f.txt"):
        (self.root / name).write_text(name, encoding="utf-8")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "work " + name)

    def started(self, **kwargs):
        self.assertTrue(self.arm()["armed"])
        return self.start(**kwargs)
