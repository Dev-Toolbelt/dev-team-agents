"""Plugin MCP servers in every bound provider's config (ADR-0075).

One writer covers all providers, so every case runs once per provider in
`providers.ALL_PROVIDERS`; the parity guard fails when a provider is added
without its own reader, foreign entry and unreadable-file fixture.
"""

import argparse
import json
import os
import re
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from devteam_support import REPO_ROOT, StoreTestCase, requires_bash

from devteam import bind, cli, global_plugins, lock, plugin_instructions, plugin_mcp, plugins, providers, versions

MCP = {
    "server": "sample-graph",
    "command": "sample-graph",
    "args": ["serve", "--mcp"],
    "env": {"SAMPLE_TELEMETRY": "0"},
}


def _read_claude(root):
    data = json.loads((root / plugin_mcp.CLAUDE_FILE).read_text())
    return data.get("mcpServers", {}).get(MCP["server"])


def _read_opencode(root):
    data = json.loads((root / plugin_mcp.OPENCODE_FILE).read_text())
    return data.get("mcp", {}).get("servers", {}).get(MCP["server"])


def _read_codex(root):
    path = root / plugin_mcp.CODEX_FILE
    if not path.exists():
        return None
    _, inside = plugin_mcp.split_codex(path.read_text())
    match = re.search(r"^\[mcp_servers\.{}\]\n((?:(?!\[).*\n?)*)".format(re.escape(MCP["server"])), inside, re.M)
    return match.group(1) if match else None


#: Reads the server entry back, or None when it is absent.
READERS = {"claude": _read_claude, "opencode": _read_opencode, "codex": _read_codex}

#: A file the user already has, holding their own settings and an unrelated server.
EXISTING = {
    "claude": (plugin_mcp.CLAUDE_FILE, json.dumps({"mcpServers": {"theirs": {"command": "x"}}, "zeta": 1}, indent=2)),
    "opencode": (plugin_mcp.OPENCODE_FILE, json.dumps(
        {"$schema": "https://opencode.ai/config.json", "command": {"mine": {}}, "mcp": {"servers": {"theirs": {
            "type": "local", "command": ["x"]}}}}, indent=2)),
    "codex": (plugin_mcp.CODEX_FILE, 'model = "gpt"\n\n[mcp_servers.theirs]\ncommand = "x"\n'),
}

#: A same-named server the user defined with another command: never ours.
FOREIGN = {
    "claude": (plugin_mcp.CLAUDE_FILE, json.dumps({"mcpServers": {MCP["server"]: {"command": "other"}}})),
    "opencode": (plugin_mcp.OPENCODE_FILE, json.dumps(
        {"mcp": {"servers": {MCP["server"]: {"type": "local", "command": ["other"]}}}})),
    "codex": (plugin_mcp.CODEX_FILE, '[mcp_servers.{}]\ncommand = "other"\n'.format(MCP["server"])),
}

#: A file plugin_mcp must refuse to rewrite. Codex has no such case: TOML is edited as text,
#: and the fenced block is the only part ever touched.
UNREADABLE = {
    "claude": (plugin_mcp.CLAUDE_FILE, '{\n  // comment\n  "mcpServers": {}\n}\n'),
    "opencode": (plugin_mcp.OPENCODE_FILE, '{\n  // comment\n  "mcp": {}\n}\n'),
    "codex": None,
}


class PluginMcpTestCase(StoreTestCase):
    def setUp(self):
        super().setUp()
        self.root = self.tmp / "project"
        (self.root / ".dev-team-agents").mkdir(parents=True)
        directory = self.tmp / "plugins" / "sample"
        directory.mkdir(parents=True)
        self.plugin = plugins.Plugin(directory, {
            "schema": 1, "name": "sample", "title": "Sample", "description": "d", "mcp": MCP,
        })
        self.plugins = {"sample": self.plugin}

    def enable(self, on=True):
        plugins.write_settings(self.root, self.plugin, on, {})

    def write(self, rel, text):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path


#: What each provider reads after a `plugin install`: its MCP config and its instruction file.
INSTALL_TARGETS = {
    "claude": (".mcp.json", "CLAUDE.md"),
    "opencode": (".opencode/opencode.json", "AGENTS.md"),
    "codex": (".codex/config.toml", "AGENTS.md"),
}

NOTHING_DONE = {"mcp": {"changes": [], "problems": []},
                "instructions": {"changes": [], "problems": [], "retired": []}}


