/**
 * The workspace tabs as plain data (ADR-0124), over the persisted {@link NavigationState}. A project
 * tab has its own id, so one project may be open in several; a global section has at most one tab;
 * the All projects tab is fixed, is not in `tabs` and is addressed as `null`. Pinned tabs stay
 * before the others. Every function leaves its input alone and returns that same value when nothing
 * changes.
 */
import {
  DEFAULT_PROJECT_SECTION,
  MAX_NAVIGATION_TABS,
  isProjectSection,
  normalizeOutline,
  sectionTabId,
  withClearedSessions,
  withoutClearedSessions,
  type BoardView,
  type ClearedMarks,
  type ClearedSessions,
  type GlobalSectionId,
  type NavigationState,
  type NavigationTab,
  type OutlinePatch,
  type ProjectNavigationTab,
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

/** The tab on show, or `null` for the All projects tab. */
export function activeTab(state: NavigationState): NavigationTab | null {
  return state.tabs.find((tab) => tab.id === state.activeTabId) ?? null;
}

const pinnedCount = (tabs: readonly NavigationTab[]) => tabs.filter((tab) => tab.pinned === true).length;

/** Project and task tabs share the limit; section tabs are bounded by the sections. */
const atLimit = (state: NavigationState) => state.tabs.filter((each) => each.projectId !== null || each.task === true).length >= MAX_NAVIGATION_TABS;

/** Puts a project tab at `index`, never among the pinned ones, and shows it. */
function insert(state: NavigationState, tab: ProjectNavigationTab, index: number): OpenTabResult {
  if (atLimit(state)) return { ok: false, reason: 'tab-limit' };
  const at = Math.max(pinnedCount(state.tabs), Math.min(state.tabs.length, index));
  const tabs = [...state.tabs.slice(0, at), tab, ...state.tabs.slice(at)];
  return { ok: true, state: { ...state, tabs, activeTabId: tab.id }, tabId: tab.id };
}

const fresh = ({ id, projectId }: NewTab): ProjectNavigationTab => ({ id, projectId, section: DEFAULT_PROJECT_SECTION, boardView: 'board' });

/** Appends a tab for the project, on its default section, and shows it. */
export function openTab(state: NavigationState, tab: NewTab): OpenTabResult {
  return insert(state, fresh(tab), state.tabs.length);
}

/** A new tab for the project beside `anchorId`; past the pinned tabs when the anchor is among them. */
export function openTabBeside(state: NavigationState, tab: NewTab, anchorId: string, side: 'left' | 'right'): OpenTabResult {
  const at = state.tabs.findIndex((each) => each.id === anchorId);
  if (at === -1) return openTab(state, tab);
  return insert(state, fresh(tab), side === 'left' ? at : at + 1);
}

/** A copy of a project tab (project, section, Board view; not the pin) to its right, on show. */
export function duplicateTab(state: NavigationState, tabId: string, id: string): OpenTabResult {
  const at = state.tabs.findIndex((each) => each.id === tabId);
  const source = state.tabs[at];
  if (source === undefined || source.projectId === null) return { ok: true, state, tabId };
  return insert(state, { id, projectId: source.projectId, section: source.section, boardView: source.boardView }, at + 1);
}

/** Shows the section's tab, opening it at the end when there is none. */
export function openSectionTab(state: NavigationState, section: GlobalSectionId): NavigationState {
  const id = sectionTabId(section);
  if (state.tabs.some((tab) => tab.id === id)) return focusTab(state, id);
  return { ...state, tabs: [...state.tabs, { id, projectId: null, section, boardView: 'board' }], activeTabId: id };
}

/** Appends the tab of an intake or a run and shows it. */
export function openTaskTab(state: NavigationState, id: string, section: 'projects' | 'runs'): OpenTabResult {
  if (atLimit(state)) return { ok: false, reason: 'tab-limit' };
  return { ok: true, state: { ...state, tabs: [...state.tabs, { id, projectId: null, section, boardView: 'board', task: true }], activeTabId: id }, tabId: id };
}

/** An intake's tab turns into its run's tab, in the same position. */
export function setTaskSection(state: NavigationState, tabId: string, section: 'projects' | 'runs'): NavigationState {
  const current = state.tabs.find((tab) => tab.id === tabId);
  if (current?.task !== true || current.section === section) return state;
  return { ...state, tabs: state.tabs.map((tab) => (tab === current ? { ...current, section } : tab)) };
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

function updateTab(state: NavigationState, tabId: string, change: Partial<ProjectNavigationTab>): NavigationState {
  const current = state.tabs.find((tab) => tab.id === tabId);
  if (current === undefined || current.projectId === null) return state;
  const next: ProjectNavigationTab = { ...current, ...change };
  if (next.projectId === current.projectId && next.section === current.section && next.boardView === current.boardView) return state;
  return { ...state, tabs: state.tabs.map((tab) => (tab === current ? next : tab)) };
}

/** Changes the project of a tab, which starts on the default section; the Board view and pin stay. */
export function retargetTab(state: NavigationState, tabId: string, projectId: string): NavigationState {
  const current = state.tabs.find((tab) => tab.id === tabId);
  if (current === undefined || current.projectId === projectId) return state;
  return updateTab(state, tabId, { projectId, section: DEFAULT_PROJECT_SECTION });
}

/** A section a project tab does not have is ignored, as is any change to a section tab. */
export function setSection(state: NavigationState, tabId: string, section: SectionId): NavigationState {
  return isProjectSection(section) ? updateTab(state, tabId, { section }) : state;
}

export function setBoardView(state: NavigationState, tabId: string, boardView: BoardView): NavigationState {
  return updateTab(state, tabId, { boardView });
}

export function setSidebarCollapsed(state: NavigationState, sidebarCollapsed: boolean): NavigationState {
  return sidebarCollapsed === state.sidebarCollapsed ? state : { ...state, sidebarCollapsed };
}

export function setOutline(state: NavigationState, patch: OutlinePatch): NavigationState {
  const outline = normalizeOutline({ ...state.outline, ...patch });
  if (outline?.collapsed === state.outline?.collapsed && outline?.width === state.outline?.width) return state;
  const next: { -readonly [Key in keyof NavigationState]: NavigationState[Key] } = { ...state };
  delete next.outline;
  if (outline !== undefined) next.outline = outline;
  return next;
}

function withCleared(state: NavigationState, clearedSessions: ClearedSessions | undefined): NavigationState {
  if (clearedSessions === state.clearedSessions) return state;
  const next: { -readonly [Key in keyof NavigationState]: NavigationState[Key] } = { ...state };
  delete next.clearedSessions;
  if (clearedSessions !== undefined) next.clearedSessions = clearedSessions;
  return next;
}

export function clearSessions(state: NavigationState, projectId: string, marks: ClearedMarks): NavigationState {
  return withCleared(state, withClearedSessions(state.clearedSessions, projectId, marks));
}

/** A cleared session seen with newer activity is no longer cleared. */
export function restoreSessions(state: NavigationState, projectId: string, sessionIds: readonly string[]): NavigationState {
  return withCleared(state, withoutClearedSessions(state.clearedSessions, projectId, sessionIds));
}

/** Pinning moves a project tab to the end of the pinned ones; unpinning, to the start of the rest. */
export function setPinned(state: NavigationState, tabId: string, pinned: boolean): NavigationState {
  const current = state.tabs.find((tab) => tab.id === tabId);
  if (current === undefined || current.projectId === null || (current.pinned === true) === pinned) return state;
  const rest = state.tabs.filter((tab) => tab !== current);
  const { id, projectId, section, boardView } = current;
  const next: ProjectNavigationTab = { id, projectId, section, boardView, ...(pinned ? { pinned: true as const } : {}) };
  const at = pinnedCount(rest);
  return { ...state, tabs: [...rest.slice(0, at), next, ...rest.slice(at)] };
}

/** Closing the tab on show moves to its right-hand neighbor, else its left-hand one, else All projects. */
export function closeTab(state: NavigationState, tabId: string): NavigationState {
  const index = state.tabs.findIndex((tab) => tab.id === tabId);
  if (index === -1) return state;
  const tabs = state.tabs.filter((tab) => tab.id !== tabId);
  if (state.activeTabId !== tabId) return { ...state, tabs };
  return { ...state, tabs, activeTabId: (tabs[index] ?? tabs[index - 1])?.id ?? null };
}

/** The tabs "Close other tabs" would close: every unpinned one but `tabId`. */
export function otherTabs(state: NavigationState, tabId: string): readonly NavigationTab[] {
  return state.tabs.filter((tab) => tab.id !== tabId && tab.pinned !== true);
}

/** When the tab on show is among the closed, `tabId` is shown. */
export function closeOtherTabs(state: NavigationState, tabId: string): NavigationState {
  const closed = new Set(otherTabs(state, tabId));
  if (closed.size === 0 || !state.tabs.some((tab) => tab.id === tabId)) return state;
  const tabs = state.tabs.filter((tab) => !closed.has(tab));
  const shown = state.activeTabId === null || tabs.some((tab) => tab.id === state.activeTabId);
  return { ...state, tabs, activeTabId: shown ? state.activeTabId : tabId };
}

/**
 * Moves a tab to `toIndex` among the tabs after All projects, the others keeping their order. The
 * index is clamped so that pinned and unpinned tabs never cross.
 */
export function moveTab(state: NavigationState, tabId: string, toIndex: number): NavigationState {
  const from = state.tabs.findIndex((tab) => tab.id === tabId);
  const moved = state.tabs[from];
  if (moved === undefined) return state;
  const rest = state.tabs.filter((tab) => tab !== moved);
  const pinned = pinnedCount(rest);
  const [low, high] = moved.pinned === true ? [0, pinned] : [pinned, rest.length];
  const to = Math.max(low, Math.min(high, Math.trunc(toIndex)));
  if (to === from) return state;
  return { ...state, tabs: [...rest.slice(0, to), moved, ...rest.slice(to)] };
}

/**
 * Closes every project tab whose project is not in `present`, which must come from a project list
 * that succeeded. When the tab on show is among them, All projects is shown instead of a neighbor,
 * because the user did not choose to leave.
 */
export function pruneTabs(
  state: NavigationState,
  present: ReadonlySet<string>,
): { readonly state: NavigationState; readonly closed: readonly ProjectNavigationTab[]; readonly closedActive: boolean } {
  const gone = (tab: NavigationTab): tab is ProjectNavigationTab => tab.projectId !== null && !present.has(tab.projectId);
  const closed = state.tabs.filter(gone);
  if (closed.length === 0) return { state, closed, closedActive: false };
  const tabs = state.tabs.filter((tab) => !gone(tab));
  const closedActive = closed.some((tab) => tab.id === state.activeTabId);
  return { state: { ...state, tabs, activeTabId: closedActive ? null : state.activeTabId }, closed, closedActive };
}
