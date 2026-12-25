import { useCallback, useEffect, useId, useMemo, useRef, useState, type ReactNode } from 'react';
import {
  Background,
  MiniMap,
  Panel,
  ReactFlow,
  ReactFlowProvider,
  useReactFlow,
  type Edge,
  type NodeChange,
  type NodeTypes,
} from '@xyflow/react';
import { CircleAlert, Coins, Cpu, X } from 'lucide-react';

import '../canvas.css';
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Empty } from '../Problem.js';
import { formatDateTime, formatDuration, formatRetention, periodCutoff, retentionCutoff, type Period } from '../boardModel.js';
import {
  ROLE_FAMILY_KEY,
  agentLabel,
  costLabel,
  effectiveCollapsed,
  explicitlyExpanded,
  elapsedSeconds,
  filterGraphByPeriod,
  filterGraphByRetention,
  focusSet,
  heatTokens,
  heatTone,
  layoutGraph,
  nodeDescription,
  nodeTokensLabel,
  outlineTree,
  revealPlan,
  roleFamily,
  sessionIdOf,
  sessionOf,
  sessionStates,
  statusTone,
  formatTokens,
  displayedCost,
  traceProblems,
  type CollapseChoices,
  type CollapseLevel,
} from '../canvasModel.js';
import { CanvasGroup, type CanvasFlowGroup } from './CanvasGroup.js';
import { CanvasClock, CanvasNode, STATUS_ICON, STATUS_TEXT_CLASS, WorktreeChip, type CanvasFlowNode } from './CanvasNode.js';
import { CanvasOutlinePanel } from './CanvasOutlinePanel.js';
import { CanvasToolbar } from './CanvasToolbar.js';
import { ModelCostTable } from './ModelCostTable.js';
import { PrBadge } from './PrBadge.js';
import { useT } from '../i18n/LanguageProvider.js';
import { useWorkspaceOptional } from '../navigation/WorkspaceProvider.js';
import type { MessageKey } from '../../shared/i18n/index.js';
import {
  clearedMarks,
  normalizeOutline,
  withClearedSessions,
  withoutClearedSessions,
  type ClearedMarks,
  type ClearedSessions,
  type OutlinePatch,
  type OutlineView,
} from '../../shared/navigationState.js';
import type { BoardProject, BoardSession, GraphFindingDetail, GraphFindingDisposition, GraphNode, TaskGraph, TaskGraphResult } from '../../shared/api.js';

const NODE_TYPES: NodeTypes = { canvasNode: CanvasNode, canvasGroup: CanvasGroup };

type FlowNode = CanvasFlowNode | CanvasFlowGroup;

/** Where a board card is, for "Show on board". */
export interface BoardCardRef {
  readonly sessionId: string;
  readonly taskKey: string;
}

/** Epoch seconds, re-sampled every `intervalSeconds` while `enabled`. */
function useClock(clock: () => number, intervalSeconds: number, enabled: boolean): number {
  const sample = () => Math.floor(clock() / 1000);
  const [now, setNow] = useState(sample);
  useEffect(() => {
    if (!enabled) return;
    setNow(Math.floor(clock() / 1000));
    const timer = setInterval(() => setNow(Math.floor(clock() / 1000)), intervalSeconds * 1000);
    return () => clearInterval(timer);
  }, [clock, intervalSeconds, enabled]);
  return now;
}

/**
 * The canvas next to a project's kanban: who spawned what, read-only. Data comes from the CLI's
 * `tasks graph`; layout and every derived figure come from `canvasModel`.
 */
export function Canvas({
  project,
  graphResult: result,
  period,
  retentionHours,
  active,
  clock = Date.now,
  onShowOnBoard,
}: {
  project: BoardProject;
  /** The project's live graph, read by the parent; null while it loads. */
  graphResult: TaskGraphResult | null;
  period: Period;
  /** Hours after which ended sessions and finished turns are hidden (the board's retention). */
  retentionHours: number;
  active: boolean;
  clock?: () => number;
  onShowOnBoard?: (card: BoardCardRef) => void;
}) {
  const t = useT();
  if (result === null) return <Empty>{t('board.canvas.loading')}</Empty>;
  if (!result.ok) return <GraphProblem result={result} />;
  return (
    <ReactFlowProvider>
      <CanvasBoard
        graph={result.graph}
        projectId={project.project_id}
        sessions={project.sessions}
        period={period}
        retentionHours={retentionHours}
        active={active}
        clock={clock}
        onShowOnBoard={onShowOnBoard}
      />
    </ReactFlowProvider>
  );
}

