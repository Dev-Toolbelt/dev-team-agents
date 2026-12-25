"""Checks Handoff (ADR-0123) reaches every provider.

Two halves, because `scripts/render-provider.sh` emits only agents and commands: the handoff pointers are
read from the rendered tree, and the canonical section and `tree-state.sh` from a project bound to the
provider, which is where the rendered `.dev-team-agents/...` paths resolve.
"""

import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from devteam_support import BASH, REPO_ROOT, StoreTestCase, requires_git_bash, rmtree

from devteam import bind, providers, versions

RENDER = REPO_ROOT / "scripts" / "render-provider.sh"
SKILL = ".dev-team-agents/skills/shared/scoped-test-execution/SKILL.md"
SCRIPT = ".dev-team-agents/scripts/tree-state.sh"
COMMANDS = ("backend", "frontend", "mobile", "fullstack", "fix", "refactor", "relayout", "sprint",
            "review", "qa", "security", "pr")
AGENTS = ("code-reviewer", "qa-specialist", "security-specialist")
SECTION = "§ Checks Handoff"


def _read(path):
    return path.read_text(encoding="utf-8")


def _opencode_command(target, name):
    raw = _read(target / ".opencode/commands.snippet.jsonc")
    snippet = json.loads("\n".join(line for line in raw.splitlines() if not line.startswith("//")))
    return snippet["devteam:" + name]["template"]


#: One entry per provider: how to read a rendered command and agent, and what a bind needs on PATH.
CASES = {
    "claude": {
        "command": lambda target, name: _read(target / ".claude/commands/devteam" / (name + ".md")),
        "agent": lambda target, name: _read(target / ".claude/agents/dev-team" / (name + ".md")),
        "tools": (),
    },
    "opencode": {
        "command": _opencode_command,
        "agent": lambda target, name: _read(target / ".opencode/agents" / (name + ".md")),
        "tools": ("bash", "python3", "jq"),
    },
    "codex": {
        "command": lambda target, name: _read(target / ".codex/skills" / ("devteam-" + name) / "SKILL.md"),
        "agent": lambda target, name: _read(target / ".codex/agents" / (name + ".toml")),
        "tools": ("bash", "python3"),
    },
}


class ProviderCasesTest(unittest.TestCase):
    def test_every_provider_has_a_case(self):
        self.assertEqual(set(CASES), set(providers.ALL_PROVIDERS))


@requires_git_bash()
class RenderedPointersTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = Path(tempfile.mkdtemp(prefix="devteam-test-"))
        cls.addClassCleanup(rmtree, str(tmp), True)
        cls.targets = {}
        for provider in providers.ALL_PROVIDERS:
            target = tmp / provider
            target.mkdir()
            subprocess.run(
                [BASH, RENDER.as_posix(), "--provider", provider,
                 "--source-dir", REPO_ROOT.as_posix(), "--target-dir", target.as_posix()],
                check=True, capture_output=True, text=True, encoding="utf-8",
            )
            cls.targets[provider] = target

    def test_reviewing_commands_point_at_the_handoff(self):
        for provider in providers.ALL_PROVIDERS:
            for name in COMMANDS:
                with self.subTest(provider=provider, command=name):
                    text = CASES[provider]["command"](self.targets[provider], name)
                    self.assertIn(SECTION, text)

    def test_reviewing_agents_point_at_the_handoff(self):
        for provider in providers.ALL_PROVIDERS:
            for name in AGENTS:
                with self.subTest(provider=provider, agent=name):
                    text = CASES[provider]["agent"](self.targets[provider], name)
                    self.assertIn(SECTION, text)


@requires_git_bash()
class BoundProjectTest(StoreTestCase):
    def setUp(self):
        super().setUp()
        versions.install_from_tree(REPO_ROOT, version="9.9.9", force=True, make_current=True)
        # The Codex installer looks at ~/.codex/prompts; keep it off the real home.
        home = self.tmp / "fake-home"
        home.mkdir()
        patcher = mock.patch.dict(os.environ, {"HOME": str(home)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_bound_project_carries_the_section_and_the_script_it_names(self):
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                missing = [tool for tool in CASES[provider]["tools"] if (BASH if tool == "bash" else shutil.which(tool)) is None]
                if missing:
                    self.skipTest("{} needs {}".format(provider, ", ".join(missing)))
                root = self.new_project("handoff-" + provider)
                bind.bind(root, provider_names=[provider], mode="link")

                skill = _read(root / SKILL)
                self.assertIn("\n## Checks Handoff\n", skill)
                section = skill.split("\n## Checks Handoff\n", 1)[1].split("\n## ", 1)[0]
                referenced = set(re.findall(r"\.dev-team-agents/scripts/[\w./-]+\.sh", section))
                self.assertEqual(referenced, {SCRIPT})
                self.assertTrue((root / SCRIPT).is_file(), SCRIPT)


if __name__ == "__main__":
    unittest.main()
