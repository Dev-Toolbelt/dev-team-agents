// @vitest-environment jsdom
/**
 * The sidebar on the Board (ADR-0124): a visit collapses it without touching the saved preference,
 * a visit being one tab on the Board. Also the mark of the Docker section.
 */
import './setup.js';
import '@testing-library/jest-dom/vitest';

import { act, cleanup, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { SAVE_DELAY_MS } from '../../src/renderer/navigation/navigationStorage.js';
import type { NavigationState } from '../../src/shared/navigationState.js';
import { projectState, projectTab, renderProject, sectionButton, Shell } from './projectShell.js';
import { environment, fakeBridge, installBridge, ok, project } from './support.js';

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const sidebarShows = (collapsed: boolean) =>
  expect(screen.getByRole('button', { name: collapsed ? 'Expand sidebar' : 'Collapse sidebar' })).toBeInTheDocument();
const toggle = () => screen.getByRole('button', { name: /^(Expand|Collapse) sidebar$/ });
const pause = () => act(() => new Promise<void>((resolve) => window.setTimeout(resolve, SAVE_DELAY_MS + 100)));

async function open(state: NavigationState) {
  const bridge = fakeBridge({
    listProjects: vi.fn(() =>
      Promise.resolve(
        ok({ current: '2.48.0', projects: [project(), project({ project_id: 'proj-2', path: '/repo/project-2' })] }),
      ),
    ),
    navigationState: vi.fn(() => Promise.resolve(state)),
  });
  installBridge(bridge);
  render(<Shell environment={environment()} />);
  await screen.findByRole('navigation', { name: 'Sections' });
  // Tabs are named once the project list loads, and `user.click(null)` clicks <body> without failing.
  await screen.findByRole('tab', { name: /^project-1/ });
  return { bridge, user: userEvent.setup() };
}

const saved = (bridge: ReturnType<typeof fakeBridge>) => vi.mocked(bridge.saveNavigationState).mock.calls.map(([state]) => state);

describe('the sidebar on the Board', () => {
  it('collapses on entering, keeps the clicked item focused, and comes back on leaving', async () => {
    const { bridge, user } = await open(projectState('git'));
    sidebarShows(false);

    await user.click(sectionButton('Board'));
    sidebarShows(true);
    expect(sectionButton('Board')).toHaveFocus();

    await user.click(sectionButton('Git'));
    sidebarShows(false);
    await pause();
    expect(saved(bridge).map((state) => state.sidebarCollapsed)).not.toContain(true);
  });

  it('stays expanded once expanded there, for that visit only, and persists nothing of it', async () => {
    const { bridge, user } = await open(projectState('board'));
    sidebarShows(true);
    await user.click(toggle());
    sidebarShows(false);
    await pause();
    expect(bridge.saveNavigationState).not.toHaveBeenCalled();
    sidebarShows(false);

    await user.click(sectionButton('Git'));
    await user.click(sectionButton('Board'));
    sidebarShows(true);
    expect(saved(bridge).every((state) => !state.sidebarCollapsed)).toBe(true);
  });

  it.each([false, true])('restores the saved preference (collapsed: %s) after a restart on the Board', async (preference) => {
    const { user } = await open({ ...projectState('board'), sidebarCollapsed: preference });
    sidebarShows(true);
    await user.click(sectionButton('Git'));
    sidebarShows(preference);
  });

  it('counts a change of workspace tab as entering and leaving', async () => {
    const state = projectState('git');
    const { user } = await open({
      ...state,
      tabs: [...state.tabs, { id: 'tab-2', projectId: 'proj-2', section: 'board', boardView: 'board' }],
    });
    sidebarShows(false);
    await user.click(projectTab('project-2')!);
    sidebarShows(true);
    await user.click(toggle());
    sidebarShows(false);
    await user.click(projectTab('project-1')!);
    sidebarShows(false);
    await user.click(projectTab('project-2')!);
    sidebarShows(true);
    await user.click(screen.getByRole('tab', { name: 'All projects' }));
    sidebarShows(false);
  });

  it('still writes the preference when the toggle is used off the Board', async () => {
    const { bridge, user } = await open(projectState('git'));
    await user.click(toggle());
    await waitFor(() => expect(bridge.saveNavigationState).toHaveBeenCalledWith({ ...projectState('git'), sidebarCollapsed: true }));
  });
});

describe('the Docker section', () => {
  it.each([false, true])('is drawn with the Docker mark, sized like the others (collapsed: %s)', async (collapsed) => {
    renderProject({ section: 'git' });
    await screen.findByRole('navigation', { name: 'Sections' });
    if (collapsed) await userEvent.setup().click(toggle());
    const mark = sectionButton('Docker').querySelector('svg')!;
    expect(mark).toHaveAttribute('fill', 'currentColor');
    expect(mark).toHaveAttribute('aria-hidden', 'true');
    expect(mark).toHaveClass('size-4');
    expect(mark).not.toHaveClass('lucide');
  });
});