function GraphProblem({ result }: { result: Extract<TaskGraphResult, { ok: false }> }) {
  const t = useT();
  if (result.reason === 'unsupported') {
    return (
      <Alert>
        <CircleAlert />
        <AlertTitle>{t('board.canvas.unsupportedTitle')}</AlertTitle>
        <AlertDescription>
          {t('board.canvas.unsupportedBefore')} <code className="font-mono">devteam update</code>
          {t('board.canvas.unsupportedAfter')}
        </AlertDescription>
      </Alert>
    );
  }
  return (
    <Alert variant="destructive">
      <CircleAlert />
      <AlertTitle>{result.reason === 'unavailable' ? t('board.canvas.unavailable') : t('board.canvas.loadFailed')}</AlertTitle>
      <AlertDescription>{result.detail ?? t('board.canvas.graphUnreadable')}</AlertDescription>
    </Alert>
  );
}

function CanvasBoard({
  graph: fullGraph,
  projectId,
  sessions,
  period,
  retentionHours,
  active,
  clock,
  onShowOnBoard,
}: {
  graph: TaskGraph;
  projectId: string;
  /** The board's sessions, which date activity the graph does not. */
  sessions: readonly BoardSession[];
  period: Period;
  retentionHours: number;
  active: boolean;
  clock: () => number;
  onShowOnBoard: ((card: BoardCardRef) => void) | undefined;
}) {
  const t = useT();
  const flow = useReactFlow();
  const coarseNow = Math.max(useClock(clock, 60, active), fullGraph.as_of);
  const cutoff = periodCutoff(period, coarseNow);
  const inPeriod = useMemo(() => filterGraphByPeriod(fullGraph, cutoff), [fullGraph, cutoff]);
  const [hideOldOn, setHideOldOn] = useState(true);
  const [marks, clearSessions, restoreSessions] = useClearedSessions(projectId);
  const states = useMemo(() => sessionStates(inPeriod, sessions), [inPeriod, sessions]);
  // Joined into strings so a board update that changes neither list does not lay the graph out again.
  const markOf = (sessionId: string) => (marks !== undefined && Object.hasOwn(marks, sessionId) ? marks[sessionId] : undefined);
  const clearedKey = states
    .filter((each) => each.clearable && each.activity <= (markOf(each.sessionId) ?? -1))
    .map((each) => each.groupId)
    .join('\n');
  const resumedKey = states
    .filter((each) => each.activity > (markOf(each.sessionId) ?? Infinity))
    .map((each) => each.sessionId)
    .join('\n');
  useEffect(() => {
    if (resumedKey !== '') restoreSessions(resumedKey.split('\n'));
  }, [resumedKey, restoreSessions]);
  const cleared = useMemo(() => new Set(clearedKey === '' ? [] : clearedKey.split('\n')), [clearedKey]);
  const retention = useMemo(
    () => (hideOldOn ? filterGraphByRetention(inPeriod, retentionCutoff(retentionHours, coarseNow), cleared) : null),
    [hideOldOn, inPeriod, retentionHours, coarseNow, cleared],
  );
  const graph = retention?.graph ?? inPeriod;
  const hiddenOld = retention === null ? 0 : retention.hiddenSessions + retention.hiddenTurns;
  const anyRunning = useMemo(() => graph.nodes.some((each) => each.status === 'running'), [graph]);
  const tick = Math.max(useClock(clock, 1, active && anyRunning), fullGraph.as_of);
  const drawn = useMemo(() => new Set(graph.groups.map((each) => each.id)), [graph]);
  const clearable = states.filter((each) => each.clearable && drawn.has(each.groupId));
  const canClear = clearable.length > 0;
  // Read at click time, so the memoized outline gets one callback across live updates.
  const clearing = useRef<{ marks: ClearedMarks; all: boolean }>({ marks: {}, all: false });
  clearing.current = {
    marks: Object.fromEntries(clearable.map((each) => [each.sessionId, each.activity])),
    all: clearable.length === graph.groups.filter((each) => each.kind === 'session').length,
  };
  // Clearing the last sessions takes the button away with the canvas; focus moves to the way back.
  const focusWayBack = useRef(false);
  const clear = useCallback(() => {
    focusWayBack.current = clearing.current.all;
    clearSessions(clearing.current.marks);
    setHideOldOn(true);
  }, [clearSessions]);

  const [level, setLevel] = useState<CollapseLevel>('all');
  const [choices, setChoices] = useState<CollapseChoices>(() => new Map());
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [focusOn, setFocusOn] = useState(false);
  const [heatOn, setHeatOn] = useState(false);
  const [savedOutline, changeSavedOutline] = useOutlineView();

  const collapsed = useMemo(() => effectiveCollapsed(graph, choices), [graph, choices]);
  const expanded = useMemo(() => explicitlyExpanded(choices), [choices]);
  const layout = useMemo(() => layoutGraph(graph, { level, collapsed, expanded }), [graph, level, collapsed, expanded]);
  const { view } = layout;
  const traceProblem = useMemo(() => traceProblems(graph.notices), [graph.notices]);
  const selectedNode = selectedId === null ? undefined : view.index.nodes.get(selectedId);
  const focus = useMemo(
    () => (focusOn && selectedNode !== undefined ? focusSet(graph, selectedNode.id, view.index) : null),
    [focusOn, selectedNode, graph, view.index],
  );
  const maxHeat = useMemo(() => {
    let max = 0;
    for (const id of view.visible) {
      const node = view.index.nodes.get(id);
      if (node !== undefined && node.kind !== 'main' && node.usage_complete) max = Math.max(max, node.subtree_tokens);
    }
    return max;
  }, [view]);

  // A toggle records the opposite of what is on screen, so it also opens what the level folded.
  const toggle = useCallback((id: string, shownCollapsed: boolean) => {
    setChoices((was) => new Map(was).set(id, !shownCollapsed));
  }, []);

  // A selection whose node left the graph (period, live update) closes its panel and its focus.
  useEffect(() => {
    if (selectedId !== null && !view.index.nodes.has(selectedId)) {
      setSelectedId(null);
      setFocusOn(false);
    }
  }, [selectedId, view.index]);

  const flowNodes = useMemo<FlowNode[]>(() => {
    const groupById = new Map(graph.groups.map((each) => [each.id, each]));
    const sessionById = new Map(view.sessions.map((each) => [each.group.id, each]));
    const turnHidden = new Map(view.sessions.flatMap((each) => each.turns.map((turn) => [turn.group.id, turn.hidden] as const)));
    return layout.boxes.map((box): FlowNode => {
      const base = {
        id: box.id,
        position: { x: box.x, y: box.y },
        width: box.width,
        height: box.height,
        ...(box.parent !== null ? { parentId: box.parent } : {}),
      };
      if (box.kind !== 'node') {
        const group = groupById.get(box.id)!;
        const sessionGroupId = box.kind === 'session' ? box.id : (group.parent ?? box.id);
        const hidden = box.kind === 'session' ? (sessionById.get(box.id)?.hidden ?? 0) : (turnHidden.get(box.id) ?? 0);
        return {
          ...base,
          type: 'canvasGroup',
          draggable: false,
          selectable: false,
          focusable: false,
          zIndex: box.kind === 'session' ? 0 : 1,
          ariaLabel: `${box.kind === 'session' ? 'Session' : 'Turn'} ${group.label}`,
          data: {
            group,
            projectId,
            // The CLI's own field; the id grammar only for an older CLI that predates it.
            sessionId: group.session_id ?? sessionIdOf(sessionGroupId),
            collapsed: box.collapsed,
            hidden,
            traceProblem: box.kind === 'session' ? (traceProblem.get(group.session_id ?? sessionIdOf(box.id)) ?? null) : null,
            dimmed: focus !== null,
            onToggle: toggle,
          },
        };
      }
      const node = view.index.nodes.get(box.id)!;
      const sessionGroup = sessionOf(view.index, node.id) ?? '';
      const status = statusTone(node.status, t);
      return {
        ...base,
        type: 'canvasNode',
        selected: node.id === selectedId,
        ariaLabel:
          node.description !== null
            ? t('board.canvas.nodeAriaDescription', { agent: agentLabel(node, t), status: status.label, description: node.description })
            : t('board.canvas.nodeAria', { agent: agentLabel(node, t), status: status.label }),
        data: {
          node,
          projectId,
          sessionId: node.session_id ?? sessionIdOf(sessionGroup),
          heat: heatOn && node.kind !== 'main' ? heatTone(heatTokens(node), maxHeat) : null,
          dimmed: focus !== null && !focus.has(node.id),
          hiddenBelow: view.hiddenBelow.get(node.id) ?? 0,
          collapsible: node.kind !== 'main' && (view.index.children.get(node.id)?.length ?? 0) > 0,
          // Folded by hand, or by the level: one of its own spawns is hidden (a deeper fold elsewhere
          // in its subtree does not make this node read as collapsed).
          collapsed:
            collapsed.has(node.id) || (view.index.children.get(node.id) ?? []).some((child) => !view.visible.has(child)),
          spawned: view.index.children.get(node.id)?.length ?? 0,
          onToggle: toggle,
        },
      };
    });
  }, [layout, view, graph.groups, projectId, traceProblem, focus, toggle, selectedId, heatOn, maxHeat, collapsed, t]);

  const flowEdges = useMemo<Edge[]>(
    () =>
      view.edges.map((edge) => {
        const target = view.index.nodes.get(edge.to);
        const dimmed = focus !== null && !(focus.has(edge.from) && focus.has(edge.to));
        const classes = [target?.background === true ? 'canvas-edge-background' : '', dimmed ? 'canvas-edge-dimmed' : ''].filter(Boolean);
        return {
          id: edge.id,
          source: edge.from,
          target: edge.to,
          type: 'smoothstep',
          focusable: false,
          selectable: false,
          ...(classes.length > 0 ? { className: classes.join(' ') } : {}),
        };
      }),
    [view, focus],
  );

  // The layout is locked (S10): React Flow only reports selection, never a move.
  const onNodesChange = useCallback((changes: NodeChange<FlowNode>[]) => {
    for (const change of changes) {
      if (change.type === 'select' && change.selected) setSelectedId(change.id);
    }
  }, []);

  const fitted = useRef(false);
  useEffect(() => {
    if (fitted.current || flowNodes.length === 0 || !active) return;
    fitted.current = true;
    const frame = requestAnimationFrame(() => void flow.fitView({ padding: 0.1 }));
    return () => cancelAnimationFrame(frame);
  }, [flowNodes.length, active, flow]);

  // Revealing from the outline opens whatever hides the target (its frames, its collapsed
  // ancestors, a level too coarse), selects it, and fits the view once it is drawn.
  const [pendingFit, setPendingFit] = useState<string | null>(null);
  const revealInCanvas = (id: string) => {
    const plan = revealPlan(view.index, id, level);
    if (plan === null) return;
    if (plan.level !== level) setLevel(plan.level);
    if (plan.expand.some((each) => collapsed.has(each))) {
      setChoices((was) => {
        const next = new Map(was);
        for (const each of plan.expand) next.set(each, false);
        return next;
      });
    }
    if (view.index.nodes.has(id)) setSelectedId(id);
    setPendingFit(id);
  };
  useEffect(() => {
    if (pendingFit === null || !flowNodes.some((each) => each.id === pendingFit)) return;
    const id = pendingFit;
    setPendingFit(null);
    const frame = requestAnimationFrame(() => void flow.fitView({ nodes: [{ id }], padding: 0.6, duration: 200, maxZoom: 1.2 }));
    return () => cancelAnimationFrame(frame);
  }, [pendingFit, flowNodes, flow]);
  const outlineItems = useMemo(() => outlineTree(graph, view.index, t), [graph, view.index, t]);

  const fullScreen = useFullScreen(active, () => {
    // A hidden canvas has no size to fit; it keeps the view it had.
    if (active) void flow.fitView({ padding: 0.1, duration: 200 });
  });
  // Nothing left to show takes the canvas, and its full screen, away: it comes back windowed.
  const empty = graph.groups.length === 0;
  const leaveFullScreen = fullScreen.leave;
  useEffect(() => {
    if (empty) leaveFullScreen();
  }, [empty, leaveFullScreen]);
  const [outlinePanel, changeOutlinePanel] = useOutlineOnScreen(savedOutline, changeSavedOutline, fullScreen);

  if (empty) {
    // Everything the period keeps is old or cleared: say so, and offer the way back.
    if (hiddenOld > 0) {
      return (
        <div className="space-y-3">
          <Empty>{t(marks === undefined ? 'board.canvas.allOld' : 'board.canvas.allHidden', { age: formatRetention(retentionHours, t) })}</Empty>
          <div className="flex justify-center">
            <Button
              ref={(button) => {
                if (button === null || !focusWayBack.current) return;
                focusWayBack.current = false;
                button.focus();
              }}
              variant="outline"
              size="sm"
              onClick={() => setHideOldOn(false)}
            >
              {t(marks === undefined ? 'board.canvas.showFinished' : 'board.canvas.showHidden')}
            </Button>
          </div>
        </div>
      );
    }
    return <Empty>{t('board.canvas.noActivity')}</Empty>;
  }

  return (
    <div className="flex min-h-0 flex-1 flex-col gap-3">
      <CanvasNotices graph={fullGraph} />

      <div
        ref={fullScreen.ref}
        data-full-screen={fullScreen.on ? 'overlay' : 'off'}
        {...(fullScreen.on ? { role: 'dialog', 'aria-modal': true, 'aria-label': t('board.canvas.fullScreenDialog') } : {})}
        className={`flex min-h-0 gap-3 ${fullScreen.on ? 'fixed inset-0 z-50 bg-background p-3' : 'min-h-[28rem] flex-1'}`}
      >
          <div className="min-w-0 flex-1 overflow-hidden rounded-lg border" aria-label={t('board.canvas.region')} role="region">
            <CanvasClock.Provider value={tick}>
              <ReactFlow<FlowNode, Edge>
                className="devteam-canvas"
                nodes={flowNodes}
                nodesDraggable={false}
                edges={flowEdges}
                nodeTypes={NODE_TYPES}
                onNodesChange={onNodesChange}
                onPaneClick={() => {
                  setSelectedId(null);
                  setFocusOn(false);
                }}
                nodesConnectable={false}
                edgesFocusable={false}
                elementsSelectable
                multiSelectionKeyCode={null}
                selectionKeyCode={null}
                deleteKeyCode={null}
                onlyRenderVisibleElements
                minZoom={0.1}
                maxZoom={2}
                proOptions={{ hideAttribution: true }}
              >
                <Background gap={24} />
                <Panel position="top-left">
                  <CanvasToolbar
                    level={level}
                    onLevel={setLevel}
                    onFitView={() => void flow.fitView({ padding: 0.1, duration: 200 })}
                    onZoomIn={() => void flow.zoomIn({ duration: 150 })}
                    onZoomOut={() => void flow.zoomOut({ duration: 150 })}
                    focusOn={focusOn}
                    focusDisabled={selectedNode === undefined && !focusOn}
                    onFocus={() => setFocusOn((was) => !was)}
                    heatOn={heatOn}
                    onHeat={() => setHeatOn((was) => !was)}
                    hideOldOn={hideOldOn}
                    onHideOld={() => setHideOldOn((was) => !was)}
                    retentionLabel={formatRetention(retentionHours, t)}
                    hiddenCount={hiddenOld}
                    fullScreen={fullScreen.on}
                    onFullScreen={fullScreen.toggle}
                  />
                </Panel>
                <MiniMap
                  pannable
                  zoomable
                  ariaLabel={t('board.canvas.miniMap')}
                  nodeColor={(node) => (node.type === 'canvasGroup' ? 'var(--muted)' : 'var(--muted-foreground)')}
                />
              </ReactFlow>
            </CanvasClock.Provider>
          </div>
          <CanvasOutlinePanel
            items={outlineItems}
            selectedId={selectedId}
            onSelect={revealInCanvas}
            view={outlinePanel}
            onViewChange={changeOutlinePanel}
            detailsOpen={selectedNode !== undefined}
            canClear={canClear}
            onClear={clear}
          />
          {selectedNode !== undefined ? (
            <NodeDetail
              node={selectedNode}
              projectId={projectId}
              sessionId={selectedNode.session_id ?? sessionIdOf(sessionOf(view.index, selectedNode.id) ?? '')}
              now={selectedNode.status === 'running' ? tick : coarseNow}
              onClose={() => {
                setSelectedId(null);
                setFocusOn(false);
              }}
              onShowOnBoard={onShowOnBoard}
            />
          ) : null}
      </div>
    </div>
  );
}

