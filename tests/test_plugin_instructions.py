"""Plugin instruction blocks in every bound provider's instruction file (ADR-0083).

One writer covers all providers, so every case runs once per provider in
`providers.ALL_PROVIDERS`; the parity guard fails when a provider is added without
its instruction file and its fixtures.
"""

import json
import os
import shutil
import unittest

from devteam_support import REPO_ROOT, StoreTestCase, requires_bash

from devteam import bind, doctor, paths, plugin_instructions, plugins, providers, versions

TEXT = "## Sample\n\nAsk the sample index before searching raw files."

START = plugin_instructions.start_marker("sample")
END = plugin_instructions.end_marker("sample")

#: The file each provider loads on every turn; a provider added without one fails the parity test.
EXPECTED_FILES = {"claude": "CLAUDE.md", "opencode": "AGENTS.md", "codex": "AGENTS.md"}

#: A project's own instruction file: its rules, the devteam routing section with a retired
#: plugin's key, and a section after it. Everything but the GRAPHIFY line must survive.
EXISTING = (
    "# Project\n\nOur own rule.\n\n"
    "## dev-team-agents\n<!-- devteam:routing v4 -->\n\n"
    "PROJECT_TYPE: new\nTESTS_REQUIRED: yes\nGRAPHIFY: disabled\nBACKLOG_LOCATION: local\n\n"
    "## Later section\n\nGRAPHIFY: disabled is quoted here and stays.\n"
)


class InstructionsTestCase(StoreTestCase):
    def setUp(self):
        super().setUp()
        self.root = self.tmp / "project"
        (self.root / ".dev-team-agents").mkdir(parents=True)
        directory = self.tmp / "plugins" / "sample"
        directory.mkdir(parents=True)
        (directory / "instructions.md").write_text(TEXT + "\n")
        self.plugin = plugins.Plugin(directory, {
            "schema": 1, "name": "sample", "title": "Sample", "description": "d",
            "instructions": "instructions.md",
        })
        self.plugins = {"sample": self.plugin}

    def enable(self, plugin=None, on=True):
        plugins.write_settings(self.root, plugin or self.plugin, on, {})

    def write(self, rel, text):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path

    def read(self, provider):
        return (self.root / plugin_instructions.FILES[provider]).read_text()


class ParityTest(unittest.TestCase):
    def test_every_provider_has_an_instruction_file(self):
        self.assertEqual(set(plugin_instructions.FILES), set(providers.ALL_PROVIDERS))
        self.assertEqual(plugin_instructions.FILES, EXPECTED_FILES)


