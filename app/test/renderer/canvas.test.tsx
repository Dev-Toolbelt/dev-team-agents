// @vitest-environment jsdom
/**
 * The canvas view (spec canvas-view): the Board/Canvas switch of a project tab, what a node says,
 * the outline fallback, collapse levels, the allow-listed PR link and the older-CLI message.
 */
import './setup.js';
import '@testing-library/jest-dom/vitest';

import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from 'vitest';

import { canvasActions } from '../../src/renderer/canvasActions.js';
import { SAVE_DELAY_MS } from '../../src/renderer/navigation/navigationStorage.js';
import { WorkspaceProvider } from '../../src/renderer/navigation/WorkspaceProvider.js';
import { DEFAULT_NAVIGATION_STATE, type NavigationState, type OutlineView } from '../../src/shared/navigationState.js';
import { Board } from './boardHost.js';
import type { BoardFeed, BoardSession, TaskGraph, TaskGraphResult } from '../../src/shared/api.js';
import { NOW, boardProject, boardSession, boardTask } from '../fixtures/board.js';
import { TURN, graphGroup, graphNode, sampleGraph, spawn } from '../fixtures/canvasGraph.js';
import { boardFeed, fakeBridge, installBridge } from './support.js';

// React Flow measures its pane and nodes; jsdom lays nothing out, so give elements a size and
// supply the DOMMatrix React Flow reads the viewport transform from.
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

function feed(extra: readonly BoardSession[] = [], first: Partial<BoardSession> = {}): BoardFeed {
  return boardFeed({
    projects: [
      boardProject({
        project_id: 'proj-a',
        root: '/repo/storefront',
        sessions: [
          boardSession({
            session_id: 's1',
            provider: 'claude',
            last_activity_at: NOW - 60,
            tasks: [boardTask({ key: 't4', content: 'backend-developer: Build the cart API', kind: 'agent', status: 'in_progress', column: 'in_progress' })],
            ...first,
          }),
          ...extra,
        ],
      }),
    ],
  });
}

function renderCanvas(
  result: TaskGraphResult = { ok: true, graph: sampleGraph() },
  extraSessions: readonly BoardSession[] = [],
  first: Partial<BoardSession> = {},
) {
  let pushGraph: (next: TaskGraphResult) => void = () => undefined;
  const bridge = fakeBridge({
    taskBoard: vi.fn(() => Promise.resolve(feed(extraSessions, first))),
    onTaskBoard: vi.fn(() => () => undefined),
    taskGraph: vi.fn(() => Promise.resolve(result)),
    onTaskGraph: vi.fn((_projectId: string, listener: (next: TaskGraphResult) => void) => {
      pushGraph = listener;
      return () => undefined;
    }),
    openTaskLink: vi.fn(() => Promise.resolve({ ok: true as const })),
  });
  installBridge(bridge);
  render(<Board clock={clock} />);
  return { bridge, push: (next: TaskGraphResult) => act(() => pushGraph(next)) };
}

async function openCanvas(user: ReturnType<typeof userEvent.setup>) {
  const view = await screen.findByRole('group', { name: 'View' });
  await user.click(within(view).getByRole('button', { name: 'Canvas' }));
  const toolbar = await screen.findByRole('toolbar', { name: 'Canvas controls' });
  // The outline starts collapsed (S25); most tests want every row in reach.
  const expandAll = screen.queryByRole('button', { name: 'Expand all' });
  if (expandAll !== null) await user.click(expandAll);
  return toolbar;
}

/** Picks a collapse level from the toolbar's "Show" menu. */
async function chooseLevel(user: ReturnType<typeof userEvent.setup>, label: string) {
  await user.click(screen.getByRole('button', { name: /^Show: / }));
  await user.click(await screen.findByRole('menuitemradio', { name: label }));
}

describe('Canvas view — the shared graph subscription', () => {
  it('keeps one subscription and one fetch across mode switches, and drops it when inactive', async () => {
    const user = userEvent.setup();
    const unsubscribe = vi.fn();
    const bridge = fakeBridge({
      taskBoard: vi.fn(() => Promise.resolve(feed([]))),
      onTaskBoard: vi.fn(() => () => undefined),
      taskGraph: vi.fn(() => Promise.resolve({ ok: true as const, graph: sampleGraph() })),
      onTaskGraph: vi.fn(() => unsubscribe),
    });
    installBridge(bridge);
    const view = render(<Board clock={clock} active />);
    const modes = await screen.findByRole('group', { name: 'View' });
    await waitFor(() => expect(bridge.taskGraph).toHaveBeenCalledTimes(1));

    await user.click(within(modes).getByRole('button', { name: 'Canvas' }));
    await screen.findByRole('toolbar', { name: 'Canvas controls' }, { timeout: 5_000 });
    await user.click(within(modes).getByRole('button', { name: 'Board' }));
    await user.click(within(modes).getByRole('button', { name: 'Canvas' }));

    expect(bridge.onTaskGraph).toHaveBeenCalledTimes(1);
    expect(bridge.taskGraph).toHaveBeenCalledTimes(1);
    expect(unsubscribe).not.toHaveBeenCalled();

    view.rerender(<Board clock={clock} active={false} />);

    expect(unsubscribe).toHaveBeenCalledTimes(1);
    expect(bridge.onTaskGraph).toHaveBeenCalledTimes(1);
  });
});

