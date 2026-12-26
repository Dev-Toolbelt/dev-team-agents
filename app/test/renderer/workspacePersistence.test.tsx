// @vitest-environment jsdom
/**
 * The workspace tabs across a restart (ADR-0124): what is restored and what mounts for it, when it
 * is written back, and that a failed read, write or project list costs no tab.
 */
import './setup.js';
import '@testing-library/jest-dom/vitest';

import { act, cleanup, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { App } from '../../src/renderer/App.js';
import { SAVE_DELAY_MS } from '../../src/renderer/navigation/navigationStorage.js';
import { useWorkspace, WorkspaceProvider, type Workspace } from '../../src/renderer/navigation/WorkspaceProvider.js';
import { workspacePanelId } from '../../src/renderer/navigation/WorkspaceTab.js';
import type { DevteamBridge } from '../../src/shared/api.js';
import { DEFAULT_NAVIGATION_STATE, type NavigationState, type NavigationStateAnswer } from '../../src/shared/navigationState.js';
import { projectState, projectTab, sectionButton, Shell, TAB_ID, sectionState } from './projectShell.js';
import { authState, blockedState, deferred, environment, fail, fakeBridge, installBridge, ok, project } from './support.js';

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.restoreAllMocks();
});

const listed = (...ids: string[]) =>
  vi.fn(() =>
    Promise.resolve(ok({ current: '2.48.0', projects: ids.map((id) => project({ project_id: id, path: `/repo/${id.replace('proj', 'project')}` })) })),
  );

const saved: NavigationState = {
  tabs: [
    { id: TAB_ID, projectId: 'proj-1', section: 'preferences', boardView: 'board' },
    { id: 'tab-2', projectId: 'proj-2', section: 'git', boardView: 'canvas' },
  ],
  activeTabId: TAB_ID,
  sidebarCollapsed: true,
};

const restoring = (state: NavigationState) => vi.fn(() => Promise.resolve(state));
const panel = (tabId: string | null) => document.getElementById(workspacePanelId(tabId));
const pause = () => act(() => new Promise<void>((resolve) => window.setTimeout(resolve, SAVE_DELAY_MS + 100)));

function renderRestarted(overrides: Partial<DevteamBridge>) {
  const bridge = fakeBridge({ listProjects: listed('proj-1', 'proj-2'), navigationState: restoring(saved), ...overrides });
  installBridge(bridge);
  render(<Shell environment={environment()} />);
  return { bridge, user: userEvent.setup() };
}

describe('restoring', () => {
  it('brings back the tabs, section and sidebar, and mounts only the tab on show', async () => {
    const { bridge } = renderRestarted({});

    expect(await screen.findByRole('heading', { level: 2, name: 'Preferences' })).toBeInTheDocument();
    await waitFor(() => expect(projectTab('project-2')).toBeInTheDocument());
    expect(projectTab('project-1')).toHaveAttribute('aria-selected', 'true');
    expect(screen.getByRole('button', { name: 'Expand sidebar' })).toBeInTheDocument();
    expect(panel(TAB_ID)).toBeInTheDocument();
    expect(panel(null)).not.toBeInTheDocument();
    expect(panel('tab-2')).not.toBeInTheDocument();

    await pause();
    expect(bridge.saveNavigationState).not.toHaveBeenCalled();
  });

  it('keeps every restored field in what it writes next', async () => {
    const { bridge, user } = renderRestarted({});
    await screen.findByRole('heading', { level: 2, name: 'Preferences' });
    await user.click(screen.getByRole('button', { name: 'Expand sidebar' }));

    await waitFor(() => expect(bridge.saveNavigationState).toHaveBeenCalledWith({ ...saved, sidebarCollapsed: false }));
  });

  it('draws nothing until the saved tabs are read', async () => {
    const read = deferred<NavigationState>();
    const bridge = fakeBridge({ listProjects: listed('proj-1', 'proj-2'), navigationState: vi.fn(() => read.promise) });
    installBridge(bridge);
    render(<Shell environment={environment()} />);
    expect(screen.queryByRole('navigation', { name: 'Sections' })).not.toBeInTheDocument();

    await act(() => Promise.resolve(read.resolve(saved)));
    expect(screen.getByRole('navigation', { name: 'Sections' })).toBeInTheDocument();
    expect(panel(null)).not.toBeInTheDocument();
    expect(bridge.saveNavigationState).not.toHaveBeenCalled();
  });

  it('starts from the default when the read is rejected, and navigates', async () => {
    const { bridge, user } = renderRestarted({ navigationState: vi.fn(() => Promise.reject(new Error('no main process'))) });
    await screen.findByRole('navigation', { name: 'Sections' });
    expect(panel(null)).toBeInTheDocument();
    expect(projectTab('project-1')).not.toBeInTheDocument();

    await user.click(sectionButton('Settings'));
    await waitFor(() =>
      expect(bridge.saveNavigationState).toHaveBeenCalledWith(sectionState('settings')),
    );
  });
});

