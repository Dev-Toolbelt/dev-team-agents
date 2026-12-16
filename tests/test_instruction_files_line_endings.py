"""Writers of `CLAUDE.md` / `AGENTS.md` change their own block and not one byte around it.

Line endings (CRLF, LF, mixed, a bare CR) and a UTF-8 BOM belong to the project. What devteam inserts
takes the file's line ending and is terminated by it, and a second run finds its own block and writes
nothing. A file without a final newline gets one with the first block and keeps it after a removal.
"""

import contextlib
import json
import os
import shutil
import subprocess
import unittest
from unittest import mock

import test_instruction_files_not_utf8 as sections
from devteam_support import REPO_ROOT, StoreTestCase, requires_bash

from devteam import bind, instruction_setup as setup, plugin_instructions as pi, plugins, providers, shells, versions

BOM = b"\xef\xbb\xbf"

#: name -> (bytes of the project's file, the ending an inserted block must use)
FILES = {
    "lf": (b"# Mine\n\nRule one.\n", b"\n"),
    "crlf": (b"# Mine\r\n\r\nRule one.\r\n", b"\r\n"),
    "mixed, mostly crlf": (b"# Mine\r\nan lf line\nRule one.\r\nRule two.\r\n", b"\r\n"),
    "mixed, mostly lf": (b"# Mine\na crlf line\r\nRule one.\nRule two.\n", b"\n"),
    "bom": (BOM + b"# Mine\r\n\r\nRule one.\r\n", b"\r\n"),
    "no final newline": (b"# Mine\r\n\r\nRule one.", b"\r\n"),
    "no final newline, lf": (b"# Mine\n\nRule one.", b"\n"),
    "trailing blank lines": (b"# Mine\r\nRule one.\r\n\r\n   \r\n", b"\r\n"),
    "trailing bare cr": (b"a\nb\nRule two.\r", b"\n"),
    "bare cr only": (b"a\rb\r", b"\n"),
}


def after_removal(data, newline):
    """What a file holds once a block that was appended to ``data`` is gone."""
    return data if data.endswith(b"\n") else data + newline

TEMPLATE = REPO_ROOT.joinpath(*setup.BLOCKS_DIR, setup.COMPACT_RULE + ".md")

#: What each provider's installer needs to run; a provider added without an entry fails the parity test.
TOOLS = {"claude": (), "opencode": ("bash", "python3", "jq"), "codex": ("bash", "python3")}


class _Assertions:
    def assert_appended(self, before, after, newline):
        """``after`` is ``before`` byte for byte, then new lines that all end in ``newline``."""
        self.assertEqual(after[:len(before)], before)
        added = after[len(before):]
        self.assertTrue(added.startswith(newline), added[:40])
        self.assertGreater(added.count(newline), 2)
        if newline == b"\r\n":
            self.assertNotIn(b"\n", added.replace(b"\r\n", b""))
        else:
            self.assertNotIn(b"\r", added)
        self.assertTrue(after.endswith(newline), "the block's last line is terminated")


class ParityTest(unittest.TestCase):
    def test_every_provider_has_a_case(self):
        self.assertEqual(set(TOOLS), set(providers.ALL_PROVIDERS))
        self.assertEqual(set(pi.FILES), set(providers.ALL_PROVIDERS))
        self.assertEqual(set(INSTALLER_TESTS), set(providers.ALL_PROVIDERS))


class _ProjectTest(StoreTestCase, _Assertions):
    def setUp(self):
        super().setUp()
        self.root = self.tmp / "project"
        (self.root / ".dev-team-agents").mkdir(parents=True)

    def each(self):
        for provider in providers.ALL_PROVIDERS:
            for label, (data, newline) in FILES.items():
                yield provider, label, data, newline

    @contextlib.contextmanager
    def file(self, provider, label, data):
        with self.subTest(provider=provider, file=label):
            path = self.root / pi.FILES[provider]
            path.write_bytes(data)
            try:
                yield path
            finally:
                path.unlink()