/** The outline's saved state; kept here when the canvas renders outside the workspace. */
function useOutlineView(): [OutlineView, (patch: OutlinePatch) => void] {
  const workspace = useWorkspaceOptional();
  const [local, setLocal] = useState<OutlineView>({});
  const changeLocal = useCallback((patch: OutlinePatch) => setLocal((was) => normalizeOutline({ ...was, ...patch }) ?? {}), []);
  return workspace === null ? [local, changeLocal] : [workspace.state.outline ?? {}, workspace.setOutline];
}

/** The project's cleared sessions; kept here when the canvas renders outside the workspace. */
function useClearedSessions(projectId: string): [ClearedMarks | undefined, (marks: ClearedMarks) => void, (sessionIds: readonly string[]) => void] {
  const workspace = useWorkspaceOptional();
  const [local, setLocal] = useState<ClearedSessions>();
  const save = workspace?.clearSessions;
  const drop = workspace?.restoreSessions;
  const clear = useCallback(
    (marks: ClearedMarks) => {
      if (save !== undefined) save(projectId, marks);
      else setLocal((was) => withClearedSessions(was, projectId, marks));
    },
    [save, projectId],
  );
  const restore = useCallback(
    (sessionIds: readonly string[]) => {
      if (drop !== undefined) drop(projectId, sessionIds);
      else setLocal((was) => withoutClearedSessions(was, projectId, sessionIds));
    },
    [drop, projectId],
  );
  return [clearedMarks(workspace === null ? local : workspace.state.clearedSessions, projectId), clear, restore];
}

