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

import { LanguageProvider } from '../../src/renderer/i18n/LanguageProvider.js';
import { addListItem } from '../../src/renderer/plugins/ListEditor.js';
import { Projects } from '../../src/renderer/screens/Projects.js';
import { ProjectPlugins } from '../../src/renderer/screens/ProjectPlugins.js';
import { ProjectSettings } from '../../src/renderer/screens/ProjectSettings.js';
import type { AppLanguageState, OperationResult, PluginConfigChange, PluginInstallReport, ToolsReport } from '../../src/shared/api.js';
import { createTranslator } from '../../src/shared/i18n/index.js';
import { deferred, environment, fail, fakeBridge, installBridge, ok, pluginField, pluginList, pluginView, project, runResult } from './support.js';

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

const card = (title = 'Indexer') => screen.queryByRole('dialog') ?? screen.getByRole('button', { name: `View details for ${title}` });

/** Some status line in the card says `text`; an install shows its tool result next to the verification line. */
const hasStatus = (text: string) => waitFor(() => expect(within(card()).getAllByRole('status').some((node) => node.textContent?.includes(text))).toBe(true));

/** Some alert in the card says `text`; a failed install reports its reason this way. */
const hasAlert = (text: string) => waitFor(() => expect(within(card()).getAllByRole('alert').some((node) => node.textContent?.includes(text))).toBe(true));

/** Cards start collapsed; open one the way a person does, through its trigger. */
async function expand(title = 'Indexer') {
  await userEvent.setup().click(screen.getByRole('button', { name: `View details for ${title}` }));
  await screen.findByRole('dialog');
}
const trigger = (title = 'Indexer') => screen.getByRole('button', { name: `View details for ${title}` });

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
    await expand();
    await user.click(within(card()).getByRole('switch', { name: /Enable/ }));
    expect(bridge.setPluginEnabled).toHaveBeenCalledWith('proj-1', 'indexer', true);
    expect(await within(card()).findByRole('status')).toHaveTextContent(/is on for this project/);
    expect(screen.getByRole('dialog')).toBeInTheDocument();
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

