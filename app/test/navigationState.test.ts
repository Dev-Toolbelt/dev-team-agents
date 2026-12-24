/**
 * The persisted workspace tabs (ADR-0124). The reader gets whatever is in `settings.json`, so
 * the property under test is that any input gives a valid state and one bad tab costs one tab.
 */
import { describe, expect, it } from 'vitest';

import {
  DEFAULT_NAVIGATION_STATE,
  MAX_NAVIGATION_TABS,
  SECTION_SCOPES,
  isAllProjectsSection,
  isProjectSection,
  normalizeNavigationState,
  type NavigationState,
  type NavigationTab,
  type SectionId,
} from '../src/shared/navigationState.js';
import { PROJECT_ID_MAX_LENGTH } from '../src/shared/projectFolders.js';

function tab(id: string, overrides: Partial<NavigationTab> = {}): NavigationTab {
  return { id, projectId: 'proj-1', section: 'board', boardView: 'board', ...overrides };
}

const STATE: NavigationState = {
  allProjectsSection: 'catalog',
  tabs: [tab('a'), tab('b', { section: 'git', boardView: 'canvas' })],
  activeTabId: 'b',
  sidebarCollapsed: true,
};

describe('sections', () => {
  it('puts Runs, Settings and Account in both scopes, and nothing else', () => {
    const both = (Object.keys(SECTION_SCOPES) as SectionId[]).filter((id) => SECTION_SCOPES[id] === 'both');
    expect(both).toEqual(['runs', 'settings', 'account']);
    for (const id of both) expect([isAllProjectsSection(id), isProjectSection(id)]).toEqual([true, true]);
  });

  it('refuses a section of the other scope and names no section by prototype', () => {
    expect(isAllProjectsSection('board')).toBe(false);
    expect(isProjectSection('projects')).toBe(false);
    expect(isProjectSection('toString')).toBe(false);
    expect(isProjectSection('__proto__')).toBe(false);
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

  it('falls back on a section or view it does not know or that the scope does not have', () => {
    const state = normalizeNavigationState({
      allProjectsSection: 'board',
      tabs: [{ id: 'a', projectId: 'proj-1', section: 'projects', boardView: 'timeline' }, { id: 'b', projectId: 'proj-1' }],
    });
    expect(state.allProjectsSection).toBe('projects');
    expect(state.tabs).toEqual([tab('a'), tab('b')]);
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
    expect(Object.keys(state)).toEqual(['allProjectsSection', 'tabs', 'activeTabId', 'sidebarCollapsed']);
    expect(state.tabs).toEqual([tab('a')]);
  });
});
