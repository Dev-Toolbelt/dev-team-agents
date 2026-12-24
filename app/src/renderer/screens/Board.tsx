import { useEffect, useMemo, useState } from 'react';
import { Loader2 } from 'lucide-react';

import { useT } from '../i18n/LanguageProvider.js';
import { Empty } from '../Problem.js';
import { AbandonedBadge, FindingsBadge, StaleBadge } from './TaskBadges.js';
import { useOnDeactivate } from '../useOnDeactivate.js';
import { PageLayout } from '../PageLayout.js';
import { NO_TABS, closeTab, moveTab, openTab, pruneTabs, type BoardTabs as TabsState } from '../boardTabs.js';
import { BoardTabs, panelId, tabId } from './BoardTabs.js';
import { BoardControls, BoardNotices, ProjectBoard, useNow } from './ProjectBoard.js';
import { BoardFeedProvider, useBoardFeed, useHasBoardFeed } from '../boardFeed.js';
import { TabScope } from '../navigation/tabScope.js';
import {
  boardProjectName,
  disambiguatedNames,
  sortProjectViews,
  percentLabels,
  viewProject,
  type Period,
  type ProjectView,
} from '../boardModel.js';
import { ProviderIcon } from '../providers/ProviderIcon.js';
import type { BoardView } from '../../shared/navigationState.js';
import type { BoardCounts, BoardFeed } from '../../shared/api.js';

interface BoardScreenProps {
  active?: boolean;
  clock?: () => number;
  /** The screen the person came from, and the way back to it, shown from the overview. */
  backTo?: string;
  onBack?: () => void;
}

/**
 * The task board (ADR-0018): every project whose agent sessions created a todo list, and,
 * one click in, that project's {@link ProjectBoard}. Read-only — nothing here edits, moves or
 * deletes a task. The data is the main process's snapshot of `devteam tasks watch`.
 */
export function Board(props: BoardScreenProps) {
  const provided = useHasBoardFeed();
  if (provided) return <BoardScreen {...props} />;
  return (
    <BoardFeedProvider>
      <BoardScreen {...props} />
    </BoardFeedProvider>
  );
}

function BoardScreen({ active = true, clock = Date.now, backTo, onBack }: BoardScreenProps) {
  const t = useT();
  const { feed, loadFailed, dismissProblem } = useBoardFeed();
  const [names, setNames] = useState<Readonly<Record<string, string>>>({});
  const [tabs, setTabs] = useState<TabsState>(NO_TABS);
  const [period, setPeriod] = useState<Period>('7d');
  const [projectGone, setProjectGone] = useState(false);
  const [views, setViews] = useState<Readonly<Record<string, BoardView>>>({});
  // The overview only shows whole-minute figures (counts, a period cutoff); the seconds live in the kanban.
  // Its clock runs only while it is on show, and re-samples when shown again.
  const now = useNow(clock, 60, active && tabs.active === null);

  // Leaving the app tab keeps the open project tabs and the one on show, as a browser would;
  // only the transient notices go.
  useOnDeactivate(active, () => {
    setProjectGone(false);
    dismissProblem();
  });

  // Names can change on the Projects tab; read on mount and again when this tab is shown again.
  useEffect(() => {
    let live = true;
    window.devteam.projectNames().then(
      (each) => {
        if (live) setNames(each);
      },
      () => undefined, // the board falls back to directory names
    );
    return () => {
      live = false;
    };
  }, [active]);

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
    setViews((each) => Object.fromEntries(Object.entries(each).filter(([id]) => open.has(id))));
    if (pruned.closedActive) setProjectGone(true);
  }, [tabs, projectsById, loadFailed, feed.status]);

  const activeProject = tabs.active === null ? undefined : openProjects.find((each) => each.project_id === tabs.active);
  const activeView: BoardView = activeProject === undefined ? 'board' : (views[activeProject.project_id] ?? 'board');
  const setView = (projectId: string, view: BoardView) => setViews((each) => ({ ...each, [projectId]: view }));
  const forgetView = (projectId: string) =>
    setViews((each) => {
      if (!(projectId in each)) return each;
      return Object.fromEntries(Object.entries(each).filter(([id]) => id !== projectId));
    });
  const showOverview = () => {
    setProjectGone(false);
    setTabs((each) => ({ ...each, active: null }));
  };
  const overviewShown = activeProject === undefined;
  const overviewBack = onBack === undefined ? undefined : { to: backTo ?? t('shell.tab.projects'), onBack };

  // One page header on screen at a time: the overview draws its own, each project board its own.
  return (
    <div className={`flex flex-col gap-4 ${activeView === 'canvas' ? 'min-h-0 flex-1' : ''}`}>
      {loadFailed ? null : (
        <BoardTabs
          tabs={openProjects.map((each) => ({ id: each.project_id, name: boardProjectName(each, shownNames) }))}
          active={tabs.active}
          onSelect={(id) => {
            setProjectGone(false);
            setTabs((each) => (id === null ? { ...each, active: null } : openTab(each, id)));
          }}
          onClose={(id) => {
            setTabs((each) => closeTab(each, id));
            forgetView(id);
          }}
          onMove={(id, toIndex) => setTabs((each) => moveTab(each, id, toIndex))}
        />
      )}
      <div
        role={loadFailed ? undefined : 'tabpanel'}
        id={panelId(null)}
        aria-labelledby={loadFailed ? undefined : tabId(null)}
        hidden={!overviewShown}
      >
        {overviewShown ? (
          <PageLayout
            back={overviewBack}
            trail={[{ label: t('board.heading') }]}
            description={t('board.lead')}
            actions={<BoardControls period={period} onPeriodChange={setPeriod} />}
          >
            <BoardNotices />
            {loadFailed ? null : (
              <>
                {projectGone ? (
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
              </>
            )}
          </PageLayout>
        ) : null}
      </div>
      {openProjects.map((each) => {
        const shown = tabs.active === each.project_id;
        // Every open board stays mounted so its filters survive switching tabs; only the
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
            <TabScope tabId={each.project_id}>
              <ProjectBoard
                projectId={each.project_id}
                view={views[each.project_id] ?? 'board'}
                onViewChange={(view) => setView(each.project_id, view)}
                name={boardProjectName(each, shownNames)}
                active={active && shown}
                clock={clock}
                period={period}
                onPeriodChange={setPeriod}
                parent={{ label: t('board.heading'), onSelect: showOverview }}
                back={{ to: t('board.tabs.overview'), onBack: showOverview }}
                description={t('board.lead')}
                keepProblemOnLeave
              />
            </TabScope>
          </div>
        );
      })}
    </div>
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
