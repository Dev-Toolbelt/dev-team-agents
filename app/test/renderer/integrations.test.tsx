// @vitest-environment jsdom
/**
 * The Integrations screens. Generic like the Plugins tests: every assertion is about what an
 * `IntegrationView` makes the screen do. What must never happen: a token shown or kept after a
 * submit, a write without an explicit Save, a destructive action without a confirm, or a write
 * button live while the environment withholds its command.
 */
import './setup.js';
import '@testing-library/jest-dom/vitest';

import { cleanup, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import type { IntegrationField, IntegrationPrepareReport, IntegrationView, OperationResult } from '../../src/shared/api.js';
import { Integrations } from '../../src/renderer/screens/Integrations.js';
import { ProjectIntegrations } from '../../src/renderer/screens/ProjectIntegrations.js';
import { ProjectSettings } from '../../src/renderer/screens/ProjectSettings.js';
import { environment, fail, fakeBridge, installBridge, ok, project } from './support.js';

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const FIELDS: IntegrationField[] = [
  { key: 'api_url', scope: 'account', type: 'string', label: 'API URL', help: null, required: true, default: 'https://api.github.com', placeholder: null, options: [], resource: null, visible_when: null, binds_token: true },
  { key: 'deployment', scope: 'account', type: 'enum', label: 'Deployment', help: null, required: false, default: 'cloud', placeholder: null, options: [{ value: 'cloud', label: 'Cloud' }, { value: 'data_center', label: 'Data Center' }], resource: null, visible_when: null, binds_token: false },
  { key: 'email', scope: 'account', type: 'string', label: 'Email', help: null, required: true, default: null, placeholder: null, options: [], resource: null, visible_when: { key: 'deployment', equals: 'cloud' }, binds_token: false },
  { key: 'repository', scope: 'project', type: 'string', label: 'Repository', help: null, required: false, default: null, placeholder: 'owner/name', options: [], resource: 'repos', visible_when: null, binds_token: false, prepare: false },
];

function view(overrides: Partial<IntegrationView> = {}): IntegrationView {
  return {
    name: 'github',
    title: 'GitHub',
    description: 'Issues and pull requests.',
    homepage: null,
    auth: { kind: 'token', label: 'Personal access token', help: null, has_token: true, stale: false, backend: 'keychain' },
    fields: FIELDS,
    account: { api_url: 'https://api.github.com', email: 'me@example.com' },
    project: { repository: 'acme/app' },
    project_problem: null,
    detected: {},
    connected: true,
    project_configured: true,
    status: { state: 'connected', checked_at: '2026-09-30T12:00:00Z', summary: 'Signed in as octocat', facts: [{ label: 'Account', value: 'octocat', tone: 'positive' }] },
    ...overrides,
  };
}

const listOf = (views: IntegrationView[], projectId: string | null = null) => ok({ project_id: projectId, integrations: views });
const testOf = (overrides: Partial<{ ok: boolean; summary: string }> = {}) => ({ ok: true, state: 'connected', summary: 'Signed in as octocat', facts: [], checked_at: '2026-09-30T12:05:00Z', ...overrides });

const card = () => screen.getByRole('region', { name: 'GitHub' });
async function expand() {
  await userEvent.setup().click(await screen.findByRole('button', { name: 'Open GitHub settings' }));
}

async function openAccount(overrides: Parameters<typeof fakeBridge>[0] = {}, env = environment()) {
  const bridge = fakeBridge({ integrationList: vi.fn(() => Promise.resolve(listOf([view()]))), ...overrides });
  installBridge(bridge);
  render(<Integrations environment={env} />);
  await screen.findByRole('heading', { name: 'GitHub' });
  await expand();
  return { bridge, user: userEvent.setup() };
}

async function openProject(overrides: Parameters<typeof fakeBridge>[0] = {}, v: IntegrationView = view(), env = environment(), onConnect = vi.fn()) {
  const bridge = fakeBridge({ integrationList: vi.fn(() => Promise.resolve(listOf([v], 'proj-1'))), ...overrides });
  installBridge(bridge);
  render(<ProjectIntegrations project={project()} environment={env} onDirtyChange={vi.fn()} onRunningChange={vi.fn()} onConnectAccount={onConnect} />);
  await screen.findByRole('heading', { name: 'GitHub' });
  await expand();
  return { bridge, user: userEvent.setup(), onConnect };
}

const withheldEnv = (...commands: string[]) => environment({ withheld: commands.map((command) => ({ command, reason: 'CLI too old' })) });

describe('the standing badge', () => {
  it.each<[string, Partial<IntegrationView>, string]>([
    ['not connected', { connected: false, auth: { kind: 'token', label: 'T', help: null, has_token: false, stale: false, backend: null }, status: { state: 'not_connected', checked_at: null, summary: '', facts: [] } }, 'Not connected'],
    ['connected', {}, 'Connected'],
    ['invalid token', { status: { state: 'invalid_token', checked_at: null, summary: 'Bad token', facts: [] } }, 'Invalid token'],
    ['rate limited', { status: { state: 'rate_limited', checked_at: null, summary: 'Slow down', facts: [] } }, 'Rate limited'],
    ['unreachable', { status: { state: 'unreachable', checked_at: null, summary: 'No route', facts: [] } }, 'Unreachable'],
    ['unknown but connected', { status: { state: 'unknown', checked_at: null, summary: '', facts: [] } }, 'Not tested'],
  ])('leads with the right badge for %s', async (_name, overrides, label) => {
    installBridge(fakeBridge({ integrationList: vi.fn(() => Promise.resolve(listOf([view(overrides)]))) }));
    render(<Integrations environment={environment()} />);
    await screen.findByRole('heading', { name: 'GitHub' });
    expect(within(card()).getByText(label, { selector: '[data-slot="badge"]' })).toBeInTheDocument();
  });
});

describe('account mode', () => {
  it('never pre-fills the token: a stored one is a fact with Replace and Remove', async () => {
    await openAccount();
    expect(screen.getByText('Stored in keychain')).toBeInTheDocument();
    expect(screen.queryByLabelText('Personal access token')).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Replace/ })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Remove/ })).toBeInTheDocument();
  });

  it('offers an empty password input when nothing is stored', async () => {
    await openAccount({ integrationList: vi.fn(() => Promise.resolve(listOf([view({ connected: false, auth: { kind: 'token', label: 'Personal access token', help: null, has_token: false, stale: false, backend: null } })]))) });
    const input = screen.getByLabelText('Personal access token');
    expect(input).toHaveAttribute('type', 'password');
    expect(input).toHaveValue('');
  });

  it('connects with the typed token and clears it from the input right after', async () => {
    let release: (value: unknown) => void = () => undefined;
    const connect = vi.fn(() => new Promise((resolve) => { release = resolve; }));
    const { user } = await openAccount({
      integrationList: vi.fn(() => Promise.resolve(listOf([view({ connected: false, auth: { kind: 'token', label: 'Personal access token', help: null, has_token: false, stale: false, backend: null } })]))),
      integrationConnect: connect as never,
    });
    await user.type(screen.getByLabelText('Personal access token'), 'ghp_secret');
    await user.click(screen.getByRole('button', { name: 'Save changes' }));
    expect(connect).toHaveBeenCalledWith('github', {}, 'ghp_secret', null);
    // Cleared while the call is still in flight, not after it lands.
    expect(document.body.innerHTML).not.toContain('ghp_secret');
    release(ok({ integration: view(), test: testOf(), warning: null }));
    expect(await screen.findByText('Signed in as octocat', { selector: '[role="status"]' })).toBeInTheDocument();
    expect(document.body.innerHTML).not.toContain('ghp_secret');
  });

  it('clears the token even when the connect fails', async () => {
    const connect = vi.fn(() => Promise.resolve(fail('bad thing')));
    const { user } = await openAccount({ integrationConnect: connect });
    await user.click(screen.getByRole('button', { name: /Replace/ }));
    await user.type(screen.getByLabelText('Personal access token'), 'ghp_again');
    await user.click(screen.getByRole('button', { name: 'Save changes' }));
    expect(await screen.findByText('bad thing')).toBeInTheDocument();
    expect(document.body.innerHTML).not.toContain('ghp_again');
  });

  it('sends a null token and no fields when only the token store is untouched', async () => {
    const connect = vi.fn(() => Promise.resolve(ok({ integration: view({ connected: false, auth: { kind: 'token', label: 'T', help: null, has_token: false, stale: false, backend: null } }), test: testOf(), warning: null })));
    const { user } = await openAccount({ integrationConnect: connect, integrationList: vi.fn(() => Promise.resolve(listOf([view({ connected: false, auth: { kind: 'token', label: 'Personal access token', help: null, has_token: false, stale: false, backend: null } })]))) });
    await user.type(screen.getByLabelText('Personal access token'), 'ghp_x');
    await user.click(screen.getByRole('button', { name: 'Save changes' }));
    expect(connect).toHaveBeenCalledWith('github', {}, 'ghp_x', null);
  });

  it('requires re-entering the token before the address can be changed', async () => {
    const connect = vi.fn(() => Promise.resolve(ok({ integration: view(), test: testOf(), warning: null })));
    const { user } = await openAccount({ integrationConnect: connect });
    const url = screen.getByLabelText(/API URL/);
    await user.clear(url);
    await user.type(url, 'https://ghe.example/api/v3');
    expect(screen.getAllByText('Changing the address requires re-entering the token').length).toBeGreaterThan(0);
    expect(screen.getByRole('button', { name: 'Save changes' })).toBeDisabled();

    await user.click(screen.getByRole('button', { name: /Replace/ }));
    await user.type(screen.getByLabelText('Personal access token'), 'ghp_new');
    expect(screen.queryByText('Changing the address requires re-entering the token')).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Save changes' }));
    expect(connect).toHaveBeenCalledWith('github', { api_url: 'https://ghe.example/api/v3' }, 'ghp_new', null);
  });

  it('saves a field that does not bind the token without asking for it again', async () => {
    const connect = vi.fn(() => Promise.resolve(ok({ integration: view(), test: testOf(), warning: null })));
    const { user } = await openAccount({ integrationConnect: connect });
    const email = screen.getByLabelText(/Email/);
    await user.clear(email);
    await user.type(email, 'other@example.com');
    expect(screen.queryByText('Changing the address requires re-entering the token')).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Save changes' }));
    expect(connect).toHaveBeenCalledWith('github', { email: 'other@example.com' }, null, null);
  });

  it('shows the warning a connect returns when the token went to the unencrypted store', async () => {
    const fresh = view({ connected: false, auth: { kind: 'token', label: 'Personal access token', help: null, has_token: false, stale: false, backend: null } });
    const connect = vi.fn(() => Promise.resolve(ok({ integration: view(), test: testOf(), warning: 'the token is in a mode-600 file' })));
    const { user } = await openAccount({ integrationConnect: connect, integrationList: vi.fn(() => Promise.resolve(listOf([fresh]))) });
    await user.type(screen.getByLabelText('Personal access token'), 'ghp_fresh');
    await user.click(screen.getByRole('button', { name: 'Save changes' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('the token is in a mode-600 file');
  });

  it('shows a stale token as a standing badge, offers the token input and blocks Save until one is typed', async () => {
    const stale = view({ connected: false, auth: { kind: 'token', label: 'Personal access token', help: null, has_token: true, stale: true, backend: 'keychain' }, status: { state: 'not_connected', checked_at: null, summary: '', facts: [] } });
    const connect = vi.fn(() => Promise.resolve(ok({ integration: view(), test: testOf(), warning: null })));
    const { user } = await openAccount({ integrationConnect: connect, integrationList: vi.fn(() => Promise.resolve(listOf([stale]))) });
    expect(within(card()).getByText('Token needs reconnecting', { selector: '[data-slot="badge"]' })).toBeInTheDocument();
    expect(screen.getByLabelText('Personal access token')).toHaveAttribute('type', 'password');
    expect(screen.queryByRole('button', { name: /Keep the stored token/ })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Save changes' })).not.toBeInTheDocument();
    await user.type(screen.getByLabelText('Personal access token'), 'ghp_fresh');
    await user.click(screen.getByRole('button', { name: 'Save changes' }));
    expect(connect).toHaveBeenCalledWith('github', {}, 'ghp_fresh', null);
  });

  it('says "Settings saved." when the connect succeeded but the test failed', async () => {
    const connect = vi.fn(() => Promise.resolve(ok({ integration: view(), test: testOf({ ok: false, summary: 'Token rejected' }), warning: null })));
    const { user } = await openAccount({ integrationConnect: connect });
    await user.click(screen.getByRole('button', { name: /Replace/ }));
    await user.type(screen.getByLabelText('Personal access token'), 'ghp_bad');
    await user.click(screen.getByRole('button', { name: 'Save changes' }));
    expect((await screen.findAllByText('Settings saved.')).length).toBeGreaterThan(0);
    expect(screen.queryByText(/Connected settings saved/)).not.toBeInTheDocument();
    expect(screen.getByText('Token rejected')).toBeInTheDocument();
  });

  it('formats the last check in the reader\'s locale and keeps the ISO value in the element', async () => {
    await openAccount();
    const time = screen.getByRole('dialog', { name: 'GitHub' }).querySelector('time');
    expect(time).not.toBeNull();
    expect(time?.getAttribute('datetime')).toBe('2026-09-30T12:00:00Z');
    expect(time?.getAttribute('title')).toBe('2026-09-30T12:00:00Z');
    expect(time?.textContent).not.toContain('2026-09-30T12:00:00Z');
    expect(time?.textContent).toMatch(/2026/);
  });

  it('honours visible_when and blocks a blank required field', async () => {
    const { user } = await openAccount();
    expect(screen.getByLabelText(/Email/)).toBeInTheDocument();
    await user.selectOptions(screen.getByLabelText('Deployment'), 'data_center');
    expect(screen.queryByLabelText(/Email/)).not.toBeInTheDocument();
    await user.selectOptions(screen.getByLabelText('Deployment'), 'cloud');
    await user.clear(screen.getByLabelText(/Email/));
    expect(screen.getByText('This is required.')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Save changes' })).toBeDisabled();
  });

  it('tests the connection and shows the result', async () => {
    const test = vi.fn(() => Promise.resolve(ok({ integration: view(), test: testOf({ summary: 'Token works' }), warning: null })));
    const { user } = await openAccount({ integrationTest: test });
    await user.click(screen.getByRole('button', { name: 'Test connection' }));
    expect(test).toHaveBeenCalledWith('github', null);
    expect(await screen.findByText('Token works')).toBeInTheDocument();
  });

  it('asks before disconnecting, and Keep connected writes nothing', async () => {
    const disconnect = vi.fn(() => Promise.resolve(ok({ integration: view({ connected: false, auth: { kind: 'token', label: 'T', help: null, has_token: false, stale: false, backend: null }, status: { state: 'not_connected', checked_at: null, summary: '', facts: [] } }), changed: true })));
    const { user } = await openAccount({ integrationDisconnect: disconnect });
    await user.click(screen.getByRole('button', { name: 'Disconnect' }));
    const dialog = await screen.findByRole('dialog');
    await user.click(within(dialog).getByRole('button', { name: 'Keep connected' }));
    expect(disconnect).not.toHaveBeenCalled();

    await user.click(screen.getByRole('button', { name: 'Disconnect' }));
    await user.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Disconnect' }));
    expect(disconnect).toHaveBeenCalledWith('github', false);
    await waitFor(() => expect(within(card()).getByText('Not connected', { selector: '[data-slot="badge"]' })).toBeInTheDocument());
  });

  it('disables every write button the environment withholds', async () => {
    await openAccount({}, withheldEnv('integration connect', 'integration disconnect', 'integration test'));
    expect(screen.getByRole('button', { name: 'Test connection' })).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Disconnect' })).toBeDisabled();
    const user = userEvent.setup();
    await user.type(screen.getByLabelText(/API URL/), 'x');
    expect(screen.getByRole('button', { name: 'Save changes' })).toBeDisabled();
  });

  it('reports a failed list with a retry', async () => {
    installBridge(fakeBridge({ integrationList: vi.fn(() => Promise.resolve(fail('list exploded'))) }));
    render(<Integrations environment={environment()} />);
    expect(await screen.findByText('list exploded')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Try again' })).toBeInTheDocument();
  });
});

describe('project mode', () => {
  it('asks for the project list, shows only project fields and leaves the account read-only', async () => {
    const { bridge } = await openProject();
    expect(bridge.integrationList).toHaveBeenCalledWith('proj-1');
    expect(screen.getByText('acme/app')).toBeInTheDocument();
    expect(screen.queryByRole('textbox')).not.toBeInTheDocument();
    expect(screen.queryByLabelText(/API URL/)).not.toBeInTheDocument();
    expect(screen.queryByLabelText('Personal access token')).not.toBeInTheDocument();
    expect(screen.getByText('Signed in as octocat', { selector: '[data-slot="badge"]' })).toBeInTheDocument();
  });

  it('keeps the sign-in summary plain text when the last test did not pass', async () => {
    await openProject({}, view({ status: { state: 'unreachable', checked_at: null, summary: 'No route', facts: [] } }));
    expect(screen.getByText('No route').tagName).toBe('P');
  });

  it('names the chosen option instead of its id, and picks from a compact list only', async () => {
    const zones = vi.fn(() => Promise.resolve(ok({ items: [{ value: 'z1', label: 'example.com' }, { value: 'z2', label: 'other.dev' }], truncated: false })));
    const { user } = await openProject({ integrationResources: zones }, view({ project: { repository: 'z1' } }));
    expect(await screen.findByText('example.com')).toBeInTheDocument();
    expect(screen.queryByText('z1')).not.toBeInTheDocument();
    expect(screen.queryByRole('combobox')).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Load options' }));
    const select = screen.getByRole('combobox', { name: 'Repository' });
    expect(select).toHaveValue('z1');
    expect(select).toHaveClass('sm:w-80');
    await user.selectOptions(select, 'z2');
    expect(screen.getByText('other.dev', { selector: 'p' })).toBeInTheDocument();
    expect(zones).toHaveBeenCalledTimes(1);
  });

  it('labels the chosen value by its field before the list is open', async () => {
    await openProject();
    expect(screen.getByRole('group', { name: 'Repository' })).toHaveTextContent('acme/app');
  });

  it('offers Load options again after a failed load, and the retry fills the list', async () => {
    const resources = vi
      .fn()
      .mockResolvedValueOnce(fail('no network'))
      .mockResolvedValueOnce(fail('no network'))
      .mockResolvedValue(ok({ items: [{ value: 'acme/app', label: 'acme/app' }], truncated: false }));
    const { user } = await openProject({ integrationResources: resources });
    await waitFor(() => expect(resources).toHaveBeenCalledTimes(1));
    await user.click(screen.getByRole('button', { name: 'Load options' }));
    expect(await screen.findByText('no network')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Load options' }));
    expect(await screen.findByRole('combobox', { name: 'Repository' })).toHaveValue('acme/app');
  });

  it('keeps the sign-in summary plain text while the token needs reconnecting', async () => {
    const stale = view({ auth: { kind: 'token', label: 'T', help: null, has_token: true, stale: true, backend: 'keychain' } });
    await openProject({}, stale);
    expect(screen.getByText('Signed in as octocat').tagName).toBe('P');
  });

  it('says the name needs a connected account instead of loading options', async () => {
    const resources = vi.fn(() => Promise.resolve(ok({ items: [], truncated: false })));
    const stale = view({ connected: false, auth: { kind: 'token', label: 'T', help: null, has_token: true, stale: true, backend: 'keychain' } });
    await openProject({ integrationResources: resources }, stale);
    expect(screen.getByText(/connect the account to see its name/)).toBeInTheDocument();
    expect(resources).not.toHaveBeenCalled();
  });

  it('shows the saved value itself when the options cannot name it', async () => {
    await openProject({ integrationResources: vi.fn(() => Promise.resolve(fail('no network'))) });
    expect(screen.getByText('acme/app')).toBeInTheDocument();
    expect(screen.queryByText('no network')).not.toBeInTheDocument();
  });

  it('identifies the GitHub account on one line — signed in and name — and nothing else', async () => {
    const facts = [
      { label: 'Account', value: 'octocat', tone: 'positive' as const },
      { label: 'Name', value: 'The Octocat', tone: null },
      { label: 'Token scopes', value: 'repo', tone: null },
      { label: 'Rate limit', value: '4999 / 5000 remaining', tone: 'neutral' as const },
    ];
    await openProject({}, view({ status: { state: 'connected', checked_at: '2026-09-30T12:00:00Z', summary: 'Signed in as octocat', facts } }));
    const readout = screen.getByText('Signed in as octocat').closest('[data-layout="inline"]') as HTMLElement;
    expect(within(readout).getByText('The Octocat')).toBeInTheDocument();
    for (const gone of ['Token scopes', 'Rate limit', 'Account']) expect(within(readout).queryByText(gone)).not.toBeInTheDocument();
    expect(screen.queryByText(/Last checked/)).not.toBeInTheDocument();
    expect(screen.queryByText(/connected once, in the Integrations tab/)).not.toBeInTheDocument();
  });

  it('keeps the Jira account, email and sign-in on one line, without the site', async () => {
    const facts = [
      { label: 'Account', value: 'Ada Lovelace', tone: 'positive' as const },
      { label: 'Email', value: 'ada@example.com', tone: null },
      { label: 'Site', value: 'https://acme.atlassian.net', tone: null },
    ];
    await openProject({}, view({ name: 'jira', title: 'GitHub', status: { state: 'connected', checked_at: null, summary: 'Signed in as Ada Lovelace', facts } }));
    const readout = screen.getByText('Signed in as Ada Lovelace').closest('[data-layout="inline"]') as HTMLElement;
    expect(within(readout).getByText('ada@example.com')).toBeInTheDocument();
    expect(within(readout).getByText('Account')).toBeInTheDocument();
    expect(within(readout).queryByText('Site')).not.toBeInTheDocument();
  });

  it('has no Project settings heading, and puts each field under its label', async () => {
    await openProject();
    expect(screen.queryByRole('heading', { name: 'Project settings' })).not.toBeInTheDocument();
    expect(screen.queryByText(/committed to the repository and apply to everyone/)).not.toBeInTheDocument();
    expect(screen.getByText('acme/app').closest('[data-layout]')).toHaveAttribute('data-layout', 'stacked');
  });

  it('saves a project field through config set, and unsets it when cleared', async () => {
    const set = vi.fn(() => Promise.resolve(ok({ integration: view({ project: { repository: 'acme/other' } }), key: 'repository' })));
    const unset = vi.fn(() => Promise.resolve(ok({ integration: view({ project: {} }), key: 'repository', removed: true })));
    const resources = vi.fn(() => Promise.resolve(ok({ items: [{ value: 'acme/app', label: 'acme/app' }, { value: 'acme/other', label: 'acme/other' }], truncated: false })));
    const { user } = await openProject({ integrationConfigSet: set, integrationConfigUnset: unset, integrationResources: resources });
    await user.click(screen.getByRole('button', { name: 'Load options' }));
    await user.selectOptions(screen.getByRole('combobox', { name: 'Repository' }), 'acme/other');
    expect(set).not.toHaveBeenCalled();
    await user.click(screen.getByRole('button', { name: 'Save changes' }));
    expect(set).toHaveBeenCalledWith('github', 'repository', 'acme/other', 'proj-1');
    await waitFor(() => expect(screen.getByRole('combobox', { name: 'Repository' })).toHaveValue('acme/other'));

    await user.click(screen.getByRole('button', { name: 'Clear Repository' }));
    expect(screen.getByText('Nothing selected')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Save changes' }));
    expect(unset).toHaveBeenCalledWith('github', 'repository', 'proj-1');
  });

  it('[spec:github-project-sync#S14] prepares a declared GitHub repository on its initial save, keeps the view unchanged until success, and then permits sync again', async () => {
    let release: (result: OperationResult<IntegrationPrepareReport>) => void = () => undefined;
    const preparing = vi.fn(() => new Promise<OperationResult<IntegrationPrepareReport>>((resolve) => { release = resolve; }));
    const preparable = view({ fields: FIELDS.map((field) => field.key === 'repository' ? { ...field, resource: null, prepare: true } : field), project: {} });
    const { user } = await openProject({ integrationPrepare: preparing }, preparable);
    await user.type(screen.getByLabelText('Repository'), 'acme/app');
    await user.click(screen.getByRole('button', { name: 'Save changes' }));
    expect(preparing).toHaveBeenCalledWith('github', 'repository', 'acme/app', 'proj-1');
    expect(screen.getByRole('button', { name: 'Preparing…' })).toBeDisabled();
    expect(screen.queryByText('Repository synchronized and ready to use.')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Sync repository' })).not.toBeInTheDocument();
    release(ok({ integration: view({ fields: preparable.fields, project: { repository: 'acme/app' } }), preparation: { repository: 'acme/app', default_branch: 'main', active_branch: 'main', phases: [] } }));
    expect(await screen.findByText('Repository synchronized and ready to use.')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Sync repository' }));
    expect(preparing).toHaveBeenCalledTimes(2);
  });

  it('[spec:github-project-sync#S15] withholds legacy GitHub repository descriptors that do not declare preparation capability', async () => {
    const legacy = view({ fields: FIELDS.map((field) => field.key === 'repository' ? Object.fromEntries(Object.entries(field).filter(([key]) => key !== 'prepare')) as IntegrationField : field) });
    await openProject({}, legacy);
    expect(screen.getByRole('button', { name: 'Sync repository' })).toBeDisabled();
  });

  it('shows a safe conflict reason and bounded affected paths when synchronization fails', async () => {
    const preparable = view({ fields: FIELDS.map((field) => field.key === 'repository' ? { ...field, prepare: true } : field) });
    const { user } = await openProject({ integrationPrepare: vi.fn(() => Promise.resolve(fail('Repository already has uncommitted changes. Resolve the conflict and retry.', { kind: 'conflict', reason: 'dirty_worktree', details: { paths: ['README.md', 'src/local.ts', ...Array.from({ length: 6 }, (_, index) => `extra-${index}.txt`)] } }))) }, preparable);
    await user.click(screen.getByRole('button', { name: 'Sync repository' }));
    expect(await screen.findByText(/Resolve the conflict and retry/)).toBeInTheDocument();
    expect(screen.getByText('Commit, stash, or discard the local changes, then try again.')).toBeInTheDocument();
    expect(screen.getByText('Affected paths:')).toBeInTheDocument();
    expect(screen.getByText('README.md')).toBeInTheDocument();
    expect(screen.queryByText('extra-5.txt')).not.toBeInTheDocument();
  });

  it.each([
    ['disconnected', view({ connected: false, auth: { kind: 'token', label: 'T', help: null, has_token: false, stale: false, backend: null } })],
    ['stale', view({ auth: { kind: 'token', label: 'T', help: null, has_token: true, stale: true, backend: 'keychain' } })],
  ])('withholds initial save and repeat synchronization while the GitHub account is %s', async (_state, unavailable) => {
    const preparable = view({ ...unavailable, fields: FIELDS.map((field) => field.key === 'repository' ? { ...field, prepare: true } : field), project: {} });
    await openProject({}, preparable);
    expect(screen.getByRole('button', { name: 'Load options' })).toBeDisabled();
    expect(screen.getByText(/Connect it in the Integrations tab first/)).toBeInTheDocument();

    cleanup();
    await openProject({}, view({ ...unavailable, fields: preparable.fields, project: { repository: 'acme/app' } }));
    expect(screen.getByRole('button', { name: 'Sync repository' })).toBeDisabled();
  });

  it('[spec:github-project-sync#S15] withholds synchronization when an older CLI does not advertise the command', async () => {
    const preparable = view({ fields: FIELDS.map((field) => field.key === 'repository' ? { ...field, prepare: true } : field) });
    await openProject({}, preparable, withheldEnv('integration prepare'));
    expect(screen.getByRole('button', { name: 'Sync repository' })).toBeDisabled();
  });

  it('[spec:github-project-sync#S14] shows an actionable conflict when the initial save cannot prepare, and never shows the persisted integration view', async () => {
    const conflict = fail('Repository already has uncommitted changes. Resolve the conflict and retry.', { kind: 'conflict', reason: 'dirty_worktree', details: { paths: ['README.md'] } });
    const preparing = vi.fn(() => Promise.resolve(conflict));
    const preparable = view({ fields: FIELDS.map((field) => field.key === 'repository' ? { ...field, resource: null, prepare: true } : field), project: {} });
    const { user } = await openProject({ integrationPrepare: preparing }, preparable);
    await user.type(screen.getByLabelText('Repository'), 'acme/app');
    await user.click(screen.getByRole('button', { name: 'Save changes' }));
    expect(preparing).toHaveBeenCalledWith('github', 'repository', 'acme/app', 'proj-1');
    expect(await screen.findByText(/Resolve the conflict and retry/)).toBeInTheDocument();
    expect(screen.getByText('Commit, stash, or discard the local changes, then try again.')).toBeInTheDocument();
    expect(screen.getByText('README.md')).toBeInTheDocument();
    expect(screen.queryByText('Repository synchronized and ready to use.')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Sync repository' })).not.toBeInTheDocument();
    expect(screen.getByLabelText('Repository')).toHaveValue('acme/app');
    expect(screen.getByRole('button', { name: 'Save changes' })).toBeEnabled();
  });

  it('[spec:github-project-sync#S15] withholds the preparing save with its capability explanation when the CLI does not advertise preparation', async () => {
    const preparable = view({ fields: FIELDS.map((field) => field.key === 'repository' ? { ...field, resource: null, prepare: true } : field), project: {} });
    const prepare = vi.fn();
    const { user } = await openProject({ integrationPrepare: prepare }, preparable, withheldEnv('integration prepare'));
    await user.type(screen.getByLabelText('Repository'), 'acme/app');
    const save = screen.getByRole('button', { name: 'Save changes' });
    expect(save).toBeDisabled();
    await user.hover(save.parentElement as HTMLElement);
    expect(await screen.findAllByText('Withheld: CLI too old')).not.toHaveLength(0);
    expect(prepare).not.toHaveBeenCalled();
  });

  it('[spec:github-project-sync#S15] withholds the save of a legacy repository descriptor with its update explanation', async () => {
    const legacy = view({ fields: FIELDS.map((field) => field.key === 'repository' ? Object.fromEntries(Object.entries({ ...field, resource: null }).filter(([key]) => key !== 'prepare')) as unknown as IntegrationField : field), project: {} });
    const { user } = await openProject({}, legacy);
    await user.type(screen.getByLabelText('Repository'), 'acme/app');
    const save = screen.getByRole('button', { name: 'Save changes' });
    expect(save).toBeDisabled();
    await user.hover(save.parentElement as HTMLElement);
    expect(await screen.findAllByText(/Update dev-team-agents before saving this repository/)).not.toHaveLength(0);
  });

  it('says why the committed binding reads as empty when it cannot be parsed', async () => {
    await openProject({ integrationList: vi.fn(() => Promise.resolve(listOf([view({ project: {}, project_problem: 'bad JSON' })], 'proj-1'))) });
    expect(screen.getByText(/could not be read, so it is treated as empty: bad JSON/)).toBeInTheDocument();
  });

  it('keeps Load options disabled while the account token needs reconnecting', async () => {
    const stale = view({ connected: false, auth: { kind: 'token', label: 'Personal access token', help: null, has_token: true, stale: true, backend: 'keychain' } });
    await openProject({ integrationList: vi.fn(() => Promise.resolve(listOf([stale], 'proj-1'))) });
    expect(screen.getByRole('button', { name: 'Load options' })).toBeDisabled();
  });

  it('loads options for a resource field and fills the draft from the pick', async () => {
    const resources = vi.fn(() => Promise.resolve(ok({ items: [{ value: 'acme/api', label: 'acme/api' }, { value: 'acme/web', label: 'acme/web' }], truncated: true })));
    const { user } = await openProject({ integrationResources: resources });
    await user.click(screen.getByRole('button', { name: 'Load options' }));
    expect(resources).toHaveBeenCalledWith('github', 'repos', 'proj-1');
    expect(await screen.findByText(/Only the first options are listed/)).toBeInTheDocument();
    await user.selectOptions(screen.getByRole('combobox', { name: 'Repository' }), 'acme/web');
    expect(screen.getByRole('combobox', { name: 'Repository' })).toHaveValue('acme/web');
    expect(within(card()).getAllByText('1 unsaved change').length).toBeGreaterThan(0);
  });

  it('shows a failed option load as a problem', async () => {
    const { user } = await openProject({ integrationResources: vi.fn(() => Promise.resolve(fail('no network'))) });
    await user.click(screen.getByRole('button', { name: 'Load options' }));
    expect(await screen.findByText('no network')).toBeInTheDocument();
  });

  it('offers a detected value as a one-click suggestion', async () => {
    const { user } = await openProject({}, view({ project: {}, detected: { repository: 'acme/detected' } }));
    expect(screen.getByText('Nothing selected')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Use detected: acme/detected' }));
    expect(screen.getByText('acme/detected')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Use detected/ })).not.toBeInTheDocument();
  });

  it('points at the Integrations tab when the account is not connected', async () => {
    const off = view({ connected: false, auth: { kind: 'token', label: 'T', help: null, has_token: false, stale: false, backend: null }, status: { state: 'not_connected', checked_at: null, summary: '', facts: [] } });
    const { user, onConnect } = await openProject({}, off);
    expect(screen.getByText(/is not connected/)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Open Integrations' }));
    expect(onConnect).toHaveBeenCalledTimes(1);
  });

  it('shows the connect hint for a stale token like a missing one', async () => {
    const stale = view({ connected: false, auth: { kind: 'token', label: 'T', help: null, has_token: true, stale: true, backend: 'keychain' }, status: { state: 'not_connected', checked_at: null, summary: '', facts: [] } });
    const { user, onConnect } = await openProject({}, stale);
    expect(screen.getByText(/is not connected/)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Open Integrations' }));
    expect(onConnect).toHaveBeenCalledTimes(1);
  });

  it('disables Save when config set and config unset are withheld', async () => {
    const { user } = await openProject({}, view(), withheldEnv('integration config set'));
    await user.click(screen.getByRole('button', { name: 'Clear Repository' }));
    expect(screen.getByRole('button', { name: 'Save changes' })).toBeDisabled();
  });
});

describe('the project screen', () => {
  it('loads integrations only when the tab is opened and asks before the editor closes over unsaved edits', async () => {
    const bridge = fakeBridge({ integrationList: vi.fn(() => Promise.resolve(listOf([view()], 'proj-1'))) });
    installBridge(bridge);
    const onBack = vi.fn();
    render(<ProjectSettings project={project()} name="project-1" environment={environment()} active onBack={onBack} onChanged={vi.fn()} onUnbound={vi.fn()} />);
    const user = userEvent.setup();
    await screen.findByRole('tab', { name: 'Metrics', selected: true });
    expect(bridge.integrationList).not.toHaveBeenCalled();

    await user.click(screen.getByRole('tab', { name: /Integrations/ }));
    await screen.findByRole('heading', { name: 'GitHub' });
    await expand();
    await user.click(screen.getByRole('button', { name: 'Clear Repository' }));
    await user.keyboard('{Escape}');
    const ask = await screen.findByRole('dialog', { name: 'Discard unsaved changes?' });
    expect(within(ask).getByText(/1 unsaved change to GitHub will be lost/)).toBeInTheDocument();
    await user.click(within(ask).getByRole('button', { name: 'Keep editing' }));
    expect(screen.getByRole('dialog', { name: 'GitHub' })).toBeInTheDocument();
    await user.keyboard('{Escape}');
    await user.click(within(await screen.findByRole('dialog', { name: 'Discard unsaved changes?' })).getByRole('button', { name: 'Discard changes' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(onBack).not.toHaveBeenCalled();
  });
});

describe('keeping the project list current', () => {
  const projectTab = (props: Partial<Parameters<typeof ProjectIntegrations>[0]> = {}) => (
    <ProjectIntegrations project={project()} environment={environment()} onDirtyChange={vi.fn()} onRunningChange={vi.fn()} {...props} />
  );

  it('reloads when the tab becomes active again and when the account nonce changes', async () => {
    const list = vi.fn(() => Promise.resolve(listOf([view()], 'proj-1')));
    installBridge(fakeBridge({ integrationList: list }));
    const { rerender } = render(projectTab({ active: true, refreshNonce: 0 }));
    await screen.findByRole('heading', { name: 'GitHub' });
    expect(list).toHaveBeenCalledTimes(1);

    rerender(projectTab({ active: false, refreshNonce: 0 }));
    expect(list).toHaveBeenCalledTimes(1);
    rerender(projectTab({ active: true, refreshNonce: 0 }));
    await waitFor(() => expect(list).toHaveBeenCalledTimes(2));

    rerender(projectTab({ active: true, refreshNonce: 1 }));
    await waitFor(() => expect(list).toHaveBeenCalledTimes(3));

    // A bump while hidden waits for the return, and then costs one reload, not two.
    rerender(projectTab({ active: false, refreshNonce: 1 }));
    rerender(projectTab({ active: false, refreshNonce: 2 }));
    expect(list).toHaveBeenCalledTimes(3);
    rerender(projectTab({ active: true, refreshNonce: 2 }));
    await waitFor(() => expect(list).toHaveBeenCalledTimes(4));
  });

  it('shows the fresh account standing after a reload instead of the old one', async () => {
    const list = vi
      .fn()
      .mockResolvedValueOnce(listOf([view()], 'proj-1'))
      .mockResolvedValue(listOf([view({ connected: false, auth: { kind: 'token', label: 'T', help: null, has_token: false, stale: false, backend: null }, status: { state: 'not_connected', checked_at: null, summary: '', facts: [] } })], 'proj-1'));
    installBridge(fakeBridge({ integrationList: list }));
    const { rerender } = render(projectTab({ active: true, refreshNonce: 0 }));
    await screen.findByRole('heading', { name: 'GitHub' });
    expect(within(card()).getByText('Connected', { selector: '[data-slot="badge"]' })).toBeInTheDocument();
    rerender(projectTab({ active: true, refreshNonce: 1 }));
    await waitFor(() => expect(within(card()).getByText('Not connected', { selector: '[data-slot="badge"]' })).toBeInTheDocument());
  });

  it('drops the previous project\'s list when the project changes', async () => {
    let release: (value: ReturnType<typeof listOf>) => void = () => undefined;
    const list = vi
      .fn()
      .mockResolvedValueOnce(listOf([view()], 'proj-1'))
      .mockReturnValueOnce(new Promise((resolve) => { release = resolve; }));
    installBridge(fakeBridge({ integrationList: list }));
    const { rerender } = render(projectTab());
    await screen.findByRole('heading', { name: 'GitHub' });
    rerender(projectTab({ project: project({ project_id: 'proj-2' }) }));
    expect(screen.queryByRole('heading', { name: 'GitHub' })).not.toBeInTheDocument();
    expect(list).toHaveBeenLastCalledWith('proj-2');
    release(listOf([view({ title: 'Second' })], 'proj-2'));
    expect(await screen.findByRole('heading', { name: 'Second' })).toBeInTheDocument();
  });

  it('tells the owner when an account write succeeds', async () => {
    const onAccountChanged = vi.fn();
    installBridge(fakeBridge({ integrationList: vi.fn(() => Promise.resolve(listOf([view()]))), integrationTest: vi.fn(() => Promise.resolve(ok({ integration: view(), test: testOf(), warning: null }))) }));
    render(<Integrations environment={environment()} onAccountChanged={onAccountChanged} />);
    await screen.findByRole('heading', { name: 'GitHub' });
    await expand();
    await userEvent.setup().click(screen.getByRole('button', { name: 'Test connection' }));
    await waitFor(() => expect(onAccountChanged).toHaveBeenCalledTimes(1));
  });
});