def _snapshot(root):
    """``{relative path: bytes or link target}`` for everything in the project but git's own."""
    found = {}
    for base, dirs, files in os.walk(str(root)):
        dirs[:] = [d for d in dirs if d != ".git"]
        for name in files + [d for d in dirs if os.path.islink(os.path.join(base, d))]:
            path = Path(base) / name
            rel = str(path.relative_to(root))
            found[rel] = os.readlink(str(path)) if path.is_symlink() else path.read_bytes()
    return found


NOT_UTF8 = b"\xff\xfenot utf-8\n"


class ParityTest(unittest.TestCase):
    def test_every_provider_has_a_writer_and_fixtures(self):
        for table in (plugin_mcp.RECONCILERS, plugin_mcp.FILES, READERS, EXISTING, FOREIGN, UNREADABLE):
            self.assertEqual(set(table), set(providers.ALL_PROVIDERS))


class ReconcileTest(PluginMcpTestCase):
    def test_enabled_plugin_is_written_for_each_bound_provider(self):
        self.enable()
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                result = plugin_mcp.reconcile(self.root, [provider], self.plugins)
                self.assertEqual(result["problems"], [])
                self.assertEqual([c["action"] for c in result["changes"]], ["added"])
                self.assertIsNotNone(READERS[provider](self.root))

    def test_entry_shapes(self):
        self.enable()
        plugin_mcp.reconcile(self.root, providers.ALL_PROVIDERS, self.plugins)
        self.assertEqual(_read_claude(self.root), {
            "type": "stdio", "command": "sample-graph", "args": ["serve", "--mcp"],
            "env": {"SAMPLE_TELEMETRY": "0", plugin_mcp.MARKER_ENV: "sample-graph"}})
        self.assertEqual(_read_opencode(self.root), {
            "type": "local", "command": ["sample-graph", "serve", "--mcp"],
            "environment": {"SAMPLE_TELEMETRY": "0", plugin_mcp.MARKER_ENV: "sample-graph"}, "codemode": False})
        self.assertIn('command = "sample-graph"', _read_codex(self.root))
        self.assertIn('args = ["serve", "--mcp"]', _read_codex(self.root))
        self.assertIn('SAMPLE_TELEMETRY = "0"', (self.root / plugin_mcp.CODEX_FILE).read_text())

    def test_second_run_changes_nothing(self):
        self.enable()
        plugin_mcp.reconcile(self.root, providers.ALL_PROVIDERS, self.plugins)
        snapshot = {p: (self.root / f).read_text() for p, f in plugin_mcp.FILES.items()}
        again = plugin_mcp.reconcile(self.root, providers.ALL_PROVIDERS, self.plugins)
        self.assertEqual(again["changes"], [])
        for provider, rel in plugin_mcp.FILES.items():
            self.assertEqual((self.root / rel).read_text(), snapshot[provider])

    def test_existing_content_is_kept_and_entry_removed_on_disable(self):
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                rel, text = EXISTING[provider]
                self.write(rel, text)
                self.enable()
                plugin_mcp.reconcile(self.root, [provider], self.plugins)
                self.assertIsNotNone(READERS[provider](self.root))
                self.assertIn("theirs", (self.root / rel).read_text())
                self.enable(False)
                result = plugin_mcp.reconcile(self.root, [provider], self.plugins)
                self.assertEqual([c["action"] for c in result["changes"]], ["removed"])
                self.assertIsNone(READERS[provider](self.root))
                after = (self.root / rel).read_text()
                self.assertIn("theirs", after)
                if provider == "codex":
                    self.assertEqual(after, text)
                else:
                    self.assertEqual(
                        {k: v for k, v in json.loads(after).items() if k not in ("mcp", "mcpServers")},
                        {k: v for k, v in json.loads(text).items() if k not in ("mcp", "mcpServers")})

    def test_foreign_same_named_server_is_left_alone(self):
        self.enable()
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                rel, text = FOREIGN[provider]
                self.write(rel, text)
                result = plugin_mcp.reconcile(self.root, [provider], self.plugins)
                self.assertEqual(result["changes"], [])
                self.assertEqual(len(result["problems"]), 1)
                self.assertEqual((self.root / rel).read_text(), text)
                removed = plugin_mcp.remove_all(self.root, [provider], self.plugins)
                self.assertEqual(removed["changes"], [])
                self.assertEqual((self.root / rel).read_text(), text)

    def test_unreadable_file_is_reported_never_rewritten(self):
        self.enable()
        for provider, case in UNREADABLE.items():
            if case is None:
                continue
            with self.subTest(provider=provider):
                rel, text = case
                self.write(rel, text)
                result = plugin_mcp.reconcile(self.root, [provider], self.plugins)
                self.assertEqual(result["changes"], [])
                self.assertEqual(len(result["problems"]), 1)
                self.assertEqual((self.root / rel).read_text(), text)

    def test_unselected_provider_is_not_touched(self):
        self.enable()
        plugin_mcp.reconcile(self.root, [], self.plugins)
        for rel in plugin_mcp.FILES.values():
            self.assertFalse((self.root / rel).exists())

    def test_disabled_plugin_creates_no_file(self):
        result = plugin_mcp.reconcile(self.root, providers.ALL_PROVIDERS, self.plugins)
        self.assertEqual(result, {"changes": [], "problems": []})
        for rel in plugin_mcp.FILES.values():
            self.assertFalse((self.root / rel).exists())

    def test_missing_reports_absent_entries_per_provider(self):
        self.enable()
        self.assertEqual(
            sorted(item["provider"] for item in plugin_mcp.missing(self.root, providers.ALL_PROVIDERS, self.plugins)),
            sorted(providers.ALL_PROVIDERS))
        plugin_mcp.reconcile(self.root, providers.ALL_PROVIDERS, self.plugins)
        self.assertEqual(plugin_mcp.missing(self.root, providers.ALL_PROVIDERS, self.plugins), [])

    def test_codex_block_is_replaced_not_duplicated(self):
        self.write(plugin_mcp.CODEX_FILE, 'model = "gpt"\n')
        self.enable()
        plugin_mcp.reconcile(self.root, ["codex"], self.plugins)
        plugin_mcp.reconcile(self.root, ["codex"], self.plugins, want={"sample-graph": dict(MCP, args=["x"])})
        text = (self.root / plugin_mcp.CODEX_FILE).read_text()
        self.assertEqual(text.count(plugin_mcp.BLOCK_START), 1)
        self.assertEqual(text.count("[mcp_servers.sample-graph]"), 1)
        self.assertTrue(text.startswith('model = "gpt"\n'))

    def test_codex_unterminated_block_is_reported_and_left_alone(self):
        text = 'a = 1\n{}\n[mcp_servers.sample-graph]\ncommand = "old"\n\n[mine]\nb = 2\n'.format(
            plugin_mcp.BLOCK_START)
        self.write(plugin_mcp.CODEX_FILE, text)
        result = plugin_mcp.remove_all(self.root, ["codex"], self.plugins)
        self.assertEqual(result["changes"], [])
        self.assertEqual(len(result["problems"]), 1)
        self.assertEqual((self.root / plugin_mcp.CODEX_FILE).read_text(), text)

    def test_same_command_without_the_marker_is_the_users(self):
        """A server the user (or CodeGraph's own installer) wrote is never rewritten or removed."""
        self.enable()
        for provider, entry in (
            ("claude", {"mcpServers": {"sample-graph": {"type": "stdio", "command": "sample-graph",
                                                         "args": ["serve", "--mcp"]}}}),
            ("opencode", {"mcp": {"servers": {"sample-graph": {"type": "local",
                                                              "command": ["sample-graph", "serve"]}}}}),
        ):
            with self.subTest(provider=provider):
                path = self.write(plugin_mcp.FILES[provider], json.dumps(entry))
                result = plugin_mcp.reconcile(self.root, [provider], self.plugins)
                self.assertEqual(result["changes"], [])
                self.assertEqual(len(result["problems"]), 1)
                self.assertEqual(json.loads(path.read_text()), entry)
                self.assertEqual(plugin_mcp.remove_all(self.root, [provider], self.plugins)["changes"], [])
                self.assertEqual([m["blocked"] for m in plugin_mcp.missing(self.root, [provider], self.plugins)],
                                 [True])

    def test_codex_detects_every_way_of_defining_the_server(self):
        self.enable()
        for text in (
            "[mcp_servers]\nsample-graph = { command = \"x\" }\n",
            "[mcp_servers.'sample-graph']\ncommand = \"x\"\n",
            "[mcp_servers.\"sample-graph\".env]\nA = \"1\"\n",
            "mcp_servers.sample-graph.command = \"x\"\n",
        ):
            with self.subTest(text=text):
                self.write(plugin_mcp.CODEX_FILE, text)
                result = plugin_mcp.reconcile(self.root, ["codex"], self.plugins)
                self.assertEqual(result["changes"], [])
                self.assertEqual((self.root / plugin_mcp.CODEX_FILE).read_text(), text)

    def test_codex_file_without_block_is_never_rewritten_when_nothing_is_wanted(self):
        text = 'model = "gpt"\n\n\n'
        self.write(plugin_mcp.CODEX_FILE, text)
        self.assertEqual(plugin_mcp.reconcile(self.root, ["codex"], self.plugins)["changes"], [])
        self.assertEqual((self.root / plugin_mcp.CODEX_FILE).read_text(), text)

    def test_empty_json_file_reads_as_absent(self):
        self.enable()
        self.write(plugin_mcp.CLAUDE_FILE, "")
        result = plugin_mcp.reconcile(self.root, ["claude"], self.plugins)
        self.assertEqual(result["problems"], [])
        self.assertIsNotNone(_read_claude(self.root))