class ReconcileTest(InstructionsTestCase):
    def test_enabled_plugin_block_is_written_for_each_bound_provider(self):
        self.enable()
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                for rel in set(EXPECTED_FILES.values()):
                    (self.root / rel).unlink(missing_ok=True)
                result = plugin_instructions.reconcile(self.root, [provider], self.plugins)
                self.assertEqual(result["problems"], [])
                self.assertEqual([c["action"] for c in result["changes"]], ["added"])
                self.assertEqual(result["changes"][0]["providers"], [provider])
                self.assertEqual(self.read(provider), "{}\n{}\n{}\n".format(START, TEXT, END))

    def test_shared_agents_file_gets_one_block(self):
        self.enable()
        result = plugin_instructions.reconcile(self.root, providers.ALL_PROVIDERS, self.plugins)
        self.assertEqual(sorted(c["file"] for c in result["changes"]), ["AGENTS.md", "CLAUDE.md"])
        self.assertEqual((self.root / "AGENTS.md").read_text().count(START), 1)

    def test_second_run_changes_nothing(self):
        self.enable()
        plugin_instructions.reconcile(self.root, providers.ALL_PROVIDERS, self.plugins)
        snapshot = {p: self.read(p) for p in providers.ALL_PROVIDERS}
        again = plugin_instructions.reconcile(self.root, providers.ALL_PROVIDERS, self.plugins)
        self.assertEqual(again["changes"], [])
        for provider in providers.ALL_PROVIDERS:
            self.assertEqual(self.read(provider), snapshot[provider])

    def test_existing_content_is_kept_and_block_removed_on_disable(self):
        own = "# Project\n\nOur own rule.\n"
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                self.write(plugin_instructions.FILES[provider], own)
                self.enable()
                plugin_instructions.reconcile(self.root, [provider], self.plugins)
                self.assertTrue(self.read(provider).startswith(own + "\n" + START))
                self.enable(on=False)
                result = plugin_instructions.reconcile(self.root, [provider], self.plugins)
                self.assertEqual([c["action"] for c in result["changes"]], ["removed"])
                self.assertEqual(self.read(provider), own)

    def test_changed_text_replaces_the_block_in_place(self):
        self.enable()
        self.write("CLAUDE.md", "top\n\n{}\nold text\n{}\n\nbottom\n".format(START, END))
        result = plugin_instructions.reconcile(self.root, ["claude"], self.plugins)
        self.assertEqual([c["action"] for c in result["changes"]], ["updated"])
        self.assertEqual(self.read("claude"), "top\n\n{}\n{}\n{}\n\nbottom\n".format(START, TEXT, END))

    def test_unterminated_block_is_reported_and_left_alone(self):
        self.enable()
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                text = "mine\n{}\nhalf a block\n".format(START)
                self.write(plugin_instructions.FILES[provider], text)
                result = plugin_instructions.reconcile(self.root, [provider], self.plugins)
                self.assertEqual(result["changes"], [])
                self.assertEqual(len(result["problems"]), 1)
                self.assertEqual(self.read(provider), text)

    def test_crlf_file_keeps_its_line_endings(self):
        self.enable()
        self.write("CLAUDE.md", "")
        (self.root / "CLAUDE.md").write_bytes(b"mine\r\n")
        plugin_instructions.reconcile(self.root, ["claude"], self.plugins)
        raw = (self.root / "CLAUDE.md").read_bytes()
        self.assertNotIn(b"\n", raw.replace(b"\r\n", b""))

    def test_unselected_provider_is_not_touched(self):
        self.enable()
        plugin_instructions.reconcile(self.root, [], self.plugins)
        for rel in set(EXPECTED_FILES.values()):
            self.assertFalse((self.root / rel).exists())

    def test_disabled_plugin_creates_no_file(self):
        result = plugin_instructions.reconcile(self.root, providers.ALL_PROVIDERS, self.plugins)
        self.assertEqual(result, {"changes": [], "problems": [], "retired": []})
        for rel in set(EXPECTED_FILES.values()):
            self.assertFalse((self.root / rel).exists())

    def test_remove_all_takes_every_block_out(self):
        self.enable()
        plugin_instructions.reconcile(self.root, providers.ALL_PROVIDERS, self.plugins)
        removed = plugin_instructions.remove_all(self.root, providers.ALL_PROVIDERS, self.plugins)
        self.assertEqual(len(removed["changes"]), 2)
        for provider in providers.ALL_PROVIDERS:
            self.assertNotIn(START, self.read(provider))

    def test_missing_reports_absent_blocks_per_file(self):
        self.enable()
        found = plugin_instructions.missing(self.root, providers.ALL_PROVIDERS, self.plugins)
        self.assertEqual(sorted(item["file"] for item in found), ["AGENTS.md", "CLAUDE.md"])
        plugin_instructions.reconcile(self.root, providers.ALL_PROVIDERS, self.plugins)
        self.assertEqual(plugin_instructions.missing(self.root, providers.ALL_PROVIDERS, self.plugins), [])

    def test_text_with_markers_or_too_big_is_refused(self):
        self.enable()
        for body in ("x\n" + END + "\n", "x" * (plugins.INSTRUCTIONS_MAX_BYTES + 1)):
            with self.subTest(size=len(body)):
                (self.plugin.dir / "instructions.md").write_text(body)
                result = plugin_instructions.reconcile(self.root, ["claude"], self.plugins)
                self.assertEqual(len(result["problems"]), 1)
                self.assertFalse((self.root / "CLAUDE.md").exists())

    def test_instructions_path_escaping_the_plugin_is_refused(self):
        (self.tmp / "plugins" / "outside.md").write_text("x\n")
        self.plugin.manifest["instructions"] = "../outside.md"
        with self.assertRaises(ValueError):
            plugin_instructions.instruction_text(self.plugin)


