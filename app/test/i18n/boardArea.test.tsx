// @vitest-environment jsdom
/**
 * The Task board and canvas area (TASK-008): its interface text lives in the `board` catalog
 * module, shows in Portuguese when the resolved language is pt-BR, keeps content the app does not
 * control as received, and leaves English as it was.
 *
 * What the app writes itself (labels, column names, toolbar names, empty states, the outline's
 * "Session:" prefix) is translated. What comes from the task board feed and the task graph
 * (ADR-0018, ADR-0063: project roots, session branches, task and node titles, descriptions, agent
 * names, PR numbers) stays as received. The product names Claude Code, Codex and opencode stay.
 *
 * The English literals are the area's text before the move (S11). The tests name no catalog key.
 * A count such as "10 tasks" is written as a `...One` and a `...Many` key, so the catalog test
 * checks placeholders only, not the plural typing that sprint 3 adds.
 */
import '../renderer/setup.js';
import '@testing-library/jest-dom/vitest';

import { cleanup, render as renderScreen, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import type { ReactElement } from 'react';
import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from 'vitest';

import { LanguageProvider } from '../../src/renderer/i18n/LanguageProvider.js';
import { Board } from '../../src/renderer/screens/Board.js';
import { PrBadge } from '../../src/renderer/screens/PrBadge.js';
import type { AppLanguageState, BoardFeed, TaskGraphResult } from '../../src/shared/api.js';
import { en, ptBR } from '../../src/shared/i18n/board.js';
import productNames from '../../src/shared/i18n/productNames.json';
import { NOW, boardProject, boardSession, boardTask, tasksOf } from '../fixtures/board.js';
import { sampleGraph } from '../fixtures/canvasGraph.js';
import { boardFeed, fakeBridge, installBridge } from '../renderer/support.js';

// React Flow measures its pane and nodes; jsdom lays nothing out (same stand-ins as canvas.test.tsx).
const sizes: [string, PropertyDescriptor | undefined][] = [];
beforeAll(() => {
  for (const key of ['offsetWidth', 'offsetHeight', 'clientWidth', 'clientHeight'] as const) {
    sizes.push([key, Object.getOwnPropertyDescriptor(HTMLElement.prototype, key)]);
    Object.defineProperty(HTMLElement.prototype, key, { configurable: true, get: () => (key.endsWith('Width') ? 1600 : 1000) });
  }
  if (typeof (globalThis as { DOMMatrixReadOnly?: unknown }).DOMMatrixReadOnly === 'undefined') {
    (globalThis as { DOMMatrixReadOnly?: unknown }).DOMMatrixReadOnly = class {
      m22: number;
      constructor(transform?: string) {
        const scale = /scale\(([\d.]+)\)/.exec(transform ?? '')?.[1];
        this.m22 = scale === undefined ? 1 : Number(scale);
      }
    };
  }
});
afterAll(() => {
  for (const [key, descriptor] of sizes) {
    if (descriptor !== undefined) Object.defineProperty(HTMLElement.prototype, key, descriptor);
    else delete (HTMLElement.prototype as unknown as Record<string, unknown>)[key];
  }
});

afterEach(() => {
  cleanup();
  localStorage.clear();
  vi.restoreAllMocks();
});

const clock = () => NOW * 1000;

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

/** Three sessions: 3 to do, 2 in progress, 5 done in 10 tasks, as in board.test.tsx. */
function projectA() {
  return boardProject({
    project_id: 'proj-a',
    root: '/repo/storefront',
    sessions: [
      boardSession({ session_id: 'a1', provider: 'claude', tasks: tasksOf('a1-', 1, 1, 1) }),
      boardSession({ session_id: 'a2', provider: 'codex', branch: 'fix/cart', status: 'idle', tasks: tasksOf('a2-', 1, 1, 3) }),
      boardSession({ session_id: 'a3', provider: 'claude', status: 'ended', tasks: tasksOf('a3-', 1, 0, 1) }),
    ],
  });
}

function mountBoard(language: 'en' | 'pt-BR', feed: BoardFeed, graph: TaskGraphResult = { ok: true, graph: sampleGraph() }) {
  installBridge(
    fakeBridge({
      taskBoard: vi.fn(() => Promise.resolve(feed)),
      refreshTaskBoard: vi.fn(() => Promise.resolve(feed)),
      onTaskBoard: vi.fn(() => () => undefined),
      taskGraph: vi.fn(() => Promise.resolve(graph)),
      onTaskGraph: vi.fn(() => () => undefined),
      openTaskLink: vi.fn(() => Promise.resolve({ ok: true as const })),
    }),
  );
  return inLanguage(language, <Board clock={clock} />);
}

const sampleFeed = () => boardFeed({ projects: [projectA()] });

/** The canvas needs a project tab: the card is found by the project's own name, which is not translated. */
async function openProjectTab(user: ReturnType<typeof userEvent.setup>) {
  const card = await screen.findByText('storefront');
  await user.click(card.closest('button')!);
}

/** The Board/Canvas switch is the pair of buttons that carry aria-pressed; its group name is translated. */
async function viewSwitchButton(index: number): Promise<HTMLElement> {
  await waitFor(() => expect(document.querySelectorAll('button[aria-pressed]').length).toBeGreaterThanOrEqual(2));
  return Array.from(document.querySelectorAll<HTMLElement>('button[aria-pressed]'))[index]!;
}

describe('the board catalog module [spec:app-interface-translation#S3]', () => {
  const keys = Object.keys(en) as (keyof typeof en)[];

  it('holds the area text in English', () => {
    expect(keys.length).toBeGreaterThan(60);
    for (const key of keys) expect(typeof en[key]).toBe('string');
  });

  it('has a non-empty Portuguese value for every key', () => {
    expect(keys.length).toBeGreaterThan(0);
    const empty = keys.filter((key) => String(ptBR[key] ?? '').trim() === '');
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

  it('writes each count as a One and a Many key', () => {
    const ones = keys.filter((key) => key.endsWith('One'));
    expect(ones.length).toBeGreaterThan(0);
    for (const key of ones) expect(keys).toContain(key.replace(/One$/, 'Many'));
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
    const translated = pairs.filter(([, , pt]) => /\b(ramificação|mesclar|mesclagem|implantação|implantar|gancho|habilidade|árvore de trabalho)\b/i.test(pt));
    expect(translated.map(([key]) => key)).toEqual([]);
  });
});

describe('the area is enforced by the completeness check [spec:app-interface-translation#S3]', () => {
  it('no longer lists board in the baseline', () => {
    const baseline = JSON.parse(readFileSync(join(import.meta.dirname, '..', '..', 'i18n-baseline.json'), 'utf8')) as { areas: Record<string, string[]> };
    expect(Object.keys(baseline.areas)).not.toContain('board');
    expect(Object.values(baseline.areas).flat().filter((p) => /renderer\/(screens\/(Board|Canvas)|cards\/|boardModel|canvasModel|taskLinks)/.test(p))).toEqual([]);
  });
});

describe('the board overview [spec:app-interface-translation#S3]', () => {
  it('shows Portuguese when the language is pt-BR, and the project, branches and product names as received [S9]', async () => {
    mountBoard('pt-BR', sampleFeed());

    expect(await screen.findByText('storefront')).toBeInTheDocument();
    expect(screen.queryByRole('list', { name: 'Projects with tasks' })).not.toBeInTheDocument();
    for (const english of ['To do', 'In progress', 'Done', '10 tasks', '3 sessions (1 active)']) expect(screen.queryByText(new RegExp(english.replace(/[()]/g, '\\$&')))).not.toBeInTheDocument();
    expect(screen.getAllByRole('img', { name: 'Claude Code' }).length).toBeGreaterThan(0);
    expect(screen.getAllByRole('img', { name: 'Codex' }).length).toBeGreaterThan(0);
    expect(screen.queryByRole('img', { name: /to do, .* in progress/ })).not.toBeInTheDocument();
  });

  it('says in Portuguese when no project has tasks', async () => {
    mountBoard('pt-BR', boardFeed({ projects: [] }));
    await waitFor(() => expect(document.body.textContent?.length ?? 0).toBeGreaterThan(20));
    expect(screen.queryByText(/No project has tasks yet/)).not.toBeInTheDocument();
  });

  it('says in Portuguese when the task stream is off, with the detail as received [S9]', async () => {
    mountBoard('pt-BR', boardFeed({ status: 'unavailable', detail: 'devteam could not watch tasks: store is ahead' }));
    expect(await screen.findByText(/store is ahead/)).toBeInTheDocument();
    expect(screen.queryByText('The task board is off')).not.toBeInTheDocument();
  });

  it('shows the same overview in English unchanged when the language is English [spec:app-interface-translation#S11]', async () => {
    mountBoard('en', sampleFeed());
    const list = await screen.findByRole('list', { name: 'Projects with tasks' });
    expect(list).toHaveTextContent('3 sessions (1 active)');
    expect(list).toHaveTextContent('10 tasks');
    expect(within(list).getByText('To do')).toBeInTheDocument();
    expect(within(list).getByText('In progress')).toBeInTheDocument();
    expect(within(list).getByText('Done')).toBeInTheDocument();
    expect(within(list).getByRole('img', { name: '3 to do, 2 in progress, 0 in review, 5 done' })).toBeInTheDocument();
  });

  it('says in English when no project has tasks [spec:app-interface-translation#S11]', async () => {
    mountBoard('en', boardFeed({ projects: [] }));
    expect(await screen.findByText(/No project has tasks yet/)).toBeInTheDocument();
  });
});

describe('a project tab and its board columns [spec:app-interface-translation#S3]', () => {
  it('shows the tab, the view switch and the columns in Portuguese, and the task titles as received [S9]', async () => {
    const user = userEvent.setup();
    const project = boardProject({
      project_id: 'proj-a',
      root: '/repo/storefront',
      sessions: [boardSession({ session_id: 's1', provider: 'claude', tasks: [boardTask({ content: 'Wire the cart', status: 'in_progress', column: 'in_progress' })] })],
    });
    mountBoard('pt-BR', boardFeed({ projects: [project] }));
    await openProjectTab(user);

    expect(await screen.findByText('Wire the cart')).toBeInTheDocument();
    expect(screen.queryByRole('tab', { name: 'Overview' })).not.toBeInTheDocument();
    expect(screen.queryByRole('group', { name: 'View' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Canvas' })).not.toBeInTheDocument();
    expect(screen.queryByRole('group', { name: 'Kanban columns', hidden: true })).not.toBeInTheDocument();
    expect(screen.queryByText('In review')).not.toBeInTheDocument();
  });

  it('shows the All sessions chip and the Filters group in Portuguese [spec:app-interface-translation#S3]', async () => {
    const user = userEvent.setup();
    const project = boardProject({ project_id: 'proj-a', root: '/repo/storefront', sessions: [boardSession({ session_id: 's1' })] });
    mountBoard('pt-BR', boardFeed({ projects: [project] }));
    await openProjectTab(user);

    expect(await screen.findByRole('button', { name: 'Todas as sessões' })).toHaveAttribute('aria-pressed', 'true');
    expect(screen.getByRole('group', { name: 'Filtros' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'All sessions' })).not.toBeInTheDocument();
  });

  it('shows the same tab in English unchanged [spec:app-interface-translation#S11]', async () => {
    const user = userEvent.setup();
    mountBoard('en', sampleFeed());
    await openProjectTab(user);
    expect(await screen.findByRole('group', { name: 'View' })).toBeInTheDocument();
    expect(screen.getByRole('group', { name: 'Kanban columns' })).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: 'Overview' })).toBeInTheDocument();
  });
});

describe('the canvas [spec:app-interface-translation#S3]', () => {
  async function openCanvasInPortuguese(user: ReturnType<typeof userEvent.setup>) {
    mountBoard('pt-BR', sampleFeed());
    await openProjectTab(user);
    await user.click(await viewSwitchButton(1));
    return screen.findByRole('toolbar', undefined, { timeout: 5_000 });
  }

  it('names the toolbar controls in Portuguese', async () => {
    const user = userEvent.setup();
    const toolbar = await openCanvasInPortuguese(user);
    const names = within(toolbar).getAllByRole('button').map((button) => button.getAttribute('aria-label') ?? button.textContent ?? '');
    expect(names.length).toBeGreaterThan(5);
    for (const english of ['Fit view', 'Zoom in', 'Zoom out', 'Focus', 'Token heatmap', 'Hide finished older than 1 day', 'Outline', 'Full screen']) {
      expect(names).not.toContain(english);
    }
    expect(toolbar).not.toHaveAttribute('aria-label', 'Canvas controls');
    expect(screen.queryByRole('region', { name: 'Canvas' })).not.toBeInTheDocument();
  });

  it('shows the outline in Portuguese, with the node titles and agent names as received [S9]', async () => {
    const user = userEvent.setup();
    await openCanvasInPortuguese(user);
    await user.click(screen.getByRole('button', { name: 'Expandir tudo' }));
    const tree = screen.getByRole('tree');
    expect(tree).not.toHaveAttribute('aria-label', 'Canvas outline');
    const items = within(tree).getAllByRole('treeitem');
    expect(items[0]).toHaveAccessibleName(/Cart rework/);
    expect(items[0]).not.toHaveAccessibleName(/Session:/);
    expect(within(tree).getByRole('treeitem', { name: /Build the cart API/ })).toBeInTheDocument();
    expect(within(tree).getByRole('treeitem', { name: /backend-developer/ })).toBeInTheDocument();
    expect(screen.queryByRole('textbox', { name: 'Search canvas hierarchy' })).not.toBeInTheDocument();
  });

  it('says in Portuguese when the installed CLI has no graph command, with the devteam name as received [spec:app-interface-translation#S9]', async () => {
    const user = userEvent.setup();
    mountBoard('pt-BR', sampleFeed(), { ok: false, reason: 'unsupported', detail: null });
    await openProjectTab(user);
    await user.click(await viewSwitchButton(1));
    await waitFor(() => expect(screen.queryByText('The installed devteam CLI does not support the canvas')).not.toBeInTheDocument());
    await waitFor(() => expect(document.body.textContent).toMatch(/devteam/));
    expect(document.body.textContent).not.toContain('does not support the canvas');
  });

  it('shows the canvas in English unchanged when the language is English [spec:app-interface-translation#S11]', async () => {
    const user = userEvent.setup();
    mountBoard('en', sampleFeed());
    await openProjectTab(user);
    await user.click(within(await screen.findByRole('group', { name: 'View' })).getByRole('button', { name: 'Canvas' }));
    const toolbar = await screen.findByRole('toolbar', { name: 'Canvas controls' }, { timeout: 5_000 });
    for (const name of ['Fit view', 'Zoom in', 'Zoom out', 'Token heatmap', 'Outline', 'Full screen']) {
      expect(within(toolbar).getByRole('button', { name })).toBeInTheDocument();
    }
    expect(screen.getByRole('tree', { name: 'Canvas outline' })).toBeInTheDocument();
    expect(within(screen.getByRole('tree', { name: 'Canvas outline' })).getAllByRole('treeitem')[0]).toHaveAccessibleName(/Session: Cart rework/);
  });
});


describe('the pull request and merge request badge [spec:app-interface-translation#S3]', () => {
  const request = { project_id: 'p', session_id: 's', task_key: null, link: { type: 'pr' as const, index: 0, expect: '45' } };

  it('names the action in Portuguese and keeps the number as received [S9]', () => {
    installBridge(fakeBridge({}));
    inLanguage('pt-BR', (
      <>
        <PrBadge pr={{ kind: 'pr', number: 45, url: 'https://github.com/acme/shop/pull/45', state: 'open' }} request={request} />
        <PrBadge pr={{ kind: 'mr', number: 7, url: 'https://gitlab.com/acme/shop/-/merge_requests/7', state: 'open' }} request={request} />
      </>
    ));
    expect(screen.getByRole('button', { name: 'Abrir pull request #45 no navegador' })).toHaveTextContent('#45');
    expect(screen.getByRole('button', { name: 'Abrir merge request !7 no navegador' })).toHaveTextContent('!7');
    expect(screen.queryByRole('button', { name: /in browser/ })).not.toBeInTheDocument();
  });

  it('keeps the English name unchanged [spec:app-interface-translation#S11]', () => {
    installBridge(fakeBridge({}));
    inLanguage('en', <PrBadge pr={{ kind: 'pr', number: 45, url: 'https://github.com/acme/shop/pull/45', state: 'open' }} request={request} />);
    expect(screen.getByRole('button', { name: 'Open pull request #45 in browser' })).toBeInTheDocument();
  });
});
