/**
 * The workspace tabs as data (ADR-0124): opening, focusing, retargeting, sections, closing,
 * reordering and pruning tabs that have their own ids.
 */
import { describe, expect, it } from 'vitest';

import {
  activeTab,
  closeOtherTabs,
  closeTab,
  duplicateTab,
  openSectionTab,
  openTabBeside,
  setPinned,
  focusTab,
  moveTab,
  openOrFocusTab,
  openTab,
  pruneTabs,
  retargetTab,
  setBoardView,
  setOutline,
  setSection,
  setSidebarCollapsed,
} from '../src/renderer/navigation/workspaceTabs.js';
import {
  DEFAULT_NAVIGATION_STATE,
  MAX_NAVIGATION_TABS,
  normalizeNavigationState,
  type NavigationState,
  type NavigationTab,
} from '../src/shared/navigationState.js';

const tab = (id: string, projectId = `p-${id}`): NavigationTab => ({ id, projectId, section: 'metrics', boardView: 'board' });

const state = (tabs: NavigationTab[], activeTabId: string | null): NavigationState => ({
  ...DEFAULT_NAVIGATION_STATE,
  tabs,
  activeTabId,
});

const ids = (value: NavigationState) => value.tabs.map((each) => each.id);

const full = () => state(Array.from({ length: MAX_NAVIGATION_TABS }, (_, index) => tab(`t${index}`)), null);

describe('setOutline', () => {
  const empty = state([tab('a')], 'a');

  it('merges a change into what is there, and drops the field at the defaults', () => {
    const wide = setOutline(empty, { width: 400 });
    const folded = setOutline(wide, { collapsed: true });
    expect(folded.outline).toEqual({ collapsed: true, width: 400 });
    expect(setOutline(setOutline(folded, { collapsed: false }), { width: 288 })).not.toHaveProperty('outline');
  });

  it('returns the same state when nothing changes', () => {
    expect(setOutline(empty, { collapsed: false })).toBe(empty);
    const wide = setOutline(empty, { width: 400 });
    expect(setOutline(wide, { width: 400 })).toBe(wide);
  });
});

describe('openTab', () => {
  it('appends a tab on Metrics and shows it', () => {
    expect(openTab(state([tab('a')], 'a'), { id: 'b', projectId: 'p-b' })).toEqual({
      ok: true,
      tabId: 'b',
      state: state([tab('a'), tab('b')], 'b'),
    });
  });

  it('opens the same project again in a tab of its own', () => {
    const result = openTab(state([tab('a', 'x')], 'a'), { id: 'b', projectId: 'x' });
    expect(result.ok && result.state.tabs).toEqual([tab('a', 'x'), tab('b', 'x')]);
  });

  it('refuses a tab past the limit, which the normalizer would drop on save', () => {
    expect(openTab(full(), { id: 'more', projectId: 'p' })).toEqual({ ok: false, reason: 'tab-limit' });
  });

  it('accepts the last tab under the limit, and the result survives the normalizer', () => {
    const almost = closeTab(full(), 't0');
    const result = openTab(almost, { id: 'last', projectId: 'p' });
    expect(result.ok && normalizeNavigationState(result.state)).toEqual(result.ok && result.state);
  });
});

describe('openOrFocusTab', () => {
  it('opens a tab when the project has none', () => {
    const result = openOrFocusTab(state([tab('a')], null), { id: 'b', projectId: 'p-b' });
    expect(result.ok && ids(result.state)).toEqual(['a', 'b']);
  });

  it('focuses the first tab of the project, keeping its section', () => {
    const before = setSection(state([tab('a', 'x'), tab('b', 'x')], null), 'a', 'git');
    const result = openOrFocusTab(before, { id: 'c', projectId: 'x' });
    expect(result).toEqual({ ok: true, tabId: 'a', state: { ...before, activeTabId: 'a' } });
  });

  it('prefers the tab already on show among several of the project', () => {
    const before = state([tab('a', 'x'), tab('b', 'x')], 'b');
    const result = openOrFocusTab(before, { id: 'c', projectId: 'x' });
    expect(result.ok && result.state).toBe(before);
    expect(result.ok && result.tabId).toBe('b');
  });

  it('focuses at the limit but does not open', () => {
    expect(openOrFocusTab(full(), { id: 'more', projectId: 'p-t3' }).ok).toBe(true);
    expect(openOrFocusTab(full(), { id: 'more', projectId: 'other' })).toEqual({ ok: false, reason: 'tab-limit' });
  });
});

