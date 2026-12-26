/**
 * The canvas model (ADR-0063, spec canvas-view): deterministic layout, collapse levels, user
 * overrides, focus, heat and the label rules that keep unknown usage from reading as zero.
 */
import { describe, expect, it } from 'vitest';

import {
  NODE_WIDTH,
  defaultCollapsed,
  displayedCost,
  effectiveCollapsed,
  explicitlyExpanded,
  filterGraphByPeriod,
  filterGraphByRetention,
  filterOutlineTree,
  focusSet,
  frameTokensLabel,
  heatTone,
  indexGraph,
  layoutGraph,
  nodeDescription,
  nodeTitle,
  nodeTokensLabel,
  orderModelCosts,
  outlineTree,
  revealPlan,
  roleFamily,
  sessionStates,
  statusTone,
  traceProblems,
  visibleGraph,
  type LayoutBox,
} from '../src/renderer/canvasModel.js';
import type { TaskGraph } from '../src/shared/api.js';
import { NOW } from './fixtures/board.js';
import { TURN, graphGroup, graphNode, sampleGraph, spawn } from './fixtures/canvasGraph.js';
import { boardSession } from './fixtures/board.js';

const ALL = { level: 'all' as const, collapsed: new Set<string>() };

function box(boxes: readonly LayoutBox[], id: string): LayoutBox {
  const found = boxes.find((each) => each.id === id);
  if (found === undefined) throw new Error(`no box ${id}`);
  return found;
}

function shuffled(graph: TaskGraph): TaskGraph {
  return { ...graph, groups: [...graph.groups].reverse(), nodes: [...graph.nodes].reverse(), edges: [...graph.edges].reverse() };
}

describe('layoutGraph', () => {
  it('[spec:canvas-view#S11] lays the same data out in the same place, whatever the input order', () => {
    const first = layoutGraph(sampleGraph(), ALL);
    const second = layoutGraph(shuffled(sampleGraph()), ALL);
    const byId = (boxes: readonly LayoutBox[]) => Object.fromEntries(boxes.map((each) => [each.id, each]));
    expect(byId(second.boxes)).toEqual(byId(first.boxes));
    expect(layoutGraph(sampleGraph(), ALL)).toEqual(first);
  });

  it('puts parents before children, with children positioned inside their frame', () => {
    const { boxes } = layoutGraph(sampleGraph(), ALL);
    const seen = new Set<string>();
    for (const each of boxes) {
      if (each.parent !== null) expect(seen.has(each.parent)).toBe(true);
      seen.add(each.id);
    }
    const turn = box(boxes, TURN);
    expect(turn.parent).toBe('session:s1');
    for (const id of ['span:s1:a', 'span:s1:b', 'span:s1:a1', 'span:s1:a2']) {
      const node = box(boxes, id);
      expect(node.parent).toBe(TURN);
      expect(node.x + node.width).toBeLessThanOrEqual(turn.width);
      expect(node.y + node.height).toBeLessThanOrEqual(turn.height);
    }
  });

  it('[spec:canvas-view#S2] draws depth along y and orders siblings by start time', () => {
    const { boxes } = layoutGraph(sampleGraph(), ALL);
    const a = box(boxes, 'span:s1:a');
    const b = box(boxes, 'span:s1:b');
    const a1 = box(boxes, 'span:s1:a1');
    const a2 = box(boxes, 'span:s1:a2');
    // b started before a, so it is the left sibling.
    expect(b.x).toBeLessThan(a.x);
    expect(a.y).toBe(b.y);
    expect(a1.y).toBeGreaterThan(a.y);
    expect(a1.x).toBeLessThan(a2.x);
    // The parent sits centred over its children.
    expect(a.x + NODE_WIDTH / 2).toBeCloseTo((a1.x + a2.x + NODE_WIDTH) / 2);
  });

  it('places sessions side by side, newest first, and stacks a session\'s main above its turns', () => {
    const { boxes } = layoutGraph(sampleGraph(), ALL);
    const s1 = box(boxes, 'session:s1');
    const s2 = box(boxes, 'session:s2');
    expect(s1.x).toBeLessThan(s2.x);
    expect(box(boxes, 'main:s1').y).toBeLessThan(box(boxes, TURN).y);
  });

  it('[spec:canvas-view#S3] hangs the agents of a session without a trace straight off its frame', () => {
    const { boxes } = layoutGraph(sampleGraph(), ALL);
    expect(box(boxes, 'span:s2:t1').parent).toBe('session:s2');
    expect(box(boxes, 'span:s2:t1').y).toBeGreaterThan(box(boxes, 'main:s2').y);
  });
});

