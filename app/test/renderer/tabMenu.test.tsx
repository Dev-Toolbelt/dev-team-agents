// @vitest-environment jsdom
/**
 * The project tab's context menu, pinned tabs, the section tabs, the Docker warnings' dismissal and
 * the project name in Preferences (ADR-0124, amended).
 */
import './setup.js';
import '@testing-library/jest-dom/vitest';

import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { DEFAULT_NAVIGATION_STATE, type NavigationState } from '../../src/shared/navigationState.js';
import { projectState, projectTab, projectTabButton, renderProject, sectionButton, Shell, TAB_ID } from './projectShell.js';
import { environment, fakeBridge, installBridge, ok, project } from './support.js';

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const two = () => [project(), project({ project_id: 'proj-2', path: '/repo/project-2' })];

const tabs = (): NavigationState => ({
  ...DEFAULT_NAVIGATION_STATE,
  tabs: [
    { id: TAB_ID, projectId: 'proj-1', section: 'preferences', boardView: 'board' },
    { id: 'tab-2', projectId: 'proj-2', section: 'git', boardView: 'board' },
  ],
  activeTabId: TAB_ID,
});

function renderShell(initialState: NavigationState, overrides: Parameters<typeof fakeBridge>[0] = {}) {
  const bridge = fakeBridge({ listProjects: vi.fn(() => Promise.resolve(ok({ current: '2.48.0', projects: two() }))), ...overrides });
  installBridge(bridge);
  render(<Shell environment={environment()} initialState={initialState} />);
  return { bridge, user: userEvent.setup() };
}

const names = () => screen.getAllByRole('tab', { hidden: false }).map((each) => each.getAttribute('aria-label'));
const stripNames = () => within(screen.getByRole('tablist', { name: 'Open projects' })).getAllByRole('tab').map((each) => each.getAttribute('aria-label'));
const openMenu = async (name = 'project-1') => {
  const tab = await screen.findByRole('tab', { name: new RegExp(`^${name}`) });
  fireEvent.contextMenu(tab);
  return screen.findByRole('menu');
};
const choose = async (user: ReturnType<typeof userEvent.setup>, item: string, name?: string) => {
  const menu = await openMenu(name);
  await user.click(within(menu).getByRole('menuitem', { name: item }));
};
const edit = async (user: ReturnType<typeof userEvent.setup>) => user.click(await screen.findByRole('switch', { name: 'Learn before every commit' }));