class UndecodableFileTest(PluginMcpTestCase):
    def test_a_file_that_is_not_utf8_is_reported_and_never_rewritten(self):
        self.enable()
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                rel = plugin_mcp.FILES[provider]
                path = self.write(rel, "")
                path.write_bytes(NOT_UTF8)

                outcome = plugin_mcp.reconcile(self.root, [provider], self.plugins)

                self.assertEqual(outcome, {"changes": [], "problems": [
                    {"file": rel, "error": plugin_mcp.NOT_UTF8, "provider": provider}]})
                self.assertEqual([m["file"] for m in plugin_mcp.missing(self.root, [provider], self.plugins)], [rel])
                # Nothing of ours is in it, so an unbind has nothing to say.
                self.assertEqual(plugin_mcp.remove_all(self.root, [provider], self.plugins),
                                 {"changes": [], "problems": []})
                self.assertEqual(path.read_bytes(), NOT_UTF8)


class ManifestValidationTest(unittest.TestCase):
    BASE = {"schema": 1, "name": "sample", "title": "Sample", "description": "d"}

    def test_valid_mcp_passes(self):
        self.assertEqual(plugins.validate_manifest(dict(self.BASE, mcp=MCP)), [])

    def test_invalid_mcp_is_reported(self):
        bad = [
            {"command": "x"},
            {"server": "Bad Name", "command": "x"},
            {"server": "ok-name", "command": "x; rm -rf /"},
            {"server": "ok-name", "command": "x", "args": "serve"},
            {"server": "ok-name", "command": "x", "env": {"lower": "1"}},
            {"server": "ok-name", "command": "x", "extra": 1},
        ]
        for mcp in bad:
            with self.subTest(mcp=mcp):
                self.assertNotEqual(plugins.validate_manifest(dict(self.BASE, mcp=mcp)), [])