describe('visibleGraph', () => {
  it('[spec:canvas-view#S7] sessions only: every session is a collapsed frame with its node count', () => {
    const view = visibleGraph(sampleGraph(), { level: 'sessions', collapsed: new Set() });
    expect(view.visible.size).toBe(0);
    expect(view.sessions.map((each) => [each.group.id, each.collapsed, each.hidden])).toEqual([
      ['session:s1', true, 5],
      ['session:s2', true, 2],
    ]);
  });

  it('[spec:canvas-view#S7] turns: main nodes stay, turns collapse and say how much they hide', () => {
    const view = visibleGraph(sampleGraph(), { level: 'turns', collapsed: new Set() });
    expect([...view.visible].sort()).toEqual(['main:s1', 'main:s2', 'span:s2:t1']);
    expect(view.sessions[0]!.turns[0]).toMatchObject({ collapsed: true, hidden: 4 });
  });

  it('[spec:canvas-view#S7] top-level agents: sub-agents are hidden and counted on their parent', () => {
    const view = visibleGraph(sampleGraph(), { level: 'agents', collapsed: new Set() });
    expect(view.visible.has('span:s1:a')).toBe(true);
    expect(view.visible.has('span:s1:a1')).toBe(false);
    expect(view.hiddenBelow.get('span:s1:a')).toBe(2);
    expect(view.edges.map((each) => each.to)).not.toContain('span:s1:a1');
  });

  it('[spec:canvas-view#S7] collapsing one agent hides only its subtree, and expanding restores it', () => {
    const collapsed = visibleGraph(sampleGraph(), { level: 'all', collapsed: new Set(['span:s1:a']) });
    expect(collapsed.visible.has('span:s1:a')).toBe(true);
    expect(collapsed.visible.has('span:s1:a2')).toBe(false);
    expect(collapsed.visible.has('span:s1:b')).toBe(true);
    expect(visibleGraph(sampleGraph(), ALL).visible.size).toBe(7);
  });

  it('[spec:canvas-view#S7] a frame or agent expanded by hand opens even where the level folds it', () => {
    const expanded = explicitlyExpanded(new Map([['session:s1', false], [TURN, false], ['span:s1:a', false], ['span:s1:b', true]]));
    expect([...expanded].sort()).toEqual(['session:s1', 'span:s1:a', TURN].sort());
    const sessions = visibleGraph(sampleGraph(), { level: 'sessions', collapsed: new Set(), expanded: new Set(['session:s1']) });
    expect(sessions.sessions.map((each) => [each.group.id, each.collapsed])).toEqual([
      ['session:s1', false],
      ['session:s2', true],
    ]);
    expect(sessions.sessions[0]!.turns[0]).toMatchObject({ collapsed: true });
    const turns = visibleGraph(sampleGraph(), { level: 'turns', collapsed: new Set(), expanded: new Set([TURN]) });
    expect(turns.sessions[0]!.turns[0]).toMatchObject({ collapsed: false, hidden: 0 });
    const agents = visibleGraph(sampleGraph(), { level: 'agents', collapsed: new Set(), expanded: new Set(['span:s1:a']) });
    expect(agents.visible.has('span:s1:a1')).toBe(true);
  });

  it('starts ended sessions collapsed, and an explicit choice overrides that default', () => {
    expect([...defaultCollapsed(sampleGraph())]).toEqual(['session:s2']);
    expect(effectiveCollapsed(sampleGraph(), new Map([['session:s2', false]])).has('session:s2')).toBe(false);
    expect(effectiveCollapsed(sampleGraph(), new Map([['span:s1:a', true]])).has('span:s1:a')).toBe(true);
    // A choice is the state picked, not a flip: a session expanded while open stays expanded once it ends.
    const ended = sampleGraph();
    const endedNow = { ...ended, groups: ended.groups.map((each) => (each.id === 'session:s1' ? { ...each, status: 'ended' as const } : each)) };
    expect(effectiveCollapsed(endedNow, new Map([['session:s1', false]])).has('session:s1')).toBe(false);
    expect(effectiveCollapsed(sampleGraph(), new Map([['session:s1', false]])).has('session:s1')).toBe(false);
  });
});

