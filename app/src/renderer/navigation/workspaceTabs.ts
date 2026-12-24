/**
 * The workspace tabs as plain data (ADR-0124), over the persisted {@link NavigationState}. A tab
 * has its own id, so one project may be open in several; the All projects tab is fixed, is not in
 * `tabs` and is addressed as `null`. Every function leaves its input alone and returns that same
 * value when nothing changes.
 */
import {
  DEFAULT_PROJECT_SECTION,
  MAX_NAVIGATION_TABS,
  isAllProjectsSection,
  isProjectSection,
  type BoardView,
  type NavigationState,
  type NavigationTab,
  type SectionId,
} from '../../shared/navigationState.js';

/** A refusal leaves the state as it was; `tab-limit` is the caller's cue to say so. */
export type OpenTabResult =
  | { readonly ok: true; readonly state: NavigationState; readonly tabId: string }
  | { readonly ok: false; readonly reason: 'tab-limit' };

/** The id comes from the caller and must not have been used by another tab. */
export interface NewTab {
  readonly id: string;
  readonly projectId: string;
}

/** The project tab on show, or `null` for the All projects tab. */
export function activeTab(state: NavigationState): NavigationTab | null {
  return state.tabs.find((tab) => tab.id === state.activeTabId) ?? null;
}

/** Appends a tab for the project, on the Board, and shows it. */
export function openTab(state: NavigationState, { id, projectId }: NewTab): OpenTabResult {
  if (state.tabs.length >= MAX_NAVIGATION_TABS) return { ok: false, reason: 'tab-limit' };
  const tab: NavigationTab = { id, projectId, section: DEFAULT_PROJECT_SECTION, boardView: 'board' };
  return { ok: true, state: { ...state, tabs: [...state.tabs, tab], activeTabId: id }, tabId: id };
}

/**
 * Shows a tab of the project, in whatever section it is on, else opens one. Of several, the one
 * already on show wins, else the first in the strip.
 */
export function openOrFocusTab(state: NavigationState, tab: NewTab): OpenTabResult {
  const shown = activeTab(state);
  const existing = shown?.projectId === tab.projectId ? shown : state.tabs.find((each) => each.projectId === tab.projectId);
  if (existing === undefined) return openTab(state, tab);
  return { ok: true, state: focusTab(state, existing.id), tabId: existing.id };
}

/** Puts a tab on show; `null` is the All projects tab. */
export function focusTab(state: NavigationState, tabId: string | null): NavigationState {
  if (tabId === state.activeTabId) return state;
  if (tabId !== null && !state.tabs.some((tab) => tab.id === tabId)) return state;
  return { ...state, activeTabId: tabId };
}

function updateTab(state: NavigationState, tabId: string, change: Partial<NavigationTab>): NavigationState {
  const current = state.tabs.find((tab) => tab.id === tabId);
  if (current === undefined) return state;
  const next = { ...current, ...change };
  if (next.projectId === current.projectId && next.section === current.section && next.boardView === current.boardView) return state;
  return { ...state, tabs: state.tabs.map((tab) => (tab === current ? next : tab)) };
}

/** Changes the project of a tab, keeping its section and Board view. */
export function retargetTab(state: NavigationState, tabId: string, projectId: string): NavigationState {
  return updateTab(state, tabId, { projectId });
}

/** A section the tab's scope does not have is ignored. */
export function setSection(state: NavigationState, tabId: string | null, section: SectionId): NavigationState {
  if (tabId !== null) return isProjectSection(section) ? updateTab(state, tabId, { section }) : state;
  if (!isAllProjectsSection(section) || section === state.allProjectsSection) return state;
  return { ...state, allProjectsSection: section };
}

export function setBoardView(state: NavigationState, tabId: string, boardView: BoardView): NavigationState {
  return updateTab(state, tabId, { boardView });
}

export function setSidebarCollapsed(state: NavigationState, sidebarCollapsed: boolean): NavigationState {
  return sidebarCollapsed === state.sidebarCollapsed ? state : { ...state, sidebarCollapsed };
}

/** Closing the tab on show moves to its right-hand neighbor, else its left-hand one, else All projects. */
export function closeTab(state: NavigationState, tabId: string): NavigationState {
  const index = state.tabs.findIndex((tab) => tab.id === tabId);
  if (index === -1) return state;
  const tabs = state.tabs.filter((tab) => tab.id !== tabId);
  if (state.activeTabId !== tabId) return { ...state, tabs };
  return { ...state, tabs, activeTabId: (tabs[index] ?? tabs[index - 1])?.id ?? null };
}

/** Moves a tab to `toIndex` among the project tabs (clamped), the others keeping their order. */
export function moveTab(state: NavigationState, tabId: string, toIndex: number): NavigationState {
  const from = state.tabs.findIndex((tab) => tab.id === tabId);
  const moved = state.tabs[from];
  if (moved === undefined) return state;
  const rest = state.tabs.filter((tab) => tab !== moved);
  const to = Math.max(0, Math.min(rest.length, Math.trunc(toIndex)));
  if (to === from) return state;
  return { ...state, tabs: [...rest.slice(0, to), moved, ...rest.slice(to)] };
}

/**
 * Closes every tab whose project is not in `present`, which must come from a project list that
 * succeeded. When the tab on show is among them, All projects is shown instead of a neighbor,
 * because the user did not choose to leave.
 */
export function pruneTabs(
  state: NavigationState,
  present: ReadonlySet<string>,
): { readonly state: NavigationState; readonly closed: readonly NavigationTab[]; readonly closedActive: boolean } {
  const closed = state.tabs.filter((tab) => !present.has(tab.projectId));
  if (closed.length === 0) return { state, closed, closedActive: false };
  const tabs = state.tabs.filter((tab) => present.has(tab.projectId));
  const closedActive = closed.some((tab) => tab.id === state.activeTabId);
  return { state: { ...state, tabs, activeTabId: closedActive ? null : state.activeTabId }, closed, closedActive };
}
