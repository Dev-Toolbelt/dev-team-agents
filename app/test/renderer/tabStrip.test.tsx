// @vitest-environment jsdom
/**
 * The workspace tab strip (ADR-0124): manual activation, the keys, drag and drop, and where focus
 * lands after a close.
 */
import './setup.js';
import '@testing-library/jest-dom/vitest';

import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useState } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { ProjectsDirectoryProvider } from '../../src/renderer/navigation/ProjectsDirectory.js';
import { TabStrip, stripTabId, type TabStripProps } from '../../src/renderer/navigation/TabStrip.js';
import { closeTab, focusTab, moveTab } from '../../src/renderer/navigation/workspaceTabs.js';
import { DEFAULT_NAVIGATION_STATE, type NavigationState, type NavigationTab, type ProjectSectionId } from '../../src/shared/navigationState.js';
import { fakeBridge, installBridge, ok, project } from './support.js';

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const PATHS: Readonly<Record<string, string>> = { alpha: '/work/alpha', shop: '/acme/store', other: '/globex/store' };

const tab = (id: string, projectId: string, section: ProjectSectionId = 'board'): NavigationTab => ({
  id,
  projectId,
  section,
  boardView: 'board',
});

const THREE = [tab('t1', 'alpha'), tab('t2', 'shop', 'git'), tab('t3', 'other')];

function makeSpies() {
  return {
    onSelect: vi.fn<TabStripProps['onSelect']>(),
    onClose: vi.fn<TabStripProps['onClose']>(),
    onMove: vi.fn<TabStripProps['onMove']>(),
    onOpenProject: vi.fn<TabStripProps['onOpenProject']>(),
  };
}

type Spies = ReturnType<typeof makeSpies>;

/** The strip over the real tab model, so focus is checked against the state it would really get. */
function Harness({ spies, start, ...props }: { spies: Spies; start: NavigationState } & Partial<TabStripProps>) {
  const [state, setState] = useState(start);
  return (
    <TabStrip
      tabs={state.tabs}
      activeTabId={state.activeTabId}
      panelId={(id) => `panel-${id ?? 'all'}`}
      onSelect={(id) => {
        spies.onSelect(id);
        setState((each) => focusTab(each, id));
      }}
      onClose={(id) => {
        spies.onClose(id);
        setState((each) => closeTab(each, id));
      }}
      onMove={(id, to) => {
        spies.onMove(id, to);
        setState((each) => moveTab(each, id, to));
      }}
      onOpenProject={spies.onOpenProject}
      {...props}
    />
  );
}

async function mount(options: { activeTabId?: string | null; props?: Partial<TabStripProps> } = {}) {
  installBridge(
    fakeBridge({
      listProjects: vi.fn(() =>
        Promise.resolve(ok({ current: '2.48.0', projects: Object.entries(PATHS).map(([id, path]) => project({ project_id: id, path })) })),
      ),
    }),
  );
  const spies = makeSpies();
  const start = { ...DEFAULT_NAVIGATION_STATE, tabs: THREE, activeTabId: options.activeTabId === undefined ? 't2' : options.activeTabId };
  render(
    <ProjectsDirectoryProvider>
      <Harness spies={spies} start={start} {...options.props} />
    </ProjectsDirectoryProvider>,
  );
  await screen.findByRole('tab', { name: /^alpha · Board/ });
  return spies;
}

const tabNamed = (name: string) => screen.getByRole('tab', { name });
const names = () => screen.getAllByRole('tab').map((each) => each.getAttribute('aria-label'));

