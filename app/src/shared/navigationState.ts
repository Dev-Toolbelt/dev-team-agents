/**
 * The workspace tabs as they are persisted (ADR-0124): which projects are open, what each tab
 * shows, which one is on show and whether the sidebar is collapsed. App-local, like the folders
 * (ADR-0021): it lives in this app's `settings.json` and never reaches the CLI or the store.
 *
 * Shared by the main process (which reads and writes it) and the renderer. There is no strict
 * write validator: this is view state, so the main process writes what
 * `normalizeNavigationState` returns, which holds only the model's own fields.
 */

import { PROJECT_ID_MAX_LENGTH } from './projectFolders.js';

/**
 * Where a section lives: in the fixed All projects tab, in a tab of its own (one per section), or
 * inside a project tab.
 */
export type SectionScope = 'all' | 'global' | 'project';

/** Every section of the sidebar. Icon, text key and menu order belong to the renderer. */
export const SECTION_SCOPES = {
  projects: 'all',
  catalog: 'global',
  skills: 'global',
  globalIntegrations: 'global',
  globalPlugins: 'global',
  board: 'project',
  metrics: 'project',
  library: 'project',
  git: 'project',
  docker: 'project',
  plugins: 'project',
  integrations: 'project',
  credentials: 'project',
  preferences: 'project',
  runs: 'global',
  settings: 'global',
  account: 'global',
} as const satisfies Readonly<Record<string, SectionScope>>;

export type SectionId = keyof typeof SECTION_SCOPES;

type SectionIdIn<Scope extends SectionScope> = {
  [Id in SectionId]: (typeof SECTION_SCOPES)[Id] extends Scope ? Id : never;
}[SectionId];

export type GlobalSectionId = SectionIdIn<'global'>;
export type ProjectSectionId = SectionIdIn<'project'>;

export const DEFAULT_PROJECT_SECTION: ProjectSectionId = 'metrics';

/** The id of a section's own tab. It is fixed, so there is at most one tab per section. */
export function sectionTabId(section: GlobalSectionId): string {
  return `section-${section}`;
}

export type BoardView = 'board' | 'canvas';

/** Project tabs; the fixed All projects tab and the section tabs are not counted. */
export const MAX_NAVIGATION_TABS = 50;

const TAB_ID_PATTERN = /^[A-Za-z0-9-]{1,64}$/;

/** A tab of one project: the same project may be open in several. */
export interface ProjectNavigationTab {
  readonly id: string;
  readonly projectId: string;
  readonly section: ProjectSectionId;
  readonly boardView: BoardView;
  /** Pinned tabs sit first in the strip. Absent when not pinned. */
  readonly pinned?: true;
  readonly task?: never;
}

/** The tab of one global section. Its id is {@link sectionTabId}. */
export interface SectionNavigationTab {
  readonly id: string;
  readonly projectId: null;
  readonly section: GlobalSectionId;
  readonly boardView: 'board';
  readonly pinned?: never;
  readonly task?: never;
}

/** The tab of one intake or one run. It lives in memory only: it is never saved. */
export interface TaskNavigationTab {
  readonly id: string;
  readonly projectId: null;
  /** What the sidebar marks: `projects` while the tab holds an intake, `runs` once it holds a run. */
  readonly section: 'projects' | 'runs';
  readonly boardView: 'board';
  readonly pinned?: never;
  readonly task: true;
}

export type NavigationTab = ProjectNavigationTab | SectionNavigationTab | TaskNavigationTab;

/** The canvas outline panel, one value for the whole app; only what differs from the defaults is held. */
export interface OutlineView {
  readonly collapsed?: true;
  readonly width?: number;
}

export interface OutlinePatch {
  readonly collapsed?: boolean;
  readonly width?: number;
}

/** The minimum is also the default width. */
export const OUTLINE_MIN_WIDTH = 288;
export const OUTLINE_MAX_WIDTH = 2000;

/** Per session id, the activity (epoch seconds) that was on screen when the session was cleared. */
export type ClearedMarks = Readonly<Record<string, number>>;

/**
 * Per project id, the sessions cleared from the canvas (spec canvas-view S27): hidden, never
 * deleted. One moment per session, so clearing one never reaches another's unseen activity.
 */
