"""The instruction files a workflow's project step writes create-if-absent (ADR-0093).

Every case runs per provider in `providers.ALL_PROVIDERS`; the parity guard fails when a provider
is added without an expectation here.
"""

import os
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from devteam_support import REPO_ROOT, StoreTestCase  # noqa: E402

from devteam import instruction_setup as setup  # noqa: E402
from devteam import plugin_instructions as pi  # noqa: E402
from devteam import providers  # noqa: E402
from devteam.errors import UsageError  # noqa: E402

STATIC_SITE = {
    "PROJECT_TYPE": "new", "TESTS_REQUIRED": "no", "CICD_PLATFORM": "github-actions",
    "BACKLOG_LOCATION": "local", "CLOUD_PROVIDER": "none", "ISSUE_TRACKER": "none",
    "INACTIVE_AGENTS": "mobile-developer",
}

ROUTING = setup.ROUTING
PRE, COMMIT = setup.RULE_BLOCKS

#: {provider: (file, block names written into an empty project)}; every provider gets the
#: compaction checkpoint rule, while the commit rule remains Claude-only.
EXPECTED = {
    "claude": ("CLAUDE.md", [ROUTING, PRE, COMMIT]),
    "opencode": ("AGENTS.md", [ROUTING, PRE]),
    "codex": ("AGENTS.md", [ROUTING, PRE]),
}


class InstructionCase(StoreTestCase):
    def setUp(self):
        super().setUp()
        self.root = self.tmp / "project"
        self.root.mkdir()

    def configure(self, provs, values=None):
        return setup.configure(self.root, provs, values or dict(STATIC_SITE))

    def put(self, rel, text):
        """Write ``text`` byte-for-byte: ``write_text`` would turn each newline into CRLF on Windows."""
        (self.root / rel).write_bytes(text.encode("utf-8"))

    def text(self, rel):
        return (self.root / rel).read_bytes().decode("utf-8")

    def snapshot(self):
        return {str(p.relative_to(self.root)): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}


class ParityTest(unittest.TestCase):
    def test_every_provider_has_an_expectation(self):
        self.assertEqual(set(EXPECTED), set(providers.ALL_PROVIDERS))


class EmptyProjectTest(InstructionCase):
    def test_each_provider_alone(self):
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                self.root = self.tmp / ("p-" + provider)
                self.root.mkdir()
                filename, names = EXPECTED[provider]
                result = self.configure([provider])
                self.assertEqual(result["problems"], [])
                self.assertEqual(result["written"], [{"path": filename, "blocks": names}])
                self.assertEqual(sorted(p.name for p in self.root.iterdir()), [filename])
                text = self.text(filename)
                positions = [text.index(setup.block_marker(n)) for n in names if n != ROUTING]
                self.assertEqual(positions, sorted(positions))
                if names[1:]:
                    self.assertLess(text.index(pi.SECTION_HEADING), positions[0])
                else:
                    self.assertNotIn("dev-team-agents: ", text)

    def test_all_providers_together(self):
        result = self.configure(list(providers.ALL_PROVIDERS))
        self.assertEqual(result["problems"], [])
        self.assertEqual({w["path"]: w["blocks"] for w in result["written"]},
                         {"CLAUDE.md": [ROUTING, PRE, COMMIT], "AGENTS.md": [ROUTING, PRE]})
        for rel in ("CLAUDE.md", "AGENTS.md"):
            self.assertEqual(self.text(rel).count(pi.SECTION_HEADING + "\n"), 1)

    def test_the_section_carries_the_current_marker_and_declared_values(self):
        self.configure(["claude"])
        text = self.text("CLAUDE.md")
        skill = (REPO_ROOT / "skills/shared/auto-routing/SKILL.md").read_text()
        marker = re.search(r"<!-- devteam:routing v\d+ -->", setup.routing_template())
        self.assertIsNotNone(marker)
        self.assertIn(marker.group(0), skill)
        self.assertIn(marker.group(0), text)
        for key, value in STATIC_SITE.items():
            self.assertIn("{}: {}\n".format(key, value), text)
        self.assertIsNone(re.search(r"^[A-Z_]+: \[[^\]]*\|[^\]]*\]$", text, re.M))

    def test_block_files_are_appended_verbatim(self):
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                self.root = self.tmp / ("blocks-" + provider)
                self.root.mkdir()
                self.configure([provider])
                filename, names = EXPECTED[provider]
                text = self.text(filename)
                for name in names:
                    if name == ROUTING:
                        continue
                    shipped = (REPO_ROOT / "templates" / "instruction-blocks" / (name + ".md")).read_text().strip("\n")
                    self.assertIn(shipped, text)

    def test_compact_rule_is_provider_parity_while_commit_rule_is_claude_only(self):
        self.configure(list(providers.ALL_PROVIDERS))
        self.assertIn(setup.block_marker(PRE), self.text("CLAUDE.md"))
        self.assertIn(setup.block_marker(COMMIT), self.text("CLAUDE.md"))
        self.assertIn(setup.block_marker(PRE), self.text("AGENTS.md"))
        self.assertNotIn(setup.block_marker(COMMIT), self.text("AGENTS.md"))