describe('unbound projects', () => {
  it.each([
    ['is still loading', vi.fn(() => new Promise<never>(() => undefined))],
    ['failed', vi.fn(() => Promise.resolve(fail('list failed')))],
    ['was rejected', vi.fn(() => Promise.reject(new Error('gone')))],
  ])('keeps every tab while the project list %s', async (_case, listProjects) => {
    const { bridge } = renderRestarted({ listProjects });
    await screen.findByRole('navigation', { name: 'Sections' });
    await pause();

    expect(screen.getAllByRole('tab')).toHaveLength(3);
    expect(bridge.saveNavigationState).not.toHaveBeenCalled();
  });

  it('drops them once the list answers, and saves the result', async () => {
    const { bridge } = renderRestarted({ listProjects: listed('proj-1') });

    await waitFor(() => expect(bridge.saveNavigationState).toHaveBeenCalledWith({ ...saved, tabs: [saved.tabs[0]] }));
    expect(projectTab('project-2')).not.toBeInTheDocument();
    expect(panel(TAB_ID)).toBeInTheDocument();
  });
});

describe('saving', () => {
  function mountProvider(overrides: Partial<DevteamBridge> = {}) {
    const bridge = fakeBridge(overrides);
    installBridge(bridge);
    const held: { current: Workspace | null } = { current: null };
    function Probe() {
      held.current = useWorkspace();
      return null;
    }
    vi.useFakeTimers();
    const view = render(
      <WorkspaceProvider initialState={projectState('git')}>
        <Probe />
      </WorkspaceProvider>,
    );
    const change = (run: (workspace: Workspace) => void) => act(() => run(held.current!));
    const elapse = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));
    return { bridge, view, change, elapse, workspace: () => held.current! };
  }

  it('writes once, with the last state, after the changes stop', async () => {
    const { bridge, change, elapse } = mountProvider();
    change((each) => each.setSection(TAB_ID, 'docker'));
    await elapse(SAVE_DELAY_MS - 1);
    change((each) => each.setSidebarCollapsed(true));
    await elapse(SAVE_DELAY_MS - 1);
    expect(bridge.saveNavigationState).not.toHaveBeenCalled();

    await elapse(1);
    expect(bridge.saveNavigationState).toHaveBeenCalledOnce();
    expect(bridge.saveNavigationState).toHaveBeenCalledWith({ ...projectState('docker'), sidebarCollapsed: true });
  });

  it('writes the outline panel with the tabs', async () => {
    const { bridge, change, elapse } = mountProvider();
    change((each) => each.setOutline({ width: 400 }));
    change((each) => each.setOutline({ collapsed: true }));
    await elapse(SAVE_DELAY_MS);
    expect(bridge.saveNavigationState).toHaveBeenCalledOnce();
    expect(bridge.saveNavigationState).toHaveBeenCalledWith({ ...projectState('git'), outline: { collapsed: true, width: 400 } });
  });

  it('[spec:canvas-view#S27] writes each project\'s cleared sessions, and forgets restored ones', async () => {
    const { bridge, change, elapse } = mountProvider();
    change((each) => each.clearSessions('proj-1', { s1: 500, s2: 200 }));
    change((each) => each.clearSessions('proj-2', { s3: 300 }));
    change((each) => each.restoreSessions('proj-1', ['s2']));
    await elapse(SAVE_DELAY_MS);
    expect(bridge.saveNavigationState).toHaveBeenCalledOnce();
    expect(bridge.saveNavigationState).toHaveBeenCalledWith({ ...projectState('git'), clearedSessions: { 'proj-2': { s3: 300 }, 'proj-1': { s1: 500 } } });
  });

  it('writes nothing for a change that changes nothing', async () => {
    const { bridge, view, change, elapse } = mountProvider();
    change((each) => each.setSection(TAB_ID, 'git'));
    await elapse(SAVE_DELAY_MS);
    window.dispatchEvent(new Event('pagehide'));
    view.unmount();
    expect(bridge.saveNavigationState).not.toHaveBeenCalled();
  });

  it.each([
    ['the page goes away', () => window.dispatchEvent(new Event('pagehide'))],
    ['the provider unmounts', (unmount: () => void) => unmount()],
  ])('flushes a pending write when %s', async (_case, leave) => {
    const { bridge, view, change, elapse } = mountProvider();
    change((each) => each.setSection(TAB_ID, 'docker'));
    act(() => {
      leave(view.unmount);
    });
    expect(bridge.saveNavigationState).toHaveBeenCalledWith(projectState('docker'));

    await elapse(SAVE_DELAY_MS);
    expect(bridge.saveNavigationState).toHaveBeenCalledOnce();
  });

  it.each([
    ['refused', () => Promise.resolve<NavigationStateAnswer>({ ok: false, message: 'read-only' })],
    ['rejected', () => Promise.reject(new Error('disk full'))],
  ])('keeps navigating in memory when the write is %s', async (_case, answer) => {
    const { bridge, change, elapse, workspace } = mountProvider({ saveNavigationState: vi.fn(answer) });
    change((each) => each.setSection(TAB_ID, 'docker'));
    await elapse(SAVE_DELAY_MS);
    change((each) => each.setSection(TAB_ID, 'plugins'));
    await elapse(SAVE_DELAY_MS);

    expect(workspace().state).toEqual(projectState('plugins'));
    expect(bridge.saveNavigationState).toHaveBeenCalledTimes(2);
  });
});

describe('a restored Account section', () => {
  const onAccount: NavigationState = sectionState('account');

  it('survives the account check at start-up', async () => {
    const check = deferred<ReturnType<typeof ok<ReturnType<typeof authState>>>>();
    const bridge = fakeBridge({ navigationState: restoring(onAccount), authCheck: vi.fn(() => check.promise) });
    installBridge(bridge);
    render(<App />);
    await screen.findByText(/checking your account/i);

    await act(() => Promise.resolve(check.resolve(ok(authState()))));
    await screen.findByRole('navigation', { name: 'Sections' });
    expect(sectionButton('Account')).toHaveAttribute('aria-current', 'page');
    await pause();
    expect(bridge.saveNavigationState).not.toHaveBeenCalled();
  });

  it('is left when the account turns out to be locked', async () => {
    const bridge = fakeBridge({
      navigationState: restoring(onAccount),
      authCheck: vi.fn(() => Promise.resolve(ok(blockedState('banned'), { outcome: 'findings' as const }))),
    });
    installBridge(bridge);
    render(<App />);

    await waitFor(() => expect(bridge.saveNavigationState).toHaveBeenCalledWith(DEFAULT_NAVIGATION_STATE));
  });
});
