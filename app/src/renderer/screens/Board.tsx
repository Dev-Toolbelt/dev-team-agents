import { Suspense, memo, useCallback, useEffect, useId, useLayoutEffect, useMemo, useRef, useState, type FormEvent, type ReactNode } from 'react';
import {
  Activity,
  CircleAlert,
  CircleDollarSign,
  Clock,
  Coins,
  Loader2,
  Moon,
  Pause,
  RefreshCw,
  Settings2,
  CalendarPlus,
  Columns3,
  Network,
} from 'lucide-react';
import { toast } from 'sonner';

import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import { Checkbox } from '@/components/ui/checkbox';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover';
import { Hint } from '@/components/ui/tooltip';
import { ErrorBoundary, lazyScreen } from '../ErrorBoundary.js';
import { useT } from '../i18n/LanguageProvider.js';
import type { MessageKey, Translate } from '../../shared/i18n/index.js';
import { Empty, LoadingScreen } from '../Problem.js';
import { PrBadge } from './PrBadge.js';
import {
  AbandonedBadge,
  AbandonedIconBadge,
  AgentBadge,
  DirectBadge,
  FailedBadge,
  FindingsBadge,
  InterruptedBadge,
  IssueBadge,
  ReviewBadge,
  StaleBadge,
  WorktreeMark,
} from './TaskBadges.js';
import { TaskDetailDialog } from './TaskDetailDialog.js';
import { useOnDeactivate } from '../useOnDeactivate.js';
import { PageLayout, type PageCrumb } from '../PageLayout.js';
import { useDragScroll } from '../useDragScroll.js';
import { NO_TABS, closeTab, moveTab, openTab, pruneTabs, type BoardTabs as TabsState } from '../boardTabs.js';
import { BoardTabs, panelId, tabId } from './BoardTabs.js';
import type { BoardCardRef } from './Canvas.js';
import { useTaskGraph } from '../useTaskGraph.js';
import { costLabel, nodeTokensLabel } from '../canvasModel.js';
import {
  PERIODS,
  basename,
  boardProjectName,
  disambiguatedNames,
  sortProjectViews,
  buildKanban,
  buildNodeLookup,
  cardKey,
  countUnshown,
  formatDateTime,
  formatDuration,
  formatDurationMinutes,
  isRunning,
  percentLabels,
  splitAgentTask,
  taskTitle,
  sessionsInPeriod,
  formatRetention,
  hiddenNote,
  isRetiredSession,
  retentionCutoff,
  timeInColumn,
  countFindings,
  viewProject,
  type KanbanFilters,
  type KanbanItem,
  type KanbanView,
  type Period,
  type ProjectView,
} from '../boardModel.js';
import { ProviderIcon, providerLabel } from '../providers/ProviderIcon.js';
import {
  BOARD_SETTING_BOUNDS,
  type BoardCounts,
  type BoardFeed,
  type BoardProject,
  type BoardSession,
  type BoardSessionStatus,
  type GraphNode,
  type BoardSettings,
  type BoardTurn,
} from '../../shared/api.js';

// Split into its own chunk with React Flow: the canvas mounts only after its first open.
const Canvas = lazyScreen(() => import('./Canvas.js').then((module) => module.Canvas));

const EMPTY_FEED: BoardFeed = { status: 'starting', detail: null, projects: [] };
const DEFAULT_SETTINGS: BoardSettings = {
  staleAfterMinutes: BOARD_SETTING_BOUNDS.staleAfterMinutes.fallback,
  doneRetentionHours: BOARD_SETTING_BOUNDS.doneRetentionHours.fallback,
  directTodoTtlHours: BOARD_SETTING_BOUNDS.directTodoTtlHours.fallback,
};

const SELECT_CLASS =
  'h-9 rounded-md border border-input bg-transparent px-3 text-sm shadow-xs outline-none focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50 dark:bg-input/30';

const STATUS_ICON: Readonly<Record<BoardSessionStatus, typeof Activity>> = {
  active: Activity,
  idle: Pause,
  ended: Moon,
};

const STATUS_WORD: Readonly<Record<BoardSessionStatus, MessageKey>> = {
  active: 'board.session.active',
  idle: 'board.session.idle',
  ended: 'board.session.ended',
};

/** What went wrong, kept as a key and the CLI's detail so the sentence follows the language. */
interface BoardProblem {
  readonly key: 'board.problem.load' | 'board.problem.refresh';
  readonly detail: string;
}

/**
 * Epoch seconds, floored to `bucketSeconds`, re-sampled on that interval so "time in column"
 * keeps moving without a new snapshot. While `enabled` is false (the Board tab is mounted
 * but hidden) no timer runs, and the value is re-sampled the moment it turns true again.
 */
function useNow(clock: () => number, bucketSeconds: number, enabled: boolean, intervalSeconds = bucketSeconds): number {
  const sample = () => Math.floor(clock() / 1000 / bucketSeconds) * bucketSeconds;
  const [now, setNow] = useState(sample);
  useEffect(() => {
    if (!enabled) return;
    setNow(sample());
    const timer = setInterval(() => setNow(sample()), intervalSeconds * 1000);
    return () => clearInterval(timer);
  }, [clock, bucketSeconds, intervalSeconds, enabled]);
  return now;
}

/**
 * The task board (ADR-0018): every project whose agent sessions created a todo list, and,
 * one click in, that project's kanban. Read-only — nothing here edits, moves or deletes a
 * task. The data is the main process's snapshot of `devteam tasks watch`; this screen only
 * narrows it (period, session, retention) and formats it.
 */
