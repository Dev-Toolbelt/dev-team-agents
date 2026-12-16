"""An instruction file that is not UTF-8 is reported and left byte for byte as it is.

`CLAUDE.md` and `AGENTS.md` are the project's own files. `bind`, `sync`, `unbind`, `doctor` and
`plugin enable` / `disable` all read them, and so do the opencode and Codex installers: none of
them may crash on one, rewrite it or append to it.
"""

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from devteam_support import REPO_ROOT, StoreTestCase, requires_bash
from legacy_compact_fixtures import VARIANTS

from devteam import bind, instruction_setup, plugin_instructions, plugins, providers, shells, versions

#: A Latin-1 file with CRLF endings: invalid as UTF-8, and any re-encoding or newline pass changes it.
LATIN1 = b"# Regras\r\n\r\nN\xe3o reescrever este arquivo: caf\xe9.\r\n"

#: The same, carrying the Codex banner rule of an older release, which the Codex installer upgrades in place.
OLD_CODEX_BANNER = LATIN1 + (
    b"<!-- dev-team-agents: codex-session-banner -->\r\n"
    b"reproduce the next three lines **verbatim, unmodified**\r\n"
)

#: What each provider's installer needs to run; a provider added without an entry fails the parity test.
TOOLS = {"claude": (), "opencode": ("bash", "python3", "jq"), "codex": ("bash", "python3")}

NOT_UTF8 = "is not valid UTF-8"


class ParityTest(unittest.TestCase):
    def test_every_provider_has_a_case(self):
        self.assertEqual(set(TOOLS), set(providers.ALL_PROVIDERS))
        self.assertEqual(set(plugin_instructions.FILES), set(providers.ALL_PROVIDERS))


class WritersTest(StoreTestCase):
    """The two Python writers and the doctor reader, without a bind."""

    def setUp(self):
        super().setUp()
        self.root = self.tmp / "project"
        (self.root / ".dev-team-agents").mkdir(parents=True)
        directory = self.tmp / "plugins" / "sample"
        directory.mkdir(parents=True)
        (directory / "instructions.md").write_text("## Sample\n\nUse the sample.\n")
        self.plugin = plugins.Plugin(directory, {
            "schema": 1, "name": "sample", "title": "Sample", "description": "d", "instructions": "instructions.md",
        })
        self.shipped = {"sample": self.plugin}
        plugins.write_settings(self.root, self.plugin, True, {})

    def file_of(self, provider, data=LATIN1):
        path = self.root / plugin_instructions.FILES[provider]
        path.write_bytes(data)
        return path

    def assert_reported(self, problems, key, path):
        (problem,) = problems
        self.assertEqual(problem[key], path.name)
        self.assertIn(NOT_UTF8, problem["error"])

    def test_the_compact_rule_reports_the_file_and_leaves_it(self):
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                path = self.file_of(provider)
                result = instruction_setup.ensure_compact_rules(self.root, [provider], REPO_ROOT)
                self.assert_reported(result["problems"], "path", path)
                self.assertEqual(result["written"], [])
                self.assertEqual(path.read_bytes(), LATIN1)

    def test_the_other_file_is_still_written(self):
        for bad, good in (("CLAUDE.md", "AGENTS.md"), ("AGENTS.md", "CLAUDE.md")):
            with self.subTest(bad=bad):
                (self.root / bad).write_bytes(LATIN1)
                (self.root / good).write_text("# Mine\n", encoding="utf-8")
                result = instruction_setup.ensure_compact_rules(self.root, providers.ALL_PROVIDERS, REPO_ROOT)
                self.assertEqual([p["path"] for p in result["problems"]], [bad])
                self.assertEqual([w["path"] for w in result["written"]], [good])
                self.assertEqual((self.root / bad).read_bytes(), LATIN1)
                reconciled = plugin_instructions.reconcile(self.root, set(providers.ALL_PROVIDERS), self.shipped)
                self.assertEqual([p["file"] for p in reconciled["problems"]], [bad])
                self.assertEqual([c["file"] for c in reconciled["changes"]], [good])
                self.assertEqual((self.root / bad).read_bytes(), LATIN1)

    def test_a_bad_byte_late_in_the_file_is_found(self):
        data = b"# fine\n" * 5000 + b"\xff\n"
        path = self.file_of("claude", data)
        result = instruction_setup.ensure_compact_rules(self.root, ["claude"], REPO_ROOT)
        self.assert_reported(result["problems"], "path", path)
        self.assertEqual(path.read_bytes(), data)

    def test_the_sync_function_the_installers_call_returns_a_status(self):
        path = self.file_of("codex")
        template = REPO_ROOT.joinpath(*instruction_setup.BLOCKS_DIR, instruction_setup.COMPACT_RULE + ".md")
        self.assertEqual(instruction_setup.sync_compact_rule(self.root, path, template), "not-utf8")
        self.assertEqual(path.read_bytes(), LATIN1)

    def test_plugin_blocks_report_the_file_on_write_and_on_removal(self):
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                path = self.file_of(provider)
                for result in (
                    plugin_instructions.reconcile(self.root, {provider}, self.shipped),
                    plugin_instructions.remove_all(self.root, {provider}, self.shipped),
                ):
                    self.assert_reported(result["problems"], "file", path)
                    self.assertEqual(result["changes"], [])
                    self.assertEqual(path.read_bytes(), LATIN1)

    def test_missing_tells_an_unreadable_encoding_from_an_absent_block(self):
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                self.file_of(provider)
                (item,) = plugin_instructions.missing(self.root, {provider}, self.shipped)
                self.assertEqual(item["state"], "not-utf8")


