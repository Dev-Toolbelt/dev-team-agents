"""Global activation is explicit, machine-local, and shared by all provider writers."""
import json
import os
import subprocess
from unittest import mock

from devteam_support import REPO_ROOT, StoreTestCase, requires_bash
from devteam import bind, global_plugins, plugin_mcp, plugin_instructions, plugins, providers
from test_plugin_mcp import MCP, READERS


class GlobalPluginsTest(StoreTestCase):
    def setUp(self):
        super().setUp()
        directory = self.source / 'plugins' / 'sample'
        directory.mkdir(parents=True)
        manifest = {'schema': 1, 'scope': 'global', 'name': 'sample', 'title': 'Sample',
                    'description': 'Global fixture', 'mcp': MCP, 'instructions': 'instructions.md',
                    'config': [{'key': 'flag', 'type': 'boolean', 'label': 'Flag', 'help': 'Sample flag', 'default': False}]}
        (directory / 'plugin.json').write_text(json.dumps(manifest))
        (directory / 'instructions.md').write_text('Use the sample tool for this project.')
        self.install_version('3.0.0', activate=True)
        self.ctx = global_plugins.Context()
        self.assertEqual(self.ctx.invalid, [])
        self.plugin = self.ctx.plugin('sample')
        self.root = self.new_project()

    def test_list_without_project_does_not_create_global_settings(self):
        code, out, _ = self.run_cli('plugin', 'global', 'list', '--json')
        self.assertEqual(code, 0, out)
        self.assertEqual(json.loads(out)['plugins'][0]['scope'], 'global')
        self.assertFalse(global_plugins.settings_path('sample').exists())

    def test_global_view_carries_managed_tool_for_a_uniquely_owned_requirement(self):
        manifest_path = self.source / 'plugins' / 'sample' / 'plugin.json'
        manifest = json.loads(manifest_path.read_text())
        manifest['requires'] = [{'binary': 'no-such-binary-xyz', 'install_hint': 'install it'}]
        manifest_path.write_text(json.dumps(manifest))
        self.install_version('3.0.1', activate=True)
        ctx = global_plugins.Context()
        pin = {'name': 'sample-tool', 'binary': 'no-such-binary-xyz'}
        with mock.patch.object(plugins.tools, 'load_pins', return_value=[pin]):
            view = global_plugins.build_view(ctx, ctx.plugin('sample'))
        self.assertEqual(view['requirements'], [{
            'binary': 'no-such-binary-xyz', 'found': False,
            'install_hint': 'install it', 'managed_tool': 'sample-tool',
        }])

    def test_explicit_disable_overrides_legacy_without_deleting_it(self):
        plugins.write_settings(self.root, self.plugin, True, {'flag': True})
        self.assertTrue(plugins.effective_settings(self.root, self.plugin)['enabled'])
        result = global_plugins.disable(self.ctx, 'sample')
        self.assertTrue(result['changed'])
        self.assertFalse(plugins.effective_settings(self.root, self.plugin)['enabled'])
        self.assertTrue(plugins.read_settings(self.root, 'sample')['enabled'])
        self.assertFalse(global_plugins.disable(self.ctx, 'sample')['changed'])

    def test_global_choice_reconciles_again_on_retry(self):
        with mock.patch.object(global_plugins, 'reconcile_bound', return_value={'applied': [], 'unsupported': [], 'failed': []}) as reconcile:
            global_plugins.enable(self.ctx, 'sample')
            global_plugins.enable(self.ctx, 'sample')
            self.assertEqual(reconcile.call_count, 2)

    def test_global_and_project_catalogs_are_separate(self):
        self.assertEqual(plugins.list_views(plugins.Context(self.root, None)), [])
        self.assertEqual([view['name'] for view in global_plugins.list_views(self.ctx)], ['sample'])

    def test_global_settings_reach_every_provider_and_disable_removes_managed_entries(self):
        plugins.write_settings(self.root, self.plugin, True, {})
        global_plugins.enable(self.ctx, 'sample')
        for provider in providers.ALL_PROVIDERS:
            with self.subTest(provider=provider):
                report = plugin_mcp.reconcile(self.root, [provider], {'sample': self.plugin})
                self.assertEqual(report['problems'], [])
                self.assertTrue(READERS[provider](self.root))
        self.assertEqual(plugin_instructions.enabled_names(self.root, {'sample': self.plugin}), {'sample'})
        global_plugins.disable(self.ctx, 'sample')
        for provider in providers.ALL_PROVIDERS:
            plugin_mcp.reconcile(self.root, [provider], {'sample': self.plugin})
            self.assertFalse(READERS[provider](self.root))
        self.assertEqual(plugin_instructions.enabled_names(self.root, {'sample': self.plugin}), set())

    def test_future_bind_inherits_enabled_global_mcp(self):
        global_plugins.enable(self.ctx, 'sample')
        result = bind.bind(self.root, provider_names=['claude'])
        self.assertEqual(result['plugin_mcp']['problems'], [])
        self.assertTrue(READERS['claude'](self.root))
        self.assertEqual(global_plugins.reconcile_bound()['failed'], [])

    def test_config_write_reconciles_and_preserves_other_keys(self):
        global_plugins.enable(self.ctx, 'sample')
        result = global_plugins.config_set(self.ctx, 'sample', 'flag', 'true')
        self.assertIn('reconciliation', result)
        self.assertTrue(global_plugins.read_settings('sample')['config']['flag'])

    @requires_bash()
    def test_shell_dispatch_selects_global_false_true_and_deduplicates(self):
        state = self.tmp / 'data' / 'machines' / 'fixture' / 'projects' / 'one'
        state.mkdir(parents=True)
        global_dir = state.parent.parent / 'global-plugin-settings'
        global_dir.mkdir()
        project_dir = self.root / '.dev-team-agents' / 'plugin-settings'
        project_dir.mkdir(parents=True, exist_ok=True)
        (project_dir.parent / 'state-dir').write_text(str(state) + '\n')
        script = 'source "$1"; devteam_plugin_collect_settings "$2" "$3"; for item in "${ENABLED[@]}"; do printf "%s\\n" "$item"; done'
        helper = REPO_ROOT / 'scripts/hooks/lib/plugins.sh'
        manifest_path = self.ctx.version_dir / 'plugins/sample/plugin.json'
        old_manifest = json.loads(manifest_path.read_text())
        for legacy in (False, True):
            old_manifest.pop('scope', None)
            if not legacy:
                old_manifest['scope'] = 'global'
            manifest_path.write_text(json.dumps(old_manifest))
            for local, overall, expected in [(True, False, []), (False, True, [str(global_dir / 'sample.json')]), (True, True, [str(global_dir / 'sample.json')])]:
                with self.subTest(local=local, overall=overall):
                    (project_dir / 'sample.json').write_text(json.dumps({'enabled': local}))
                    (global_dir / 'sample.json').write_text(json.dumps({'enabled': overall}))
                    env = dict(os.environ)
                    env.pop('DEVTEAM_STATE_DIR', None)
                    result = subprocess.run(['bash', '-c', script, 'test', str(helper), str(self.root), str(self.ctx.version_dir / 'plugins')], text=True, capture_output=True, env=env)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(result.stdout.splitlines(), expected)