export function Board({
  active = true,
  clock = Date.now,
  backTo,
  onBack,
}: {
  active?: boolean;
  clock?: () => number;
  /** The screen the person came from, and the way back to it, shown from the overview. */
  backTo?: string;
  onBack?: () => void;
}) {
  const t = useT();
  const [feed, setFeed] = useState<BoardFeed>(EMPTY_FEED);
  const [names, setNames] = useState<Readonly<Record<string, string>>>({});
  const [settings, setSettings] = useState<BoardSettings>(DEFAULT_SETTINGS);
  const [tabs, setTabs] = useState<TabsState>(NO_TABS);
  const [period, setPeriod] = useState<Period>('7d');
  const [refreshing, setRefreshing] = useState(false);
  const [loadFailed, setLoadFailed] = useState(false);
  const [problem, setProblem] = useState<BoardProblem | null>(null);
  const [projectGone, setProjectGone] = useState(false);
  const [modes, setModes] = useState<Readonly<Record<string, ProjectMode>>>({});
  const loadFailedRef = useRef(false);
  // The overview only shows whole-minute figures (counts, a period cutoff); the seconds live in the kanban.
  // Its clock runs only while its tab is on show, and re-samples when shown again.
  const now = useNow(clock, 60, active && tabs.active === null);

  useEffect(() => {
    let live = true;
    // Subscribe first: a push that lands before the initial read answers is newer than it.
    let pushed = false;
    const unsubscribe = window.devteam.onTaskBoard((next) => {
      pushed = true;
      if (loadFailedRef.current) {
        // A push that recovers from a failed first load also retires that load's alert.
        loadFailedRef.current = false;
        setProblem(null);
      }
      setLoadFailed(false);
      setFeed(next);
    });
    window.devteam.taskBoard().then(
      (initial) => {
        if (live && !pushed) setFeed(initial);
      },
      (error: unknown) => {
        // A push that already delivered a feed is newer than this failure; keep showing it.
        if (!live || pushed) return;
        loadFailedRef.current = true;
        setLoadFailed(true);
        setProblem({ key: 'board.problem.load', detail: errorText(error) });
      },
    );
    window.devteam.projectNames().then(
      (each) => {
        if (live) setNames(each);
      },
      () => undefined, // the board falls back to directory names
    );
    window.devteam.boardSettings().then(
      (each) => {
        if (live) setSettings(each);
      },
      () => undefined, // the board falls back to the default thresholds
    );
    return () => {
      live = false;
      unsubscribe();
    };
  }, []);

  // Leaving the app tab keeps the open project tabs and the one on show, as a browser would;
  // only the transient notices go.
  useOnDeactivate(active, () => {
    setProjectGone(false);
    setProblem(null);
  });

  // Names can change on the Projects tab; re-read when this tab is shown again.
  useEffect(() => {
    if (!active) return;
    let live = true;
    window.devteam.projectNames().then(
      (each) => {
        if (live) setNames(each);
      },
      () => undefined,
    );
    return () => {
      live = false;
    };
  }, [active]);

  async function refresh() {
    setRefreshing(true);
    setProblem(null);
    try {
      const next = await window.devteam.refreshTaskBoard();
      setFeed(next);
      if (next.refreshError !== undefined) setProblem({ key: 'board.problem.refresh', detail: next.refreshError });
      loadFailedRef.current = false;
      setLoadFailed(false);
    } catch (error) {
      setProblem({ key: 'board.problem.refresh', detail: errorText(error) });
    } finally {
      setRefreshing(false);
    }
  }

  const projectsById = useMemo(() => new Map(feed.projects.map((each) => [each.project_id, each])), [feed.projects]);
  const shownNames = useMemo(() => ({ ...names, ...disambiguatedNames(feed.projects, names) }), [feed.projects, names]);
  const openProjects = tabs.order.flatMap((id) => {
    const each = projectsById.get(id);
    return each === undefined ? [] : [each];
  });

  // A project that loses all its tasks has its tab closed for good: a later snapshot that
  // brings it back must not reopen it. The overview says why when that tab was on show.
  useEffect(() => {
    if (loadFailed || feed.status === 'starting') return;
    const pruned = pruneTabs(tabs, new Set(projectsById.keys()));
    if (pruned.tabs === tabs) return;
    setTabs(pruned.tabs);
    const open = new Set(pruned.tabs.order);
    setModes((each) => Object.fromEntries(Object.entries(each).filter(([id]) => open.has(id))));
    if (pruned.closedActive) setProjectGone(true);
  }, [tabs, projectsById, loadFailed, feed.status]);

  const activeProject = tabs.active === null ? undefined : openProjects.find((each) => each.project_id === tabs.active);
  const activeMode: ProjectMode = activeProject === undefined ? 'board' : (modes[activeProject.project_id] ?? 'board');
  const setMode = (projectId: string, mode: ProjectMode) => setModes((each) => ({ ...each, [projectId]: mode }));
  const forgetMode = (projectId: string) =>
    setModes((each) => {
      if (!(projectId in each)) return each;
      return Object.fromEntries(Object.entries(each).filter(([id]) => id !== projectId));
    });
  const showOverview = () => {
    setProjectGone(false);
    setTabs((each) => ({ ...each, active: null }));
  };
  const activeName = activeProject === undefined ? '' : boardProjectName(activeProject, shownNames);
  const trail: PageCrumb[] = [{ label: t('board.heading'), ...(activeProject === undefined ? {} : { onSelect: showOverview }) }];
  if (activeProject !== undefined) {
    trail.push({
      label: activeName,
      ...(activeMode === 'canvas' ? { onSelect: () => setMode(activeProject.project_id, 'board') } : {}),
    });
    if (activeMode === 'canvas') trail.push({ label: t('board.panel.canvas') });
  }
  const back =
    activeProject !== undefined
      ? { to: t('board.tabs.overview'), onBack: showOverview }
      : onBack !== undefined
        ? { to: backTo ?? t('shell.tab.projects'), onBack }
        : undefined;

  return (
    <PageLayout
      back={back}
      trail={trail}
      description={t('board.lead')}
      fill={activeProject !== undefined && activeMode === 'canvas'}
      actions={
        <>
          <label className="text-sm" htmlFor="board-period">
            {t('board.period')}
          </label>
          <select
            id="board-period"
            value={period}
            onChange={(event) => setPeriod(event.target.value as Period)}
            className={SELECT_CLASS}
          >
            {PERIODS.map((each) => (
              <option key={each.value} value={each.value}>
                {t(each.label)}
              </option>
            ))}
          </select>
          <Button variant="outline" size="sm" onClick={() => void refresh()} disabled={refreshing}>
            <RefreshCw className={refreshing ? 'animate-spin' : ''} aria-hidden="true" />
            {t('board.refresh')}
          </Button>
          <BoardSettingsControl settings={settings} onSaved={setSettings} />
        </>
      }
    >

      {problem !== null ? (
        <Alert variant="destructive">
          <CircleAlert />
          <AlertTitle>{t('board.problem.title')}</AlertTitle>
          <AlertDescription>{t(problem.key, { detail: problem.detail })}</AlertDescription>
        </Alert>
      ) : null}

      <StreamNotice feed={feed} />

      {loadFailed ? null : (
        <>
          <BoardTabs
            tabs={openProjects.map((each) => ({ id: each.project_id, name: boardProjectName(each, shownNames) }))}
            active={tabs.active}
            onSelect={(id) => {
              setProjectGone(false);
              setTabs((each) => (id === null ? { ...each, active: null } : openTab(each, id)));
            }}
            onClose={(id) => {
              setTabs((each) => closeTab(each, id));
              forgetMode(id);
            }}
            onMove={(id, toIndex) => setTabs((each) => moveTab(each, id, toIndex))}
            trailing={
              activeProject === undefined ? undefined : (
                <ModeToggle mode={activeMode} onChange={(mode) => setMode(activeProject.project_id, mode)} />
              )
            }
          />
          <div role="tabpanel" id={panelId(null)} aria-labelledby={tabId(null)} hidden={tabs.active !== null} className="space-y-4">
            {projectGone && tabs.active === null ? (
              <p className="text-sm text-muted-foreground" role="status">
                {t('board.projectGone')}
              </p>
            ) : null}
            <Overview
              feed={feed}
              names={shownNames}
              period={period}
              now={now}
              onOpen={(projectId) => {
                setProjectGone(false);
                setTabs((each) => openTab(each, projectId));
              }}
            />
          </div>
          {openProjects.map((each) => {
            const shown = tabs.active === each.project_id;
            // Every open kanban stays mounted so its filters survive switching tabs; only the
            // one on show keeps its clocks running.
            return (
              <div
                key={each.project_id}
                role="tabpanel"
                id={panelId(each.project_id)}
                aria-labelledby={tabId(each.project_id)}
                hidden={!shown}
                className={shown ? 'flex min-h-0 flex-1 flex-col' : undefined}
              >
                <ProjectPanel
                  project={each}
                  mode={modes[each.project_id] ?? 'board'}
                  onModeChange={(mode) => setMode(each.project_id, mode)}
                  period={period}
                  settings={settings}
                  clock={clock}
                  active={active && shown}
                />
              </div>
            );
          })}
        </>
      )}
    </PageLayout>
  );
}

