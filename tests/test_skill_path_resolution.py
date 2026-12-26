"""A skill named by path in shipped text is readable at that path in a bound project.

Agents, commands and skills load a skill body as `.dev-team-agents/skills/<category>/<name>/SKILL.md`.
These tests install THIS repository's tree and bind it for every provider, because a fixture
tree only proves that the fixture's own paths exist.
"""

import json
import re
import unittest
from pathlib import Path

from devteam_support import REPO_ROOT, StoreTestCase, requires_bash

from devteam import bind, doctor, project, providers, versions

PREFIX = ".dev-team-agents/"
# Any form: canonical, or the bare `skills/…` an agent body may still carry.
ANY_REFERENCE = re.compile(r"(?<![\w./-])(?:\.dev-team-agents/)?skills/((?:[A-Za-z0-9_-]+/)+[A-Za-z0-9_.-]+\.md)")
BARE_REFERENCE = re.compile(r"(?<![\w./-])skills/((?:[A-Za-z0-9_-]+/)+[A-Za-z0-9_.-]+\.md)")

# Where a bind delivers the agent and command text of each provider. A provider added to
# ALL_PROVIDERS without a row fails `test_every_provider_has_a_fixture`.
DELIVERED = {
    "claude": (".claude/agents/dev-team/*.md", ".claude/commands/devteam/*.md"),
    "opencode": (".opencode/agents/*.md", ".opencode/opencode.json"),
    "codex": (".codex/agents/*.toml", ".codex/skills/devteam-*/SKILL.md"),
}

# Text every session of the provider receives about where a skill path is read from.
# Claude gets no preamble: the path in the body is the whole instruction.
PREAMBLE_REQUIRED = {"claude": False, "opencode": True, "codex": True}


def source_skill_references(trees):
    """Skill files the source trees name by path, as paths relative to `skills/`."""
    found = set()
    for tree in trees:
        for path in (REPO_ROOT / tree).glob("*.md"):
            for rel in ANY_REFERENCE.findall(path.read_text(encoding="utf-8")):
                if (REPO_ROOT / "skills" / rel).is_file():
                    found.add(rel)
    return found


class SourceFormTest(unittest.TestCase):
    def test_every_provider_has_a_fixture(self):
        self.assertEqual(set(DELIVERED), set(providers.ALL_PROVIDERS))
        self.assertEqual(set(PREAMBLE_REQUIRED), set(providers.ALL_PROVIDERS))

    def test_shipped_text_and_hooks_name_the_resolvable_path(self):
        offenders = []
        for top in ("agents", "commands", "skills", "templates", "scripts/hooks"):
            for path in sorted((REPO_ROOT / top).rglob("*")):
                rel = path.relative_to(REPO_ROOT).as_posix()
                if not path.is_file() or path.suffix not in {".md", ".sh"} or rel.startswith("skills/third-party/"):
                    continue
                for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                    for target in BARE_REFERENCE.findall(line):
                        if (REPO_ROOT / "skills" / target).is_file():
                            offenders.append("{}:{}: skills/{}".format(rel, n, target))
        self.assertEqual(offenders, [], "write these as .dev-team-agents/skills/...")

    def test_cli_messages_to_the_agent_name_the_resolvable_path(self):
        for rel in ("autopilot_guard.py", "devteam/autopilot.py", "devteam/docker.py", "devteam/insights_rules.py"):
            with self.subTest(file=rel):
                lines = (REPO_ROOT / "scripts/lib" / rel).read_text(encoding="utf-8").splitlines()
                # A comment speaks to a contributor of this repository, where the bare path resolves.
                text = "\n".join(line for line in lines if not line.lstrip().startswith("#"))
                self.assertIn(PREFIX + "skills/shared/", text)
                self.assertEqual(BARE_REFERENCE.findall(text), [], "write these as .dev-team-agents/skills/...")

    def test_delegated_idiom_notes_point_at_the_runtime_tree(self):
        tool_map = json.loads((REPO_ROOT / "scripts/lib/tool-map.json").read_text(encoding="utf-8"))
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                notes = " ".join(tool_map["providers"][provider]["idiom_notes"])
                if PREAMBLE_REQUIRED[provider]:
                    self.assertIn(PREFIX + "skills/", notes)
                    self.assertIn("read that file", notes)
                else:
                    self.assertEqual(notes, "")


class _RealTreeCase(StoreTestCase):
    def setUp(self):
        super().setUp()
        versions.install_from_tree(REPO_ROOT, version="3.0.0", force=True, make_current=True)

    def bound(self, provider, mode):
        root = self.new_project("{}-{}".format(provider, mode))
        bind.bind(root, provider_names=[provider], mode=mode)
        return root

    def assert_references_resolve(self, root):
        cited = source_skill_references(("agents", "commands"))
        self.assertGreater(len(cited), 100, "the scan found almost nothing: the regex is wrong")
        skills = root / project.PROJECT_DIR / "skills"
        self.assertEqual(sorted(rel for rel in cited if not (skills / rel).is_file()), [])


@requires_bash()
class BoundResolutionTest(_RealTreeCase):
    def test_every_reference_resolves_in_a_link_bind_of_each_provider(self):
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                root = self.bound(provider, "link")
                self.assertTrue((root / project.PROJECT_DIR / "skills").is_symlink())
                self.assert_references_resolve(root)

    def test_every_reference_resolves_in_a_copy_bind_of_each_provider(self):
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                root = self.bound(provider, "copy")
                skills = root / project.PROJECT_DIR / "skills"
                self.assertTrue(skills.is_dir() and not skills.is_symlink())
                self.assert_references_resolve(root)

    def test_the_delivered_command_text_carries_the_resolvable_path(self):
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                root = self.bound(provider, "link")
                text = ""
                for pattern in DELIVERED[provider]:
                    matched = sorted(root.glob(pattern))
                    self.assertTrue(matched, pattern)
                    text += "".join(p.read_text(encoding="utf-8") for p in matched)
                self.assertIn(PREFIX + "skills/shared/plan-mode/SKILL.md", text)

    def test_unbind_removes_the_skills_runtime_tree_and_leaves_the_store(self):
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                root = self.bound(provider, "link")
                bind.unbind(root)
                skills = root / project.PROJECT_DIR / "skills"
                self.assertFalse(skills.is_symlink() or skills.exists())
                self.assertTrue((versions.require("3.0.0") / "skills/shared/plan-mode/SKILL.md").is_file())


@requires_bash()
class DoctorSkillPathTest(_RealTreeCase):
    def skill_findings(self, root):
        return [f for f in doctor.run(project_root=root)["findings"] if f["category"] == "skills"]

    def test_a_healthy_bind_of_each_provider_reports_ok(self):
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                findings = self.skill_findings(self.bound(provider, "link"))
                self.assertEqual([f["level"] for f in findings], [doctor.OK], findings)

    def test_a_bind_without_the_runtime_tree_is_reported_for_each_provider(self):
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                root = self.bound(provider, "link")
                (root / project.PROJECT_DIR / "skills").unlink()
                findings = self.skill_findings(root)
                self.assertEqual([f["level"] for f in findings], [doctor.WARN], findings)
                self.assertIn("do not resolve", findings[0]["message"])
                self.assertIn("devteam sync", findings[0]["hint"])

    def test_a_copy_bind_of_each_provider_has_no_wrong_version_warning(self):
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                findings = doctor.run(project_root=self.bound(provider, "copy"))["findings"]
                self.assertEqual([f for f in findings if "point at a version other than" in f["message"]], [])


if __name__ == "__main__":
    unittest.main()