describe('the plugin catalog', () => {
  const installable = pluginView({
    ready: false,
    requirements: [{ binary: 'indexer', found: false, install_hint: null }],
    install: { tool: 'indexer', label: 'Install Indexer', help: 'Install the indexer tool for this project.' },
  });
  const requirementInstallable = pluginView({
    ready: false,
    requirements: [{ binary: 'codegraph', found: false, install_hint: 'devteam tools install codegraph', managed_tool: 'codegraph' }],
    install: null,
  });
  const requirementInstalled = pluginView({
    ready: true,
    requirements: [{ binary: 'codegraph', found: true, install_hint: 'devteam tools install codegraph', managed_tool: 'codegraph' }],
    install: null,
  });
  const installation = (status: ToolsReport['tools'][number]['status'], reason: string | null = null): ToolsReport => ({
    bin_dir: '/tools/bin',
    platform: 'windows-x64',
    skipped_all: null,
    on_path: true,
    tools: [{ name: 'codegraph', version: '1.0.0', purpose: 'Code graph', status, method: 'download', path: null, reason }],
  });
  const pluginInstallation = (status: ToolsReport['tools'][number]['status'], reason: string | null = null): ToolsReport => ({
    ...installation(status, reason),
    tools: [{ name: 'indexer', version: '1.0.0', purpose: 'Indexer', status, method: 'download', path: null, reason }],
  });

  it('groups cards by manifest category and opens generic plugin details', async () => {
    const codegraph = pluginView({
      name: 'codegraph',
      title: 'CodeGraph',
      category: { id: 'code-intelligence', label: 'Code intelligence' },
    });
    const indexer = pluginView({ category: { id: 'token-efficiency', label: 'Token efficiency' } });
    const { user } = await openPlugins({ projectPlugins: vi.fn(() => Promise.resolve(ok(pluginList([codegraph, indexer])))) });

    expect(await screen.findByRole('heading', { name: 'Code intelligence' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Token efficiency' })).toBeInTheDocument();
    await user.click(trigger('CodeGraph'));
    expect(await screen.findByRole('dialog')).toHaveAttribute('data-plugin', 'codegraph');
    expect(within(screen.getByRole('dialog')).getByRole('heading', { name: 'CodeGraph' })).toBeInTheDocument();
  });

  it('installs a managed missing requirement, refreshes the catalog, and keeps details open', async () => {
    const installPlugin = vi.fn(() => Promise.resolve(ok({ plugin: installable, installation: pluginInstallation('installed') })));
    const ready = pluginView({ ...installable, ready: true, requirements: [{ binary: 'indexer', found: true, install_hint: null }] });
    const { bridge, user } = await openPlugins({
      projectPlugins: vi.fn()
        .mockResolvedValueOnce(ok(pluginList([installable])))
        .mockResolvedValueOnce(ok(pluginList([ready]))),
      installPlugin,
    });
    await screen.findByRole('heading', { name: 'Indexer' });
    await expand();
    await user.click(within(card()).getByRole('button', { name: 'Install Indexer' }));
    expect(installPlugin).toHaveBeenCalledWith('proj-1', 'indexer');
    await waitFor(() => expect(bridge.projectPlugins).toHaveBeenCalledTimes(2));
    expect(screen.getByRole('dialog')).toBeInTheDocument();
    expect(within(card()).getByRole('status')).toHaveTextContent('Installation verified.');
  });

  it('keeps visible progress and prevents a second install while the installer runs', async () => {
    const pending = deferred<OperationResult<PluginInstallReport>>();
    const installPlugin = vi.fn(() => pending.promise);
    const ready = pluginView({ ...installable, ready: true, requirements: [{ binary: 'indexer', found: true, install_hint: null }] });
    const { user } = await openPlugins({
      projectPlugins: vi.fn()
        .mockResolvedValueOnce(ok(pluginList([installable])))
        .mockResolvedValueOnce(ok(pluginList([ready]))),
      installPlugin,
    });
    await screen.findByRole('heading', { name: 'Indexer' });
    await expand();
    await user.click(within(card()).getByRole('button', { name: 'Install Indexer' }));
    await waitFor(() => expect(within(card()).getAllByRole('status').some((status) => status.textContent === 'Installing…')).toBe(true));
    expect(within(card()).getByRole('button', { name: 'Installing…' })).toBeDisabled();
    await user.click(within(card()).getByRole('button', { name: 'Installing…' }));
    expect(installPlugin).toHaveBeenCalledTimes(1);
    pending.resolve(ok({ plugin: installable, installation: pluginInstallation('installed') }));
    await waitFor(() => expect(within(card()).getAllByRole('status').some((status) => status.textContent === 'Installation verified.')).toBe(true));
  });

  it('offers a generic install action for a missing pinned requirement and refreshes the catalog', async () => {
    const installPlugin = vi.fn(() => Promise.resolve(ok({ plugin: requirementInstalled, installation: installation('installed') })));
    const projectPlugins = vi.fn()
      .mockResolvedValueOnce(ok(pluginList([requirementInstallable])))
      .mockResolvedValue(ok(pluginList([requirementInstalled])));
    const { bridge, user } = await openPlugins({ projectPlugins, installPlugin });
    await screen.findByRole('heading', { name: 'Indexer' });
    expect(trigger()).toHaveTextContent('Install');
    await expand();
    await user.click(within(card()).getByRole('button', { name: 'Install codegraph' }));
    expect(installPlugin).toHaveBeenCalledWith('proj-1', 'indexer', 'codegraph');
    await hasStatus('codegraph is ready.');
    await waitFor(() => expect(bridge.projectPlugins).toHaveBeenCalledTimes(2));
    expect(within(card()).queryByRole('button', { name: 'Install codegraph' })).not.toBeInTheDocument();
  });

  const PATH_HINT = 'Add the bin folder to your PATH to use this tool.';
  const offPath = (report: ToolsReport): ToolsReport => ({ ...report, on_path: false });

  /** Installs the missing `codegraph` requirement and waits for the re-read list to show it found. */
  async function installRequirement(report: ToolsReport) {
    const installPlugin = vi.fn(() => Promise.resolve(ok({ plugin: requirementInstalled, installation: report })));
    const projectPlugins = vi.fn()
      .mockResolvedValueOnce(ok(pluginList([requirementInstallable])))
      .mockResolvedValue(ok(pluginList([requirementInstalled])));
    const opened = await openPlugins({ projectPlugins, installPlugin });
    await screen.findByRole('heading', { name: 'Indexer' });
    await expand();
    await opened.user.click(within(card()).getByRole('button', { name: 'Install codegraph' }));
    await waitFor(() => expect(within(card()).queryByRole('button', { name: 'Install codegraph' })).not.toBeInTheDocument());
    await hasStatus('Installation verified.');
    return opened;
  }

  it.each(['installed', 'present'] as const)(
    'keeps the PATH notice after the list reload when a %s requirement is off PATH',
    async (status) => {
      await installRequirement(offPath(installation(status)));
      expect(within(card()).getByText(PATH_HINT).closest('[role="status"]')).not.toBeNull();
      expect(within(card()).queryByRole('alert')).not.toBeInTheDocument();
    },
  );

  it('copies the full bin directory from the PATH notice and announces it', async () => {
    const { user } = await installRequirement(offPath(installation('installed')));
    const writeText = vi.spyOn(navigator.clipboard, 'writeText').mockResolvedValue();
    await user.click(within(card()).getByRole('button', { name: 'Copy path' }));
    expect(writeText).toHaveBeenCalledWith('/tools/bin');
    await hasStatus('Path copied');
  });

  it.each([
    ['the bin directory is on PATH', { on_path: true }],
    ['PATH was not checked', { on_path: null }],
    ['there is no bin directory', { on_path: false, bin_dir: null }],
  ] as const)('adds no PATH notice when %s', async (_case, overrides) => {
    await installRequirement({ ...installation('installed'), ...overrides });
    await hasStatus('codegraph is ready.');
    expect(within(card()).queryByText(/to your PATH/)).not.toBeInTheDocument();
    expect(within(card()).queryByRole('button', { name: 'Copy path' })).not.toBeInTheDocument();
  });

  it.each([
    ['the tool failed', { ...installation('failed', 'download failed'), on_path: false }],
    ['the tool was skipped', { ...installation('skipped', 'unsupported platform'), on_path: false }],
    ['every install was skipped', { ...installation('installed'), on_path: false, skipped_all: 'DEVTEAM_SKIP_TOOLS=1' }],
  ] as const)('adds no PATH notice when %s', async (_case, report) => {
    const installPlugin = vi.fn(() => Promise.resolve(ok({ plugin: requirementInstallable, installation: report })));
    const { user } = await openPlugins({ projectPlugins: vi.fn(() => Promise.resolve(ok(pluginList([requirementInstallable])))), installPlugin });
    await screen.findByRole('heading', { name: 'Indexer' });
    await expand();
    await user.click(within(card()).getByRole('button', { name: 'Install codegraph' }));
    await hasAlert('Could not install codegraph');
    expect(within(card()).queryByText(/to your PATH/)).not.toBeInTheDocument();
  });

  it('shows the PATH notice after a plugin-level install', async () => {
    const ready = pluginView({ ...installable, ready: true, requirements: [{ binary: 'indexer', found: true, install_hint: null }] });
    const installPlugin = vi.fn(() => Promise.resolve(ok({ plugin: ready, installation: offPath(pluginInstallation('installed')) })));
    const { bridge, user } = await openPlugins({
      projectPlugins: vi.fn()
        .mockResolvedValueOnce(ok(pluginList([installable])))
        .mockResolvedValue(ok(pluginList([ready]))),
      installPlugin,
    });
    await screen.findByRole('heading', { name: 'Indexer' });
    await expand();
    await user.click(within(card()).getByRole('button', { name: 'Install Indexer' }));
    await waitFor(() => expect(bridge.projectPlugins).toHaveBeenCalledTimes(2));
    await hasStatus('Installation verified.');
    await hasStatus(PATH_HINT);
  });

  it('drops the PATH notice when the dialog is closed', async () => {
    const { user } = await installRequirement(offPath(installation('installed')));
    await user.click(within(card()).getByRole('button', { name: 'Close' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    await expand();
    expect(within(card()).queryByText(PATH_HINT)).not.toBeInTheDocument();
  });

  it('drops the PATH notice when another install starts', async () => {
    const pending = deferred<OperationResult<PluginInstallReport>>();
    const missing = pluginView({
      ...requirementInstallable,
      requirements: [
        ...requirementInstallable.requirements,
        { binary: 'rg', found: false, install_hint: 'devteam tools install ripgrep', managed_tool: 'ripgrep' },
      ],
    });
    const afterFirst = pluginView({ ...missing, requirements: [requirementInstalled.requirements[0]!, missing.requirements[1]!] });
    const installPlugin = vi.fn()
      .mockResolvedValueOnce(ok({ plugin: afterFirst, installation: offPath(installation('installed')) }))
      .mockReturnValueOnce(pending.promise);
    const { user } = await openPlugins({
      projectPlugins: vi.fn().mockResolvedValueOnce(ok(pluginList([missing]))).mockResolvedValue(ok(pluginList([afterFirst]))),
      installPlugin,
    });
    await screen.findByRole('heading', { name: 'Indexer' });
    await expand();
    await user.click(within(card()).getByRole('button', { name: 'Install codegraph' }));
    await hasStatus(PATH_HINT);
    await waitFor(() => expect(within(card()).getByRole('button', { name: 'Install rg' })).toBeEnabled());
    await user.click(within(card()).getByRole('button', { name: 'Install rg' }));
    await waitFor(() => expect(within(card()).queryByText(PATH_HINT)).not.toBeInTheDocument());
    expect(installPlugin).toHaveBeenCalledTimes(2);
  });

  it('keeps an inner failed installation actionable and refreshes before retrying', async () => {
    const installPlugin = vi.fn()
      .mockResolvedValueOnce(ok({ plugin: requirementInstallable, installation: installation('failed', 'download failed') }))
      .mockResolvedValueOnce(ok({ plugin: requirementInstalled, installation: installation('installed') }));
    const { bridge, user } = await openPlugins({ projectPlugins: vi.fn(() => Promise.resolve(ok(pluginList([requirementInstallable])))), installPlugin });
    await screen.findByRole('heading', { name: 'Indexer' });
    await expand();
    await user.click(within(card()).getByRole('button', { name: 'Install codegraph' }));
    await hasAlert('Could not install codegraph: download failed. Try again.');
    await waitFor(() => expect(bridge.projectPlugins).toHaveBeenCalledTimes(2));
    await waitFor(() => expect(within(card()).getByRole('button', { name: 'Install codegraph' })).toBeEnabled());
    await user.click(within(card()).getByRole('button', { name: 'Install codegraph' }));
    await waitFor(() => expect(installPlugin).toHaveBeenCalledTimes(2));
    await hasStatus('codegraph is ready.');
  });

  /** Waits out the install and the list re-read that follows it, so an absence assertion means something. */
  async function failedInstallSettled(projectPlugins: ReturnType<typeof vi.fn>, reads = 2) {
    await waitFor(() => expect(projectPlugins).toHaveBeenCalledTimes(reads));
    await waitFor(() => expect(within(card()).getByRole('button', { name: 'Try again' })).toBeEnabled());
  }

  function expectNoSuccessClaim() {
    expect(within(card()).queryByText(/installation finished/i)).not.toBeInTheDocument();
    expect(within(card()).queryByText('Installation verified.', { selector: '[role="status"]' })).not.toBeInTheDocument();
    expect(within(card()).queryByText(/is ready\./)).not.toBeInTheDocument();
  }

  const failures: readonly (readonly [string, (report: ToolsReport) => ToolsReport])[] = [
    ['failed', (report) => ({ ...report, tools: [{ ...report.tools[0]!, status: 'failed', reason: 'download failed' }] })],
    ['skipped', (report) => ({ ...report, tools: [{ ...report.tools[0]!, status: 'skipped', reason: 'unsupported platform' }] })],
    ['missing', (report) => ({ ...report, tools: [{ ...report.tools[0]!, status: 'missing' }] })],
    ['skipped altogether', (report) => ({ ...report, skipped_all: 'another install is running' })],
  ];

  it.each(failures)('retries the same requirement install after a tool is %s, then clears the failure', async (_case, broken) => {
    const installPlugin = vi.fn()
      .mockResolvedValueOnce(ok({ plugin: requirementInstallable, installation: broken(installation('installed')) }))
      .mockResolvedValueOnce(ok({ plugin: requirementInstalled, installation: installation('installed') }));
    const projectPlugins = vi.fn()
      .mockResolvedValueOnce(ok(pluginList([requirementInstallable])))
      .mockResolvedValueOnce(ok(pluginList([requirementInstallable])))
      .mockResolvedValue(ok(pluginList([requirementInstalled])));
    const { user } = await openPlugins({ projectPlugins, installPlugin });
    await screen.findByRole('heading', { name: 'Indexer' });
    await expand();
    await user.click(within(card()).getByRole('button', { name: 'Install codegraph' }));
    await failedInstallSettled(projectPlugins);
    await hasAlert('Could not install codegraph');
    expectNoSuccessClaim();

    await user.click(within(card()).getByRole('button', { name: 'Try again' }));
    await hasStatus('codegraph is ready.');
    await hasStatus('Installation verified.');
    expect(installPlugin.mock.calls).toEqual([['proj-1', 'indexer', 'codegraph'], ['proj-1', 'indexer', 'codegraph']]);
    expect(within(card()).queryByText(/Could not install/)).not.toBeInTheDocument();
    expect(within(card()).queryByRole('button', { name: 'Try again' })).not.toBeInTheDocument();
  });

  it.each(failures)('retries the plugin-level install after its tool is %s', async (_case, broken) => {
    const installPlugin = vi.fn(() => Promise.resolve(ok({ plugin: installable, installation: broken(pluginInstallation('installed')) })));
    const projectPlugins = vi.fn(() => Promise.resolve(ok(pluginList([installable]))));
    const { user } = await openPlugins({ projectPlugins, installPlugin });
    await screen.findByRole('heading', { name: 'Indexer' });
    await expand();
    await user.click(within(card()).getByRole('button', { name: 'Install Indexer' }));
    await failedInstallSettled(projectPlugins);
    await hasAlert('Could not install indexer');
    expectNoSuccessClaim();

    await user.click(within(card()).getByRole('button', { name: 'Try again' }));
    await failedInstallSettled(projectPlugins, 3);
    expect(installPlugin.mock.calls).toEqual([['proj-1', 'indexer'], ['proj-1', 'indexer']]);
  });

  it('retries a refused install command with the same arguments', async () => {
    const installPlugin = vi.fn()
      .mockResolvedValueOnce(fail('installer unavailable'))
      .mockResolvedValueOnce(ok({ plugin: requirementInstalled, installation: installation('installed') }));
    const projectPlugins = vi.fn()
      .mockResolvedValueOnce(ok(pluginList([requirementInstallable])))
      .mockResolvedValueOnce(ok(pluginList([requirementInstallable])))
      .mockResolvedValue(ok(pluginList([requirementInstalled])));
    const { user } = await openPlugins({ projectPlugins, installPlugin });
    await screen.findByRole('heading', { name: 'Indexer' });
    await expand();
    await user.click(within(card()).getByRole('button', { name: 'Install codegraph' }));
    await failedInstallSettled(projectPlugins);
    await hasAlert('installer unavailable');
    expectNoSuccessClaim();

    await user.click(within(card()).getByRole('button', { name: 'Try again' }));
    await hasStatus('codegraph is ready.');
    expect(installPlugin.mock.calls).toEqual([['proj-1', 'indexer', 'codegraph'], ['proj-1', 'indexer', 'codegraph']]);
    expect(within(card()).queryByText('installer unavailable')).not.toBeInTheDocument();
  });

  it('moves focus to where a retry ends, and leaves it alone after the Install button', async () => {
    const failed = () => ok({ plugin: requirementInstallable, installation: installation('failed', 'download failed') });
    const installPlugin = vi.fn()
      .mockResolvedValueOnce(failed())
      .mockResolvedValueOnce(failed())
      .mockResolvedValueOnce(ok({ plugin: requirementInstalled, installation: installation('installed') }));
    const projectPlugins = vi.fn()
      .mockResolvedValueOnce(ok(pluginList([requirementInstallable])))
      .mockResolvedValueOnce(ok(pluginList([requirementInstallable])))
      .mockResolvedValueOnce(ok(pluginList([requirementInstallable])))
      .mockResolvedValue(ok(pluginList([requirementInstalled])));
    const { user } = await openPlugins({ projectPlugins, installPlugin });
    await screen.findByRole('heading', { name: 'Indexer' });
    await expand();
    const retry = () => within(card()).getByRole('button', { name: 'Try again' });
    await user.click(within(card()).getByRole('button', { name: 'Install codegraph' }));
    await failedInstallSettled(projectPlugins);
    expect(retry()).not.toHaveFocus();

    retry().focus();
    await user.keyboard('{Enter}');
    await failedInstallSettled(projectPlugins, 3);
    await waitFor(() => expect(retry()).toHaveFocus());

    await user.keyboard('{Enter}');
    await waitFor(() => expect(within(card()).getByText('codegraph is ready.')).toHaveFocus());
    expect(installPlugin).toHaveBeenCalledTimes(3);
  });

  const CONFIG_SENTENCE = 'The provider configuration could not be finished.';
  const clean = { mcp: { problems: [] }, instructions: { problems: [] } };
  const configWarning = () => within(card()).getByText(CONFIG_SENTENCE).closest<HTMLElement>('[role="alert"]')!;

  /** Installs `codegraph` with the CLI answering `report`, and waits for the re-read list to show it found. */
  async function installWithConfiguration(...reports: Partial<PluginInstallReport>[]) {
    const installPlugin = vi.fn();
    for (const report of reports) installPlugin.mockResolvedValueOnce(ok({ plugin: requirementInstalled, installation: installation('installed'), ...report }));
    const projectPlugins = vi.fn()
      .mockResolvedValueOnce(ok(pluginList([requirementInstallable])))
      .mockResolvedValue(ok(pluginList([requirementInstalled])));
    const opened = await openPlugins({ projectPlugins, installPlugin });
    await screen.findByRole('heading', { name: 'Indexer' });
    await expand();
    await opened.user.click(within(card()).getByRole('button', { name: 'Install codegraph' }));
    await waitFor(() => expect(within(card()).queryByRole('button', { name: 'Install codegraph' })).not.toBeInTheDocument());
    await hasStatus('Installation verified.');
    return { ...opened, installPlugin, projectPlugins };
  }

  it.each([
    ['mcp', { mcp: { problems: [{ file: '.mcp.json', error: 'not valid JSON, left untouched' }] }, instructions: { problems: [] } }, '.mcp.json: not valid JSON, left untouched'],
    ['instructions', { mcp: { problems: [] }, instructions: { problems: [{ file: 'CLAUDE.md', error: 'is not UTF-8' }] } }, 'CLAUDE.md: is not UTF-8'],
  ] as const)('warns beside the success when the %s configuration cannot be written, after the list reload', async (_block, report, line) => {
    await installWithConfiguration(report);
    expect(within(configWarning()).getByRole('listitem')).toHaveTextContent(line);
    expect(within(card()).queryByText(/Could not install/)).not.toBeInTheDocument();
    expect(within(card()).getAllByRole('button', { name: 'Try again' })).toHaveLength(1);
  });

  it('says one reason once for every file it blocks', async () => {
    const error = 'another devteam process holds the lock';
    await installWithConfiguration({ mcp: { problems: [{ file: '.mcp.json', error }, { file: 'opencode.json', error }] }, instructions: { problems: [{ file: 'AGENTS.md', error }] } });
    expect(within(configWarning()).getByRole('listitem')).toHaveTextContent(`.mcp.json, opencode.json, AGENTS.md: ${error}`);
  });

  it.each([['both blocks are clean', clean], ['an older core sends neither block', {}]] as const)('adds no configuration warning when %s', async (_case, report) => {
    await installWithConfiguration(report);
    expect(within(card()).queryByText(CONFIG_SENTENCE)).not.toBeInTheDocument();
    expect(within(card()).queryByRole('button', { name: 'Try again' })).not.toBeInTheDocument();
  });

  it('retries the same install from the warning, which a clean run clears', async () => {
    const broken = { mcp: { problems: [{ file: '.mcp.json', error: 'held lock' }] } };
    const { user, installPlugin } = await installWithConfiguration(broken, broken, clean);
    const retry = () => within(configWarning()).getByRole('button', { name: 'Try again' });
    await waitFor(() => expect(retry()).toBeEnabled());

    retry().focus();
    await user.keyboard('{Enter}');
    await waitFor(() => expect(installPlugin).toHaveBeenCalledTimes(2));
    await waitFor(() => expect(retry()).toHaveFocus());

    await user.keyboard('{Enter}');
    await waitFor(() => expect(within(card()).getByText('codegraph is ready.')).toHaveFocus());
    expect(within(card()).queryByText(CONFIG_SENTENCE)).not.toBeInTheDocument();
    expect(installPlugin.mock.calls).toEqual(Array(3).fill(['proj-1', 'indexer', 'codegraph']));
  });

  it('drops the configuration warning when the dialog is closed', async () => {
    const { user } = await installWithConfiguration({ mcp: { problems: [{ file: '.mcp.json', error: 'held lock' }] } });
    await waitFor(() => expect(within(card()).getByRole('button', { name: 'Try again' })).toBeEnabled());
    await user.click(within(card()).getByRole('button', { name: 'Close' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    await expand();
    expect(within(card()).queryByText(CONFIG_SENTENCE)).not.toBeInTheDocument();
  });

  it('offers one retry when the tool fails and the configuration does too', async () => {
    const installPlugin = vi.fn(() => Promise.resolve(ok({
      plugin: requirementInstallable,
      installation: installation('failed', 'download failed'),
      mcp: { problems: [{ file: '.mcp.json', error: 'held lock' }] },
    })));
    const projectPlugins = vi.fn(() => Promise.resolve(ok(pluginList([requirementInstallable]))));
    const { user } = await openPlugins({ projectPlugins, installPlugin });
    await screen.findByRole('heading', { name: 'Indexer' });
    await expand();
    await user.click(within(card()).getByRole('button', { name: 'Install codegraph' }));
    await failedInstallSettled(projectPlugins);
    await hasAlert('Could not install codegraph');
    expect(configWarning()).not.toHaveTextContent('Could not install');
    expect(within(card()).getAllByRole('button', { name: 'Try again' })).toHaveLength(1);
  });

  it('words the configuration warning in Portuguese', async () => {
    const t = createTranslator('pt-BR');
    const language: AppLanguageState = { choice: 'pt-BR', resolved: 'pt-BR', systemLanguage: 'pt-BR', regionalLocale: 'pt-BR', enabled: true };
    installBridge(fakeBridge({
      projectPlugins: vi.fn(() => Promise.resolve(ok(pluginList([requirementInstallable])))),
      installPlugin: vi.fn(() => Promise.resolve(ok({ plugin: requirementInstallable, installation: installation('installed'), mcp: { problems: [{ file: '.mcp.json', error: 'held lock' }] } }))),
    }));
    render(
      <LanguageProvider initial={language} subscribe={() => () => undefined}>
        <ProjectPlugins project={project()} environment={environment()} onDirtyChange={vi.fn()} onRunningChange={vi.fn()} />
      </LanguageProvider>,
    );
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: t('integrations.plugin.openDetails', { title: 'Indexer' }) }));
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: t('integrations.plugin.installRequirement', { binary: 'codegraph' }) }));
    expect(await within(screen.getByRole('dialog')).findByText('Não foi possível concluir a configuração dos provedores.')).toBeInTheDocument();
  });

  it('keeps a truthful message when another requirement is still missing, and only re-reads', async () => {
    const other = { binary: 'rg', found: false, install_hint: 'devteam tools install ripgrep', managed_tool: 'ripgrep' };
    const before = pluginView({ ...requirementInstallable, requirements: [...requirementInstallable.requirements, other] });
    const after = pluginView({ ...before, requirements: [requirementInstalled.requirements[0]!, other] });
    const installPlugin = vi.fn(() => Promise.resolve(ok({ plugin: after, installation: installation('installed') })));
    const projectPlugins = vi.fn().mockResolvedValueOnce(ok(pluginList([before]))).mockResolvedValue(ok(pluginList([after])));
    const { user } = await openPlugins({ projectPlugins, installPlugin });
    await screen.findByRole('heading', { name: 'Indexer' });
    await expand();
    await user.click(within(card()).getByRole('button', { name: 'Install codegraph' }));
    await hasStatus('The installation finished, but this plugin is still missing a requirement.');
    await hasStatus('codegraph is ready.');
    expect(within(card()).queryByText(/Could not install/)).not.toBeInTheDocument();

    await user.click(within(card()).getByRole('button', { name: 'Try again' }));
    await waitFor(() => expect(projectPlugins).toHaveBeenCalledTimes(3));
    expect(installPlugin).toHaveBeenCalledTimes(1);
  });

  it('refreshes after a bridge failure so stale requirements do not persist', async () => {
    const installPlugin = vi.fn(() => Promise.resolve(fail('installer unavailable')));
    const { bridge, user } = await openPlugins({ projectPlugins: vi.fn(() => Promise.resolve(ok(pluginList([requirementInstallable])))), installPlugin });
    await screen.findByRole('heading', { name: 'Indexer' });
    await expand();
    await user.click(within(card()).getByRole('button', { name: 'Install codegraph' }));
    expect(await within(card()).findByText('installer unavailable')).toBeInTheDocument();
    await waitFor(() => expect(bridge.projectPlugins).toHaveBeenCalledTimes(2));
  });

  it('shows an install failure inline and keeps details open', async () => {
    const installPlugin = vi.fn(() => Promise.resolve(fail('installer failed')));
    const { user } = await openPlugins({
      projectPlugins: vi.fn(() => Promise.resolve(ok(pluginList([installable])))),
      installPlugin,
    });
    await screen.findByRole('heading', { name: 'Indexer' });
    await expand();
    await user.click(within(card()).getByRole('button', { name: 'Install Indexer' }));
    expect(await within(card()).findByText('installer failed')).toBeInTheDocument();
    expect(screen.getByRole('dialog')).toBeInTheDocument();
  });

  it('keeps a failed plugin-level installation actionable inside a successful CLI response', async () => {
    const installPlugin = vi.fn(() => Promise.resolve(ok({ plugin: installable, installation: pluginInstallation('skipped', 'unsupported platform') })));
    const { user } = await openPlugins({
      projectPlugins: vi.fn(() => Promise.resolve(ok(pluginList([installable])))),
      installPlugin,
    });
    await screen.findByRole('heading', { name: 'Indexer' });
    await expand();
    await user.click(within(card()).getByRole('button', { name: 'Install Indexer' }));
    await hasAlert('Could not install indexer: unsupported platform. Try again.');
    await waitFor(() => expect(within(card()).getByRole('button', { name: 'Install Indexer' })).toBeEnabled());
  });

  it('reports the requirement binary after a plugin-level install whose tool name differs', async () => {
    const missing = pluginView({
      ready: false,
      requirements: [{ binary: 'codegraph.cmd', found: false, install_hint: null, managed_tool: 'codegraph' }],
      install: { tool: 'codegraph', label: 'Install CodeGraph', help: 'Install CodeGraph.' },
    });
    const ready = pluginView({
      ready: true,
      requirements: [{ binary: 'codegraph.cmd', found: true, install_hint: null, managed_tool: 'codegraph' }],
      install: missing.install ?? null,
    });
    const installPlugin = vi.fn(() => Promise.resolve(ok({ plugin: ready, installation: installation('installed') })));
    const { user } = await openPlugins({ projectPlugins: vi.fn(() => Promise.resolve(ok(pluginList([missing])))), installPlugin });
    await screen.findByRole('heading', { name: 'Indexer' });
    await expand();
    await user.click(within(card()).getByRole('button', { name: 'Install CodeGraph' }));
    await hasStatus('codegraph.cmd is ready.');
  });

  it('judges an install by the requirement that was installed when two share a managed tool', async () => {
    const both = (first: boolean, second: boolean) => pluginView({
      ready: first && second,
      requirements: [
        { binary: 'codegraph', found: first, install_hint: null, managed_tool: 'codegraph' },
        { binary: 'codegraph.cmd', found: second, install_hint: null, managed_tool: 'codegraph' },
      ],
      install: null,
    });
    const installPlugin = vi.fn(() => Promise.resolve(ok({ plugin: both(true, false), installation: installation('installed') })));
    const { user } = await openPlugins({ projectPlugins: vi.fn(() => Promise.resolve(ok(pluginList([both(false, false)])))), installPlugin });
    await screen.findByRole('heading', { name: 'Indexer' });
    await expand();
    await user.click(within(card()).getByRole('button', { name: 'Install codegraph.cmd' }));
    await hasAlert('Could not install codegraph.cmd');
    expect(within(card()).queryByText('codegraph.cmd is ready.')).not.toBeInTheDocument();
  });

  it('explains why a requirement-backed install is withheld', async () => {
    await openPlugins(
      { projectPlugins: vi.fn(() => Promise.resolve(ok(pluginList([requirementInstallable])))) },
      environment({ withheld: [{ command: 'plugin install', reason: 'the store is ahead of this app' }] }),
    );
    await screen.findByRole('heading', { name: 'Indexer' });
    await expand();
    const scope = within(card());
    expect(scope.getByRole('button', { name: 'Install codegraph' })).toBeDisabled();
    expect(scope.getByText(/Withheld: the store is ahead of this app/)).toBeInTheDocument();
  });

  it('does not offer installation when a missing requirement has no managed installer', async () => {
    await openPlugins({
      projectPlugins: vi.fn(() => Promise.resolve(ok(pluginList([pluginView({ ready: false, requirements: [{ binary: 'indexer', found: false, install_hint: null }], install: null })])))),
    });
    await screen.findByRole('heading', { name: 'Indexer' });
    await expand();
    expect(within(card()).queryByRole('button', { name: /Install/ })).not.toBeInTheDocument();
  });

  it('uses the managed link bridge and does not duplicate a homepage already declared as a link', async () => {
    const openPluginLink = vi.fn(() => Promise.resolve(ok({})));
    const links = [
      { kind: 'documentation' as const, label: 'Documentation', url: 'https://example.test/docs' },
      { kind: 'repository' as const, label: 'Repository', url: 'https://example.test/repo' },
    ];
    await openPlugins({
      projectPlugins: vi.fn(() => Promise.resolve(ok(pluginList([pluginView({ links, homepage: 'https://example.test/docs' })])))),
      openPluginLink,
    });
    await screen.findByRole('heading', { name: 'Indexer' });
    await expand();
    const scope = within(card());
    expect(scope.getAllByRole('button', { name: /Documentation|Repository/ })).toHaveLength(2);
    await userEvent.setup().click(scope.getByRole('button', { name: 'Documentation' }));
    await userEvent.setup().click(scope.getByRole('button', { name: 'Repository' }));
    expect(openPluginLink).toHaveBeenNthCalledWith(1, 'proj-1', 'indexer', 'https://example.test/docs');
    expect(openPluginLink).toHaveBeenNthCalledWith(2, 'proj-1', 'indexer', 'https://example.test/repo');
  });

  it('withholds a managed install when the installed store disallows plugin installation', async () => {
    await openPlugins(
      { projectPlugins: vi.fn(() => Promise.resolve(ok(pluginList([installable])))) },
      environment({ withheld: [{ command: 'plugin install', reason: 'the store is ahead of this app' }] }),
    );
    await screen.findByRole('heading', { name: 'Indexer' });
    await expand();
    const scope = within(card());
    expect(scope.getByRole('button', { name: 'Install Indexer' })).toBeDisabled();
    expect(scope.getByText(/Withheld: the store is ahead of this app/)).toBeInTheDocument();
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
    // A list failure belongs to the catalog, outside the modal's focus-trapped subtree.
    expect(await screen.findByText('reload exploded')).toBeInTheDocument();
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

  it('does not let a running action be bypassed by closing its details', async () => {
    let finish: (value: unknown) => void = () => {};
    const runPluginAction = vi.fn(() => new Promise((resolve) => (finish = resolve)));
    const { user, onBack } = await openPlugins({ runPluginAction: runPluginAction as never });
    await screen.findByRole('heading', { name: 'Indexer' });
    await expand();
    await user.click(within(card()).getByRole('button', { name: 'Detect paths' }));
    const dialog = screen.getByRole('dialog');
    await user.click(within(dialog).getByRole('button', { name: 'Close' }));
    expect(screen.getByRole('dialog')).toBe(dialog);
    expect(within(dialog).getByText(/Save or discard changes and wait for running actions before closing/)).toBeInTheDocument();
    expect(onBack).not.toHaveBeenCalled();
    finish(ok(runResult()));
    await waitFor(() => expect(within(dialog).queryByText(/Save or discard changes and wait for running actions before closing/)).not.toBeInTheDocument());
    await user.click(within(dialog).getByRole('button', { name: 'Close' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    await user.click(screen.getByRole('button', { name: 'Back to Projects' }));
    expect(onBack).toHaveBeenCalled();
  });

  it('keeps the plugin details mounted while an action is running', async () => {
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
    await waitFor(() => expect(within(screen.getByRole('dialog')).getByText(/Save or discard changes and wait for running actions before closing/)).toBeInTheDocument());

    const dialog = screen.getByRole('dialog');
    view.rerender(<Projects environment={env} active={false} />);
    view.rerender(<Projects environment={env} active />);
    expect(screen.getByRole('dialog')).toBe(dialog);
    expect(within(dialog).getByText(/Save or discard changes and wait for running actions before closing/)).toBeInTheDocument();
    finish(ok(runResult()));
  });

  // Leaving by any route must pass the same guard. Switching the app's top-level tab keeps
  // this screen mounted (`forceMount` in App.tsx), so a running action and its result
  // survive it; closing the window hides it (background mode). The one other route is a
  // notification asking for a different project, which `Projects` defers until Back.
  it('does not let a notification for another project bypass the running-action modal guard', async () => {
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
    const dialog = screen.getByRole('dialog');
    await user.click(within(dialog).getByRole('button', { name: 'Close' }));
    expect(screen.getByRole('dialog')).toBe(dialog);
    expect(within(dialog).getByText(/Save or discard changes and wait for running actions before closing/)).toBeInTheDocument();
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

  it('replaces stale manual repair output with the managed install action', async () => {
    const actions = [{ id: 'build', label: 'Build index', help: null, output: 'log' as const, requires_enabled: false, writes: false, timeout_seconds: null }];
    const beforeFailure = pluginView({
      ready: true,
      enabled: true,
      requirements: [{ binary: 'codegraph', found: true, install_hint: null, managed_tool: 'codegraph' }],
      install: null,
      actions,
    });
    const repaired = pluginView({
      ready: true,
      enabled: true,
      requirements: [{ binary: 'codegraph', found: true, install_hint: null, managed_tool: 'codegraph' }],
      install: null,
      actions,
    });
    const missing = pluginView({
      ready: false,
      enabled: true,
      requirements: [{ binary: 'codegraph', found: false, install_hint: 'devteam tools install codegraph', managed_tool: 'codegraph' }],
      install: null,
      actions,
    });
    const projectPlugins = vi.fn()
      .mockResolvedValueOnce(ok(pluginList([beforeFailure])))
      .mockResolvedValueOnce(ok(pluginList([missing])))
      .mockResolvedValue(ok(pluginList([repaired])));
    const runPluginAction = vi.fn(() => Promise.resolve(ok(runResult({ ok: false, exit_code: 1, log_tail: 'codegraph is not installed - run: devteam tools install codegraph' }))));
    const repairedInstallation: ToolsReport = {
      bin_dir: '/tools/bin',
      platform: 'windows-x64',
      skipped_all: null,
      on_path: true,
      tools: [{ name: 'codegraph', version: '1.0.0', purpose: 'Code graph', status: 'installed', method: 'download', path: null, reason: null }],
    };
    const installPlugin = vi.fn(() => Promise.resolve(ok({
      plugin: repaired,
      installation: repairedInstallation,
    })));
    const { bridge, user } = await openPlugins({ projectPlugins, runPluginAction, installPlugin });
    await screen.findByRole('heading', { name: 'Indexer' });
    await expand();
    await user.click(within(card()).getByRole('button', { name: 'Build index' }));
    await waitFor(() => expect(bridge.projectPlugins).toHaveBeenCalledTimes(2));
    expect(within(card()).getByRole('button', { name: 'Install codegraph' })).toBeEnabled();
    expect(within(card()).queryByText(/devteam tools install codegraph/)).not.toBeInTheDocument();
    await user.click(within(card()).getByRole('button', { name: 'Install codegraph' }));
    await waitFor(() => expect(bridge.projectPlugins).toHaveBeenCalledTimes(3));
    expect(within(card()).queryByText(/devteam tools install codegraph/)).not.toBeInTheDocument();
  });
});

describe('catalog card details', () => {
  const rich = pluginView({ enabled: true, configured: true });
  const withRich = () => ({ projectPlugins: vi.fn(() => Promise.resolve(ok(pluginList([rich])))) });

  it('opens a catalog card in an accessible dialog and closes it again', async () => {
    const { user } = await openPlugins();
    await screen.findByRole('heading', { name: 'Indexer' });
    expect(trigger()).toHaveAccessibleName('View details for Indexer');
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();

    await user.click(trigger());
    const dialog = await screen.findByRole('dialog');
    expect(within(dialog).getByRole('textbox', { name: 'Source paths' })).toBeInTheDocument();
    expect(within(dialog).getByRole('switch', { name: /Enable/ })).toBeInTheDocument();

    await user.click(within(dialog).getByRole('button', { name: 'Close' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
  });

  it('keeps summary information on the catalog card and interactions in its details', async () => {
    const { user } = await openPlugins();
    await screen.findByRole('heading', { name: 'Indexer' });
    expect(within(trigger()).getByText('Disabled', { selector: '[data-slot="badge"]' })).toBeInTheDocument();
    expect(screen.queryByRole('switch', { name: /Enable/ })).not.toBeInTheDocument();
    await user.click(trigger());
    expect(within(screen.getByRole('dialog')).getByRole('switch', { name: /Enable/ })).toBeInTheDocument();
  });

  it('keeps a draft in its guarded modal until it is discarded', async () => {
    const { user } = await openPlugins(withRich());
    await screen.findByRole('heading', { name: 'Indexer' });
    await expand();
    const dialog = screen.getByRole('dialog');
    await user.type(within(dialog).getByRole('textbox', { name: 'Source paths' }), 'lib');
    await user.click(within(dialog).getByRole('switch', { name: /Refresh at session end/ }));
    await user.click(within(dialog).getByRole('button', { name: 'Close' }));
    expect(screen.getByRole('dialog')).toBe(dialog);
    expect(within(dialog).getByText(/Save or discard changes and wait for running actions before closing/)).toBeInTheDocument();
    expect(within(dialog).getByRole('textbox', { name: 'Source paths' })).toHaveValue('lib');

    await user.click(within(dialog).getByRole('button', { name: 'Discard' }));
    await user.click(within(dialog).getByRole('button', { name: 'Close' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
  });

  it('keeps the form mounted across a blocked close attempt', async () => {
    const { user } = await openPlugins(withRich());
    await screen.findByRole('heading', { name: 'Indexer' });
    await expand();
    const dialog = screen.getByRole('dialog');
    const input = within(dialog).getByRole('textbox', { name: 'Source paths' });
    await user.type(input, 'kept{Enter}');
    await user.click(within(dialog).getByRole('button', { name: 'Close' }));
    expect(screen.getByRole('dialog')).toBe(dialog);
    expect(within(dialog).getByRole('list', { name: 'Source paths' })).toHaveTextContent('kept');
  });

  it('stays open while an action runs and can close after it finishes', async () => {
    let finish: (value: unknown) => void = () => {};
    const runPluginAction = vi.fn(() => new Promise((resolve) => (finish = resolve)));
    const { user } = await openPlugins({ runPluginAction: runPluginAction as never });
    await screen.findByRole('heading', { name: 'Indexer' });
    await expand();
    const dialog = screen.getByRole('dialog');
    await user.click(within(dialog).getByRole('button', { name: 'Detect paths' }));
    await user.click(within(dialog).getByRole('button', { name: 'Close' }));
    expect(screen.getByRole('dialog')).toBe(dialog);
    expect(within(dialog).getByText(/Save or discard changes and wait for running actions before closing/)).toBeInTheDocument();
    finish(ok(runResult()));
    await waitFor(() => expect(within(dialog).queryByText(/Save or discard changes and wait for running actions before closing/)).not.toBeInTheDocument());
    await user.click(within(dialog).getByRole('button', { name: 'Close' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
  });

  it('keeps the details open across a reload of the list after a save', async () => {
    const { bridge, user } = await openPlugins(withRich());
    await screen.findByRole('heading', { name: 'Indexer' });
    await expand();
    await user.click(within(card()).getByRole('switch', { name: /Refresh at session end/ }));
    await user.click(within(card()).getByRole('button', { name: /Save changes/ }));
    await waitFor(() => expect(bridge.projectPlugins).toHaveBeenCalledTimes(2));
    expect(await within(card()).findByText(/Saved 1 change/)).toBeInTheDocument();
    expect(screen.getByRole('dialog')).toBeInTheDocument();
  });

  it('signals a plugin that needs attention on its catalog card', async () => {
    await openPlugins({
      projectPlugins: vi.fn(() =>
        Promise.resolve(ok(pluginList([pluginView({ ready: false, requirements: [{ binary: 'indexer', found: false, install_hint: null }] })]))),
      ),
    });
    await screen.findByRole('heading', { name: 'Indexer' });
    expect(within(trigger()).getByText('Missing requirements', { selector: '[data-slot="badge"]' })).toBeInTheDocument();
  });
});

describe('leaving with unsaved plugin edits', () => {
  it('keeps edits in the modal until the user discards them, then allows navigation', async () => {
    const { user, onBack } = await openPlugins();
    await screen.findByRole('heading', { name: 'Indexer' });
    await expand();
    await user.click(within(card()).getByRole('switch', { name: /Refresh at session end/ }));

    const dialog = screen.getByRole('dialog');
    await user.click(within(dialog).getByRole('button', { name: 'Close' }));
    expect(within(dialog).getByText(/Save or discard changes and wait for running actions before closing/)).toBeInTheDocument();
    expect(within(dialog).getByRole('switch', { name: /Refresh at session end/ })).toBeChecked();
    await user.click(within(dialog).getByRole('button', { name: 'Discard' }));
    await user.click(within(dialog).getByRole('button', { name: 'Close' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    await user.click(screen.getByRole('tab', { name: /Preferences/ }));
    await user.click(screen.getByRole('button', { name: 'Back to Projects' }));
    expect(onBack).toHaveBeenCalled();
  });

  it('leaves at once when nothing is staged', async () => {
    const { user, onBack } = await openPlugins();
    await screen.findByRole('heading', { name: 'Indexer' });
    await user.click(screen.getByRole('button', { name: 'Back to Projects' }));
    expect(onBack).toHaveBeenCalled();
  });
});