function errorText(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}

function StreamNotice({ feed }: { feed: BoardFeed }) {
  const t = useT();
  if (feed.status === 'live') return null;
  if (feed.status === 'unavailable') {
    return (
      <Alert variant="destructive">
        <CircleAlert />
        <AlertTitle>{t('board.stream.offTitle')}</AlertTitle>
        <AlertDescription>{feed.detail ?? t('board.stream.cannotRun')}</AlertDescription>
      </Alert>
    );
  }
  return (
    <p className="text-xs text-muted-foreground" role="status">
      {feed.status === 'retrying'
        ? (feed.detail ?? t('board.stream.reconnecting'))
        : t('board.stream.waiting')}
    </p>
  );
}

// ── the overview ──────────────────────────────────────────────────────────────

function Overview({
  feed,
  names,
  period,
  now,
  onOpen,
}: {
  feed: BoardFeed;
  names: Readonly<Record<string, string>>;
  period: Period;
  now: number;
  onOpen: (projectId: string) => void;
}) {
  const t = useT();
  const views = useMemo(
    () =>
      sortProjectViews(
        feed.projects.map((project) => viewProject(project, period, now)).filter((view): view is ProjectView => view !== null),
        names,
      ),
    [feed.projects, period, now, names],
  );

  if (views.length === 0) {
    if (feed.status === 'unavailable') return null;
    if (feed.projects.length === 0 && feed.status !== 'live') {
      return <Empty>{feed.status === 'retrying' ? t('board.overview.reconnecting') : t('board.overview.loading')}</Empty>;
    }
    return (
      <Empty>
        {feed.projects.length === 0
          ? t('board.overview.none')
          : t('board.overview.noneInPeriod')}
      </Empty>
    );
  }

  return (
    <>
      <ul className="grid auto-rows-fr gap-3 sm:grid-cols-2 xl:grid-cols-3" aria-label={t('board.overview.list')}>
        {views.map((view) => (
          <li key={view.project.project_id}>
            <ProjectCard view={view} name={boardProjectName(view.project, names)} onOpen={() => onOpen(view.project.project_id)} />
          </li>
        ))}
      </ul>
    </>
  );
}

function ProjectCard({ view, name, onOpen }: { view: ProjectView; name: string; onOpen: () => void }) {
  const t = useT();
  const { counts } = view;
  return (
    <button
      type="button"
      onClick={onOpen}
      className="flex h-full w-full flex-col gap-3 rounded-lg border bg-card p-4 text-left text-card-foreground shadow-xs transition-colors hover:bg-accent focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:outline-hidden"
    >
      <span className="flex items-start justify-between gap-2">
        <span className="flex min-w-0 items-center gap-2">
          <span className="min-w-0 truncate text-sm font-semibold">{name}</span>
          {counts.in_progress > 0 ? (
            <Loader2 className="size-4 shrink-0 animate-spin text-warning" role="img" aria-label={t('board.project.inProgress', { count: counts.in_progress })} />
          ) : null}
        </span>
        <span className="flex shrink-0 items-center gap-2 text-muted-foreground">
          {view.providers.map((provider) => (
            <ProviderIcon key={provider} provider={provider} size="md" />
          ))}
        </span>
      </span>
      <span className="text-xs text-muted-foreground">
        {t(view.sessionsTotal === 1 ? 'board.project.sessionsOne' : 'board.project.sessionsMany', { total: view.sessionsTotal, active: view.sessionsActive })}
        {' · '}
        {t(counts.total === 1 ? 'board.tasksOne' : 'board.tasksMany', { count: counts.total })}
      </span>
      <ProgressBar counts={counts} />
      <CountsRow counts={counts} />
      {view.stale > 0 || view.abandoned > 0 || view.withFindings > 0 ? (
        <span className="flex flex-wrap gap-2">
          {view.withFindings > 0 ? <FindingsBadge label={t('board.project.withFindings', { count: view.withFindings })} /> : null}
          {view.stale > 0 ? <StaleBadge count={view.stale} /> : null}
          {view.abandoned > 0 ? <AbandonedBadge count={view.abandoned} /> : null}
        </span>
      ) : null}
    </button>
  );
}

const TURNS_SHOWN = 3;

/**
 * The prompts behind a direct card, numbered in the order they were sent. Only the latest few
 * are listed, keeping their real numbers; the earlier ones sit behind a button, so a long
 * session does not stretch the card.
 */
function DirectTurns({ turns }: { turns: readonly BoardTurn[] }) {
  const t = useT();
  const [all, setAll] = useState(false);
  const id = useId();
  const hidden = Math.max(0, turns.length - TURNS_SHOWN);
  const first = all ? 0 : hidden;
  const shown = turns.slice(first);
  return (
    <div className="mt-2 text-xs text-muted-foreground">
      <p className="sr-only" id={`${id}-label`}>
        {t('board.direct.prompts')}
      </p>
      <ol aria-labelledby={`${id}-label`} start={first + 1} className="list-decimal space-y-0.5 pl-5 marker:tabular-nums">
        {shown.map((turn, index) => (
          <li key={`${turn.at}-${first + index}`} className="break-words [overflow-wrap:anywhere]">
            {turn.text === '' ? <span title={t('board.direct.notCaptured')}>{'\u2014'}</span> : turn.text}
          </li>
        ))}
      </ol>
      {hidden > 0 ? (
        <button
          type="button"
          aria-expanded={all}
          onClick={() => setAll((was) => !was)}
          className="relative z-10 mt-1 rounded-sm underline-offset-2 hover:underline focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:outline-hidden"
        >
          {all ? t('board.direct.showFewer') : t('board.direct.earlier', { count: hidden })}
        </button>
      ) : null}
    </div>
  );
}

/** Stacked bar plus the figures beside it: the colours alone never carry the meaning. */
function ProgressBar({ counts }: { counts: BoardCounts }) {
  const t = useT();
  const label =
    counts.pr_created > 0
      ? t('board.progressPr', { todo: counts.todo, inProgress: counts.in_progress, inReview: counts.in_review, pr: counts.pr_created, done: counts.done })
      : t('board.progress', { todo: counts.todo, inProgress: counts.in_progress, inReview: counts.in_review, done: counts.done });
  const segment = (value: number) => ({ flex: `${value} 1 0%` });
  return (
    <span role="img" aria-label={label} className="flex h-2 w-full overflow-hidden rounded-full bg-muted">
      <span className="bg-muted-foreground/40" style={segment(counts.todo)} />
      <span className="bg-warning" style={segment(counts.in_progress)} />
      <span className="bg-info" style={segment(counts.in_review)} />
      <span className="bg-primary" style={segment(counts.pr_created)} />
      <span className="bg-success" style={segment(counts.done)} />
    </span>
  );
}

