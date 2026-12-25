// @vitest-environment jsdom
import './setup.js';
import '@testing-library/jest-dom/vitest';
import { cleanup, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { LanguageProvider } from '../../src/renderer/i18n/LanguageProvider.js';
import { GlobalPlugins } from '../../src/renderer/screens/GlobalPlugins.js';
import { ProjectPlugins } from '../../src/renderer/screens/ProjectPlugins.js';
import type { AppLanguageState, GlobalPluginList, OperationResult, PluginConfigChange, PluginConfigUpdateReport, ToolsReport } from '../../src/shared/api.js';
import { createTranslator } from '../../src/shared/i18n/index.js';
import { deferred, environment, fail, fakeBridge, installBridge, ok, pluginField, pluginView, project } from './support.js';

afterEach(() => { cleanup(); vi.restoreAllMocks(); });
const requirement = (found: boolean) => ({ binary: 'rtk', found, install_hint: null, managed_tool: 'rtk' });
const plugin = pluginView({ name: 'rtk', title: 'RTK', scope: 'global', ready: false, requirements: [requirement(false)], actions: [], config_fields: [], install: { tool: 'rtk', label: 'Install RTK', help: 'Pinned tool' } });
const readyPlugin = { ...plugin, ready: true, requirements: [requirement(true)] };
const listing = (ready = false): GlobalPluginList => ({ scope: 'global', project_id: null, plugins: [ready ? readyPlugin : plugin], invalid: [], legacy_project_settings: 0 });
const report = (status: ToolsReport['tools'][number]['status'], reason: string | null = null): ToolsReport => ({
  bin_dir: '/home/u/.local/bin',
  platform: 'linux-x86_64',
  skipped_all: null,
  on_path: true,
  tools: [{ name: 'rtk', version: '1.0.0', purpose: 'Output filter', status, method: 'download', path: null, reason }],
});

it('keeps checking visible after install until the refreshed global catalog arrives', async () => {
  const refreshed = deferred<OperationResult<GlobalPluginList>>();
  const list = vi.fn().mockResolvedValueOnce(ok(listing())).mockReturnValueOnce(refreshed.promise);
  const installer = vi.fn().mockResolvedValue(ok({ plugin: readyPlugin, installation: report('installed') }));
  installBridge(fakeBridge({ globalPlugins: list, installGlobalPlugin: installer }));
  render(<GlobalPlugins environment={environment()} />);
  const user = userEvent.setup();
  await user.click(await screen.findByRole('button', { name: 'View details for RTK' }));
  await user.click(screen.getByRole('button', { name: 'Install RTK' }));
  await waitFor(() => expect(within(screen.getByRole('dialog')).getAllByRole('status').some((node) => node.textContent === 'Checking the installation…')).toBe(true));
  expect(screen.getByRole('switch')).toBeDisabled();
  await user.keyboard('{Escape}');
  expect(screen.getByRole('dialog')).toBeInTheDocument();
  refreshed.resolve(ok(listing(true)));
  await waitFor(() => expect(within(screen.getByRole('dialog')).getAllByRole('status').some((node) => node.textContent === 'Installation verified.')).toBe(true));
  expect(installer).toHaveBeenCalledWith('rtk');
  expect(list).toHaveBeenCalledTimes(2);
});

it('keeps the PATH notice after a global install outside PATH', async () => {
  const list = vi.fn().mockResolvedValueOnce(ok(listing())).mockResolvedValue(ok(listing(true)));
  const installer = vi.fn().mockResolvedValue(ok({ plugin: readyPlugin, installation: { ...report('installed'), on_path: false } }));
  installBridge(fakeBridge({ globalPlugins: list, installGlobalPlugin: installer }));
  render(<GlobalPlugins environment={environment()} />);
  const user = userEvent.setup();
  await user.click(await screen.findByRole('button', { name: 'View details for RTK' }));
  await user.click(screen.getByRole('button', { name: 'Install RTK' }));
  await waitFor(() => expect(within(screen.getByRole('dialog')).getAllByRole('status').some((node) => node.textContent === 'Installation verified.')).toBe(true));
  expect(screen.getByText('Add the bin folder to your PATH to use this tool.')).toBeInTheDocument();
  expect(screen.queryByText(/\.local/)).not.toBeInTheDocument();
  expect(list).toHaveBeenCalledTimes(2);
});

describe('the Copy path button of a global install outside PATH', () => {
  async function openNotice(language?: AppLanguageState) {
    const installer = vi.fn().mockResolvedValue(ok({ plugin: readyPlugin, installation: { ...report('installed'), on_path: false } }));
    installBridge(fakeBridge({ globalPlugins: vi.fn().mockResolvedValueOnce(ok(listing())).mockResolvedValue(ok(listing(true))), installGlobalPlugin: installer }));
    const screenNode = <GlobalPlugins environment={environment()} />;
    render(language === undefined ? screenNode : <LanguageProvider initial={language} subscribe={() => () => undefined}>{screenNode}</LanguageProvider>);
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: /RTK/ }));
    await user.click(screen.getByRole('button', { name: 'Install RTK' }));
    const dialog = within(screen.getByRole('dialog'));
    const button = await dialog.findByRole('button', { name: language === undefined ? 'Copy path' : 'Copiar caminho' });
    return { user, dialog, button };
  }
  const announced = (dialog: { getAllByRole: (role: string) => HTMLElement[] }, text: string) =>
    waitFor(() => expect(dialog.getAllByRole('status').some((node) => node.textContent?.includes(text))).toBe(true));

  it('copies the full path from the keyboard and announces it', async () => {
    const { user, dialog, button } = await openNotice();
    const writeText = vi.spyOn(navigator.clipboard, 'writeText').mockResolvedValue();
    button.focus();
    expect(button).toHaveFocus();
    await user.keyboard('{Enter}');
    expect(writeText).toHaveBeenCalledWith('/home/u/.local/bin');
    await announced(dialog, 'Path copied');
    expect(dialog.queryByText('/home/u/.local/bin')).not.toBeInTheDocument();
  });

  it('says so and shows the path to copy by hand when the clipboard is refused', async () => {
    const { user, dialog, button } = await openNotice();
    vi.spyOn(navigator.clipboard, 'writeText').mockRejectedValue(new Error('denied'));
    await user.click(button);
    await announced(dialog, 'Copy failed: clipboard unavailable');
    expect(dialog.getByText('/home/u/.local/bin').closest('[role="status"]')).not.toBeNull();
  });

  it.each(['copied', 'failed'] as const)('empties the live region before a repeated %s outcome, so it is announced again', async (outcome) => {
    const { user, dialog, button } = await openNotice();
    const text = outcome === 'copied' ? 'Path copied' : 'Copy failed: clipboard unavailable';
    const second = deferred<void>();
    const settle = () => (outcome === 'copied' ? Promise.resolve() : Promise.reject(new Error('denied')));
    vi.spyOn(navigator.clipboard, 'writeText').mockImplementationOnce(settle).mockImplementationOnce(() => second.promise.then(settle));
    await user.click(button);
    await announced(dialog, text);
    await user.click(button);
    expect(dialog.queryByText(text)).not.toBeInTheDocument();
    second.resolve();
    await announced(dialog, text);
  });

  it('is worded in Portuguese', async () => {
    const { user, dialog, button } = await openNotice(pt);
    vi.spyOn(navigator.clipboard, 'writeText').mockResolvedValue();
    await user.click(button);
    await announced(dialog, 'Caminho copiado');
  });
});

