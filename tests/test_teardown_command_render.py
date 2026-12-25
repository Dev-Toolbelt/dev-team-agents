"""`/devteam:teardown` renders on every provider with its write forms and closing pointers (ADR-0125)."""

import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from devteam_support import REPO_ROOT, rmtree

from devteam import providers

RENDERER = REPO_ROOT / "scripts" / "lib" / "render_provider.py"


def _read(path):
    return path.read_text(encoding="utf-8")


def _claude(target, name):
    return _read(target / ".claude/commands/devteam" / (name + ".md"))


def _opencode(target, name):
    raw = _read(target / ".opencode/commands.snippet.jsonc")
    snippet = json.loads("\n".join(line for line in raw.splitlines() if not line.startswith("//")))
    return snippet["devteam:" + name]["template"]


def _codex(target, name):
    return _read(target / ".codex/skills" / ("devteam-" + name) / "SKILL.md")


#: One entry per provider: how to read a rendered command, how it names teardown, and its choice tool.
CASES = {
    "claude": {"read": _claude, "pointer": "/devteam:teardown", "question": "AskUserQuestion"},
    "opencode": {"read": _opencode, "pointer": "/devteam:teardown", "question": "`question`"},
    "codex": {"read": _codex, "pointer": "$devteam-teardown", "question": "request_user_input"},
}

#: The CLI forms the command body runs; a renderer must hand each one over unchanged.
IDLE_FORM = "devteam docker down --path '<checkout_root>' --project 'N' --if-idle --json"
REMOVED_WORKTREE_FORM = "devteam docker down --path 'P' --project 'N' --json"
FORMS = (
    "devteam git cleanup --apply --path 'P' --digest D",
    "devteam docker status --volumes --path 'P' --json",
    REMOVED_WORKTREE_FORM,
    IDLE_FORM,
    "--volumes --expect '<volumes.digest>'",
    "devteam docker clean --apply --orphans --project 'N'",
    "devteam process list --path 'P'",
    "devteam process stop --path 'P'",
    "devteam temp list --path 'P'",
    "devteam temp clean --apply --path 'P'",
)


class TeardownRenderTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = Path(tempfile.mkdtemp(prefix="devteam-test-"))
        cls.addClassCleanup(rmtree, str(tmp), True)
        cls.targets = {}
        for provider in providers.ALL_PROVIDERS:
            target = tmp / provider
            target.mkdir()
            subprocess.run(
                [sys.executable, str(RENDERER), "--provider", provider,
                 "--source-dir", str(REPO_ROOT), "--target-dir", str(target)],
                check=True, capture_output=True, text=True, encoding="utf-8",
            )
            cls.targets[provider] = target

    def _command(self, provider, name):
        return CASES[provider]["read"](self.targets[provider], name)

    def test_every_provider_has_a_case(self):
        self.assertEqual(set(CASES), set(providers.ALL_PROVIDERS))

    def test_the_command_keeps_its_write_forms_and_choice_tool(self):
        for provider in providers.ALL_PROVIDERS:
            text = self._command(provider, "teardown")
            for needle in FORMS + (CASES[provider]["question"],):
                with self.subTest(provider=provider, needle=needle):
                    self.assertIn(needle, text)

    def test_only_the_idle_stack_form_carries_if_idle(self):
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                spans = re.findall(r"`(devteam docker down [^`]*)`", self._command(provider, "teardown"))
                self.assertEqual([s for s in spans if "--if-idle" in s], [IDLE_FORM])
                self.assertIn(REMOVED_WORKTREE_FORM, spans)

    def test_merge_and_sprint_name_the_command(self):
        for provider in providers.ALL_PROVIDERS:
            for name in ("merge", "sprint"):
                with self.subTest(provider=provider, command=name):
                    self.assertIn(CASES[provider]["pointer"], self._command(provider, name))


if __name__ == "__main__":
    unittest.main()