function CountsRow({ counts }: { counts: BoardCounts }) {
  const t = useT();
  const shares = percentLabels(counts);
  const cells: readonly { readonly label: string; readonly value: number; readonly dot: string; readonly share: number }[] = [
    { label: t('board.step.pending'), value: counts.todo, dot: 'bg-muted-foreground/40', share: shares[0] },
    { label: t('board.step.in_progress'), value: counts.in_progress, dot: 'bg-warning', share: shares[1] },
    { label: t('board.step.in_review'), value: counts.in_review, dot: 'bg-info', share: shares[2] },
    { label: t('board.step.pr_created'), value: counts.pr_created, dot: 'bg-primary', share: shares[3] },
    { label: t('board.step.completed'), value: counts.done, dot: 'bg-success', share: shares[4] },
  ];
  return (
    <dl className="grid grid-cols-2 gap-2 text-xs sm:grid-cols-5">
      {cells.map((cell) => (
        <div key={cell.label}>
          <dt className="flex items-center gap-1 text-muted-foreground">
            <span aria-hidden="true" className={`inline-block size-2 rounded-full ${cell.dot}`} />
            {cell.label}
          </dt>
          <dd className="font-medium tabular-nums">
            {cell.value} <span className="text-muted-foreground">({cell.share}%)</span>
          </dd>
        </div>
      ))}
    </dl>
  );
}

// ── a project tab: its kanban or its canvas ───────────────────────────────────

type ProjectMode = 'board' | 'canvas';

/** A request to bring one board card into view; `nonce` makes a repeated request a new one. */
interface CardReveal extends BoardCardRef {
  readonly nonce: number;
}

/**
 * One open project: a Board/Canvas switch over the kanban and the canvas. Both stay mounted once
 * shown, like the kanban filters across tabs, so switching keeps each one's state; only the one
 * on show keeps its clocks running and the canvas reads its graph only while it is on show.
 */
function ProjectPanel({
  project,
  mode,
  onModeChange,
  period,
  settings,
  clock,
  active,
}: {
  project: BoardProject;
  mode: ProjectMode;
  onModeChange: (mode: ProjectMode) => void;
  period: Period;
  settings: BoardSettings;
  clock: () => number;
  active: boolean;
}) {
  const t = useT();
  const [canvasMounted, setCanvasMounted] = useState(mode === 'canvas');
  if (mode === 'canvas' && !canvasMounted) setCanvasMounted(true);
  const [reveal, setReveal] = useState<CardReveal | null>(null);
  const graphResult = useTaskGraph(project.project_id, active);
  // The cards read tokens and cost from the same graph the canvas draws: a lookup, never a sum (ADR-0063).
  const nodes = useMemo(() => buildNodeLookup(graphResult !== null && graphResult.ok ? graphResult.graph : null), [graphResult]);
  return (
    <div className={`space-y-4 ${mode === 'canvas' ? 'flex min-h-0 flex-1 flex-col' : ''}`}>
      <div hidden={mode !== 'board'}>
        <HiddenAwareKanban
          project={project}
          period={period}
          settings={settings}
          clock={clock}
          active={active && mode === 'board'}
          reveal={reveal}
          nodes={nodes}
        />
      </div>
      {canvasMounted ? (
        <div hidden={mode !== 'canvas'} className={mode === 'canvas' ? 'flex min-h-0 flex-1 flex-col' : undefined}>
          {/* Its own boundary: a canvas chunk that fails to load costs the canvas, not the board. */}
          <ErrorBoundary label={t('board.panel.canvasBoundary')}>
            <Suspense fallback={<LoadingScreen what={t('board.panel.canvasLoading')} />}>
              <Canvas
                project={project}
                graphResult={graphResult}
                period={period}
                retentionHours={settings.doneRetentionHours}
                clock={clock}
                active={active && mode === 'canvas'}
                onShowOnBoard={(card) => {
                  setReveal((was) => ({ ...card, nonce: (was?.nonce ?? 0) + 1 }));
                  onModeChange('board');
                }}
              />
            </Suspense>
          </ErrorBoundary>
        </div>
      ) : null}
    </div>
  );
}

/** The Board/Canvas switch of the open project, at the right end of the tab strip. */
function ModeToggle({ mode, onChange }: { mode: ProjectMode; onChange: (mode: ProjectMode) => void }) {
  const t = useT();
  return (
    <div role="group" aria-label={t('board.panel.view')} className="inline-flex rounded-md border bg-muted/40 p-0.5">
      {(['board', 'canvas'] as const).map((each) => (
        <button
          key={each}
          type="button"
          aria-pressed={mode === each}
          onClick={() => onChange(each)}
          className={`inline-flex items-center gap-1.5 rounded-sm px-3 py-1 text-sm font-medium focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:outline-hidden ${
            mode === each ? 'bg-card text-foreground shadow-xs' : 'text-muted-foreground hover:text-foreground'
          }`}
        >
          {each === 'board' ? <Columns3 className="size-4" aria-hidden="true" /> : <Network className="size-4" aria-hidden="true" />}
          {each === 'board' ? t('board.panel.board') : t('board.panel.canvas')}
        </button>
      ))}
    </div>
  );
}

// ── the project kanban ────────────────────────────────────────────────────────

/** The kanban draws the card in one of its columns. */
function kanbanHas(view: KanbanView, card: BoardCardRef): boolean {
  return [view.todo, view.in_progress, view.in_review, view.pr_created, view.done].some((column) =>
    column.some((item) => item.session.session_id === card.sessionId && item.task.key === card.taskKey),
  );
}

/** The card of a task in the view, by its session and key; null once it has left the view. */
function findKanbanItem(view: KanbanView, sessionId: string, taskKey: string): KanbanItem | null {
  for (const column of [view.todo, view.in_progress, view.in_review, view.pr_created, view.done]) {
    const found = column.find((item) => item.session.session_id === sessionId && item.task.key === taskKey);
    if (found !== undefined) return found;
  }
  return null;
}

// A kanban that is not on show skips re-rendering on feed, period and settings changes; it
// catches up when shown again, because `active` changes then. Its filters live in its state.
const HiddenAwareKanban = memo(Kanban, (prev, next) => !prev.active && !next.active);