@requires_bash()
class CommandsTest(StoreTestCase):
    """Real bind, sync, plugin enable/disable, doctor and unbind, once per provider."""

    def setUp(self):
        super().setUp()
        versions.install_from_tree(REPO_ROOT, version="9.9.9", force=True, make_current=True)
        fake_home = self.tmp / "fake-home"
        fake_home.mkdir()
        patcher = mock.patch.dict(os.environ, {"HOME": str(fake_home)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def json_of(self, *args):
        code, out, err = self.run_cli(*args, "--json")
        self.assertNotIn("Traceback", err)
        return code, json.loads(out)

    def lifecycle(self, provider, data):
        root = self.new_project("latin1-{}-{}".format(provider, len(data)))
        rel = plugin_instructions.FILES[provider]
        path = root / rel
        path.write_bytes(data)

        result = bind.bind(root, provider_names=[provider], mode="link")
        self.assertEqual([p["path"] for p in result["compact_instructions"]["problems"]], [rel])
        self.assertIn(NOT_UTF8, result["compact_instructions"]["problems"][0]["error"])
        self.assertEqual(path.read_bytes(), data, "bind")

        code, body = self.json_of("sync", str(root))
        self.assertEqual(code, 0, body)
        self.assertEqual(path.read_bytes(), data, "sync")

        code, body = self.json_of("plugin", "enable", "codegraph", "--force", "--path", str(root))
        self.assertEqual(code, 0, body)
        self.assertEqual([p["file"] for p in body["instructions"]["problems"]], [rel])
        self.assertIn(NOT_UTF8, body["instructions"]["problems"][0]["error"])
        self.assertEqual(path.read_bytes(), data, "plugin enable")

        _code, body = self.json_of("doctor", str(root))
        messages = [f["message"] for f in body["findings"] if f["category"] == "plugins"]
        self.assertTrue(any(rel in m and NOT_UTF8 in m for m in messages), messages)
        self.assertFalse(any("missing from {}".format(rel) in m and "instructions of" in m for m in messages), messages)
        self.assertEqual(path.read_bytes(), data, "doctor")

        code, body = self.json_of("plugin", "disable", "codegraph", "--path", str(root))
        self.assertEqual(code, 0, body)
        self.assertEqual(path.read_bytes(), data, "plugin disable")

        unbound = bind.unbind(root)
        self.assertTrue(any(p["path"] == rel and NOT_UTF8 in p["error"] for p in unbound["problems"]), unbound)
        self.assertEqual(path.read_bytes(), data, "unbind")

    def run_for(self, provider, data=LATIN1):
        missing = [tool for tool in TOOLS[provider] if shutil.which(tool) is None]
        if missing:
            self.skipTest("{} needs {}".format(provider, ", ".join(missing)))
        self.lifecycle(provider, data)

    def test_every_provider(self):
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                self.run_for(provider)

    def test_the_codex_installer_does_not_upgrade_its_banner_rule_in_such_a_file(self):
        self.run_for("codex", OLD_CODEX_BANNER)


def _between(script, start, end):
    text = (REPO_ROOT / "scripts" / script).read_text(encoding="utf-8")
    begin = text.index(start)
    return text[begin:text.index(end, begin)]


def _edited_legacy_rule():
    lines = list(VARIANTS["install-dev-team-agents-path"])
    lines[4] = lines[4] + " (mine)"
    return ("\n".join(lines) + "\n").encode("utf-8")


KEPT_LEGACY = "keeps an edited legacy pre-compact rule"


class _InstallerSection(unittest.TestCase):
    """Runs one section of a shipped installer, cut from the file itself, against a temporary project."""

    preamble = ""
    section = ("", "", "")

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="not-utf8-"))
        self.addCleanup(shutil.rmtree, str(self.tmp), ignore_errors=True)
        self.root = self.tmp / "project"
        self.root.mkdir()
        self.script = self.tmp / "section.sh"
        self.script.write_bytes((self.preamble + _between(*self.section)).encode("utf-8"))

    def run_section(self, source=REPO_ROOT, **env):
        result = subprocess.run(
            [shells.bash_path(), self.script.as_posix(), self.root.as_posix(), Path(source).as_posix()],
            env=dict(os.environ, **env), stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120,
        )
        output = (result.stdout + result.stderr).decode("utf-8", "replace")
        self.assertEqual(result.returncode, 0, output)
        return output