it('retries a failed global install and clears the failure once it succeeds', async () => {
  const list = vi.fn().mockResolvedValueOnce(ok(listing())).mockResolvedValueOnce(ok(listing())).mockResolvedValue(ok(listing(true)));
  const installer = vi.fn()
    .mockResolvedValueOnce(ok({ plugin, installation: report('failed', 'download failed') }))
    .mockResolvedValueOnce(ok({ plugin: readyPlugin, installation: report('installed') }));
  installBridge(fakeBridge({ globalPlugins: list, installGlobalPlugin: installer }));
  render(<GlobalPlugins environment={environment()} />);
  const user = userEvent.setup();
  await user.click(await screen.findByRole('button', { name: 'View details for RTK' }));
  await user.click(screen.getByRole('button', { name: 'Install RTK' }));
  const dialog = within(screen.getByRole('dialog'));
  await waitFor(() => expect(list).toHaveBeenCalledTimes(2));
  await waitFor(() => expect(dialog.getByRole('button', { name: 'Try again' })).toBeEnabled());
  expect(dialog.getByText('Could not install rtk: download failed. Try again.')).toHaveAttribute('role', 'alert');
  expect(dialog.queryByText(/installation finished/i)).not.toBeInTheDocument();
  expect(dialog.queryByText('Installation verified.', { selector: '[role="status"]' })).not.toBeInTheDocument();

  await user.click(dialog.getByRole('button', { name: 'Try again' }));
  await waitFor(() => expect(dialog.getAllByRole('status').some((node) => node.textContent === 'Installation verified.')).toBe(true));
  expect(installer.mock.calls).toEqual([['rtk'], ['rtk']]);
  expect(dialog.queryByText(/Could not install/)).not.toBeInTheDocument();
  expect(dialog.queryByRole('button', { name: 'Try again' })).not.toBeInTheDocument();
});