/** In full screen the collapsed state belongs to the visit and is never saved; the width still is. */
function useOutlineOnScreen(
  saved: OutlineView,
  changeSaved: (patch: OutlinePatch) => void,
  { on, outlineOpen, setOutlineOpen }: { on: boolean; outlineOpen: boolean; setOutlineOpen: (open: boolean) => void },
): [OutlineView, (patch: OutlinePatch) => void] {
  const changeInFullScreen = useCallback(
    ({ collapsed, width }: OutlinePatch) => {
      if (collapsed !== undefined) setOutlineOpen(!collapsed);
      if (width !== undefined) changeSaved({ width });
    },
    [changeSaved, setOutlineOpen],
  );
  if (!on) return [saved, changeSaved];
  return [normalizeOutline({ width: saved.width, collapsed: !outlineOpen }) ?? {}, changeInFullScreen];
}

/**
 * Full screen for the canvas and its side panels: an overlay over the whole app window, which
 * Esc or the toolbar button leaves. Not the Fullscreen API — the session refuses every
 * permission (main/security.ts), `fullscreen` included, so a request there changes nothing.
 * `onChange` runs after each switch, so the view can fit the new size.
 */
function useFullScreen(shown: boolean, onChange: () => void) {
  const [on, setOn] = useState(false);
  // A canvas taken off screen (another view, section or tab) cannot keep the app inert. Settled
  // during render so `inert` is gone before the new screen's effects move focus.
  if (on && !shown) setOn(false);
  const [element, setElement] = useState<HTMLDivElement | null>(null);
  const [outlineOpen, setOutlineOpen] = useState(false);
  const onChangeRef = useRef(onChange);
  useEffect(() => {
    onChangeRef.current = onChange;
  });

  useEffect(() => {
    if (!on) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && !event.defaultPrevented) setOn(false);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [on]);

  const first = useRef(true);
  useEffect(() => {
    if (first.current) {
      first.current = false;
      return;
    }
    const frame = requestAnimationFrame(() => onChangeRef.current());
    return () => cancelAnimationFrame(frame);
  }, [on]);

  // Modal while on: what the overlay covers leaves the tab order and the accessibility tree.
  // Siblings along the path to <body> go inert; a portal mounted later (a tooltip, the Show
  // menu) is a new child of <body> and stays live, and so do the toasts, which draw above it.
  useEffect(() => {
    if (!on || element === null) return;
    const covered: Element[] = [];
    for (let node: Element = element; node.parentElement !== null; node = node.parentElement) {
      for (const sibling of Array.from(node.parentElement.children)) {
        if (sibling === node || sibling.hasAttribute('inert') || isToaster(sibling)) continue;
        covered.push(sibling);
      }
    }
    for (const each of covered) each.setAttribute('inert', '');
    return () => {
      for (const each of covered) each.removeAttribute('inert');
    };
  }, [on, element]);

  // Every entry starts with the outline collapsed, in the same render so the fit measures it.
  const toggle = useCallback(() => {
    setOn((was) => !was);
    setOutlineOpen(false);
  }, []);
  const leave = useCallback(() => setOn(false), []);
  return { ref: setElement, on, toggle, leave, outlineOpen, setOutlineOpen };
}

