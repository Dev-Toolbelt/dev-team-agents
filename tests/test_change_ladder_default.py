"""The smallest-complete-change ladder ships off on every provider until its benchmark is approved.

It is switched on per provider by one line in the instruction file that provider reads. Nothing
devteam writes or renders may carry that line, so the default stays off everywhere.
"""

import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from devteam_support import REPO_ROOT, StoreTestCase  # noqa: E402

sys.path.insert(0, str(REPO_ROOT / "scripts" / "lib"))

import render_provider  # noqa: E402
from devteam import instruction_setup as setup  # noqa: E402
from devteam import plugin_instructions as pi  # noqa: E402
from devteam import providers  # noqa: E402

LADDER = REPO_ROOT / "skills/shared/reuse-guidelines/references/smallest-complete-change.md"
LADDER_PATH = ".dev-team-agents/skills/shared/reuse-guidelines/references/smallest-complete-change.md"
IMPLEMENTERS = ("backend-developer", "frontend-developer", "mobile-developer",
                "backend-test-specialist", "frontend-test-specialist")

#: The instruction file the switch line goes into, per provider. A provider added to
#: ALL_PROVIDERS without a row fails the test.
SWITCH_FILES = {
    "claude": "CLAUDE.md",
    "opencode": "AGENTS.md",
    "codex": "AGENTS.md",
}


def _rendered_agents(provider):
    lib = render_provider.load_lib(REPO_ROOT / "scripts" / "lib")
    out = {}
    for path in sorted((REPO_ROOT / "agents").glob("*.md")):
        fm, body = render_provider.parse_frontmatter(path.read_text(encoding="utf-8"))
        if provider == "claude":
            out[path.stem] = render_provider.render_agent_claude(path.stem, fm, body, path)["content"]
        elif provider == "opencode":
            out[path.stem] = render_provider.render_agent_opencode(path.stem, fm, body, "m", None,
                                                                   lib["tool_map"])["content"]
        else:
            out[path.stem] = render_provider.render_agent_codex(path.stem, fm, body, "m", None,
                                                                lib["tool_map"])["content"]
    return out


class LadderTextTest(unittest.TestCase):
    def test_every_provider_has_a_switch_file(self):
        self.assertEqual(set(SWITCH_FILES), set(providers.ALL_PROVIDERS))
        text = LADDER.read_text(encoding="utf-8")
        for filename in set(SWITCH_FILES.values()):
            self.assertIn("`%s`" % filename, text)

    def test_the_switch_line_names_a_path_that_ships(self):
        text = LADDER.read_text(encoding="utf-8")
        fence = re.search(r"```markdown\n(.+?)\n```", text, re.S)
        self.assertIsNotNone(fence)
        self.assertIn(LADDER_PATH, fence.group(1))
        self.assertTrue((REPO_ROOT / LADDER_PATH.replace(".dev-team-agents/", "", 1)).is_file())

    def test_the_ladder_keeps_scope_the_bug_fix_rule_and_the_never_cut_list(self):
        text = LADDER.read_text(encoding="utf-8")
        for needle in ("**Scope first.**", "every caller, test and fixture", "## Fixing a Bug",
                       "Find every caller", "root cause once", "## Never Cut", "acceptance criteria",
                       "test gate", "reuse-registry rules", "Off by default on every provider"):
            with self.subTest(needle=needle):
                self.assertIn(needle, text)
        for agent in IMPLEMENTERS:
            with self.subTest(agent=agent):
                self.assertIn("`%s`" % agent, text)
                self.assertTrue((REPO_ROOT / "agents" / (agent + ".md")).is_file())

    def test_no_rendered_agent_switches_it_on(self):
        for provider in providers.ALL_PROVIDERS:
            for name, content in _rendered_agents(provider).items():
                with self.subTest(provider=provider, agent=name):
                    self.assertNotIn("smallest-complete-change.md", content)


class LadderNotWrittenTest(StoreTestCase):
    def test_no_managed_text_switches_it_on(self):
        section = setup.routing_template()
        values = {key: ("none" if key == setup.AGENTS_KEY else options[0])
                  for key, options in setup.template_options(section).items()}
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                root = self.tmp / provider
                root.mkdir()
                self.assertEqual(setup.configure(root, [provider], values)["problems"], [])
                self.assertEqual(pi.FILES[provider], SWITCH_FILES[provider])
                text = (root / pi.FILES[provider]).read_text(encoding="utf-8")
                self.assertNotIn("smallest-complete-change.md", text)


if __name__ == "__main__":
    unittest.main()
