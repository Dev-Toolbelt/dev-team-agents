"""Fixtures shared by the test_environment_*.py modules (ADR-0126, ADR-0127).

Not named `test*`, so discovery does not collect it. The store is isolated, Docker is the fake of
`test_docker_cli` and the capture hook is the real bash script.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

from devteam_support import BASH, REPO_ROOT

import test_docker_cli as base
from devteam import environment_approval as approval
from devteam import project, providers

DISPATCHER = REPO_ROOT / "scripts" / "hooks" / "post-tool-use.sh"
CAPTURE_HOOK = REPO_ROOT / "scripts" / "hooks" / "post-tool-use" / "06c-environment-approval.sh"
START = approval.LABELS["start"]
STOP = approval.LABELS["stop"]
QUESTION = "How should the project run?"
CONFIG = {"name": "app", "services": {"db": {"image": "postgres:16"}}}


def _claude(label, options):
    questions = [{"question": QUESTION, "options": options}]
    return {"hook_event_name": "PostToolUse", "session_id": "s1", "tool_name": "AskUserQuestion",
            "tool_input": {"questions": questions},
            "tool_response": {"questions": questions, "answers": {QUESTION: label}}}


def _codex(label, options):
    return {"hook_event_name": "PostToolUse", "session_id": "s1", "turn_id": "t1", "tool_name": "request_user_input",
            "tool_input": {"questions": [{"id": "q1", "question": QUESTION, "options": options}]},
            "tool_response": {"answers": {"q1": {"answers": [label]}}}}


def _opencode(label, options):
    questions = [{"question": QUESTION, "options": options}]
    return {"sessionID": "s1", "tool": "question", "tool_name": "AskUserQuestion", "parent_known": True,
            "tool_input": {"questions": questions},
            "output": 'User has answered your questions: "{}"="{}". You can now continue.'.format(QUESTION, label)}


#: One answered-question shape per provider, and what marks it as a sub-agent's.
ANSWERS = {"claude": _claude, "codex": _codex, "opencode": _opencode}
SUBAGENT_MARKS = {"claude": {"agent_id": "a1"}, "codex": {"agentId": "a1"}, "opencode": {"parent_id": "s0"}}


def answer(provider, label, text, chosen=None, others=()):
    """The provider's answered question offering `label` with description `text`; the user picked `chosen`."""
    options = [{"label": "Run once", "description": "once"}, {"label": label, "description": text}, *others]
    return ANSWERS[provider](label if chosen is None else chosen, options)


def unanswered(payload):
    out = dict(payload)
    out.pop("tool_response", None)
    out.pop("output", None)
    return out


def step(run, phase="start", source="README.md", **extra):
    out = {"run": run, "source": source, **extra}
    if phase:
        out["phase"] = phase
    return out


def mode(*steps, stop=(), inferred=False):
    return {"inferred": inferred, "steps": list(steps), "stop": list(stop)}


class EnvCase(base.UpDownCase):
    """A bound checkout `self.app` and the `devteam environment` leaves."""

    def write(self, rel, text, root=None):
        target = Path(root or self.app) / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(text if isinstance(text, bytes) else text.encode("utf-8"))
        return target

    def env(self, leaf, *args, path=None, expect=0):
        code, body = self.cli("environment", leaf, "--path", str(path or self.app), *args, "--json")
        self.assertEqual(code, expect, body)
        return body

    def show(self, action="start", *args, **kw):
        return self.env("show", *(("--action", action) if action else ()), *args, **kw)

    def request(self, action="start", *args, **kw):
        return self.env("request", "--action", action, *args, **kw)

    def record(self, modes, sources=("README.md",), path=None, expect=0):
        source = self.tmp / "catalog.json"
        source.write_text(json.dumps({"modes": modes, "sources": list(sources)}), encoding="utf-8")
        return self.env("record", "--from", str(source), path=path, expect=expect)

    def compose_project(self):
        """The plain compose stack of `self.app`, catalogued in docker mode."""
        self.compose_file(self.app)
        self.save(config=CONFIG)
        self.write("README.md", "# App\n\n```bash\ndocker compose up -d\n```\n")
        self.record({"docker": mode(step("docker compose up -d"))})

    def native_project(self, run="npm run dev", scripts=None):
        self.write("package.json", json.dumps({"scripts": scripts or {"dev": "vite"}}))
        self.write("README.md", "# App\n\n```bash\n{}\n```\n".format(run))
        self.record({"local": mode(step(run, service="web"))})

    def reasons(self, body):
        return [entry["reason"] for entry in body["ask"]]

    # ── the approval record ─────────────────────────────────────────────

    def record_file(self):
        return approval.record_path(self.app)

    def stored(self):
        path = self.record_file()
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"approvals": {}, "pending": []}

    def approvals(self):
        return [entry for entries in self.stored()["approvals"].values() for entry in entries]

    def hook(self, provider, payload, cwd=None, script=CAPTURE_HOOK):
        """Run the real hook as `provider`'s dispatcher does; it must stay silent and exit 0."""
        environ = {k: v for k, v in os.environ.items() if k not in ("DEVTEAM_PROVIDER", "CLAUDE_PROJECT_DIR")}
        if provider == "opencode":
            environ["DEVTEAM_PROVIDER"] = provider
        body = dict(payload, cwd=str(cwd or self.app))
        done = subprocess.run([BASH, str(script)], input=json.dumps(body), cwd=str(cwd or self.app), env=environ,
                              capture_output=True, text=True, timeout=120)
        self.assertEqual((done.returncode, done.stdout), (0, ""), done.stderr)

    def approve(self, action="start", *args, provider="claude", path=None):
        """The whole user path: request, then the answered question through the capture hook."""
        offered = self.request(action, *args, path=path)
        self.hook(provider, answer(provider, offered["label"], offered["option_text"]), cwd=path)
        return offered

    def forge_approval(self, body):
        """Put an approval for a shown plan straight into the record, as no agent can."""
        from devteam import paths

        record = {"schema": 1, "pending": [], "approvals": {os.path.realpath(body["path"]): [{
            "action": body["action"], "mode": body["mode"], "services": body["services"],
            "plan_digest": body["plan_digest"], "flags": [], "provider": "claude",
            "approved_at": "2026-12-01T00:00:00Z", "machine_id": paths.machine_id()}]}}
        self.record_file().parent.mkdir(parents=True, exist_ok=True)
        self.record_file().write_text(json.dumps(record), encoding="utf-8")

    def project_data(self, root=None):
        return json.loads(project.project_file(root or self.app).read_text(encoding="utf-8"))


ALL_PROVIDERS = providers.ALL_PROVIDERS