class CompactRuleTest(_ProjectTest):
    def ensure(self, provider):
        return setup.ensure_compact_rules(self.root, [provider], REPO_ROOT)

    def test_insertion_keeps_the_file_and_uses_its_line_ending(self):
        for provider, label, data, newline in self.each():
            with self.file(provider, label, data) as path:
                self.assertEqual(self.ensure(provider)["problems"], [])
                self.assert_appended(data, path.read_bytes(), newline)

    def test_a_second_run_writes_nothing(self):
        for provider, label, data, newline in self.each():
            with self.file(provider, label, data) as path:
                self.ensure(provider)
                once = path.read_bytes()
                self.assertEqual(self.ensure(provider)["written"], [])
                self.assertEqual(path.read_bytes(), once)

    def test_a_new_file_is_lf(self):
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                self.ensure(provider)
                path = self.root / pi.FILES[provider]
                self.assertEqual(path.read_bytes(), TEMPLATE.read_text(encoding="utf-8").rstrip("\n").encode("utf-8") + b"\n")
                path.unlink()

    def test_the_legacy_block_is_replaced_and_nothing_around_it_moves(self):
        template = TEMPLATE.read_text(encoding="utf-8").rstrip("\n")
        for newline in ("\r\n", "\n"):
            for tail in (newline + newline + newline + "## After" + newline + "theirs", newline, ""):
                for head in ("# Before" + newline + "an lf line\n" + "one" + newline + "two" + newline, ""):
                    with self.subTest(newline=newline, tail=tail, head=head):
                        legacy = newline.join([setup.block_marker(setup.COMPACT_RULE), setup.LEGACY_COMPACT_HEADING,
                                               "old text", setup.LEGACY_COMPACT_END])
                        path = self.root / "CLAUDE.md"
                        path.write_bytes((head + legacy + tail).encode("utf-8"))
                        self.assertEqual(setup.sync_compact_rule(self.root, path, TEMPLATE), "migrated")
                        expected = head + template.replace("\n", newline) + (tail or newline)
                        self.assertEqual(path.read_bytes(), expected.encode("utf-8"))


class FrameworkBlocksTest(_ProjectTest):
    """The routing section and rule blocks of `instruction_setup.configure`."""

    def configure(self, provider):
        template = setup.routing_template(REPO_ROOT)
        values = {key: options[0] for key, options in setup.template_options(template).items()}
        values[setup.AGENTS_KEY] = "none"
        return setup.configure(self.root, [provider], values, REPO_ROOT)

    def test_the_blocks_keep_the_file_and_use_its_line_ending(self):
        for provider, label, data, newline in self.each():
            with self.file(provider, label, data) as path:
                result = self.configure(provider)
                self.assertEqual(result["problems"], [])
                self.assert_appended(data, path.read_bytes(), newline)

    def test_a_second_run_writes_nothing(self):
        for provider, label, data, newline in self.each():
            with self.file(provider, label, data) as path:
                self.configure(provider)
                once = path.read_bytes()
                self.assertEqual(self.configure(provider)["written"], [])
                self.assertEqual(path.read_bytes(), once)

    def test_a_section_on_the_first_line_behind_a_bom_is_found(self):
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                path = self.root / pi.FILES[provider]
                path.write_bytes(BOM + b"## dev-team-agents\r\n\r\nmine\r\n")
                self.configure(provider)
                self.assertEqual(path.read_bytes().count(b"## dev-team-agents"), 1)
                path.unlink()


