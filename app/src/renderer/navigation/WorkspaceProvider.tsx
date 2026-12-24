/**
 * The workspace tabs in memory (ADR-0124), on top of the pure model in `workspaceTabs.ts`. State is
 * read through a ref so several changes in one event compose, and an opened tab's id is known at once.
 */
import { createContext, useCallback, useContext, useMemo, useRef, useState, type ReactNode } from 'react';

import {
  DEFAULT_ALL_PROJECTS_SECTION,
  DEFAULT_PROJECT_SECTION,
  MAX_NAVIGATION_TABS,
  type BoardView,
  type NavigationState,
  type NavigationTab,
  type SectionId,
} from '../../shared/navigationState.js';
import { useT } from '../i18n/LanguageProvider.js';
import { toastRefusal } from '../toasts.js';
import { useRestoredNavigation, useSaveNavigation } from './navigationStorage.js';
import * as tabsModel from './workspaceTabs.js';

export interface Workspace {
  readonly state: NavigationState;
  /** The state as of the last change, for callers that run several in one event. */
  readonly read: () => NavigationState;
  /** A new tab for the project. `null` when the tab limit refused it, which the user is told. */
  readonly open: (projectId: string) => string | null;
  /** The project's tab, in whatever section it is on, else a new one. */
  readonly openOrFocus: (projectId: string) => string | null;
  readonly focus: (tabId: string | null) => void;
  readonly setSection: (tabId: string | null, section: SectionId) => void;
  readonly setBoardView: (tabId: string, view: BoardView) => void;
  readonly setSidebarCollapsed: (collapsed: boolean) => void;
  readonly retarget: (tabId: string, projectId: string) => void;
  readonly close: (tabId: string) => void;
  readonly move: (tabId: string, toIndex: number) => void;
  /** Only with the ids of a project list that was read successfully. */
  readonly prune: (present: ReadonlySet<string>) => { readonly closed: readonly NavigationTab[]; readonly closedActive: boolean };
  /** No tab stays on Account once the account is locked. */
  readonly leaveAccount: () => void;
  /** How many times each project's preferences were saved from this window. */
  readonly savedPreferences: Readonly<Record<string, number>>;
  /** Returns the new count, so the tab that saved does not reload twice. */
  readonly notePreferencesSaved: (projectId: string) => number;
}

const WorkspaceContext = createContext<Workspace | null>(null);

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

  const apply = useCallback(
    (change: (previous: NavigationState) => NavigationState) => {
      const next = change(current.current);
      if (next === current.current) return;
      current.current = next;
      setState(next);
      save(next);
    },
    [save],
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
      setSection: (tabId: string | null, section: SectionId) => apply((previous) => tabsModel.setSection(previous, tabId, section)),
      setBoardView: (tabId: string, view: BoardView) => apply((previous) => tabsModel.setBoardView(previous, tabId, view)),
      setSidebarCollapsed: (collapsed: boolean) => apply((previous) => tabsModel.setSidebarCollapsed(previous, collapsed)),
      retarget: (tabId: string, projectId: string) => apply((previous) => tabsModel.retargetTab(previous, tabId, projectId)),
      close: (tabId: string) => apply((previous) => tabsModel.closeTab(previous, tabId)),
      move: (tabId: string, toIndex: number) => apply((previous) => tabsModel.moveTab(previous, tabId, toIndex)),
      leaveAccount: () =>
        apply((previous) => {
          let next = previous;
          if (next.allProjectsSection === 'account') next = tabsModel.setSection(next, null, DEFAULT_ALL_PROJECTS_SECTION);
          for (const tab of next.tabs) {
            if (tab.section === 'account') next = tabsModel.setSection(next, tab.id, DEFAULT_PROJECT_SECTION);
          }
          return next;
        }),
    }),
    [apply],
  );

  const value = useMemo<Workspace>(
    () => ({ state, read, open, openOrFocus, prune, savedPreferences, notePreferencesSaved, ...actions }),
    [state, read, open, openOrFocus, prune, savedPreferences, notePreferencesSaved, actions],
  );

  return <WorkspaceContext.Provider value={value}>{children}</WorkspaceContext.Provider>;
}
