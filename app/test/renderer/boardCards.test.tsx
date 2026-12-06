// @vitest-environment jsdom
/**
 * The project kanban after the UX polish (spec task-board criteria 28 to 30): session chips as the
 * session filter, the usage and badge rows of a card, the whole card opening a read-only task
 * details dialog, and what that dialog shows.
 */
import './setup.js';
import '@testing-library/jest-dom/vitest';

import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import type { ReactElement } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { LanguageProvider } from '../../src/renderer/i18n/LanguageProvider.js';
import { Board } from '../../src/renderer/screens/Board.js';
import type { AppLanguageState, BoardFeed, BoardProject, BoardTask, TaskGraph } from '../../src/shared/api.js';
import { NOW, boardProject, boardSession, boardTask, directTask } from '../fixtures/board.js';
import { sampleGraph } from '../fixtures/canvasGraph.js';
import { boardFeed, fakeBridge, installBridge } from './support.js';

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const clock = () => NOW * 1000;
const PR_URL = 'https://github.com/acme/shop/pull/42';

const priced = (usd: string) => ({
  known_usd: usd,
  state: 'known' as const,
  priced_tokens: 1000,
  total_tokens: 1000,
  basis: 'snapshot' as const,
  source: 'fixture',
  as_of: '2026-12-02',
});

/** The sample graph with a priced agent node (s1:t4) and a priced main node standing for s1's direct work. */
function graph(): TaskGraph {
  const base = sampleGraph();
  const nodes = base.nodes.map((node) => {
    if (node.id === 'span:s1:a') {
      return {
        ...node,
        model: 'opus-5',
        cost: priced('0.58'),
        model_costs: [
          { provider: 'anthropic', model: 'opus-5', ...priced('0.5'), calls: 3 },
          { provider: 'anthropic', model: 'haiku-5', ...priced('0.08'), calls: 1 },
        ],
      };
    }
    if (node.id === 'main:s1') return { ...node, task_key: 'direct', subtree_tokens: 12_000, cost: priced('0.10'), subtree_cost: priced('2.00') };
    return node;
  });
  return { ...base, nodes };
}

const agentTask = (overrides: Partial<BoardTask> = {}) =>
  boardTask({
    key: 't4',
    content: 'backend-developer: Build the cart API',
    kind: 'agent',
    status: 'in_progress',
    column: 'in_progress',
    pr: { kind: 'pr', number: 42, url: PR_URL, state: 'open' },
    refs: [{ system: 'jira', key: 'PROJ-12', url: 'https://jira.example.com/browse/PROJ-12' }],
    worktree: { path: '.worktrees/feat/cart', branch: 'feat/cart' },
    ...overrides,
  });

function project(extra: readonly BoardTask[] = [], s1Tasks: readonly BoardTask[] = [agentTask()]): BoardProject {
  return boardProject({
    project_id: 'proj-a',
    root: '/repo/storefront',
    sessions: [
      boardSession({
        session_id: 's1',
        title: 'Cart rework',
        branch: 'feat/cart',
        prs: [{ kind: 'pr', number: 77, url: 'https://github.com/acme/shop/pull/77', state: 'open', head: 'feat/cart' }],
        tasks: [...s1Tasks, boardTask({ key: 'plain', content: 'Write the migration' }), ...extra],
      }),
      boardSession({
        session_id: 's2',
        provider: 'codex',
        title: 'Old session',
        branch: 'fix/cart',
        tasks: [boardTask({ key: 't1', content: 'qa-specialist: Check the release', kind: 'agent', status: 'in_progress', column: 'in_progress' }), boardTask({ key: 'other', content: 'Other session task' })],
      }),
    ],
  });
}

interface Harness {
  readonly user: ReturnType<typeof userEvent.setup>;
  readonly bridge: ReturnType<typeof fakeBridge>;
  readonly push: (feed: BoardFeed) => void;
}

