"""The instruction files a workflow's project step writes create-if-absent (ADR-0093).

Every case runs per provider in `providers.ALL_PROVIDERS`; the parity guard fails when a provider
is added without an expectation here.
"""

import os
import re
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

from devteam_support import REPO_ROOT, StoreTestCase  # noqa: E402
from legacy_compact_fixtures import VARIANTS  # noqa: E402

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

    def sync_each_provider(self, text):
        """``{provider: (result, bytes after)}`` for ``text`` written as the file each provider loads."""
        outcomes = {}
        for provider in providers.ALL_PROVIDERS:
            path = self.root / pi.FILES[provider]
            path.write_bytes(text.encode("utf-8"))
            outcomes[provider] = (setup.sync_compact_rule(self.root, path, self.template), path.read_bytes())
        return outcomes

    def assert_unchanged(self, text, expected):
        for provider, (result, data) in self.sync_each_provider(text).items():
            with self.subTest(provider=provider):
                self.assertEqual(result, expected)
                self.assertEqual(data, text.encode("utf-8"))

    def assert_preserved(self, text):
        self.assert_unchanged(text, "preserved")

    def assert_kept_legacy(self, text):
        self.assert_unchanged(text, "kept-legacy")

    def test_only_the_exact_legacy_rule_is_migrated(self):
        legacy = "\n".join(VARIANTS["install-dev-team-agents-path"])
        text = "# User heading\n\n{}\n\n<!-- dev-team-agents: commit-rule -->\n# User commit text\n".format(legacy)
        for provider, (result, data) in self.sync_each_provider(text).items():
            with self.subTest(provider=provider):
                self.assertEqual(result, "migrated")
                out = data.decode("utf-8")
                self.assertIn("# User heading", out)
                self.assertIn("<!-- dev-team-agents: commit-rule -->\n# User commit text", out)
                self.assertIn(self.template.read_text().strip("\n"), out)
                self.assertNotIn("# Pre-compact Hook — Auto Session Summary", out)

    def test_every_shipped_legacy_variant_is_migrated_with_its_surroundings_untouched(self):
        template = self.template.read_text(encoding="utf-8").strip("\n")
        for label, lines in VARIANTS.items():
            for newline in ("\n", "\r\n"):
                for provider in providers.ALL_PROVIDERS:
                    with self.subTest(variant=label, newline=newline, provider=provider):
                        head = "# Mine" + newline + "kept" + newline
                        tail = newline + "## After" + newline + "theirs" + newline
                        path = self.root / pi.FILES[provider]
                        path.write_bytes((head + newline.join(lines) + tail).encode("utf-8"))
                        self.assertEqual(setup.sync_compact_rule(self.root, path, self.template), "migrated")
                        expected = head + template.replace("\n", newline) + tail
                        self.assertEqual(path.read_bytes(), expected.encode("utf-8"))

    def test_every_digest_has_a_fixture_and_every_fixture_a_digest(self):
        digests = {(count, digest) for count, digest in setup.LEGACY_COMPACT_BLOCKS}
        fixtures = {(len(lines), setup.digest_lines(lines)) for lines in VARIANTS.values()}
        self.assertEqual(digests, fixtures)

    def test_text_between_the_marker_and_the_legacy_heading_is_preserved(self):
        lines = VARIANTS["install-dev-team-agents-path"]
        self.assert_preserved(
            "\n".join([lines[0], "# My own compact rule", "KEEP-ME", ""] + lines[1:]) + "\n"
        )

    def test_an_edited_legacy_body_is_preserved(self):
        lines = list(VARIANTS["install-dev-team-agents-path"])
        lines.insert(8, "KEEP-ME (user added)")
        self.assert_kept_legacy("\n".join(lines) + "\n")

    def test_an_edit_that_keeps_the_line_count_is_kept_by_the_digest_alone(self):
        lines = list(VARIANTS["install-dev-team-agents-path"])
        index = next(i for i, line in enumerate(lines) if "**Decisions**" in line)
        lines[index] = lines[index].replace("key", "my")
        self.assertNotEqual(lines, VARIANTS["install-dev-team-agents-path"])
        self.assert_kept_legacy("\n".join(lines) + "\n")

    def test_an_edited_legacy_block_in_a_crlf_file_is_kept_byte_for_byte(self):
        lines = list(VARIANTS["install-dev-team-agents-path"])
        lines[4] = lines[4] + " (mine)"
        self.assert_kept_legacy("# Mine\r\n" + "\r\n".join(lines) + "\r\n")

    def test_a_marker_in_a_code_fence_is_skipped_and_the_real_block_below_it_migrates(self):
        legacy = "\n".join(VARIANTS["install-dev-team-agents-path"])
        fenced = "```\n" + legacy + "\n```\n\n"
        template = self.template.read_text(encoding="utf-8").strip("\n")
        for provider, (result, data) in self.sync_each_provider(fenced + legacy + "\n").items():
            with self.subTest(provider=provider):
                self.assertEqual(result, "migrated")
                self.assertEqual(data.decode("utf-8"), fenced + template + "\n")

    def test_a_quoted_marker_line_above_a_pristine_legacy_block_does_not_hide_it(self):
        legacy = "\n".join(VARIANTS["install-dev-team-agents-path"])
        quoted = setup.block_marker(setup.COMPACT_RULE)
        head = "> " + quoted + "\n\n" + quoted + "\n# My own text\nKEEP-ME\n\n"
        template = self.template.read_text(encoding="utf-8").strip("\n")
        for provider, (result, data) in self.sync_each_provider(head + legacy + "\n").items():
            with self.subTest(provider=provider):
                self.assertEqual(result, "migrated")
                self.assertEqual(data.decode("utf-8"), head + template + "\n")

    def test_a_bom_in_front_of_a_pristine_legacy_block_is_kept_once(self):
        legacy = "\n".join(VARIANTS["install-dev-team-agents-path"])
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                path = self.root / pi.FILES[provider]
                path.write_bytes(("\ufeff" + legacy + "\n").encode("utf-8"))
                self.assertEqual(setup.sync_compact_rule(self.root, path, self.template), "migrated")
                data = path.read_bytes()
                self.assertTrue(data.startswith("\ufeff".encode("utf-8")))
                self.assertEqual(data.count("\ufeff".encode("utf-8")), 1)

    def test_an_edited_legacy_block_does_not_stop_a_pristine_commit_rule_from_upgrading(self):
        lines = list(VARIANTS["install-dev-team-agents-path"])
        lines[4] = lines[4] + " (mine)"
        templates = self.template.parent
        old = ["<!-- dev-team-agents: commit-rule -->"] + ["old commit line {}".format(n) for n in range(7)]
        with mock.patch.object(setup, "SUPERSEDED_BLOCKS",
                               ((setup.COMPACT_RULE, 20, "0" * 64), ("commit-rule", len(old), setup.digest_lines(old)))):
            text = "\n".join(lines) + "\n\n" + "\n".join(old) + "\n"
            for provider in providers.ALL_PROVIDERS:
                with self.subTest(provider=provider):
                    path = self.root / pi.FILES[provider]
                    path.write_bytes(text.encode("utf-8"))
                    self.assertEqual(setup.sync_compact_rule(self.root, path, self.template), "migrated")
                    out = path.read_text(encoding="utf-8")
                    self.assertIn(lines[4], out)
                    self.assertNotIn("old commit line", out)
                    self.assertIn((templates / "commit-rule.md").read_text(encoding="utf-8").strip("\n"), out)

    def test_ensure_compact_rules_reports_kept_legacy_as_skipped_for_every_provider(self):
        lines = list(VARIANTS["install-dev-team-agents-path"])
        lines[4] = lines[4] + " (mine)"
        text = "\n".join(lines) + "\n"
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                path = self.root / pi.FILES[provider]
                path.write_bytes(text.encode("utf-8"))
                result = setup.ensure_compact_rules(self.root, [provider], REPO_ROOT)
                self.assertEqual(result["written"], [])
                self.assertEqual(result["problems"], [])
                self.assertEqual(result["skipped"], [{"path": pi.FILES[provider], "reason": "kept-legacy"}])
                self.assertEqual(path.read_bytes(), text.encode("utf-8"))

    def test_a_legacy_heading_quoted_further_down_does_not_delete_what_lies_between(self):
        self.assert_preserved(
            "<!-- dev-team-agents: pre-compact-auto-summary -->\n# Override\nKEEP-ME\n\n## Notes\n"
            + setup.LEGACY_COMPACT_HEADING + " (quoted)\nKEEP-ME-TOO\n" + setup.LEGACY_COMPACT_END + "\n"
        )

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
