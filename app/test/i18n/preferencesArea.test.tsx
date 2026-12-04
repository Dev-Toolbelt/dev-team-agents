// @vitest-environment jsdom
/**
 * The Preferences area (TASK-011): the project Preferences tab's group titles, field labels, help
 * text, choice labels, units, placeholders and validation messages live in the `preferences`
 * catalog module and show in Portuguese when the resolved language is pt-BR.
 *
 * What stays as it is (S9): preference keys and stored values, the language names in the
 * Conversation language choices, browser and product names, and the worktree wording the glossary
 * keeps in English. The App language control belongs to the app-level Settings screen (TASK-022)
 * and is not tested here. The English literals are the area's text before the move (S11). The
 * tests name no catalog key.
 */
import '../renderer/setup.js';
import '@testing-library/jest-dom/vitest';

import { cleanup, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { LanguageProvider } from '../../src/renderer/i18n/LanguageProvider.js';
import { setAppLanguageState } from '../../src/renderer/i18n/languageStore.js';
import { ProjectSettings } from '../../src/renderer/screens/ProjectSettings.js';
import type { AppLanguageState } from '../../src/shared/api.js';
import { en, ptBR } from '../../src/shared/i18n/preferences.js';
import productNames from '../../src/shared/i18n/productNames.json';
import { environment, fakeBridge, installBridge, project } from '../renderer/support.js';

afterEach(() => {
  cleanup();
  setAppLanguageState(null);
  vi.restoreAllMocks();
});

function languageState(resolved: 'en' | 'pt-BR'): AppLanguageState {
  return { choice: resolved, resolved, systemLanguage: resolved === 'en' ? 'en-US' : 'pt-BR', regionalLocale: 'en-US', enabled: true };
}

async function openPreferences(resolved: 'en' | 'pt-BR') {
  setAppLanguageState(languageState(resolved));
  const bridge = fakeBridge();
  installBridge(bridge);
  const user = userEvent.setup();
  render(
    <LanguageProvider initial={languageState(resolved)} subscribe={() => () => undefined}>
      <ProjectSettings project={project()} name="project-1" environment={environment()} active onBack={vi.fn()} onChanged={vi.fn()} onUnbound={vi.fn()} />
    </LanguageProvider>,
  );
  const tabs = await screen.findAllByRole('tab');
  const tab = tabs.find((candidate) => /Preferences|Preferências/.test(candidate.textContent ?? ''));
  expect(tab).toBeDefined();
  await user.click(tab as HTMLElement);
  await screen.findAllByRole('heading', { level: 3 });
  return { bridge, user };
}

const body = () => document.body.textContent ?? '';

const GROUP_TITLES = ['General', 'Context & session', 'Memory & docs', 'Notifications', 'Review, QA & CI'];
const GROUP_TEXT = [
  'Language, updates and what this project shares.',
  'How long session memory is kept and when docs count as stale.',
  'What the harness tells you while agents work.',
];
const LABELS = [
  'Conversation language',
  'Check for updates every',
  'Anonymous usage telemetry',
  'Start Claude Code sessions as the orchestrator',
  'Model context window',
  'Warn at',
  'Critical at',
  'Remind to commit after',
  'Branch overlap warnings',
  'Keep session summaries for',
  'Maximum session summary entries',
  'Docs are stale after',
  'Learn before every commit',
  'Base branch',
  'Mute notifications',
  'Review after changes',
];
const HELP = [
  'The language agents use when talking to you. Documentation stays in English.',
  'Context usage at which agents emit a warning notification.',
  'Entries older than this are trimmed from the session summary.',
  'Run /devteam:learn before committing, so decisions reach the docs and wiki.',
  'Silence every harness notification — context warnings, stale docs, commit reminders.',
];
const CHOICES = ['Ask each time', 'Review automatically', "Don't review", 'Ask on first use', 'Auto-detect', 'Daily', 'Weekly'];

describe('the Preferences tab in Portuguese [spec:app-interface-translation#S6]', () => {
  it('shows the group titles and descriptions in Portuguese', async () => {
    await openPreferences('pt-BR');
    expect(GROUP_TITLES.length).toBeGreaterThan(0);
    for (const title of GROUP_TITLES) expect(screen.queryByRole('heading', { name: title, level: 3 }), title).not.toBeInTheDocument();
    for (const text of GROUP_TEXT) expect(body(), text).not.toContain(text);
    expect(screen.getAllByRole('heading', { level: 3 }).length).toBeGreaterThanOrEqual(6);
  });

  it('shows the field labels and help text in Portuguese', async () => {
    await openPreferences('pt-BR');
    for (const label of LABELS) expect(screen.queryAllByLabelText(label), label).toHaveLength(0);
    for (const help of HELP) expect(body(), help).not.toContain(help);
  });

  it('shows the choice labels, presets, units and notes in Portuguese', async () => {
    await openPreferences('pt-BR');
    for (const choice of CHOICES) {
      expect(screen.queryAllByText(choice), choice).toHaveLength(0);
      expect(screen.queryByRole('option', { name: choice }), choice).not.toBeInTheDocument();
      expect(screen.queryByRole('button', { name: choice }), choice).not.toBeInTheDocument();
    }
    for (const unit of ['hours', 'days', 'turns', 'entries']) expect(screen.queryByText(unit), unit).not.toBeInTheDocument();
    expect(screen.queryByText('Applies when worktrees are on.')).not.toBeInTheDocument();
    expect(screen.queryByPlaceholderText('Auto-detect the default branch')).not.toBeInTheDocument();
  });

  it('shows the validation messages in Portuguese', async () => {
    const { user } = await openPreferences('pt-BR');
    const hours = screen.getAllByRole('textbox').find((input) => (input as HTMLInputElement).value === '24') as HTMLInputElement;
    await user.clear(hours);
    await user.type(hours, 'abc');
    await user.tab();
    expect(body()).not.toContain('Whole numbers only.');
    expect(body()).not.toContain('Enter a number.');
    await user.clear(hours);
    await user.type(hours, '99999999');
    await user.tab();
    expect(body()).not.toMatch(/Between [\d,]+ and [\d,]+ hours/);
    expect(screen.getAllByRole('alert').length + document.querySelectorAll('[aria-invalid="true"]').length).toBeGreaterThan(0);
  });

  it('keeps the language names, browser names and product names as written [S9]', async () => {
    await openPreferences('pt-BR');
    for (const name of ['English', 'Português (Brasil)', 'Español', 'Google Chrome', 'Chromium', 'Firefox', 'Safari', 'Microsoft Edge']) {
      expect(screen.getAllByRole('option', { name }).length, name).toBeGreaterThan(0);
    }
    expect(body()).toContain('GitHub Actions');
  });
});

describe('values and keys are untouched [spec:app-interface-translation#S9]', () => {
  it('sends the same request when choices are picked in Portuguese', async () => {
    const { bridge, user } = await openPreferences('pt-BR');
    const language = screen.getAllByRole('combobox').find((select) => within(select).queryByRole('option', { name: 'Español' }) !== null) as HTMLSelectElement;
    expect(language).toBeDefined();
    await user.selectOptions(language, 'es');
    const finalize = document.querySelector('[role="radio"][value="finalize"]') as HTMLElement;
    expect(finalize).not.toBeNull();
    await user.click(finalize);
    const save = screen.getAllByRole('button').find((button) => /Save changes|Salvar/.test(button.textContent ?? '')) as HTMLElement;
    await user.click(save);
    await waitFor(() => expect(bridge.updateProjectPreferences).toHaveBeenCalledOnce());
    const [projectId, changes] = vi.mocked(bridge.updateProjectPreferences).mock.calls[0] as [string, { key: string; action: string; value?: unknown }[]];
    expect(projectId).toBe('proj-1');
    expect([...changes].sort((a, b) => a.key.localeCompare(b.key))).toEqual([
      { key: 'language', action: 'set', value: 'es' },
      { key: 'worktree_commit_action', action: 'set', value: 'finalize' },
    ]);
  });

  it('keeps the stored values and the option values of the controls', async () => {
    await openPreferences('pt-BR');
    expect(document.querySelectorAll('[role="radio"][value="ask"]').length).toBeGreaterThan(0);
    for (const value of ['ask', 'auto', 'skip', 'finalize', 'rebase', 'commit-only']) {
      expect(document.querySelectorAll(`[role="radio"][value="${value}"]`).length, value).toBeGreaterThan(0);
    }
    const language = screen.getAllByRole('combobox').find((select) => within(select).queryByRole('option', { name: 'Español' }) !== null) as HTMLSelectElement;
    expect([...language.options].map((option) => option.value)).toEqual(expect.arrayContaining(['en', 'pt-BR', 'es']));
    expect(language.value).toBe('en');
  });
});

describe('the Preferences tab in English [spec:app-interface-translation#S11]', () => {
  it('shows the group titles, labels, help and choices unchanged', async () => {
    await openPreferences('en');
    for (const title of GROUP_TITLES) expect(screen.getByRole('heading', { name: title, level: 3 }), title).toBeInTheDocument();
    for (const label of LABELS) expect(screen.getAllByLabelText(label).length, label).toBeGreaterThan(0);
    for (const text of [...GROUP_TEXT, ...HELP]) expect(body(), text).toContain(text);
    expect(screen.getByRole('option', { name: 'Ask on first use' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Daily' })).toBeInTheDocument();
    expect(screen.getAllByText('Applies when worktrees are on.').length).toBeGreaterThan(0);
    expect(screen.getAllByText('Ask each time').length).toBeGreaterThan(0);
  });

  it('shows the same validation messages', async () => {
    const { user } = await openPreferences('en');
    const hours = screen.getAllByRole('textbox').find((input) => (input as HTMLInputElement).value === '24') as HTMLInputElement;
    await user.clear(hours);
    await user.type(hours, 'abc');
    await user.tab();
    expect(await screen.findByText('Whole numbers only.')).toBeInTheDocument();
  });
});

describe('the preferences catalog module [spec:app-interface-translation#S6]', () => {
  const keys = Object.keys(en) as (keyof typeof en)[];

  it('holds the whole area, not only the App language group', () => {
    expect(keys.length).toBeGreaterThan(80);
  });

  it('has a non-empty Portuguese value for every key', () => {
    expect(keys.filter((key) => String(ptBR[key] ?? '').trim() === '')).toEqual([]);
  });

  it('keeps the same placeholders in both languages', () => {
    const slots = (text: string) => (text.match(/\{[a-zA-Z]+\}/g) ?? []).sort();
    for (const key of keys) expect(slots(ptBR[key])).toEqual(slots(en[key]));
  });

  it('writes each count as a One and a Many key', () => {
    for (const key of keys.filter((candidate) => candidate.endsWith('One'))) expect(keys).toContain(key.replace(/One$/, 'Many'));
  });

  it('translates the text instead of copying the English', () => {
    const kept = ['English', 'Português (Brasil)', 'Español', 'Google Chrome', 'Chromium', 'Firefox', 'Safari', 'Microsoft Edge'];
    const copied = keys.filter((key) => ptBR[key] === en[key] && /[a-z]{4}/i.test(en[key]) && !productNames.names.includes(en[key]) && !kept.includes(en[key]));
    expect(keys.length).toBeGreaterThan(80);
    expect(copied.length / keys.length).toBeLessThan(0.1);
  });
});

describe('terminology and tone [spec:app-interface-translation#S10]', () => {
  const pairs = (Object.keys(en) as (keyof typeof en)[]).map((key) => [key, en[key], ptBR[key]] as const);

  it('has Portuguese to check', () => {
    expect(pairs.length).toBeGreaterThan(80);
  });

  it('addresses the user as "você", never "tu"', () => {
    expect(pairs.filter(([, , pt]) => /\b(tu|teu|tua|teus|tuas|contigo)\b/i.test(pt)).map(([key]) => key)).toEqual([]);
  });

  it('keeps product names exactly as written', () => {
    expect(pairs.filter(([, source, pt]) => productNames.names.some((name) => source.includes(name) && !pt.includes(name))).map(([key]) => key)).toEqual([]);
  });

  it('keeps the glossary terms in English', () => {
    const translated = pairs.filter(([, , pt]) => /\b(ramificação|ramificações|mesclar|mesclagem|implantação|implantar|gancho|ganchos|habilidade|árvore de trabalho|árvores de trabalho|solicitação de pull)\b/i.test(pt));
    expect(translated.map(([key]) => key)).toEqual([]);
  });
});

describe('the area is enforced by the completeness check [spec:app-interface-translation#S6]', () => {
  it('no longer lists preferences in the baseline', () => {
    const baseline = JSON.parse(readFileSync(join(import.meta.dirname, '..', '..', 'i18n-baseline.json'), 'utf8')) as { areas: Record<string, string[]> };
    expect(Object.keys(baseline.areas)).not.toContain('preferences');
    expect(Object.values(baseline.areas).flat().filter((path) => /renderer\/preferences\//.test(path))).toEqual([]);
  });
});