class SafetyTest(InstructionsTestCase):
    """What a project's own file layout must never lose (security and code review of ADR-0083)."""

    def test_link_out_of_the_project_is_left_alone(self):
        self.enable()
        secret = self.tmp / "outside.txt"
        secret.write_text("SECRET=abc\n")
        os.symlink(str(secret), str(self.root / "CLAUDE.md"))
        result = plugin_instructions.reconcile(self.root, ["claude"], self.plugins)
        self.assertEqual(result["changes"], [])
        self.assertEqual(len(result["problems"]), 1)
        self.assertTrue((self.root / "CLAUDE.md").is_symlink())
        self.assertEqual(secret.read_text(), "SECRET=abc\n")

    def test_dangling_link_is_left_alone(self):
        self.enable()
        os.symlink("nowhere.md", str(self.root / "CLAUDE.md"))
        result = plugin_instructions.reconcile(self.root, ["claude"], self.plugins)
        self.assertEqual(result["changes"], [])
        self.assertTrue((self.root / "CLAUDE.md").is_symlink())

    def test_link_inside_the_project_is_followed_and_kept(self):
        self.enable()
        self.write("AGENTS.md", "shared rules\n")
        os.symlink("AGENTS.md", str(self.root / "CLAUDE.md"))
        result = plugin_instructions.reconcile(self.root, providers.ALL_PROVIDERS, self.plugins)
        self.assertEqual(result["problems"], [])
        self.assertEqual(len(result["changes"]), 1)
        self.assertEqual(sorted(result["changes"][0]["providers"]), sorted(providers.ALL_PROVIDERS))
        self.assertTrue((self.root / "CLAUDE.md").is_symlink())
        self.assertEqual((self.root / "AGENTS.md").read_text().count(START), 1)

    def test_markers_inside_a_code_fence_are_the_users_text(self):
        quoted = "Example:\n\n```markdown\n{}\nquoted\n{}\n```\n".format(START, END)
        self.write("CLAUDE.md", quoted)
        self.enable()
        plugin_instructions.reconcile(self.root, ["claude"], self.plugins)
        self.assertTrue(self.read("claude").startswith(quoted))
        self.enable(on=False)
        plugin_instructions.reconcile(self.root, ["claude"], self.plugins)
        self.assertEqual(self.read("claude"), quoted)

    def test_unclosed_fence_is_reported_never_appended_twice(self):
        text = "# x\n```\nstray fence\n"
        self.write("CLAUDE.md", text)
        self.enable()
        for _ in range(2):
            result = plugin_instructions.reconcile(self.root, ["claude"], self.plugins)
            self.assertEqual(result["changes"], [])
            self.assertEqual(len(result["problems"]), 1)
        self.assertEqual(self.read("claude"), text)
        states = [i["state"] for i in plugin_instructions.missing(self.root, ["claude"], self.plugins)]
        self.assertEqual(states, ["unclosed-fence"])

    def test_closed_fence_before_the_block_is_fine(self):
        text = "````\n```\nstill code\n````\n"
        self.write("CLAUDE.md", text)
        self.enable()
        for _ in range(2):
            plugin_instructions.reconcile(self.root, ["claude"], self.plugins)
        self.assertEqual(self.read("claude").count(START), 1)

    def test_link_to_a_file_that_is_not_markdown_is_left_alone(self):
        self.enable()
        for target in (".env", ".git/config"):
            with self.subTest(target=target):
                (self.root / "CLAUDE.md").unlink(missing_ok=True)
                self.write(target, "KEEP=1\n")
                os.symlink(target, str(self.root / "CLAUDE.md"))
                result = plugin_instructions.reconcile(self.root, ["claude"], self.plugins)
                self.assertEqual(result["changes"], [])
                self.assertEqual((self.root / target).read_text(), "KEEP=1\n")

    def test_file_mode_is_kept(self):
        path = self.write("CLAUDE.md", "mine\n")
        os.chmod(str(path), 0o600)
        original_mode = os.stat(str(path)).st_mode & 0o777
        self.enable()
        plugin_instructions.reconcile(self.root, ["claude"], self.plugins)
        self.assertEqual(os.stat(str(path)).st_mode & 0o777, original_mode)

    def test_duplicate_block_is_reported_and_left_alone(self):
        text = "{0}\na\n{1}\n\n{0}\nb\n{1}\n".format(START, END)
        self.write("CLAUDE.md", text)
        self.enable()
        result = plugin_instructions.reconcile(self.root, ["claude"], self.plugins)
        self.assertEqual(result["changes"], [])
        self.assertEqual(len(result["problems"]), 1)
        self.assertEqual(self.read("claude"), text)
        states = [i["state"] for i in plugin_instructions.missing(self.root, ["claude"], self.plugins)]
        self.assertEqual(states, ["duplicate"])

    def test_broken_source_keeps_the_existing_block(self):
        self.enable()
        plugin_instructions.reconcile(self.root, ["claude"], self.plugins)
        before = self.read("claude")
        (self.plugin.dir / "instructions.md").write_text("x" * (plugins.INSTRUCTIONS_MAX_BYTES + 1))
        result = plugin_instructions.reconcile(self.root, ["claude"], self.plugins)
        self.assertEqual(result["changes"], [])
        self.assertEqual(len(result["problems"]), 1)
        self.assertEqual(self.read("claude"), before)

    def test_missing_tells_absent_stale_and_unterminated_apart(self):
        self.enable()
        self.assertEqual([i["state"] for i in plugin_instructions.missing(self.root, ["claude"], self.plugins)],
                         ["absent"])
        self.write("CLAUDE.md", "{}\nold\n{}\n".format(START, END))
        self.assertEqual([i["state"] for i in plugin_instructions.missing(self.root, ["claude"], self.plugins)],
                         ["stale"])
        self.write("CLAUDE.md", "{}\nold\n".format(START))
        self.assertEqual([i["state"] for i in plugin_instructions.missing(self.root, ["claude"], self.plugins)],
                         ["unterminated"])


