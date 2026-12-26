/**
 * The persisted workspace tabs (ADR-0124). The reader gets whatever is in `settings.json`, so
 * the property under test is that any input gives a valid state and one bad tab costs one tab.
 */
import { describe, expect, it } from 'vitest';

import {
  DEFAULT_NAVIGATION_STATE,
  MAX_CLEARED_PER_PROJECT,
  MAX_CLEARED_PROJECTS,
  MAX_NAVIGATION_TABS,
  SECTION_SCOPES,
  isGlobalSection,
  isProjectSection,
  normalizeNavigationState,
  withClearedSessions,
  withoutClearedSessions,
  type NavigationState,
  type NavigationTab,
  type SectionId,
} from '../src/shared/navigationState.js';
import { PROJECT_ID_MAX_LENGTH } from '../src/shared/projectFolders.js';

function tab(id: string, overrides: Partial<NavigationTab> = {}): NavigationTab {
  return { id, projectId: 'proj-1', section: 'board', boardView: 'board', ...overrides } as NavigationTab;
}

const STATE: NavigationState = {
  tabs: [tab('a'), tab('b', { section: 'git', boardView: 'canvas' })],
  activeTabId: 'b',
  sidebarCollapsed: true,
};

const RUNS_TAB: NavigationTab = { id: 'section-runs', projectId: null, section: 'runs', boardView: 'board' };

describe('sections', () => {
  it('gives the seven global sections a tab of their own, and only Projects to All projects', () => {
    const scoped = (scope: string) => (Object.keys(SECTION_SCOPES) as SectionId[]).filter((id) => SECTION_SCOPES[id] === scope);
    expect(scoped('all')).toEqual(['projects']);
    expect(scoped('global')).toEqual(['catalog', 'skills', 'globalIntegrations', 'globalPlugins', 'runs', 'settings', 'account']);
    for (const id of scoped('global')) expect([isGlobalSection(id), isProjectSection(id)]).toEqual([true, false]);
  });

  it('refuses a section of another scope and names no section by prototype', () => {
    expect(isGlobalSection('board')).toBe(false);
    expect(isProjectSection('projects')).toBe(false);
    expect(isProjectSection('toString')).toBe(false);
    expect(isProjectSection('__proto__')).toBe(false);
  });
});

describe('section and pinned tabs', () => {
  it('gives a section tab its fixed id, so there is one per section', () => {
    const tabs = [{ ...RUNS_TAB, id: 'x' }, RUNS_TAB, { ...RUNS_TAB, section: 'board' }, { ...RUNS_TAB, section: 'projects' }];
    expect(normalizeNavigationState({ tabs }).tabs).toEqual([RUNS_TAB]);
  });

  it('puts pinned tabs first and keeps the pin only when it is true', () => {
    const tabs = [tab('a'), tab('b', { pinned: true }), { ...tab('c'), pinned: 'yes' }, RUNS_TAB];
    expect(normalizeNavigationState({ tabs }).tabs).toEqual([tab('b', { pinned: true }), tab('a'), tab('c'), RUNS_TAB]);
  });

  it('counts only project tabs against the limit', () => {
    const tabs = [...Array.from({ length: MAX_NAVIGATION_TABS }, (_, index) => tab(`t${index}`)), RUNS_TAB];
    expect(normalizeNavigationState({ tabs }).tabs).toHaveLength(MAX_NAVIGATION_TABS + 1);
  });
});

describe('state saved before section tabs', () => {
  it('opens the section All projects was on show with in its own tab', () => {
    const state = normalizeNavigationState({ allProjectsSection: 'runs', tabs: [tab('a')], activeTabId: null, sidebarCollapsed: true });
    expect(state).toEqual({ tabs: [tab('a'), RUNS_TAB], activeTabId: 'section-runs', sidebarCollapsed: true });
    expect(normalizeNavigationState(state)).toEqual(state);
  });

  it('adds no tab when a project tab was on show, or All projects showed Projects', () => {
    expect(normalizeNavigationState({ allProjectsSection: 'catalog', tabs: [tab('a')], activeTabId: 'a' }).tabs).toEqual([tab('a')]);
    expect(normalizeNavigationState({ allProjectsSection: 'projects', tabs: [], activeTabId: null }).tabs).toEqual([]);
  });

  it.each(['runs', 'settings', 'account'])('moves a project tab saved on %s to Metrics', (section) => {
    expect(normalizeNavigationState({ tabs: [{ ...tab('a'), section }], activeTabId: 'a' }).tabs).toEqual([tab('a', { section: 'metrics' })]);
  });
});