describe('focusTab and activeTab', () => {
  it('shows a tab or All projects, and ignores an unknown id', () => {
    const before = state([tab('a')], null);
    expect(activeTab(before)).toBeNull();
    expect(activeTab(focusTab(before, 'a'))).toEqual(tab('a'));
    expect(focusTab(focusTab(before, 'a'), null).activeTabId).toBeNull();
    expect(focusTab(before, 'x')).toBe(before);
    expect(focusTab(before, null)).toBe(before);
  });
});

describe('retargetTab', () => {
  it('changes only that tab’s project, which lands on Metrics and keeps the view', () => {
    const before = setBoardView(setSection(state([tab('a', 'x'), tab('b', 'x')], 'a'), 'a', 'git'), 'a', 'canvas');
    expect(retargetTab(before, 'a', 'y').tabs).toEqual([
      { id: 'a', projectId: 'y', section: 'metrics', boardView: 'canvas' },
      tab('b', 'x'),
    ]);
  });

  it('returns the same value for the same project or an unknown tab', () => {
    const before = state([tab('a', 'x')], 'a');
    expect(retargetTab(before, 'a', 'x')).toBe(before);
    expect(retargetTab(before, 'z', 'y')).toBe(before);
  });
});

describe('setSection', () => {
  it('sets the section of a project tab', () => {
    expect(setSection(state([tab('a')], 'a'), 'a', 'git').tabs[0]?.section).toBe('git');
  });

  it('ignores a section a project tab does not have, and any change to a section tab', () => {
    const before = openSectionTab(state([tab('a')], 'a'), 'runs');
    expect(setSection(before, 'a', 'catalog')).toBe(before);
    expect(setSection(before, 'a', 'runs')).toBe(before);
    expect(setSection(before, 'section-runs', 'git')).toBe(before);
  });

  it('returns the same value when nothing changes', () => {
    const before = state([tab('a')], 'a');
    expect(setSection(before, 'a', 'metrics')).toBe(before);
    expect(setBoardView(before, 'a', 'board')).toBe(before);
    expect(setSidebarCollapsed(before, false)).toBe(before);
  });
});

describe('closeTab', () => {
  const three = (active: string | null) => state([tab('a'), tab('b'), tab('c')], active);

  it('closing the tab on show opens the right neighbor, else the left, else All projects', () => {
    expect(closeTab(three('b'), 'b').activeTabId).toBe('c');
    expect(closeTab(three('c'), 'c').activeTabId).toBe('b');
    expect(closeTab(state([tab('a')], 'a'), 'a')).toEqual(state([], null));
  });

  it('closing another tab keeps the one on show', () => {
    expect(closeTab(three('b'), 'a')).toEqual(state([tab('b'), tab('c')], 'b'));
    expect(closeTab(three(null), 'a').activeTabId).toBeNull();
  });

  it('ignores a tab that is not open', () => {
    const before = three('a');
    expect(closeTab(before, 'x')).toBe(before);
  });
});

describe('moveTab', () => {
  const three = state([tab('a'), tab('b'), tab('c')], 'b');

  it('moves a tab to the given index, clamped, keeping the tab on show', () => {
    expect(ids(moveTab(three, 'a', 2))).toEqual(['b', 'c', 'a']);
    expect(ids(moveTab(three, 'c', -5))).toEqual(['c', 'a', 'b']);
    expect(ids(moveTab(three, 'a', 99))).toEqual(['b', 'c', 'a']);
    expect(moveTab(three, 'a', 2).activeTabId).toBe('b');
  });

  it('returns the same value when nothing moves', () => {
    expect(moveTab(three, 'a', 0)).toBe(three);
    expect(moveTab(three, 'x', 1)).toBe(three);
  });
});

describe('pruneTabs', () => {
  const before = state([tab('a', 'x'), tab('b', 'y'), tab('c', 'x')], 'c');

  it('closes every tab of a gone project and shows All projects when the one on show went', () => {
    expect(pruneTabs(before, new Set(['y']))).toEqual({
      state: state([tab('b', 'y')], null),
      closed: [tab('a', 'x'), tab('c', 'x')],
      closedActive: true,
    });
  });

  it('keeps the tab on show when only others went', () => {
    const pruned = pruneTabs(before, new Set(['x']));
    expect(pruned.state.activeTabId).toBe('c');
    expect(pruned.closedActive).toBe(false);
  });

  it('returns the same value when every project is still there', () => {
    const pruned = pruneTabs(before, new Set(['x', 'y', 'z']));
    expect(pruned.state).toBe(before);
    expect(pruned.closed).toEqual([]);
  });
});