it('shows failed verification and retries the read without installing again', async () => {
  const list = vi.fn().mockResolvedValueOnce(ok(listing())).mockResolvedValueOnce(fail('read failed')).mockResolvedValueOnce(ok(listing(true)));
  const installer = vi.fn().mockResolvedValue(ok({ plugin: readyPlugin, installation: report('installed') }));
  installBridge(fakeBridge({ globalPlugins: list, installGlobalPlugin: installer }));
  render(<GlobalPlugins environment={environment()} />);
  const user = userEvent.setup();
  await user.click(await screen.findByRole('button', { name: 'View details for RTK' }));
  await user.click(screen.getByRole('button', { name: 'Install RTK' }));
  expect(await screen.findByText(/Installed, but the plugin could not be checked/)).toBeInTheDocument();
  await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Try again' }));
  await waitFor(() => expect(within(screen.getByRole('dialog')).getAllByRole('status').some((node) => node.textContent === 'Installation verified.')).toBe(true));
  expect(installer).toHaveBeenCalledTimes(1);
});

it('reports partial application and retries the same global choice', async () => {
  const enabled = { ...readyPlugin, enabled: true };
  const refreshed = deferred<OperationResult<GlobalPluginList>>();
  const list = vi.fn().mockResolvedValueOnce(ok(listing(true))).mockReturnValue(refreshed.promise);
  const toggle = vi.fn().mockResolvedValue(ok({ plugin: enabled, changed: true, seeded: false, reconciliation: { applied: [], failed: [], unsupported: [{ project_id: 'p', path: '/old', reason: 'Sync required' }] } }));
  installBridge(fakeBridge({ globalPlugins: list, setGlobalPluginEnabled: toggle }));
  render(<GlobalPlugins environment={environment()} />);
  const user = userEvent.setup();
  await user.click(await screen.findByRole('button', { name: 'View details for RTK' }));
  await user.click(screen.getByRole('switch'));
  expect(await screen.findByText('/old: Sync required')).toBeInTheDocument();
  const warning = screen.getByText('Some projects need attention').closest('[data-reconciliation="partial"]') as HTMLElement;
  expect(warning).toHaveAttribute('role', 'alert');
  expect(within(screen.getByRole('dialog')).queryByText(/is on for all projects/)).not.toBeInTheDocument();
  expect(screen.queryByText('Installation verified.')).not.toBeInTheDocument();
  expect(screen.getByRole('switch')).not.toBeChecked();
  await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Try again' }));
  expect(toggle.mock.calls).toEqual([['rtk', true], ['rtk', true]]);
  refreshed.resolve(ok({ ...listing(true), plugins: [enabled] }));
  await waitFor(() => expect(screen.getByRole('switch')).toBeChecked());
});

