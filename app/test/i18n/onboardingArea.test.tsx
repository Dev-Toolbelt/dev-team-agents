// @vitest-environment jsdom
/**
 * The Onboarding and new-project area (TASK-006): its interface text lives in the `onboarding`
 * catalog module, shows in Portuguese when the resolved language is pt-BR, keeps content the app
 * does not control as received, and leaves English as it was.
 *
 * The English literals below are the area's text before the move (S11). The tests name no catalog
 * key: they read the module's tables, so the implementation chooses the keys.
 */
import '../renderer/setup.js';
import '@testing-library/jest-dom/vitest';

import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import { cleanup, configure, render as renderScreen, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import type { ReactElement } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { App } from '../../src/renderer/App.js';
import { LanguageProvider } from '../../src/renderer/i18n/LanguageProvider.js';
import { IntakeScreen } from '../../src/renderer/newProject/IntakeScreen.js';
import type { AppLanguageState } from '../../src/shared/api.js';
import { en, ptBR } from '../../src/shared/i18n/onboarding.js';
import productNames from '../../src/shared/i18n/productNames.json';
import { fakeBridge, installBridge, workflowDefinition } from '../renderer/support.js';
import { githubMissing, intakeBridge } from '../renderer/newProjectSupport.js';

configure({ asyncUtilTimeout: 5000 });

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

function languageState(resolved: 'en' | 'pt-BR'): AppLanguageState {
  return { choice: resolved, resolved, systemLanguage: resolved === 'en' ? 'en-US' : 'pt-BR', regionalLocale: 'en-US', enabled: true };
}

function inLanguage(resolved: 'en' | 'pt-BR', ui: ReactElement) {
  return renderScreen(
    <LanguageProvider initial={languageState(resolved)} subscribe={() => () => undefined}>
      {ui}
    </LanguageProvider>,
  );
}

/** Text the wizard and the intake screen showed in English before this task. */
const WIZARD_ENGLISH = ['Choose your project folder', 'Choose a folder', 'Pick the folder you want to work in'];
const INTAKE_ENGLISH = ['Project name', 'Project folder', 'Choose folder…', 'Bind type', 'GitHub repository', 'Visibility', 'Private', 'Public', 'Check again', 'Open Integrations', 'optional'];

function freshBridge() {
  return fakeBridge({
    onboardingState: vi.fn(() => Promise.resolve({ completed: false })),
    chooseProjectDirectory: vi.fn(() => Promise.resolve({ chosen: true as const, path: '/work/my-app' })),
  });
}

describe('the onboarding catalog module [spec:app-interface-translation#S1]', () => {
  const keys = Object.keys(en) as (keyof typeof en)[];

  it('holds the area text in English', () => {
    expect(keys.length).toBeGreaterThan(50);
    for (const key of keys) expect(typeof en[key]).toBe('string');
  });

  it('has a non-empty Portuguese value for every key', () => {
    const empty = keys.filter((key) => String(ptBR[key] ?? '').trim() === '');
    expect(empty).toEqual([]);
  });

  it('translates the text instead of copying the English', () => {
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

  it('addresses the user as "você", never "tu"', () => {
    const informal = pairs.filter(([, , pt]) => /\b(tu|teu|tua|teus|tuas|contigo)\b/i.test(pt));
    expect(informal.map(([key]) => key)).toEqual([]);
  });

  it('keeps product names exactly as written', () => {
    const lost = pairs.filter(([, source, pt]) => productNames.names.some((name) => source.includes(name) && !pt.includes(name)));
    expect(lost.map(([key]) => key)).toEqual([]);
  });

  it('keeps the glossary terms in English', () => {
    const translated = pairs.filter(([, , pt]) => /\b(ramificação|mesclar|mesclagem|implantação|implantar|gancho|habilidade)\b/i.test(pt));
    expect(translated.map(([key]) => key)).toEqual([]);
  });
});

describe('the area is enforced by the completeness check [spec:app-interface-translation#S1]', () => {
  it('no longer lists onboarding in the baseline', () => {
    const baseline = JSON.parse(readFileSync(join(import.meta.dirname, '..', '..', 'i18n-baseline.json'), 'utf8')) as { areas: Record<string, string[]> };
    expect(Object.keys(baseline.areas)).not.toContain('onboarding');
    expect(Object.values(baseline.areas).flat().filter((p) => p.includes('renderer/onboarding/') || p.includes('renderer/newProject/'))).toEqual([]);
  });
});

describe('the first-run wizard [spec:app-interface-translation#S1]', () => {
  it('shows Portuguese when the language is pt-BR', async () => {
    installBridge(freshBridge());
    inLanguage('pt-BR', <App />);

    await screen.findByRole('button', { name: /./ });
    const main = screen.getByRole('main');
    await waitFor(() => expect((main.textContent ?? '').length).toBeGreaterThan(40));
    const text = main.textContent ?? '';
    for (const phrase of WIZARD_ENGLISH) expect(text).not.toContain(phrase);
    expect(within(main).queryByText('Get started')).not.toBeInTheDocument();
    expect(within(main).queryByRole('button', { name: 'Choose a folder' })).not.toBeInTheDocument();
  });

  it('shows the same screen in English unchanged when the language is English [spec:app-interface-translation#S11]', async () => {
    const user = userEvent.setup();
    const bridge = freshBridge();
    installBridge(bridge);
    inLanguage('en', <App />);

    expect(await screen.findByRole('heading', { name: 'Choose your project folder' })).toBeInTheDocument();
    expect(screen.getByText('Get started')).toBeInTheDocument();
    expect(screen.getByText('Pick the folder you want to work in. The app looks at what is inside and suggests the rest.')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Choose a folder' }));
    expect(await screen.findByRole('heading', { name: 'Does this look right?' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Looks right' })).toBeInTheDocument();
  });
});

describe('the new-project intake and its mode choice [spec:app-interface-translation#S1]', () => {
  const props = { definition: workflowDefinition(), onBack: vi.fn(), onStarted: vi.fn(), onOpenIntegrations: vi.fn() };

  it('shows Portuguese when the language is pt-BR', () => {
    installBridge(intakeBridge(githubMissing));
    inLanguage('pt-BR', <IntakeScreen {...props} />);

    const text = document.body.textContent ?? '';
    for (const phrase of INTAKE_ENGLISH) expect(text).not.toContain(phrase);
    expect(screen.queryByRole('button', { name: 'Start' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Projects' })).not.toBeInTheDocument();
  });

  it('shows the intake in English unchanged when the language is English [spec:app-interface-translation#S11]', () => {
    installBridge(intakeBridge(githubMissing));
    inLanguage('en', <IntakeScreen {...props} />);

    expect(screen.getByRole('heading', { name: 'New project: Static site' })).toBeInTheDocument();
    expect(screen.getByText('Fill in everything below, press Start, and the steps run on their own.')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Start' })).toBeDisabled();
    expect(screen.getByText('Bind type')).toBeInTheDocument();
    expect(screen.getByText('GitHub repository')).toBeInTheDocument();
  });

  it('shows what the command-line tool returned exactly as received [spec:app-interface-translation#S9]', async () => {
    const user = userEvent.setup();
    installBridge(intakeBridge(githubMissing));
    inLanguage('pt-BR', <IntakeScreen {...props} />);
    // The shared helper clicks English labels, so the same steps use the Portuguese ones here.
    await user.click(screen.getByRole('button', { name: 'Escolher pasta…' }));
    await screen.findByText('/work/site');
    await user.type(await screen.findByLabelText('Repositório do GitHub'), 'acme/site');
    const section = screen.getByRole('region', { name: '3. Client briefing files' });
    await user.click(within(section).getByRole('button', { name: 'Adicionar arquivos…' }));
    await within(section).findByText('briefing.pdf');

    expect(await screen.findByText(/GitHub is not connected\./)).toBeInTheDocument();
    expect(screen.getByText('Connect GitHub in Integrations.')).toBeInTheDocument();
    expect(screen.getByText(/New project: Static site|Static site/)).toBeInTheDocument();
    expect(screen.getByText('Client briefing files')).toBeInTheDocument();
  });
});