describe('filterGraphByPeriod', () => {
  it('keeps open sessions and the ended ones that ended inside the period', () => {
    const narrowed = filterGraphByPeriod(sampleGraph(), NOW - 3000);
    expect(narrowed.groups.map((each) => each.id)).toEqual(['session:s1', TURN]);
    expect(narrowed.nodes.some((each) => each.group === 'session:s2')).toBe(false);
    expect(narrowed.edges.some((each) => each.from === 'main:s2')).toBe(false);
    expect(filterGraphByPeriod(sampleGraph(), null)).toEqual(sampleGraph());
  });
});

describe('cleared sessions', () => {
  const ids = (view: { readonly graph: TaskGraph }) => view.graph.groups.map((each) => each.id);
  const s2 = (graph: TaskGraph, records: Parameters<typeof sessionStates>[1] = []) => sessionStates(graph, records).find((each) => each.sessionId === 's2')!;
  const withS2 = (overrides: Partial<TaskGraph['groups'][number]>): TaskGraph => {
    const base = sampleGraph();
    return { ...base, groups: base.groups.map((each) => (each.id === 'session:s2' ? { ...each, ...overrides } : each)) };
  };

  it('[spec:canvas-view#S27] hides the cleared frames, open PR/MR or not', () => {
    const base = sampleGraph();
    const graph: TaskGraph = {
      ...base,
      nodes: base.nodes.map((each) =>
        each.id === 'span:s2:t1' ? { ...each, pr: { kind: 'pr' as const, number: 7, url: 'https://github.com/o/r/pull/7', state: 'open' as const } } : each,
      ),
    };
    const view = filterGraphByRetention(graph, NOW - 99_999, new Set(['session:s2']));
    expect(view.hiddenSessions).toBe(1);
    expect(ids(view)).toEqual(['session:s1', TURN]);
  });

  it('[spec:canvas-view#S27] can clear an idle or ended session with no agent running', () => {
    expect(sessionStates(sampleGraph(), []).map((each) => [each.sessionId, each.clearable])).toEqual([
      ['s2', true],
      ['s1', false],
    ]);
    expect(s2(withS2({ status: 'idle', ended_at: null })).clearable).toBe(true);
    const idle = withS2({ status: 'idle', ended_at: null });
    const busy = { ...idle, nodes: idle.nodes.map((each) => (each.id === 'span:s2:t1' ? { ...each, status: 'running' as const } : each)) };
    expect(s2(busy).clearable).toBe(false);
  });

  it('[spec:canvas-view#S27] never clears a session the board already reports as active', () => {
    const idle = withS2({ status: 'idle', ended_at: null });
    const record = (status: 'active' | 'idle') => boardSession({ session_id: 's2', status, tasks: [] });
    expect(s2(idle, [record('active')]).clearable).toBe(false);
    expect(s2(idle, [record('idle')]).clearable).toBe(true);
  });

  it('[spec:canvas-view#S27] dates activity from agents and the board, never from the close', () => {
    const open = withS2({ status: 'idle', ended_at: null });
    expect(s2(open).activity).toBe(NOW - 5000);
    const prompted = boardSession({ session_id: 's2', status: 'idle', created_at: NOW - 5000, last_activity_at: NOW - 100, tasks: [] });
    expect(s2(open, [prompted]).activity).toBe(NOW - 100);
    const closed = { ...prompted, status: 'ended' as const, ended_at: NOW - 100 };
    expect(s2(withS2({ ended_at: NOW - 100 }), [closed]).activity).toBe(NOW - 5000);
    // A graph older than the board still leaves the close out.
    expect(s2(open, [closed]).activity).toBe(NOW - 5000);
  });
});