class RetiredSettingsTest(PluginMcpTestCase):
    def test_retired_plugin_settings_are_reported_and_kept(self):
        settings = self.root / ".dev-team-agents" / "plugin-settings" / "graphify.json"
        settings.parent.mkdir(parents=True)
        settings.write_text('{"schema": 1, "enabled": true, "config": {}}\n')
        found = plugins.retired_settings(self.root, {"codegraph"})
        self.assertEqual([item["plugin"] for item in found], ["graphify"])
        self.assertEqual(found[0]["replacement"], "codegraph")
        self.assertIn("devteam plugin enable codegraph", plugins.retired_message(found[0]))
        self.assertTrue(settings.exists())

    def test_shipped_plugin_is_not_retired(self):
        settings = self.root / ".dev-team-agents" / "plugin-settings" / "codegraph.json"
        settings.parent.mkdir(parents=True)
        settings.write_text("{}\n")
        self.assertEqual(plugins.retired_settings(self.root, {"codegraph"}), [])


class ShippedCodegraphTest(unittest.TestCase):
    def test_codegraph_manifest_keeps_telemetry_off(self):
        manifest = json.loads((Path(__file__).resolve().parent.parent / "plugins" / "codegraph" / "plugin.json")
                              .read_text())
        self.assertEqual(plugins.validate_manifest(manifest, dirname="codegraph"), [])
        self.assertIn("--no-telemetry", manifest["mcp"]["args"])
        self.assertEqual(manifest["mcp"]["env"].get("CODEGRAPH_TELEMETRY"), "0")

    def test_codegraph_keeps_its_legacy_mcp_command_for_every_provider(self):
        manifest = json.loads((Path(__file__).resolve().parent.parent / "plugins" / "codegraph" / "plugin.json")
                              .read_text())
        self.assertEqual(manifest["mcp"]["command"], "codegraph")
        self.assertEqual(manifest["mcp"]["args"], ["serve", "--mcp", "--no-telemetry"])
        self.assertNotIn("PATH", manifest["mcp"].get("env", {}))

    def test_codegraph_legacy_command_is_reconciled_for_claude_codex_and_opencode(self):
        manifest_path = Path(__file__).resolve().parent.parent / "plugins" / "codegraph" / "plugin.json"
        manifest = json.loads(manifest_path.read_text())
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / ".dev-team-agents").mkdir()
            plugin = plugins.Plugin(manifest_path.parent, manifest)
            plugins.write_settings(root, plugin, True, {})
            result = plugin_mcp.reconcile(root, providers.ALL_PROVIDERS, {"codegraph": plugin})
            self.assertEqual(result["problems"], [])
            for rel in plugin_mcp.FILES.values():
                text = (root / rel).read_text()
                self.assertNotIn("plugin-exec.sh", text)
                self.assertIn("codegraph", text)
                self.assertNotIn("DEVTEAM_TOOLS_BIN", text)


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

    def test_bind_writes_and_unbind_removes_the_server_on_every_provider(self):
        self.assertEqual(set(TOOLS), set(providers.ALL_PROVIDERS))
        for provider in providers.ALL_PROVIDERS:
            missing = [tool for tool in TOOLS[provider] if shutil.which(tool) is None]
            if missing:
                self.skipTest("{} needs {}".format(provider, ", ".join(missing)))
            with self.subTest(provider=provider):
                root = self.new_project("mcp-{}".format(provider))
                settings = root / ".dev-team-agents" / "plugin-settings" / "codegraph.json"
                settings.parent.mkdir(parents=True, exist_ok=True)
                settings.write_text('{"schema": 1, "enabled": true, "config": {}}\n')
                result = bind.bind(root, provider_names=[provider], mode="link")
                self.assertEqual(result["plugin_mcp"]["problems"], [])
                rel = plugin_mcp.FILES[provider]
                text = (root / rel).read_text()
                self.assertIn("codegraph", text)
                self.assertIn("--no-telemetry", text)
                self.assertIn(".codegraph/", (root / ".gitignore").read_text())
                bind.unbind(root)
                if (root / rel).exists():
                    self.assertNotIn("--no-telemetry", (root / rel).read_text())


