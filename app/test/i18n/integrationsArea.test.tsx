// @vitest-environment jsdom
/**
 * The Integrations, credentials, plugins and providers area (TASK-010): its interface text lives
 * in the `integrations` catalog module, shows in Portuguese when the resolved language is pt-BR,
 * keeps content the app does not control as received, and leaves English as it was.
 *
 * Stays as received (S9): integration and provider names (`ProviderIcon`/`providerLabel`),
 * tracker and issue keys, plugin names and manifest-provided descriptions, credential names and
 * keys, CLI summaries (ADR-0019, ADR-0023). Secret values never appear (ADR-0046, ADR-0053): the
 * fixtures hold only hidden-value markers, and nothing here renders or asserts a secret.
 *
 * The English literals are the area's text before the move (S11). The tests name no catalog key:
 * they read the module's tables, so the implementation chooses the keys.
 */
import '../renderer/setup.js';
import '@testing-library/jest-dom/vitest';

import { act, cleanup, configure, render as renderScreen, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import type { ReactElement } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { CredentialsEditor } from '../../src/renderer/credentials/CredentialsEditor.js';
import { ProjectCredentials } from '../../src/renderer/credentials/ProjectCredentials.js';
import { LanguageProvider } from '../../src/renderer/i18n/LanguageProvider.js';
import { ProviderIcon } from '../../src/renderer/providers/ProviderIcon.js';
import { Integrations } from '../../src/renderer/screens/Integrations.js';
import { ProjectPlugins } from '../../src/renderer/screens/ProjectPlugins.js';
import type { AppLanguageState, IntegrationView } from '../../src/shared/api.js';
import productNames from '../../src/shared/i18n/productNames.json';
import { en, ptBR } from '../../src/shared/i18n/integrations.js';
import { credentialsView, environment, fakeBridge, installBridge, ok, pluginList, pluginView, project } from '../renderer/support.js';

configure({ asyncUtilTimeout: 5000 });

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

function languageState(resolved: 'en' | 'pt-BR'): AppLanguageState {
  return { choice: resolved, resolved, systemLanguage: resolved === 'en' ? 'en-US' : 'pt-BR', regionalLocale: 'en-US', enabled: true };
}

type Listener = (state: AppLanguageState) => void;

function inLanguage(resolved: 'en' | 'pt-BR', ui: ReactElement) {
  let listener: Listener = () => undefined;
  const view = renderScreen(
    <LanguageProvider initial={languageState(resolved)} subscribe={(next) => ((listener = next), () => undefined)}>
      {ui}
    </LanguageProvider>,
  );
  const switchTo = (next: 'en' | 'pt-BR') => act(() => listener(languageState(next)));
  return { ...view, switchTo };
}

function integration(overrides: Partial<IntegrationView> = {}): IntegrationView {
  return {
    name: 'github',
    title: 'GitHub',
    description: 'Issues and pull requests.',
    homepage: null,
    auth: { kind: 'token', label: 'Personal access token', help: null, has_token: true, stale: false, backend: 'keychain' },
    fields: [
      { key: 'api_url', scope: 'account', type: 'string', label: 'API URL', help: null, required: true, default: 'https://api.github.com', placeholder: null, options: [], resource: null, visible_when: null, binds_token: true },
    ],
    account: { api_url: 'https://api.github.com' },
    project: {},
    project_problem: null,
    detected: {},
    connected: true,
    project_configured: true,
    status: { state: 'connected', checked_at: '2026-09-30T12:00:00Z', summary: 'Signed in as octocat', facts: [{ label: 'Account', value: 'octocat', tone: 'positive' }] },
    ...overrides,
  };
}

const integrationsBridge = (overrides: Parameters<typeof fakeBridge>[0] = {}) =>
  fakeBridge({ integrationList: vi.fn(() => Promise.resolve(ok({ project_id: null, integrations: [integration()] }))), ...overrides });

async function openIntegrationCard() {
  const user = userEvent.setup();
  installBridge(integrationsBridge());
  const view = inLanguage('en', <Integrations environment={environment()} />);
  await screen.findByRole('heading', { name: 'GitHub' });
  await user.click(await screen.findByRole('button', { name: 'Open GitHub settings' }));
  return { ...view, user };
}

describe('the integrations catalog module [spec:app-interface-translation#S5]', () => {
  const keys = Object.keys(en) as (keyof typeof en)[];

  it('holds the area text in English', () => {
    expect(keys.length).toBeGreaterThan(60);
    for (const key of keys) expect(typeof en[key]).toBe('string');
  });

  it('has a non-empty Portuguese value for every key', () => {
    const empty = keys.filter((key) => String(ptBR[key] ?? '').trim() === '');
    expect(keys.length).toBeGreaterThan(0);
    expect(empty).toEqual([]);
  });

  it('translates the text instead of copying the English', () => {
    expect(keys.length).toBeGreaterThan(0);
    const copied = keys.filter((key) => ptBR[key] === en[key] && /[a-z]{4}/i.test(en[key]) && !productNames.names.includes(en[key]));
    expect(copied.length / keys.length).toBeLessThan(0.1);
  });

  it('keeps the same placeholders in both languages', () => {
    const slots = (text: string) => (text.match(/\{[a-zA-Z]+\}/g) ?? []).sort();
    for (const key of keys) expect(slots(ptBR[key])).toEqual(slots(en[key]));
  });
});

describe('terminology and tone [spec:app-interface-translation#S10]', () => {
  const pairs = (Object.keys(en) as (keyof typeof en)[]).map((key) => [key, en[key], ptBR[key]] as const);

  it('has Portuguese to check', () => {
    expect(pairs.length).toBeGreaterThan(0);
  });

  it('addresses the user as "você", never "tu"', () => {
    const informal = pairs.filter(([, , pt]) => /\b(tu|teu|tua|teus|tuas|contigo)\b/i.test(pt));
    expect(informal.map(([key]) => key)).toEqual([]);
  });

  it('keeps product names exactly as written', () => {
    const lost = pairs.filter(([, source, pt]) => productNames.names.some((name) => source.includes(name) && !pt.includes(name)));
    expect(lost.map(([key]) => key)).toEqual([]);
  });

  it('keeps the glossary terms in English', () => {
    const translated = pairs.filter(([, , pt]) => /\b(ramificação|mesclar|mesclagem|implantação|implantar|gancho|habilidade|árvore de trabalho|extensões?)\b/i.test(pt));
    expect(translated.map(([key]) => key)).toEqual([]);
  });
});

describe('the area is enforced by the completeness check [spec:app-interface-translation#S5]', () => {
  it('no longer lists integrations in the baseline', () => {
    const baseline = JSON.parse(readFileSync(join(import.meta.dirname, '..', '..', 'i18n-baseline.json'), 'utf8')) as { areas: Record<string, string[]> };
    expect(Object.keys(baseline.areas)).not.toContain('integrations');
    const left = Object.values(baseline.areas)
      .flat()
      .filter((p) => /renderer\/(credentials|integrations|plugins|providers)\/|screens\/(Integrations|ProjectPlugins)/.test(p));
    expect(left).toEqual([]);
  });
});

describe('the integration list and card [spec:app-interface-translation#S5]', () => {
  it('shows Portuguese in pt-BR, with the integration name, description and CLI summary as received [S9]', async () => {
    installBridge(integrationsBridge());
    inLanguage('pt-BR', <Integrations environment={environment()} />);

    expect(await screen.findByRole('heading', { name: 'GitHub' })).toBeInTheDocument();
    expect(screen.queryByText(/Connect an account once/)).not.toBeInTheDocument();
    expect(screen.queryByText('Connected')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Open GitHub settings' })).not.toBeInTheDocument();
    expect(screen.getByText('Issues and pull requests.')).toBeInTheDocument();
  });

  it('shows the card in English unchanged when the language is English [spec:app-interface-translation#S11]', async () => {
    installBridge(integrationsBridge());
    inLanguage('en', <Integrations environment={environment()} />);

    expect(await screen.findByRole('heading', { name: 'GitHub' })).toBeInTheDocument();
    expect(screen.getByText(/Connect an account once; every project on this machine can then use it/)).toBeInTheDocument();
    expect(screen.getByText('Connected')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Open GitHub settings' })).toBeInTheDocument();
  });

  it('translates the opened card and keeps the field label and CLI summary as received', async () => {
    const { switchTo } = await openIntegrationCard();
    expect(screen.getByRole('button', { name: 'Test connection' })).toBeInTheDocument();
    expect(screen.getAllByRole('button', { name: 'Disconnect' }).length).toBeGreaterThan(0);

    switchTo('pt-BR');
    await waitFor(() => expect(screen.queryByRole('button', { name: 'Test connection' })).not.toBeInTheDocument());
    expect(screen.queryByRole('button', { name: 'Disconnect' })).not.toBeInTheDocument();
    expect(screen.getByText('API URL')).toBeInTheDocument();
    expect(screen.getByDisplayValue('https://api.github.com')).toBeInTheDocument();
  });

  it('shows the disconnect confirmation in Portuguese, with the integration name as received', async () => {
    const { user, switchTo } = await openIntegrationCard();
    await user.click(screen.getByRole('button', { name: 'Disconnect' }));
    const dialog = await screen.findByRole('dialog');
    expect(within(dialog).getByText('Disconnect GitHub?')).toBeInTheDocument();

    switchTo('pt-BR');
    await waitFor(() => expect(within(screen.getByRole('dialog')).queryByText('Disconnect GitHub?')).not.toBeInTheDocument());
    expect(within(screen.getByRole('dialog')).getByText(/GitHub/)).toBeInTheDocument();
  });
});

describe('the credentials screen [spec:app-interface-translation#S5]', () => {
  const doc = {
    app: { url: 'https://app.test', password: { secret: true, set: true, stored: 'keychain', marked: true }, token: { secret: true, set: false, marked: true } },
  };
  const editor = () => (
    <CredentialsEditor doc={doc} disabled={false} onEdit={vi.fn()} onProblem={vi.fn()} onCopySecret={vi.fn(() => Promise.resolve(true))} copyBlocked={null} onSecureNow={vi.fn()} secureBlocked={null} pending={new Set()} onForget={vi.fn()} />
  );

  it('translates the hidden-value placeholders, the actions and the copy button, keeping the credential names [S9]', () => {
    inLanguage('pt-BR', editor());

    expect(screen.getByText('password')).toBeInTheDocument();
    expect(screen.getByText('token')).toBeInTheDocument();
    expect(screen.queryByText('Set')).not.toBeInTheDocument();
    expect(screen.queryByText('Not set')).not.toBeInTheDocument();
    expect(screen.queryAllByRole('button', { name: /^Replace / })).toEqual([]);
    expect(screen.queryByRole('button', { name: /^Copy the value of /i })).not.toBeInTheDocument();
    expect(screen.queryByLabelText('Search credentials')).not.toBeInTheDocument();
    expect(screen.queryByText('Use password manager reference')).not.toBeInTheDocument();
  });

  it('shows the editor in English unchanged when the language is English [spec:app-interface-translation#S11]', () => {
    inLanguage('en', editor());

    expect(screen.getByText('Set')).toBeInTheDocument();
    expect(screen.getByText('Not set')).toBeInTheDocument();
    expect(screen.getAllByRole('button', { name: /^Replace / })).not.toHaveLength(0);
    expect(screen.getAllByRole('button', { name: /^Copy the value of /i })).not.toHaveLength(0);
    expect(screen.getByLabelText('Search credentials')).toBeInTheDocument();
  });

  it('translates the missing-file state and shows the file path as received', async () => {
    const missing = credentialsView({ exists: false, valid: false, hash: null, data: null });
    installBridge(fakeBridge({ credentialsLocalShow: vi.fn(() => Promise.resolve(ok(missing))) }));
    inLanguage('pt-BR', <ProjectCredentials project={project()} environment={environment()} onDirtyChange={vi.fn()} onRunningChange={vi.fn()} />);

    await waitFor(() => expect(screen.getAllByText('.dev-team-agents/credentials.local.json').length).toBeGreaterThan(0));
    expect(screen.queryByText('There is no credentials file yet.')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Create file' })).not.toBeInTheDocument();
  });
});

describe('the plugin cards [spec:app-interface-translation#S5]', () => {
  const open = () => {
    installBridge(fakeBridge({ projectPlugins: vi.fn(() => Promise.resolve(ok(pluginList([pluginView({ ready: false, requirements: [{ binary: 'indexer', found: false, install_hint: '/devteam:install indexer' }] })])))) }));
    return inLanguage('pt-BR', <ProjectPlugins project={project()} environment={environment()} onDirtyChange={vi.fn()} onRunningChange={vi.fn()} />);
  };

  it('shows the card in Portuguese, with the plugin name and manifest description as received [S9]', async () => {
    open();

    expect(await screen.findByRole('heading', { name: 'Indexer' })).toBeInTheDocument();
    expect(screen.getByText('Builds an index of the codebase.')).toBeInTheDocument();
    expect(screen.queryAllByText('Missing requirements')).toEqual([]);
    expect(screen.queryByRole('button', { name: 'View details for Indexer' })).not.toBeInTheDocument();
  });

  it('translates the opened card and keeps the manifest labels and the install hint as received', async () => {
    const user = userEvent.setup();
    installBridge(fakeBridge({ projectPlugins: vi.fn(() => Promise.resolve(ok(pluginList([pluginView()])))) }));
    const { switchTo } = inLanguage('en', <ProjectPlugins project={project()} environment={environment()} onDirtyChange={vi.fn()} onRunningChange={vi.fn()} />);
    await user.click(await screen.findByRole('button', { name: 'View details for Indexer' }));
    expect(screen.getByRole('heading', { name: 'Actions' })).toBeInTheDocument();

    switchTo('pt-BR');
    await waitFor(() => expect(screen.queryByRole('heading', { name: 'Actions' })).not.toBeInTheDocument());
    expect(screen.queryByRole('heading', { name: 'Status' })).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Detect paths' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Indexer' })).toBeInTheDocument();
  });

  it('shows the card in English unchanged when the language is English [spec:app-interface-translation#S11]', async () => {
    const user = userEvent.setup();
    installBridge(fakeBridge({ projectPlugins: vi.fn(() => Promise.resolve(ok(pluginList([pluginView()])))) }));
    inLanguage('en', <ProjectPlugins project={project()} environment={environment()} onDirtyChange={vi.fn()} onRunningChange={vi.fn()} />);
    await user.click(await screen.findByRole('button', { name: 'View details for Indexer' }));

    expect(screen.getByRole('heading', { name: 'Actions' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Settings' })).toBeInTheDocument();
  });
});

describe('the providers [spec:app-interface-translation#S9]', () => {
  it('keeps the provider names as received in Portuguese', () => {
    inLanguage('pt-BR', <ProviderIcon provider="claude" withLabel />);
    inLanguage('pt-BR', <ProviderIcon provider="opencode" withLabel />);

    expect(screen.getByText('opencode')).toBeInTheDocument();
    expect(screen.getByText(/Claude/)).toBeInTheDocument();
  });
});
