// @vitest-environment jsdom
/**
 * The Plugins tab. It is generic: every assertion here is about what a `PluginView` makes
 * the screen do, never about a particular plugin. What it must never do: write config
 * without an explicit Save, save a value that failed validation, run an action that is
 * disabled, or lose typed edits on a tab switch or on the way out.
 */
import './setup.js';
import '@testing-library/jest-dom/vitest';

import { cleanup, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { addListItem } from '../../src/renderer/plugins/ListEditor.js';
import { Projects } from '../../src/renderer/screens/Projects.js';
import { ProjectSettings } from '../../src/renderer/screens/ProjectSettings.js';
import type { PluginConfigChange } from '../../src/shared/api.js';
import { environment, fail, fakeBridge, installBridge, ok, pluginField, pluginList, pluginView, project, runResult } from './support.js';

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

async function openPlugins(overrides: Parameters<typeof fakeBridge>[0] = {}, env = environment()) {
  const bridge = fakeBridge(overrides);
  installBridge(bridge);
  const onBack = vi.fn();
  render(<ProjectSettings project={project()} name="project-1" environment={env} active onBack={onBack} onChanged={vi.fn()} onUnbound={vi.fn()} />);
  const user = userEvent.setup();
  await user.click(await screen.findByRole('tab', { name: /Plugins/ }));
  return { bridge, user, onBack };
}

const card = (title = 'Indexer') => screen.getByRole('region', { name: title });

/** Cards start collapsed; open one the way a person does, through its trigger. */
async function expand(title = 'Indexer') {
  await userEvent.setup().click(screen.getByRole('button', { name: `Show ${title} details` }));
}
const trigger = (title = 'Indexer') => within(card(title)).getByRole('button', { name: new RegExp(`^(Show|Hide) ${title} details$`) });
const body = (title = 'Indexer') => card(title).querySelector<HTMLElement>('[data-slot="collapsible-content"]') as HTMLElement;

describe('the project screen’s tabs', () => {
  it('shows Metrics first and loads plugins only when the tab is opened', async () => {
    const bridge = fakeBridge();
    installBridge(bridge);
    render(<ProjectSettings project={project()} name="project-1" environment={environment()} active onBack={vi.fn()} onChanged={vi.fn()} onUnbound={vi.fn()} />);
    const user = userEvent.setup();

    expect(await screen.findByRole('tab', { name: 'Metrics', selected: true })).toBeInTheDocument();
    expect(bridge.projectPlugins).not.toHaveBeenCalled();

    await user.click(screen.getByRole('tab', { name: /Plugins/ }));
    expect(await screen.findByRole('heading', { name: 'Indexer' })).toBeInTheDocument();
    expect(bridge.projectPlugins).toHaveBeenCalledWith('proj-1');
  });

  it('shows only the active panel: the other is hidden by its inactive state', async () => {
    const { user } = await openPlugins();
    await screen.findByRole('heading', { name: 'Indexer' });
    const panels = () => Array.from(document.querySelectorAll<HTMLElement>('[role="tabpanel"]'));
    const inactive = () => panels().filter((panel) => panel.getAttribute('data-state') === 'inactive');
    expect(panels()).toHaveLength(3);
    expect(inactive()).toHaveLength(2);
    expect(inactive().every((panel) => panel.classList.contains('data-[state=inactive]:hidden'))).toBe(true);
    expect(panels().find((panel) => panel.getAttribute('data-state') === 'active')).toContainElement(screen.getByRole('heading', { name: 'Indexer' }));
    await user.click(screen.getByRole('tab', { name: /Preferences/ }));
    expect(inactive().some((panel) => panel.contains(screen.getByRole('heading', { name: 'Indexer', hidden: true })))).toBe(true);
  });

  it('keeps a preferences problem inside its tab, so plugins stay reachable', async () => {
    const { bridge } = await openPlugins({ projectPreferences: vi.fn(() => Promise.resolve(fail('prefs unavailable'))) });
    expect(await screen.findByRole('heading', { name: 'Indexer' })).toBeInTheDocument();
    expect(bridge.projectPreferences).toHaveBeenCalled();
  });

  it('lists plugins the CLI skipped for an invalid manifest', async () => {
    await openPlugins({
      projectPlugins: vi.fn(() =>
        Promise.resolve(ok(pluginList([pluginView()], [{ name_or_dir: 'broken-plugin', problem: 'manifest.json: missing name' }]))),
      ),
    });
    expect(await screen.findByText(/manifest is invalid and it was skipped/)).toBeInTheDocument();
    expect(screen.getByText('broken-plugin')).toBeInTheDocument();
    expect(screen.getByText(/missing name/)).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Indexer' })).toBeInTheDocument();
  });

  it('shows no skipped-plugin notice when nothing was skipped', async () => {
    await openPlugins();
    await screen.findByRole('heading', { name: 'Indexer' });
    expect(screen.queryByText(/was skipped/)).not.toBeInTheDocument();
  });

  it('names the version and says how to update when it ships no plugins', async () => {
    await openPlugins({ projectPlugins: vi.fn(() => Promise.resolve(ok(pluginList([])))) });
    expect(await screen.findByText(/ships no plugins/)).toHaveTextContent('dev-team-agents 2.48.0, which ships no plugins');
    expect(screen.getByText('devteam update')).toBeInTheDocument();
    expect(screen.queryByText('devteam pin --release')).not.toBeInTheDocument();
  });

  it('points a pinned project at releasing its pin instead of updating', async () => {
    installBridge(fakeBridge({ projectPlugins: vi.fn(() => Promise.resolve(ok(pluginList([])))) }));
    render(<ProjectSettings project={project({ pin: '2.47.0', resolves_to: '2.47.0' })} name="p" environment={environment()} active onBack={vi.fn()} onChanged={vi.fn()} onUnbound={vi.fn()} />);
    await userEvent.setup().click(await screen.findByRole('tab', { name: /Plugins/ }));
    expect(await screen.findByText(/It is pinned to 2\.47\.0/)).toBeInTheDocument();
    expect(screen.getByText('devteam pin --release')).toBeInTheDocument();
    expect(screen.queryByText('devteam update')).not.toBeInTheDocument();
  });

  it('says the version could not be resolved rather than naming none', async () => {
    installBridge(fakeBridge({ projectPlugins: vi.fn(() => Promise.resolve(ok(pluginList([])))) }));
    render(<ProjectSettings project={project({ resolves_to: null })} name="p" environment={environment()} active onBack={vi.fn()} onChanged={vi.fn()} onUnbound={vi.fn()} />);
    await userEvent.setup().click(await screen.findByRole('tab', { name: /Plugins/ }));
    expect(await screen.findByText(/could not be resolved/)).toBeInTheDocument();
  });

  it('reports a failed list as a problem with a retry', async () => {
    await openPlugins({ projectPlugins: vi.fn(() => Promise.resolve(fail('plugin list exploded'))) });
    expect(await screen.findByText('plugin list exploded')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Try again' })).toBeInTheDocument();
  });
});

describe('a plugin card', () => {
  it.each([
    ['Missing requirements', { ready: false, requirements: [{ binary: 'indexer', found: false, install_hint: '/devteam:install indexer' }] }],
    ['Disabled', { enabled: false }],
    ['Needs setup', { enabled: true, configured: false }],
    ['Enabled', { enabled: true, configured: true }],
  ])('leads with the %s standing', async (label, overrides) => {
    await openPlugins({ projectPlugins: vi.fn(() => Promise.resolve(ok(pluginList([pluginView(overrides)])))) });
    await screen.findByRole('heading', { name: 'Indexer' });
    expect(within(card()).getByText(label, { selector: '[data-slot="badge"]' })).toBeInTheDocument();
  });

  it('lists a missing binary with its install hint as code, and will not enable past it', async () => {
    await openPlugins({
      projectPlugins: vi.fn(() =>
        Promise.resolve(ok(pluginList([pluginView({ ready: false, requirements: [{ binary: 'jq', found: false, install_hint: '/devteam:install jq' }] })]))),
      ),
    });
    await screen.findByRole('heading', { name: 'Indexer' });
    await expand();
    const alert = within(card()).getByRole('alert');
    expect(within(alert).getByText('jq')).toBeInTheDocument();
    expect(within(alert).getByText('/devteam:install jq').tagName).toBe('CODE');
    expect(within(card()).getByRole('switch', { name: /Enable/ })).toBeDisabled();
  });

  it('says the switch is committed to the repository and names the settings file', async () => {
    await openPlugins();
    await screen.findByRole('heading', { name: 'Indexer' });
    await expand();
    expect(within(card()).getByText(/committed to the repository and applies to everyone on the project/)).toBeInTheDocument();
    expect(within(card()).getByText('.dev-team-agents/plugin-settings/indexer.json')).toBeInTheDocument();
  });

  it('notes a legacy config', async () => {
    await openPlugins({ projectPlugins: vi.fn(() => Promise.resolve(ok(pluginList([pluginView({ source: 'legacy', enabled: true })])))) });
    await screen.findByRole('heading', { name: 'Indexer' });
    await expand();
    expect(within(card()).getByText('legacy config')).toBeInTheDocument();
    expect(within(card()).getByText(/still reads a legacy config file/)).toBeInTheDocument();
  });

  it('shows the status summary and facts as a definition list', async () => {
    await openPlugins({
      projectPlugins: vi.fn(() =>
        Promise.resolve(ok(pluginList([pluginView({ enabled: true, status: { summary: 'Graph is current', facts: [{ label: 'Nodes', value: '128', tone: null }] } })]))),
      ),
    });
    await screen.findByRole('heading', { name: 'Indexer' });
    await expand();
    expect(within(card()).getByText('Graph is current')).toBeInTheDocument();
    expect(within(card()).getByText('Nodes').tagName).toBe('DT');
    expect(within(card()).getByText('128').tagName).toBe('DD');
  });

  it('renders a toned fact as a badge and an untoned one as plain monospace text', async () => {
    await openPlugins({
      projectPlugins: vi.fn(() =>
        Promise.resolve(
          ok(
            pluginList([
              pluginView({
                enabled: true,
                status: {
                  summary: 'ok',
                  facts: [
                    { label: 'graph.json', value: 'present', tone: 'positive' },
                    { label: 'report', value: 'missing', tone: 'warning' },
                    { label: 'mode', value: 'auto', tone: 'neutral' },
                    { label: 'Last build', value: '2026-09-30 09:41', tone: null },
                  ],
                },
              }),
            ]),
          ),
        ),
      ),
    });
    await screen.findByRole('heading', { name: 'Indexer' });
    await expand();
    const scope = within(card());
    expect(scope.getByText('present')).toHaveAttribute('data-slot', 'badge');
    expect(scope.getByText('present').className).toContain('green');
    expect(scope.getByText('missing')).toHaveAttribute('data-slot', 'badge');
    expect(scope.getByText('missing').className).toContain('amber');
    expect(scope.getByText('auto')).toHaveAttribute('data-slot', 'badge');
    const plain = scope.getByText('2026-09-30 09:41');
    expect(plain).not.toHaveAttribute('data-slot', 'badge');
    expect(plain.tagName).toBe('DD');
    expect(plain.className).toContain('font-mono');
  });

  it('enables through the bridge and says what happened', async () => {
    const { bridge, user } = await openPlugins();
    await screen.findByRole('heading', { name: 'Indexer' });
    await user.click(within(card()).getByRole('switch', { name: /Enable/ }));
    expect(bridge.setPluginEnabled).toHaveBeenCalledWith('proj-1', 'indexer', true);
    expect(await within(card()).findByRole('status')).toHaveTextContent(/is on for this project/);
    expect(trigger()).toHaveAttribute('aria-expanded', 'false');
    await waitFor(() => expect(bridge.projectPlugins).toHaveBeenCalledTimes(2));
  });

  it('withholds the switch, Save and actions when the store is ahead of the app', async () => {
    const withheld = environment({
      withheld: ['plugin enable', 'plugin disable', 'plugin config set', 'plugin config unset', 'plugin run'].map((command) => ({
        command,
        reason: 'the store is ahead of this app',
      })),
    });
    await openPlugins({}, withheld);
    await screen.findByRole('heading', { name: 'Indexer' });
    await expand();
    expect(within(card()).getByRole('switch', { name: /Enable/ })).toBeDisabled();
    expect(within(card()).getByRole('button', { name: 'Detect paths' })).toBeDisabled();
    expect(within(card()).getAllByText(/Withheld: the store is ahead of this app/)).toHaveLength(2);
    expect(within(card()).getByText(/Changing this plugin is unavailable right now: the store is ahead of this app/)).toBeInTheDocument();
  });
});

describe('the config form', () => {
  const rich = pluginView({
    enabled: true,
    config_fields: [
      pluginField(),
      pluginField({ key: 'depth', type: 'integer', label: 'Depth', min: 1, max: 9, required: false, default: 3, placeholder: null }),
      pluginField({ key: 'mode', type: 'enum', label: 'Mode', required: false, default: 'a', options: [{ value: 'a', label: 'Alpha' }, { value: 'b', label: 'Beta' }], placeholder: null }),
      pluginField({ key: 'label', type: 'string', label: 'Label', required: false, default: '', placeholder: 'name' }),
      pluginField({ key: 'auto_refresh', type: 'boolean', label: 'Refresh at session end', required: false, default: false, placeholder: null, help: null }),
    ],
    config: { targetPaths: ['src'], depth: 3, mode: 'a', label: '', auto_refresh: false },
    configured: true,
  });

  it('renders a control per type from the field alone', async () => {
    await openPlugins({ projectPlugins: vi.fn(() => Promise.resolve(ok(pluginList([rich])))) });
    await screen.findByRole('heading', { name: 'Indexer' });
    await expand();
    const scope = within(card());
    expect(scope.getByRole('list', { name: 'Source paths' })).toBeInTheDocument();
    expect(scope.getByRole('textbox', { name: /Depth/ })).toHaveValue('3');
    expect(scope.getByRole('combobox', { name: /Mode/ })).toHaveValue('a');
    expect(scope.getByRole('textbox', { name: /Label/ })).toHaveValue('');
    expect(scope.getByRole('switch', { name: /Refresh at session end/ })).not.toBeChecked();
  });

  it('stages edits, saves them in one batch, and does nothing until then', async () => {
    const { bridge, user } = await openPlugins({ projectPlugins: vi.fn(() => Promise.resolve(ok(pluginList([rich])))) });
    await screen.findByRole('heading', { name: 'Indexer' });
    await expand();
    const scope = within(card());

    await user.type(scope.getByRole('textbox', { name: 'Source paths' }), 'lib{Enter}');
    await user.clear(scope.getByRole('textbox', { name: /Depth/ }));
    await user.type(scope.getByRole('textbox', { name: /Depth/ }), '7');
    await user.selectOptions(scope.getByRole('combobox', { name: /Mode/ }), 'b');
    await user.click(scope.getByRole('switch', { name: /Refresh at session end/ }));
    expect(bridge.updatePluginConfig).not.toHaveBeenCalled();
    expect(scope.getByText('4 unsaved changes', { selector: 'p:not(.sr-only)' })).toBeInTheDocument();

    await user.click(scope.getByRole('button', { name: /Save changes/ }));
    const sent = (bridge.updatePluginConfig as ReturnType<typeof vi.fn>).mock.calls[0] as [string, string, PluginConfigChange[]];
    expect(sent[0]).toBe('proj-1');
    expect(sent[1]).toBe('indexer');
    expect(sent[2]).toEqual([
      { key: 'targetPaths', action: 'set', value: ['src', 'lib'] },
      { key: 'depth', action: 'set', value: 7 },
      { key: 'mode', action: 'set', value: 'b' },
      { key: 'auto_refresh', action: 'set', value: true },
    ]);
    expect(await scope.findByText(/Saved 4 changes/)).toBeInTheDocument();
  });

  it('keeps the saved values on screen when the reload after a save fails', async () => {
    const list = vi
      .fn()
      .mockResolvedValueOnce(ok(pluginList([rich])))
      .mockResolvedValueOnce(fail('reload exploded'));
    const { user } = await openPlugins({ projectPlugins: list });
    await screen.findByRole('heading', { name: 'Indexer' });
    await expand();
    const scope = within(card());
    await user.click(scope.getByRole('switch', { name: /Refresh at session end/ }));
    await user.click(scope.getByRole('button', { name: /Save changes/ }));
    expect(await screen.findByText('reload exploded')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Try again' })).toBeInTheDocument();
    expect(scope.getByRole('switch', { name: /Refresh at session end/ })).toBeChecked();
    expect(await scope.findByText(/could not be read back/)).toBeInTheDocument();
  });

  it('blocks Save while a value is invalid, and says which', async () => {
    const { bridge, user } = await openPlugins({ projectPlugins: vi.fn(() => Promise.resolve(ok(pluginList([rich])))) });
    await screen.findByRole('heading', { name: 'Indexer' });
    await expand();
    const scope = within(card());
    const depth = scope.getByRole('textbox', { name: /Depth/ });
    await user.clear(depth);
    await user.type(depth, '99');
    expect(scope.getByText('Must be at most 9.')).toBeInTheDocument();
    expect(depth).toHaveAttribute('aria-invalid', 'true');
    expect(scope.getByRole('button', { name: /Save changes/ })).toBeDisabled();
    expect(bridge.updatePluginConfig).not.toHaveBeenCalled();
  });

  it('discards staged edits', async () => {
    const { user } = await openPlugins({ projectPlugins: vi.fn(() => Promise.resolve(ok(pluginList([rich])))) });
    await screen.findByRole('heading', { name: 'Indexer' });
    await expand();
    const scope = within(card());
    await user.click(scope.getByRole('switch', { name: /Refresh at session end/ }));
    expect(scope.getByRole('switch', { name: /Refresh at session end/ })).toBeChecked();
    await user.click(scope.getByRole('button', { name: 'Discard' }));
    expect(scope.getByRole('switch', { name: /Refresh at session end/ })).not.toBeChecked();
  });

  it('states a partial save and keeps what did not land', async () => {
    const updatePluginConfig = vi.fn((_id: string, _name: string, changes: readonly PluginConfigChange[]) =>
      Promise.resolve(ok({ applied: changes.slice(0, 1), failed: { change: changes[1] as PluginConfigChange, problem: fail('depth is reserved') } })),
    );
    const { user } = await openPlugins({ projectPlugins: vi.fn(() => Promise.resolve(ok(pluginList([rich])))), updatePluginConfig });
    await screen.findByRole('heading', { name: 'Indexer' });
    await expand();
    const scope = within(card());
    await user.click(scope.getByRole('switch', { name: /Refresh at session end/ }));
    await user.selectOptions(scope.getByRole('combobox', { name: /Mode/ }), 'b');
    await user.click(scope.getByRole('button', { name: /Save changes/ }));
    expect(await scope.findByText(/1 change was saved before one failed/)).toBeInTheDocument();
    expect(scope.getByText('depth is reserved')).toBeInTheDocument();
  });
});

describe('a field with a native picker', () => {
  const pickerView = () =>
    pluginView({ config_fields: [pluginField({ picker: 'directory' })], config: { targetPaths: [] } });
  const open = (pick: ReturnType<typeof vi.fn>) =>
    openPlugins({
      projectPlugins: vi.fn(() => Promise.resolve(ok(pluginList([pickerView()])))),
      pickProjectPath: pick as never,
    });

  it('fills the pending value from Choose…, adds only on Add, and never offers a text input', async () => {
    const pick = vi.fn(() => Promise.resolve({ picked: true as const, path: 'src/app' }));
    const { user, bridge } = await open(pick);
    await screen.findByRole('heading', { name: 'Indexer' });
    await expand();
    const scope = within(card());
    const pending = scope.getByRole('textbox', { name: 'Source paths' });
    expect(pending).toHaveAttribute('readonly');

    await user.click(scope.getByRole('button', { name: /^Choose/ }));
    expect(bridge.pickProjectPath).toHaveBeenCalledWith('proj-1', 'directory');
    expect(pending).toHaveValue('src/app');
    expect(scope.queryByRole('list', { name: 'Source paths' })).not.toBeInTheDocument();

    await user.click(scope.getByRole('button', { name: /^Add/ }));
    expect(within(scope.getByRole('list', { name: 'Source paths' })).getAllByRole('listitem').map((i) => i.textContent)).toEqual(['src/app']);
    expect(pending).toHaveValue('');

    await user.click(scope.getByRole('button', { name: /^Choose/ }));
    await user.click(scope.getByRole('button', { name: /^Add/ }));
    expect(await scope.findByRole('alert')).toHaveTextContent('"src/app" is already in the list.');
  });

  it('rejects adding with nothing chosen', async () => {
    const { user } = await open(vi.fn());
    await screen.findByRole('heading', { name: 'Indexer' });
    await expand();
    const scope = within(card());
    await user.click(scope.getByRole('button', { name: /^Add/ }));
    expect(await scope.findByRole('alert')).toBeInTheDocument();
    expect(scope.queryByRole('list', { name: 'Source paths' })).not.toBeInTheDocument();
  });

  it('shows the refusal from main inline and leaves the pending value alone', async () => {
    const pick = vi.fn(() => Promise.resolve({ picked: false as const, refused: 'That location is outside the project. Choose something inside it.' }));
    const { user } = await open(pick);
    await screen.findByRole('heading', { name: 'Indexer' });
    await expand();
    const scope = within(card());
    await user.click(scope.getByRole('button', { name: /^Choose/ }));
    expect(await scope.findByRole('alert')).toHaveTextContent('outside the project');
    expect(scope.getByRole('textbox', { name: 'Source paths' })).toHaveValue('');
  });

  it('fills a single string field directly', async () => {
    const pick = vi.fn(() => Promise.resolve({ picked: true as const, path: 'graph/manifest.json' }));
    const { user, bridge } = await openPlugins({
      projectPlugins: vi.fn(() =>
        Promise.resolve(
          ok(pluginList([pluginView({ config_fields: [pluginField({ key: 'manifest', type: 'string', label: 'Manifest', picker: 'file', required: false, default: '' })], config: { manifest: '' } })])),
        ),
      ),
      pickProjectPath: pick,
    });
    await screen.findByRole('heading', { name: 'Indexer' });
    await expand();
    const scope = within(card());
    await user.click(scope.getByRole('button', { name: /^Choose/ }));
    expect(bridge.pickProjectPath).toHaveBeenCalledWith('proj-1', 'file');
    expect(scope.getByRole('textbox', { name: 'Manifest' })).toHaveValue('graph/manifest.json');
  });

  it('keeps a text input for a field without a picker', async () => {
    const { bridge } = await openPlugins();
    await screen.findByRole('heading', { name: 'Indexer' });
    await expand();
    const input = within(card()).getByRole('textbox', { name: 'Source paths' });
    expect(input).not.toHaveAttribute('readonly');
    expect(within(card()).queryByRole('button', { name: /^Choose/ })).not.toBeInTheDocument();
    expect(bridge.pickProjectPath).not.toHaveBeenCalled();
  });
});

describe('the string list editor', () => {
  it('adds on Enter and on the button, trims, and removes by name', async () => {
    const { user } = await openPlugins();
    await screen.findByRole('heading', { name: 'Indexer' });
    await expand();
    const scope = within(card());
    const input = scope.getByRole('textbox', { name: 'Source paths' });

    await user.type(input, '  src  {Enter}');
    await user.type(input, 'lib');
    await user.click(scope.getByRole('button', { name: /^Add/ }));
    const list = scope.getByRole('list', { name: 'Source paths' });
    expect(within(list).getAllByRole('listitem').map((item) => item.textContent)).toEqual(['src', 'lib']);

    await user.click(scope.getByRole('button', { name: 'Remove src from Source paths' }));
    expect(within(scope.getByRole('list', { name: 'Source paths' })).getAllByRole('listitem')).toHaveLength(1);
  });

  it('rejects a duplicate and an empty entry with a message', async () => {
    const { user } = await openPlugins();
    await screen.findByRole('heading', { name: 'Indexer' });
    await expand();
    const scope = within(card());
    const input = scope.getByRole('textbox', { name: 'Source paths' });

    await user.type(input, 'src{Enter}');
    await user.type(input, 'src{Enter}');
    expect(await scope.findByRole('alert')).toHaveTextContent('"src" is already in the list.');
    expect(within(scope.getByRole('list', { name: 'Source paths' })).getAllByRole('listitem')).toHaveLength(1);

    await user.clear(input);
    await user.type(input, '   {Enter}');
    expect(scope.getByRole('alert')).toHaveTextContent('Enter a value first.');
  });

  it('applies the same rules as a plain function', () => {
    expect(addListItem(['a'], ' b ')).toEqual({ ok: true, list: ['a', 'b'] });
    expect(addListItem(['a'], 'a')).toEqual({ ok: false, error: '"a" is already in the list.' });
    expect(addListItem([], '')).toMatchObject({ ok: false });
    expect(addListItem([], 'x\u0007')).toMatchObject({ ok: false });
  });
});

describe('actions', () => {
  it('disables an enabled-only action while the plugin is off, and says why', async () => {
    await openPlugins();
    await screen.findByRole('heading', { name: 'Indexer' });
    await expand();
    expect(within(card()).getByRole('button', { name: 'Rebuild graph' })).toBeDisabled();
    expect(within(card()).getByText('Enable this plugin to run this action.')).toBeInTheDocument();
    expect(within(card()).getByRole('button', { name: 'Detect paths' })).toBeEnabled();
  });

  it('disables every action while a requirement is missing', async () => {
    await openPlugins({
      projectPlugins: vi.fn(() =>
        Promise.resolve(ok(pluginList([pluginView({ ready: false, enabled: true, requirements: [{ binary: 'x', found: false, install_hint: null }] })]))),
      ),
    });
    await screen.findByRole('heading', { name: 'Indexer' });
    await expand();
    expect(within(card()).getByRole('button', { name: 'Detect paths' })).toBeDisabled();
    expect(within(card()).getByRole('button', { name: 'Rebuild graph' })).toBeDisabled();
  });

  it('fills the draft from a config action without saving, then saves on request', async () => {
    const runPluginAction = vi.fn(() => Promise.resolve(ok(runResult({ output: { targetPaths: ['src', 'app'], auto_refresh: true, rogue: 1 } }))));
    const { bridge, user } = await openPlugins({ runPluginAction });
    await screen.findByRole('heading', { name: 'Indexer' });
    await expand();
    const scope = within(card());

    await user.click(scope.getByRole('button', { name: 'Detect paths' }));
    expect(runPluginAction).toHaveBeenCalledWith('proj-1', 'indexer', 'detect');
    expect(await scope.findByText(/Proposed values filled in — review and save/)).toBeInTheDocument();
    expect(scope.getByText(/Ignored 1 value/)).toBeInTheDocument();
    expect(within(scope.getByRole('list', { name: 'Source paths' })).getAllByRole('listitem').map((item) => item.textContent)).toEqual(['src', 'app']);
    expect(scope.getByRole('switch', { name: /Refresh at session end/ })).toBeChecked();
    expect(bridge.updatePluginConfig).not.toHaveBeenCalled();

    await user.click(scope.getByRole('button', { name: /Save changes/ }));
    const changes = (bridge.updatePluginConfig as ReturnType<typeof vi.fn>).mock.calls[0]?.[2] as PluginConfigChange[];
    expect(changes).toEqual([
      { key: 'targetPaths', action: 'set', value: ['src', 'app'] },
      { key: 'auto_refresh', action: 'set', value: true },
    ]);
  });

  it('says so when a proposal changes nothing, and when the script fails', async () => {
    const runPluginAction = vi
      .fn()
      .mockResolvedValueOnce(ok(runResult({ output: { auto_refresh: false } })))
      .mockResolvedValueOnce(ok(runResult({ ok: false, exit_code: 3, log_tail: 'no manifest found' })));
    const { user } = await openPlugins({ runPluginAction });
    await screen.findByRole('heading', { name: 'Indexer' });
    await expand();
    const scope = within(card());
    await user.click(scope.getByRole('button', { name: 'Detect paths' }));
    expect(await scope.findByText(/matches the current settings/)).toBeInTheDocument();
    await user.click(scope.getByRole('button', { name: 'Detect paths' }));
    expect(await scope.findByText('Failed (exit 3)')).toBeInTheDocument();
    expect(scope.getByText('no manifest found')).toBeInTheDocument();
  });

  it('says a detect that found nothing found nothing, not that it matches', async () => {
    const runPluginAction = vi.fn(() => Promise.resolve(ok(runResult({ output: { targetPaths: [] } }))));
    const { user } = await openPlugins({ runPluginAction });
    await screen.findByRole('heading', { name: 'Indexer' });
    await expand();
    await user.click(within(card()).getByRole('button', { name: 'Detect paths' }));
    expect(await within(card()).findByText(/found nothing to propose/)).toBeInTheDocument();
    expect(within(card()).queryByText(/matches the current settings/)).not.toBeInTheDocument();
  });

  it('warns before leaving while an action is still running', async () => {
    let finish: (value: unknown) => void = () => {};
    const runPluginAction = vi.fn(() => new Promise((resolve) => (finish = resolve)));
    const { user, onBack } = await openPlugins({ runPluginAction: runPluginAction as never });
    await screen.findByRole('heading', { name: 'Indexer' });
    await expand();
    await user.click(within(card()).getByRole('button', { name: 'Detect paths' }));
    await user.click(screen.getByRole('button', { name: 'Back to Projects' }));
    const dialog = await screen.findByRole('dialog');
    expect(within(dialog).getByText(/still running/)).toBeInTheDocument();
    expect(onBack).not.toHaveBeenCalled();
    await user.click(within(dialog).getByRole('button', { name: 'Leave' }));
    expect(onBack).toHaveBeenCalled();
    finish(ok(runResult()));
  });

  it('keeps the settings open across a tab switch while an action is running', async () => {
    let finish: (value: unknown) => void = () => {};
    const runPluginAction = vi.fn(() => new Promise((resolve) => (finish = resolve)));
    installBridge(
      fakeBridge({
        runPluginAction: runPluginAction as never,
        listProjects: vi.fn(() => Promise.resolve(ok({ current: '2.48.0', projects: [project()] }))),
      }),
    );
    const user = userEvent.setup();
    const env = environment();
    const view = render(<Projects environment={env} active />);
    await user.click(await screen.findByRole('button', { name: 'project-1 — open settings' }));
    await user.click(await screen.findByRole('tab', { name: /Plugins/ }));
    await screen.findByRole('heading', { name: 'Indexer' });
    await expand();
    await user.click(within(card()).getByRole('button', { name: 'Detect paths' }));

    view.rerender(<Projects environment={env} active={false} />);
    view.rerender(<Projects environment={env} active />);
    expect(screen.getByRole('heading', { name: /project-1 · Settings/ })).toBeInTheDocument();
    finish(ok(runResult()));
  });

  // Leaving by any route must pass the same guard. Switching the app's top-level tab keeps
  // this screen mounted (`forceMount` in App.tsx), so a running action and its result
  // survive it; closing the window hides it (background mode). The one other route is a
  // notification asking for a different project, which `Projects` defers until Back.
  it('does not let a notification for another project bypass the running-action warning', async () => {
    let finish: (value: unknown) => void = () => {};
    const runPluginAction = vi.fn(() => new Promise((resolve) => (finish = resolve)));
    installBridge(
      fakeBridge({
        runPluginAction: runPluginAction as never,
        listProjects: vi.fn(() =>
          Promise.resolve(ok({ current: '2.48.0', projects: [project(), project({ project_id: 'proj-2', path: '/work/project-2' })] })),
        ),
      }),
    );
    const user = userEvent.setup();
    const env = environment();
    const view = render(<Projects environment={env} openRequest={null} />);
    await user.click(await screen.findByRole('button', { name: 'project-1 — open settings' }));
    await user.click(await screen.findByRole('tab', { name: /Plugins/ }));
    await screen.findByRole('heading', { name: 'Indexer' });
    await expand();
    await user.click(within(card()).getByRole('button', { name: 'Detect paths' }));

    view.rerender(<Projects environment={env} openRequest={{ projectId: 'proj-2', nonce: 1 }} />);
    expect(await screen.findByText(/A notification asked to open/)).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: /project-1 · Settings/ })).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Back to Projects' }));
    expect(within(await screen.findByRole('dialog')).getByText(/still running/)).toBeInTheDocument();
    // The open modal hides the whole screen from assistive tech, so the heading's own name is empty to
    // a role query; its text is what proves the screen is still the same project's.
    expect(document.getElementById('settings-heading')).toHaveTextContent(/project-1 · Settings/);
    finish(ok(runResult()));
  });

  it('shows a log action’s outcome with its duration and a collapsible tail, then re-reads the card', async () => {
    const runPluginAction = vi.fn(() => Promise.resolve(ok(runResult({ action: 'rebuild', duration_ms: 2500, log_tail: 'built 12 nodes' }))));
    const { bridge, user } = await openPlugins({
      runPluginAction,
      projectPlugins: vi.fn(() => Promise.resolve(ok(pluginList([pluginView({ enabled: true, configured: true })])))),
    });
    await screen.findByRole('heading', { name: 'Indexer' });
    await expand();
    const scope = within(card());
    await user.click(scope.getByRole('button', { name: 'Rebuild graph' }));
    expect(await scope.findByText('Succeeded')).toBeInTheDocument();
    expect(scope.getByText('2.5 s')).toBeInTheDocument();
    expect(scope.getByText('built 12 nodes').tagName).toBe('PRE');
    expect(scope.getByText('Output').tagName).toBe('SUMMARY');
    await waitFor(() => expect(bridge.projectPlugins).toHaveBeenCalledTimes(2));
  });

  it('shows a json action’s answer as text', async () => {
    const view = pluginView({
      enabled: true,
      actions: [{ id: 'probe', label: 'Probe', help: null, output: 'json', requires_enabled: false, writes: false, timeout_seconds: null }],
    });
    const runPluginAction = vi.fn(() => Promise.resolve(ok(runResult({ action: 'probe', output: { nodes: 3 } }))));
    const { user } = await openPlugins({ runPluginAction, projectPlugins: vi.fn(() => Promise.resolve(ok(pluginList([view])))) });
    await screen.findByRole('heading', { name: 'Indexer' });
    await expand();
    await user.click(within(card()).getByRole('button', { name: 'Probe' }));
    expect(await within(card()).findByText(/"nodes": 3/)).toBeInTheDocument();
  });

  it('reports a refusal from the main process as a problem', async () => {
    const runPluginAction = vi.fn(() => Promise.resolve(fail('indexer declares no action detect', { kind: 'refused' })));
    const { user } = await openPlugins({ runPluginAction });
    await screen.findByRole('heading', { name: 'Indexer' });
    await expand();
    await user.click(within(card()).getByRole('button', { name: 'Detect paths' }));
    expect(await within(card()).findByText('indexer declares no action detect')).toBeInTheDocument();
  });
});

