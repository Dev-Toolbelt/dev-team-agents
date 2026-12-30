/**
 * The workspace tabs in memory (ADR-0124), on top of the pure model in `workspaceTabs.ts`. State is
 * read through a ref so several changes in one event compose, and an opened tab's id is known at once.
 */
import { createContext, useCallback, useContext, useMemo, useRef, useState, type ReactNode } from 'react';

import {
  MAX_NAVIGATION_TABS,
  sectionTabId,
  type BoardView,
  type ClearedMarks,
  type GlobalSectionId,
  type NavigationState,
  type OutlinePatch,
  type ProjectNavigationTab,
  type SectionId,
} from '../../shared/navigationState.js';
import { useT } from '../i18n/LanguageProvider.js';
import { toastRefusal } from '../toasts.js';
import { useRestoredNavigation, useSaveNavigation } from './navigationStorage.js';
import * as tabsModel from './workspaceTabs.js';

export interface RunsFilter {
  readonly project: string;
  readonly nonce: number;
}

export interface Workspace {
  readonly state: NavigationState;
  /** The state as of the last change, for callers that run several in one event. */
  readonly read: () => NavigationState;
  /** A new tab for the project. `null` when the tab limit refused it, which the user is told. */
  readonly open: (projectId: string) => string | null;
  /** The project's tab, in whatever section it is on, else a new one. */
  readonly openOrFocus: (projectId: string) => string | null;
  /** A new tab for the project beside another tab. `null` when the tab limit refused it. */
  readonly openBeside: (projectId: string, anchorId: string, side: 'left' | 'right') => string | null;
  /** A copy of a project tab to its right. `null` when the tab limit refused it. */
  readonly duplicate: (tabId: string) => string | null;
  /**
   * The section's own tab, opened when there is none. `fresh` is a new visit from another tab, which
   * decides what the Runs history starts filtered by.
   */
  readonly openSection: (section: GlobalSectionId, fresh?: boolean) => void;
  /** The tab of an intake or a run. `false` when the tab limit refused it, which the user is told. */
  readonly openTask: (tabId: string, section: 'projects' | 'runs') => boolean;
  readonly setTaskSection: (tabId: string, section: 'projects' | 'runs') => void;
  /** The project the Runs history was last asked to show (`all` for every one); `nonce` is new each time. */
  readonly runsFilter: RunsFilter | null;
  readonly focus: (tabId: string | null) => void;
  readonly setSection: (tabId: string, section: SectionId) => void;
  readonly setPinned: (tabId: string, pinned: boolean) => void;
  /** Closes every other unpinned tab. */
  readonly closeOthers: (tabId: string) => void;
  readonly setBoardView: (tabId: string, view: BoardView) => void;
  readonly setSidebarCollapsed: (collapsed: boolean) => void;
  readonly setOutline: (patch: OutlinePatch) => void;
  /** Hides these canvas sessions of the project until they have activity past their mark. */
  readonly clearSessions: (projectId: string, marks: ClearedMarks) => void;
  readonly restoreSessions: (projectId: string, sessionIds: readonly string[]) => void;
  readonly retarget: (tabId: string, projectId: string) => void;
  readonly close: (tabId: string) => void;
  readonly move: (tabId: string, toIndex: number) => void;
  /** Only with the ids of a project list that was read successfully. */
  readonly prune: (present: ReadonlySet<string>) => { readonly closed: readonly ProjectNavigationTab[]; readonly closedActive: boolean };
  /** No tab stays on Account once the account is locked. */
  readonly leaveAccount: () => void;
  /**
   * The Docker warnings dismissed, by project: the list that was dismissed. Held only while a tab of
   * the project is open, and never saved.
   */
  readonly dismissedWarnings: Readonly<Record<string, string>>;
  /** `null` forgets the dismissal. */
  readonly dismissWarnings: (projectId: string, warnings: string | null) => void;
  /** How many times each project's preferences were saved from this window. */
  readonly savedPreferences: Readonly<Record<string, number>>;
  /** Returns the new count, so the tab that saved does not reload twice. */
  readonly notePreferencesSaved: (projectId: string) => number;
}

const WorkspaceContext = createContext<Workspace | null>(null);

/** For a screen that also renders on its own, outside the workspace. */
export function useWorkspaceOptional(): Workspace | null {
  return useContext(WorkspaceContext);
}

export function useWorkspace(): Workspace {
  const value = useContext(WorkspaceContext);
  if (value === null) throw new Error('useWorkspace needs a WorkspaceProvider');
  return value;
}

/**
 * Without `initialState` the saved tabs are restored first, and nothing is drawn until they are:
 * a page that mounted before would stay mounted behind the restored one.
 */
export function WorkspaceProvider({ children, initialState }: { children: ReactNode; initialState?: NavigationState }) {
  const restored = useRestoredNavigation(initialState);
  return restored === null ? null : <RestoredWorkspace initialState={restored}>{children}</RestoredWorkspace>;
}