export type ClearedSessions = Readonly<Record<string, ClearedMarks>>;

/** Past these, the entries written longest ago are dropped. */
export const MAX_CLEARED_PROJECTS = 100;
export const MAX_CLEARED_PER_PROJECT = 500;
const SESSION_ID_MAX_LENGTH = 200;

export interface NavigationState {
  /** The tabs after the fixed All projects tab, in strip order: pinned ones first. */
  readonly tabs: readonly NavigationTab[];
  /** The id of the tab on show; `null` is the All projects tab, which shows Projects. */
  readonly activeTabId: string | null;
  readonly sidebarCollapsed: boolean;
  readonly outline?: OutlineView;
  readonly clearedSessions?: ClearedSessions;
}

/** `state` is what was written. */
export type NavigationStateAnswer =
  | { readonly ok: true; readonly state: NavigationState }
  | { readonly ok: false; readonly message: string };

export const DEFAULT_NAVIGATION_STATE: NavigationState = Object.freeze({
  tabs: Object.freeze([]),
  activeTabId: null,
  sidebarCollapsed: false,
});

function isRecord(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value);
}

function scopeOf(value: unknown): SectionScope | null {
  return typeof value === 'string' && Object.hasOwn(SECTION_SCOPES, value) ? SECTION_SCOPES[value as SectionId] : null;
}

export function isGlobalSection(value: unknown): value is GlobalSectionId {
  return scopeOf(value) === 'global';
}

export function isProjectSection(value: unknown): value is ProjectSectionId {
  return scopeOf(value) === 'project';
}

function sectionTab(section: GlobalSectionId): SectionNavigationTab {
  return { id: sectionTabId(section), projectId: null, section, boardView: 'board' };
}

function normalizeTab(value: unknown): NavigationTab | null {
  if (!isRecord(value)) return null;
  const { id, projectId, section, boardView, pinned, task } = value;
  if (task === true) return null;
  if (projectId === null) return isGlobalSection(section) ? sectionTab(section) : null;
  if (typeof id !== 'string' || !TAB_ID_PATTERN.test(id)) return null;
  if (typeof projectId !== 'string' || projectId === '' || projectId.length > PROJECT_ID_MAX_LENGTH) return null;
  return {
    id,
    projectId,
    section: isProjectSection(section) ? section : DEFAULT_PROJECT_SECTION,
    boardView: boardView === 'canvas' ? 'canvas' : 'board',
    ...(pinned === true ? { pinned: true as const } : {}),
  };
}

export function normalizeOutline(value: unknown): OutlineView | undefined {
  if (!isRecord(value)) return undefined;
  const { collapsed, width } = value;
  const kept =
    typeof width === 'number' && Number.isFinite(width)
      ? Math.round(Math.min(OUTLINE_MAX_WIDTH, Math.max(OUTLINE_MIN_WIDTH, width)))
      : OUTLINE_MIN_WIDTH;
  if (collapsed !== true && kept === OUTLINE_MIN_WIDTH) return undefined;
  return { ...(collapsed === true ? { collapsed: true as const } : {}), ...(kept > OUTLINE_MIN_WIDTH ? { width: kept } : {}) };
}

/** The usable entries, at most `limit` of the last written; `undefined` when there is none. */
function keptEntries<Value>(
  value: unknown,
  maxKeyLength: number,
  limit: number,
  read: (raw: unknown) => Value | undefined,
): Readonly<Record<string, Value>> | undefined {
  if (!isRecord(value)) return undefined;
  const kept = Object.entries(value).flatMap(([key, raw]): [string, Value][] => {
    const kept_ = key !== '' && key.length <= maxKeyLength ? read(raw) : undefined;
    return kept_ === undefined ? [] : [[key, kept_]];
  });
  // `fromEntries` defines own properties, so an id such as `__proto__` stays plain data.
  return kept.length === 0 ? undefined : Object.fromEntries(kept.slice(-limit));
}

const readMoment = (raw: unknown) => (typeof raw === 'number' && Number.isFinite(raw) && raw >= 0 ? raw : undefined);
const readMarks = (raw: unknown) => keptEntries(raw, SESSION_ID_MAX_LENGTH, MAX_CLEARED_PER_PROJECT, readMoment);