describe('collapsing a card', () => {
  const rich = pluginView({ enabled: true, configured: true });
  const withRich = () => ({ projectPlugins: vi.fn(() => Promise.resolve(ok(pluginList([rich])))) });

  it('starts collapsed, expands on click and collapses again, keeping the content mounted', async () => {
    const { user } = await openPlugins();
    await screen.findByRole('heading', { name: 'Indexer' });
    expect(trigger()).toHaveAttribute('aria-expanded', 'false');
    expect(trigger()).toHaveAccessibleName('Show Indexer details');
    expect(body()).toHaveAttribute('data-state', 'closed');
    expect(body()).toHaveAttribute('hidden');
    expect(body()).toHaveClass('data-[state=closed]:hidden');
    expect(within(body()).getByRole('textbox', { name: 'Source paths', hidden: true })).toBeInTheDocument();

    await user.click(trigger());
    expect(trigger()).toHaveAttribute('aria-expanded', 'true');
    expect(trigger()).toHaveAccessibleName('Hide Indexer details');
    expect(trigger()).toHaveAttribute('aria-controls', body().id);
    expect(body()).toHaveAttribute('data-state', 'open');
    expect(body()).not.toHaveAttribute('hidden');

    await user.click(trigger());
    expect(trigger()).toHaveAttribute('aria-expanded', 'false');
    expect(body()).toHaveAttribute('data-state', 'closed');
    expect(trigger()).toHaveFocus();
  });

  it('keeps the header, standing and switch visible while collapsed, and the switch does not expand the card', async () => {
    const { bridge, user } = await openPlugins();
    await screen.findByRole('heading', { name: 'Indexer' });
    expect(body()).not.toContainElement(screen.getByRole('heading', { name: 'Indexer' }));
    expect(body()).not.toContainElement(within(card()).getByRole('switch', { name: /Enable/ }));
    await user.click(within(card()).getByRole('switch', { name: /Enable/ }));
    expect(bridge.setPluginEnabled).toHaveBeenCalledWith('proj-1', 'indexer', true);
    expect(trigger()).toHaveAttribute('aria-expanded', 'false');
    expect(body()).toHaveAttribute('data-state', 'closed');
  });

  it('is forced open by a draft, cannot collapse until it is discarded, and keeps the draft', async () => {
    const { user } = await openPlugins(withRich());
    await screen.findByRole('heading', { name: 'Indexer' });
    await expand();
    await user.type(within(card()).getByRole('textbox', { name: 'Source paths' }), 'lib');
    await user.click(within(card()).getByRole('switch', { name: /Refresh at session end/ }));
    await waitFor(() => expect(trigger()).toBeDisabled());
    expect(trigger()).toHaveAttribute('title', 'Save or discard changes first');
    expect(body()).toHaveAttribute('data-state', 'open');
    expect(within(card()).getByRole('textbox', { name: 'Source paths' })).toHaveValue('lib');

    await user.click(within(card()).getByRole('button', { name: 'Discard' }));
    await waitFor(() => expect(trigger()).toBeEnabled());
    expect(body()).toHaveAttribute('data-state', 'open');
    await user.click(trigger());
    expect(body()).toHaveAttribute('data-state', 'closed');
  });

  it('keeps the form mounted, and its typed text, across collapsing and expanding', async () => {
    const { user } = await openPlugins(withRich());
    await screen.findByRole('heading', { name: 'Indexer' });
    await expand();
    const input = within(card()).getByRole('textbox', { name: 'Source paths' });
    await user.type(input, 'draft-in-input');
    await user.clear(input);
    await user.type(input, 'kept');
    expect(trigger()).toBeEnabled();
    await user.click(trigger());
    await user.click(trigger());
    expect(within(card()).getByRole('textbox', { name: 'Source paths' })).toBe(input);
    expect(input).toHaveValue('kept');
  });

  it('stays open while an action runs, and cannot be collapsed', async () => {
    let finish: (value: unknown) => void = () => {};
    const runPluginAction = vi.fn(() => new Promise((resolve) => (finish = resolve)));
    const { user } = await openPlugins({ runPluginAction: runPluginAction as never });
    await screen.findByRole('heading', { name: 'Indexer' });
    await expand();
    await user.click(within(card()).getByRole('button', { name: 'Detect paths' }));
    await waitFor(() => expect(trigger()).toBeDisabled());
    expect(trigger()).toHaveAttribute('title', 'An action is running');
    expect(body()).toHaveAttribute('data-state', 'open');
    finish(ok(runResult()));
    await waitFor(() => expect(trigger()).toBeEnabled());
  });

  it('remembers which cards are open across a reload of the list after a save', async () => {
    const { bridge, user } = await openPlugins(withRich());
    await screen.findByRole('heading', { name: 'Indexer' });
    await expand();
    await user.click(within(card()).getByRole('switch', { name: /Refresh at session end/ }));
    await user.click(within(card()).getByRole('button', { name: /Save changes/ }));
    await waitFor(() => expect(bridge.projectPlugins).toHaveBeenCalledTimes(2));
    expect(await within(card()).findByText(/Saved 1 change/)).toBeInTheDocument();
    await waitFor(() => expect(trigger()).toBeEnabled());
    expect(trigger()).toHaveAttribute('aria-expanded', 'true');
    expect(body()).toHaveAttribute('data-state', 'open');
  });

  it('signals a plugin that needs attention in the header while collapsed', async () => {
    await openPlugins({
      projectPlugins: vi.fn(() =>
        Promise.resolve(ok(pluginList([pluginView({ ready: false, requirements: [{ binary: 'indexer', found: false, install_hint: null }] })]))),
      ),
    });
    await screen.findByRole('heading', { name: 'Indexer' });
    const badge = within(card()).getByText('Missing requirements', { selector: '[data-slot="badge"]' });
    expect(body()).not.toContainElement(badge);
  });
});