it('confirms a global toggle for all projects, not for this project', async () => {
  const off = { ...plugin, ready: true, enabled: false };
  const on = { ...off, enabled: true };
  const list = vi.fn()
    .mockResolvedValueOnce(ok({ ...listing(true), plugins: [off] }))
    .mockResolvedValueOnce(ok({ ...listing(true), plugins: [on] }))
    .mockResolvedValue(ok({ ...listing(true), plugins: [off] }));
  const toggle = vi.fn().mockImplementation((_name: string, enabled: boolean) => Promise.resolve(ok({ plugin: enabled ? on : off, changed: true, seeded: false, reconciliation: null })));
  installBridge(fakeBridge({ globalPlugins: list, setGlobalPluginEnabled: toggle }));
  render(<GlobalPlugins environment={environment()} />);
  const user = userEvent.setup();
  await user.click(await screen.findByRole('button', { name: 'View details for RTK' }));
  const confirmation = () => within(screen.getByRole('dialog')).getAllByRole('status').map((node) => node.textContent);
  await user.click(screen.getByRole('switch'));
  await waitFor(() => expect(confirmation()).toContain('RTK is on for all projects.'));
  await waitFor(() => expect(screen.getByRole('switch')).toBeChecked());
  await user.click(screen.getByRole('switch'));
  await waitFor(() => expect(confirmation()).toContain('RTK is off for all projects. Its settings are kept.'));
});

it('edits a global path field without offering a project-only picker', async () => {
  const configured = { ...plugin, ready: true, config_fields: [pluginField({ key: 'manifest', type: 'string', label: 'Manifest', picker: 'file', required: false, default: '' })], config: { manifest: '' } };
  const pickProjectPath = vi.fn();
  installBridge(fakeBridge({ globalPlugins: vi.fn().mockResolvedValue(ok({ ...listing(true), plugins: [configured] })), pickProjectPath }));
  render(<GlobalPlugins environment={environment()} />);
  const user = userEvent.setup();
  await user.click(await screen.findByRole('button', { name: 'View details for RTK' }));
  await user.type(screen.getByRole('textbox', { name: 'Manifest' }), '/tmp/config.json');
  expect(screen.getByRole('textbox', { name: 'Manifest' })).toHaveValue('/tmp/config.json');
  expect(screen.queryByRole('button', { name: /browse/i })).not.toBeInTheDocument();
  expect(pickProjectPath).not.toHaveBeenCalled();
});

it('keeps global plugins out of project cards', async () => {
  const graph = pluginView({ name: 'codegraph', title: 'CodeGraph', scope: 'project' });
  installBridge(fakeBridge({ projectPlugins: vi.fn().mockResolvedValue(ok({ project_id: 'p', plugins: [plugin, graph], invalid: [] })) }));
  render(<ProjectPlugins project={project()} environment={environment()} onDirtyChange={vi.fn()} onRunningChange={vi.fn()} />);
  expect(await screen.findByRole('button', { name: 'View details for CodeGraph' })).toBeInTheDocument();
  expect(screen.queryByRole('button', { name: 'View details for RTK' })).not.toBeInTheDocument();
});

const pt: AppLanguageState = { choice: 'pt-BR', resolved: 'pt-BR', systemLanguage: 'pt-BR', regionalLocale: 'pt-BR', enabled: true };

