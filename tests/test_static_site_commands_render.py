"""Static-site parity (ADR-0086): every provider receives the workflow's commands able to run unattended.

The workflow engine checks that each command a workflow runs carries its `## Unattended run` section in the
core a project is bound to (`headless.unattended_support`). This renders the source tree for every provider in
`providers.ALL_PROVIDERS` and checks the new and changed commands of the static-site workflow arrive with that
section, the skills they load, and each provider's own invocation of the next step.
"""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from devteam_support import REPO_ROOT

sys.path.insert(0, str(REPO_ROOT / "scripts" / "lib"))

from devteam import providers, workflow  # noqa: E402

RENDERER = REPO_ROOT / "scripts" / "lib" / "render_provider.py"

#: One entry per provider; the parity guard fails the moment a provider is added without its own case.
COMMAND_FILES = {
    "claude": lambda target, name: (target / ".claude/commands/devteam" / f"{name}.md").read_text(encoding="utf-8"),
    "opencode": lambda target, name: _opencode_template(target, name),
    "codex": lambda target, name: (target / ".codex/skills" / f"devteam-{name}" / "SKILL.md").read_text(encoding="utf-8"),
}

#: The skill each command must name, whatever the provider rewrites around it.
SKILLS = {
    "content-map": "content-map",
    "layout": "site-prototype",
    "prototype": "site-prototype",
    "site-plan": "site-prototype/references/astro-target.md",
}


def _opencode_template(target, name):
    raw = (target / ".opencode/commands.snippet.jsonc").read_text(encoding="utf-8")
    snippet = json.loads("\n".join(line for line in raw.splitlines() if not line.startswith("//")))
    return snippet[f"devteam:{name}"]["template"]


class StaticSiteCommandsRenderTest(unittest.TestCase):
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

    def test_the_sprint_status_mode_reaches_every_provider(self):
        source = (REPO_ROOT / "commands" / "sprint.md").read_text(encoding="utf-8")
        self.assertIn("**Status mode.**", source)
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                text = COMMAND_FILES[provider](self.targets[provider], "sprint")
                self.assertIn("**Status mode.**", text)
                self.assertIn("backlog status", text)
                start = text.index("**Status mode.**")
                after = text.index("\n\n", start)
                for later in ("current-context", "PLAN GATE"):
                    self.assertIn(later, text[after:], later)
                    self.assertNotIn(later, text[:start], later)

    def test_the_sprint_status_mode_passes_the_provider_flag_only_for_a_codex_session(self):
        # Every provider receives the same conditional sentence; an older CLI never sees the flag elsewhere.
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                text = COMMAND_FILES[provider](self.targets[provider], "sprint")
                start = text.index("**Status mode.**")
                paragraph = text[start:text.index("\n\n", start)]
                self.assertIn("only when this session runs on Codex, also add `--provider codex`", paragraph)
                self.assertIn("on any other provider omit the flag", paragraph)
                self.assertEqual(paragraph.count("--provider"), 1)

    def test_every_provider_has_a_case(self):
        self.assertEqual(set(COMMAND_FILES), set(providers.ALL_PROVIDERS))

    def test_every_command_of_the_workflow_reaches_every_provider_able_to_run_unattended(self):
        definition = workflow.load_definition("static-site")
        commands = [s["command"] for s in definition["steps"] if s["kind"] == "command"]
        self.assertTrue({"content-map", "prototype", "site-plan"} <= set(commands))
        for provider in providers.ALL_PROVIDERS:
            for name in commands:
                with self.subTest(provider=provider, command=name):
                    text = COMMAND_FILES[provider](self.targets[provider], name)
                    self.assertRegex(text, r"(?m)^## Unattended run\s*$")

    def test_the_new_and_changed_commands_name_their_skills_on_every_provider(self):
        for provider in providers.ALL_PROVIDERS:
            for name, skill in SKILLS.items():
                with self.subTest(provider=provider, command=name):
                    self.assertIn(skill, COMMAND_FILES[provider](self.targets[provider], name))

    def test_the_site_plan_never_names_the_cms_sdk_itself(self):
        # The SDK task, its version rule and its guards live in the astro-target reference; the command only
        # points at it, so the rule has one home (CLAUDE.md, Canonical Rule Homes).
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                text = COMMAND_FILES[provider](self.targets[provider], "site-plan")
                self.assertNotIn("npm view", text)

    # The -v<N> archive rule has one home (docs-sync § Archived Versions); each archiving command only points at it
    # and names its own -v<N> targets.
    ARCHIVE_TARGETS = {
        "content-map": "content-map-v<N>.md",
        "seo-guide": "seo-guide-v<N>.md",
        "prototype": "prototype-v<N>/",
        "layout": "layouts-v<N>/",
        "logo-kit": "<kit directory name>-v<N>/",
    }

    def test_the_archive_rule_keeps_its_one_home(self):
        home = (REPO_ROOT / "skills/shared/docs-sync/SKILL.md").read_text(encoding="utf-8")
        self.assertRegex(home, r"(?m)^### Archived Versions\b")

    def test_the_archiving_commands_point_at_the_one_archive_rule_on_every_provider(self):
        for provider in providers.ALL_PROVIDERS:
            for name, target in self.ARCHIVE_TARGETS.items():
                with self.subTest(provider=provider, command=name):
                    text = COMMAND_FILES[provider](self.targets[provider], name)
                    self.assertIn("docs-sync/SKILL.md` § Archived Versions", text)
                    self.assertIn(target, text)
                    self.assertNotIn("next free number", text)
                    versions = [l for l in text.splitlines() if "versions, never a question" in l.lower()]
                    self.assertTrue(versions)
                    for line in versions:
                        self.assertNotIn("symbolic link", line)


if __name__ == "__main__":
    unittest.main()