@requires_bash()
class InstallShInstructionFileTest(_InstallerSection):
    """Steps 8 and 8b of install.sh: the compact rule, then the commit-rule append."""

    preamble = "set -euo pipefail\nPROJECT_ROOT=$1\nINSTALL_DIR=$2\n"
    section = ("install.sh", "# ── Step 8: Install the canonical pre-compact", "# ── Step 9")
    MARKER = b"<!-- dev-team-agents: commit-rule -->"

    def setUp(self):
        super().setUp()
        self.claude_md = self.root / "CLAUDE.md"
        self.without_template = self.tmp / "no-template"
        self.without_template.mkdir()

    @unittest.skipIf(os.name == "nt", "needs a symlink")
    def test_a_link_to_a_latin1_file_is_not_appended_to(self):
        target = self.root / "AGENTS.md"
        target.write_bytes(LATIN1)
        self.claude_md.symlink_to("AGENTS.md")
        output = self.run_section()
        self.assertEqual(target.read_bytes(), LATIN1)
        self.assertIn("Commit rule not added: CLAUDE.md " + NOT_UTF8, output)

    @unittest.skipIf(os.name == "nt", "needs a symlink")
    def test_a_link_to_a_utf8_file_still_gets_the_rule(self):
        target = self.root / "AGENTS.md"
        target.write_bytes(b"# Mine\n")
        self.claude_md.symlink_to("AGENTS.md")
        self.run_section()
        self.assertIn(self.MARKER, target.read_bytes())

    def test_a_latin1_file_is_not_appended_to_when_the_template_is_missing(self):
        self.claude_md.write_bytes(LATIN1)
        output = self.run_section(self.without_template)
        self.assertEqual(self.claude_md.read_bytes(), LATIN1)
        self.assertIn("Commit rule not added: CLAUDE.md " + NOT_UTF8, output)

    def test_a_latin1_file_is_not_appended_to_when_the_template_is_there(self):
        self.claude_md.write_bytes(LATIN1)
        self.run_section()
        self.assertEqual(self.claude_md.read_bytes(), LATIN1)

    def test_an_edited_legacy_rule_is_reported_and_left_alone(self):
        data = _edited_legacy_rule()
        self.claude_md.write_bytes(data)
        output = self.run_section()
        self.assertIn(KEPT_LEGACY, output)
        self.assertNotIn("already present", output)
        self.assertTrue(self.claude_md.read_bytes().startswith(data))
        self.assertEqual(self.claude_md.read_bytes().count(b"<!-- dev-team-agents: pre-compact-auto-summary -->"), 1)

    def test_a_result_inherited_from_the_environment_decides_nothing(self):
        self.claude_md.write_bytes(b"# Mine\n")
        self.run_section(self.without_template, _DTA_COMPACT_RESULT="not-utf8")
        self.assertIn(self.MARKER, self.claude_md.read_bytes())

    def path_with(self, *tools):
        bin_dir = self.tmp / "bin"
        bin_dir.mkdir()
        for tool in tools:
            found = shutil.which(tool)
            if found is None:
                self.skipTest("needs {}".format(tool))
            (bin_dir / tool).symlink_to(found)
        return str(bin_dir)

    @unittest.skipIf(os.name == "nt", "builds a PATH of symlinks")
    def test_without_python_iconv_decides(self):
        path = self.path_with("grep", "cat", "iconv")
        self.claude_md.write_bytes(LATIN1)
        self.run_section(PATH=path)
        self.assertEqual(self.claude_md.read_bytes(), LATIN1)
        self.claude_md.write_bytes(b"# Mine\n")
        self.run_section(PATH=path)
        self.assertIn(self.MARKER, self.claude_md.read_bytes())

    @unittest.skipIf(os.name == "nt", "builds a PATH of symlinks")
    def test_without_python_or_iconv_an_existing_file_is_left_alone(self):
        path = self.path_with("grep", "cat")
        self.claude_md.write_bytes(LATIN1)
        output = self.run_section(PATH=path)
        self.assertEqual(self.claude_md.read_bytes(), LATIN1)
        self.assertIn("could not be checked for UTF-8", output)