it('shows the success message again once a retry applies everywhere, and never beside the warning', async () => {
  const enabled = { ...readyPlugin, enabled: true };
  const list = vi.fn().mockResolvedValue(ok(listing(true)));
  const partial = { applied: [], unsupported: [], failed: [{ project_id: 'p', path: '/old', error: 'write failed' }] };
  const toggle = vi.fn()
    .mockResolvedValueOnce(ok({ plugin: enabled, changed: true, seeded: false, reconciliation: partial }))
    .mockResolvedValueOnce(ok({ plugin: enabled, changed: true, seeded: false, reconciliation: { applied: [], unsupported: [], failed: [] } }));
  installBridge(fakeBridge({ globalPlugins: list, setGlobalPluginEnabled: toggle }));
  render(<GlobalPlugins environment={environment()} />);
  const user = userEvent.setup();
  await user.click(await screen.findByRole('button', { name: 'View details for RTK' }));
  await user.click(screen.getByRole('switch'));
  const dialog = within(screen.getByRole('dialog'));
  expect(await dialog.findByText('/old: write failed')).toBeInTheDocument();
  expect(dialog.queryByText('RTK is on for all projects.')).not.toBeInTheDocument();
  await user.click(dialog.getByRole('button', { name: 'Try again' }));
  await waitFor(() => expect(dialog.getAllByRole('status').map((node) => node.textContent)).toContain('RTK is on for all projects.'));
  expect(dialog.queryByText('Some projects need attention')).not.toBeInTheDocument();
});

it('hides the requirement-ready message too once a later change is only partly applied', async () => {
  const list = vi.fn().mockResolvedValueOnce(ok(listing())).mockResolvedValue(ok(listing(true)));
  const installer = vi.fn().mockResolvedValue(ok({ plugin: readyPlugin, installation: report('installed') }));
  const toggle = vi.fn().mockResolvedValue(ok({ plugin: { ...readyPlugin, enabled: true }, changed: true, seeded: false, reconciliation: { applied: [], unsupported: [], failed: [{ project_id: 'p', path: '/old', error: 'write failed' }] } }));
  installBridge(fakeBridge({ globalPlugins: list, installGlobalPlugin: installer, setGlobalPluginEnabled: toggle }));
  render(<GlobalPlugins environment={environment()} />);
  const user = userEvent.setup();
  await user.click(await screen.findByRole('button', { name: 'View details for RTK' }));
  await user.click(screen.getByRole('button', { name: 'Install RTK' }));
  const dialog = within(screen.getByRole('dialog'));
  expect(await dialog.findByText('rtk is ready.')).toBeInTheDocument();
  await waitFor(() => expect(dialog.getByRole('switch')).toBeEnabled());
  await user.click(dialog.getByRole('switch'));
  expect(await dialog.findByText('/old: write failed')).toBeInTheDocument();
  expect(dialog.queryByText('rtk is ready.')).not.toBeInTheDocument();
  expect(dialog.queryByText('Installation verified.')).not.toBeInTheDocument();
});

describe('a saved global setting', () => {
  const withField = { ...readyPlugin, config_fields: [pluginField({ key: 'auto_refresh', type: 'boolean', label: 'Refresh at session end', required: false, default: false, placeholder: null, help: null })], config: { auto_refresh: false } };
  type Update = (name: string, changes: readonly PluginConfigChange[]) => Promise<OperationResult<PluginConfigUpdateReport>>;
  const open = async (updateGlobalPluginConfig: Update, language?: AppLanguageState) => {
    installBridge(fakeBridge({ globalPlugins: vi.fn().mockResolvedValue(ok({ ...listing(true), plugins: [withField] })), updateGlobalPluginConfig }));
    const screenNode = <GlobalPlugins environment={environment()} />;
    render(language === undefined ? screenNode : <LanguageProvider initial={language} subscribe={() => () => undefined}>{screenNode}</LanguageProvider>);
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: /RTK/ }));
    await user.click(within(screen.getByRole('dialog')).getByRole('switch', { name: /Refresh at session end|Atualizar/ }));
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: /Save changes|Salvar/ }));
    return screen.getByRole('dialog');
  };
  const saved: Update = (_name, changes) => Promise.resolve(ok({ applied: [...changes], failed: null }));

  it('says it applies to this machine, not to this project', async () => {
    const dialog = within(await open(saved));
    expect(await dialog.findByText('Saved 1 change for this machine. It applies to every bound project here.')).toBeInTheDocument();
    expect(dialog.queryByText(/this project/)).not.toBeInTheDocument();
  });

  it('says it in Portuguese too', async () => {
    const t = createTranslator('pt-BR');
    const dialog = within(await open(saved, pt));
    expect(await dialog.findByText(t('integrations.common.globalSavedOne', { count: 1 }))).toBeInTheDocument();
    expect(dialog.queryByText(/neste projeto/)).not.toBeInTheDocument();
  });

  it('shows the reconciliation warning instead of the saved confirmation when a project could not take it', async () => {
    const partial: Update = (_name, changes) => Promise.resolve(ok({ applied: [...changes], failed: null, reconciliation: { applied: [], unsupported: [], failed: [{ project_id: 'p', path: '/old', error: 'write failed' }] } }));
    const dialog = within(await open(partial));
    expect(await dialog.findByText('/old: write failed')).toBeInTheDocument();
    expect(dialog.queryByText(/Saved 1 change/)).not.toBeInTheDocument();
  });
});