function Kanban({
  project,
  period,
  settings,
  clock,
  active,
  reveal,
  nodes,
}: {
  project: BoardProject;
  period: Period;
  settings: BoardSettings;
  clock: () => number;
  active: boolean;
  reveal: CardReveal | null;
  nodes: ReadonlyMap<string, GraphNode>;
}) {
  const t = useT();
  // Filtering (period cutoff, done retention) and the In Review, To do and Done cards only
  // need a fresh reading once a minute; the per-second tick below exists for in-progress
  // cards alone, and only while one is on screen.
  const rawCoarseNow = useNow(clock, 1, active, 60);
  // A snapshot newer than the sampled clock must not freeze or reorder figures: time never runs
  // behind the moment the CLI computed its view.
  const coarseNow = Math.max(rawCoarseNow, project.as_of ?? 0);
  const [sessionId, setSessionId] = useState<string>('all');
  const [hideOldDone, setHideOldDone] = useState(true);
  const [onlyFindings, setOnlyFindings] = useState(false);
  const sessionSelectId = useId();
  const hideId = useId();
  const findingsId = useId();
  const findingsHintId = `${findingsId}-hint`;

  const sessionsInPeriodRange = useMemo(() => sessionsInPeriod(project, period, coarseNow), [project, period, coarseNow]);
  // An ended session past the retention leaves the session filter too, while old done is hidden.
  const sessionsInRange = useMemo(() => {
    if (!hideOldDone) return sessionsInPeriodRange;
    const cutoff = retentionCutoff(settings.doneRetentionHours, coarseNow);
    return sessionsInPeriodRange.filter((each) => !isRetiredSession(each, cutoff));
  }, [sessionsInPeriodRange, hideOldDone, settings.doneRetentionHours, coarseNow]);
  // A session that vanished from the snapshot or fell out of the period must not leave the filter selecting nothing.
  const effectiveSession = sessionsInRange.some((each) => each.session_id === sessionId) ? sessionId : 'all';
  const shownSessions = useMemo(
    () => sessionsInRange.filter((each) => effectiveSession === 'all' || each.session_id === effectiveSession),
    [sessionsInRange, effectiveSession],
  );
  // Availability follows what the period and session filters leave, not the whole project.
  const findingsAvailable = useMemo(() => countFindings(shownSessions) > 0, [shownSessions]);
  // The choice is sticky: a checked box stays checked (and enabled) even when the last finding
  // leaves the view, so the empty state below explains the screen instead of the box vanishing.
  const findingsOn = onlyFindings;
  // Only an unchecked box is ever disabled: a checked one must stay operable to be unchecked.
  const findingsUnavailable = !findingsAvailable && !findingsOn;
  // A session dropped whole has no card or period, so its tasks join the notice only on the whole project.
  const unshown = countUnshown(
    shownSessions,
    effectiveSession === 'all' && sessionsInPeriodRange.length === project.sessions.length ? (project.droppedTasks ?? 0) : 0,
  );
  const view = useMemo(
    () =>
      buildKanban(
        project,
        {
          sessionId: effectiveSession,
          period,
          hideOldDone,
          retentionHours: settings.doneRetentionHours,
          onlyFindings: findingsOn,
          directTodoTtlHours: settings.directTodoTtlHours,
        },
        coarseNow,
      ),
    [project, effectiveSession, period, hideOldDone, findingsOn, settings.doneRetentionHours, settings.directTodoTtlHours, coarseNow],
  );
  // Only an in-progress card in a live session needs seconds; In Review and the rest read the minute clock.
  const anyRunning = view.in_progress.some((item) => isRunning(item.session, item.task));
  const tick = Math.max(useNow(clock, 1, active && anyRunning), project.as_of ?? 0);

  // The task whose details are open, looked up in the live view on every render; it closes with its card.
  const [openCard, setOpenCard] = useState<{ readonly sessionId: string; readonly taskKey: string } | null>(null);
  const openItem = useMemo(() => (openCard === null ? null : findKanbanItem(view, openCard.sessionId, openCard.taskKey)), [view, openCard]);
  useEffect(() => {
    if (openCard !== null && openItem === null) setOpenCard(null);
  }, [openCard, openItem]);
  const openDetails = useCallback((item: KanbanItem) => setOpenCard({ sessionId: item.session.session_id, taskKey: item.task.key }), []);

  // "Show on board" from the canvas: narrow to the card's session, then bring the card into view
  // once it is drawn. Each request is handled once, so later snapshots do not steal focus.
  const root = useRef<HTMLDivElement>(null);
  const revealed = useRef(0);
  // A card a filter of this board hides is brought back by lifting that filter; one the period or
  // the direct-work lifetime hides cannot be, and the user is told instead of nothing happening.
  useEffect(() => {
    if (reveal === null) return;
    setSessionId(reveal.sessionId);
    const base: KanbanFilters = {
      sessionId: reveal.sessionId,
      period,
      hideOldDone,
      retentionHours: settings.doneRetentionHours,
      onlyFindings,
      directTodoTtlHours: settings.directTodoTtlHours,
    };
    const shows = (filters: KanbanFilters) => kanbanHas(buildKanban(project, filters, coarseNow), reveal);
    if (shows(base)) return;
    const lifts: readonly Pick<KanbanFilters, 'hideOldDone' | 'onlyFindings'>[] = [
      { hideOldDone, onlyFindings: false },
      { hideOldDone: false, onlyFindings },
      { hideOldDone: false, onlyFindings: false },
    ];
    const lift = lifts.find((each) => shows({ ...base, ...each }));
    if (lift !== undefined) {
      setHideOldDone(lift.hideOldDone);
      setOnlyFindings(lift.onlyFindings === true);
      return;
    }
    toast.info(t('board.toast.notOnBoard'), {
      id: 'show-on-board',
      description: t('board.toast.notOnBoardBody'),
    });
    // Only a new request runs this; the filters it reads are the ones on screen at that moment.
  }, [reveal]);
  useEffect(() => {
    if (reveal === null || revealed.current === reveal.nonce || !active) return;
    const wanted = `${reveal.sessionId}:${reveal.taskKey}`;
    const card = Array.from(root.current?.querySelectorAll<HTMLElement>('[data-card]') ?? []).find((each) => each.dataset['card'] === wanted);
    if (card === undefined) return;
    revealed.current = reveal.nonce;
    card.scrollIntoView({ block: 'nearest', inline: 'nearest' });
    // Focusable for this one move only: a card is not a tab stop of its own.
    card.setAttribute('tabindex', '-1');
    card.addEventListener('blur', () => card.removeAttribute('tabindex'), { once: true });
    card.focus();
  }, [reveal, view, active]);

  return (
    <div ref={root} className="space-y-4">

      <div className="flex flex-wrap items-center gap-3">
        <label className="text-sm" htmlFor={sessionSelectId}>
          {t('board.kanban.session')}
        </label>
        <select
          id={sessionSelectId}
          value={effectiveSession}
          onChange={(event) => setSessionId(event.target.value)}
          className={SELECT_CLASS}
        >
          <option value="all">{t('board.kanban.allSessions')}</option>
          {sessionsInRange.map((each) => (
            <option key={each.session_id} value={each.session_id}>
              {sessionLabel(each, t)}
            </option>
          ))}
        </select>
        <span className="flex items-center gap-2">
          <Checkbox id={hideId} checked={hideOldDone} onCheckedChange={(checked) => setHideOldDone(checked === true)} />
          <Label htmlFor={hideId} className="text-sm">
            {t('board.kanban.hideDone', { age: formatRetention(settings.doneRetentionHours, t) })}
          </Label>
        </span>
        <span className="flex items-center gap-2" title={findingsUnavailable ? t('board.kanban.noFindingsTitle') : undefined}>
          <Checkbox
            id={findingsId}
            checked={findingsOn}
            disabled={findingsUnavailable}
            aria-describedby={findingsUnavailable ? findingsHintId : undefined}
            onCheckedChange={(checked) => setOnlyFindings(checked === true)}
          />
          <Label htmlFor={findingsId} className="text-sm">
            {t('board.kanban.withFindings')}
          </Label>
          {findingsUnavailable ? (
            <span id={findingsHintId} className="sr-only">
              {t('board.kanban.noFindings')}
            </span>
          ) : null}
        </span>
      </div>

      <SessionStrip projectId={project.project_id} sessions={sessionsInRange} selected={effectiveSession} onSelect={setSessionId} />

      {unshown > 0 ? (
        <p role="status" className="text-xs text-muted-foreground">
          {t(unshown === 1 ? 'board.kanban.notShownOne' : 'board.kanban.notShownMany', { count: unshown })}
        </p>
      ) : null}

      {findingsOn && view.todo.length + view.in_progress.length + view.in_review.length + view.pr_created.length + view.done.length === 0 ? (
        <p role="status" className="rounded-lg bg-muted/40 p-6 text-center text-sm text-muted-foreground">
          {t('board.kanban.noFindingTasks')}
        </p>
      ) : (
        <KanbanRow>
          <Column title={t('board.step.pending')} items={view.todo} projectId={project.project_id} now={coarseNow} asOf={project.as_of} nodes={nodes} onOpen={openDetails} />
          <Column title={t('board.step.in_progress')} items={view.in_progress} projectId={project.project_id} now={tick} asOf={project.as_of} nodes={nodes} onOpen={openDetails} />
          <Column title={t('board.step.in_review')} items={view.in_review} projectId={project.project_id} now={coarseNow} asOf={project.as_of} nodes={nodes} onOpen={openDetails} />
          <Column title={t('board.step.pr_created')} items={view.pr_created} projectId={project.project_id} now={coarseNow} asOf={project.as_of} nodes={nodes} onOpen={openDetails} />
          <Column
            title={t('board.step.completed')}
            positive
            projectId={project.project_id}
            items={view.done}
            now={coarseNow}
            asOf={project.as_of}
            nodes={nodes}
            onOpen={openDetails}
            note={hiddenNote(view.hiddenDone, view.hiddenSessions, t)}
          />
        </KanbanRow>
      )}

      <TaskDetailDialog
        item={openItem}
        projectId={project.project_id}
        node={openItem === null ? undefined : nodes.get(cardKey(openItem.session.session_id, openItem.task.key))}
        now={openItem?.task.column === 'in_progress' ? tick : coarseNow}
        asOf={project.as_of}
        onClose={() => setOpenCard(null)}
      />
    </div>
  );
}