describe('leaving with unsaved plugin edits', () => {
  it('asks first, counts the plugin edits, and keeps them across a tab switch', async () => {
    const { user, onBack } = await openPlugins();
    await screen.findByRole('heading', { name: 'Indexer' });
    await expand();
    await user.click(within(card()).getByRole('switch', { name: /Refresh at session end/ }));

    await user.click(screen.getByRole('tab', { name: /Preferences/ }));
    await user.click(screen.getByRole('tab', { name: /Plugins/ }));
    expect(within(card()).getByRole('switch', { name: /Refresh at session end/ })).toBeChecked();

    await user.click(screen.getByRole('button', { name: 'Back to Projects' }));
    const dialog = await screen.findByRole('dialog');
    expect(within(dialog).getByText(/1 change to project-1 will be lost/)).toBeInTheDocument();
    expect(onBack).not.toHaveBeenCalled();
    await user.click(within(dialog).getByRole('button', { name: 'Discard and leave' }));
    expect(onBack).toHaveBeenCalled();
  });

  it('leaves at once when nothing is staged', async () => {
    const { user, onBack } = await openPlugins();
    await screen.findByRole('heading', { name: 'Indexer' });
    await user.click(screen.getByRole('button', { name: 'Back to Projects' }));
    expect(onBack).toHaveBeenCalled();
  });
});
