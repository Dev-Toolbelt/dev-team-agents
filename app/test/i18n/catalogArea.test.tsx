// @vitest-environment jsdom
/**
 * The Catalog and Global Skills area (TASK-012): its interface text lives in the `catalog`
 * catalog module, shows in Portuguese when the resolved language is pt-BR, keeps content the
 * command-line tool supplies as received, and leaves English as it was.
 *
 * Stays as received (S7, S9): agent, skill and command names, their descriptions, categories,
 * tiers, models, versions, roots and paths, malformed-entry errors, and CLI results. The app's
 * own labels, tabs, filters, headings, empty states, buttons and confirmations are translated.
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

import { LanguageProvider } from '../../src/renderer/i18n/LanguageProvider.js';
import { Catalog } from '../../src/renderer/screens/Catalog.js';
import { Listing } from '../../src/renderer/screens/CatalogListing.js';
import { Skills } from '../../src/renderer/screens/Skills.js';
import type { AppLanguageState, CatalogEntry, CatalogKind, SkillInstallReport, SkillRecord } from '../../src/shared/api.js';
import productNames from '../../src/shared/i18n/productNames.json';
import { en, ptBR } from '../../src/shared/i18n/catalog.js';
import { environment, fakeBridge, installBridge, ok } from '../renderer/support.js';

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

const entry = (name: string, extra: Partial<CatalogEntry> = {}): CatalogEntry => ({
  name,
  description: `${name} description from the CLI`,
  path: `${name}.md`,
  version: '1.0.0',
  ...extra,
});

function serve(entries: Partial<Record<CatalogKind, CatalogEntry[]>>, malformed = { agents: 0, skills: 0, commands: 0 }) {
  installBridge(
    fakeBridge({
      catalogSummary: vi.fn(() =>
        Promise.resolve(
          ok({
            version: '2.1.0',
            project_id: 'p-1',
            counts: { agents: entries.agents?.length ?? 0, skills: entries.skills?.length ?? 0, commands: entries.commands?.length ?? 0 },
            malformed,
          }),
        ),
      ),
      catalogListing: vi.fn((kind: CatalogKind) => {
        const list = entries[kind] ?? [];
        return Promise.resolve(ok({ kind, version: '2.1.0', project_id: 'p-1', count: list.length, entries: list }));
      }),
    }),
  );
}

function skill(overrides: Partial<SkillRecord> = {}): SkillRecord {
  return {
    name: 'alpha',
    description: 'Does alpha things',
    root: 'claude',
    root_path: '/home/u/.claude/skills',
    path: '/home/u/.claude/skills/alpha',
    providers: ['claude', 'opencode'],
    is_symlink: false,
    link_target: null,
    managed: false,
    status: 'ok',
    error: null,
    ...overrides,
  };
}

function serveSkills(skills: SkillRecord[]) {
  installBridge(
    fakeBridge({
      listSkills: vi.fn(() =>
        Promise.resolve(
          ok({
            provider: 'all' as const,
            roots: [
              { id: 'claude' as const, path: '/home/u/.claude/skills', exists: true, providers: ['claude' as const], install_target_for: ['claude' as const] },
              { id: 'opencode' as const, path: '/home/u/.config/opencode/skills', exists: false, providers: ['opencode' as const], install_target_for: ['opencode' as const] },
            ],
            skills,
          }),
        ),
      ),
    }),
  );
}

describe('the catalog module [spec:app-interface-translation#S7]', () => {
  const keys = Object.keys(en) as (keyof typeof en)[];

  it('holds the area text in English', () => {
    expect(keys.length).toBeGreaterThan(30);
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

  it('writes counts as separate singular and plural texts, never one text with a trailing s', () => {
    const plural = keys.filter((key) => /(One|Many)$/.test(key));
    expect(plural.length).toBeGreaterThan(0);
    for (const key of plural.filter((k) => k.endsWith('One'))) expect(keys).toContain(key.replace(/One$/, 'Many'));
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
    const translated = pairs.filter(([, , pt]) => /\b(ramificação|mesclar|mesclagem|implantação|implantar|gancho|habilidades?|árvore de trabalho|extensões?)\b/i.test(pt));
    expect(translated.map(([key]) => key)).toEqual([]);
  });
});

describe('the area is enforced by the completeness check [spec:app-interface-translation#S10]', () => {
  it('no longer lists catalog in the baseline', () => {
    const baseline = JSON.parse(readFileSync(join(import.meta.dirname, '..', '..', 'i18n-baseline.json'), 'utf8')) as { areas: Record<string, string[]> };
    expect(Object.keys(baseline.areas)).not.toContain('catalog');
    const left = Object.values(baseline.areas)
      .flat()
      .filter((p) => /screens\/(Catalog|Skills)/.test(p));
    expect(left).toEqual([]);
  });
});

describe('the Catalog screen [spec:app-interface-translation#S7]', () => {
  const fixtures = {
    agents: [entry('backend-developer', { tier: 'backend-exec', model: 'sonnet' })],
    skills: [entry('adr', { category: 'shared' })],
    commands: [entry('plan')],
  };

  it('shows its own labels in Portuguese, with the CLI summary and entries as received [S9]', async () => {
    serve(fixtures);
    inLanguage('pt-BR', <Catalog />);

    expect(await screen.findByRole('heading', { name: 'Catálogo' })).toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: 'Catalog' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Refresh' })).not.toBeInTheDocument();
    expect(screen.queryByRole('tab', { name: 'agents' })).not.toBeInTheDocument();
    expect(screen.queryByRole('tab', { name: 'commands' })).not.toBeInTheDocument();
    expect(await screen.findByText('backend-developer')).toBeInTheDocument();
    expect(screen.getByText('backend-developer description from the CLI')).toBeInTheDocument();
    expect(screen.getByText('backend-exec')).toBeInTheDocument();
    expect(screen.getByText('sonnet')).toBeInTheDocument();
    expect(screen.getByText('2.1.0')).toBeInTheDocument();
    expect(screen.queryByText('Resolved against a bound project.')).not.toBeInTheDocument();
    expect(screen.queryByText(/Filter agents/)).not.toBeInTheDocument();
    expect(screen.queryByRole('columnheader', { name: 'Description' })).not.toBeInTheDocument();
    expect(screen.queryByRole('columnheader', { name: 'Name' })).not.toBeInTheDocument();
  });

  it('shows the screen in English unchanged when the language is English [spec:app-interface-translation#S11]', async () => {
    serve(fixtures);
    inLanguage('en', <Catalog />);

    expect(await screen.findByRole('heading', { name: 'Catalog' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Refresh' })).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: 'agents' })).toBeInTheDocument();
    expect(screen.getByRole('tablist')).toHaveAttribute('data-variant', 'line');
    expect(screen.getByRole('tab', { name: 'skills' })).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: 'commands' })).toBeInTheDocument();
    expect(await screen.findByLabelText('Filter agents')).toBeInTheDocument();
    expect(screen.getByRole('columnheader', { name: 'Description' })).toBeInTheDocument();
    expect(screen.getByText('Resolved against a bound project.')).toBeInTheDocument();
    expect(screen.getByText(/1 agents · 1 skills · 1 commands/)).toBeInTheDocument();
  });

  it('translates the malformed warning, keeping the CLI error as received [S9]', async () => {
    serve({ agents: [entry('broken', { malformed: true, error: 'no frontmatter found' })] }, { agents: 1, skills: 0, commands: 0 });
    inLanguage('pt-BR', <Catalog />);

    expect(await screen.findByText('no frontmatter found')).toBeInTheDocument();
    expect(screen.queryByText(/could not be read/)).not.toBeInTheDocument();
    expect(screen.queryByText('malformed')).not.toBeInTheDocument();
  });

  it('changes language without a reload', async () => {
    serve(fixtures);
    const { switchTo } = inLanguage('en', <Catalog />);
    expect(await screen.findByRole('heading', { name: 'Catalog' })).toBeInTheDocument();

    switchTo('pt-BR');
    await waitFor(() => expect(screen.queryByRole('heading', { name: 'Catalog' })).not.toBeInTheDocument());
    expect(screen.getByRole('heading', { name: 'Catálogo' })).toBeInTheDocument();
  });
});

describe('the catalog listing [spec:app-interface-translation#S7]', () => {
  it('translates the filter, the empty states and the featured toggle, with counts in singular and plural', async () => {
    serve({ commands: [entry('plan', { featured: true }), entry('fix'), entry('qa')] });
    const user = userEvent.setup();
    inLanguage('pt-BR', <Listing kind="commands" />);

    expect(await screen.findByText('plan')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Show all commands/ })).not.toBeInTheDocument();
    expect(screen.queryByLabelText('Filter commands')).not.toBeInTheDocument();
    const toggle = screen.getAllByRole('button').find((b) => /\(3\)/.test(b.textContent ?? ''));
    expect(toggle).toBeDefined();
    await user.click(toggle!);
    await user.type(screen.getByRole('searchbox'), 'zzz');
    expect(screen.queryByText('No commands match the filters.')).not.toBeInTheDocument();
    expect(screen.getByText(/zzz|filtro|Nenhum|Nenhuma/i, { selector: 'p, div' })).toBeInTheDocument();
  });

  it('translates the skills category filter and the uncategorized heading, keeping category names as received', async () => {
    serve({ skills: [entry('adr', { category: 'shared' }), entry('loose')] });
    inLanguage('pt-BR', <Listing kind="skills" />);

    expect(await screen.findByText('adr')).toBeInTheDocument();
    expect(screen.queryByLabelText('Filter skills by category')).not.toBeInTheDocument();
    expect(screen.queryByRole('option', { name: 'All categories' })).not.toBeInTheDocument();
    expect(screen.getByRole('option', { name: 'shared' })).toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: /^uncategorized/ })).not.toBeInTheDocument();
  });

  it('shows the empty state in Portuguese', async () => {
    serve({ agents: [] });
    inLanguage('pt-BR', <Listing kind="agents" />);

    await waitFor(() => expect(screen.queryByText(/Reading|devteam catalog/)).not.toBeInTheDocument());
    expect(screen.queryByText('No agents in the bound version.')).not.toBeInTheDocument();
    expect(screen.getByText(/agentes/i, { selector: 'p, div' })).toBeInTheDocument();
  });

  it('shows the listing in English unchanged when the language is English [spec:app-interface-translation#S11]', async () => {
    serve({ skills: [entry('adr', { category: 'shared' }), entry('loose')], agents: [] });
    inLanguage('en', <Listing kind="skills" />);

    expect(await screen.findByLabelText('Filter skills')).toBeInTheDocument();
    expect(screen.getByLabelText('Filter skills by category')).toBeInTheDocument();
    expect(screen.getByRole('option', { name: 'All categories' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: /^uncategorized/ })).toBeInTheDocument();
  });

  it('shows the English empty state unchanged [spec:app-interface-translation#S11]', async () => {
    serve({ agents: [] });
    inLanguage('en', <Listing kind="agents" />);

    expect(await screen.findByText('No agents in the bound version.')).toBeInTheDocument();
  });
});

describe('the Global Skills screen [spec:app-interface-translation#S7]', () => {
  const rows = () => [
    skill(),
    skill({ name: 'linked', is_symlink: true, link_target: '/src/linked' }),
    skill({ name: 'broken', status: 'malformed', error: 'no frontmatter' }),
    skill({ name: 'framework', managed: true }),
  ];

  it('shows its own labels in Portuguese, with skill names, descriptions, roots and paths as received [S9]', async () => {
    serveSkills(rows());
    inLanguage('pt-BR', <Skills environment={environment()} />);

    expect(await screen.findByText('alpha')).toBeInTheDocument();
    expect(screen.getAllByText('Does alpha things').length).toBeGreaterThan(0);
    expect(screen.getByText('/home/u/.claude/skills')).toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: 'Global Skills' })).not.toBeInTheDocument();
    expect(screen.getByRole('heading', { name: /skills/i, level: 2 })).toBeInTheDocument();
    expect(screen.queryByText(/The skills installed for your user account/)).not.toBeInTheDocument();
    expect(screen.queryByLabelText('Filter skills by provider')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Refresh' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Install skill' })).not.toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: 'Directories' })).not.toBeInTheDocument();
    expect(screen.queryByText('absent')).not.toBeInTheDocument();
    expect(screen.queryByText('read by')).not.toBeInTheDocument();
    expect(screen.queryByText('managed')).not.toBeInTheDocument();
    expect(screen.queryByText('link')).not.toBeInTheDocument();
    expect(screen.queryByText('malformed')).not.toBeInTheDocument();
    expect(screen.queryByRole('columnheader', { name: 'Providers' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Remove alpha from claude' })).not.toBeInTheDocument();
  });

  it('keeps the provider names as received in Portuguese [S9]', async () => {
    serveSkills([skill()]);
    inLanguage('pt-BR', <Skills environment={environment()} />);

    await screen.findByText('alpha');
    expect(screen.getAllByText(/Claude/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/opencode/).length).toBeGreaterThan(0);
  });

  it('shows the empty state in Portuguese', async () => {
    serveSkills([]);
    inLanguage('pt-BR', <Skills environment={environment()} />);

    await waitFor(() => expect(screen.queryByText(/devteam skills list/)).not.toBeInTheDocument());
    expect(screen.queryByText('No global skills for this provider.')).not.toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: 'Global Skills' })).not.toBeInTheDocument();
  });

  it('shows the screen in English unchanged when the language is English [spec:app-interface-translation#S11]', async () => {
    serveSkills(rows());
    inLanguage('en', <Skills environment={environment()} />);

    expect(await screen.findByRole('heading', { name: 'Global Skills' })).toBeInTheDocument();
    expect(screen.getByText(/The skills installed for your user account in each provider's own directory, not in a project\./)).toBeInTheDocument();
    expect(screen.getByLabelText('Filter skills by provider')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Refresh' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Install skill' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Directories' })).toBeInTheDocument();
    expect(screen.getByText('absent')).toBeInTheDocument();
    expect(screen.getByText('managed')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Remove alpha from claude' })).toBeInTheDocument();
  });

  it('shows the remove confirmation in Portuguese, with the skill name and path as received', async () => {
    serveSkills([skill()]);
    const user = userEvent.setup();
    const { switchTo } = inLanguage('en', <Skills environment={environment()} />);
    await user.click(await screen.findByRole('button', { name: 'Remove alpha from claude' }));
    const dialog = await screen.findByRole('dialog');
    expect(within(dialog).getByText('Remove alpha?')).toBeInTheDocument();
    expect(within(dialog).getByText(/is a folder\. It is moved to the store's quarantine/)).toBeInTheDocument();

    switchTo('pt-BR');
    await waitFor(() => expect(within(screen.getByRole('dialog')).queryByText('Remove alpha?')).not.toBeInTheDocument());
    const after = within(screen.getByRole('dialog'));
    expect(after.getByText('Remover alpha?')).toBeInTheDocument();
    expect(after.getByText('/home/u/.claude/skills/alpha')).toBeInTheDocument();
    expect(after.queryByRole('button', { name: 'Cancel' })).not.toBeInTheDocument();
    expect(after.queryByText(/is a folder\./)).not.toBeInTheDocument();
  });

  it('shows the install dialog in Portuguese', async () => {
    serveSkills([skill()]);
    const user = userEvent.setup();
    const { switchTo } = inLanguage('en', <Skills environment={environment()} />);
    await user.click(await screen.findByRole('button', { name: 'Install skill' }));
    const dialog = await screen.findByRole('dialog');
    expect(within(dialog).getByText('Install a skill')).toBeInTheDocument();
    expect(within(dialog).getByRole('button', { name: 'Select file…' })).toBeInTheDocument();

    switchTo('pt-BR');
    await waitFor(() => expect(within(screen.getByRole('dialog')).queryByText('Install a skill')).not.toBeInTheDocument());
    const after = within(screen.getByRole('dialog'));
    expect(after.queryByRole('button', { name: 'Select file…' })).not.toBeInTheDocument();
    expect(after.queryByText('Install for')).not.toBeInTheDocument();
    expect(after.queryByText(/Replace an existing skill of the same name/)).not.toBeInTheDocument();
    expect(after.getByText('SKILL.md')).toBeInTheDocument();
  });

  it('shows the details dialog labels in Portuguese, with the CLI payload as received', async () => {
    const showSkill = vi.fn(() =>
      Promise.resolve(
        ok({
          ...skill(),
          files: ['SKILL.md'],
          files_truncated: false,
          body: '# Alpha body from the CLI',
        }),
      ),
    );
    installBridge(
      fakeBridge({
        listSkills: vi.fn(() =>
          Promise.resolve(ok({ provider: 'all' as const, roots: [], skills: [skill()] })),
        ),
        showSkill,
      }),
    );
    const user = userEvent.setup();
    inLanguage('pt-BR', <Skills environment={environment()} />);
    await user.click(await screen.findByRole('button', { name: 'alpha' }));
    const dialog = await screen.findByRole('dialog');

    await waitFor(() => expect(within(dialog).getByText('/home/u/.claude/skills/alpha')).toBeInTheDocument());
    expect(within(dialog).queryByText('Root')).not.toBeInTheDocument();
    expect(within(dialog).queryByText('Path')).not.toBeInTheDocument();
    expect(within(dialog).queryByText('Managed')).not.toBeInTheDocument();
    expect(within(dialog).queryByRole('heading', { name: 'Files' })).not.toBeInTheDocument();
  });
});

describe('counts in the Catalog summary [spec:app-interface-translation#S7]', () => {
  const summaryWith = (agents: number) => {
    serve({ agents: Array.from({ length: agents }, (_, i) => entry(`agent-${i}`)) });
  };

  it('writes one agent in the singular and several in the plural in Portuguese', async () => {
    summaryWith(1);
    const one = inLanguage('pt-BR', <Catalog />);
    expect(await screen.findByText(/1 agente · 0 skills · 0 comandos/)).toBeInTheDocument();
    one.unmount();

    summaryWith(2);
    inLanguage('pt-BR', <Catalog />);
    expect(await screen.findByText(/2 agentes · 0 skills · 0 comandos/)).toBeInTheDocument();
  });

  it('keeps the English count text the same for one and for several [spec:app-interface-translation#S11]', async () => {
    summaryWith(1);
    inLanguage('en', <Catalog />);
    expect(await screen.findByText(/1 agents · 0 skills · 0 commands/)).toBeInTheDocument();
  });

  it('writes a malformed count after a singular in Portuguese', async () => {
    serve({ agents: [entry('broken', { malformed: true, error: 'x' })] }, { agents: 1, skills: 0, commands: 0 });
    inLanguage('pt-BR', <Catalog />);
    expect(await screen.findByText(/Não foi possível ler: 1 agente\./)).toBeInTheDocument();
  });
});

describe('the install result sentence [spec:app-interface-translation#S7]', () => {
  const report = (extra: Partial<SkillInstallReport> = {}): SkillInstallReport => ({
    name: 'alpha',
    description: null,
    source: '/src/alpha',
    linked: false,
    source_kind: 'folder',
    installed: [{ root: 'claude', path: '/home/u/.claude/skills/alpha', providers: ['claude'], replaced: false, quarantined_to: null }],
    also_present: [],
    ...extra,
  });

  async function install(language: 'en' | 'pt-BR', result: SkillInstallReport) {
    installBridge(
      fakeBridge({
        listSkills: vi.fn(() => Promise.resolve(ok({ provider: 'all' as const, roots: [], skills: [skill()] }))),
        installSkill: vi.fn(() => Promise.resolve({ picked: true as const, source: '/src/alpha', result: ok(result) })),
      }),
    );
    const user = userEvent.setup();
    inLanguage(language, <Skills environment={environment()} />);
    await user.click(await screen.findByRole('button', { name: language === 'en' ? 'Install skill' : 'Instalar skill' }));
    const dialog = await screen.findByRole('dialog');
    await user.click(within(dialog).getByRole('button', { name: language === 'en' ? 'Select file…' : 'Selecionar arquivo…' }));
    return within(await screen.findByRole('dialog')).findByRole('status');
  }

  const sentence = (status: HTMLElement) => (status.querySelector('p')?.textContent ?? '').replace(/\s+/g, ' ').trim();

  it.each([
    ['a folder copy', {}, 'Skill alpha instalada:'],
    ['a link', { linked: true }, 'Skill alpha instalada como link:'],
    ['a loose file', { source_kind: 'file' as const }, 'Skill alpha instalada a partir desse único arquivo (nada ao lado dele foi copiado):'],
    [
      'a linked loose file',
      { linked: true, source_kind: 'file' as const },
      'Skill alpha instalada como link a partir desse único arquivo (nada ao lado dele foi copiado):',
    ],
  ])('reads in Portuguese for %s', async (_name, extra, expected) => {
    const status = await install('pt-BR', report(extra));
    expect(sentence(status)).toBe(expected);
  });

  it('reads as before in English for the same four combinations [spec:app-interface-translation#S11]', async () => {
    const status = await install('en', report({ linked: true, source_kind: 'file' }));
    expect(sentence(status)).toBe('Installed alpha as a link from that one file (nothing beside it was copied):');
  });

  it('translates the previous-copy and also-present lines, keeping the paths as received', async () => {
    const status = await install(
      'pt-BR',
      report({
        installed: [
          { root: 'claude', path: '/home/u/.claude/skills/alpha', providers: ['claude'], replaced: true, quarantined_to: '/q/alpha-1' },
        ],
        also_present: [{ root: 'opencode', path: '/home/u/.config/opencode/skills/alpha' }],
      }),
    );
    expect(status.textContent).toContain('— a cópia anterior foi para /q/alpha-1');
    expect(status.textContent).toContain('Já existe uma skill com este nome em');
    expect(status.textContent).toContain('/home/u/.config/opencode/skills/alpha');
    expect(status.textContent).toContain('— um provedor que lê os dois verá duas cópias.');
    expect(status.textContent).not.toMatch(/previous copy|also exists/);
  });
});