@requires_bash()
class CodexInstallerInstructionFileTest(_InstallerSection):
    """The AGENTS.md section of install-codex.sh, as a standalone install runs it."""

    preamble = 'set -euo pipefail\nPROJECT_ROOT=$1\nSOURCE_DIR=$2\nDRY_RUN=0\npo_native_path() { printf "%s" "$1"; }\n'
    section = (
        "install-codex.sh",
        "# ── project AGENTS.md rule for visible SessionStart banner",
        'if [[ $DRY_RUN -eq 0 && -z "$OWNED_FILE" ]]; then',
    )

    def setUp(self):
        super().setUp()
        self.agents_md = self.root / "AGENTS.md"

    def test_an_edited_legacy_rule_is_reported_and_left_alone(self):
        data = _edited_legacy_rule()
        self.agents_md.write_bytes(data)
        output = self.run_section()
        self.assertIn(KEPT_LEGACY, output)
        self.assertNotIn("preserved", output)
        self.assertTrue(self.agents_md.read_bytes().startswith(data))
        self.assertEqual(self.agents_md.read_bytes().count(b"<!-- dev-team-agents: pre-compact-auto-summary -->"), 1)

    def test_a_latin1_file_is_reported_in_words(self):
        self.agents_md.write_bytes(LATIN1)
        output = self.run_section()
        self.assertEqual(self.agents_md.read_bytes(), LATIN1)
        self.assertIn(NOT_UTF8, output)
        self.assertNotIn("not-utf8", output)

    @unittest.skipIf(os.name == "nt" or os.geteuid() == 0, "needs a file this user cannot read")
    def test_a_file_that_cannot_be_read_is_not_called_non_utf8(self):
        self.agents_md.write_bytes(b"# Mine\n")
        self.agents_md.chmod(0)
        self.addCleanup(self.agents_md.chmod, 0o644)
        output = self.run_section()
        self.assertIn("could not be read and checked for UTF-8", output)
        self.assertNotIn(NOT_UTF8, output)


@requires_bash()
class OpencodeInstallerInstructionFileTest(_InstallerSection):
    """The AGENTS.md compact-rule section of install-opencode.sh."""

    preamble = "set -euo pipefail\nPROJECT_ROOT=$1\nSOURCE_DIR=$2\nDRY_RUN=0\n"
    section = (
        "install-opencode.sh",
        'if [[ $DRY_RUN -eq 0 ]]; then\n  python3 - "$SOURCE_DIR/scripts/lib"',
        'if [[ $DRY_RUN -eq 0 && -z "$OWNED_FILE" ]]; then\n  po_record_ledger',
    )

    def test_a_latin1_file_is_reported_in_words(self):
        agents_md = self.root / "AGENTS.md"
        agents_md.write_bytes(LATIN1)
        output = self.run_section()
        self.assertEqual(agents_md.read_bytes(), LATIN1)
        self.assertIn(NOT_UTF8, output)
        self.assertNotIn("not-utf8", output)

    def test_an_edited_legacy_rule_is_reported_and_left_alone(self):
        data = _edited_legacy_rule()
        agents_md = self.root / "AGENTS.md"
        agents_md.write_bytes(data)
        output = self.run_section()
        self.assertIn(KEPT_LEGACY, output)
        self.assertNotIn("preserved", output)
        self.assertEqual(agents_md.read_bytes(), data)


if __name__ == "__main__":
    unittest.main()