class PluginBlocksTest(_ProjectTest):
    def setUp(self):
        super().setUp()
        directory = self.tmp / "plugins" / "sample"
        directory.mkdir(parents=True)
        self.text_file = directory / "instructions.md"
        self.plugin = plugins.Plugin(directory, {
            "schema": 1, "name": "sample", "title": "Sample", "description": "d", "instructions": "instructions.md",
        })
        self.shipped = {"sample": self.plugin}
        self.enable()

    def enable(self, enabled=True):
        self.text_file.write_text("## Sample\n\nUse the sample.\n", encoding="utf-8")
        plugins.write_settings(self.root, self.plugin, enabled, {})

    def reconcile(self, provider):
        result = pi.reconcile(self.root, {provider}, self.shipped)
        self.assertEqual(result["problems"], [])
        return result["changes"]

    def test_enable_keeps_the_file_and_uses_its_line_ending(self):
        for provider, label, data, newline in self.each():
            with self.file(provider, label, data) as path:
                self.reconcile(provider)
                self.assert_appended(data, path.read_bytes(), newline)

    def test_a_second_run_writes_nothing_and_doctor_sees_the_block(self):
        for provider, label, data, newline in self.each():
            with self.file(provider, label, data) as path:
                self.reconcile(provider)
                once = path.read_bytes()
                self.assertEqual(self.reconcile(provider), [])
                self.assertEqual(path.read_bytes(), once)
                self.assertEqual(pi.missing(self.root, {provider}, self.shipped), [])

    def test_an_update_changes_only_the_block(self):
        for provider, label, data, newline in self.each():
            with self.file(provider, label, data) as path:
                self.enable()
                self.reconcile(provider)
                once = path.read_bytes()
                self.text_file.write_text("## Sample\n\nUse the new sample.\n", encoding="utf-8")
                self.assertEqual([c["action"] for c in self.reconcile(provider)], ["updated"])
                self.assertEqual(path.read_bytes(), once.replace(b"Use the sample.", b"Use the new sample."))
                self.enable()

    def test_disable_gives_back_the_original_bytes(self):
        for provider, label, data, newline in self.each():
            with self.file(provider, label, data) as path:
                self.enable()
                self.reconcile(provider)
                self.enable(False)
                self.assertEqual([c["action"] for c in self.reconcile(provider)], ["removed"])
                self.assertEqual(path.read_bytes(), after_removal(data, newline))

    def test_unbind_removal_gives_back_the_original_bytes(self):
        for provider, label, data, newline in self.each():
            with self.file(provider, label, data) as path:
                self.reconcile(provider)
                pi.remove_all(self.root, {provider}, self.shipped)
                self.assertEqual(path.read_bytes(), after_removal(data, newline))

    def test_text_appended_by_hand_does_not_join_the_end_marker(self):
        for provider, label, data, newline in self.each():
            with self.file(provider, label, data) as path:
                self.enable()
                self.reconcile(provider)
                with open(str(path), "ab") as handle:
                    handle.write(b"note\n")
                self.assertIn(pi.end_marker("sample").encode() + newline + b"note\n", path.read_bytes())
                self.assertEqual(pi.missing(self.root, {provider}, self.shipped), [])
                self.enable(False)
                self.assertEqual([c["action"] for c in self.reconcile(provider)], ["removed"])
                self.assertEqual(path.read_bytes(), after_removal(data, newline) + b"note\n")

    def test_a_block_followed_by_the_compact_rule_comes_out_cleanly(self):
        for provider, label, data, newline in self.each():
            with self.file(provider, label, data) as path:
                self.reconcile(provider)
                setup.ensure_compact_rules(self.root, [provider], REPO_ROOT)
                pi.remove_all(self.root, {provider}, self.shipped)
                self.assert_appended(data, path.read_bytes(), newline)
                self.assertNotIn(b"devteam:plugin", path.read_bytes())

    def test_a_block_on_the_first_line_behind_a_bom_is_found(self):
        block = b"\r\n".join([pi.start_marker("sample").encode(), b"## Sample", b"", b"Use the sample.",
                              pi.end_marker("sample").encode()]) + b"\r\n"
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                path = self.root / pi.FILES[provider]
                path.write_bytes(BOM + block)
                self.assertEqual(pi.missing(self.root, {provider}, self.shipped), [])
                self.assertEqual(self.reconcile(provider), [])
                self.assertEqual(path.read_bytes(), BOM + block)
                path.unlink()

    def test_a_retired_key_on_the_last_line_leaves_without_adding_a_newline(self):
        lines = "# Mine\r\n\r\n## dev-team-agents\r\nKEEP: enabled\r\nGRAPHIFY: enabled".splitlines(keepends=True)
        kept, dropped = pi._drop_retired_keys(lines, ["GRAPHIFY"])
        self.assertEqual(dropped, ["GRAPHIFY"])
        self.assertEqual("".join(kept), "# Mine\r\n\r\n## dev-team-agents\r\nKEEP: enabled")