describe('filterGraphByRetention', () => {
  it('[spec:canvas-view#S20] hides an ended session that ended before the cutoff, with its nodes and edges', () => {
    const view = filterGraphByRetention(sampleGraph(), NOW - 3000);
    expect(view.hiddenSessions).toBe(1);
    expect(view.graph.groups.map((each) => each.id)).toEqual(['session:s1', TURN]);
    expect(view.graph.nodes.some((each) => each.group === 'session:s2')).toBe(false);
    expect(view.graph.edges.some((each) => each.from === 'main:s2')).toBe(false);
  });

  it('[spec:canvas-view#S20] keeps an ended session that still holds an open PR/MR', () => {
    const base = sampleGraph();
    const graph: TaskGraph = {
      ...base,
      nodes: base.nodes.map((each) =>
        each.id === 'span:s2:t1' ? { ...each, pr: { kind: 'pr' as const, number: 7, url: 'https://github.com/o/r/pull/7', state: 'open' as const } } : each,
      ),
    };
    expect(filterGraphByRetention(graph, NOW - 3000).hiddenSessions).toBe(0);
  });

  it('[spec:canvas-view#S20] never hides an open session or its latest turn, however old', () => {
    const view = filterGraphByRetention(sampleGraph(), NOW + 999_999);
    expect(view.graph.groups.map((each) => each.id)).toEqual(['session:s1', TURN]);
    expect(view.hiddenTurns).toBe(0);
  });

  it('[spec:canvas-view#S20] returns the graph unchanged when nothing is older than the cutoff', () => {
    const graph = sampleGraph();
    expect(filterGraphByRetention(graph, NOW - 99_999)).toEqual({ graph, hiddenSessions: 0, hiddenTurns: 0 });
  });

  it('[spec:canvas-view#S20] hides an earlier finished turn of an open session, but keeps one with a live agent or an open PR/MR', () => {
    const base = sampleGraph();
    const oldDone = `turn:s1:${NOW - 90_000}`;
    const oldLive = `turn:s1:${NOW - 80_000}`;
    const graph: TaskGraph = {
      ...base,
      groups: [
        ...base.groups,
        graphGroup({ id: oldDone, kind: 'turn', parent: 'session:s1', at: NOW - 90_000 }),
        graphGroup({ id: oldLive, kind: 'turn', parent: 'session:s1', at: NOW - 80_000 }),
      ],
      nodes: [
        ...base.nodes,
        graphNode({ id: 'span:s1:old', group: oldDone, started_at: NOW - 90_000, ended_at: NOW - 89_000 }),
        graphNode({ id: 'span:s1:idle', group: oldLive, status: 'idle', started_at: NOW - 80_000 }),
      ],
      edges: [...base.edges, spawn('main:s1', 'span:s1:old'), spawn('main:s1', 'span:s1:idle')],
    };
    const view = filterGraphByRetention(graph, NOW - 86_400);
    expect(view.hiddenTurns).toBe(1);
    expect(view.graph.groups.some((each) => each.id === oldDone)).toBe(false);
    expect(view.graph.groups.some((each) => each.id === oldLive)).toBe(true);
    expect(view.graph.nodes.some((each) => each.id === 'span:s1:old')).toBe(false);
    expect(view.graph.edges.some((each) => each.to === 'span:s1:old')).toBe(false);

    const withPr: TaskGraph = {
      ...graph,
      nodes: graph.nodes.map((each) =>
        each.id === 'span:s1:old' ? { ...each, pr: { kind: 'pr' as const, number: 9, url: 'https://github.com/o/r/pull/9', state: 'open' as const } } : each,
      ),
    };
    expect(filterGraphByRetention(withPr, NOW - 86_400).hiddenTurns).toBe(0);
  });

  it('[spec:canvas-view#S20] dates an ended session with no end by its latest agent activity, as the board does', () => {
    const base = sampleGraph();
    const graph: TaskGraph = {
      ...base,
      groups: base.groups.map((each) => (each.id === 'session:s2' ? { ...each, ended_at: null, started_at: NOW - 200_000 } : each)),
      nodes: base.nodes.map((each) => (each.id === 'span:s2:t1' ? { ...each, started_at: NOW - 100, ended_at: NOW - 50 } : each)),
    };
    expect(filterGraphByRetention(graph, NOW - 86_400).hiddenSessions).toBe(0);
    const quiet: TaskGraph = { ...graph, nodes: base.nodes };
    expect(filterGraphByRetention(quiet, NOW - 86_400).hiddenSessions).toBe(1);
  });

  it('[spec:canvas-view#S20] never sheds single turns from an ended session it keeps', () => {
    const base = sampleGraph();
    const oldTurn = `turn:s2:${NOW - 90_000}`;
    const graph: TaskGraph = {
      ...base,
      groups: [
        ...base.groups.map((each) => (each.id === 'session:s2' ? { ...each, ended_at: NOW - 60 } : each)),
        graphGroup({ id: oldTurn, kind: 'turn', parent: 'session:s2', at: NOW - 90_000 }),
        graphGroup({ id: `turn:s2:${NOW - 100}`, kind: 'turn', parent: 'session:s2', at: NOW - 100 }),
      ],
      nodes: [...base.nodes, graphNode({ id: 'span:s2:old', group: oldTurn, started_at: NOW - 90_000, ended_at: NOW - 89_000 })],
    };
    const view = filterGraphByRetention(graph, NOW - 86_400);
    expect(view.hiddenTurns).toBe(0);
    expect(view.graph.groups.some((each) => each.id === oldTurn)).toBe(true);
  });
});