class RetiredPluginTest(InstructionsTestCase):
    """Enabling a retired plugin's replacement drops its routing key and quarantines its settings."""

    def setUp(self):
        super().setUp()
        directory = self.tmp / "plugins" / "codegraph"
        directory.mkdir(parents=True)
        (directory / "instructions.md").write_text("## CodeGraph\n\nAsk the index.\n")
        self.codegraph = plugins.Plugin(directory, {
            "schema": 1, "name": "codegraph", "title": "CodeGraph", "description": "d",
            "instructions": "instructions.md",
        })
        self.plugins = {"codegraph": self.codegraph}
        self.settings = self.root / ".dev-team-agents" / "plugin-settings" / "graphify.json"
        self.settings.parent.mkdir(parents=True, exist_ok=True)
        self.settings.write_text('{"schema": 1, "enabled": true, "config": {}}\n')

    def test_replacement_enabled_cleans_up_on_every_provider(self):
        self.enable(self.codegraph)
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                self.write(plugin_instructions.FILES[provider], EXISTING)
                result = plugin_instructions.reconcile(self.root, [provider], self.plugins)
                self.assertEqual(result["problems"], [])
                after = self.read(provider)
                section = after.split("## dev-team-agents")[1].split("## Later section")[0]
                self.assertNotIn("GRAPHIFY", section)
                self.assertIn("TESTS_REQUIRED: yes\nBACKLOG_LOCATION: local", section)
                self.assertIn("GRAPHIFY: disabled is quoted here and stays.", after)
                self.assertIn("Our own rule.", after)
                self.assertIn(plugin_instructions.start_marker("codegraph"), after)
                self.assertIn("retired key removed", [c["action"] for c in result["changes"]])

    def test_settings_move_to_quarantine_only_with_a_project_id(self):
        self.enable(self.codegraph)
        plugin_instructions.reconcile(self.root, ["claude"], self.plugins)
        self.assertTrue(self.settings.exists())
        result = plugin_instructions.reconcile(self.root, ["claude"], self.plugins, project_id="p1")
        self.assertFalse(self.settings.exists())
        self.assertEqual([item["plugin"] for item in result["retired"]], ["graphify"])
        moved = list(paths.quarantine_dir("x").parent.rglob("graphify.json"))
        self.assertEqual(len(moved), 1)

    def test_nothing_is_cleaned_while_the_replacement_is_disabled(self):
        self.write("CLAUDE.md", EXISTING)
        result = plugin_instructions.reconcile(self.root, ["claude"], self.plugins, project_id="p1")
        self.assertEqual(result["changes"], [])
        self.assertEqual(self.read("claude"), EXISTING)
        self.assertTrue(self.settings.exists())

    def test_unbind_does_not_clean_retired_plugins(self):
        self.enable(self.codegraph)
        self.write("CLAUDE.md", EXISTING)
        plugin_instructions.remove_all(self.root, ["claude"], self.plugins)
        self.assertEqual(self.read("claude"), EXISTING)
        self.assertTrue(self.settings.exists())


class ManifestTest(unittest.TestCase):
    BASE = {"schema": 1, "name": "sample", "title": "Sample", "description": "d"}

    def test_valid_instructions_pass(self):
        self.assertEqual(plugins.validate_manifest(dict(self.BASE, instructions="docs/x.md")), [])

    def test_invalid_instructions_are_reported(self):
        for value in ("../x.md", "/abs.md", "x.txt", 3):
            with self.subTest(value=value):
                self.assertNotEqual(plugins.validate_manifest(dict(self.BASE, instructions=value)), [])

    def test_shipped_codegraph_declares_short_instructions(self):
        directory = REPO_ROOT / "plugins" / "codegraph"
        manifest = json.loads((directory / "plugin.json").read_text())
        self.assertEqual(manifest.get("instructions"), "instructions.md")
        text = plugin_instructions.instruction_text(plugins.Plugin(directory, manifest))
        self.assertIn("codegraph_explore", text)
        self.assertIn("CODEGRAPH_TELEMETRY=0 codegraph explore", text)