export function normalizeClearedSessions(value: unknown): ClearedSessions | undefined {
  return keptEntries(value, PROJECT_ID_MAX_LENGTH, MAX_CLEARED_PROJECTS, readMarks);
}

export function clearedMarks(cleared: ClearedSessions | undefined, projectId: string): ClearedMarks | undefined {
  return cleared !== undefined && Object.hasOwn(cleared, projectId) ? cleared[projectId] : undefined;
}

/** `cleared` with the project's marks replaced and moved last; `undefined` marks drop the project. */
function replaceProject(cleared: ClearedSessions | undefined, projectId: string, marks: ClearedMarks | undefined): ClearedSessions | undefined {
  const others = Object.entries(cleared ?? {}).filter(([id]) => id !== projectId);
  return normalizeClearedSessions(Object.fromEntries(marks === undefined ? others : [...others, [projectId, marks]]));
}

/** `cleared` with these sessions cleared too; the same value when that changes nothing. */
export function withClearedSessions(cleared: ClearedSessions | undefined, projectId: string, marks: ClearedMarks): ClearedSessions | undefined {
  const was = Object.entries(clearedMarks(cleared, projectId) ?? {});
  const before = new Map(was);
  const added = Object.entries(marks).filter(([id, at]) => !(before.has(id) && before.get(id)! >= at));
  if (added.length === 0) return cleared;
  const ids = new Set(added.map(([id]) => id));
  return replaceProject(cleared, projectId, readMarks(Object.fromEntries([...was.filter(([id]) => !ids.has(id)), ...added])));
}

/** `cleared` without these sessions; the same value when none of them was there. */
export function withoutClearedSessions(cleared: ClearedSessions | undefined, projectId: string, sessionIds: readonly string[]): ClearedSessions | undefined {
  const was = Object.entries(clearedMarks(cleared, projectId) ?? {});
  const gone = new Set(sessionIds);
  const left = was.filter(([id]) => !gone.has(id));
  return left.length === was.length ? cleared : replaceProject(cleared, projectId, readMarks(Object.fromEntries(left)));
}

/**
 * A valid state for any input, without throwing. A tab with no usable id or project is dropped,
 * as are a repeated tab id (the first wins) and project tabs past the limit. An unknown section or
 * view falls back to the default, and a tab on show that is not there falls back to All projects.
 *
 * State saved before section tabs (`allProjectsSection`): the section the All projects tab was on
 * show with becomes a tab of its own, on show. A project tab saved on Runs, Settings or Account
 * falls back to the default section.
 */
export function normalizeNavigationState(value: unknown): NavigationState {
  if (!isRecord(value)) return DEFAULT_NAVIGATION_STATE;
  const { allProjectsSection, tabs: rawTabs, activeTabId, sidebarCollapsed, outline: rawOutline } = value;
  const outline = normalizeOutline(rawOutline);
  const clearedSessions = normalizeClearedSessions(value['clearedSessions']);
  const tabs: NavigationTab[] = [];
  const seen = new Set<string>();
  let projectTabs = 0;
  for (const raw of Array.isArray(rawTabs) ? (rawTabs as unknown[]) : []) {
    const tab = normalizeTab(raw);
    if (tab === null || seen.has(tab.id)) continue;
    if (tab.projectId !== null) {
      if (projectTabs === MAX_NAVIGATION_TABS) continue;
      projectTabs += 1;
    }
    seen.add(tab.id);
    tabs.push(tab);
  }
  let shown = typeof activeTabId === 'string' && seen.has(activeTabId) ? activeTabId : null;
  if (shown === null && isGlobalSection(allProjectsSection)) {
    const tab = sectionTab(allProjectsSection);
    if (!seen.has(tab.id)) tabs.push(tab);
    shown = tab.id;
  }
  return {
    tabs: [...tabs.filter((tab) => tab.pinned === true), ...tabs.filter((tab) => tab.pinned !== true)],
    activeTabId: shown,
    sidebarCollapsed: sidebarCollapsed === true,
    ...(outline !== undefined ? { outline } : {}),
    ...(clearedSessions !== undefined ? { clearedSessions } : {}),
  };
}