describe('focusSet', () => {
  it('[spec:canvas-view#S8] holds the node, its ancestors and its descendants', () => {
    expect([...focusSet(sampleGraph(), 'span:s1:a')].sort()).toEqual(['main:s1', 'span:s1:a', 'span:s1:a1', 'span:s1:a2']);
    expect([...focusSet(sampleGraph(), 'span:s1:a1')].sort()).toEqual(['main:s1', 'span:s1:a', 'span:s1:a1']);
    expect(focusSet(sampleGraph(), 'nope').size).toBe(0);
  });
});

describe('heat and tones', () => {
  it('[spec:canvas-view#S9] scales with tokens and keeps unknown usage apart from the lowest level', () => {
    expect(heatTone(null, 1000)).toBe('unknown');
    expect(heatTone(0, 1000)).toBe(0);
    expect(heatTone(1, 1000)).toBe(1);
    expect(heatTone(500, 1000)).toBe(2);
    expect(heatTone(1000, 1000)).toBe(4);
    expect(heatTone(50, 0)).toBe(0);
  });

  it('[spec:canvas-view#S5] shows n/a for unknown usage and marks an incomplete frame total', () => {
    expect(nodeTokensLabel({ kind: 'agent', tokens: 0, subtree_tokens: 0, usage_complete: false })).toBe('n/a');
    expect(nodeTokensLabel({ kind: 'agent', tokens: 12_345, subtree_tokens: 20_000, usage_complete: true })).toBe('12k');
    // The main node reports no work of its own: it shows the session total, never a bare 0.
    expect(nodeTokensLabel({ kind: 'main', tokens: 0, subtree_tokens: 12_345, usage_complete: true })).toBe('12k');
    expect(nodeTokensLabel({ kind: 'main', tokens: 0, subtree_tokens: 0, usage_complete: false })).toBe('n/a');
    expect(frameTokensLabel({ tokens: 1500, usage_complete: false })).toBe('1.5k+ tokens (incomplete)');
    expect(frameTokensLabel({ tokens: 0, usage_complete: false })).toBe('tokens n/a');
    expect(frameTokensLabel({ tokens: 900, usage_complete: true })).toBe('900 tokens');
  });

  it('[spec:canvas-view#S4] gives every status a word, not only a tone', () => {
    expect(statusTone('running')).toEqual({ tone: 'running', label: 'Running' });
    expect(statusTone('idle')).toEqual({ tone: 'idle', label: 'Idle · waiting' });
    expect(statusTone('failed').label).toBe('Failed');
    expect(statusTone('interrupted').label).toBe('Interrupted');
    expect(statusTone(null).tone).toBe('unknown');
  });

  it('[spec:canvas-view#S4] groups roles into families, namespaced names included', () => {
    expect(roleFamily(null, 'main')).toBe('orchestration');
    expect(roleFamily('software-architect')).toBe('planning');
    expect(roleFamily('devteam:backend-developer')).toBe('implementation');
    expect(roleFamily('frontend-reviewer')).toBe('review-qa');
    expect(roleFamily('qa-specialist')).toBe('review-qa');
    expect(roleFamily('anything', 'review')).toBe('review-qa');
    expect(roleFamily('Explore', 'builtin')).toBe('builtin');
    expect(roleFamily(null)).toBe('builtin');
  });
});