class IdempotencyTest(InstructionCase):
    def test_a_second_configure_changes_nothing(self):
        self.configure(list(providers.ALL_PROVIDERS))
        before = self.snapshot()
        result = self.configure(list(providers.ALL_PROVIDERS))
        self.assertEqual(result["written"], [])
        self.assertEqual(result["problems"], [])
        self.assertEqual({s["path"] for s in result["skipped"]}, {"CLAUDE.md", "AGENTS.md"})
        self.assertEqual(self.snapshot(), before)


class CompactRuleMigrationTest(InstructionCase):
    def setUp(self):
        super().setUp()
        self.template = REPO_ROOT / "templates" / "instruction-blocks" / (PRE + ".md")

    def test_a_new_install_uses_the_shipped_compact_template(self):
        target = self.root / "CLAUDE.md"
        self.assertEqual(setup.sync_compact_rule(self.root, target, self.template), "inserted")
        self.assertEqual(target.read_text(), self.template.read_text().strip("\n") + "\n")

    def test_only_the_exact_legacy_rule_is_migrated(self):
        legacy = """# User heading

<!-- dev-team-agents: pre-compact-auto-summary -->
# Pre-compact Hook — Auto Session Summary
When `/compact` is blocked by the `pre-compact.sh` hook with the message "SESSION SUMMARY REQUIRED (pre-compact)", do the following **automatically, without asking the user**:

Do not ask for confirmation. Do not wait for user input. Write and notify immediately.

<!-- dev-team-agents: commit-rule -->
# User commit text
"""
        target = self.root / "CLAUDE.md"
        target.write_text(legacy)
        self.assertEqual(setup.sync_compact_rule(self.root, target, self.template), "migrated")
        text = target.read_text()
        self.assertIn("# User heading", text)
        self.assertIn("<!-- dev-team-agents: commit-rule -->\n# User commit text", text)
        self.assertIn(self.template.read_text().strip("\n"), text)
        self.assertNotIn("# Pre-compact Hook — Auto Session Summary", text)

    def test_an_unknown_marker_block_is_preserved(self):
        target = self.root / "CLAUDE.md"
        original = "<!-- dev-team-agents: pre-compact-auto-summary -->\n# User override\n"
        target.write_text(original)
        self.assertEqual(setup.sync_compact_rule(self.root, target, self.template), "preserved")
        self.assertEqual(target.read_text(), original)

    def test_a_symlinked_instruction_file_is_rejected_without_touching_its_target(self):
        outside = self.tmp / "outside.md"
        outside.write_text("outside\n")
        target = self.root / "CLAUDE.md"
        os.symlink(outside, target)
        self.assertEqual(setup.sync_compact_rule(self.root, target, self.template), "rejected")
        self.assertEqual(outside.read_text(), "outside\n")


