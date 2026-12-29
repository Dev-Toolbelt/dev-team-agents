// @vitest-environment jsdom
/**
 * The workspace tab shortcuts (ADR-0124): new tab, close tab and stepping through the tabs, on each
 * platform, with what they leave alone and where the focus ends up.
 */
import './setup.js';
import '@testing-library/jest-dom/vitest';

import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import type { NavigationState } from '../../src/shared/navigationState.js';
import { DEFAULT_NAVIGATION_STATE } from '../../src/shared/navigationState.js';
import { projectTab, projectTabButton, Shell, TAB_ID, tabStrip } from './projectShell.js';
import { environment, fakeBridge, installBridge, ok, project } from './support.js';

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const two = () => [project(), project({ project_id: 'proj-2', path: '/repo/project-2' })];

const twoTabs = (activeTabId: string | null = TAB_ID): NavigationState => ({
  ...DEFAULT_NAVIGATION_STATE,
  tabs: [
    { id: TAB_ID, projectId: 'proj-1', section: 'preferences', boardView: 'board' },
    { id: 'tab-2', projectId: 'proj-2', section: 'preferences', boardView: 'board' },
  ],
  activeTabId,
});

type Platform = 'MacIntel' | 'Win32' | 'Linux x86_64';

async function renderShell(initialState: NavigationState = twoTabs(), platform: Platform = 'Win32') {
  vi.spyOn(window.navigator, 'platform', 'get').mockReturnValue(platform);
  installBridge(fakeBridge({ listProjects: vi.fn(() => Promise.resolve(ok({ current: '2.48.0', projects: two() }))) }));
  render(<Shell environment={environment()} initialState={initialState} />);
  // The tabs take their names from the project list.
  await waitFor(() => expect(projectTab('project-1')).not.toBeNull());
  return userEvent.setup();
}

/** Dispatches on whatever holds the focus; `false` means the key was consumed. */
const press = (key: string, init: KeyboardEventInit = {}) => fireEvent.keyDown(document.activeElement ?? document.body, { key, ...init });

const shown = () => within(tabStrip()).getByRole('tab', { selected: true });
const newTabButton = () => screen.getByRole('button', { name: 'Open a project in a new tab' });
const pickerSearch = () => screen.queryByRole('combobox', { name: 'Search projects' });
const editable = () => screen.findByRole('switch', { name: 'Learn before every commit' });

describe.each([
  ['MacIntel', { metaKey: true }, { ctrlKey: true }, 'Meta', '⌘'],
  ['Win32', { ctrlKey: true }, { metaKey: true }, 'Control', 'Ctrl+'],
  ['Linux x86_64', { ctrlKey: true }, { metaKey: true }, 'Control', 'Ctrl+'],
] as const)('on %s', (platform, primary, other, ariaName, shownName) => {
  it('opens the picker with the new-tab key, and a second press keeps it open', async () => {
    await renderShell(twoTabs(), platform);
    expect(press('t', primary)).toBe(false);
    await waitFor(() => expect(pickerSearch()).toHaveFocus());
    press('t', primary);
    expect(pickerSearch()).not.toBeNull();
  });

  it('closes the tab on show with the close key, Caps Lock or not', async () => {
    await renderShell(twoTabs(), platform);
    expect(press('W', primary)).toBe(false);
    await waitFor(() => expect(projectTab('project-1')).toBeNull());
    expect(shown()).toBe(projectTab('project-2'));
  });

  it.each([
    ['the other modifier', other],
    ['both modifiers', { ...primary, ...other }],
    ['Alt added', { ...primary, altKey: true }],
    ['Shift added', { ...primary, shiftKey: true }],
    ['no modifier', {}],
  ])('leaves T and W alone with %s', async (_what, init) => {
    await renderShell(twoTabs(), platform);
    expect(press('t', init)).toBe(true);
    expect(press('w', init)).toBe(true);
    expect(pickerSearch()).toBeNull();
    expect(projectTab('project-1')).not.toBeNull();
  });

  it('steps through the tabs with Ctrl+Tab and Ctrl+Shift+Tab, wrapping through All projects', async () => {
    await renderShell(twoTabs(), platform);
    const all = screen.getByRole('tab', { name: 'All projects' });

    expect(press('Tab', { ctrlKey: true })).toBe(false);
    expect(shown()).toBe(projectTab('project-2'));
    press('Tab', { ctrlKey: true });
    expect(shown()).toBe(all);
    press('Tab', { ctrlKey: true });
    expect(shown()).toBe(projectTab('project-1'));
    press('Tab', { ctrlKey: true, shiftKey: true });
    expect(shown()).toBe(all);
    press('Tab', { ctrlKey: true, shiftKey: true });
    expect(shown()).toBe(projectTab('project-2'));
  });

  it.each([
    ['plain', {}],
    ['with Meta', { metaKey: true }],
    ['with Ctrl and Meta', { ctrlKey: true, metaKey: true }],
    ['with Ctrl and Alt', { ctrlKey: true, altKey: true }],
  ])('leaves Tab alone %s', async (_what, init) => {
    await renderShell(twoTabs(), platform);
    expect(press('Tab', init)).toBe(true);
    expect(shown()).toBe(projectTab('project-1'));
  });

  it('names the keys where the buttons are', async () => {
    await renderShell(twoTabs(), platform);
    expect(newTabButton()).toHaveAttribute('aria-keyshortcuts', `${ariaName}+T`);
    expect(projectTabButton('project-1').getAttribute('aria-keyshortcuts')).toContain(`${ariaName}+W`);
    expect(projectTabButton('project-2').getAttribute('aria-keyshortcuts')).not.toContain(`${ariaName}+W`);
    expect(screen.getByRole('tablist', { name: 'Open projects' })).toHaveAttribute('aria-keyshortcuts', 'Control+Tab Control+Shift+Tab');
    expect(document.querySelector(`button[title="Close tab (${shownName}W)"]`)).not.toBeNull();
  });
});