/**
 * Overflow by more than a pixel: fractional widths at some zoom levels leave the scroll and
 * client sizes 1px apart with nothing to scroll.
 */
function overflows(scroll: number, client: number): boolean {
  return scroll - client > 1;
}

/**
 * One row, like a kanban: the columns never stack. They share the width when it fits and the row
 * scrolls sideways when it does not; the page scrolls vertically, so a column grows with its cards.
 *
 * - The row is a tab stop only while it overflows, so the arrow keys can scroll it then and it is
 *   not a dead stop when everything is visible.
 * - While it overflows the mouse can drag it sideways (`useDragScroll`); Shift + wheel, touch and
 *   the arrow keys are untouched.
 * - `relative` makes the row the containing block of the cards' absolutely positioned `sr-only`
 *   text; without it that text escapes the scroller and widens the whole page.
 * - `snap-proximity`, not `mandatory`: a mandatory snap re-snaps when a card's disclosure opens or
 *   focus lands in a partly visible column, moving the row under the user.
 */
function KanbanRow({ children }: { children: ReactNode }) {
  const t = useT();
  const row = useRef<HTMLDivElement>(null);
  const hintId = useId();
  const [overflowing, setOverflowing] = useState(false);
  useLayoutEffect(() => {
    const element = row.current;
    if (element === null) return undefined;
    const measure = () => setOverflowing(overflows(element.scrollWidth, element.clientWidth));
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    window.addEventListener('resize', measure);
    return () => {
      observer.disconnect();
      window.removeEventListener('resize', measure);
    };
  }, []);
  useDragScroll(row, overflowing);
  return (
    <>
      {overflowing ? (
        <p id={hintId} className="mb-2 text-xs text-muted-foreground">
          {t('board.kanban.dragHint')}
        </p>
      ) : null}
      <div
        ref={row}
        role="group"
        aria-label={t('board.kanban.columns')}
        tabIndex={overflowing ? 0 : undefined}
        aria-describedby={overflowing ? hintId : undefined}
        className={`relative flex min-w-0 snap-x snap-proximity scroll-px-1 items-start gap-4 overflow-x-auto pb-2 focus-visible:rounded-lg focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:outline-hidden ${
          overflowing ? 'cursor-grab data-[dragging]:cursor-grabbing data-[dragging]:[&_*]:cursor-grabbing' : ''
        }`}
      >
        {children}
      </div>
    </>
  );
}

/** A column's cards. `relative` for the same reason as the row. */
function CardList({ label, children }: { label: string; children: ReactNode }) {
  return (
    <ul aria-label={label} className="relative space-y-2">
      {children}
    </ul>
  );
}

/** A native `<option>` cannot truncate with CSS, and a long title would widen the whole select. */
const OPTION_TITLE_CHARS = 40;

function sessionLabel(session: BoardSession, t: Translate): string {
  const where = session.branch ?? (session.cwd !== '' ? basename(session.cwd) : t('board.noBranch'));
  const provider = providerLabel(session.provider);
  if (session.title === null) return `${provider} · ${where} · ${session.session_id.slice(0, 8)}`;
  const title =
    session.title.length > OPTION_TITLE_CHARS ? `${session.title.slice(0, OPTION_TITLE_CHARS).trimEnd()}…` : session.title;
  return `${title} · ${provider} · ${where}`;
}

/**
 * The sessions in view, one compact chip each. A project routinely has several sessions, and
 * a full-width row per session pushed the columns below the fold; a chip carries what tells
 * them apart at a glance — provider, title or branch, status — and the rest (branch beside a
 * title, the per-session counts) is in its tooltip and, for a screen reader, in its text.
 */
function SessionStrip({
  projectId,
  sessions,
  selected,
  onSelect,
}: {
  projectId: string;
  sessions: readonly BoardSession[];
  /** The session the kanban is narrowed to, or `all`. */
  selected: string;
  onSelect: (sessionId: string) => void;
}) {
  const t = useT();
  if (sessions.length === 0) return null;
  return (
    <ul aria-label={t('board.kanban.sessions')} className="flex flex-wrap gap-2">
      {sessions.map((session) => (
        <SessionChip
          key={session.session_id}
          projectId={projectId}
          session={session}
          selected={selected === session.session_id}
          onToggle={() => onSelect(selected === session.session_id ? 'all' : session.session_id)}
        />
      ))}
    </ul>
  );
}

/**
 * A chip is the session's filter: its main area is a toggle (pressed narrows the kanban to that
 * session, pressed again returns to all), and the PR/MR badges beside it stay links that never
 * change the filter.
 */