describe('outlineTree', () => {
  it('[spec:canvas-view#S12] lists the whole hierarchy whatever the collapse level', () => {
    const tree = outlineTree(sampleGraph());
    expect(tree.map((each) => each.id)).toEqual(['session:s1', 'session:s2']);
    const s1 = tree[0]!;
    expect(s1.children.map((each) => each.id)).toEqual(['main:s1', TURN]);
    const turn = s1.children[1]!;
    expect(turn.children.map((each) => each.id)).toEqual(['span:s1:b', 'span:s1:a']);
    expect(turn.children[1]!.children.map((each) => each.id)).toEqual(['span:s1:a1', 'span:s1:a2']);
    expect(turn.children[1]!.label).toBe('backend-developer: Build the cart API');
  });

  it('[spec:canvas-view#S21] [spec:canvas-view#S24] keeps ancestors while searching prompt text and retains review role metadata', () => {
    const graph = sampleGraph();
    const groups = graph.groups.map((group) =>
      group.id === TURN ? { ...group, prompt_excerpt: 'Repair checkout validation', prompt_origin: 'user' as const } : group,
    );
    const tree = outlineTree({ ...graph, groups });
    const matched = filterOutlineTree(tree, 'checkout validation');
    expect(matched).toHaveLength(1);
    expect(matched[0]!.id).toBe('session:s1');
    expect(matched[0]!.children.map((item) => item.id)).toEqual([TURN]);
    expect(matched[0]!.children[0]!.label).toContain('Repair checkout validation');
    expect(matched[0]!.children[0]!.promptOrigin).toBe('user');
    const review = tree[0]!.children[1]!.children[1]!.children[0]!;
    expect(review.role).toBe('review-qa');
  });
});

describe('revealPlan', () => {
  it('opens the frames and ancestors that hide a node and raises the level only as far as it must', () => {
    const index = indexGraph(sampleGraph());
    expect(revealPlan(index, 'span:s2:t1', 'sessions')).toEqual({ level: 'turns', expand: ['session:s2'] });
    expect(revealPlan(index, 'span:s1:a1', 'turns')).toEqual({ level: 'all', expand: ['session:s1', TURN, 'span:s1:a'] });
    expect(revealPlan(index, 'span:s1:a', 'sessions')).toEqual({ level: 'agents', expand: ['session:s1', TURN] });
    expect(revealPlan(index, TURN, 'sessions')).toEqual({ level: 'turns', expand: ['session:s1'] });
    expect(revealPlan(index, 'session:s2', 'agents')).toEqual({ level: 'agents', expand: [] });
    expect(revealPlan(index, 'nope', 'all')).toBeNull();
  });
});