describe('closing', () => {
  it('asks first when the tab has unsaved edits, and Keep editing returns the focus to the field', async () => {
    const user = await renderShell();
    const field = await editable();
    await user.click(field);

    press('w', { ctrlKey: true });
    expect(await screen.findByRole('dialog')).toHaveTextContent('1 change to project-1 will be lost.');
    await user.click(screen.getByRole('button', { name: 'Keep editing' }));
    await waitFor(() => expect(field).toHaveFocus());
    expect(projectTab('project-1')).not.toBeNull();

    press('w', { ctrlKey: true });
    await user.click(await screen.findByRole('button', { name: 'Discard and close' }));
    await waitFor(() => expect(projectTab('project-2')).toHaveFocus());
    expect(projectTab('project-1')).toBeNull();
  });

  it('does nothing on All projects, but consumes the key', async () => {
    await renderShell(twoTabs(null));
    expect(press('w', { ctrlKey: true })).toBe(false);
    expect(projectTab('project-1')).not.toBeNull();
    expect(projectTab('project-2')).not.toBeNull();
    expect(screen.getByRole('tab', { name: 'All projects' })).toHaveAttribute('aria-selected', 'true');
  });

  it('ignores auto-repeat for new and close', async () => {
    await renderShell();
    expect(press('w', { ctrlKey: true, repeat: true })).toBe(false);
    expect(press('t', { ctrlKey: true, repeat: true })).toBe(false);
    expect(projectTab('project-1')).not.toBeNull();
    expect(pickerSearch()).toBeNull();
  });

  it('moves the focus from a field of the closed page to the page on show', async () => {
    const user = await renderShell();
    await user.click(screen.getByRole('button', { name: /^Preferences/ }));
    const panel = document.getElementById('workspace-panel-project-tab-1')!;
    panel.focus();
    press('w', { ctrlKey: true });
    await waitFor(() => expect(document.getElementById('workspace-panel-project-tab-2')).toHaveFocus());
  });

  it('moves the focus from the closed tab to the neighbor tab', async () => {
    await renderShell();
    projectTabButton('project-1').focus();
    press('w', { ctrlKey: true });
    await waitFor(() => expect(projectTab('project-2')).toHaveFocus());
  });

  it('leaves the focus on what stays visible', async () => {
    await renderShell();
    newTabButton().focus();
    press('w', { ctrlKey: true });
    await waitFor(() => expect(projectTab('project-1')).toBeNull());
    expect(newTabButton()).toHaveFocus();
  });

  it('lands on All projects when the last tab closes', async () => {
    await renderShell({ ...twoTabs(), tabs: twoTabs().tabs.slice(0, 1) });
    projectTabButton('project-1').focus();
    press('w', { ctrlKey: true });
    await waitFor(() => expect(screen.getByRole('tab', { name: 'All projects' })).toHaveFocus());
    expect(shown()).toBe(screen.getByRole('tab', { name: 'All projects' }));
  });
});

describe('what the shortcuts leave alone', () => {
  it('work with the focus in a text field', async () => {
    await renderShell();
    const input = document.createElement('input');
    document.getElementById('workspace-panel-project-tab-1')!.append(input);
    input.focus();
    press('Tab', { ctrlKey: true });
    expect(shown()).toBe(projectTab('project-2'));
    await waitFor(() => expect(document.getElementById('workspace-panel-project-tab-2')).toHaveFocus());
  });

  it('do nothing behind a modal dialog', async () => {
    const user = await renderShell();
    await user.click(await editable());
    press('w', { ctrlKey: true });
    await screen.findByRole('dialog');

    press('Tab', { ctrlKey: true });
    press('w', { ctrlKey: true });
    press('t', { ctrlKey: true });
    await user.click(screen.getByRole('button', { name: 'Keep editing' }));
    expect(projectTab('project-1')).toHaveAttribute('aria-selected', 'true');
    expect(pickerSearch()).toBeNull();
  });

  it('respect a key another handler already took', async () => {
    await renderShell();
    const take = (event: Event) => event.preventDefault();
    document.addEventListener('keydown', take);
    press('w', { ctrlKey: true });
    press('Tab', { ctrlKey: true });
    document.removeEventListener('keydown', take);
    expect(shown()).toBe(projectTab('project-1'));
  });

  it('stop with the shell', async () => {
    await renderShell();
    cleanup();
    expect(press('w', { ctrlKey: true })).toBe(true);
    expect(press('Tab', { ctrlKey: true })).toBe(true);
  });
});