function RestoredWorkspace({ children, initialState }: { children: ReactNode; initialState: NavigationState }) {
  const t = useT();
  const tRef = useRef(t);
  tRef.current = t;
  const [state, setState] = useState(initialState);
  const current = useRef(state);
  const save = useSaveNavigation();

  const [dismissedWarnings, setDismissedWarnings] = useState<Readonly<Record<string, string>>>({});
  const dismissWarnings = useCallback((projectId: string, warnings: string | null) => {
    setDismissedWarnings((previous) => {
      if (warnings !== null) return { ...previous, [projectId]: warnings };
      if (!Object.hasOwn(previous, projectId)) return previous;
      return Object.fromEntries(Object.entries(previous).filter(([id]) => id !== projectId));
    });
  }, []);

  const apply = useCallback(
    (change: (previous: NavigationState) => NavigationState) => {
      const next = change(current.current);
      if (next === current.current) return;
      current.current = next;
      setState(next);
      save(next);
      // A dismissal ends with the last tab of its project.
      setDismissedWarnings((dismissed) => {
        const kept = Object.entries(dismissed).filter(([id]) => next.tabs.some((tab) => tab.projectId === id));
        return kept.length === Object.keys(dismissed).length ? dismissed : Object.fromEntries(kept);
      });
    },
    [save],
  );

  const [runsFilter, setRunsFilter] = useState<RunsFilter | null>(null);
  const openSection = useCallback(
    (section: GlobalSectionId, fresh = false) => {
      const shown = tabsModel.activeTab(current.current);
      if (fresh && section === 'runs' && shown?.section !== 'runs') {
        setRunsFilter((previous) => ({ project: shown?.projectId ?? 'all', nonce: (previous?.nonce ?? 0) + 1 }));
      }
      apply((previous) => tabsModel.openSectionTab(previous, section));
    },
    [apply],
  );

  const read = useCallback(() => current.current, []);

  const opened = useCallback(
    (result: tabsModel.OpenTabResult): string | null => {
      if (!result.ok) {
        toastRefusal(tRef.current('nav.limit.title'), tRef.current('nav.limit.body', { max: MAX_NAVIGATION_TABS }), 'tab-limit');
        return null;
      }
      apply(() => result.state);
      return result.tabId;
    },
    [apply],
  );

  const open = useCallback((projectId: string) => opened(tabsModel.openTab(current.current, { id: crypto.randomUUID(), projectId })), [opened]);
  const openOrFocus = useCallback(
    (projectId: string) => opened(tabsModel.openOrFocusTab(current.current, { id: crypto.randomUUID(), projectId })),
    [opened],
  );

  const openBeside = useCallback<Workspace['openBeside']>(
    (projectId, anchorId, side) => opened(tabsModel.openTabBeside(current.current, { id: crypto.randomUUID(), projectId }, anchorId, side)),
    [opened],
  );
  const duplicate = useCallback((tabId: string) => opened(tabsModel.duplicateTab(current.current, tabId, crypto.randomUUID())), [opened]);

  const openTask = useCallback<Workspace['openTask']>((tabId, section) => opened(tabsModel.openTaskTab(current.current, tabId, section)) !== null, [opened]);

  const prune = useCallback<Workspace['prune']>(
    (present) => {
      const { state: next, closed, closedActive } = tabsModel.pruneTabs(current.current, present);
      apply(() => next);
      return { closed, closedActive };
    },
    [apply],
  );

  const [savedPreferences, setSavedPreferences] = useState<Readonly<Record<string, number>>>({});
  const saved = useRef(savedPreferences);
  const notePreferencesSaved = useCallback((projectId: string) => {
    const count = (saved.current[projectId] ?? 0) + 1;
    saved.current = { ...saved.current, [projectId]: count };
    setSavedPreferences(saved.current);
    return count;
  }, []);

  const actions = useMemo(
    () => ({
      focus: (tabId: string | null) => apply((previous) => tabsModel.focusTab(previous, tabId)),
      setSection: (tabId: string, section: SectionId) => apply((previous) => tabsModel.setSection(previous, tabId, section)),
      setTaskSection: (tabId: string, section: 'projects' | 'runs') => apply((previous) => tabsModel.setTaskSection(previous, tabId, section)),
      setPinned: (tabId: string, pinned: boolean) => apply((previous) => tabsModel.setPinned(previous, tabId, pinned)),
      closeOthers: (tabId: string) => apply((previous) => tabsModel.closeOtherTabs(previous, tabId)),
      setBoardView: (tabId: string, view: BoardView) => apply((previous) => tabsModel.setBoardView(previous, tabId, view)),
      setSidebarCollapsed: (collapsed: boolean) => apply((previous) => tabsModel.setSidebarCollapsed(previous, collapsed)),
      setOutline: (patch: OutlinePatch) => apply((previous) => tabsModel.setOutline(previous, patch)),
      clearSessions: (projectId: string, marks: ClearedMarks) => apply((previous) => tabsModel.clearSessions(previous, projectId, marks)),
      restoreSessions: (projectId: string, sessionIds: readonly string[]) =>
        apply((previous) => tabsModel.restoreSessions(previous, projectId, sessionIds)),
      retarget: (tabId: string, projectId: string) => apply((previous) => tabsModel.retargetTab(previous, tabId, projectId)),
      close: (tabId: string) => apply((previous) => tabsModel.closeTab(previous, tabId)),
      move: (tabId: string, toIndex: number) => apply((previous) => tabsModel.moveTab(previous, tabId, toIndex)),
      leaveAccount: () => apply((previous) => tabsModel.closeTab(previous, sectionTabId('account'))),
    }),
    [apply],
  );

  const value = useMemo<Workspace>(
    () => ({
      state,
      read,
      open,
      openOrFocus,
      openBeside,
      duplicate,
      openTask,
      openSection,
      runsFilter,
      prune,
      dismissedWarnings,
      dismissWarnings,
      savedPreferences,
      notePreferencesSaved,
      ...actions,
    }),
    [state, read, open, openOrFocus, openBeside, duplicate, openTask, openSection, runsFilter, prune, dismissedWarnings, dismissWarnings, savedPreferences, notePreferencesSaved, actions],
  );

  return <WorkspaceContext.Provider value={value}>{children}</WorkspaceContext.Provider>;
}
