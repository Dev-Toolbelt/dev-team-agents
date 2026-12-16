"""security-specialist's checklists stay reachable on every provider.

The token benchmark's security-review task showed the agent loading neither `owasp-top-10` nor
`security-checklist` in any run: the spawn prompt asked for a minimal read and named no skill, so the
agent body's Always table was skipped. Reviewers load `review-result` reliably because `/devteam:review`
makes the spawn prompt name it. This test keeps the same lever in `/devteam:security`, the Always table
in the agent, and the Guidance routing row additive, in the rendered tree of every provider.
"""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from devteam_support import REPO_ROOT

sys.path.insert(0, str(REPO_ROOT / "scripts" / "lib"))

from devteam import providers  # noqa: E402

RENDERER = REPO_ROOT / "scripts" / "lib" / "render_provider.py"
CHECKLISTS = (
    ".dev-team-agents/skills/security/owasp-top-10/SKILL.md",
    ".dev-team-agents/skills/security/security-checklist/SKILL.md",
)


def _opencode_command(target, name):
    raw = (target / ".opencode/commands.snippet.jsonc").read_text(encoding="utf-8")
    snippet = json.loads("\n".join(line for line in raw.splitlines() if not line.startswith("//")))
    return snippet[f"devteam:{name}"]["template"]


#: One entry per provider; the parity guard fails the moment a provider is added without its own case.
SECURITY_COMMAND = {
    "claude": lambda target: (target / ".claude/commands/devteam/security.md").read_text(encoding="utf-8"),
    "opencode": lambda target: _opencode_command(target, "security"),
    "codex": lambda target: (target / ".codex/skills/devteam-security/SKILL.md").read_text(encoding="utf-8"),
}


class SecurityChecklistLoadsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.targets = {}
        for provider in providers.ALL_PROVIDERS:
            target = Path(cls._tmp.name) / provider
            target.mkdir()
            subprocess.run(
                [sys.executable, str(RENDERER), "--provider", provider,
                 "--source-dir", str(REPO_ROOT), "--target-dir", str(target)],
                check=True, capture_output=True, text=True,
            )
            cls.targets[provider] = target

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_every_provider_has_a_case(self):
        self.assertEqual(set(SECURITY_COMMAND), set(providers.ALL_PROVIDERS))

    def test_security_command_names_both_checklists_for_the_spawn_prompt(self):
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                text = SECURITY_COMMAND[provider](self.targets[provider])
                for path in CHECKLISTS:
                    self.assertIn(path, text)

    def test_agent_always_table_keeps_both_checklists(self):
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                agents = [
                    p for p in self.targets[provider].rglob("*security-specialist*")
                    if p.is_file()
                ]
                self.assertTrue(agents, f"{provider}: no rendered security-specialist agent")
                text = "\n".join(p.read_text(encoding="utf-8") for p in agents)
                always = text.split("**On trigger**")[0]
                self.assertIn("before any code", always)
                self.assertIn("Read both checklists in full, in one call", always)
                for path in CHECKLISTS:
                    self.assertIn(path, always)

    def test_security_checklist_chains_to_owasp_where_the_agent_reads_first(self):
        # A run read only the Ownership Boundary section of the checklist and never opened
        # owasp-top-10, so the chain sits at the top of that section.
        text = (REPO_ROOT / "skills/security/security-checklist/SKILL.md").read_text(encoding="utf-8")
        section = text.split("## Ownership Boundary — Security Audit vs QA", 1)[1]
        first_lines = "\n".join(section.strip().splitlines()[:3])
        self.assertIn(CHECKLISTS[0], first_lines)
        self.assertIn("read it now, before any code", first_lines)

    def test_guidance_mode_adds_to_the_always_loads(self):
        text = (REPO_ROOT / "skills/security/third-party-security-skills/SKILL.md").read_text(encoding="utf-8")
        row = next(line for line in text.splitlines() if "| Guidance |" in line)
        self.assertIn("never instead of them", row)


if __name__ == "__main__":
    unittest.main()