class ExistingContentTest(InstructionCase):
    def test_an_edited_section_is_kept_and_the_blocks_are_still_added(self):
        edited = "# Mine\n\n## dev-team-agents\n<!-- devteam:routing v3 -->\nPROJECT_TYPE: legacy\n"
        self.put("CLAUDE.md", edited)
        result = self.configure(["claude"])
        self.assertEqual(result["written"], [{"path": "CLAUDE.md", "blocks": [PRE, COMMIT]}])
        text = self.text("CLAUDE.md")
        self.assertTrue(text.startswith(edited))
        self.assertEqual(text.count(pi.SECTION_HEADING + "\n"), 1)

    def test_existing_block_markers_are_not_duplicated(self):
        self.configure(["claude"])
        text = self.text("CLAUDE.md")
        self.put("CLAUDE.md", text.replace(setup.block_marker(COMMIT), "x") + "\n" + setup.block_marker(COMMIT) + "\n")
        before = self.text("CLAUDE.md")
        result = self.configure(["claude"])
        self.assertEqual(result["written"], [])
        self.assertEqual(self.text("CLAUDE.md"), before)

    def test_a_heading_inside_a_code_fence_does_not_count(self):
        self.put("AGENTS.md", "# Doc\n\n```markdown\n## dev-team-agents\n```\n")
        result = self.configure(["codex"])
        self.assertEqual(result["written"], [{"path": "AGENTS.md", "blocks": [ROUTING, PRE]}])
        self.assertEqual(self.text("AGENTS.md").count("\n## dev-team-agents\n"), 2)

    def test_a_plugin_block_is_untouched_and_the_section_follows_it(self):
        plugin = "{}\n## Sample\n\nUse the index.\n{}\n".format(pi.start_marker("x"), pi.end_marker("x"))
        self.put("AGENTS.md", plugin)
        result = self.configure(["opencode"])
        self.assertEqual(result["problems"], [])
        text = self.text("AGENTS.md")
        self.assertTrue(text.startswith(plugin))
        self.assertGreater(text.index(pi.SECTION_HEADING), text.index(pi.end_marker("x")))

    def test_crlf_is_kept(self):
        (self.root / "CLAUDE.md").write_bytes(b"# Mine\r\n\r\nRule one.\r\n")
        self.configure(["claude"])
        raw = (self.root / "CLAUDE.md").read_bytes()
        self.assertEqual(raw.count(b"\n"), raw.count(b"\r\n"))
        self.assertTrue(raw.startswith(b"# Mine\r\n"))


class InvalidValuesTest(InstructionCase):
    def test_configure_refuses_invalid_values_and_writes_nothing(self):
        with self.assertRaises(UsageError):
            self.configure(["claude"], dict(STATIC_SITE, TESTS_REQUIRED="maybe"))
        self.assertEqual(self.snapshot(), {})


class LinkTest(InstructionCase):
    def test_a_link_inside_the_project_writes_one_section_to_the_target(self):
        self.put("AGENTS.md", "# Mine\n")
        os.symlink("AGENTS.md", str(self.root / "CLAUDE.md"))
        result = self.configure(list(providers.ALL_PROVIDERS))
        self.assertEqual(result["problems"], [])
        self.assertTrue((self.root / "CLAUDE.md").is_symlink())
        self.assertEqual([w["path"] for w in result["written"]], ["AGENTS.md"])
        text = self.text("AGENTS.md")
        self.assertEqual(text.count(pi.SECTION_HEADING + "\n"), 1)
        self.assertIn(setup.block_marker(COMMIT), text)

    def test_a_link_out_of_the_project_is_a_problem_and_nothing_is_written(self):
        outside = self.tmp / "outside.md"
        outside.write_text("secret\n")
        os.symlink(str(outside), str(self.root / "CLAUDE.md"))
        result = self.configure(["claude"])
        self.assertEqual(result["written"], [])
        self.assertEqual([p["path"] for p in result["problems"]], ["CLAUDE.md"])
        self.assertEqual(outside.read_text(), "secret\n")


class ValidateRoutingTest(unittest.TestCase):
    def setUp(self):
        self.template = setup.routing_template()

    def problems(self, **changes):
        values = dict(STATIC_SITE)
        for key, value in changes.items():
            if value is None:
                values.pop(key)
            else:
                values[key] = value
        return setup.validate_routing(values, self.template)

    def test_the_static_site_values_are_clean(self):
        self.assertEqual(self.problems(), [])

    def test_each_kind_of_mistake_is_reported(self):
        cases = {
            "unknown key": dict(EXTRA="x"),
            "missing key": dict(TESTS_REQUIRED=None),
            "out of options": dict(TESTS_REQUIRED="maybe"),
            "unknown agent": dict(INACTIVE_AGENTS="no-such-agent"),
            "orchestrator": dict(INACTIVE_AGENTS="orchestrator"),
        }
        for label, change in cases.items():
            with self.subTest(label):
                self.assertTrue(self.problems(**change))

    def test_the_orchestrator_is_not_a_known_agent(self):
        self.assertNotIn("orchestrator", setup.known_agents())
        self.assertIn("mobile-developer", setup.known_agents())

    def test_render_refuses_a_missing_value(self):
        with self.assertRaises(UsageError):
            setup.render_routing({}, self.template)


if __name__ == "__main__":
    unittest.main()