describe('TabStrip — what it shows', () => {
  it('puts the fixed All projects tab first, then project and section, telling equal names apart', async () => {
    await mount();

    expect(names()).toEqual(['All projects', 'alpha · Board', 'store (acme) · Git', 'store (globex) · Board']);
    expect(tabNamed('store (acme) · Git')).toHaveAttribute('aria-selected', 'true');
    expect(tabNamed('store (acme) · Git')).toHaveAttribute('aria-controls', 'panel-t2');
    expect(tabNamed('store (acme) · Git')).toHaveAttribute('id', stripTabId('t2'));
    expect(tabNamed('All projects')).not.toHaveAttribute('draggable');
  });

  it('keeps only tabs inside the tab list, with "+" and the bell outside it', async () => {
    await mount({ props: { bell: <button type="button">Bell</button> } });
    const list = screen.getByRole('tablist', { name: 'Open projects' });

    for (const each of within(list).getAllByRole('tab')) expect(each.querySelector('button, a, input')).toBeNull();
    expect(within(list).queryAllByRole('button')).toEqual([]);
    expect(list).not.toContainElement(screen.getByRole('button', { name: 'Open a project in a new tab' }));
    expect(list).not.toContainElement(screen.getByRole('button', { name: 'Bell' }));
    expect(tabNamed('alpha · Board').closest('.no-drag')).not.toBeNull();
  });

  it('keeps the bell clear of the window edge', async () => {
    await mount({ props: { bell: <button type="button">Bell</button> } });

    expect(screen.getByRole('button', { name: 'Bell' }).parentElement).toHaveClass('mr-3', 'no-drag');
  });

  it('marks a tab with unsaved edits', async () => {
    await mount({ props: { unsavedTabIds: new Set(['t1']) } });

    expect(tabNamed('alpha · Board, unsaved changes').querySelector('[data-unsaved]')).not.toBeNull();
    expect(tabNamed('store (acme) · Git').querySelector('[data-unsaved]')).toBeNull();
  });

  it('scrolls the tab on show into view', async () => {
    const scrolled = vi.spyOn(Element.prototype, 'scrollIntoView');
    await mount();
    scrolled.mockClear();

    await userEvent.click(tabNamed('store (globex) · Board'));

    expect(scrolled.mock.instances).toContain(screen.getByTestId('workspace-tab-t3'));
  });
});