/** Sonner's toast region: rendered in place, not portalled, and kept usable over the overlay. */
function isToaster(element: Element): boolean {
  return element.hasAttribute('data-sonner-toaster') || element.querySelector(':scope > [data-sonner-toaster]') !== null;
}

function CanvasNotices({ graph }: { graph: TaskGraph }) {
  const t = useT();
  const lines: string[] = [];
  if (graph.truncated) lines.push(t('board.canvas.truncated'));
  if (lines.length === 0) return null;
  return (
    <div role="status">
      <ul className="space-y-0.5 text-xs text-muted-foreground">
        {lines.map((line) => (
          <li key={line}>{line}</li>
        ))}
      </ul>
    </div>
  );
}

function DetailRow({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="grid grid-cols-[6.5rem_1fr] gap-2">
      <dt className="text-muted-foreground">{label}</dt>
      <dd className="min-w-0 break-words [overflow-wrap:anywhere]">{children}</dd>
    </div>
  );
}

/** Everything about the selected node, with the link back to its board card when it has one. */
function NodeDetail({
  node,
  projectId,
  sessionId,
  now,
  onClose,
  onShowOnBoard,
}: {
  node: GraphNode;
  projectId: string;
  sessionId: string;
  now: number;
  onClose: () => void;
  onShowOnBoard: ((card: BoardCardRef) => void) | undefined;
}) {
  const t = useT();
  const headingId = useId();
  const agentId = useId();
  const status = statusTone(node.status, t);
  const StatusIcon = STATUS_ICON[status.tone];
  const elapsed = elapsedSeconds(node, now);
  const agent = agentLabel(node, t);
  const description = node.kind === 'main' ? null : nodeDescription(node);
  return (
    <aside
      aria-labelledby={description !== null ? agentId : headingId}
      {...(description !== null ? { 'aria-describedby': headingId } : {})}
      className="w-80 shrink-0 space-y-3 overflow-auto rounded-lg border bg-card p-4 text-sm"
      onKeyDown={(event) => {
        if (event.key === 'Escape') {
          event.stopPropagation();
          onClose();
        }
      }}
    >
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0 space-y-1">
          {description !== null ? (
            <p id={agentId} className="truncate text-xs font-medium text-muted-foreground" title={agent}>
              {agent}
            </p>
          ) : null}
          <p className={`flex items-center gap-1.5 text-xs font-medium ${STATUS_TEXT_CLASS[status.tone]}`}>
            <StatusIcon className={`size-3.5 ${status.tone === 'running' ? 'animate-spin' : ''}`} aria-hidden="true" />
            {status.label}
          </p>
        </div>
        <Button variant="ghost" size="sm" aria-label={t('board.detail.close')} onClick={onClose}>
          <X aria-hidden="true" />
        </Button>
      </div>
      <h4 id={headingId} className="text-base leading-snug font-semibold break-words [overflow-wrap:anywhere]">
        {description ?? agent}
      </h4>
      <dl className="space-y-1.5 text-xs">
        {node.model !== null ? (
          <DetailRow label={t('board.detail.model')}>
            <Badge variant="outline" className="max-w-full border-info font-mono text-foreground">
              <Cpu aria-hidden="true" />
              <span className="truncate">{node.model}</span>
            </Badge>
          </DetailRow>
        ) : null}
        <DetailRow label={t('board.detail.tokens')}>
          <Badge variant="secondary" className="tabular-nums">
            <Coins aria-hidden="true" />
            {nodeTokensLabel(node, t)}
          </Badge>
        </DetailRow>
        <DetailRow label={t('board.detail.estimate')}>{costLabel(displayedCost(node), t)}</DetailRow>
        {elapsed !== null ? <DetailRow label={status.tone === 'running' ? t('board.detail.runningFor') : t('board.detail.took')}>{formatDuration(elapsed)}</DetailRow> : null}
        {node.started_at !== null ? <DetailRow label={t('board.detail.started')}>{formatDateTime(node.started_at)}</DetailRow> : null}
        {node.ended_at !== null ? <DetailRow label={t('board.detail.finished')}>{formatDateTime(node.ended_at)}</DetailRow> : null}
        <DetailRow label={t('board.detail.role')}>{t(ROLE_FAMILY_KEY[roleFamily(node.agent, node.kind)])}</DetailRow>
        {node.background ? <DetailRow label={t('board.detail.mode')}>{t('board.detail.background')}</DetailRow> : null}
        {node.kind !== 'main' ? <>
          <DetailRow label={t('board.detail.withSubAgents')}>{node.usage_complete ? formatTokens(node.subtree_tokens, t) : t('board.na')}</DetailRow>
          <DetailRow label={t('board.detail.withSubAgentsEstimate')}>{costLabel(node.subtree_cost ?? node.cost, t)}</DetailRow>
        </> : null}
        {node.findings !== null ? <DetailRow label={t('board.detail.findings')}>{node.findings}</DetailRow> : null}
        {node.worktree !== null ? (
          <DetailRow label={t('board.detail.worktree')}>
            <span className="inline-flex items-center gap-1 font-mono">
              <WorktreeChip path={node.worktree.path} branch={node.worktree.branch} />
              {node.worktree.branch ?? node.worktree.path}
            </span>
          </DetailRow>
        ) : null}
        {node.pr !== null && node.task_key !== null ? (
          <DetailRow label={t('board.detail.pullRequest')}>
            <PrBadge
              pr={node.pr}
              request={{ project_id: projectId, session_id: node.record_id ?? sessionId, task_key: node.task_key, link: { type: 'pr', index: 0, expect: String(node.pr.number) } }}
            />
          </DetailRow>
        ) : null}
      </dl>
      {node.model_costs !== undefined && node.model_costs.length > 0 ? (
        <div className="space-y-1">
          <h5 className="text-xs font-medium text-muted-foreground">{t('board.detail.models')}</h5>
          <ModelCostTable entries={node.model_costs} />
        </div>
      ) : null}
      {node.finding_details.length > 0 || (node.findings !== null && node.findings > 0) ? <FindingSummary findings={node.finding_details} total={node.findings ?? 0} /> : null}
      {node.last_output !== null && node.last_output !== '' ? (
        <div className="space-y-1">
          <h5 className="text-xs font-medium text-muted-foreground">{t('board.detail.lastOutput')}</h5>
          <p className="rounded-md bg-muted/50 p-2 font-mono text-xs break-words [overflow-wrap:anywhere]">{node.last_output}</p>
        </div>
      ) : null}
      {node.todos.length > 0 ? (
        <div className="space-y-1">
          <h5 className="text-xs font-medium text-muted-foreground">{t('board.detail.todos')}</h5>
          <ul className="space-y-0.5 text-xs">
            {node.todos.map((todo) => (
              <li key={todo.key} className="flex gap-2">
                <span className="shrink-0 text-muted-foreground">{todo.status.replace(/_/g, ' ')}</span>
                <span className="min-w-0 break-words">{todo.content}</span>
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      {node.task_key !== null && onShowOnBoard !== undefined ? (
        <Button variant="outline" size="sm" onClick={() => onShowOnBoard({ sessionId: node.record_id ?? sessionId, taskKey: node.task_key! })}>
          {t('board.detail.showOnBoard')}
        </Button>
      ) : null}
    </aside>
  );
}

const FINDING_DISPOSITIONS: readonly { readonly value: GraphFindingDisposition; readonly label: MessageKey }[] = [
  { value: 'open', label: 'board.finding.open' },
  { value: 'resolved', label: 'board.finding.resolved' },
  { value: 'deferred', label: 'board.finding.deferred' },
  { value: 'not_done', label: 'board.finding.not_done' },
  { value: 'unknown', label: 'board.finding.unknown' },
];

function FindingSummary({ findings, total }: { findings: readonly GraphFindingDetail[]; total: number }) {
  const t = useT();
  if (findings.length === 0) {
    return (
      <section aria-label={t('board.finding.details')} className="space-y-1 rounded-md border border-dashed p-2 text-xs text-muted-foreground">
        <h5 className="font-medium text-foreground">{t('board.finding.unknown')}</h5>
        <p>{t('board.finding.unavailable')}</p>
      </section>
    );
  }
  return (
    <section aria-label={t('board.finding.details')} className="space-y-2">
      <h5 className="text-xs font-medium text-muted-foreground">{t('board.finding.details')}</h5>
      {FINDING_DISPOSITIONS.map(({ value, label }) => {
        const grouped = findings.filter((finding) => finding.disposition === value);
        if (grouped.length === 0) return null;
        return (
          <div key={value} className="space-y-1">
            <p className="text-xs font-medium">{t(label)}</p>
            <ul className="space-y-1 text-xs">
              {grouped.map((finding) => (
                <li key={finding.id} className={`rounded-md border p-2 ${finding.severity === 'BLOCKING' ? 'border-destructive bg-destructive/10' : 'border-border'}`}>
                  <span className={finding.severity === 'BLOCKING' ? 'font-semibold text-destructive' : 'font-medium'}>{finding.severity}</span>
                  <span>{`: ${finding.title}`}</span>
                  {finding.location !== null ? <span className="text-muted-foreground"> · {finding.location}</span> : null}
                </li>
              ))}
            </ul>
          </div>
        );
      })}
      {findings.length < total ? <p className="text-xs text-muted-foreground">{t('board.finding.someUnavailable')}</p> : null}
    </section>
  );
}
