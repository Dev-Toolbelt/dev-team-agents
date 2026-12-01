// @vitest-environment jsdom
/**
 * The integration tiles and their dialog (ADR-0084 neighbours: the Project settings round). The grid is one component
 * on both screens; a tile opens the editor by click or keyboard; the editor asks before it closes over unsaved edits
 * and stays open while an operation runs.
 */
import './setup.js';
import '@testing-library/jest-dom/vitest';

import { cleanup, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { IntegrationCards } from '../../src/renderer/integrations/IntegrationList.js';
import { Integrations } from '../../src/renderer/screens/Integrations.js';
import { ProjectIntegrations } from '../../src/renderer/screens/ProjectIntegrations.js';
import type { IntegrationView } from '../../src/shared/api.js';
import { environment, fakeBridge, installBridge, ok, project } from './support.js';

vi.mock('../../src/renderer/integrations/IntegrationList.js', async (importOriginal) => {
  const actual = await importOriginal<{ IntegrationCards: typeof IntegrationCards }>();
  return { ...actual, IntegrationCards: vi.fn(actual.IntegrationCards) };
});

afterEach(() => {
  cleanup();
  vi.mocked(IntegrationCards).mockClear();
});

function view(name: string, title: string, overrides: Partial<IntegrationView> = {}): IntegrationView {
  return {
    name,
    title,
    description: `${title} things.`,
    homepage: null,
    auth: { kind: 'token', label: 'Personal access token', help: null, has_token: true, stale: false, backend: 'keychain' },
    fields: [
      { key: 'api_url', scope: 'account', type: 'string', label: 'API URL', help: null, required: true, default: 'https://api.example.com', placeholder: null, options: [], resource: null, visible_when: null, binds_token: false },
    ],
    account: { api_url: 'https://api.example.com' },
    project: {},
    project_problem: null,
    detected: {},
    connected: true,
    project_configured: true,
    status: { state: 'connected', checked_at: '2026-09-30T12:00:00Z', summary: 'Signed in', facts: [] },
    ...overrides,
  };
}

const VIEWS = [view('github', 'GitHub'), view('jira', 'Jira'), view('linear', 'Linear'), view('cloudflare', 'Cloudflare'), view('sentry', 'Sentry')];
const list = (views: IntegrationView[], projectId: string | null = null) => ok({ project_id: projectId, integrations: views });
const testResult = { ok: true, state: 'connected', summary: 'Signed in', facts: [], checked_at: '2026-09-30T12:05:00Z' };

async function openAccount(overrides: Parameters<typeof fakeBridge>[0] = {}) {
  const bridge = fakeBridge({ integrationList: vi.fn(() => Promise.resolve(list(VIEWS))), ...overrides });
  installBridge(bridge);
  render(<Integrations environment={environment()} />);
  await screen.findByRole('heading', { name: 'GitHub' });
  return { bridge, user: userEvent.setup() };
}

describe('the tile grid', () => {
  it('lays tiles out in four columns from 1024 px, three from 768 px and two below', async () => {
    await openAccount();
    const grid = screen.getByRole('list', { name: 'Integrations' });
    expect(grid).toHaveClass('grid', 'grid-cols-2', 'md:grid-cols-3', 'lg:grid-cols-4');
    expect(within(grid).getAllByRole('listitem')).toHaveLength(VIEWS.length);
  });

  it('is the same component, with the same grid, on the app-wide and the project screen', async () => {
    installBridge(fakeBridge({ integrationList: vi.fn((projectId: string | null) => Promise.resolve(list(VIEWS, projectId))) }));
    const first = render(<Integrations environment={environment()} />);
    await screen.findByRole('heading', { name: 'GitHub' });
    const accountClass = screen.getByRole('list', { name: 'Integrations' }).className;
    first.unmount();
    render(<ProjectIntegrations project={project()} environment={environment()} onDirtyChange={vi.fn()} onRunningChange={vi.fn()} onConnectAccount={vi.fn()} />);
    await screen.findByRole('heading', { name: 'GitHub' });
    expect(screen.getByRole('list', { name: 'Integrations' }).className).toBe(accountClass);
    const modes = vi.mocked(IntegrationCards).mock.calls.map((call) => call[0].mode);
    expect(new Set(modes)).toEqual(new Set(['account', 'project']));
  });
});

describe('opening a tile', () => {
  it('opens the editor dialog with a click on the tile', async () => {
    const { user } = await openAccount();
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Open Jira settings' }));
    expect(await screen.findByRole('dialog', { name: 'Jira' })).toBeInTheDocument();
  });

  it('opens it from the keyboard with Enter and with Space, and Escape closes it again', async () => {
    const { user } = await openAccount();
    const tile = screen.getByRole('button', { name: 'Open GitHub settings' });
    tile.focus();
    expect(tile).toHaveFocus();
    await user.keyboard('{Enter}');
    expect(await screen.findByRole('dialog', { name: 'GitHub' })).toBeInTheDocument();
    await user.keyboard('{Escape}');
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    screen.getByRole('button', { name: 'Open GitHub settings' }).focus();
    await user.keyboard(' ');
    expect(await screen.findByRole('dialog', { name: 'GitHub' })).toBeInTheDocument();
  });

  it('closes without a question when nothing was edited', async () => {
    const { user } = await openAccount();
    await user.click(screen.getByRole('button', { name: 'Open GitHub settings' }));
    await screen.findByRole('dialog', { name: 'GitHub' });
    await user.keyboard('{Escape}');
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(screen.queryByRole('dialog', { name: 'Discard unsaved changes?' })).not.toBeInTheDocument();
  });
});

describe('closing the editor', () => {
  it('asks "Discard unsaved changes?" over an edit, and Discard throws the edit away', async () => {
    const { user } = await openAccount();
    await user.click(screen.getByRole('button', { name: 'Open GitHub settings' }));
    const field = await screen.findByLabelText(/API URL/);
    await user.type(field, 'x');
    await user.keyboard('{Escape}');
    const ask = await screen.findByRole('dialog', { name: 'Discard unsaved changes?' });
    expect(within(ask).getByText(/1 unsaved change to GitHub will be lost/)).toBeInTheDocument();
    await user.click(within(ask).getByRole('button', { name: 'Discard changes' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    await user.click(screen.getByRole('button', { name: 'Open GitHub settings' }));
    expect(await screen.findByLabelText(/API URL/)).toHaveValue('https://api.example.com');
  });

  it('stays open while an operation runs, and closes once it settles', async () => {
    let settle: (value: ReturnType<typeof ok>) => void = () => undefined;
    const pending = new Promise<ReturnType<typeof ok>>((resolve) => {
      settle = resolve;
    });
    const integrationTest = vi.fn(() => pending as never);
    const { user } = await openAccount({ integrationTest });
    await user.click(screen.getByRole('button', { name: 'Open GitHub settings' }));
    await user.click(await screen.findByRole('button', { name: 'Test connection' }));
    expect(integrationTest).toHaveBeenCalledTimes(1);

    await user.keyboard('{Escape}');
    expect(screen.getByRole('dialog', { name: 'GitHub' })).toBeInTheDocument();
    expect(screen.queryByRole('dialog', { name: 'Discard unsaved changes?' })).not.toBeInTheDocument();

    settle(ok({ integration: VIEWS[0]!, test: testResult, warning: null }));
    await waitFor(() => expect(screen.getByRole('button', { name: 'Test connection' })).toBeEnabled());
    await user.keyboard('{Escape}');
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
  });
});