it('translates a manifest link label when the catalog has it and keeps the manifest label otherwise', async () => {
  const linked = { ...readyPlugin, links: [
    { kind: 'reference' as const, label: 'RTK installation', url: 'https://example.test/install' },
    { kind: 'documentation' as const, label: 'Some brand new page', url: 'https://example.test/new' },
  ] };
  installBridge(fakeBridge({ globalPlugins: vi.fn().mockResolvedValue(ok({ ...listing(true), plugins: [linked] })) }));
  render(<LanguageProvider initial={pt} subscribe={() => () => undefined}><GlobalPlugins environment={environment()} /></LanguageProvider>);
  const user = userEvent.setup();
  await user.click(await screen.findByRole('button', { name: /RTK/ }));
  const dialog = within(screen.getByRole('dialog'));
  expect(dialog.getByRole('button', { name: 'Instalação do RTK' })).toBeInTheDocument();
  expect(dialog.getByRole('button', { name: 'Some brand new page' })).toBeInTheDocument();
  expect(dialog.queryByRole('button', { name: 'RTK installation' })).not.toBeInTheDocument();
});

it('words the PATH notice in Portuguese with the folder name only', async () => {
  const t = createTranslator('pt-BR');
  const installer = vi.fn().mockResolvedValue(ok({ plugin: readyPlugin, installation: { ...report('installed'), on_path: false } }));
  installBridge(fakeBridge({ globalPlugins: vi.fn().mockResolvedValueOnce(ok(listing())).mockResolvedValue(ok(listing(true))), installGlobalPlugin: installer }));
  render(<LanguageProvider initial={pt} subscribe={() => () => undefined}><GlobalPlugins environment={environment()} /></LanguageProvider>);
  const user = userEvent.setup();
  await user.click(await screen.findByRole('button', { name: t('integrations.plugin.openDetails', { title: 'RTK' }) }));
  await user.click(screen.getByRole('button', { name: 'Install RTK' }));
  expect(await screen.findByText('Adicione a pasta bin ao seu PATH para usar esta ferramenta.')).toBeInTheDocument();
});

it('nests categories and card titles under the page title', async () => {
  installBridge(fakeBridge({ globalPlugins: vi.fn().mockResolvedValue(ok(listing())) }));
  render(<GlobalPlugins environment={environment()} />);
  expect(await screen.findByRole('heading', { level: 4, name: 'RTK' })).toBeInTheDocument();
  expect(screen.getByRole('heading', { level: 3 })).toBeInTheDocument();
});

it('keeps the page header while the list loads and after it fails', async () => {
  const pending = deferred<OperationResult<GlobalPluginList>>();
  installBridge(fakeBridge({ globalPlugins: vi.fn().mockReturnValueOnce(pending.promise) }));
  render(<GlobalPlugins environment={environment()} />);
  expect(screen.getByRole('heading', { level: 2, name: 'Plugins' })).toBeInTheDocument();
  pending.resolve(fail('the store is locked'));
  expect(await screen.findByText(/the store is locked/)).toBeInTheDocument();
  expect(screen.getByRole('region', { name: 'Plugins' })).toHaveTextContent('the store is locked');
});