describe('section tabs', () => {
  it('opens one tab per section at the end, and focuses it the next time', () => {
    const once = openSectionTab(state([tab('a')], 'a'), 'settings');
    expect(ids(once)).toEqual(['a', 'section-settings']);
    expect(once.activeTabId).toBe('section-settings');
    const again = openSectionTab(focusTab(once, 'a'), 'settings');
    expect(again).toEqual(once);
  });

  it('stays open when its projects are pruned', () => {
    const before = openSectionTab(state([tab('a')], null), 'runs');
    expect(ids(pruneTabs(before, new Set()).state)).toEqual(['section-runs']);
  });

  it('opens at the limit of project tabs', () => {
    expect(openSectionTab(full(), 'account').tabs).toHaveLength(MAX_NAVIGATION_TABS + 1);
  });
});

describe('the tab menu', () => {
  const three = () => state([tab('a'), tab('b'), tab('c')], 'a');
  const opened = (result: ReturnType<typeof openTab>) => (result.ok ? result.state : null);

  it('opens a new tab to the left or right of another', () => {
    expect(opened(openTabBeside(three(), { id: 'n', projectId: 'p' }, 'b', 'right'))?.tabs.map((each) => each.id)).toEqual(['a', 'b', 'n', 'c']);
    expect(opened(openTabBeside(three(), { id: 'n', projectId: 'p' }, 'b', 'left'))?.tabs.map((each) => each.id)).toEqual(['a', 'n', 'b', 'c']);
    expect(opened(openTabBeside(three(), { id: 'n', projectId: 'p' }, 'b', 'left'))?.activeTabId).toBe('n');
  });

  it('never puts a new tab or a copy among the pinned ones', () => {
    const pinned = setPinned(setPinned(three(), 'a', true), 'b', true);
    expect(ids(opened(openTabBeside(pinned, { id: 'n', projectId: 'p' }, 'a', 'left'))!)).toEqual(['a', 'b', 'n', 'c']);
    const copy = opened(duplicateTab(pinned, 'a', 'd'))!;
    expect(ids(copy)).toEqual(['a', 'b', 'd', 'c']);
    expect(copy.tabs[2]).not.toHaveProperty('pinned');
  });

  it('duplicates the project, section and Board view to the right', () => {
    const before = setBoardView(setSection(three(), 'b', 'git'), 'b', 'canvas');
    expect(opened(duplicateTab(before, 'b', 'd'))?.tabs[2]).toEqual({ id: 'd', projectId: 'p-b', section: 'git', boardView: 'canvas' });
  });

  it('refuses a new tab or a copy past the limit', () => {
    expect(openTabBeside(full(), { id: 'n', projectId: 'p' }, 't1', 'right')).toEqual({ ok: false, reason: 'tab-limit' });
    expect(duplicateTab(full(), 't1', 'n')).toEqual({ ok: false, reason: 'tab-limit' });
  });

  it('pins to the end of the pinned tabs and unpins to the start of the rest', () => {
    const pinned = setPinned(setPinned(three(), 'c', true), 'b', true);
    expect(ids(pinned)).toEqual(['c', 'b', 'a']);
    const unpinned = setPinned(pinned, 'c', false);
    expect(ids(unpinned)).toEqual(['b', 'c', 'a']);
    expect(unpinned.tabs[1]).not.toHaveProperty('pinned');
    expect(setPinned(unpinned, 'c', false)).toBe(unpinned);
  });

  it('never moves a tab across the pinned ones', () => {
    const pinned = setPinned(setPinned(three(), 'a', true), 'b', true);
    expect(ids(moveTab(pinned, 'c', 0))).toEqual(['a', 'b', 'c']);
    expect(ids(moveTab(pinned, 'a', 2))).toEqual(['b', 'a', 'c']);
  });

  it('closes every other unpinned tab, section tabs too, and shows the kept tab if needed', () => {
    const before = focusTab(openSectionTab(setPinned(three(), 'c', true), 'runs'), 'a');
    const after = closeOtherTabs(before, 'b');
    expect(ids(after)).toEqual(['c', 'b']);
    expect(after.activeTabId).toBe('b');
    expect(closeOtherTabs(focusTab(before, 'c'), 'b').activeTabId).toBe('c');
    expect(closeOtherTabs(after, 'b')).toBe(after);
  });
});