@requires_bash()
class CommandsTest(StoreTestCase, _Assertions):
    """Real bind, sync, plugin enable/disable, doctor and unbind, once per provider, on a CRLF file."""

    def setUp(self):
        super().setUp()
        versions.install_from_tree(REPO_ROOT, version="9.9.9", force=True, make_current=True)
        fake_home = self.tmp / "fake-home"
        fake_home.mkdir()
        patcher = mock.patch.dict(os.environ, {"HOME": str(fake_home)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def lifecycle(self, provider):
        missing = [tool for tool in TOOLS[provider] if shutil.which(tool) is None]
        if missing:
            self.skipTest("{} needs {}".format(provider, ", ".join(missing)))
        data = b"# Mine\r\n\r\nRule one.\r\nan lf line\nRule two."
        root = self.new_project("crlf-" + provider)
        path = root / pi.FILES[provider]
        path.write_bytes(data)

        def cli(*args):
            code, out, err = self.run_cli(*args, "--json")
            self.assertEqual(code, 0, err or out)

        bind.bind(root, provider_names=[provider], mode="link")
        bound = path.read_bytes()
        self.assert_appended(data, bound, b"\r\n")

        cli("sync", str(root))
        self.assertEqual(path.read_bytes(), bound, "sync")

        cli("plugin", "enable", "codegraph", "--force", "--path", str(root))
        enabled = path.read_bytes()
        self.assert_appended(bound, enabled, b"\r\n")
        self.assertIn(b"<!-- devteam:plugin codegraph -->\r\n", enabled)

        cli("sync", str(root))
        self.assertEqual(path.read_bytes(), enabled, "second sync")
        _code, out, _err = self.run_cli("doctor", str(root), "--json")
        findings = [f["message"] for f in json.loads(out)["findings"]
                    if f["category"] == "plugins" and "instructions of" in f["message"]]
        self.assertEqual(findings, [])

        cli("plugin", "disable", "codegraph", "--path", str(root))
        self.assertEqual(path.read_bytes(), bound, "plugin disable")

        cli("plugin", "enable", "codegraph", "--force", "--path", str(root))
        bind.unbind(root)
        self.assertEqual(path.read_bytes(), bound, "unbind")

    def test_every_provider(self):
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                self.lifecycle(provider)


@requires_bash()
class InstallShTest(sections._InstallerSection, _Assertions):
    """Steps 8 and 8b of install.sh."""

    preamble = sections.InstallShInstructionFileTest.preamble
    section = sections.InstallShInstructionFileTest.section

    def test_both_blocks_keep_the_file_and_use_its_line_ending(self):
        path = self.root / "CLAUDE.md"
        for label, (data, newline) in FILES.items():
            with self.subTest(file=label):
                path.write_bytes(data)
                self.run_section()
                once = path.read_bytes()
                self.assertIn(b"<!-- dev-team-agents: commit-rule -->" + newline, once)
                self.assertEqual(once[:len(data)], data)
                added = once[len(data):]
                if newline == b"\r\n":
                    self.assertNotIn(b"\n", added.replace(b"\r\n", b""))
                else:
                    self.assertNotIn(b"\r", added)
                self.assertTrue(once.endswith(newline), "the block's last line is terminated")
                self.run_section()
                self.assertEqual(path.read_bytes(), once)

    def test_the_commit_rule_alone_uses_the_file_line_ending(self):
        empty = self.tmp / "no-template"
        empty.mkdir()
        path = self.root / "CLAUDE.md"
        for label, (data, newline) in FILES.items():
            with self.subTest(file=label):
                path.write_bytes(data)
                self.run_section(empty)
                self.assert_appended(data, path.read_bytes(), newline)


@requires_bash()
class OpencodeInstallerTest(sections._InstallerSection, _Assertions):
    preamble = "set -euo pipefail\nPROJECT_ROOT=$1\nSOURCE_DIR=$2\nDRY_RUN=0\n"
    section = (
        "install-opencode.sh",
        'if [[ $DRY_RUN -eq 0 ]]; then\n  PYTHONPATH="$SOURCE_DIR/scripts/lib',
        'if [[ $DRY_RUN -eq 0 && -z "$OWNED_FILE" ]]',
    )

    def test_the_compact_rule_keeps_the_file_and_uses_its_line_ending(self):
        path = self.root / "AGENTS.md"
        for label, (data, newline) in FILES.items():
            with self.subTest(file=label):
                path.write_bytes(data)
                self.run_section()
                once = path.read_bytes()
                self.assert_appended(data, once, newline)
                self.run_section()
                self.assertEqual(path.read_bytes(), once)


@requires_bash()
class CodexInstallerTest(sections._InstallerSection, _Assertions):
    preamble = sections.CodexInstallerInstructionFileTest.preamble
    section = sections.CodexInstallerInstructionFileTest.section

    def setUp(self):
        super().setUp()
        self.path = self.root / "AGENTS.md"

    def test_the_banner_and_the_compact_rule_keep_the_file_and_use_its_line_ending(self):
        for label, (data, newline) in FILES.items():
            with self.subTest(file=label):
                self.path.write_bytes(data)
                self.run_section()
                once = self.path.read_bytes()
                self.assertIn(b"<!-- dev-team-agents: codex-session-banner -->" + newline, once)
                self.assert_appended(data, once, newline)
                self.run_section()
                self.assertEqual(self.path.read_bytes(), once)

    def test_the_banner_upgrade_changes_only_its_sentence(self):
        old = b"reproduce the next three lines **verbatim, unmodified**"
        new = b"reproduce the lines that follow it, up to the first blank line, **verbatim, unmodified**"
        data = (BOM + b"# Mine\r\nan lf line\n<!-- dev-team-agents: codex-session-banner -->\r\n" + old + b"\r\n"
                + setup.block_marker(setup.COMPACT_RULE).encode() + b"\r\nno final newline")
        self.path.write_bytes(data)
        self.run_section()
        self.assertEqual(self.path.read_bytes(), data.replace(old, new))


#: The class that runs each provider's installer against these files; a provider added without one
#: fails the parity test.
INSTALLER_TESTS = {"claude": InstallShTest, "opencode": OpencodeInstallerTest, "codex": CodexInstallerTest}


@requires_bash()
class HealthCheckSnippetTest(unittest.TestCase):
    """The shell the health check hands an agent to run against the same two files."""

    REFERENCES = REPO_ROOT / "skills" / "shared" / "setup-health-check" / "references"

    def setUp(self):
        import tempfile
        from pathlib import Path

        self.tmp = Path(tempfile.mkdtemp(prefix="health-crlf-"))
        self.addCleanup(shutil.rmtree, str(self.tmp), ignore_errors=True)
        blocks = self.tmp / ".dev-team-agents" / "templates" / "instruction-blocks"
        blocks.mkdir(parents=True)
        for name in setup.RULE_BLOCKS:
            shutil.copy(str(REPO_ROOT.joinpath(*setup.BLOCKS_DIR, name + ".md")), str(blocks))
        (self.tmp / ".claude").mkdir()

    def fix(self, heading, prefix=""):
        text = (self.REFERENCES / "fix-patterns.md").read_text(encoding="utf-8")
        start = text.index("\n```bash\n", text.index(heading)) + len("\n```bash\n")
        return self.run_bash(prefix + text[start:text.index("\n```", start)])

    def check(self, needle):
        lines = (self.REFERENCES / "checks-list.md").read_text(encoding="utf-8").splitlines()
        return self.run_bash(next(l for l in lines if needle in l and not l.startswith(("#", "|"))) + "\ntrue")

    def run_bash(self, script):
        result = subprocess.run([shells.bash_path(), "-c", script], cwd=str(self.tmp),
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    APPENDS = (
        ("## Auto-fix for missing pre-compact auto-summary rule", "CLAUDE.md"),
        ("## Auto-fix for missing commit-rule marker", "CLAUDE.md"),
        ("## Auto-fix for missing Codex session-banner rule", "AGENTS.md"),
    )

    def test_a_missing_file_is_created_under_set_e(self):
        for heading, name in self.APPENDS:
            with self.subTest(fix=heading):
                path = self.tmp / name
                if path.exists():
                    path.unlink()
                self.fix(heading, prefix="set -e\n")
                created = path.read_bytes()
                self.assertIn(b"<!-- dev-team-agents: ", created)
                self.assertNotIn(b"\r", created)

    def test_a_template_checked_out_as_crlf_is_appended_in_the_file_line_ending(self):
        blocks = self.tmp / ".dev-team-agents" / "templates" / "instruction-blocks"
        for template in blocks.iterdir():
            template.write_bytes(template.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
        for heading, name in self.APPENDS[:2]:
            for label in ("lf", "crlf"):
                with self.subTest(fix=heading, file=label):
                    data, newline = FILES[label]
                    path = self.tmp / name
                    path.write_bytes(data)
                    self.fix(heading)
                    added = path.read_bytes()[len(data):]
                    self.assertGreater(added.count(newline), 2)
                    self.assertNotIn(b"\r\r", added)
                    self.assertNotIn(b"\r" if newline == b"\n" else b"\n", added.replace(newline, b""))

    def test_a_missing_claude_md_prints_nothing_from_the_stale_check(self):
        line = next(l for l in (self.REFERENCES / "checks-list.md").read_text(encoding="utf-8").splitlines()
                    if l.endswith('echo "STALE: commit-rule path"'))
        result = subprocess.run([shells.bash_path(), "-c", line + "\ntrue"], cwd=str(self.tmp),
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True, timeout=60)
        self.assertEqual((result.stdout, result.stderr), ("", ""))

    def test_the_appended_blocks_use_the_file_line_ending(self):
        labels = ("crlf", "lf", "bom", "mixed, mostly crlf", "mixed, mostly lf", "no final newline", "no final newline, lf")
        for heading, name in self.APPENDS:
            for data, newline in (FILES[k] for k in labels):
                with self.subTest(fix=heading, data=data):
                    path = self.tmp / name
                    path.write_bytes(data)
                    self.fix(heading)
                    once = path.read_bytes()
                    self.assertEqual(once[:len(data)], data)
                    added = once[len(data):]
                    self.assertGreater(added.count(newline), 2)
                    if newline == b"\r\n":
                        self.assertNotIn(b"\n", added.replace(b"\r\n", b""))
                    else:
                        self.assertNotIn(b"\r", added)
                    self.fix(heading)
                    self.assertEqual(path.read_bytes(), once)

    def test_a_crlf_section_is_not_reported_missing(self):
        (self.tmp / ".codex").mkdir()
        (self.tmp / "AGENTS.md").write_bytes(b"# Mine\r\n\r\n## dev-team-agents\r\nbody\r\n")
        self.assertNotIn("MISSING SECTION", self.check('echo "MISSING SECTION: AGENTS.md"'))

    def test_the_stale_commit_rule_line_is_found_and_replaced_in_a_crlf_file(self):
        old = b"1. Load `.dev-team-agents/skills/shared/conventional-commits/SKILL.md` before writing the commit message"
        new = b"1. Load the `conventional-commits` skill before writing the commit message"
        for tail in (b"\r\n2. Defer\r\n", b"\r\nan lf line\nno final newline", b""):
            with self.subTest(tail=tail):
                path = self.tmp / "CLAUDE.md"
                data = BOM + b"# Project\r\n\r\n" + old + tail
                path.write_bytes(data)
                self.assertIn("STALE: commit-rule path", self.check('echo "STALE: commit-rule path"'))
                self.fix("## Auto-fix for a stale commit-rule path in CLAUDE.md")
                self.assertEqual(path.read_bytes(), data.replace(old, new))


if __name__ == "__main__":
    unittest.main()