async function openKanban(
  board: BoardProject = project(),
  options: { graph?: TaskGraph | null; wrap?: (ui: ReactElement) => ReactElement } = {},
): Promise<Harness> {
  const feed = boardFeed({ projects: [board] });
  let push: (next: BoardFeed) => void = () => undefined;
  const result = options.graph === null ? { ok: false as const, reason: 'unavailable' as const, detail: null } : { ok: true as const, graph: options.graph ?? graph() };
  const bridge = fakeBridge({
    taskBoard: vi.fn(() => Promise.resolve(feed)),
    refreshTaskBoard: vi.fn(() => Promise.resolve(feed)),
    onTaskBoard: vi.fn((listener: (next: BoardFeed) => void) => {
      push = listener;
      return () => undefined;
    }),
    taskGraph: vi.fn(() => Promise.resolve(result)),
    openTaskLink: vi.fn(() => Promise.resolve({ ok: true as const })),
  });
  installBridge(bridge);
  const ui = <Board clock={clock} />;
  render(options.wrap === undefined ? ui : options.wrap(ui));
  const user = userEvent.setup();
  fireEvent.click((await screen.findByText('storefront')).closest('button')!);
  await screen.findByRole('tab', { name: 'storefront', selected: true });
  if (options.graph !== null) await waitFor(() => expect(bridge.taskGraph).toHaveBeenCalledWith('proj-a'));
  return { user, bridge, push: (next) => act(() => push(next)) };
}

const cardOf = (title: string) => {
  const opener = Array.from(document.querySelectorAll('[data-card-open]')).find((each) => each.textContent === title);
  if (opener === undefined) throw new Error(`No card titled ${title}`);
  return opener.closest('article')!;
};
const chips = () => within(screen.getByRole('list', { name: 'Sessions' })).getAllByRole('listitem');
// The first chip is `All sessions`; session `n` (0-based) is chip `n + 1`.
const chipButton = (index: number) => within(chips()[index + 1]!).getAllByRole('button')[0]!;
const allChip = () => within(chips()[0]!).getByRole('button', { name: 'All sessions' });
const todoColumn = () => screen.getByRole('region', { name: /^To do/ });

describe('Board — session chips as the filter', () => {
  it('[spec:task-board#28] selects a session on click: pressed chip, filtered kanban, the All sessions chip released', async () => {
    const { user } = await openKanban();

    await user.click(chipButton(1));

    expect(chipButton(1)).toHaveAttribute('aria-pressed', 'true');
    expect(chipButton(0)).toHaveAttribute('aria-pressed', 'false');
    expect(within(todoColumn()).getByText('Other session task')).toBeInTheDocument();
    expect(within(todoColumn()).queryByText('Write the migration')).not.toBeInTheDocument();
    expect(allChip()).toHaveAttribute('aria-pressed', 'false');
  });

  it('[spec:task-board#28] returns to all sessions when the selected chip is clicked again', async () => {
    const { user } = await openKanban();
    await user.click(chipButton(1));

    await user.click(chipButton(1));

    expect(chipButton(1)).toHaveAttribute('aria-pressed', 'false');
    expect(allChip()).toHaveAttribute('aria-pressed', 'true');
    expect(within(todoColumn()).getByText('Write the migration')).toBeInTheDocument();
    expect(within(todoColumn()).getByText('Other session task')).toBeInTheDocument();
  });

  it('[spec:task-board#28] renders no session select, and All sessions is pressed by default', async () => {
    await openKanban();

    expect(screen.queryByLabelText('Session')).not.toBeInTheDocument();
    expect(screen.queryByRole('combobox', { name: 'Session' })).not.toBeInTheDocument();
    expect(allChip()).toHaveAttribute('aria-pressed', 'true');
    expect(chipButton(0)).toHaveAttribute('aria-pressed', 'false');
  });

  it('[spec:task-board#28] clears the filter when the All sessions chip is clicked', async () => {
    const { user } = await openKanban();
    await user.click(chipButton(1));
    expect(allChip()).toHaveAttribute('aria-pressed', 'false');

    await user.click(allChip());

    expect(allChip()).toHaveAttribute('aria-pressed', 'true');
    expect(chipButton(1)).toHaveAttribute('aria-pressed', 'false');
    expect(within(todoColumn()).getByText('Write the migration')).toBeInTheDocument();
    expect(within(todoColumn()).getByText('Other session task')).toBeInTheDocument();
  });

  it('[spec:task-board#28] keeps both filter checkboxes in one named Filters group', async () => {
    await openKanban();

    const group = screen.getByRole('group', { name: 'Filters' });
    expect(within(group).getByRole('checkbox', { name: /hide done older than/i })).toBeInTheDocument();
    expect(within(group).getByRole('checkbox', { name: /with findings/i })).toBeInTheDocument();
  });

  it('[spec:task-board#28] toggles the lone session of a one-session project back to All sessions', async () => {
    const only = boardSession({ session_id: 'only', tasks: [boardTask({ key: 'o', content: 'Only task' })] });
    const { user } = await openKanban(boardProject({ sessions: [only] }));
    expect(chips()).toHaveLength(2);

    await user.click(chipButton(0));
    expect(chipButton(0)).toHaveAttribute('aria-pressed', 'true');
    expect(allChip()).toHaveAttribute('aria-pressed', 'false');
    expect(within(todoColumn()).getByText('Only task')).toBeInTheDocument();

    await user.click(chipButton(0));
    expect(chipButton(0)).toHaveAttribute('aria-pressed', 'false');
    expect(allChip()).toHaveAttribute('aria-pressed', 'true');
  });

  it('[spec:task-board#28] opens a PR link from inside a chip without toggling the filter', async () => {
    const { user, bridge } = await openKanban();

    await user.click(within(chips()[1]!).getByRole('button', { name: 'Open pull request #77 in browser' }));

    expect(bridge.openTaskLink).toHaveBeenCalledWith({ project_id: 'proj-a', session_id: 's1', task_key: null, link: { type: 'pr', index: 0, expect: '77' } });
    expect(chipButton(0)).toHaveAttribute('aria-pressed', 'false');
    expect(allChip()).toHaveAttribute('aria-pressed', 'true');
  });
});