describe('Canvas view', () => {
  it('[spec:canvas-view#S1] switches a project tab between its board and its canvas, keeping both mounted', async () => {
    const user = userEvent.setup();
    const { bridge } = renderCanvas();
    const view = await screen.findByRole('group', { name: 'View' });
    expect(within(view).getByRole('button', { name: 'Board' })).toHaveAttribute('aria-pressed', 'true');
    // The panel reads the graph for both modes, so the board can show it too.
    await waitFor(() => expect(bridge.taskGraph).toHaveBeenCalledWith('proj-a'));

    await user.click(within(view).getByRole('button', { name: 'Canvas' }));
    expect(await screen.findByRole('toolbar', { name: 'Canvas controls' }, { timeout: 5_000 })).toBeVisible();
    expect(bridge.taskGraph).toHaveBeenCalledWith('proj-a');
    expect(bridge.onTaskGraph).toHaveBeenCalledWith('proj-a', expect.any(Function));
    expect(screen.getByRole('group', { name: 'Kanban columns', hidden: true })).not.toBeVisible();

    await user.click(within(view).getByRole('button', { name: 'Board' }));
    expect(screen.getByRole('group', { name: 'Kanban columns' })).toBeVisible();
    expect(screen.getByRole('toolbar', { name: 'Canvas controls', hidden: true })).toBeInTheDocument();
  });

  it('[spec:canvas-view#S4] [spec:canvas-view#S5] draws status in words, n/a for unknown usage, and starts ended sessions collapsed', async () => {
    const user = userEvent.setup();
    renderCanvas();
    await openCanvas(user);
    const canvas = screen.getByRole('region', { name: 'Canvas' });
    expect(await within(canvas).findByText('Build the cart API')).toBeInTheDocument();
    expect(within(canvas).getByText('Failed')).toBeInTheDocument();
    expect(within(canvas).getByText('Interrupted')).toBeInTheDocument();
    expect(within(canvas).getAllByText('Running').length).toBeGreaterThan(0);
    expect(within(canvas).getByText('Coordinating 2 agents')).toBeInTheDocument();
    expect(within(canvas).getByText('Background')).toBeInTheDocument();
    // The test specialist reported no usage: n/a, never 0.
    const tests = within(canvas).getByText('Tests').closest('[data-status]')!;
    expect(tests).toHaveTextContent('n/a');
    // The ended session is a collapsed frame that says what it hides.
    expect(within(canvas).getByRole('button', { name: 'Expand session Old session' })).toBeInTheDocument();
    expect(within(canvas).queryByText('Check the release')).not.toBeInTheDocument();
  });

  it('[spec:canvas-view#S7] hides what is below the chosen level and restores it', async () => {
    const user = userEvent.setup();
    renderCanvas();
    await openCanvas(user);
    const canvas = screen.getByRole('region', { name: 'Canvas' });
    await within(canvas).findByText('Review the API');

    await chooseLevel(user, 'Top-level agents');
    await waitFor(() => expect(within(canvas).queryByText('Review the API')).not.toBeInTheDocument());
    expect(within(canvas).getByText('Build the cart API').closest('[data-status]')).toHaveTextContent('+2 hidden');

    await chooseLevel(user, 'Everything');
    expect(await within(canvas).findByText('Review the API')).toBeInTheDocument();
  });

  it('[spec:canvas-view#S12] offers the outline as an accessible tree, driven from the keyboard', async () => {
    const user = userEvent.setup();
    renderCanvas();
    await openCanvas(user);
    const tree = screen.getByRole('tree', { name: 'Canvas outline' });
    const items = within(tree).getAllByRole('treeitem');
    expect(items[0]).toHaveAccessibleName(/Session: Cart rework/);
    expect(items[0]).toHaveAttribute('aria-level', '1');
    expect(items[0]).toHaveAttribute('tabindex', '0');

    act(() => items[0]!.focus());
    await user.keyboard('{ArrowDown}');
    expect(within(tree).getByRole('treeitem', { name: 'Orchestrator' })).toHaveFocus();
    await user.keyboard('{ArrowDown}{ArrowDown}{ArrowDown}');
    const agent = within(tree).getByRole('treeitem', { name: 'backend-developer: Build the cart API' });
    expect(agent).toHaveFocus();
    expect(agent).toHaveAttribute('aria-expanded', 'true');
    await user.keyboard('{ArrowLeft}');
    expect(agent).toHaveAttribute('aria-expanded', 'false');
    expect(within(tree).queryByRole('treeitem', { name: 'code-reviewer: Review the API' })).not.toBeInTheDocument();
    await user.keyboard('{Enter}');

    const detail = await screen.findByRole('complementary', { name: 'backend-developer' });
    expect(detail).toHaveTextContent('Cart API pushed on feat/cart');
    expect(agent).toHaveAttribute('aria-selected', 'true');
  });

  it('[spec:canvas-view#S21] reveals searched descendants without changing the saved collapsed state', async () => {
    const graph = sampleGraph();
    const nodes = graph.nodes.map((node) => (node.id === 'span:s1:a2' ? { ...node, description: 'Regression coverage' } : node));
    const user = userEvent.setup();
    renderCanvas({ ok: true, graph: { ...graph, nodes } });
    await openCanvas(user);
    const tree = screen.getByRole('tree', { name: 'Canvas outline' });
    const session = within(tree).getByRole('treeitem', { name: /Session: Cart rework/ });
    await user.click(session);
    await user.keyboard('{ArrowLeft}');
    expect(within(tree).queryByRole('treeitem', { name: /backend-test-specialist: Regression coverage/ })).not.toBeInTheDocument();

    const search = screen.getByRole('textbox', { name: 'Search canvas hierarchy' });
    await user.type(search, 'Regression');
    expect(within(tree).getByRole('treeitem', { name: /backend-test-specialist: Regression coverage/ })).toBeInTheDocument();

    await user.clear(search);
    expect(within(tree).queryByRole('treeitem', { name: /backend-test-specialist: Regression coverage/ })).not.toBeInTheDocument();
    expect(session).toHaveAttribute('aria-expanded', 'false');
  });

  it('[spec:canvas-view#S19] [spec:project-cost-metrics#S1] shows the work without the agent name repeated, and the details in reading order', async () => {
    const graph = sampleGraph();
    const priced = { known_usd: '0.58', state: 'known' as const, priced_tokens: 4_000, total_tokens: 4_000, basis: 'snapshot' as const, source: 'fixture', as_of: '2026-12-02' };
    const nodes = graph.nodes.map((node) =>
      node.id === 'span:s1:a' ? { ...node, description: 'backend-developer: Build the cart API', model: 'claude-opus-5-5', cost: priced, subtree_cost: { ...priced, known_usd: '0.72' } } : node,
    );
    const user = userEvent.setup();
    renderCanvas({ ok: true, graph: { ...graph, nodes } });
    await openCanvas(user);
    const canvas = screen.getByRole('region', { name: 'Canvas' });
    expect(await within(canvas).findByText('Build the cart API')).toBeInTheDocument();
    expect(within(canvas).queryByText('backend-developer: Build the cart API')).not.toBeInTheDocument();

    const tree = screen.getByRole('tree', { name: 'Canvas outline' });
    await user.click(within(tree).getByRole('treeitem', { name: 'backend-developer: Build the cart API' }));
    const detail = await screen.findByRole('complementary', { name: 'backend-developer' });
    expect(within(detail).getByRole('heading', { level: 4 })).toHaveTextContent(/^Build the cart API$/);
    expect(within(detail).getByRole('heading', { level: 4 })).toHaveClass('text-base', 'font-semibold');
    const labels = within(detail)
      .getAllByRole('term')
      .map((term) => term.textContent);
    expect(labels.slice(0, 6)).toEqual(['Model', 'Tokens', 'List-rate estimate', 'Took', 'Started', 'Finished']);
    const badge = (label: string) =>
      within(detail)
        .getAllByRole('term')
        .find((term) => term.textContent === label)!
        .nextElementSibling!.querySelector('[data-slot="badge"]');
    expect(badge('Model')).toHaveTextContent('claude-opus-5-5');
    expect(badge('Tokens')).toHaveTextContent('4k');
    const subtreeEstimate = within(detail).getAllByRole('term').find((term) => term.textContent === 'With sub-agents estimate');
    expect(subtreeEstimate?.nextElementSibling).toHaveTextContent('$0.72');
  });

  it('[spec:canvas-view#S6] opens a PR only through the allow-listed link path', async () => {
    const user = userEvent.setup();
    const { bridge } = renderCanvas();
    await openCanvas(user);
    const canvas = screen.getByRole('region', { name: 'Canvas' });
    await user.click(await within(canvas).findByRole('button', { name: 'Open pull request #42 in browser' }));
    expect(bridge.openTaskLink).toHaveBeenCalledWith({
      project_id: 'proj-a',
      session_id: 's1',
      task_key: 't4',
      link: { type: 'pr', index: 0, expect: '42' },
    });
  });

  it('[spec:canvas-view#S6] resolves a child-session node\'s PR against the record its task lives in', async () => {
    const graph = sampleGraph();
    const nodes = graph.nodes.map((node) => (node.task_key === 't4' ? { ...node, record_id: 's1-child' } : node));
    const user = userEvent.setup();
    const { bridge } = renderCanvas({ ok: true, graph: { ...graph, nodes } });
    await openCanvas(user);
    const canvas = screen.getByRole('region', { name: 'Canvas' });
    await user.click(await within(canvas).findByRole('button', { name: 'Open pull request #42 in browser' }));
    expect(bridge.openTaskLink).toHaveBeenCalledWith(expect.objectContaining({ session_id: 's1-child', task_key: 't4' }));
  });

  it('shows a node action registered after the canvas drew, with the node\'s session context', async () => {
    const run = vi.fn();
    const user = userEvent.setup();
    renderCanvas();
    await openCanvas(user);
    const canvas = screen.getByRole('region', { name: 'Canvas' });
    expect(within(canvas).queryByRole('button', { name: 'Stop' })).toBeNull();
    let remove: () => void = () => undefined;
    act(() => {
      remove = canvasActions.register((node) => (node.task_key === 't4' ? [{ id: 'stop', label: 'Stop', run }] : []));
    });
    try {
      // React Flow shows a node's toolbar while the node is selected.
      fireEvent.click(screen.getByRole('treeitem', { name: 'backend-developer: Build the cart API' }));
      fireEvent.click(await screen.findByRole('button', { name: 'Stop' }));
      expect(run).toHaveBeenCalledWith(expect.objectContaining({ task_key: 't4' }), { projectId: 'proj-a', sessionId: 's1', recordId: null });
    } finally {
      act(() => remove());
    }
    await waitFor(() => expect(screen.queryByRole('button', { name: 'Stop' })).toBeNull());
  });

  it('[spec:canvas-view#S7] folding a grandchild by hand leaves its grandparent reading as expanded', async () => {
    const graph = sampleGraph();
    const deeper = {
      ...graph,
      nodes: [...graph.nodes, graphNode({ id: 'span:s1:a1x', group: TURN, agent: 'security-specialist', description: 'Deep check' })],
      edges: [...graph.edges, spawn('span:s1:a1', 'span:s1:a1x')],
    };
    const user = userEvent.setup();
    renderCanvas({ ok: true, graph: deeper });
    await openCanvas(user);
    const canvas = screen.getByRole('region', { name: 'Canvas' });
    fireEvent.click(await within(canvas).findByRole('button', { name: 'Collapse code-reviewer' }));
    expect(await within(canvas).findByRole('button', { name: 'Expand code-reviewer' })).toBeInTheDocument();
    // Its direct spawns are all still drawn, so the parent's toggle still offers to collapse.
    expect(within(canvas).getByRole('button', { name: 'Collapse backend-developer' })).toBeInTheDocument();
  });

  it('takes the user from a node to its board card', async () => {
    const user = userEvent.setup();
    renderCanvas();
    await openCanvas(user);
    fireEvent.click(screen.getByRole('treeitem', { name: 'backend-developer: Build the cart API' }));
    await user.click(await screen.findByRole('button', { name: 'Show on board' }));
    const view = screen.getByRole('group', { name: 'View' });
    expect(within(view).getByRole('button', { name: 'Board' })).toHaveAttribute('aria-pressed', 'true');
    await waitFor(() => expect(document.activeElement).toHaveAttribute('data-card', 's1:t4'));
  });

  it('takes the user to a card of a session the board retention hides, lifting the filter', async () => {
    const user = userEvent.setup();
    const gone = boardSession({
      session_id: 's2', provider: 'codex', status: 'ended', ended_at: NOW - 2 * 86_400, last_activity_at: NOW - 2 * 86_400,
      tasks: [boardTask({ key: 't1', content: 'qa-specialist: Check the release', kind: 'agent', status: 'completed', column: 'done', completed_at: NOW - 2 * 86_400 })],
    });
    renderCanvas(undefined, [gone]);
    await openCanvas(user);
    fireEvent.click(screen.getByRole('treeitem', { name: 'qa-specialist: Check the release' }));
    await user.click(await screen.findByRole('button', { name: 'Show on board' }));
    await waitFor(() => expect(document.activeElement).toHaveAttribute('data-card', 's2:t1'));
    expect(screen.getByRole('checkbox', { name: /hide done older than 1 day/i })).not.toBeChecked();
  });

  it('[spec:canvas-view#S12] reveals an agent hidden in a collapsed session, raising the level and opening its details', async () => {
    const user = userEvent.setup();
    renderCanvas();
    await openCanvas(user);
    const canvas = screen.getByRole('region', { name: 'Canvas' });
    await chooseLevel(user, 'Sessions only');
    expect(within(canvas).queryByText('Check the release')).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole('treeitem', { name: 'qa-specialist: Check the release' }));
    expect(await within(canvas).findByText('Check the release')).toBeInTheDocument();
    expect(within(canvas).getByRole('button', { name: 'Collapse session Old session' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Show: Turns' })).toBeInTheDocument();
    expect(await screen.findByRole('complementary', { name: 'qa-specialist' })).toBeInTheDocument();

    fireEvent.click(screen.getByRole('treeitem', { name: 'code-reviewer: Review the API' }));
    expect(await within(canvas).findByText('Review the API')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Show: Everything' })).toBeInTheDocument();
    expect(await screen.findByRole('complementary', { name: 'code-reviewer' })).toBeInTheDocument();
  });

  it('[spec:canvas-view#S8] dims everything outside the focused line and restores it on a pane click or on close', async () => {
    const user = userEvent.setup();
    renderCanvas();
    await openCanvas(user);
    const canvas = screen.getByRole('region', { name: 'Canvas' });
    const card = (text: string) => within(canvas).getByText(text).closest('[data-status]')!;
    await within(canvas).findByText('Review the API');
    const focus = screen.getByRole('button', { name: 'Focus' });

    fireEvent.click(screen.getByRole('treeitem', { name: 'backend-developer: Build the cart API' }));
    await user.click(focus);
    expect(focus).toHaveAttribute('aria-pressed', 'true');
    expect(card('Cart screen')).toHaveClass('opacity-30');
    expect(card('Review the API')).not.toHaveClass('opacity-30');
    expect(card('Build the cart API')).not.toHaveClass('opacity-30');

    fireEvent.click(canvas.querySelector('.react-flow__pane')!);
    expect(focus).toHaveAttribute('aria-pressed', 'false');
    expect(card('Cart screen')).not.toHaveClass('opacity-30');
    expect(screen.queryByRole('complementary')).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole('treeitem', { name: 'backend-developer: Build the cart API' }));
    await user.click(focus);
    expect(card('Cart screen')).toHaveClass('opacity-30');
    await user.click(await screen.findByRole('button', { name: 'Close details' }));
    expect(focus).toHaveAttribute('aria-pressed', 'false');
    expect(card('Cart screen')).not.toHaveClass('opacity-30');
  });

  it('[spec:canvas-view#S9] shades nodes by subtree tokens while the heatmap is on and restores the status styling after', async () => {
    const user = userEvent.setup();
    renderCanvas();
    await openCanvas(user);
    const canvas = screen.getByRole('region', { name: 'Canvas' });
    await within(canvas).findByText('Review the API');
    const card = (text: string) => within(canvas).getByText(text).closest('[data-status]')!;
    const before = card('Build the cart API').className;
    expect(before).toContain('bg-[var(--canvas-role-implementation)]');
    expect(before).toContain('border-success/70');

    await user.click(screen.getByRole('button', { name: 'Token heatmap' }));
    expect(card('Build the cart API')).toHaveClass('bg-primary/50');
    expect(card('Build the cart API').className).not.toContain('canvas-role');
    expect(card('Build the cart API')).toHaveClass('border-success/70');
    expect(card('Tests')).toHaveClass('canvas-heat-unknown');
    expect(card('Build the cart API')).toHaveTextContent('highest token use');

    await user.click(screen.getByRole('button', { name: 'Token heatmap' }));
    expect(card('Build the cart API').className).toBe(before);
    expect(card('Tests')).not.toHaveClass('canvas-heat-unknown');
  });

  it('[spec:canvas-view#S3] says when a session trace could not be read', async () => {
    const user = userEvent.setup();
    const graph = sampleGraph();
    renderCanvas({
      ok: true,
      graph: { ...graph, notices: ['bad_trace:s1'] },
    });
    await openCanvas(user);
    const canvas = screen.getByRole('region', { name: 'Canvas' });
    expect(await within(canvas).findByText(/Trace unreadable for this session: showing board data/)).toBeInTheDocument();
  });

  it('[spec:canvas-view#S15] follows a pushed graph without a reload', async () => {
    const user = userEvent.setup();
    const { push } = renderCanvas();
    await openCanvas(user);
    const canvas = screen.getByRole('region', { name: 'Canvas' });
    await within(canvas).findByText('Cart screen');
    const graph = sampleGraph();
    push({ ok: true, graph: { ...graph, nodes: graph.nodes.map((each) => (each.id === 'span:s1:b' ? { ...each, description: 'Cart screen v2' } : each)) } });
    expect(await within(canvas).findByText('Cart screen v2')).toBeInTheDocument();
  });

  it('[spec:canvas-view#S18] puts the controls in a vertical icon toolbar inside the canvas', async () => {
    const user = userEvent.setup();
    renderCanvas();
    const toolbar = await openCanvas(user);
    const canvas = screen.getByRole('region', { name: 'Canvas' });
    expect(canvas).toContainElement(toolbar);
    expect(toolbar).toHaveAttribute('aria-orientation', 'vertical');
    expect(toolbar.closest('.react-flow__panel')).toHaveClass('top', 'left');
    for (const name of ['Fit view', 'Zoom in', 'Zoom out', 'Focus', 'Token heatmap', 'Hide cleared, and finished older than 1 day', 'Full screen']) {
      const button = within(toolbar).getByRole('button', { name });
      expect(button).toHaveClass('nodrag', 'nopan');
      expect(button).not.toHaveTextContent(name);
    }
    expect(within(toolbar).getByRole('button', { name: 'Focus' })).toHaveAttribute('aria-disabled', 'true');

    await user.click(within(toolbar).getByRole('button', { name: 'Show: Everything' }));
    const levels = await screen.findAllByRole('menuitemradio');
    expect(levels.map((each) => each.textContent)).toEqual(['Sessions only', 'Turns', 'Top-level agents', 'Everything']);
    expect(screen.getByRole('menuitemradio', { name: 'Everything' })).toHaveAttribute('aria-checked', 'true');
    await user.click(screen.getByRole('menuitemradio', { name: 'Turns' }));
    expect(within(toolbar).getByRole('button', { name: 'Show: Turns' })).toBeInTheDocument();
  });

  it('[spec:canvas-view#S18] explains every toolbar button in a tooltip, on focus and on hover, disabled ones included', async () => {
    const user = userEvent.setup();
    renderCanvas();
    const toolbar = await openCanvas(user);
    const hints: [string, string][] = [
      ['Fit view', 'Fit view'],
      ['Zoom in', 'Zoom in'],
      ['Zoom out', 'Zoom out'],
      ['Show: Everything', 'Show: Everything'],
      ['Focus', 'Focus: select an agent to focus on it'],
      ['Token heatmap', 'Token heatmap: shade agents by the tokens of their subtree'],
      ['Hide cleared, and finished older than 1 day', 'Hiding cleared sessions, and ended sessions and finished turns older than 1 day'],
      ['Full screen', 'Full screen'],
    ];
    for (const [name, hint] of hints) {
      const button = within(toolbar).getByRole('button', { name });
      act(() => button.focus());
      const tooltip = await screen.findByRole('tooltip');
      expect(tooltip).toHaveTextContent(hint);
      expect(button).toHaveAttribute('aria-describedby', tooltip.id);
    }

    // The disabled Focus button stays reachable, explains itself and ignores a press.
    const focus = within(toolbar).getByRole('button', { name: 'Focus' });
    act(() => focus.focus());
    expect(await screen.findByRole('tooltip')).toHaveTextContent('Focus: select an agent to focus on it');
    await user.keyboard('{Enter}');
    expect(focus).toHaveAttribute('aria-pressed', 'false');
    act(() => focus.blur());
    await waitFor(() => expect(screen.queryByRole('tooltip')).not.toBeInTheDocument());
  });

  it('hides a session that ended more than a day ago, and the toolbar toggle brings it back', async () => {
    const user = userEvent.setup();
    const graph = sampleGraph();
    const aged: TaskGraph = {
      ...graph,
      groups: graph.groups.map((each) => (each.id === 'session:s2' ? { ...each, started_at: NOW - 200_000, ended_at: NOW - 190_000 } : each)),
    };
    renderCanvas({ ok: true, graph: aged });
    const toolbar = await openCanvas(user);
    expect(screen.queryByText('Old session')).not.toBeInTheDocument();
    const toggle = within(toolbar).getByRole('button', { name: 'Hide cleared, and finished older than 1 day' });
    expect(toggle).toHaveAttribute('aria-pressed', 'true');
    expect(toggle).toHaveClass('border-primary', 'bg-primary/10', 'hover:bg-primary/10', 'focus-visible:border-primary');
    expect(toggle).toHaveClass('dark:border-primary', 'dark:bg-primary/10', 'dark:hover:bg-primary/10', 'dark:focus-visible:border-primary');
    expect(toggle).not.toHaveClass('dark:border-input');
    expect(toggle).not.toHaveClass('dark:bg-input/30');
    expect(toggle).not.toHaveClass('dark:hover:bg-input/50');
    act(() => toggle.focus());
    expect(await screen.findByRole('tooltip')).toHaveTextContent('Hiding cleared sessions, and ended sessions and finished turns older than 1 day (1 hidden)');
    await user.click(toggle);
    expect(toggle).toHaveAttribute('aria-pressed', 'false');
    expect(await screen.findAllByText('Old session')).not.toHaveLength(0);
  });

  it('offers to show finished sessions when the retention hides every one', async () => {
    const user = userEvent.setup();
    const graph = sampleGraph();
    const ended: TaskGraph = {
      ...graph,
      groups: graph.groups.map((each) => (each.kind === 'session' ? { ...each, status: 'ended' as const, started_at: NOW - 200_000, ended_at: NOW - 190_000 } : each)),
      // No open PR/MR either: that would keep its session on the canvas.
      nodes: graph.nodes.map((each) => ({ ...each, pr: null })),
    };
    renderCanvas({ ok: true, graph: ended });
    await user.click(within(await screen.findByRole('group', { name: 'View' })).getByRole('button', { name: 'Canvas' }));
    expect(await screen.findByText(/finished more than 1 day ago and is hidden/)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Show finished sessions' }));
    expect(await screen.findByRole('toolbar', { name: 'Canvas controls' })).toBeInTheDocument();
  });

  it('[spec:canvas-view#S18] gives the toolbar one Tab stop and moves through it with Up, Down, Home and End', async () => {
    const user = userEvent.setup();
    renderCanvas();
    const toolbar = await openCanvas(user);
    const button = (name: string | RegExp) => within(toolbar).getByRole('button', { name });
    const tabStops = () => within(toolbar).getAllByRole('button').filter((each) => each.tabIndex === 0);
    expect(tabStops()).toEqual([button('Fit view')]);

    act(() => button('Fit view').focus());
    await user.keyboard('{ArrowDown}');
    expect(button('Zoom in')).toHaveFocus();
    expect(tabStops()).toEqual([button('Zoom in')]);
    await user.keyboard('{End}');
    expect(button('Full screen')).toHaveFocus();
    await user.keyboard('{ArrowDown}');
    expect(button('Fit view')).toHaveFocus();
    await user.keyboard('{ArrowUp}');
    expect(button('Full screen')).toHaveFocus();
    await user.keyboard('{ArrowUp}{ArrowUp}{ArrowUp}');
    expect(button('Focus')).toHaveFocus();
    await user.keyboard('{Home}');
    expect(button('Fit view')).toHaveFocus();

    // Tab leaves the toolbar from wherever it is, and comes back to the button it left.
    await user.keyboard('{End}');
    expect(button('Full screen')).toHaveFocus();
    await user.tab();
    expect(toolbar).not.toContainElement(document.activeElement as HTMLElement);
    await user.tab({ shift: true });
    expect(button('Full screen')).toHaveFocus();

    // Down on the Show trigger opens its menu and leaves the toolbar's focus alone.
    await user.keyboard('{Home}{ArrowDown}{ArrowDown}{ArrowDown}');
    const show = button(/^Show: /);
    const focus = button('Focus');
    expect(show).toHaveFocus();
    await user.keyboard('{ArrowDown}');
    expect(await screen.findByRole('menu')).toBeInTheDocument();
    expect(focus).not.toHaveFocus();
    expect(focus).toHaveAttribute('tabindex', '-1');
    expect(show).toHaveAttribute('tabindex', '0');
    await user.keyboard('{Escape}');
    await waitFor(() => expect(screen.queryByRole('menu')).not.toBeInTheDocument());
    await waitFor(() => expect(show).toHaveFocus());
    expect(screen.queryByRole('tooltip')).not.toBeInTheDocument();
  });

  it('[spec:canvas-view#S12] opens the outline by default, to the right of the canvas, and collapses it from its own title row', async () => {
    const user = userEvent.setup();
    renderCanvas();
    const toolbar = await openCanvas(user);
    const canvas = screen.getByRole('region', { name: 'Canvas' });
    expect(within(toolbar).queryByRole('button', { name: /outline/i })).not.toBeInTheDocument();
    const tree = screen.getByRole('tree', { name: 'Canvas outline' });
    expect(canvas.compareDocumentPosition(tree) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(canvas).not.toContainElement(tree);

    const toggle = screen.getByRole('button', { name: 'Collapse outline' });
    await user.click(toggle);
    expect(screen.queryByRole('tree', { name: 'Canvas outline' })).not.toBeInTheDocument();
    expect(screen.queryByRole('separator', { name: 'Resize outline' })).not.toBeInTheDocument();
    expect(toggle).toHaveFocus();
    expect(toggle).toHaveAccessibleName('Expand outline');
    expect(toggle.closest('[data-panel="outline"]')).toHaveStyle({ width: '40px' });

    await user.click(toggle);
    expect(screen.getByRole('tree', { name: 'Canvas outline' })).toBe(tree);
  });

  it('keeps the search and the open rows while the outline is collapsed', async () => {
    const user = userEvent.setup();
    renderCanvas();
    await openCanvas(user);
    const rows = () => within(screen.getByRole('tree', { name: 'Canvas outline' })).getAllByRole('treeitem').length;
    const open = rows();
    await user.click(screen.getByRole('button', { name: 'Collapse outline' }));
    await user.click(screen.getByRole('button', { name: 'Expand outline' }));
    expect(rows()).toBe(open);

    await user.type(screen.getByRole('textbox', { name: 'Search canvas hierarchy' }), 'Review');
    await user.click(screen.getByRole('button', { name: 'Collapse outline' }));
    await user.click(screen.getByRole('button', { name: 'Expand outline' }));
    expect(screen.getByRole('textbox', { name: 'Search canvas hierarchy' })).toHaveValue('Review');
  });

  it('draws no ring after a click, whatever key follows, until a navigation key is used', async () => {
    const user = userEvent.setup();
    renderCanvas();
    const toolbar = await openCanvas(user);
    const fit = within(toolbar).getByRole('button', { name: 'Fit view' });
    await user.click(fit);
    await user.keyboard('{Shift}');
    expect(fit).toHaveClass('focus-visible:ring-0');
    expect(fit).not.toHaveClass('focus-visible:ring-1', 'focus-visible:ring-[3px]');
    await user.keyboard('{ArrowDown}');
    expect(within(toolbar).getByRole('button', { name: 'Zoom in' })).toHaveClass('focus-visible:ring-1', 'focus-visible:ring-inset');

    const row = within(screen.getByRole('tree', { name: 'Canvas outline' })).getAllByRole('treeitem')[0]!;
    await user.click(row);
    await user.keyboard('{Shift}');
    expect(row).toHaveClass('focus-visible:ring-0');
    await user.keyboard('{ArrowDown}');
    expect(document.activeElement).toHaveClass('focus-visible:ring-1');
  });

  it('draws the ring when Tab enters after a click elsewhere', async () => {
    const user = userEvent.setup();
    renderCanvas();
    const toolbar = await openCanvas(user);
    // A press that moves no focus, so no blur can clear the pointer mark.
    fireEvent.pointerDown(toolbar);
    expect(toolbar).toHaveAttribute('data-pointer-focus');
    await user.tab();
    expect(toolbar).not.toHaveAttribute('data-pointer-focus');
  });

  it('keeps the orange border on a pressed toolbar button', async () => {
    const user = userEvent.setup();
    renderCanvas();
    const toolbar = await openCanvas(user);
    const heat = within(toolbar).getByRole('button', { name: 'Token heatmap' });
    await user.click(heat);
    expect(heat).toHaveClass('border-primary', 'text-primary', 'focus-visible:border-primary', 'focus-visible:ring-0');
  });

  it('explains each outline icon in a tooltip and spins only the running ones', async () => {
    const user = userEvent.setup();
    renderCanvas();
    await openCanvas(user);
    const tree = screen.getByRole('tree', { name: 'Canvas outline' });
    const running = within(tree).getAllByRole('img', { name: 'Running' });
    for (const icon of running) expect(icon.querySelector('svg')).toHaveClass('animate-spin');
    const still = within(tree)
      .getAllByRole('img')
      .filter((icon) => icon.getAttribute('aria-label') !== 'Running');
    expect(still.length).toBeGreaterThan(0);
    for (const icon of still) expect(icon.querySelector('.animate-spin')).toBeNull();
    for (const name of ['Claude Code', 'Running', 'Implementation']) {
      await user.hover(within(tree).getAllByRole('img', { name })[0]!);
      expect(await screen.findByRole('tooltip')).toHaveTextContent(name);
      await user.unhover(within(tree).getAllByRole('img', { name })[0]!);
      await user.keyboard('{Escape}');
      await waitFor(() => expect(screen.queryByRole('tooltip')).not.toBeInTheDocument());
    }
  });

  describe('full screen', () => {
    const restore: (() => void)[] = [];
    afterEach(() => {
      while (restore.length > 0) restore.pop()!();
    });
    /** Replaces `key` on `target` for this test only. */
    function stub(target: object, key: string, descriptor: PropertyDescriptor) {
      const was = Object.getOwnPropertyDescriptor(target, key);
      Object.defineProperty(target, key, { configurable: true, ...descriptor });
      restore.push(() => {
        if (was !== undefined) Object.defineProperty(target, key, was);
        else delete (target as Record<string, unknown>)[key];
      });
    }

    it('[spec:canvas-view#S16] lays the canvas and its panels over the whole window and back, without the Fullscreen API', async () => {
      // The session refuses the `fullscreen` permission, so the API must never be the path.
      const request = vi.fn(() => Promise.resolve());
      stub(HTMLElement.prototype, 'requestFullscreen', { value: request });
      const user = userEvent.setup();
      renderCanvas();
      await openCanvas(user);
      const canvas = screen.getByRole('region', { name: 'Canvas' });
      const container = canvas.closest<HTMLElement>('[data-full-screen]')!;
      expect(container).toHaveAttribute('data-full-screen', 'off');

      await user.click(screen.getByRole('button', { name: 'Full screen' }));
      expect(request).not.toHaveBeenCalled();
      expect(container).toHaveAttribute('data-full-screen', 'overlay');
      expect(container).toHaveClass('fixed', 'inset-0', 'z-50', 'bg-background');
      expect(container).toContainElement(canvas);
      expect(container).toContainElement(screen.getByRole('button', { name: 'Expand outline' }));
      // Modal: the dialog names itself, and what it covers leaves the tab order.
      expect(screen.getByRole('dialog', { name: 'Canvas full screen' })).toBe(container);
      expect(container).toHaveAttribute('aria-modal', 'true');
      const covered = Array.from(document.body.querySelectorAll('[inert]'));
      expect(covered.length).toBeGreaterThan(0);
      expect(covered.some((each) => each.contains(container))).toBe(false);

      await user.click(screen.getByRole('button', { name: 'Exit full screen' }));
      expect(document.body.querySelector('[inert]')).toBeNull();
      expect(screen.queryByRole('dialog', { name: 'Canvas full screen' })).not.toBeInTheDocument();
      expect(container).toHaveAttribute('data-full-screen', 'off');
      expect(container).not.toHaveClass('fixed');
      expect(screen.getByRole('button', { name: 'Full screen' })).toBeInTheDocument();
    });

    const outlineTree = () => screen.queryByRole('tree', { name: 'Canvas outline' });
    const press = (user: ReturnType<typeof userEvent.setup>, name: string) => user.click(screen.getByRole('button', { name }));

    it('[spec:canvas-view#S16] collapses the outline on every entry, though it can be reopened', async () => {
      const user = userEvent.setup();
      renderCanvas();
      await openCanvas(user);

      await press(user, 'Full screen');
      expect(outlineTree()).not.toBeInTheDocument();
      await press(user, 'Expand outline');
      expect(outlineTree()).toBeInTheDocument();
      await press(user, 'Collapse outline');
      expect(outlineTree()).not.toBeInTheDocument();
      await press(user, 'Expand outline');

      await press(user, 'Exit full screen');
      await press(user, 'Full screen');
      expect(outlineTree()).not.toBeInTheDocument();
    });

    it.each([
      ['the button', (user: ReturnType<typeof userEvent.setup>) => press(user, 'Exit full screen')],
      ['Esc', (user: ReturnType<typeof userEvent.setup>) => user.keyboard('{Escape}')],
    ])('[spec:canvas-view#S16] brings the outline back as it was on leaving by %s', async (_, leave) => {
      const user = userEvent.setup();
      renderCanvas();
      await openCanvas(user);

      await press(user, 'Full screen');
      await leave(user);
      expect(outlineTree()).toBeInTheDocument();

      await press(user, 'Collapse outline');
      await press(user, 'Full screen');
      await press(user, 'Expand outline');
      await leave(user);
      expect(outlineTree()).not.toBeInTheDocument();
      await press(user, 'Full screen');
      expect(outlineTree()).not.toBeInTheDocument();
    });

    it.each([
      ['a tree row', () => within(outlineTree()!).getAllByRole('treeitem')[0]!, '{Escape}'],
      ['the search box', () => screen.getByRole('textbox', { name: 'Search canvas hierarchy' }), '{Escape}'],
      ['Expand all', () => screen.getByRole('button', { name: 'Expand all' }), '{Escape}{Escape}'],
      ['the resize edge', () => screen.getByRole('separator', { name: 'Resize outline' }), '{Escape}'],
    ])('[spec:canvas-view#S16] moves focus from %s to the rail button when leaving collapses the outline', async (_, target, escapes) => {
      const user = userEvent.setup();
      renderCanvas();
      await openCanvas(user);
      await press(user, 'Collapse outline');
      await press(user, 'Full screen');
      await press(user, 'Expand outline');
      act(() => target().focus());

      // A focused button with a tooltip spends the first Esc closing it.
      await user.keyboard(escapes);

      expect(screen.getByRole('button', { name: 'Expand outline' })).toHaveFocus();
      expect(screen.queryByRole('tooltip', { name: 'Expand outline' })).not.toBeInTheDocument();
    });

    it('[spec:canvas-view#S16] leaves full screen on "Show on board", with the board usable before its card takes focus', async () => {
      const user = userEvent.setup();
      renderCanvas();
      await openCanvas(user);
      const container = screen.getByRole('region', { name: 'Canvas' }).closest<HTMLElement>('[data-full-screen]')!;
      await press(user, 'Full screen');
      await press(user, 'Expand outline');
      await press(user, 'Expand all');
      fireEvent.click(screen.getByRole('treeitem', { name: 'backend-developer: Build the cart API' }));
      // jsdom focuses inside `inert`, a browser does not: note what the card sat under when focused.
      const inertAtFocus: boolean[] = [];
      const focus = Object.getOwnPropertyDescriptor(HTMLElement.prototype, 'focus')!.value as (this: HTMLElement, options?: FocusOptions) => void;
      stub(HTMLElement.prototype, 'focus', {
        writable: true,
        value(this: HTMLElement, options?: FocusOptions) {
          if (this.hasAttribute('data-card')) inertAtFocus.push(this.closest('[inert]') !== null);
          focus.call(this, options);
        },
      });

      await user.click(await screen.findByRole('button', { name: 'Show on board' }));

      await waitFor(() => expect(document.activeElement).toHaveAttribute('data-card', 's1:t4'));
      expect(inertAtFocus).toEqual([false]);
      expect(container).toHaveAttribute('data-full-screen', 'off');
      expect(document.body.querySelector('[inert]')).toBeNull();
      expect(document.activeElement!.closest('[hidden]')).toBeNull();
    });

    it('[spec:canvas-view#S16] leaves full screen when the canvas stops being shown by any other way', async () => {
      const user = userEvent.setup();
      renderCanvas();
      await openCanvas(user);
      const container = screen.getByRole('region', { name: 'Canvas' }).closest<HTMLElement>('[data-full-screen]')!;
      await press(user, 'Full screen');

      // Stands for a change from outside the overlay: a tab shortcut or a notification click.
      fireEvent.click(within(screen.getByRole('group', { name: 'View', hidden: true })).getByRole('button', { name: 'Board', hidden: true }));

      expect(container).toHaveAttribute('data-full-screen', 'off');
      expect(document.body.querySelector('[inert]')).toBeNull();
    });

    it('[spec:canvas-view#S16] leaves focus alone when the outline collapses without holding it', async () => {
      const user = userEvent.setup();
      renderCanvas();
      await openCanvas(user);

      await press(user, 'Full screen');

      expect(screen.getByRole('button', { name: 'Exit full screen' })).toHaveFocus();
    });

    it('[spec:canvas-view#S16] leaves full screen on Esc', async () => {
      const user = userEvent.setup();
      renderCanvas();
      await openCanvas(user);
      const container = screen.getByRole('region', { name: 'Canvas' }).closest<HTMLElement>('[data-full-screen]')!;
      await user.click(screen.getByRole('button', { name: 'Full screen' }));
      expect(container).toHaveAttribute('data-full-screen', 'overlay');
      await user.keyboard('{Escape}');
      expect(container).toHaveAttribute('data-full-screen', 'off');
      expect(screen.getByRole('button', { name: 'Full screen' })).toBeInTheDocument();
    });

    it('[spec:canvas-view#S16] closes an open Show menu on Esc before leaving full screen', async () => {
      const user = userEvent.setup();
      renderCanvas();
      await openCanvas(user);
      const container = screen.getByRole('region', { name: 'Canvas' }).closest<HTMLElement>('[data-full-screen]')!;
      await user.click(screen.getByRole('button', { name: 'Full screen' }));

      await user.click(screen.getByRole('button', { name: /^Show: / }));
      expect(await screen.findByRole('menu')).toBeInTheDocument();
      await user.keyboard('{Escape}');
      await waitFor(() => expect(screen.queryByRole('menu')).not.toBeInTheDocument());
      expect(container).toHaveAttribute('data-full-screen', 'overlay');
      await user.keyboard('{Escape}');
      expect(container).toHaveAttribute('data-full-screen', 'off');
    });

    it('[spec:canvas-view#S16] leaves full screen when nothing is left to show', async () => {
      const user = userEvent.setup();
      const { push } = renderCanvas();
      await openCanvas(user);
      await user.click(screen.getByRole('button', { name: 'Full screen' }));

      push({ ok: true, graph: { ...sampleGraph(), groups: [] } });
      expect(screen.queryByRole('toolbar', { name: 'Canvas controls' })).not.toBeInTheDocument();
      expect(document.body.querySelector('[inert]')).toBeNull();
      push({ ok: true, graph: sampleGraph() });
      expect(await screen.findByRole('button', { name: 'Full screen' })).toBeInTheDocument();
      expect(screen.getByRole('region', { name: 'Canvas' }).closest('[data-full-screen]')).toHaveAttribute('data-full-screen', 'off');
      expect(outlineTree()).toBeInTheDocument();
    });
  });

  it('[spec:canvas-view#S17] marks an ended session frame green with the word Ended', async () => {
    const user = userEvent.setup();
    renderCanvas();
    await openCanvas(user);
    const canvas = screen.getByRole('region', { name: 'Canvas' });
    await within(canvas).findByText('Old session');
    const frame = canvas.querySelector<HTMLElement>('[data-kind="session"][data-session-status="ended"]')!;
    expect(frame).toHaveClass('border-success/70');
    const chip = within(frame).getByText('Ended').closest('[data-slot="session-status"]')!;
    expect(chip).toHaveClass('text-[var(--canvas-success-text)]');
    expect(chip.querySelector('svg')).not.toBeNull();
  });

  it('[spec:canvas-view#S17] marks an idle session and its idle main node as waiting', async () => {
    const graph = sampleGraph();
    const idle: TaskGraphResult = {
      ok: true,
      graph: {
        ...graph,
        groups: graph.groups.map((each) => (each.id === 'session:s1' ? { ...each, status: 'idle' } : each)),
        nodes: graph.nodes.map((each) => (each.id === 'main:s1' ? { ...each, status: 'idle' } : each)),
      },
    };
    const user = userEvent.setup();
    renderCanvas(idle);
    await openCanvas(user);
    const canvas = screen.getByRole('region', { name: 'Canvas' });
    await within(canvas).findByText('Cart rework');
    const frame = canvas.querySelector<HTMLElement>('[data-kind="session"][data-session-status="idle"]')!;
    expect(frame).toHaveClass('border-warning');
    const chip = within(frame).getByText('Idle · waiting').closest('[data-slot="session-status"]')!;
    expect(chip).toHaveTextContent(/waiting for input or has paused/);

    const main = canvas.querySelector<HTMLElement>('.react-flow__node[data-id="main:s1"] [data-status]')!;
    expect(main).toHaveAttribute('data-status', 'idle');
    expect(main).toHaveClass('border-warning');
    expect(within(main).getByText('Idle · waiting')).toHaveClass('text-[var(--canvas-warning-text)]');
  });

  it('[spec:canvas-view#S23] groups explicit finding dispositions even when the re-review count is zero', async () => {
    const graph = sampleGraph();
    const nodes = graph.nodes.map((node) =>
      node.id === 'span:s1:a'
        ? {
            ...node,
            findings: 0,
            finding_details: [
              { id: 'r1', severity: 'BLOCKING' as const, disposition: 'resolved' as const, title: 'Authorization check restored', location: 'api/cart.ts:12' },
              { id: 'r2', severity: 'QUESTION' as const, disposition: 'deferred' as const, title: 'Confirm retry policy', location: null },
            ],
          }
        : node,
    );
    const user = userEvent.setup();
    renderCanvas({ ok: true, graph: { ...graph, nodes } });
    await openCanvas(user);
    await user.click(within(screen.getByRole('tree', { name: 'Canvas outline' })).getByRole('treeitem', { name: 'backend-developer: Build the cart API' }));
    const detail = await screen.findByRole('complementary', { name: 'backend-developer' });
    expect(within(detail).getByText('Resolved')).toBeInTheDocument();
    expect(within(detail).getByText('Deferred')).toBeInTheDocument();
    expect(within(detail).getByText('BLOCKING')).toHaveClass('text-destructive');
    expect(within(detail).getByText(/Authorization check restored/)).toBeInTheDocument();
  });

  it('[spec:canvas-view#S23] names unavailable status when older results only expose a count', async () => {
    const graph = sampleGraph();
    const nodes = graph.nodes.map((node) => (node.id === 'span:s1:a' ? { ...node, findings: 2, finding_details: [] } : node));
    const user = userEvent.setup();
    renderCanvas({ ok: true, graph: { ...graph, nodes } });
    await openCanvas(user);
    await user.click(within(screen.getByRole('tree', { name: 'Canvas outline' })).getByRole('treeitem', { name: 'backend-developer: Build the cart API' }));
    expect(await screen.findByText('Status unavailable')).toBeInTheDocument();
  });

  it('[spec:canvas-view#S23] lists explicit finding details with unavailable status', async () => {
    const graph = sampleGraph();
    const nodes = graph.nodes.map((node) =>
      node.id === 'span:s1:a'
        ? { ...node, findings: 1, finding_details: [{ id: 'unknown-status', severity: 'QUESTION' as const, disposition: 'unknown' as const, title: 'Confirm retention policy', location: 'trace.ts:8' }] }
        : node,
    );
    const user = userEvent.setup();
    renderCanvas({ ok: true, graph: { ...graph, nodes } });
    await openCanvas(user);
    await user.click(within(screen.getByRole('tree', { name: 'Canvas outline' })).getByRole('treeitem', { name: 'backend-developer: Build the cart API' }));
    const detail = await screen.findByRole('complementary', { name: 'backend-developer' });
    expect(within(detail).getByText('Status unavailable')).toBeInTheDocument();
    expect(within(detail).getByText(/Confirm retention policy/)).toBeInTheDocument();
    expect(within(detail).queryByText('Finding details unavailable for this result.')).not.toBeInTheDocument();
  });

  it('[spec:canvas-view#S14] says when the installed CLI has no graph command', async () => {
    const user = userEvent.setup();
    renderCanvas({ ok: false, reason: 'unsupported', detail: null });
    await user.click(within(await screen.findByRole('group', { name: 'View' })).getByRole('button', { name: 'Canvas' }));
    expect(await screen.findByText('The installed devteam CLI does not support the canvas')).toBeInTheDocument();
    await user.click(within(screen.getByRole('group', { name: 'View' })).getByRole('button', { name: 'Board' }));
    expect(screen.getByRole('group', { name: 'Kanban columns' })).toBeVisible();
  });
});

/** Opens the canvas and leaves the outline as it starts, collapsed. */
async function openCanvasCollapsed(user: ReturnType<typeof userEvent.setup>) {
  const view = await screen.findByRole('group', { name: 'View' });
  await user.click(within(view).getByRole('button', { name: 'Canvas' }));
  await screen.findByRole('toolbar', { name: 'Canvas controls' });
  return screen.getByRole('tree', { name: 'Canvas outline' });
}

const expandable = (tree: HTMLElement) => within(tree).queryAllByRole('treeitem').filter((item) => item.hasAttribute('aria-expanded'));

describe('Canvas view — locked layout', () => {
  it('[spec:canvas-view#S10] offers no Reset layout control', async () => {
    const user = userEvent.setup();
    renderCanvas();
    const toolbar = await openCanvas(user);

    expect(screen.queryByRole('button', { name: /reset layout/i })).not.toBeInTheDocument();
    expect(within(toolbar).getAllByRole('button').length).toBeGreaterThan(0);
  });

  it('[spec:canvas-view#S10] draws nodes and session frames that cannot be dragged', async () => {
    const user = userEvent.setup();
    renderCanvas();
    await openCanvas(user);
    const canvas = screen.getByRole('region', { name: 'Canvas' });
    await within(canvas).findByText('Cart screen');

    const nodes = canvas.querySelectorAll('.react-flow__node');
    expect(nodes.length).toBeGreaterThan(0);
    // Agents stay selectable (the control exists), yet nothing, frames included, is draggable.
    expect(canvas.querySelectorAll('.react-flow__node.selectable').length).toBeGreaterThan(0);
    for (const node of nodes) expect(node).not.toHaveClass('draggable');
  });
});

describe('Canvas view — collapsed outline', () => {
  it('[spec:canvas-view#S25] starts with every item that has children collapsed', async () => {
    const user = userEvent.setup();
    renderCanvas();
    const tree = await openCanvasCollapsed(user);

    const items = expandable(tree);
    expect(items.length).toBeGreaterThan(0);
    for (const item of items) expect(item).toHaveAttribute('aria-expanded', 'false');
    expect(within(tree).queryByRole('treeitem', { name: 'backend-developer: Build the cart API' })).not.toBeInTheDocument();
  });

  it('[spec:canvas-view#S25] Expand all opens every item and Collapse all closes them again', async () => {
    const user = userEvent.setup();
    renderCanvas();
    const tree = await openCanvasCollapsed(user);

    await user.click(screen.getByRole('button', { name: 'Expand all' }));
    for (const item of expandable(tree)) expect(item).toHaveAttribute('aria-expanded', 'true');
    expect(within(tree).getByRole('treeitem', { name: 'code-reviewer: Review the API' })).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Collapse all' }));
    for (const item of expandable(tree)) expect(item).toHaveAttribute('aria-expanded', 'false');
    expect(within(tree).queryByRole('treeitem', { name: 'code-reviewer: Review the API' })).not.toBeInTheDocument();
  });

  it('[spec:canvas-view#S25] a single row still toggles after Expand all, leaving the others open', async () => {
    const user = userEvent.setup();
    renderCanvas();
    const tree = await openCanvasCollapsed(user);
    await user.click(screen.getByRole('button', { name: 'Expand all' }));

    const session = within(tree).getByRole('treeitem', { name: /Session: Cart rework/ });
    await user.click(session);
    await user.keyboard('{ArrowLeft}');

    expect(session).toHaveAttribute('aria-expanded', 'false');
    expect(within(tree).getByRole('treeitem', { name: /Session: Old session/ })).toHaveAttribute('aria-expanded', 'true');
  });

  it('[spec:canvas-view#S25] items arriving in a live update follow the last expand or collapse choice', async () => {
    const user = userEvent.setup();
    const { push } = renderCanvas();
    const tree = await openCanvasCollapsed(user);
    const withNewSession = (): TaskGraphResult => {
      const graph = sampleGraph();
      return {
        ok: true,
        graph: {
          ...graph,
          groups: [...graph.groups, graphGroup({ id: 'session:s3', kind: 'session', label: 'Late session', provider: 'claude', status: 'active', started_at: NOW - 100 })],
          nodes: [...graph.nodes, graphNode({ id: 'main:s3', kind: 'main', group: 'session:s3', label: 'Late main', status: 'running' }), graphNode({ id: 'span:s3:x', group: 'session:s3', agent: 'qa-specialist', description: 'Late check' })],
          edges: [...graph.edges, spawn('main:s3', 'span:s3:x')],
        },
      };
    };

    await user.click(screen.getByRole('button', { name: 'Expand all' }));
    push(withNewSession());
    expect(await within(tree).findByRole('treeitem', { name: /Session: Late session/ })).toHaveAttribute('aria-expanded', 'true');

    await user.click(screen.getByRole('button', { name: 'Collapse all' }));
    expect(within(tree).getByRole('treeitem', { name: /Session: Late session/ })).toHaveAttribute('aria-expanded', 'false');
  });

  it('[spec:canvas-view#S25] shows the outline row of a node selected on the canvas, with its ancestors open', async () => {
    const user = userEvent.setup();
    renderCanvas();
    const tree = await openCanvasCollapsed(user);
    const canvas = screen.getByRole('region', { name: 'Canvas' });
    expect(within(tree).queryByRole('treeitem', { name: 'code-reviewer: Review the API' })).not.toBeInTheDocument();

    fireEvent.click((await within(canvas).findByText('Review the API')).closest('[data-status]')!);

    const row = await within(tree).findByRole('treeitem', { name: 'code-reviewer: Review the API' });
    expect(row).toHaveAttribute('aria-selected', 'true');
    expect(within(tree).getByRole('treeitem', { name: /Session: Cart rework/ })).toHaveAttribute('aria-expanded', 'true');
  });

  it('[spec:canvas-view#S25] search reveals matches while the outline is collapsed and collapses again when cleared', async () => {
    const user = userEvent.setup();
    renderCanvas();
    const tree = await openCanvasCollapsed(user);
    const search = screen.getByRole('textbox', { name: 'Search canvas hierarchy' });

    await user.type(search, 'Review the API');
    expect(within(tree).getByRole('treeitem', { name: 'code-reviewer: Review the API' })).toBeInTheDocument();

    await user.clear(search);
    expect(within(tree).queryByRole('treeitem', { name: 'code-reviewer: Review the API' })).not.toBeInTheDocument();
  });

  it('[spec:canvas-view#S25] names Expand all and Collapse all and explains each in a tooltip', async () => {
    const user = userEvent.setup();
    renderCanvas();
    await openCanvasCollapsed(user);

    for (const name of ['Expand all', 'Collapse all']) {
      const button = screen.getByRole('button', { name });
      expect(button).toHaveTextContent('');
      act(() => button.focus());
      expect(await screen.findByRole('tooltip')).toHaveTextContent(name);
      act(() => button.blur());
      await waitFor(() => expect(screen.queryByRole('tooltip')).not.toBeInTheDocument());
    }
  });
});

describe('Canvas view — the saved outline', () => {
  async function renderSaved(outline: OutlineView, tabs = 1, save = vi.fn((state: NavigationState) => Promise.resolve({ ok: true as const, state }))) {
    installBridge(
      fakeBridge({
        taskBoard: vi.fn(() => Promise.resolve(feed())),
        onTaskBoard: vi.fn(() => () => undefined),
        taskGraph: vi.fn(() => Promise.resolve({ ok: true as const, graph: sampleGraph() })),
        onTaskGraph: vi.fn(() => () => undefined),
        saveNavigationState: save,
      }),
    );
    render(
      <WorkspaceProvider initialState={{ ...DEFAULT_NAVIGATION_STATE, outline }}>
        {Array.from({ length: tabs }, (_, index) => (
          <Board key={index} clock={clock} />
        ))}
      </WorkspaceProvider>,
    );
    const user = userEvent.setup();
    await waitFor(() => expect(screen.getAllByRole('group', { name: 'View' })).toHaveLength(tabs));
    for (const view of screen.getAllByRole('group', { name: 'View' })) await user.click(within(view).getByRole('button', { name: 'Canvas' }));
    await waitFor(() => expect(screen.getAllByRole('toolbar', { name: 'Canvas controls' })).toHaveLength(tabs), { timeout: 5_000 });
    return user;
  }
  const widths = () => screen.getAllByRole('separator', { name: 'Resize outline' }).map((each) => each.getAttribute('aria-valuenow'));

  it('[spec:canvas-view#S12] opens collapsed and at the saved width', async () => {
    const user = await renderSaved({ collapsed: true, width: 360 });
    expect(screen.queryByRole('separator', { name: 'Resize outline' })).not.toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Expand outline' }));
    expect(widths()).toEqual(['360']);
  });

  it('[spec:canvas-view#S12] shares one width between two project tabs', async () => {
    const user = await renderSaved({ width: 360 }, 2);
    expect(widths()).toEqual(['360', '360']);

    act(() => screen.getAllByRole('separator', { name: 'Resize outline' })[0]!.focus());
    await user.keyboard('{Home}');
    expect(widths()).toEqual(['288', '288']);
  });

  it.each<OutlineView>([{ width: 360 }, { collapsed: true, width: 360 }])(
    '[spec:canvas-view#S16] saves a width changed in full screen and keeps the saved collapsed state (%o)',
    async (outline) => {
      const save = vi.fn((state: NavigationState) => Promise.resolve({ ok: true as const, state }));
      const user = await renderSaved(outline, 1, save);

      await user.click(screen.getByRole('button', { name: 'Full screen' }));
      await user.click(screen.getByRole('button', { name: 'Expand outline' }));
      act(() => screen.getByRole('separator', { name: 'Resize outline' }).focus());
      await user.keyboard('{ArrowRight}');
      await user.click(screen.getByRole('button', { name: 'Collapse outline' }));
      await user.click(screen.getByRole('button', { name: 'Expand outline' }));
      act(() => void window.dispatchEvent(new Event('pagehide')));

      expect(save.mock.lastCall![0].outline).toEqual({ ...outline, width: 344 });
    },
  );
});

describe('Canvas view — models table', () => {
  const entry = (model: string, usd: string | null, extra: Record<string, unknown> = {}) => ({
    provider: 'anthropic',
    model,
    known_usd: usd,
    state: usd === null ? ('unknown' as const) : ('known' as const),
    priced_tokens: usd === null ? null : 1000,
    total_tokens: 1000,
    basis: 'snapshot' as const,
    source: 'fixture',
    as_of: '2026-12-02',
    ...extra,
  });

  it('[spec:canvas-view#S26] shows the per-model table in the details panel when the node has model costs', async () => {
    const graph = sampleGraph();
    const nodes = graph.nodes.map((node) => (node.id === 'span:s1:a' ? { ...node, model_costs: [entry('opus-5', '1.5', { calls: 3 })] } : node));
    const user = userEvent.setup();
    renderCanvas({ ok: true, graph: { ...graph, nodes } });
    const tree = await openCanvasCollapsed(user);
    await user.click(screen.getByRole('button', { name: 'Expand all' }));

    await user.click(within(tree).getByRole('treeitem', { name: 'backend-developer: Build the cart API' }));
    const detail = await screen.findByRole('complementary', { name: 'backend-developer' });

    const table = within(detail).getByRole('table');
    expect(within(table).getAllByRole('columnheader').map((cell) => cell.textContent)).toEqual(['Model', 'Calls', 'Tokens', 'List-rate']);
    expect(within(table).getByText('anthropic/opus-5')).toBeInTheDocument();
  });

  it('[spec:canvas-view#S26] shows no table for a node without model costs', async () => {
    const user = userEvent.setup();
    renderCanvas();
    const tree = await openCanvasCollapsed(user);
    await user.click(screen.getByRole('button', { name: 'Expand all' }));

    await user.click(within(tree).getByRole('treeitem', { name: 'backend-developer: Build the cart API' }));
    const detail = await screen.findByRole('complementary', { name: 'backend-developer' });

    expect(within(detail).queryByRole('table')).not.toBeInTheDocument();
  });
});

describe('clearing idle and ended sessions', () => {
  type User = ReturnType<typeof userEvent.setup>;
  const clearButton = () => screen.getByRole('button', { name: 'Clear idle and ended sessions' });
  const row = (label: string) =>
    within(screen.getByRole('tree', { name: 'Canvas outline' })).queryByRole('treeitem', { name: `Session: ${label}` });
  const toggle = () => screen.getByRole('button', { name: 'Hide cleared, and finished older than 1 day' });

  type Group = TaskGraph['groups'][number];
  function withGroups(change: (group: Group) => Partial<Group>): TaskGraph {
    const graph = sampleGraph();
    return { ...graph, groups: graph.groups.map((each) => (each.kind === 'session' ? { ...each, ...change(each) } : each)) };
  }
  const allEnded = () => {
    const graph = withGroups((group) => (group.id === 'session:s1' ? { status: 'ended', ended_at: NOW - 100 } : {}));
    // A closed session has nothing running left.
    return { ...graph, nodes: graph.nodes.map((each) => (each.status === 'running' ? { ...each, status: 'interrupted' as const } : each)) };
  };

  async function start(result?: TaskGraphResult) {
    const user: User = userEvent.setup();
    const view = renderCanvas(result);
    await openCanvas(user);
    return { user, ...view };
  }

  /** The sample graph plus `s3`, idle, with a background agent when `agent` says so. */
  function withIdle(session: Partial<Group> = {}, agent?: { status: 'running' | 'completed'; at: number }): TaskGraph {
    const graph = sampleGraph();
    const idle = graphGroup({ id: 'session:s3', kind: 'session', label: 'Waiting', provider: 'claude', status: 'idle', started_at: NOW - 9000, ...session });
    const nodes = [graphNode({ id: 'main:s3', kind: 'main', group: 'session:s3', label: 'Main session', status: null, model: null })];
    if (agent !== undefined) {
      nodes.push(graphNode({ id: 'span:s3:x', group: 'session:s3', description: 'Background job', background: true, status: agent.status, started_at: agent.at }));
    }
    return { ...graph, groups: [...graph.groups, idle], nodes: [...graph.nodes, ...nodes] };
  }

  /** The canvas with the board feed pushable too: `s3` is what the board knows of it. */
  async function startIdle(graph: TaskGraph = withIdle()) {
    const user: User = userEvent.setup();
    const record = (overrides: Partial<BoardSession>) =>
      feed([boardSession({ session_id: 's3', status: 'idle', created_at: NOW - 9000, last_activity_at: NOW - 3000, tasks: [], ...overrides })]);
    let toGraph: (next: TaskGraphResult) => void = () => undefined;
    let toBoard: (next: BoardFeed) => void = () => undefined;
    installBridge(
      fakeBridge({
        taskBoard: vi.fn(() => Promise.resolve(record({}))),
        onTaskBoard: vi.fn((listener: (next: BoardFeed) => void) => {
          toBoard = listener;
          return () => undefined;
        }),
        taskGraph: vi.fn(() => Promise.resolve({ ok: true as const, graph })),
        onTaskGraph: vi.fn((_projectId: string, listener: (next: TaskGraphResult) => void) => {
          toGraph = listener;
          return () => undefined;
        }),
      }),
    );
    render(<Board clock={clock} />);
    await openCanvas(user);
    return {
      user,
      push: (next: TaskGraph) => act(() => toGraph({ ok: true, graph: next })),
      pushBoard: (overrides: Partial<BoardSession>) => act(() => toBoard(record(overrides))),
    };
  }

  it('[spec:canvas-view#S27] clears idle and ended sessions, open PR/MR or not, and keeps what runs', async () => {
    const graph = withIdle();
    const { user } = await startIdle({
      ...graph,
      nodes: graph.nodes.map((each) =>
        each.id === 'span:s2:t1' ? { ...each, pr: { kind: 'pr' as const, number: 7, url: 'https://github.com/o/r/pull/7', state: 'open' as const } } : each,
      ),
    });
    expect(row('Old session')).toBeInTheDocument();
    expect(row('Waiting')).toBeInTheDocument();

    await user.click(clearButton());

    expect(row('Old session')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Expand session Old session' })).not.toBeInTheDocument();
    expect(row('Waiting')).not.toBeInTheDocument();
    expect(row('Cart rework')).toBeInTheDocument();
    // Nothing is left to clear: the button keeps the focus and says why it does nothing.
    expect(clearButton()).toHaveAttribute('aria-disabled', 'true');
    expect(clearButton()).toHaveFocus();
    act(() => clearButton().blur());
    act(() => clearButton().focus());
    expect(await screen.findByRole('tooltip')).toHaveTextContent('Nothing to clear: every session is running');
  });

  it('[spec:canvas-view#S27] keeps an idle session whose background agent is running', async () => {
    const { user } = await startIdle(withIdle({}, { status: 'running', at: NOW - 3000 }));
    await user.click(clearButton());
    expect(row('Waiting')).toBeInTheDocument();
    expect(row('Old session')).not.toBeInTheDocument();
  });

  it('[spec:canvas-view#S27] keeps a cleared idle session hidden when it only gets closed', async () => {
    const { user, push, pushBoard } = await startIdle();
    await user.click(clearButton());

    pushBoard({ status: 'ended', ended_at: NOW - 5, last_activity_at: NOW - 5 });
    expect(row('Waiting')).not.toBeInTheDocument();
    push(withIdle({ status: 'ended', ended_at: NOW - 5 }));
    expect(row('Waiting')).not.toBeInTheDocument();
  });

  it('[spec:canvas-view#S27] brings an idle session back on a new prompt, until the next click', async () => {
    const { user, push, pushBoard } = await startIdle();
    await user.click(clearButton());

    pushBoard({ last_activity_at: NOW - 20 });
    expect(row('Waiting')).toBeInTheDocument();
    // Once seen back, closing it does not hide it again.
    pushBoard({ status: 'ended', ended_at: NOW - 5, last_activity_at: NOW - 5 });
    push(withIdle({ status: 'ended', ended_at: NOW - 5 }));
    expect(row('Waiting')).toBeInTheDocument();
    await user.click(clearButton());
    expect(row('Waiting')).not.toBeInTheDocument();
  });

  it('[spec:canvas-view#S27] brings an idle session back when an agent starts in it', async () => {
    const { user, push } = await startIdle();
    await user.click(clearButton());
    push(withIdle({}, { status: 'completed', at: NOW - 30 }));
    expect(row('Waiting')).toBeInTheDocument();
  });

  it('[spec:canvas-view#S27] keeps one that ends later, brings a resumed one back, and clears again', async () => {
    const { user, push } = await start();
    await user.click(clearButton());

    push({ ok: true, graph: withGroups((group) => (group.id === 'session:s1' ? { status: 'ended', ended_at: NOW - 100 } : {})) });
    expect(row('Cart rework')).toBeInTheDocument();
    expect(row('Old session')).not.toBeInTheDocument();

    const resumed = withGroups((group) => (group.id === 'session:s2' ? { status: 'active', ended_at: null } : {}));
    const nodes = resumed.nodes.map((each) => (each.id === 'span:s2:t1' ? { ...each, started_at: NOW - 20, ended_at: NOW - 15 } : each));
    push({ ok: true, graph: { ...resumed, nodes } });
    expect(row('Old session')).toBeInTheDocument();

    // It was seen running again, so ending once more does not hide it.
    push({ ok: true, graph: { ...withGroups((group) => (group.id === 'session:s2' ? { ended_at: NOW - 10 } : {})), nodes } });
    expect(row('Old session')).toBeInTheDocument();
    await user.click(clearButton());
    expect(row('Old session')).not.toBeInTheDocument();
  });

  it('[spec:canvas-view#S27] shows them again with the toggle off, and hides them on a press or on Clear', async () => {
    const { user } = await start();
    await user.click(clearButton());

    await user.click(toggle());
    expect(row('Old session')).toBeInTheDocument();
    await user.click(toggle());
    expect(row('Old session')).not.toBeInTheDocument();
    act(() => toggle().blur());
    act(() => toggle().focus());
    expect(await screen.findByRole('tooltip')).toHaveTextContent('(1 hidden)');

    await user.click(toggle());
    expect(toggle()).toHaveAttribute('aria-pressed', 'false');
    await user.click(clearButton());
    expect(toggle()).toHaveAttribute('aria-pressed', 'true');
    expect(row('Old session')).not.toBeInTheDocument();
  });

  it('[spec:canvas-view#S27] says so when nothing is left, leaves full screen and offers the way back', async () => {
    const user = userEvent.setup();
    renderCanvas({ ok: true, graph: allEnded() }, [], { status: 'ended', ended_at: NOW - 100, last_activity_at: NOW - 100 });
    await openCanvas(user);
    await user.click(screen.getByRole('button', { name: 'Full screen' }));
    await user.click(screen.getByRole('button', { name: 'Expand outline' }));

    await user.click(clearButton());

    expect(screen.getByText(/was cleared or finished more than 1 day ago, and is hidden/)).toBeInTheDocument();
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(document.querySelector('[inert]')).toBeNull();
    const back = screen.getByRole('button', { name: 'Show hidden sessions' });
    expect(back).toHaveFocus();
    await user.click(back);
    expect(await screen.findByRole('toolbar', { name: 'Canvas controls' })).toBeInTheDocument();
  });

  async function startInWorkspace(state: NavigationState) {
    const user: User = userEvent.setup();
    let toGraph: (next: TaskGraphResult) => void = () => undefined;
    const bridge = fakeBridge({
      taskBoard: vi.fn(() => Promise.resolve(feed())),
      onTaskBoard: vi.fn(() => () => undefined),
      taskGraph: vi.fn(() => Promise.resolve({ ok: true as const, graph: sampleGraph() })),
      onTaskGraph: vi.fn((_projectId: string, listener: (next: TaskGraphResult) => void) => {
        toGraph = listener;
        return () => undefined;
      }),
    });
    installBridge(bridge);
    const view = render(
      <WorkspaceProvider initialState={state}>
        <Board clock={clock} />
      </WorkspaceProvider>,
    );
    await openCanvas(user);
    const push = (graph: TaskGraph) => act(() => toGraph({ ok: true, graph }));
    return { user, bridge, view, push };
  }

  it('[spec:canvas-view#S27] saves nothing more when the same graph arrives again after a clear or a return', async () => {
    const { user, bridge, push } = await startInWorkspace(DEFAULT_NAVIGATION_STATE);
    const pause = () => act(() => new Promise<void>((resolve) => window.setTimeout(resolve, SAVE_DELAY_MS + 100)));
    const saves = () => vi.mocked(bridge.saveNavigationState).mock.calls.length;
    await user.click(clearButton());
    await pause();
    const cleared = saves();
    push(sampleGraph());
    push(sampleGraph());
    await pause();
    expect(saves()).toBe(cleared);

    const graph = sampleGraph();
    const resumed = {
      ...graph,
      groups: graph.groups.map((each) => (each.id === 'session:s2' ? { ...each, status: 'idle' as const, ended_at: null } : each)),
      nodes: graph.nodes.map((each) => (each.id === 'span:s2:t1' ? { ...each, ended_at: NOW - 15 } : each)),
    };
    push(resumed);
    await pause();
    const returned = saves();
    expect(returned).toBe(cleared + 1);
    push(structuredClone(resumed));
    push(structuredClone(resumed));
    await pause();
    expect(saves()).toBe(returned);
  });

  it('[spec:canvas-view#S27] says finished when an old mark is not what hides the sessions', async () => {
    const user = userEvent.setup();
    const graph = allEnded();
    const aged = { ...graph, groups: graph.groups.map((each) => (each.kind === 'session' ? { ...each, started_at: NOW - 200_000, ended_at: NOW - 190_000 } : each)) };
    installBridge(
      fakeBridge({
        taskBoard: vi.fn(() => Promise.resolve(feed([], { status: 'ended', ended_at: NOW - 190_000, last_activity_at: NOW - 190_000 }))),
        onTaskBoard: vi.fn(() => () => undefined),
        taskGraph: vi.fn(() => Promise.resolve({ ok: true as const, graph: { ...aged, nodes: aged.nodes.map((each) => ({ ...each, pr: null, started_at: null, ended_at: null })) } })),
        onTaskGraph: vi.fn(() => () => undefined),
      }),
    );
    render(
      <WorkspaceProvider initialState={{ ...DEFAULT_NAVIGATION_STATE, clearedSessions: { 'proj-a': { gone: NOW } } }}>
        <Board clock={clock} />
      </WorkspaceProvider>,
    );
    await user.click(within(await screen.findByRole('group', { name: 'View' })).getByRole('button', { name: 'Canvas' }));
    expect(await screen.findByText(/finished more than 1 day ago and is hidden/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Show finished sessions' })).toBeInTheDocument();
  });

  it('[spec:canvas-view#S27] survives a restart, per project', async () => {
    const other = { ...DEFAULT_NAVIGATION_STATE, clearedSessions: { 'proj-b': { s2: NOW } } };
    const first = await startInWorkspace(other);
    // Another project's clearing hides nothing here.
    expect(row('Old session')).toBeInTheDocument();
    await first.user.click(clearButton());
    first.view.unmount();
    const saved = { ...other, clearedSessions: { 'proj-b': { s2: NOW }, 'proj-a': { s2: NOW - 5000 } } };
    expect(first.bridge.saveNavigationState).toHaveBeenLastCalledWith(saved);
    cleanup();

    await startInWorkspace(saved);
    expect(row('Cart rework')).toBeInTheDocument();
    expect(row('Old session')).not.toBeInTheDocument();
  });
});