describe('traceProblems', () => {
  it('reads missing and unreadable traces from the notices', () => {
    expect([...traceProblems(['no_trace:s2', 'bad_trace:s1', 'other'])]).toEqual([
      ['s2', 'missing'],
      ['s1', 'unreadable'],
    ]);
  });
});

describe('nodeDescription', () => {
  const node = (agent: string | null, description: string | null) => graphNode({ id: 'span:s1:x', group: TURN, agent, description });

  it('[spec:canvas-view#S19] drops the agent name the task content starts with, whatever its case', () => {
    expect(nodeDescription(node('software-architect', 'software-architect: Architect plan for VHI-712'))).toBe('Architect plan for VHI-712');
    expect(nodeDescription(node('software-architect', 'Software-Architect:   Plan'))).toBe('Plan');
    expect(nodeTitle(node('software-architect', 'software-architect: Plan'))).toBe('software-architect: Plan');
  });

  it('keeps text that only mentions another name, or is nothing but the prefix', () => {
    expect(nodeDescription(node('software-architect', 'backend-developer: Build it'))).toBe('backend-developer: Build it');
    expect(nodeDescription(node('software-architect', 'software-architects: Plan'))).toBe('software-architects: Plan');
    expect(nodeDescription(node('software-architect', 'software-architect:'))).toBe('software-architect:');
    expect(nodeDescription(node('software-architect', '   '))).toBeNull();
    expect(nodeDescription(node('software-architect', null))).toBeNull();
  });
});

describe('displayedCost', () => {
  const priced = (usd: string) => ({ known_usd: usd, state: 'known' as const, priced_tokens: 1, total_tokens: 1, basis: 'snapshot' as const, source: 'fixture', as_of: '2026-12-02' });
  const node = (kind: 'main' | 'agent', own: string, subtree?: string) =>
    ({ kind, cost: priced(own), ...(subtree === undefined ? {} : { subtree_cost: priced(subtree) }) }) as unknown as Parameters<typeof displayedCost>[0];

  it('uses the subtree cost of a main node', () => {
    expect(displayedCost(node('main', '0.1', '2'))?.known_usd).toBe('2');
  });

  it('falls back to its own cost when a main node has no subtree cost', () => {
    expect(displayedCost(node('main', '0.1'))?.known_usd).toBe('0.1');
  });

  it('uses the own cost of any other node, even with a subtree cost', () => {
    expect(displayedCost(node('agent', '0.5', '9'))?.known_usd).toBe('0.5');
  });
});

describe('orderModelCosts', () => {
  const entry = (model: string, usd: string | null, state: 'known' | 'unknown' = 'known') =>
    ({ provider: 'anthropic', model, known_usd: usd, state, priced_tokens: 1, total_tokens: 1, basis: 'snapshot', source: 'fixture', as_of: '2026-12-02' }) as const;

  it('orders highest list-rate first and keeps ties in the given order', () => {
    const rows = [entry('a', '1'), entry('b', '5'), entry('c', '1')];

    expect(orderModelCosts(rows).map((each) => each.model)).toEqual(['b', 'a', 'c']);
  });

  it('puts unknown and unusable amounts last, stable', () => {
    const rows = [entry('u1', null, 'unknown'), entry('p', '0.01'), entry('nan', 'abc'), entry('u2', '9', 'unknown')];

    expect(orderModelCosts(rows).map((each) => each.model)).toEqual(['p', 'u1', 'nan', 'u2']);
  });

  it('does not mutate its input', () => {
    const rows = [entry('a', '1'), entry('b', '2')];

    orderModelCosts(rows);

    expect(rows.map((each) => each.model)).toEqual(['a', 'b']);
  });
});