#: What each provider's installer needs, as in tests/test_provider_ownership.py.
TOOLS = {"claude": (), "opencode": ("bash", "python3", "jq"), "codex": ("bash", "python3")}


@requires_bash()
class BindLifecycleTest(StoreTestCase):
    """A real bind and unbind, with the shipped codegraph plugin enabled before the bind."""

    def setUp(self):
        super().setUp()
        versions.install_from_tree(REPO_ROOT, version="9.9.9", force=True, make_current=True)
        saved = os.environ.get("HOME")
        fake_home = self.tmp / "fake-home"
        fake_home.mkdir()
        os.environ["HOME"] = str(fake_home)
        self.addCleanup(lambda: os.environ.__setitem__("HOME", saved) if saved else os.environ.pop("HOME", None))

    def test_bind_writes_and_unbind_removes_the_block_on_every_provider(self):
        self.assertEqual(set(TOOLS), set(providers.ALL_PROVIDERS))
        start = plugin_instructions.start_marker("codegraph")
        ran = []
        for provider in providers.ALL_PROVIDERS:
            missing = [tool for tool in TOOLS[provider] if shutil.which(tool) is None]
            if missing:
                continue  # one provider's missing tool must not skip the others
            ran.append(provider)
            with self.subTest(provider=provider):
                root = self.new_project("instructions-{}".format(provider))
                settings_dir = root / ".dev-team-agents" / "plugin-settings"
                settings_dir.mkdir(parents=True, exist_ok=True)
                (settings_dir / "codegraph.json").write_text('{"schema": 1, "enabled": true, "config": {}}\n')
                (settings_dir / "graphify.json").write_text('{"schema": 1, "enabled": false, "config": {}}\n')
                rel = plugin_instructions.FILES[provider]
                (root / rel).write_text(EXISTING)
                result = bind.bind(root, provider_names=[provider], mode="link")
                self.assertEqual(result["plugin_instructions"]["problems"], [])
                text = (root / rel).read_text()
                self.assertIn(start, text)
                self.assertNotIn("GRAPHIFY: disabled\n", text.split("## Later section")[0])
                self.assertFalse((settings_dir / "graphify.json").exists())
                bind.unbind(root)
                self.assertNotIn(start, (root / rel).read_text())
                self.assertIn("Our own rule.", (root / rel).read_text())
        self.assertIn("claude", ran)


NOTES = {"schema": 1, "name": "notes", "title": "Notes", "description": "d", "instructions": "notes.md"}


class CliAndDoctorTest(StoreTestCase):
    """`devteam plugin enable` / `disable` and `doctor` drive the same writer (cli.py, doctor.py)."""

    def setUp(self):
        super().setUp()
        directory = self.source / "plugins" / "notes"
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "plugin.json").write_text(json.dumps(NOTES) + "\n")
        (directory / "notes.md").write_text("## Notes\n\nRead the notes first.\n")
        self.install_version("3.0.0", activate=True)
        self.root = self.new_project()
        self.pid = bind.bind(self.root, provider_names=["claude"])["project_id"]

    def cli(self, *args):
        code, out, _ = self.run_cli("plugin", *args, "--path", str(self.root), "--json")
        return code, json.loads(out)

    def test_enable_writes_and_disable_removes_the_block(self):
        start = plugin_instructions.start_marker("notes")
        code, body = self.cli("enable", "notes")
        self.assertEqual(code, 0)
        self.assertEqual([c["action"] for c in body["instructions"]["changes"]], ["added"])
        self.assertIn(start, (self.root / "CLAUDE.md").read_text())
        code, body = self.cli("disable", "notes")
        self.assertEqual(code, 0)
        self.assertEqual([c["action"] for c in body["instructions"]["changes"]], ["removed"])
        self.assertNotIn(start, (self.root / "CLAUDE.md").read_text())

    def test_doctor_reports_a_missing_block(self):
        self.cli("enable", "notes")
        (self.root / "CLAUDE.md").write_text("mine\n")
        manifest = bind.read_manifest(self.pid)
        findings = doctor._plugin_findings(self.root, manifest["providers"], manifest["version"])
        self.assertTrue(any("instructions of plugin 'notes' missing" in f["message"] for f in findings))


if __name__ == "__main__":
    unittest.main()