@requires_bash()
class PluginInstallTest(StoreTestCase):
    """`devteam plugin install` where enablement arrived (a `git pull`) with no sync after it.

    Tool downloads are off (`DEVTEAM_SKIP_TOOLS`), so every install here reports `skipped`.
    """

    def setUp(self):
        super().setUp()
        versions.install_from_tree(REPO_ROOT, version="9.9.9", force=True, make_current=True)
        saved = os.environ.get("HOME")
        fake_home = self.tmp / "fake-home"
        fake_home.mkdir()
        os.environ["HOME"] = str(fake_home)
        self.addCleanup(lambda: os.environ.__setitem__("HOME", saved) if saved else os.environ.pop("HOME", None))

    def bound(self, provider):
        missing = [tool for tool in TOOLS[provider] if shutil.which(tool) is None]
        if missing:
            self.skipTest("{} needs {}".format(provider, ", ".join(missing)))
        root = self.new_project("install-{}".format(provider))
        bind.bind(root, provider_names=[provider], mode="link")
        return root

    def pull_enablement(self, root, name="codegraph"):
        settings = root / ".dev-team-agents" / "plugin-settings" / "{}.json".format(name)
        settings.parent.mkdir(parents=True, exist_ok=True)
        settings.write_text('{"schema": 1, "enabled": true, "config": {}}\n')

    def install(self, root, *args):
        code, out, err = self.run_cli("plugin", "install", *args, "--path", str(root), "--json")
        self.assertEqual(code, 0, err + out)
        body = json.loads(out)
        return body.get("data", body)

    def test_an_enabled_plugin_is_configured_on_every_provider(self):
        self.assertEqual(set(INSTALL_TARGETS), set(providers.ALL_PROVIDERS))
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                root = self.bound(provider)
                self.pull_enablement(root)
                mcp_file, instruction_file = INSTALL_TARGETS[provider]

                result = self.install(root, "codegraph", "--requirement", "codegraph")

                self.assertEqual([e["status"] for e in result["installation"]["tools"]], ["skipped"])
                self.assertIn("--no-telemetry", (root / mcp_file).read_text())
                self.assertIn(plugin_instructions.start_marker("codegraph"), (root / instruction_file).read_text())
                self.assertEqual(result["mcp"]["changes"], [
                    {"file": mcp_file, "server": "codegraph", "action": "added", "provider": provider}])
                self.assertEqual(result["mcp"]["problems"], [])
                self.assertEqual(result["instructions"]["changes"], [
                    {"file": instruction_file, "plugin": "codegraph", "action": "added", "providers": [provider]}])
                again = self.install(root, "codegraph", "--requirement", "codegraph")
                self.assertEqual({key: again[key] for key in NOTHING_DONE}, NOTHING_DONE)

    def test_a_disabled_plugin_leaves_the_project_untouched_on_every_provider(self):
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                root = self.bound(provider)
                before = _snapshot(root)

                result = self.install(root, "codegraph", "--requirement", "codegraph")

                self.assertEqual(_snapshot(root), before)
                self.assertEqual({key: result[key] for key in NOTHING_DONE}, NOTHING_DONE)
                self.assertFalse(result["plugin"]["enabled"])

    def test_files_that_are_not_utf8_are_reported_and_the_install_still_succeeds(self):
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                root = self.bound(provider)
                self.pull_enablement(root)
                mcp_file, instruction_file = INSTALL_TARGETS[provider]
                for rel in INSTALL_TARGETS[provider]:
                    (root / rel).parent.mkdir(parents=True, exist_ok=True)
                    (root / rel).write_bytes(NOT_UTF8)

                result = self.install(root, "codegraph", "--requirement", "codegraph")

                self.assertEqual([e["status"] for e in result["installation"]["tools"]], ["skipped"])
                self.assertEqual(result["mcp"]["problems"], [
                    {"file": mcp_file, "error": plugin_mcp.NOT_UTF8, "provider": provider}])
                self.assertEqual([p["file"] for p in result["instructions"]["problems"]], [instruction_file])
                for rel in INSTALL_TARGETS[provider]:
                    self.assertEqual((root / rel).read_bytes(), NOT_UTF8)

    def test_a_held_lock_is_a_problem_and_the_installation_report_survives(self):
        def impatient(name):
            return lock.store_lock(name, timeout=0.1)

        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                root = self.bound(provider)
                self.pull_enablement(root)
                mcp_file, instruction_file = INSTALL_TARGETS[provider]
                args = argparse.Namespace(path=str(root), name="codegraph", requirement="codegraph")
                emitter = mock.Mock()
                before = _snapshot(root)

                with lock.store_lock(plugin_mcp.LOCK_NAME), lock.store_lock(plugin_instructions.LOCK_NAME), \
                        mock.patch.object(plugin_mcp, "store_lock", impatient), \
                        mock.patch.object(plugin_instructions, "store_lock", impatient):
                    result, _ = cli.cmd_plugin_install(args, emitter)

                self.assertEqual([e["status"] for e in result["installation"]["tools"]], ["skipped"])
                [mcp_problem] = result["mcp"]["problems"]
                self.assertEqual((mcp_problem["file"], mcp_problem["provider"]), (mcp_file, provider))
                [problem] = result["instructions"]["problems"]
                self.assertEqual((problem["file"], problem["providers"]), (instruction_file, [provider]))
                for item in (mcp_problem, problem):
                    self.assertIn("run `devteam sync`", item["error"])
                self.assertEqual(emitter.warn.call_count, 2)
                self.assertEqual(_snapshot(root), before)

    def test_the_managed_install_form_follows_a_global_enablement(self):
        # No --requirement, and enablement held in the machine-local global settings.
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                root = self.bound(provider)
                settings = global_plugins.settings_path("context-mode")
                settings.parent.mkdir(parents=True, exist_ok=True)
                settings.write_text('{"schema": 1, "enabled": true, "config": {}}\n')
                mcp_file, instruction_file = INSTALL_TARGETS[provider]

                self.install(root, "context-mode")

                self.assertIn("context-mode-mcp", (root / mcp_file).read_text())
                self.assertIn(plugin_instructions.start_marker("context-mode"),
                              (root / instruction_file).read_text())
                settings.unlink()


if __name__ == "__main__":
    unittest.main()
