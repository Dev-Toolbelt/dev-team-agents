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

/** Which workspaces show a section: the All projects tab, a project tab, or both. */
export type SectionScope = 'all' | 'project' | 'both';

/** Every section of the sidebar. Icon, text key and menu order belong to the renderer. */
export const SECTION_SCOPES = {
  projects: 'all',
  catalog: 'all',
  skills: 'all',
  globalIntegrations: 'all',
  globalPlugins: 'all',
  board: 'project',
  metrics: 'project',
  library: 'project',
  git: 'project',
  docker: 'project',
  plugins: 'project',
  integrations: 'project',
  credentials: 'project',
  preferences: 'project',
  runs: 'both',
  settings: 'both',
  account: 'both',
} as const satisfies Readonly<Record<string, SectionScope>>;

export type SectionId = keyof typeof SECTION_SCOPES;

type SectionIdIn<Scope extends SectionScope> = {
  [Id in SectionId]: (typeof SECTION_SCOPES)[Id] extends Scope ? Id : never;
}[SectionId];

export type AllProjectsSectionId = SectionIdIn<'all' | 'both'>;
export type ProjectSectionId = SectionIdIn<'project' | 'both'>;

export const DEFAULT_ALL_PROJECTS_SECTION: AllProjectsSectionId = 'projects';
export const DEFAULT_PROJECT_SECTION: ProjectSectionId = 'board';

export type BoardView = 'board' | 'canvas';

/** Project tabs, the fixed All projects tab not counted. */
export const MAX_NAVIGATION_TABS = 50;

const TAB_ID_PATTERN = /^[A-Za-z0-9-]{1,64}$/;

export interface NavigationTab {
  /** The tab's own id: the same project may be open in several tabs. */
  readonly id: string;
  readonly projectId: string;
  readonly section: ProjectSectionId;
  readonly boardView: BoardView;
}

export interface NavigationState {
  /** The fixed All projects tab. It is not an entry of `tabs`, so it cannot be missing. */
  readonly allProjectsSection: AllProjectsSectionId;
  /** Project tabs, in strip order. */
  readonly tabs: readonly NavigationTab[];
  /** The id of the tab on show; `null` is the All projects tab. */
  readonly activeTabId: string | null;
  readonly sidebarCollapsed: boolean;
}

/** `state` is what was written. */
export type NavigationStateAnswer =
  | { readonly ok: true; readonly state: NavigationState }
  | { readonly ok: false; readonly message: string };

export const DEFAULT_NAVIGATION_STATE: NavigationState = Object.freeze({
  allProjectsSection: DEFAULT_ALL_PROJECTS_SECTION,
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

export function isAllProjectsSection(value: unknown): value is AllProjectsSectionId {
  const scope = scopeOf(value);
  return scope === 'all' || scope === 'both';
}

export function isProjectSection(value: unknown): value is ProjectSectionId {
  const scope = scopeOf(value);
  return scope === 'project' || scope === 'both';
}

function normalizeTab(value: unknown): NavigationTab | null {
  if (!isRecord(value)) return null;
  const { id, projectId, section, boardView } = value;
  if (typeof id !== 'string' || !TAB_ID_PATTERN.test(id)) return null;
  if (typeof projectId !== 'string' || projectId === '' || projectId.length > PROJECT_ID_MAX_LENGTH) return null;
  return {
    id,
    projectId,
    section: isProjectSection(section) ? section : DEFAULT_PROJECT_SECTION,
    boardView: boardView === 'canvas' ? 'canvas' : 'board',
  };
}

/**
 * A valid state for any input, without throwing. A tab with no usable id or project is dropped,
 * as are a repeated tab id (the first wins) and tabs past the limit. An unknown section or view
 * falls back to the default, and a tab on show that is not there falls back to All projects.
 */
export function normalizeNavigationState(value: unknown): NavigationState {
  if (!isRecord(value)) return DEFAULT_NAVIGATION_STATE;
  const { allProjectsSection, tabs: rawTabs, activeTabId, sidebarCollapsed } = value;
  const tabs: NavigationTab[] = [];
  const seen = new Set<string>();
  for (const raw of Array.isArray(rawTabs) ? (rawTabs as unknown[]) : []) {
    if (tabs.length === MAX_NAVIGATION_TABS) break;
    const tab = normalizeTab(raw);
    if (tab === null || seen.has(tab.id)) continue;
    seen.add(tab.id);
    tabs.push(tab);
  }
  return {
    allProjectsSection: isAllProjectsSection(allProjectsSection) ? allProjectsSection : DEFAULT_ALL_PROJECTS_SECTION,
    tabs,
    activeTabId: typeof activeTabId === 'string' && seen.has(activeTabId) ? activeTabId : null,
    sidebarCollapsed: sidebarCollapsed === true,
  };
}