describe('normalizeNavigationState', () => {
  it('returns a valid state unchanged, one project in two tabs included', () => {
    expect(normalizeNavigationState(JSON.parse(JSON.stringify(STATE)))).toEqual(STATE);
  });

  it.each([undefined, null, 7, 'tabs', [], {}, { tabs: 'x' }, { tabs: {} }])('gives the default for %j', (value) => {
    expect(normalizeNavigationState(value)).toEqual(DEFAULT_NAVIGATION_STATE);
  });

  it('drops only the unusable tabs', () => {
    const tabs = [
      null,
      'a',
      { id: 'no-project' },
      tab('bad id!'),
      tab('empty', { projectId: '' }),
      tab('long', { projectId: 'x'.repeat(PROJECT_ID_MAX_LENGTH + 1) }),
      tab('kept'),
    ];
    expect(normalizeNavigationState({ tabs }).tabs).toEqual([tab('kept')]);
  });

  it('keeps the first of two tabs with one id', () => {
    const state = normalizeNavigationState({ tabs: [tab('a'), tab('a', { projectId: 'proj-2' })] });
    expect(state.tabs).toEqual([tab('a')]);
  });

  it('falls back on a section or view it does not know or that a project tab does not have', () => {
    const state = normalizeNavigationState({
      tabs: [{ id: 'a', projectId: 'proj-1', section: 'projects', boardView: 'timeline' }, { id: 'b', projectId: 'proj-1' }],
    });
    expect(state.tabs).toEqual([tab('a', { section: 'metrics' }), tab('b', { section: 'metrics' })]);
  });

  it('shows All projects when the tab on show is not there', () => {
    expect(normalizeNavigationState({ ...STATE, activeTabId: 'gone' }).activeTabId).toBeNull();
    expect(normalizeNavigationState({ ...STATE, activeTabId: 3 }).activeTabId).toBeNull();
  });

  it('keeps the tabs up to the limit', () => {
    const tabs = Array.from({ length: MAX_NAVIGATION_TABS + 3 }, (_, index) => tab(`t${index}`));
    const state = normalizeNavigationState({ tabs, activeTabId: `t${MAX_NAVIGATION_TABS}` });
    expect(state.tabs).toHaveLength(MAX_NAVIGATION_TABS);
    expect(state.activeTabId).toBeNull();
  });

  it('drops fields the model does not have', () => {
    const state = normalizeNavigationState({ ...STATE, path: '/x', tabs: [{ ...tab('a'), draft: 'y' }], activeTabId: 'a' });
    expect(Object.keys(state)).toEqual(['tabs', 'activeTabId', 'sidebarCollapsed']);
    expect(state.tabs).toEqual([tab('a')]);
  });
});

describe('the outline panel', () => {
  const read = (outline: unknown) => normalizeNavigationState({ ...STATE, outline }).outline;

  it('is absent from state saved before it, and at the defaults', () => {
    expect(normalizeNavigationState(STATE)).not.toHaveProperty('outline');
    for (const value of [null, 'wide', {}, { collapsed: false, width: 288 }]) expect(read(value)).toBeUndefined();
  });

  it('keeps a collapsed flag and a width through a round trip', () => {
    const state = { ...STATE, outline: { collapsed: true as const, width: 432 } };
    expect(normalizeNavigationState(JSON.parse(JSON.stringify(state)))).toEqual(state);
  });

  it.each([
    [Number.NaN, undefined],
    [Number.POSITIVE_INFINITY, undefined],
    ['500', undefined],
    [10, undefined],
    [99_999, { width: 2000 }],
    [400.6, { width: 401 }],
  ])('reads a width of %s', (width, expected) => {
    expect(read({ width })).toEqual(expected);
  });
});

describe('cleared sessions', () => {
  const read = (clearedSessions: unknown) => normalizeNavigationState({ ...STATE, clearedSessions }).clearedSessions;

  it('[spec:canvas-view#S27] is absent from older state and when nothing usable is in it', () => {
    expect(normalizeNavigationState(STATE)).not.toHaveProperty('clearedSessions');
    for (const value of [null, 'all', [], {}, { 'proj-1': 5 }, { 'proj-1': { s: -1 } }]) expect(read(value)).toBeUndefined();
  });

  it('[spec:canvas-view#S27] drops a bad project, session or moment and keeps the rest', () => {
    const long = 'p'.repeat(PROJECT_ID_MAX_LENGTH + 1);
    const marks = { ok: 100, zero: 0, '': 1, nan: Number.NaN, inf: Number.POSITIVE_INFINITY, text: '100', minus: -5 };
    expect(read({ a: marks, '': { ok: 1 }, [long]: { ok: 1 } })).toEqual({ a: { ok: 100, zero: 0 } });
  });

  it('[spec:canvas-view#S27] keeps an id named like a prototype member as plain data', () => {
    const marks = read(JSON.parse('{"__proto__": {"__proto__": 5}}'))!;
    expect(Object.hasOwn(marks, '__proto__')).toBe(true);
    expect(Object.getPrototypeOf(marks)).toBe(Object.prototype);
    expect(withClearedSessions({}, 'constructor', { toString: 7 })).toEqual({ constructor: { toString: 7 } });
  });

  it('[spec:canvas-view#S27] drops the project written longest ago past the cap', () => {
    const full = Object.fromEntries(Array.from({ length: MAX_CLEARED_PROJECTS }, (_, index) => [`p${index}`, { s: 1 }]));
    const touched = withClearedSessions(full, 'p0', { s: 2 })!;
    const over = withClearedSessions(touched, 'new', { s: 1 })!;
    expect(Object.keys(over)).toHaveLength(MAX_CLEARED_PROJECTS);
    expect(over).toHaveProperty('p0');
    expect(over).toHaveProperty('new');
    expect(over).not.toHaveProperty('p1');
  });

  it('[spec:canvas-view#S27] keeps the sessions written last, never moves a mark back and can forget one', () => {
    const full = { p: Object.fromEntries(Array.from({ length: MAX_CLEARED_PER_PROJECT }, (_, index) => [`s${index}`, 1000])) };
    const next = withClearedSessions(full, 'p', { s0: 2000 })!;
    expect(withClearedSessions(next, 'p', { s0: 1500 })).toBe(next);
    const over = withClearedSessions(next, 'p', { new: 1 })!;
    expect(Object.keys(over['p']!)).toHaveLength(MAX_CLEARED_PER_PROJECT);
    expect(over['p']).toMatchObject({ s0: 2000, new: 1 });
    expect(over['p']).not.toHaveProperty('s1');
    expect(withoutClearedSessions(over, 'p', ['gone'])).toBe(over);
    expect(withoutClearedSessions({ p: { a: 1 } }, 'p', ['a'])).toBeUndefined();
  });
});
