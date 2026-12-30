import { createContext, useCallback, useContext, useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from 'react';

import type {
  OperationResult,
  WorkflowDefinition,
  WorkflowHistoryEntry,
  WorkflowList,
  WorkflowQueueEntry,
  WorkflowRunAgainAnswer,
  WorkflowRunRef,
  WorkflowSnapshot,
} from '../../shared/api.js';
import { sectionTabId, type SectionId } from '../../shared/navigationState.js';
import type { Provider } from '../../shared/providers.js';
import { basename } from '../screens/ProjectRow.js';
import { useT } from '../i18n/LanguageProvider.js';
import { useWorkflowRuns } from '../newProject/useWorkflowRuns.js';
import { toastInfo, toastRefusal } from '../toasts.js';
import { useOperation } from '../useOperation.js';
import {
  buildCards,
  endToneOf,
  isWaitingSnapshot,
  labelOf,
  runKey,
  stabilizeCards,
  takenLabels,
  uniqueLabel,
  type RunCardModel,
  type UnseenRun,
} from './runsModel.js';
import { NO_TABS, runStatusOf, sameRun, useTaskPages, type IntakePage, type RunPage, type RunSummary, type TaskPage, type TaskTabs } from './useTaskPages.js';
import type { FlowView } from '../newProject/flowView.js';

/** A position in the shell (ADR-0124): a tab, `null` being All projects, and its section. */
export interface ShellPlace {
  readonly tabId: string | null;
  readonly section: SectionId;
  /** A new visit to the section, not a way back to it. */
  readonly opening?: true;
}

/** Where the shell starts, and where a way back to a closed tab leads. */
export const HOME_PLACE: ShellPlace = { tabId: null, section: 'projects' };

/** The Runs tab: the list of every run. A run's detail has a tab of its own. */
export const RUNS_PLACE: ShellPlace = { tabId: sectionTabId('runs'), section: 'runs' };

export interface IntakePrefill {
  readonly answer: Extract<WorkflowRunAgainAnswer, { ok: true }>;
}

export interface DirectoryEntry {
  readonly id: string;
  readonly path: string;
  readonly name: string;
}

export interface RunsContextValue {
  readonly workflows: OperationResult<WorkflowList> | null;
  readonly tools: OperationResult<WorkflowList> | null;
  readonly definitions: readonly WorkflowDefinition[];
  /** What the installed CLI can do (ADR-0094); `[]` for an older one or while unknown. */
  readonly features: readonly string[];
  readonly reloadDefinitions: () => void;
  readonly runs: Readonly<Record<string, WorkflowSnapshot>>;
  readonly queue: readonly WorkflowQueueEntry[];
  /** Every run the surface shows, in the order of S5. */
  readonly cards: readonly RunCardModel[];
  /** Follow a run and remember how it started. */
  readonly adoptRun: (snapshot: WorkflowSnapshot, provider?: Provider) => void;
  /** The folder a run waits in is released: the card goes, the project is free for the queue. */
  readonly stopWaiting: (path: string) => Promise<void>;
  readonly dismiss: (card: RunCardModel) => void;
  readonly removeFromQueue: (id: string) => Promise<void>;
  readonly retryQueued: (id: string) => Promise<void>;
  /** The intakes and runs open in tabs of their own, by tab id. */
  readonly pages: Readonly<Record<string, TaskPage>>;
  /** Shows the run in its own tab, opening one when it has none. */
  readonly openDetail: (target: { readonly path: string; readonly workflow?: string | null; readonly runId?: string | null; readonly entry?: WorkflowHistoryEntry | null }) => void;
  /** Keeps what a run's tab shows about it, and ties the tab to the run id once there is one. */
  readonly describeRun: (tabId: string, summary: RunSummary, runId: string | null) => void;
  /** Closes the run's tab, shows the panel and returns to where the run was opened from; the run keeps going. */
  readonly minimize: (tabId: string) => void;
  /** The shell closed this tab: its page goes; a way back to it leads to All projects. */
  readonly dropTab: (tabId: string) => void;
  readonly resumeRun: (path: string, workflow?: string, runId?: string) => Promise<void>;
  readonly runAgain: (ref: WorkflowRunRef) => Promise<void>;
  /** Opens the intake's tab, or shows the one already open for it. */
  readonly requestIntake: (view: FlowView, prefill?: IntakePrefill) => void;
  /** The intake's tab turns into the tab of the run it started, unless it was filled again since (`revision`). */
  readonly startFromIntake: (tabId: string, revision: number, snapshot: WorkflowSnapshot, provider?: Provider) => void;
  /** The intake's run joined a busy project's queue: its tab closes and the panel shows the card. */
  readonly queuedFromIntake: (tabId: string, revision: number, entry: WorkflowQueueEntry) => void;
  /** Whether the intake holds work that filling it again would discard. */
  readonly holdIntake: (tabId: string, held: boolean) => void;
  /** Run again reached an open intake that holds work: the shell asks before replacing it. */
  readonly replaceRequest: { readonly tabId: string; readonly view: FlowView } | null;
  readonly confirmReplace: () => void;
  readonly cancelReplace: () => void;
  /** Navigation of the shell. */
  readonly navigate: (place: ShellPlace) => void;
  readonly place: ShellPlace;
  readonly openProject: (projectId: string) => void;
  /** A run detail's "View in the project library": opens the project, then its Library tab at that run's files. */
  readonly openLibrary: (projectId: string, runId: string | null) => void;
  /** The last such request; the screen of the project it names takes it. `token` is new with every request. */
  readonly libraryRequest: { readonly projectId: string; readonly runId: string | null; readonly from: ShellPlace; readonly token: number } | null;
  /** The Library tab took the request; a later visit to the project must not replay it. */
  readonly clearLibraryRequest: () => void;
  /** The label with the repeated-label suffix applied (S14). */
  readonly uniqueLabel: (base: string) => string;
  /** The status-bar panel (step 6). */
  readonly dockOpen: boolean;
  readonly setDockOpen: (open: boolean) => void;
  /** Opens the panel once per run, without taking focus. */
  readonly autoOpenDock: (key: string) => void;
}

/**
 * The parts of the run state that change on their own beat get their own context, so a draft keystroke, an
 * announcement or a project-list reload does not re-render every card that reads the run state.
 */
export interface RunDraftsValue {
  readonly drafts: Readonly<Record<string, unknown>>;
  readonly setDraft: (key: string, value: unknown) => void;
  readonly clearDraft: (key: string) => void;
}

export interface RunNamesValue {
  readonly directory: readonly DirectoryEntry[];
  readonly publishDirectory: (entries: readonly DirectoryEntry[]) => void;
  readonly nameOf: (path: string, projectId?: string) => string;
}

/** The announcements still to be said, oldest first; each has its own nonce. Several can land in one render. */
export type RunAnnouncement = readonly { readonly text: string; readonly nonce: number }[];

const RunDraftsContext = createContext<RunDraftsValue | null>(null);
const RunNamesContext = createContext<RunNamesValue | null>(null);
const RunAnnouncementContext = createContext<RunAnnouncement>([]);

export function useRunDrafts(): RunDraftsValue {
  const value = useContext(RunDraftsContext);
  if (value === null) throw new Error('useRunDrafts needs a RunsProvider');
  return value;
}

export function useRunNames(): RunNamesValue {
  const value = useContext(RunNamesContext);
  if (value === null) throw new Error('useRunNames needs a RunsProvider');
  return value;
}

/** The latest state change to say through the one polite live region, once. */
export function useRunAnnouncement(): RunAnnouncement {
  return useContext(RunAnnouncementContext);
}

const RunsContext = createContext<RunsContextValue | null>(null);

export function useRunsOptional(): RunsContextValue | null {
  return useContext(RunsContext);
}

export function useRuns(): RunsContextValue {
  const value = useContext(RunsContext);
  if (value === null) throw new Error('useRuns needs a RunsProvider');
  return value;
}

const NOOP = () => undefined;

/** How often, and how long apart, a queued run that started is looked for when the folder still shows the blocker's end. */
const STALE_RETRIES = 6;
const STALE_RETRY_MS = 250;

/**
 * The app's one source of runs: live, waiting, queued, not started and finished-unseen, keyed by folder, queue id and
 * `run_id`. The surface in the status bar, the Runs tab and the Projects tab all read it, so a run keeps updating
 * whichever screen is open. The shell gives it the place on show and how to move to another.
 */
export function RunsProvider({
  children,
  place = HOME_PLACE,
  onNavigate = NOOP,
  onOpenProject = NOOP,
  taskTabs = NO_TABS,
}: {
  children: ReactNode;
  place?: ShellPlace;
  onNavigate?: (place: ShellPlace) => void;
  onOpenProject?: (projectId: string) => void;
  taskTabs?: TaskTabs;
}) {
  const t = useT();
  // By its fields: the shell may build a new object each render.
  const shownPlace = useMemo<ShellPlace>(() => ({ tabId: place.tabId, section: place.section }), [place.tabId, place.section]);
  const tRef = useRef(t);
  const placeRef = useRef(shownPlace);
  const navigateRef = useRef(onNavigate);
  const openProjectRef = useRef(onOpenProject);
  const closedTabs = useRef(new Set<string>());
  const reachable = useCallback((to: ShellPlace): ShellPlace => (to.tabId !== null && closedTabs.current.has(to.tabId) ? HOME_PLACE : to), []);
  const navigate = useCallback((to: ShellPlace) => navigateRef.current(reachable(to)), [reachable]);
  const [libraryRequest, setLibraryRequest] = useState<RunsContextValue['libraryRequest']>(null);
  const libraryToken = useRef(0);
  const openLibrary = useCallback((projectId: string, runId: string | null) => {
    libraryToken.current += 1;
    setLibraryRequest({ projectId, runId, from: placeRef.current, token: libraryToken.current });
    openProjectRef.current(projectId);
  }, []);
  const clearLibraryRequest = useCallback(() => setLibraryRequest(null), []);
  useLayoutEffect(() => {
    tRef.current = t;
    placeRef.current = shownPlace;
    navigateRef.current = onNavigate;
    openProjectRef.current = onOpenProject;
  });

  const workflowList = useOperation((): ReturnType<typeof window.devteam.workflowList> => window.devteam.workflowList());
  const toolList = useOperation((): ReturnType<typeof window.devteam.workflowList> => window.devteam.workflowList('tool'));
  const workflows = workflowList.state.phase === 'done' ? workflowList.state.result : null;
  const tools = toolList.state.phase === 'done' ? toolList.state.result : null;
  const definitions = useMemo(
    () => [...(workflows !== null && workflows.ok ? workflows.data.workflows : []), ...(tools !== null && tools.ok ? tools.data.workflows : [])],
    [workflows, tools],
  );
  const features = useMemo(() => {
    const first = [workflows, tools].find((result) => result !== null && result.ok);
    return first !== undefined && first !== null && first.ok ? (first.data.features ?? []) : [];
  }, [workflows, tools]);
  // `reload` of an operation is a new function every render: read through a ref so the context value stays still.
  const reloaders = useRef({ workflows: workflowList.reload, tools: toolList.reload });
  reloaders.current = { workflows: workflowList.reload, tools: toolList.reload };
  const reloadDefinitions = useCallback(() => {
    reloaders.current.workflows();
    reloaders.current.tools();
  }, []);

  const { runs, adopt } = useWorkflowRuns();
  const [queue, setQueue] = useState<readonly WorkflowQueueEntry[]>([]);
  const [unseen, setUnseen] = useState<readonly UnseenRun[]>([]);
  const [released, setReleased] = useState<ReadonlySet<string>>(new Set());
  const [seenAt, setSeenAt] = useState<Readonly<Record<string, number>>>({});
  const [providers, setProviders] = useState<Readonly<Record<string, string>>>({});
  const [replaceRequest, setReplaceState] = useState<RunsContextValue['replaceRequest']>(null);
  // Also read by a start that resolves later, through a callback from before the request.
  const replaceRef = useRef<RunsContextValue['replaceRequest']>(null);
  const setReplaceRequest = useCallback((next: RunsContextValue['replaceRequest']) => {
    replaceRef.current = next;
    setReplaceState(next);
  }, []);
  const [drafts, setDrafts] = useState<Readonly<Record<string, unknown>>>({});
  const [directory, setDirectory] = useState<readonly DirectoryEntry[]>([]);
  const [dockOpen, setDockOpen] = useState(false);
  const [announcement, setAnnouncement] = useState<RunAnnouncement>([]);
  const tabsRef = useRef(taskTabs);
  const { pages, pagesRef, put, remove, add } = useTaskPages(tabsRef);
  // Intakes holding work, by tab id.
  const held = useRef(new Set<string>());
  const definitionsRef = useRef(definitions);
  useLayoutEffect(() => {
    tabsRef.current = taskTabs;
    definitionsRef.current = definitions;
  });
  const setDraft = useCallback((key: string, value: unknown) => setDrafts((previous) => ({ ...previous, [key]: value })), []);
  const clearDraft = useCallback(
    (key: string) =>
      setDrafts((previous) => {
        if (!Object.hasOwn(previous, key)) return previous;
        const next = { ...previous };
        delete next[key];
        return next;
      }),
    [],
  );
  const fallbackLabel = t('runs.unnamed');

  const say = useCallback((text: string) => setAnnouncement((previous) => [...previous.slice(-19), { text, nonce: (previous.at(-1)?.nonce ?? 0) + 1 }]), []);

  // The queue: read once, then replaced by every broadcast.
  const previousQueue = useRef<readonly WorkflowQueueEntry[]>([]);
  // The retries that look for a queued run that started: stopped with the provider, so none adopts, says or toasts after it.
  const alive = useRef(true);
  const retryTimers = useRef(new Set<ReturnType<typeof setTimeout>>());
  useEffect(() => {
    alive.current = true;
    const timers = retryTimers.current;
    return () => {
      alive.current = false;
      for (const timer of timers) clearTimeout(timer);
      timers.clear();
    };
  }, []);
  const removedByUser = useRef(new Set<string>());
  useEffect(() => {
    let live = true;
    // Whichever answer arrives last wins: the first list is dropped once a broadcast has landed, since it is older.
    let broadcast = false;
    void window.devteam
      .workflowQueueList()
      .then((entries) => {
        if (live && !broadcast) setQueue(entries);
      })
      .catch(() => undefined);
    const unsubscribe = window.devteam.onWorkflowQueue((entries) => {
      broadcast = true;
      if (live) setQueue(entries);
    });
    return () => {
      live = false;
      unsubscribe();
    };
  }, []);

  const handled = useRef(new Set<string>());
  const runsRef = useRef(runs);
  useLayoutEffect(() => {
    runsRef.current = runs;
  });

  const adoptRun = useCallback(
    (snapshot: WorkflowSnapshot, provider?: Provider) => {
      const path = snapshot.projectPath;
      setSeenAt((previous) => (previous[path] !== undefined && snapshot.state === 'ended' ? previous : { ...previous, [path]: Date.now() }));
      if (provider !== undefined) setProviders((previous) => ({ ...previous, [path]: provider }));
      setReleased((previous) => {
        const key = runKey(snapshot);
        if (!previous.has(key)) return previous;
        const next = new Set(previous);
        next.delete(key);
        return next;
      });
      if (snapshot.state === 'ended') handled.current.add(endId(snapshot));
      void adopt(snapshot);
    },
    [adopt],
  );

  /** Where the user is, as a way back: a run's or an intake's own tab stands for the place it was opened from. */
  const wayBack = useCallback(
    (at: ShellPlace): ShellPlace => {
      const page = at.tabId === null ? undefined : pagesRef.current[at.tabId];
      if (page === undefined) return { tabId: at.tabId, section: at.section };
      return page.kind === 'run' ? page.target.from : page.returnPlace;
    },
    [pagesRef],
  );

  /** A run on show is no longer news: its finished-unseen card goes. */
  const markSeen = useCallback((path: string, runId: string | null) => {
    setUnseen((previous) => {
      const left = previous.filter((entry) => entry.snapshot.projectPath !== path || (runId !== null && entry.key !== runId && entry.snapshot.run_id !== runId));
      return left.length === previous.length ? previous : left;
    });
  }, []);

  const openDetailAt = useCallback(
    (origin: ShellPlace, target: Parameters<RunsContextValue['openDetail']>[0]) => {
      const at = reachable(origin);
      const session = runsRef.current[target.path];
      const runId = target.runId ?? null;
      const wanted = runId ?? session?.run_id ?? null;
      const live = session !== undefined && (wanted === null || session.run_id === null || session.run_id === wanted) ? session : undefined;
      const entry = target.entry ?? null;
      const found = Object.entries(pagesRef.current).find(([, page]) => page.kind === 'run' && sameRun(page.target, target.path, wanted));
      let tabId: string | null;
      if (found !== undefined) {
        const [id, page] = found as [string, RunPage];
        tabId = id;
        const fromRunTab = at.tabId !== null && pagesRef.current[at.tabId]?.kind === 'run';
        put(id, { ...page, target: { ...page.target, entry: entry ?? page.target.entry, from: fromRunTab ? page.target.from : wayBack(at) } });
      } else {
        const workflow = live?.workflow ?? target.workflow ?? entry?.workflow ?? null;
        tabId = add({
          kind: 'run',
          target: { path: target.path, workflow: target.workflow ?? null, runId, entry, from: wayBack(at) },
          label: live !== undefined ? labelOf(live, definitionsRef.current, fallbackLabel) : (entry?.label ?? null),
          workflow,
          status: live !== undefined ? runStatusOf(live) : null,
        });
      }
      if (tabId === null) return;
      markSeen(target.path, runId);
      navigate({ tabId, section: 'runs' });
    },
    [add, fallbackLabel, markSeen, navigate, pagesRef, put, reachable, wayBack],
  );
  const openDetail = useCallback<RunsContextValue['openDetail']>((target) => openDetailAt(placeRef.current, target), [openDetailAt]);

  const describeRun = useCallback<RunsContextValue['describeRun']>(
    (tabId, summary, runId) => {
      const page = pagesRef.current[tabId];
      if (page?.kind !== 'run') return;
      const pinned = page.target.runId ?? runId;
      if (page.label === summary.label && page.workflow === summary.workflow && page.status === summary.status && page.target.runId === pinned) return;
      put(tabId, { ...page, ...summary, target: pinned === page.target.runId ? page.target : { ...page.target, runId: pinned } });
    },
    [pagesRef, put],
  );

  // A run's tab brought on show, by the strip as much as by a button.
  const shownPage = shownPlace.tabId === null ? undefined : pages[shownPlace.tabId];
  const shownRun = shownPage?.kind === 'run' ? shownPage.target : undefined;
  useEffect(() => {
    if (shownRun !== undefined) markSeen(shownRun.path, shownRun.runId);
  }, [shownPlace.tabId, shownRun?.path, shownRun?.runId, markSeen]);

  const dropTab = useCallback(
    (tabId: string) => {
      const page = pagesRef.current[tabId];
      if (page?.kind === 'intake') clearDraft(page.view.workflow);
      held.current.delete(tabId);
      if (replaceRef.current?.tabId === tabId) setReplaceRequest(null);
      remove(tabId);
      // A section tab's id comes back when the section is opened again, so it is never remembered as closed.
      if (!tabId.startsWith('section-')) closedTabs.current.add(tabId);
    },
    [clearDraft, pagesRef, remove, setReplaceRequest],
  );
  const autoOpened = useRef(new Set<string>());
  const autoOpenDock = useCallback((key: string) => {
    if (autoOpened.current.has(key)) return;
    autoOpened.current.add(key);
    setDockOpen(true);
  }, []);

  // Ends and waits: one toast and one announcement each, an unseen card when its detail was not on screen.
  useEffect(() => {
    for (const snapshot of Object.values(runs)) {
      if (snapshot.state !== 'ended') continue;
      const waiting = isWaitingSnapshot(snapshot);
      const id = waiting ? waitId(snapshot) : endId(snapshot);
      if (handled.current.has(id)) continue;
      handled.current.add(id);
      const label = labelOf(snapshot, definitionsRef.current, fallbackLabel);
      // Only the run on show counts as seen: one held by a tab in the background does not.
      const page = placeRef.current.tabId === null ? undefined : pagesRef.current[placeRef.current.tabId];
      const shown = page?.kind === 'run' && sameRun(page.target, snapshot.projectPath, snapshot.run_id);
      const tr = tRef.current;
      const open = () => openDetail({ path: snapshot.projectPath, workflow: snapshot.workflow, runId: snapshot.run_id });
      if (waiting) {
        say(tr('runs.surface.live.waiting', { label }));
        continue;
      }
      const tone = endToneOf(snapshot);
      if (tone === null || tone === 'interrupted') continue;
      say(tr(tone === 'completed' ? 'runs.surface.live.completed' : tone === 'failed' ? 'runs.surface.live.failed' : 'runs.surface.live.cancelled', { label }));
      if (shown) continue;
      setUnseen((previous) => [{ key: runKey(snapshot), snapshot, endedAt: Date.now() }, ...previous.filter((entry) => entry.key !== runKey(snapshot))]);
      const message = tr(tone === 'completed' ? 'runs.toast.completed' : tone === 'failed' ? 'runs.toast.failed' : 'runs.toast.cancelled', { label });
      const action = { label: tr(tone === 'completed' ? 'runs.toast.viewResult' : 'runs.toast.viewWhatHappened'), onClick: open };
      if (tone === 'failed') toastRefusal(message, '', ['run-end', runKey(snapshot)].join('-'), action);
      else toastInfo(message, ['run-end', runKey(snapshot)].join('-'), action);
    }
  }, [runs, say, openDetail, fallbackLabel]);

  // A queued run that left the queue by starting: follow it. One the user removed, or a retry that failed, is not a start.
  useEffect(() => {
    const before = previousQueue.current;
    previousQueue.current = queue;
    const tr = tRef.current;
    for (const entry of before) {
      const now = queue.find((candidate) => candidate.id === entry.id);
      if (now === undefined) {
        if (removedByUser.current.delete(entry.id)) continue;
        // The folder's snapshot may still be the blocker's ended run for a moment after the entry left the queue: an ended
        // snapshot under another label is not this run, so it is read again a few times before giving up.
        const follow = (attempt: number) => {
          if (!alive.current) return;
          void window.devteam
            .workflowSnapshot(entry.projectPath)
            .then((snapshot) => {
              if (!alive.current) return;
              if (snapshot === null || (snapshot.state === 'ended' && snapshot.label !== entry.label)) {
                if (attempt < STALE_RETRIES) retryTimers.current.add(setTimeout(() => follow(attempt + 1), STALE_RETRY_MS));
                return;
              }
              adoptRun(snapshot, entry.provider);
              say(tr('runs.surface.live.started', { label: entry.label }));
              toastInfo(tr('runs.toast.started', { label: entry.label }), ['run-started', entry.id].join('-'));
            })
            .catch(() => undefined);
        };
        follow(0);
      } else if (now.state === 'not-started' && entry.state === 'queued') {
        const reason = now.problem?.message ?? tr('runs.card.notStartedFallback');
        say(tr('runs.surface.live.notStarted', { label: now.label, reason }));
      }
    }
  }, [queue, adoptRun, say]);

  const stopWaiting = useCallback(async (path: string) => {
    const tr = tRef.current;
    const snapshot = runsRef.current[path];
    try {
      const answer = await window.devteam.workflowStop(path);
      if (!answer.ok) {
        toastRefusal(tr('runs.toast.releaseRefused'), answer.message, 'run-release');
        return;
      }
    } catch (error) {
      toastRefusal(tr('runs.toast.releaseRefused'), String(error), 'run-release');
      return;
    }
    // Main sends no release event, so the waiting state is cleared here.
    if (snapshot !== undefined) setReleased((previous) => new Set(previous).add(runKey(snapshot)));
  }, []);

  const dismiss = useCallback(
    (card: RunCardModel) => {
      if (card.state === 'unseen') setUnseen((previous) => previous.filter((entry) => entry.key !== card.key));
      else if (card.state === 'waiting') void stopWaiting(card.path);
    },
    [stopWaiting],
  );

  const removeFromQueue = useCallback(async (id: string) => {
    const tr = tRef.current;
    removedByUser.current.add(id);
    try {
      const answer = await window.devteam.workflowQueueRemove(id);
      if (!answer.ok) {
        removedByUser.current.delete(id);
        toastRefusal(tr('runs.toast.removeRefused'), answer.message, 'queue-remove');
      }
    } catch (error) {
      removedByUser.current.delete(id);
      toastRefusal(tr('runs.toast.removeRefused'), String(error), 'queue-remove');
    }
  }, []);

  const retryQueued = useCallback(async (id: string) => {
    const tr = tRef.current;
    try {
      const answer = await window.devteam.workflowQueueRetry(id);
      if (!answer.ok) toastRefusal(tr('runs.toast.retryRefused'), answer.message, 'queue-retry');
    } catch (error) {
      toastRefusal(tr('runs.toast.retryRefused'), String(error), 'queue-retry');
    }
  }, []);

  const resumeRun = useCallback(
    async (path: string, workflow?: string, runId?: string) => {
      const tr = tRef.current;
      // The tab that asked keeps the detail, even if another one is on show when the run starts.
      const origin = placeRef.current;
      try {
        const answer = await window.devteam.workflowResume(path, workflow, runId);
        if (answer.started) {
          adoptRun(answer.snapshot);
          openDetailAt(origin, { path, workflow: answer.snapshot.workflow, runId: answer.snapshot.run_id });
        } else if (answer.queued === true) {
          toastInfo(tr('runs.toast.queued', { label: answer.entry.label }), ['run-queued', answer.entry.id].join('-'));
        } else toastRefusal(tr('runs.detail.resumeRefused'), answer.message, 'workflow-resume');
      } catch (error) {
        toastRefusal(tr('runs.detail.resumeRefused'), String(error), 'workflow-resume');
      }
    },
    [adoptRun, openDetailAt],
  );

  /** Fills an open intake with another view; it starts over from it. */
  const refill = useCallback(
    (tabId: string, view: FlowView) => {
      const page = pagesRef.current[tabId];
      if (page?.kind !== 'intake') return;
      clearDraft(view.workflow);
      held.current.delete(tabId);
      put(tabId, { ...page, view, revision: page.revision + 1 });
    },
    [clearDraft, pagesRef, put],
  );

  const openIntake = useCallback(
    (view: FlowView, returnPlace: ShellPlace) => {
      const tabId = add({ kind: 'intake', view, returnPlace, revision: 0 });
      if (tabId !== null) navigate({ tabId, section: 'projects' });
    },
    [add, navigate],
  );

  /** The intake asked about stopped being a form: nothing is left to lose, so Run again gets a new one. */
  const settleReplace = useCallback(
    (request: RunsContextValue['replaceRequest'], tabId: string, returnPlace: ShellPlace) => {
      if (request?.tabId !== tabId) return;
      setReplaceRequest(null);
      clearDraft(request.view.workflow);
      openIntake(request.view, returnPlace);
    },
    [clearDraft, openIntake, setReplaceRequest],
  );

  const requestIntake = useCallback<RunsContextValue['requestIntake']>(
    (requested, prefill) => {
      const view = prefill !== undefined && requested.kind === 'tool-intake' ? { ...requested, prefill } : requested;
      const found = Object.entries(pagesRef.current).find(([, page]) => page.kind === 'intake' && page.view.kind === view.kind && page.view.workflow === view.workflow);
      if (found === undefined) {
        openIntake(view, wayBack(reachable(placeRef.current)));
        return;
      }
      const [tabId, page] = found as [string, IntakePage];
      navigate({ tabId, section: 'projects' });
      const changes =
        prefill !== undefined ||
        (view.kind === 'tool-intake' && view.projectId !== undefined && !(page.view.kind === 'tool-intake' && page.view.projectId === view.projectId));
      if (!changes) return;
      if (held.current.has(tabId)) setReplaceRequest({ tabId, view });
      else refill(tabId, view);
    },
    [add, navigate, pagesRef, reachable, refill, wayBack],
  );

  const holdIntake = useCallback((tabId: string, holds: boolean) => {
    if (holds) held.current.add(tabId);
    else held.current.delete(tabId);
  }, []);
  const confirmReplace = useCallback(() => {
    if (replaceRequest !== null) refill(replaceRequest.tabId, replaceRequest.view);
    setReplaceRequest(null);
  }, [refill, replaceRequest]);
  const cancelReplace = useCallback(() => setReplaceRequest(null), []);

  const startFromIntake = useCallback<RunsContextValue['startFromIntake']>(
    (tabId, revision, snapshot, provider) => {
      adoptRun(snapshot, provider);
      const page = pagesRef.current[tabId];
      // The tab was closed, or its form filled again, while the run was starting: it runs, and the panel shows it.
      if (page?.kind !== 'intake' || page.revision !== revision) return;
      held.current.delete(tabId);
      put(tabId, {
        kind: 'run',
        target: { path: snapshot.projectPath, workflow: snapshot.workflow, runId: snapshot.run_id, entry: null, from: page.returnPlace },
        label: labelOf(snapshot, definitionsRef.current, fallbackLabel),
        workflow: snapshot.workflow,
        status: runStatusOf(snapshot),
      });
      tabsRef.current.setSection(tabId, 'runs');
      if (placeRef.current.tabId === tabId) navigate({ tabId, section: 'runs' });
      settleReplace(replaceRef.current, tabId, page.returnPlace);
    },
    [adoptRun, fallbackLabel, navigate, pagesRef, put, settleReplace],
  );

  const closeTask = useCallback(
    (tabId: string) => {
      dropTab(tabId);
      tabsRef.current.close(tabId);
    },
    [dropTab],
  );

  const queuedFromIntake = useCallback<RunsContextValue['queuedFromIntake']>(
    (tabId, revision, entry) => {
      const page = pagesRef.current[tabId];
      // A form filled again while this start was in flight stays open.
      if (page?.kind === 'intake' && page.revision === revision) {
        const onShow = placeRef.current.tabId === tabId;
        const asked = replaceRef.current;
        closeTask(tabId);
        if (onShow) navigate(page.returnPlace);
        settleReplace(asked, tabId, page.returnPlace);
      }
      const tr = tRef.current;
      toastInfo(tr('runs.toast.queued', { label: entry.label }), ['run-queued', entry.id].join('-'), { label: tr('runs.toast.see'), onClick: () => setDockOpen(true) });
      autoOpenDock(entry.id);
    },
    [autoOpenDock, closeTask, navigate, pagesRef, settleReplace],
  );

  const minimize = useCallback(
    (tabId: string) => {
      const page = pagesRef.current[tabId];
      if (page?.kind !== 'run') return;
      closeTask(tabId);
      navigate(page.target.from);
      const snapshot = runsRef.current[page.target.path];
      autoOpenDock(snapshot === undefined ? page.target.path : runKey(snapshot));
    },
    [autoOpenDock, closeTask, navigate, pagesRef],
  );

  const runAgain = useCallback(
    async (ref: WorkflowRunRef) => {
      const tr = tRef.current;
      try {
        const answer = await window.devteam.workflowRunAgainInputs(ref);
        if (!answer.ok) {
          toastRefusal(tr('runs.detail.runAgainRefused'), answer.message, 'run-again');
          return;
        }
        requestIntake(
          { kind: 'tool-intake', workflow: answer.workflow, ...(answer.destination === 'project' && answer.projectId !== null ? { projectId: answer.projectId } : {}), ...(answer.provider !== null ? { provider: answer.provider } : {}) },
          { answer },
        );
      } catch (error) {
        toastRefusal(tr('runs.detail.runAgainRefused'), String(error), 'run-again');
      }
    },
    [requestIntake],
  );

  const publishDirectory = useCallback((entries: readonly DirectoryEntry[]) => {
    setDirectory((previous) => (previous.length === entries.length && previous.every((entry, index) => entry.id === entries[index]?.id && entry.name === entries[index]?.name && entry.path === entries[index]?.path) ? previous : entries));
  }, []);
  const nameOf = useCallback(
    (path: string, projectId?: string) => directory.find((entry) => (projectId !== undefined ? entry.id === projectId : entry.path === path))?.name ?? basename(path),
    [directory],
  );

  // A card that did not change stays the same object: the memoized cards are not drawn again for another run's event.
  const keptCards = useRef<readonly RunCardModel[]>([]);
  const cards = useMemo(() => {
    keptCards.current = stabilizeCards(keptCards.current, buildCards({ runs, queue, unseen, released, definitions, fallbackLabel, seenAt, providers }));
    return keptCards.current;
  }, [runs, queue, unseen, released, definitions, fallbackLabel, seenAt, providers]);
  const unique = useCallback((base: string) => uniqueLabel(base, takenLabels(cards)), [cards]);

  const value = useMemo<RunsContextValue>(
    () => ({
      workflows,
      tools,
      definitions,
      features,
      reloadDefinitions,
      runs,
      queue,
      cards,
      adoptRun,
      stopWaiting,
      dismiss,
      removeFromQueue,
      retryQueued,
      pages,
      openDetail,
      describeRun,
      minimize,
      dropTab,
      resumeRun,
      runAgain,
      requestIntake,
      startFromIntake,
      queuedFromIntake,
      holdIntake,
      replaceRequest,
      confirmReplace,
      cancelReplace,
      navigate,
      place: shownPlace,
      openProject: (projectId: string) => openProjectRef.current(projectId),
      openLibrary,
      libraryRequest,
      clearLibraryRequest,
      uniqueLabel: unique,
      dockOpen,
      setDockOpen,
      autoOpenDock,
    }),
    [workflows, tools, definitions, features, reloadDefinitions, runs, queue, cards, adoptRun, stopWaiting, dismiss, removeFromQueue, retryQueued, pages, openDetail, describeRun, minimize, dropTab, resumeRun, runAgain, requestIntake, startFromIntake, queuedFromIntake, holdIntake, replaceRequest, confirmReplace, cancelReplace, navigate, shownPlace, unique, openLibrary, libraryRequest, clearLibraryRequest, dockOpen, autoOpenDock],
  );

  const draftsValue = useMemo(() => ({ drafts, setDraft, clearDraft }), [drafts, setDraft, clearDraft]);
  const namesValue = useMemo(() => ({ directory, publishDirectory, nameOf }), [directory, publishDirectory, nameOf]);
  return (
    <RunsContext.Provider value={value}>
      <RunDraftsContext.Provider value={draftsValue}>
        <RunNamesContext.Provider value={namesValue}>
          <RunAnnouncementContext.Provider value={announcement}>{children}</RunAnnouncementContext.Provider>
        </RunNamesContext.Provider>
      </RunDraftsContext.Provider>
    </RunsContext.Provider>
  );
}

const endId = (snapshot: WorkflowSnapshot): string => [runKey(snapshot), 'end', snapshot.end?.reason ?? ''].join('|');
const waitId = (snapshot: WorkflowSnapshot): string => [runKey(snapshot), 'wait', snapshot.approval?.step ?? ''].join('|');

/** The provider for a screen rendered on its own (a test, a storybook): the shell's provider is used when there is one. */
export function EnsureRuns({ children }: { children: ReactNode }) {
  const existing = useRunsOptional();
  return existing === null ? <RunsProvider>{children}</RunsProvider> : <>{children}</>;
}
