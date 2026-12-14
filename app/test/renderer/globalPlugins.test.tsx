// @vitest-environment jsdom
import './setup.js';
import '@testing-library/jest-dom/vitest';
import { cleanup, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, expect, it, vi } from 'vitest';
import { GlobalPlugins } from '../../src/renderer/screens/GlobalPlugins.js';
import { ProjectPlugins } from '../../src/renderer/screens/ProjectPlugins.js';
import type { GlobalPluginList, OperationResult, ToolsReport } from '../../src/shared/api.js';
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
  expect(screen.getByText('Add /home/u/.local/bin to your PATH to use them.')).toBeInTheDocument();
  expect(list).toHaveBeenCalledTimes(2);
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