function SessionChip({
  projectId,
  session,
  selected,
  onToggle,
}: {
  projectId: string;
  session: BoardSession;
  selected: boolean;
  onToggle: () => void;
}) {
  const t = useT();
  const StatusIcon = STATUS_ICON[session.status];
  const where = session.branch ?? t('board.noBranch');
  const counts =
    t('board.counts.main', { todo: session.counts.todo, inProgress: session.counts.in_progress }) +
    (session.counts.in_review > 0 ? t('board.counts.review', { count: session.counts.in_review }) : '') +
    (session.counts.pr_created > 0 ? t('board.counts.pr', { count: session.counts.pr_created }) : '') +
    t('board.counts.done', { count: session.counts.done });
  const provider = providerLabel(session.provider);
  const details = [provider, session.title, where, t(STATUS_WORD[session.status]), counts].filter((each) => each !== null).join(' — ');
  return (
    <li
      className={`inline-flex max-w-full min-w-0 items-center gap-1.5 rounded-full border py-0.5 pr-3 pl-1 text-xs transition-colors ${
        selected ? 'border-primary bg-primary/10 ring-1 ring-primary' : 'bg-card hover:border-primary/50 hover:bg-accent'
      }`}
      data-status={session.status}
      title={details}
    >
      <button
        type="button"
        aria-pressed={selected}
        onClick={onToggle}
        className="inline-flex min-w-0 cursor-pointer items-center gap-1.5 rounded-full py-0.5 pl-1 focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:outline-hidden"
      >
        <ProviderIcon provider={session.provider} decorative />
        <span className="sr-only">{provider}</span>
        {session.title !== null ? (
          <>
            <span className="max-w-[28ch] truncate font-medium" title={session.title}>
              {session.title}
            </span>
            <span className="sr-only">{where}</span>
          </>
        ) : (
          <span className="max-w-[36ch] truncate font-mono">{where}</span>
        )}
        <StatusIcon className="size-3.5 shrink-0 text-muted-foreground" aria-hidden="true" />
        <span className="sr-only">{t(STATUS_WORD[session.status])}</span>
        <span className="sr-only">{counts}</span>
      </button>
      {session.prs.map((pr, index) => (
        <PrBadge
          key={`${pr.url}:${index}`}
          pr={pr}
          request={{
            project_id: projectId,
            session_id: session.session_id,
            task_key: null,
            link: { type: 'pr', index, expect: String(pr.number) },
          }}
        />
      ))}
    </li>
  );
}

function Column({
  title,
  items,
  projectId,
  now,
  asOf,
  nodes,
  onOpen,
  note = null,
  positive = false,
}: {
  title: string;
  items: readonly KanbanItem[];
  projectId: string;
  now: number;
  asOf?: number | undefined;
  nodes: ReadonlyMap<string, GraphNode>;
  onOpen: (item: KanbanItem) => void;
  note?: string | null;
  /** The finished column: a faint success tint, so the end of the flow reads as an arrival. */
  positive?: boolean;
}) {
  const t = useT();
  const headingId = useId();
  return (
    <section
      aria-labelledby={headingId}
      data-tone={positive ? 'positive' : undefined}
      className={`flex min-h-40 min-w-72 flex-1 basis-72 shrink-0 snap-start flex-col rounded-lg p-3 ${
        positive ? 'border border-success/25 bg-success/10' : 'bg-muted/40'
      }`}
    >
      <h4 id={headingId} className="mb-3 flex shrink-0 items-center justify-between text-sm font-semibold">
        {title}
        <span className={`rounded-full px-2 text-xs font-medium tabular-nums ${positive ? 'bg-success/20' : 'bg-muted'}`}>
          <span aria-hidden="true">{items.length}</span>
          <span className="sr-only">{t(items.length === 1 ? 'board.tasksOne' : 'board.tasksMany', { count: items.length })}</span>
        </span>
      </h4>
      {items.length === 0 ? (
        <p className="py-2 text-xs text-muted-foreground">{t('board.column.empty')}</p>
      ) : (
        <CardList label={t('board.column.tasks', { title })}>
          {items.map((item) => (
            <TaskCard
              key={`${item.session.session_id}:${item.task.key}`}
              item={item}
              projectId={projectId}
              now={isRunning(item.session, item.task) ? now : 0}
              asOf={asOf}
              node={nodes.get(cardKey(item.session.session_id, item.task.key))}
              onOpen={onOpen}
            />
          ))}
        </CardList>
      )}
      {note !== null ? <p className="mt-2 shrink-0 text-xs text-muted-foreground">{note}</p> : null}
    </section>
  );
}

/** Keeps the nested controls of a card above its stretched title button, so they work and show their tooltip. */
const ABOVE_TITLE = 'relative z-10 pointer-events-none *:pointer-events-auto';

/**
 * One task. The whole card opens its details: the title is a button whose `::after` covers the
 * card (the stretched-button pattern), one tab stop per card and Enter or Space to open. Controls
 * inside the card (PR/MR, issues, the worktree mark, tooltips) sit above that cover.
 */