describe('TabStrip — keys', () => {
  it('moves focus with arrows, Home and End without opening, and opens with Enter or Space', async () => {
    const spies = await mount();
    const user = userEvent.setup();
    tabNamed('store (acme) · Git').focus();

    await user.keyboard('{ArrowRight}');
    expect(tabNamed('store (globex) · Board')).toHaveFocus();
    await user.keyboard('{ArrowRight}');
    expect(tabNamed('All projects')).toHaveFocus();
    await user.keyboard('{ArrowLeft}');
    expect(tabNamed('store (globex) · Board')).toHaveFocus();
    await user.keyboard('{Home}');
    expect(tabNamed('All projects')).toHaveFocus();
    await user.keyboard('{End}');
    expect(tabNamed('store (globex) · Board')).toHaveFocus();
    expect(spies.onSelect).not.toHaveBeenCalled();

    await user.keyboard('{Enter}');
    expect(spies.onSelect).toHaveBeenLastCalledWith('t3');
    await user.keyboard('{Home} ');
    expect(spies.onSelect).toHaveBeenLastCalledWith(null);
  });

  it('reorders with Ctrl or Cmd+Shift+arrows, keeps focus and announces the new position', async () => {
    const spies = await mount();
    const user = userEvent.setup();
    tabNamed('alpha · Board').focus();

    await user.keyboard('{Control>}{Shift>}{ArrowRight}{/Shift}{/Control}');

    expect(spies.onMove).toHaveBeenLastCalledWith('t1', 1);
    expect(tabNamed('alpha · Board')).toHaveFocus();
    expect(screen.getByText('alpha moved to position 2 of 3')).toHaveAttribute('aria-live', 'polite');

    await user.keyboard('{Meta>}{Shift>}{ArrowLeft}{/Shift}{/Meta}');
    expect(spies.onMove).toHaveBeenLastCalledWith('t1', 0);
  });

  it('never moves the All projects tab, nor a tab before it', async () => {
    const spies = await mount();
    const user = userEvent.setup();
    tabNamed('All projects').focus();
    await user.keyboard('{Control>}{Shift>}{ArrowRight}{/Shift}{/Control}{Delete}');
    tabNamed('alpha · Board').focus();
    await user.keyboard('{Control>}{Shift>}{ArrowLeft}{/Shift}{/Control}');

    expect(spies.onMove).not.toHaveBeenCalled();
    expect(spies.onClose).not.toHaveBeenCalled();
  });

  it.each([
    ['the tab on show, to its right-hand neighbor', 'store (acme) · Git', 'store (globex) · Board'],
    ['the last tab, to the one left of it', 'store (globex) · Board', 'store (acme) · Git'],
    ['another tab, to the one that takes its place', 'alpha · Board', 'store (acme) · Git'],
  ])('keeps focus in the strip after Delete closes %s', async (_case, closed, focused) => {
    await mount();
    tabNamed(closed).focus();

    await userEvent.keyboard('{Delete}');

    await waitFor(() => expect(screen.queryByRole('tab', { name: closed })).toBeNull());
    expect(screen.getByRole('tab', { name: new RegExp(focused.replace(/[()]/g, '\\$&')) })).toHaveFocus();
  });

  it('focuses the neighbor once a close the caller held back happens', async () => {
    installBridge(fakeBridge());
    const spies = makeSpies();
    const strip = (tabs: readonly NavigationTab[], activeTabId: string | null) => (
      <ProjectsDirectoryProvider>
        <TabStrip tabs={tabs} activeTabId={activeTabId} panelId={() => undefined} {...spies} />
      </ProjectsDirectoryProvider>
    );
    const view = render(strip(THREE, 't1'));
    const first = screen.getByTestId('workspace-tab-t1').querySelector('button')!;
    first.focus();
    await userEvent.keyboard('{Delete}');
    expect(first).toHaveFocus();

    view.rerender(strip(THREE.slice(1), 't2'));

    expect(screen.getByTestId('workspace-tab-t2').querySelector('button')).toHaveFocus();
  });
});

describe('TabStrip — pointer', () => {
  it('closes by the close button and by a middle click', async () => {
    const spies = await mount();

    await userEvent.click(screen.getByTestId('workspace-tab-t1').querySelector('[aria-label="Close alpha · Board"]')!);
    expect(spies.onClose).toHaveBeenLastCalledWith('t1');

    fireEvent(screen.getByTestId('workspace-tab-t3'), new MouseEvent('auxclick', { bubbles: true, button: 1 }));
    expect(spies.onClose).toHaveBeenLastCalledWith('t3');
  });

  it('reorders by drag and drop', async () => {
    const spies = await mount();
    const dataTransfer = { setData: vi.fn(), effectAllowed: '', dropEffect: '' };

    fireEvent.dragStart(screen.getByTestId('workspace-tab-t1'), { dataTransfer });
    fireEvent.dragOver(screen.getByTestId('workspace-tab-t3'), { dataTransfer, clientX: 10 });
    fireEvent.drop(screen.getByTestId('workspace-tab-t3'), { dataTransfer });

    expect(spies.onMove).toHaveBeenCalledWith('t1', 2);
    expect(names().slice(1)).toEqual(['store (acme) · Git', 'store (globex) · Board', 'alpha · Board']);
  });

  it('opens a project in a new tab from "+", without an All projects entry', async () => {
    const spies = await mount();

    await userEvent.click(screen.getByRole('button', { name: 'Open a project in a new tab' }));
    expect(screen.queryByRole('option', { name: 'All projects' })).toBeNull();
    await userEvent.click(screen.getByRole('option', { name: 'alpha' }));

    expect(spies.onOpenProject).toHaveBeenCalledWith('alpha');
  });
});