describe('Board — a card’s usage row', () => {
  it('[spec:task-board#29] shows tokens and cost above the title when a graph node matches', async () => {
    await openKanban();
    const card = cardOf('Build the cart API');

    const tokens = await within(card).findByText('4k');
    const cost = within(card).getByText('$0.58');
    const title = within(card).getByRole('button', { name: 'Build the cart API' });
    expect(tokens.compareDocumentPosition(title) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(cost.compareDocumentPosition(title) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(tokens.parentElement).toBe(cost.parentElement);
  });

  it('[spec:task-board#29] explains each chip in a tooltip', async () => {
    const { user } = await openKanban();
    const card = cardOf('Build the cart API');

    await user.hover(await within(card).findByText('4k'));
    expect(await screen.findByRole('tooltip')).toHaveTextContent('Tokens');
    await user.unhover(within(card).getByText('4k'));
    await user.hover(within(card).getByText('$0.58'));
    await waitFor(() => expect(screen.getByRole('tooltip')).toHaveTextContent('List-rate estimate'));
  });

  it('[spec:task-board#29] draws no usage wrapper at all when no node matches', async () => {
    await openKanban();
    await screen.findByText('4k');
    const card = cardOf('Write the migration');

    expect(within(card).queryByText(/^Tokens: /)).not.toBeInTheDocument();
    expect(card.firstElementChild?.tagName).toBe('P');
  });

  it('[spec:task-board#29] draws no usage wrapper without a graph', async () => {
    await openKanban(project(), { graph: null });
    const card = cardOf('Build the cart API');

    expect(card.firstElementChild?.tagName).toBe('P');
  });

  it('[spec:task-board#29] reads a direct card from its main node: the subtree cost, not the node own', async () => {
    await openKanban(project([directTask()]));
    const card = cardOf('Cart rework');

    expect(await within(card).findByText('$2.00')).toBeInTheDocument();
    expect(within(card).getByText('12k')).toBeInTheDocument();
    expect(within(card).queryByText('$0.10')).not.toBeInTheDocument();
  });

  it('[spec:task-board#29] falls back to the main node own cost when it has no subtree cost', async () => {
    const base = graph();
    const nodes = base.nodes.map((node) => (node.id === 'main:s1' ? { ...node, subtree_cost: undefined } : node));
    await openKanban(project([directTask()]), { graph: { ...base, nodes } });

    expect(await within(cardOf('Cart rework')).findByText('$0.10')).toBeInTheDocument();
  });

  it('[spec:task-board#29] says n/a for unknown usage and never $0 for an unknown price', async () => {
    const base = graph();
    const nodes = base.nodes.map((node) => (node.id === 'span:s1:a' ? { ...node, usage_complete: false, cost: undefined } : node));
    await openKanban(project(), { graph: { ...base, nodes } });
    const card = cardOf('Build the cart API');

    expect(await within(card).findByText('n/a')).toBeInTheDocument();
    expect(within(card).getByText('cost n/a')).toBeInTheDocument();
    expect(within(card).queryByText(/\$0/)).not.toBeInTheDocument();
  });
});

describe('Board — a card’s badge row', () => {
  const inReview = (findings: number | null) =>
    boardTask({ key: 'rv', content: 'Review me', column: 'in_review', status: 'in_progress', review: { state: 'findings', findings, since: NOW - 30 } });

  it('[spec:task-board#29] shows a findings count as an icon and the number, named and explained for assistive technology', async () => {
    const { user } = await openKanban(project([inReview(10)]));
    const card = cardOf('Review me');

    const count = within(card).getByText('10');
    expect(count).toHaveAttribute('aria-hidden', 'true');
    expect(within(card).getByText('10 findings')).toHaveClass('sr-only');
    expect(within(card).queryByText(/Review found issues/, { selector: ':not(.sr-only)' })).not.toBeInTheDocument();
    await user.hover(count);
    expect(await screen.findByRole('tooltip')).toHaveTextContent('10 findings. Review found issues that are still to be fixed');
  });

  it('[spec:task-board#29] shows the icon alone, still named, when the count is not known', async () => {
    await openKanban(project([inReview(null)]));
    const card = cardOf('Review me');

    expect(within(card).getByText('Findings')).toHaveClass('sr-only');
    expect(within(card).queryByText(/^\d+$/)).not.toBeInTheDocument();
  });

  it('[spec:task-board#29] shows abandoned as an icon only, named and explained', async () => {
    const { user } = await openKanban(project([boardTask({ key: 'ab', content: 'Left open', abandoned: true })]));
    const card = cardOf('Left open');

    const name = within(card).getByText('Abandoned');
    expect(name).toHaveClass('sr-only');
    await user.hover(name);
    expect(await screen.findByRole('tooltip')).toHaveTextContent('Still open when its session ended');
  });

  it('[spec:task-board#29] orders usage, title, badges and metadata, with no per-step control on the card', async () => {
    await openKanban();
    const card = cardOf('Build the cart API');
    const usage = (await within(card).findByText('4k')).closest('div')!;
    const title = within(card).getByRole('button', { name: 'Build the cart API' });
    const badges = within(card).getByText(/^Agent/).closest('div')!;
    const metadata = within(card).getByText('feat/cart').closest('div')!;
    const before = (a: Element, b: Element) => (a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING) !== 0;

    expect(before(usage, title)).toBe(true);
    expect(before(title, badges)).toBe(true);
    expect(before(badges, metadata)).toBe(true);
    expect(within(card).queryByText('Time per step')).not.toBeInTheDocument();
    expect(within(card).queryByRole('button', { name: /time per step/i })).not.toBeInTheDocument();
  });
});

describe('Board — opening a card', () => {
  it('[spec:task-board#30] opens the dialog on a click of the card', async () => {
    const { user } = await openKanban();

    await user.click(within(cardOf('Write the migration')).getByRole('button', { name: 'Write the migration' }));

    expect(await screen.findByRole('dialog', { name: 'Write the migration' })).toBeInTheDocument();
  });

  it('[spec:task-board#30] opens the dialog from the keyboard with Enter and with Space on the title', async () => {
    const { user } = await openKanban();
    const title = within(cardOf('Write the migration')).getByRole('button', { name: 'Write the migration' });

    act(() => title.focus());
    await user.keyboard('{Enter}');
    expect(await screen.findByRole('dialog', { name: 'Write the migration' })).toBeInTheDocument();
    await user.keyboard('{Escape}');
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());

    act(() => title.focus());
    await user.keyboard(' ');
    expect(await screen.findByRole('dialog', { name: 'Write the migration' })).toBeInTheDocument();
  });

  it('[spec:task-board#30] gives focus back to the card when the dialog closes', async () => {
    const { user } = await openKanban();
    const title = within(cardOf('Write the migration')).getByRole('button', { name: 'Write the migration' });
    await user.click(title);
    await screen.findByRole('dialog');

    await user.keyboard('{Escape}');

    await waitFor(() => expect(title).toHaveFocus());
  });

  it('[spec:task-board#30] does not open the dialog from the card’s PR, issue or worktree controls', async () => {
    const { user, bridge } = await openKanban();
    const card = cardOf('Build the cart API');

    await user.click(within(card).getByRole('button', { name: 'Open pull request #42 in browser' }));
    await user.click(within(card).getByRole('button', { name: 'Open issue PROJ-12 in browser' }));
    await user.click(within(card).getByRole('button', { name: /^Worktree: / }));

    expect(bridge.openTaskLink).toHaveBeenCalledTimes(2);
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  it('[spec:task-board#30] does not open the dialog on Enter from the PR, issue or worktree controls', async () => {
    const { user } = await openKanban();
    const card = cardOf('Build the cart API');

    for (const name of ['Open pull request #42 in browser', 'Open issue PROJ-12 in browser', /^Worktree: /]) {
      act(() => within(card).getByRole('button', { name }).focus());
      await user.keyboard('{Enter}');
    }

    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });
});

describe('Board — the task details dialog', () => {
  const dialog = () => screen.getByRole('dialog');
  /** The value cell of a labelled row. */
  const value = (label: string) => within(dialog()).getByText(label, { selector: 'dt' }).nextElementSibling as HTMLElement;
  const section = (name: string) => within(dialog()).getByRole('region', { name });
  const expectNone = (element: HTMLElement) => {
    expect(within(element).getByText('-')).toHaveAttribute('aria-hidden', 'true');
    expect(within(element).getByText('None')).toHaveClass('sr-only');
  };

  async function open(title: string, harness?: Harness) {
    const { user, ...rest } = harness ?? (await openKanban());
    await user.click(within(cardOf(title)).getByRole('button', { name: title }));
    await screen.findByRole('dialog');
    return { user, ...rest };
  }

  it('[spec:task-board#30] keeps the title and the close button outside the scrolling body', async () => {
    await open('Build the cart API');

    const header = dialog().querySelector('[data-slot="dialog-header"]')!;
    const body = dialog().querySelector('[data-slot="dialog-body"]')!;
    expect(within(header as HTMLElement).getByText('Build the cart API')).toBeInTheDocument();
    expect(within(dialog()).getByRole('button', { name: 'Close' })).toBeInTheDocument();
    expect(body.contains(header)).toBe(false);
    expect(body).toHaveClass('overflow-y-auto');
    expect(body.contains(within(dialog()).getByRole('button', { name: 'Close' }))).toBe(false);
  });

  it('[spec:task-board#30] renders every empty value as a muted dash with the accessible label None', async () => {
    const done = boardTask({ key: 'done1', content: 'Finished long ago', column: 'done', status: 'completed', durations: { pending: 0, in_progress: 0, completed: 0 } });
    await open('Finished long ago', await openKanban(project([done])));

    expectNone(section('Status'));
    expectNone(value('Pull request'));
    expectNone(value('Issues'));
    expectNone(value('Worktree'));
    expectNone(value('Review'));
    expectNone(section('Usage'));
    expectNone(section('Time per step'));
    for (const heading of ['Status', 'Details', 'Usage', 'Time per step']) expect(section(heading)).toBeInTheDocument();
  });

  it('[spec:task-board#30] shows no finish time for an open task and the time for a finished one', async () => {
    await open('Write the migration');
    expectNone(value('Finished at'));
    expect(within(value('Created at')).getByText(/\d/)).toBeInTheDocument();
  });

  it('[spec:task-board#30] shows the usage and the per-model table when a graph node matches', async () => {
    await open('Build the cart API');
    const usage = await waitFor(() => {
      const found = section('Usage');
      expect(within(found).getByText('opus-5', { selector: 'span' })).toBeInTheDocument();
      return found;
    });

    expect(within(usage).getByText('4k')).toBeInTheDocument();
    expect(within(usage).getAllByText('$0.58').length).toBeGreaterThan(0);
    const table = within(usage).getByRole('table', { name: '' });
    expect(within(table).getAllByRole('columnheader').map((cell) => cell.textContent)).toEqual(['Model', 'Calls', 'Tokens', 'List-rate']);
    expect(within(table).getAllByRole('row')).toHaveLength(3);
  });

  it('[spec:task-board#30] shows the PR, issue and worktree of the task', async () => {
    await open('Build the cart API');

    expect(within(value('Pull request')).getByRole('button', { name: 'Open pull request #42 in browser' })).toBeInTheDocument();
    expect(within(value('Issues')).getByRole('button', { name: 'Open issue PROJ-12 in browser' })).toBeInTheDocument();
    expect(value('Worktree')).toHaveTextContent('.worktrees/feat/cart (feat/cart)');
    expect(value('Branch')).toHaveTextContent('feat/cart');
  });

  it('[spec:task-board#30] lists the time per step as a table', async () => {
    await open('Build the cart API', await openKanban(project([], [agentTask({ durations: { pending: 120, in_progress: 300, completed: 0 } })])));

    const table = within(section('Time per step')).getByRole('table');
    expect(within(table).getAllByRole('columnheader').map((cell) => cell.textContent)).toEqual(['Step', 'Duration']);
    const rows = within(table).getAllByRole('row').slice(1);
    expect(rows.length).toBeGreaterThanOrEqual(2);
    expect(rows.map((row) => within(row).getAllByRole('cell')[0]!.textContent)).toEqual(expect.arrayContaining(['To do', expect.stringMatching(/^In progress/)]));
  });

  it('[spec:task-board#30] lists every prompt of a direct task, while its card shows only the latest', async () => {
    const turns = Array.from({ length: 5 }, (_, i) => ({ text: `prompt ${i}`, at: NOW - 500 + i }));
    await open('Cart rework', await openKanban(project([directTask({ turns })])));

    const prompts = section('Prompts (5)');
    expect(within(prompts).getAllByRole('listitem').map((item) => item.textContent)).toEqual([
      'Prompt 1prompt 0',
      'Prompt 2prompt 1',
      'Prompt 3prompt 2',
      'Prompt 4prompt 3',
      'Prompt 5prompt 4',
    ]);
  });

  it('[spec:task-board#30] closes when the task leaves the view', async () => {
    const harness = await openKanban();
    await open('Write the migration', harness);

    harness.push(boardFeed({ projects: [project()].map((each) => ({ ...each, sessions: each.sessions.map((s) => ({ ...s, tasks: s.tasks.filter((task) => task.key !== 'plain') })) })) }));

    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
  });

  it('[spec:task-board#30] stays open when the task moves to another column', async () => {
    const harness = await openKanban();
    await open('Build the cart API', harness);
    const moved = project([], [agentTask({ status: 'completed', column: 'in_review' })]);

    harness.push(boardFeed({ projects: [moved] }));

    await waitFor(() => expect(document.querySelector('[data-card="s1:t4"]')?.closest('section')?.querySelector('h4')?.textContent).toMatch(/in review/i));
    expect(screen.getByRole('dialog', { name: 'Build the cart API' })).toBeInTheDocument();
  });

  it('[spec:task-board#30] follows a live update of the open task', async () => {
    const harness = await openKanban();
    await open('Write the migration', harness);
    expectNone(value('Pull request'));

    harness.push(boardFeed({ projects: [withPlainPr()] }));

    await waitFor(() => expect(within(value('Pull request')).getByRole('button', { name: 'Open pull request #9 in browser' })).toBeInTheDocument());
  });

  it('[spec:task-board#30] renders its labels in Portuguese under pt-BR', async () => {
    const wrap = (ui: ReactElement) => (
      <LanguageProvider initial={ptBR()} subscribe={() => () => undefined}>
        {ui}
      </LanguageProvider>
    );
    const harness = await openKanban(project(), { wrap });
    await harness.user.click(within(cardOf('Write the migration')).getByRole('button', { name: 'Write the migration' }));
    await screen.findByRole('dialog');

    for (const heading of ['Situação', 'Detalhes', 'Uso', 'Tempo por etapa']) expect(section(heading)).toBeInTheDocument();
    expect(within(section('Situação')).getByText('Nenhum')).toHaveClass('sr-only');
    expect(within(dialog()).getByText('Pull request', { selector: 'dt' })).toBeInTheDocument();
    expect(within(dialog()).getByText('Sessão', { selector: 'dt' })).toBeInTheDocument();
  });
});

function ptBR(): AppLanguageState {
  return { choice: 'pt-BR', resolved: 'pt-BR', systemLanguage: 'pt-BR', regionalLocale: 'en-US', enabled: true };
}

function withPlainPr(): BoardProject {
  const base = project();
  return {
    ...base,
    sessions: base.sessions.map((session) => ({
      ...session,
      tasks: session.tasks.map((task) => (task.key === 'plain' ? { ...task, pr: { kind: 'pr' as const, number: 9, url: 'https://github.com/acme/shop/pull/9', state: 'open' as const } } : task)),
    })),
  };
}