const TaskCard = memo(function TaskCard({
  item,
  projectId,
  now,
  asOf,
  node,
  onOpen,
}: {
  item: KanbanItem;
  projectId: string;
  now: number;
  asOf?: number | undefined;
  /** The graph node of this task, when the graph has one; the usage row shows only then. */
  node: GraphNode | undefined;
  onOpen: (item: KanbanItem) => void;
}) {
  const t = useT();
  const { session, task } = item;
  const contentId = useId();
  const running = isRunning(session, task);
  const inColumn = timeInColumn(session, task, now, running, asOf);
  // Only the in-progress card is on the one-second clock; the others refresh once a minute, so
  // their seconds would be stale the moment they are drawn.
  const format = task.column === 'in_progress' ? formatDuration : formatDurationMinutes;
  const where = session.branch ?? t('board.noBranch');
  const agentName = task.kind === 'agent' ? (splitAgentTask(task.content)?.agent ?? null) : null;
  // A direct card is the session's own work, so it carries the session's name — the provider's
  // current title, renames included (the CLI re-reads it) — and the Direct badge says what it is.
  const title = taskTitle(session, task);
  const hasBadges =
    task.kind !== 'todo' ||
    task.failed ||
    task.interrupted ||
    task.stale ||
    task.abandoned ||
    (task.review !== null && task.column === 'in_review');
  return (
    <li className="min-w-0">
      <article
        aria-labelledby={contentId}
        data-card={cardKey(session.session_id, task.key)}
        className="relative cursor-pointer space-y-3 rounded-md border bg-card p-4 text-sm text-card-foreground shadow-xs outline-hidden transition-[border-color,box-shadow] hover:border-primary/50 hover:shadow-md focus:ring-[3px] focus:ring-ring/50"
      >
        {node !== undefined ? (
          <div className={`${ABOVE_TITLE} flex flex-wrap items-center gap-2 text-xs text-muted-foreground`}>
            <Hint content={t('board.node.tokens')}>
              <span className="inline-flex items-center gap-1 tabular-nums">
                <Coins className="size-3.5" aria-hidden="true" />
                <span className="sr-only">{t('board.node.tokensSr')}</span>
                {nodeTokensLabel(node, t)}
              </span>
            </Hint>
            <Hint content={t('board.detail.estimate')}>
              <span className="inline-flex items-center gap-1 tabular-nums">
                <CircleDollarSign className="size-3.5" aria-hidden="true" />
                <span className="sr-only">{t('board.card.costSr')}</span>
                {costLabel(node.kind === 'main' ? (node.subtree_cost ?? node.cost) : node.cost, t)}
              </span>
            </Hint>
          </div>
        ) : null}
        <p id={contentId} className={`break-words [overflow-wrap:anywhere] ${task.column === 'done' ? 'text-muted-foreground' : ''}`}>
          <button
            type="button"
            data-card-open=""
            aria-haspopup="dialog"
            onClick={() => onOpen(item)}
            className="cursor-pointer text-left font-medium after:absolute after:inset-0 after:rounded-md after:content-[''] focus-visible:outline-hidden focus-visible:after:ring-[3px] focus-visible:after:ring-ring/50"
          >
            {title}
          </button>
        </p>
        {task.kind === 'direct' && task.turns.length > 0 ? <DirectTurns turns={task.turns} /> : null}
        {hasBadges ? (
          <div className={`${ABOVE_TITLE} flex flex-wrap items-center gap-2`}>
            {task.kind === 'agent' ? <AgentBadge name={agentName} /> : null}
            {task.kind === 'direct' ? <DirectBadge /> : null}
            {task.failed ? <FailedBadge /> : null}
            {task.interrupted ? <InterruptedBadge /> : null}
            {task.review !== null && task.column === 'in_review' ? <ReviewBadge review={task.review} compact /> : null}
            {task.stale ? <StaleBadge /> : null}
            {task.abandoned ? <AbandonedIconBadge /> : null}
          </div>
        ) : null}
        <div className={`${ABOVE_TITLE} flex flex-wrap items-center gap-x-3 gap-y-1.5 text-xs text-muted-foreground`}>
          <span className="inline-flex items-center gap-1" title={t('board.card.providerSession', { provider: providerLabel(session.provider) })}>
            <ProviderIcon provider={session.provider} decorative />
            <span className="sr-only">{providerLabel(session.provider)}</span>
            <span className="font-mono">{where}</span>
          </span>
          <span className="inline-flex items-center gap-1">
            <Clock className="size-3" aria-hidden="true" />
            <span className="sr-only">{t('board.card.timeInColumn')}</span>
            {format(inColumn)}
          </span>
          <span className="inline-flex items-center gap-1" title={t('board.card.createdAt')}>
            <CalendarPlus className="size-3" aria-hidden="true" />
            <span className="sr-only">{t('board.card.createdAt') + ' '}</span>
            <time dateTime={new Date(task.created_at * 1000).toISOString()} className="tabular-nums">
              {formatDateTime(task.created_at)}
            </time>
          </span>
          {task.worktree !== null ? <WorktreeMark worktree={task.worktree} /> : null}
          {task.pr !== null ? (
            <PrBadge
              pr={task.pr}
              request={{
                project_id: projectId,
                session_id: session.session_id,
                task_key: task.key,
                link: { type: 'pr', index: 0, expect: String(task.pr.number) },
              }}
            />
          ) : null}
          {task.refs.map((issue, index) => (
            <IssueBadge
              key={`${issue.url}:${index}`}
              issue={issue}
              request={{
                project_id: projectId,
                session_id: session.session_id,
                task_key: task.key,
                link: { type: 'ref', index, expect: issue.key },
              }}
            />
          ))}
        </div>
      </article>
    </li>
  );
});

// ── settings ──────────────────────────────────────────────────────────────────

function BoardSettingsControl({ settings, onSaved }: { settings: BoardSettings; onSaved: (settings: BoardSettings) => void }) {
  const t = useT();
  const [open, setOpen] = useState(false);
  const [stale, setStale] = useState(String(settings.staleAfterMinutes));
  const [retention, setRetention] = useState(String(settings.doneRetentionHours));
  const [directTtl, setDirectTtl] = useState(String(settings.directTodoTtlHours));
  // What the CLI said as received, or a failure of the call itself, said in the app's language.
  const [problem, setProblem] = useState<{ readonly text: string } | { readonly failed: string } | null>(null);
  const [saving, setSaving] = useState(false);
  const savingRef = useRef(false);
  const staleBounds = BOARD_SETTING_BOUNDS.staleAfterMinutes;
  const retentionBounds = BOARD_SETTING_BOUNDS.doneRetentionHours;
  const directTtlBounds = BOARD_SETTING_BOUNDS.directTodoTtlHours;

  useEffect(() => {
    if (!open) return;
    setStale(String(settings.staleAfterMinutes));
    setRetention(String(settings.doneRetentionHours));
    setDirectTtl(String(settings.directTodoTtlHours));
    setProblem(null);
  }, [open, settings]);

  async function save(event: FormEvent) {
    event.preventDefault();
    if (savingRef.current) return;
    savingRef.current = true;
    setSaving(true);
    try {
      const answer = await window.devteam.setBoardSettings({
        staleAfterMinutes: Number(stale),
        doneRetentionHours: Number(retention),
        directTodoTtlHours: Number(directTtl),
      });
      if (answer.ok) {
        onSaved(answer.settings);
        setOpen(false);
      } else {
        setProblem({ text: answer.message });
      }
    } catch (error) {
      setProblem({ failed: errorText(error) });
    } finally {
      savingRef.current = false;
      setSaving(false);
    }
  }

  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <Button variant="outline" size="sm">
          <Settings2 aria-hidden="true" />
          {t('board.settings.title')}
        </Button>
      </PopoverTrigger>
      <PopoverContent aria-label={t('board.settings.title')} className="p-4">
        <form onSubmit={(event) => void save(event)} className="space-y-3">
          <div className="space-y-1">
            <Label htmlFor="board-stale-after">{t('board.settings.staleAfter')}</Label>
            <Input
              id="board-stale-after"
              type="number"
              inputMode="numeric"
              min={staleBounds.min}
              max={staleBounds.max}
              value={stale}
              onChange={(event) => setStale(event.target.value)}
            />
            <p className="text-xs text-muted-foreground">
              {t('board.settings.staleHelp', { min: staleBounds.min, max: staleBounds.max })}
            </p>
          </div>
          <div className="space-y-1">
            <Label htmlFor="board-done-retention">{t('board.settings.showDone')}</Label>
            <Input
              id="board-done-retention"
              type="number"
              inputMode="numeric"
              min={retentionBounds.min}
              max={retentionBounds.max}
              value={retention}
              onChange={(event) => setRetention(event.target.value)}
            />
            <p className="text-xs text-muted-foreground">
              {t('board.settings.showDoneHelp', { min: retentionBounds.min, max: retentionBounds.max })}
            </p>
          </div>
          <div className="space-y-1">
            <Label htmlFor="board-direct-ttl">{t('board.settings.keepDirect')}</Label>
            <Input
              id="board-direct-ttl"
              type="number"
              inputMode="numeric"
              min={directTtlBounds.min}
              max={directTtlBounds.max}
              value={directTtl}
              onChange={(event) => setDirectTtl(event.target.value)}
            />
            <p className="text-xs text-muted-foreground">
              {t('board.settings.keepDirectHelp', { min: directTtlBounds.min, max: directTtlBounds.max })}
            </p>
          </div>
          {problem !== null ? (
            <p role="alert" className="text-xs text-destructive">
              {'text' in problem ? problem.text : t('board.problem.save', { detail: problem.failed })}
            </p>
          ) : null}
          <Button size="sm" type="submit" disabled={saving}>
            {t('board.settings.save')}
          </Button>
        </form>
      </PopoverContent>
    </Popover>
  );
}