describe('the tab menu', () => {
  it('lists its entries in order, each with an icon', async () => {
    renderShell(tabs());
    const items = within(await openMenu()).getAllByRole('menuitem');
    expect(items.map((each) => each.textContent)).toEqual([
      'New tab to the right',
      'New tab to the left',
      'Reload',
      'Duplicate',
      'Pin',
      'Close other tabs',
      'Close',
    ]);
    for (const each of items) expect(each.querySelector('svg')).not.toBeNull();
  });

  it.each(['{Shift>}{F10}{/Shift}', '{ContextMenu}'])('opens from the keyboard with %s', async (keys) => {
    const { user } = renderShell(tabs());
    (await screen.findByRole('tab', { name: /^project-1/ })).focus();
    await user.keyboard(keys);
    expect(await screen.findByRole('menu')).toBeInTheDocument();
    await user.keyboard('{Escape}');
    await waitFor(() => expect(projectTab('project-1')).toHaveFocus());
  });

  it('pins a tab: compact, first, no close button, and not closed by Delete or Ctrl+W', async () => {
    const { user } = renderShell(tabs());
    await choose(user, 'Pin', 'project-2');
    await waitFor(() => expect(stripNames()).toEqual(['All projects', 'project-2 · Git, pinned', 'project-1 · Preferences']));
    const pinned = screen.getByRole('tab', { name: 'project-2 · Git, pinned' });
    expect(pinned).not.toHaveTextContent('project-2');
    expect(pinned.closest('[data-pinned]')?.querySelector('button[aria-label^="Close"]')).toBeNull();
    await user.click(pinned);
    await user.keyboard('{Delete}{Control>}w{/Control}');
    expect(stripNames()).toHaveLength(3);

    await choose(user, 'Unpin', 'project-2');
    await waitFor(() => expect(stripNames()).toEqual(['All projects', 'project-2 · Git', 'project-1 · Preferences']));
  });

  it('closes a pinned tab from the menu', async () => {
    const { user } = renderShell(tabs());
    await choose(user, 'Pin', 'project-2');
    await choose(user, 'Close', 'project-2');
    await waitFor(() => expect(projectTab('project-2')).not.toBeInTheDocument());
  });

  it('duplicates a tab to its right', async () => {
    const { user } = renderShell(tabs());
    await choose(user, 'Duplicate', 'project-2');
    await waitFor(() => expect(stripNames()).toEqual(['All projects', 'project-1 · Preferences', 'project-2 · Git', 'project-2 · Git']));
  });

  it.each([
    ['New tab to the right', ['All projects', 'project-1 · Preferences', 'project-2 · Metrics', 'project-2 · Git']],
    ['New tab to the left', ['All projects', 'project-2 · Metrics', 'project-1 · Preferences', 'project-2 · Git']],
  ])('%s asks for the project and puts it there', async (item, expected) => {
    const { user } = renderShell(tabs());
    await screen.findByRole('tab', { name: /^project-2/ });
    await choose(user, item);
    await user.click(await screen.findByRole('option', { name: /project-2/ }));
    await waitFor(() => expect(stripNames()).toEqual(expected));
  });

  it('offers only bound projects beside a tab, since a new one could not keep the position', async () => {
    const { user } = renderShell(tabs());
    await screen.findByRole('tab', { name: /^project-2/ });
    await choose(user, 'New tab to the right');
    await screen.findByRole('option', { name: /project-2/ });
    expect(screen.queryByRole('button', { name: 'New project' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Bind project' })).not.toBeInTheDocument();

    await user.keyboard('{Escape}');
    await user.click(screen.getByRole('button', { name: 'Open a project in a new tab' }));
    expect(await screen.findByRole('button', { name: 'New project' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Bind project' })).toBeInTheDocument();
  });

  it('closes the other unpinned tabs, section tabs included, after asking about unsaved edits', async () => {
    const { user } = renderShell(tabs());
    await edit(user);
    await user.click(sectionButton('Settings'));
    expect(await screen.findByRole('tab', { name: 'Settings' })).toHaveAttribute('aria-selected', 'true');
    await choose(user, 'Close other tabs', 'project-2');
    const dialog = await screen.findByRole('dialog');
    expect(within(dialog).getByText('Close the other tabs and discard unsaved changes?')).toBeInTheDocument();
    await user.click(within(dialog).getByRole('button', { name: 'Discard and close' }));
    await waitFor(() => expect(stripNames()).toEqual(['All projects', 'project-2 · Git']));
    expect(projectTab('project-2')).toHaveAttribute('aria-selected', 'true');
  });

  it('reloads a tab: asks while it has unsaved edits, then reads its data again', async () => {
    const { bridge, user } = renderShell(tabs());
    await edit(user);
    await choose(user, 'Reload');
    const dialog = await screen.findByRole('dialog');
    expect(within(dialog).getByText('Reload the tab and discard unsaved changes?')).toBeInTheDocument();
    await user.click(within(dialog).getByRole('button', { name: 'Discard and reload' }));
    await waitFor(() => expect(bridge.projectPreferences).toHaveBeenCalledTimes(2));
    expect(screen.queryByText('1 unsaved change')).not.toBeInTheDocument();
    expect(bridge.listProjects).toHaveBeenCalledTimes(2);
    expect(names().length).toBeGreaterThan(0);
  });
});

describe('section tabs', () => {
  it('opens one tab per section from a project tab, leaving that tab as it was', async () => {
    const { user } = renderShell(tabs());
    await screen.findByRole('switch', { name: 'Learn before every commit' });
    await user.click(sectionButton('Runs'));
    await user.click(projectTabButton('project-1'));
    await user.click(sectionButton('Runs'));
    expect(stripNames()).toEqual(['All projects', 'project-1 · Preferences', 'project-2 · Git', 'Runs']);
    expect(screen.queryByRole('menu')).not.toBeInTheDocument();
    expect(sectionButton('Projects')).toBeInTheDocument();
    await user.click(screen.getByRole('tab', { name: 'Runs' }));
    await user.keyboard('{Control>}w{/Control}');
    expect(screen.queryByRole('tab', { name: 'Runs' })).not.toBeInTheDocument();
  });

  it('keeps only Projects in the All projects tab', async () => {
    const { user } = renderShell(tabs());
    await user.click(screen.getByRole('tab', { name: 'All projects' }));
    await user.click(sectionButton('Catalog'));
    expect(screen.getByRole('tab', { name: 'Catalog' })).toHaveAttribute('aria-selected', 'true');
    expect(screen.getByRole('tab', { name: 'All projects' })).toHaveAttribute('aria-selected', 'false');
    await user.click(sectionButton('Projects'));
    expect(screen.getByRole('tab', { name: 'All projects' })).toHaveAttribute('aria-selected', 'true');
  });
});

const dockerStatus = (warnings: readonly string[]) =>
  ok({
    status: {
      engine: { available: true, reason: null, product: 'docker-desktop', context: 'desktop-linux', endpoint: null, remote: false, server_version: '27.3', compose_version: '2.29' },
      stacks: [],
      orphans: [],
      warnings,
    },
    project: null,
  } as never);

describe('the Docker warnings', () => {
  const alert = () => screen.queryByText('one is wrong');

  async function dismissed(warnings: { current: readonly string[] }) {
    const view = renderProject({
      section: 'docker',
      overrides: { dockerStatus: vi.fn(() => Promise.resolve(dockerStatus(warnings.current))) },
    });
    await view.user.click(await screen.findByRole('button', { name: 'Dismiss Docker warnings' }));
    expect(alert()).not.toBeInTheDocument();
    return view;
  }

  it('stay dismissed while a tab of the project is open, and come back when it is opened again', async () => {
    const { user } = await dismissed({ current: ['one is wrong'] });
    await user.click(sectionButton('Preferences'));
    await user.click(sectionButton('Docker'));
    await waitFor(() => expect(screen.getByRole('button', { name: 'Refresh' })).toBeEnabled());
    expect(alert()).not.toBeInTheDocument();

    await user.keyboard('{Control>}w{/Control}');
    await user.click(screen.getByRole('button', { name: 'Open a project in a new tab' }));
    await user.click(await screen.findByRole('option', { name: /project-1/ }));
    await user.click(sectionButton('Docker'));
    expect(await screen.findByText('one is wrong')).toBeInTheDocument();
  });

  it('come back when the list changes', async () => {
    const warnings = { current: ['one is wrong'] as readonly string[] };
    const { user } = await dismissed(warnings);
    warnings.current = ['one is wrong', 'another'];
    await user.click(screen.getByRole('button', { name: 'Refresh' }));
    expect(await screen.findByText('another')).toBeInTheDocument();
  });
});

describe('the project name in Preferences', () => {
  it('renames the project, and the tab follows', async () => {
    const renameProject = vi.fn(() => Promise.resolve({ ok: true as const }));
    const { user } = renderShell(projectState('preferences'), { renameProject });
    // The form is in: the name field moves into its first tab then.
    await screen.findByRole('switch', { name: 'Learn before every commit' });
    const group = screen.getByRole('group', { name: 'Project name' });
    await user.click(within(group).getByRole('button', { name: 'project-1' }));
    await user.type(within(group).getByRole('textbox'), 'Shop{Enter}');
    expect(renameProject).toHaveBeenCalledWith('proj-1', 'Shop');
    expect(await screen.findByRole('tab', { name: 'Shop · Preferences' })).toBeInTheDocument();
  });

  async function typeName(user: ReturnType<typeof userEvent.setup>, name: string) {
    await screen.findByRole('switch', { name: 'Learn before every commit' });
    const group = screen.getByRole('group', { name: 'Project name' });
    await user.click(within(group).getByRole('button', { name: 'project-1' }));
    await user.type(within(group).getByRole('textbox'), name);
    return within(group).getByRole('textbox');
  }

  it.each(['Reload', 'Close'])('counts a half-typed name as unsaved and asks before %s', async (item) => {
    const { user } = renderShell(tabs());
    const field = await typeName(user, 'Shop');
    expect(projectTab('project-1')).toHaveAccessibleName(/unsaved changes/);
    await choose(user, item);
    const dialog = await screen.findByRole('dialog');
    expect(within(dialog).getByText('1 change to project-1 will be lost.')).toBeInTheDocument();
    await user.click(within(dialog).getByRole('button', { name: 'Keep editing' }));
    expect(field).toHaveValue('Shop');
  });

  it('stops counting the name once the edit is cancelled', async () => {
    const { user } = renderShell(tabs());
    const field = await typeName(user, 'Shop');
    await user.type(field, '{Escape}');
    expect(projectTab('project-1')).not.toHaveAccessibleName(/unsaved changes/);
  });
});

describe('what a tab announces', () => {
  it('names the menu key on project tabs only', async () => {
    const { user } = renderShell(tabs());
    await user.click(await screen.findByRole('button', { name: 'project-1, switch project' }));
    await user.keyboard('{Escape}');
    await user.click(sectionButton('Runs'));
    expect(projectTab('project-1')).toHaveAccessibleDescription(/Delete to close the tab, Shift\+F10 for its menu/);
    expect(screen.getByRole('tab', { name: 'Runs' })).toHaveAccessibleDescription(/Delete to close the tab/);
    expect(screen.getByRole('tab', { name: 'Runs' })).not.toHaveAccessibleDescription(/Shift\+F10/);
  });
});
