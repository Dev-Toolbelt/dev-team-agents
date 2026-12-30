// @vitest-environment jsdom
/**
 * The workspace shell (ADR-0124): sections that mount once and keep their drafts, the guards on
 * closing and switching a tab, tabs of unbound projects, notification routing and the reload of
 * sibling tabs after a save.
 */
import './setup.js';
import '@testing-library/jest-dom/vitest';

import { act, cleanup, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { App } from '../../src/renderer/App.js';
import type { WorkflowHistoryEntry, WorkflowStartAnswer } from '../../src/shared/api.js';
import type { NavigationState } from '../../src/shared/navigationState.js';
import { DEFAULT_NAVIGATION_STATE } from '../../src/shared/navigationState.js';
import { boardProject, boardSession, tasksOf } from '../fixtures/board.js';
import {
  closeButton,
  projectState,
  projectTab,
  projectTabButton,
  renderProject,
  sectionButton,
  sectionState,
  Shell,
  TAB_ID,
  tabStrip,
} from './projectShell.js';
import {
  boardFeed,
  cliResolutionFound,
  environment,
  fail,
  fakeBridge,
  installBridge,
  ok,
  project,
  workflowDefinition,
  workflowSnapshot,
} from './support.js';

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const two = () => [project(), project({ project_id: 'proj-2', path: '/repo/project-2' })];
const list = (projects = two()) => vi.fn(() => Promise.resolve(ok({ current: '2.48.0', projects })));

const twoTabs = (activeTabId: string | null = TAB_ID, section: 'preferences' | 'board' = 'preferences'): NavigationState => ({
  ...DEFAULT_NAVIGATION_STATE,
  tabs: [
    { id: TAB_ID, projectId: 'proj-1', section, boardView: 'board' },
    { id: 'tab-2', projectId: 'proj-2', section: 'preferences', boardView: 'board' },
  ],
  activeTabId,
});

function renderShell(initialState: NavigationState, overrides: Parameters<typeof fakeBridge>[0] = {}) {
  const bridge = fakeBridge({ listProjects: list(), ...overrides });
  installBridge(bridge);
  const view = render(<Shell environment={environment()} initialState={initialState} />);
  return { bridge, view, user: userEvent.setup() };
}

const edit = async (user: ReturnType<typeof userEvent.setup>) => user.click(await screen.findByRole('switch', { name: 'Learn before every commit' }));

describe('sections', () => {
  it('mounts a section on its first visit and keeps it, draft and all, across sections', async () => {
    const { bridge, user } = renderProject({ section: 'git' });
    await screen.findByRole('navigation', { name: 'Sections' });
    expect(bridge.projectPreferences).not.toHaveBeenCalled();

    await user.click(sectionButton('Preferences'));
    await edit(user);
    await user.click(sectionButton('Credentials'));
    await user.click(sectionButton('Preferences'));
    expect(screen.getByRole('switch', { name: 'Learn before every commit' })).toBeInTheDocument();
    expect(screen.getAllByText('1 unsaved change').length).toBeGreaterThan(0);
    expect(bridge.projectPreferences).toHaveBeenCalledOnce();
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  it('keeps each tab’s draft when the tab changes, and marks the tab', async () => {
    const { user } = renderShell(twoTabs());
    await edit(user);
    expect(projectTab('project-1')).toHaveAccessibleName(/unsaved changes/);

    await user.click(projectTabButton('project-2'));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    await user.click(projectTabButton('project-1'));
    expect(screen.getAllByText('1 unsaved change').length).toBeGreaterThan(0);
  });

  it('has one header per section and no old settings header', async () => {
    renderProject();
    expect(await screen.findByRole('heading', { level: 2, name: 'Preferences' })).toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: /· Settings/ })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Back to Projects' })).not.toBeInTheDocument();
  });

  it('keeps a kanban filter when the tab changes and comes back', async () => {
    // The shell's board reads the real clock, so the sessions are dated now to fall inside the period.
    const recent = Math.floor(Date.now() / 1000);
    const sessions = [
      boardSession({ session_id: 's1', last_activity_at: recent, tasks: tasksOf('a-', 1, 1, 0) }),
      boardSession({ session_id: 's2', last_activity_at: recent, tasks: tasksOf('b-', 1, 0, 0) }),
    ];
    const feed = boardFeed({ projects: [boardProject({ project_id: 'proj-1', root: '/repo/project-1', sessions })] });
    const { user } = renderShell(twoTabs(TAB_ID, 'board'), { taskBoard: vi.fn(() => Promise.resolve(feed)) });
    const chips = async () => within(await screen.findByRole('list', { name: 'Sessions' })).getAllByRole('button');
    await user.click((await chips())[1]!);
    const chosen = (await chips()).filter((chip) => chip.getAttribute('aria-pressed') === 'true').map((chip) => chip.textContent);

    await user.click(projectTabButton('project-2'));
    await user.click(projectTabButton('project-1'));
    expect((await chips()).filter((chip) => chip.getAttribute('aria-pressed') === 'true').map((chip) => chip.textContent)).toEqual(chosen);
    expect((await chips())[0]).toHaveAttribute('aria-pressed', 'false');
  });

  it('keeps the run history search when the tab changes and comes back', async () => {
    const { user } = renderShell(sectionState('runs', 'proj-1'), {
      workflowList: vi.fn(() => Promise.resolve(ok({ workflows: [], features: ['history'] }))),
      workflowHistory: vi.fn(() => Promise.resolve(ok({ runs: [], next_cursor: null, total: 0, facets: { projects: [], standalone: false } }))),
    });
    await user.type(await screen.findByRole('searchbox', { name: 'Search by name' }), 'acme');
    await user.click(projectTabButton('project-1'));
    await user.click(screen.getByRole('tab', { name: 'Runs' }));
    expect(screen.getByRole('searchbox', { name: 'Search by name' })).toHaveValue('acme');
  });

  it('labels tabs with the app’s own name, and tells two same-named folders apart', async () => {
    const projects = [
      project({ project_id: 'proj-1', path: '/work/acme/storefront' }),
      project({ project_id: 'proj-2', path: '/play/storefront' }),
      project({ project_id: 'c0ffee-uuid', path: '/repo/shop' }),
    ];
    const tabs = projects.map((each, index) => ({ id: `tab-${index}`, projectId: each.project_id, section: 'preferences' as const, boardView: 'board' as const }));
    renderShell(
      { ...DEFAULT_NAVIGATION_STATE, tabs, activeTabId: null },
      { listProjects: list(projects), projectNames: vi.fn(() => Promise.resolve({ 'c0ffee-uuid': 'The Shop' })) },
    );
    expect(await screen.findByRole('tab', { name: /^storefront \(acme\)/ })).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: /^storefront \(play\)/ })).toBeInTheDocument();
    expect(await screen.findByRole('tab', { name: /^The Shop/ })).toBeInTheDocument();
    expect(screen.queryByRole('tab', { name: /c0ffee/ })).not.toBeInTheDocument();
  });

  it('keeps an open Pin dialog when the sidebar collapses', async () => {
    const { user } = renderProject();
    await user.click(await screen.findByRole('button', { name: 'Project menu for project-1' }));
    await user.click(screen.getByRole('button', { name: /^Pin/ }));
    const dialog = await screen.findByRole('dialog');
    act(() => {
      screen.getByRole('button', { name: 'Collapse sidebar', hidden: true }).click();
    });
    expect(screen.getByRole('button', { name: 'Expand sidebar', hidden: true })).toBeInTheDocument();
    expect(dialog).toBeInTheDocument();
  });

  it('keeps an open Unbind dialog when the sidebar collapses', async () => {
    const { user } = renderProject();
    await user.click(await screen.findByRole('button', { name: 'Project menu for project-1' }));
    await user.click(screen.getByRole('button', { name: /^Unbind/ }));
    const dialog = await screen.findByRole('dialog');
    act(() => {
      screen.getByRole('button', { name: 'Collapse sidebar', hidden: true }).click();
    });
    expect(screen.getByRole('button', { name: 'Expand sidebar', hidden: true })).toBeInTheDocument();
    expect(dialog).toBeInTheDocument();
  });
});

describe('closing and switching', () => {
  it('asks before closing a tab while an action runs', async () => {
    const stack = {
      project: 'app',
      working_dir: '/p',
      worktree: null,
      isolated: false,
      orphan: false,
      shared_name: false,
      config_files: ['/p/compose.yaml'],
      services: [{ service: 'web', container: 'app-web-1', state: 'exited', health: null, started_at: null, uptime_seconds: null, ports: [] }],
    };
    const engine = { available: true, reason: null, product: 'docker-desktop', context: 'desktop-linux', endpoint: null, remote: false, server_version: '27.3', compose_version: '2.29' };
    const answer = {
      status: { engine, stacks: [stack], orphans: [], warnings: [] },
      project: { has_compose: true, files_source: 'root', mapped_files: [], mapping_error: null, candidates: [], files_in_use: [], root_file: null },
    };
    const { user } = renderProject({
      section: 'docker',
      overrides: {
        dockerStatus: vi.fn(() => Promise.resolve(ok(answer))) as never,
        dockerUp: vi.fn(() => new Promise<never>(() => undefined)),
      },
    });
    await user.click(await screen.findByRole('button', { name: /^Up app/ }));
    await screen.findByText('Starting…');
    await user.click(closeButton());
    const dialog = await screen.findByRole('dialog');
    expect(within(dialog).getByText('Close the tab while an action runs?')).toBeInTheDocument();
    await user.keyboard('{Escape}');
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(projectTab()).toBeInTheDocument();
  });

  it('filters Runs by the project of the tab it is opened from', async () => {
    const history = vi.fn(() => Promise.resolve(ok({ runs: [], next_cursor: null, total: 0, facets: { projects: [], standalone: false } })));
    const { user } = renderShell(projectState('metrics'), {
      workflowList: vi.fn(() => Promise.resolve(ok({ workflows: [], features: ['history'] }))),
      workflowHistory: history,
    });
    await screen.findByRole('navigation', { name: 'Sections' });
    await user.click(sectionButton('Runs'));
    const filter = await screen.findByRole('combobox', { name: 'Project' });
    expect(filter).toHaveValue('proj-1');
    expect(projectTab('project-1')).toHaveAccessibleName(/Metrics/);

    await user.click(projectTabButton('project-1'));
    await user.click(screen.getByRole('button', { name: 'project-1, switch project' }));
    await user.click(await screen.findByRole('option', { name: /project-2/ }));
    await user.click(sectionButton('Runs'));
    expect(filter).toHaveValue('proj-2');
    await waitFor(() => expect(JSON.stringify(history.mock.lastCall)).toContain('proj-2'));

    await user.click(screen.getByRole('tab', { name: 'All projects' }));
    await user.click(sectionButton('Runs'));
    expect(filter).toHaveValue('all');
    expect(screen.getAllByRole('tab', { name: 'Runs' })).toHaveLength(1);
  });

  it('asks before closing a tab with unsaved edits, and focuses the neighbor after', async () => {
    const { user } = renderShell(twoTabs());
    await edit(user);
    await user.click(closeButton('project-1'));
    const dialog = await screen.findByRole('dialog');
    expect(within(dialog).getByText('Close the tab and discard unsaved changes?')).toBeInTheDocument();
    await user.click(within(dialog).getByRole('button', { name: 'Keep editing' }));
    expect(projectTab('project-1')).toBeInTheDocument();
    expect(screen.getAllByText('1 unsaved change').length).toBeGreaterThan(0);

    await user.click(closeButton('project-1'));
    await user.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Discard and close' }));
    expect(projectTab('project-1')).not.toBeInTheDocument();
    await waitFor(() => expect(projectTab('project-2')).toHaveFocus());
    expect(projectTab('project-2')).toHaveAttribute('aria-selected', 'true');
  });

  it('focuses All projects after closing the only tab', async () => {
    const { user } = renderProject();
    await edit(user);
    await user.click(closeButton());
    await user.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Discard and close' }));
    await waitFor(() => expect(screen.getByRole('tab', { name: 'All projects' })).toHaveFocus());
  });

  it('closes a clean tab without asking', async () => {
    const { user } = renderProject();
    await screen.findByRole('switch', { name: 'Learn before every commit' });
    await user.click(closeButton());
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(projectTab()).not.toBeInTheDocument();
  });

  it('asks before the switcher changes the project of a tab with unsaved edits, landing on Metrics', async () => {
    const { user } = renderShell(projectState('preferences'));
    await edit(user);
    await user.click(screen.getByRole('button', { name: 'project-1, switch project' }));
    await user.click(await screen.findByRole('option', { name: /project-2/ }));
    const dialog = await screen.findByRole('dialog');
    expect(within(dialog).getByText('Switch project and discard unsaved changes?')).toBeInTheDocument();
    await user.click(within(dialog).getByRole('button', { name: 'Discard and switch' }));
    expect(projectTab('project-2')).toHaveAttribute('aria-selected', 'true');
    expect(projectTab('project-1')).not.toBeInTheDocument();
    expect(sectionButton('Metrics')).toHaveAttribute('aria-current', 'page');
    expect(screen.queryByText('1 unsaved change')).not.toBeInTheDocument();
  });
});

describe('the tab limit', () => {
  it('says so instead of opening another tab', async () => {
    const state: NavigationState = {
      ...DEFAULT_NAVIGATION_STATE,
      tabs: Array.from({ length: 50 }, (_, index) => ({ id: `tab-${index}`, projectId: 'proj-1', section: 'board' as const, boardView: 'board' as const })),
    };
    const view = renderShell(state);
    view.view.rerender(<Shell environment={environment()} initialState={state} request={{ projectId: 'proj-2', healthCheck: false, nonce: 1 }} />);
    expect(await screen.findByText('Too many open tabs')).toBeInTheDocument();
    expect(screen.getAllByRole('tab')).toHaveLength(51);
  });
});

describe('unbound projects', () => {
  it('closes the tabs of a project missing from a successful list, says so and shows All projects', async () => {
    renderShell(twoTabs(), { listProjects: list([two()[1]!]) });
    // A project this window never saw has no name to say.
    expect(await screen.findByText('A tab was closed because its project is no longer bound.')).toBeInTheDocument();
    expect(projectTab('project-1')).not.toBeInTheDocument();
    expect(projectTab('project-2')).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: 'All projects' })).toHaveAttribute('aria-selected', 'true');
  });

  it('names the project that went away while its tab was on show', async () => {
    const listProjects = list();
    const { user } = renderShell(twoTabs(null), { listProjects });
    await screen.findByRole('tab', { name: /^project-1/ });
    listProjects.mockImplementation(() => Promise.resolve(ok({ current: '2.48.0', projects: [two()[1]!] })));
    await user.click(projectTabButton('project-2'));
    await user.click(screen.getByRole('tab', { name: 'All projects' }));
    expect(await screen.findByText('project-1 is no longer bound, so its tab was closed.')).toBeInTheDocument();
  });

  it('closes nothing when the list fails', async () => {
    renderShell(twoTabs(), { listProjects: vi.fn(() => Promise.resolve(fail('no list'))) });
    expect(await screen.findByText('no list')).toBeInTheDocument();
    expect(screen.getAllByRole('tab')).toHaveLength(3);
  });

  it('keeps the tab of a bound project whose folder is missing', async () => {
    renderShell(projectState('preferences'), { listProjects: list([project({ path_exists: false })]) });
    await screen.findByRole('switch', { name: 'Learn before every commit' });
    expect(projectTab('project-1')).toBeInTheDocument();
  });
});

const waitingRun: WorkflowHistoryEntry = {
  run_id: 'w1',
  workflow: 'static-site',
  kind: 'project',
  destination: 'project',
  path: '/repo/project-1',
  project_id: 'proj-1',
  provider: 'claude',
  label: 'Static site · Acme',
  origin: 'app',
  started_at: 1_790_000_000,
  finished_at: null,
  status: 'needs-input',
  failed_step: null,
  waiting_on: 'approval',
  stop_cause: null,
  written_count: 0,
  resumable: true,
  folder_exists: true,
  workspace: false,
};

const runsTab: NavigationState = sectionState('runs', 'proj-1');

const withHistory = (overrides: Parameters<typeof fakeBridge>[0] = {}) => ({
  workflowList: vi.fn(() => Promise.resolve(ok({ workflows: [workflowDefinition()], features: ['history', 'run-ref'] }))),
  workflowHistory: vi.fn(() => Promise.resolve(ok({ runs: [waitingRun], next_cursor: null, total: 1, facets: { projects: [], standalone: false } }))),
  ...overrides,
});

/** Resume asked from the tab's history, with the answer held until the caller releases it. */
async function resumeFromTheTab(overrides: Parameters<typeof fakeBridge>[0] = {}) {
  let release: (answer: WorkflowStartAnswer) => void = () => undefined;
  const workflowResume = vi.fn(() => new Promise<WorkflowStartAnswer>((resolve) => (release = resolve)));
  const shell = renderShell(runsTab, withHistory({ workflowResume, ...overrides }));
  await shell.user.click(await screen.findByRole('button', { name: 'Resume' }));
  const answer = () =>
    act(async () => {
      release({ started: true, snapshot: workflowSnapshot({ projectPath: '/repo/project-1', run_id: 'w1' }) });
      await Promise.resolve();
    });
  return { ...shell, answer, workflowResume, release: (value: WorkflowStartAnswer) => release(value) };
}

describe('run details', () => {
  const runsStripTab = () => screen.getByRole('tab', { name: 'Runs' });
  const queryRunTab = () => screen.queryByRole('tab', { name: /^Static site/ });
  const runTab = () => screen.getByRole('tab', { name: /^Static site/ });

  it('opens the run’s own tab for a run resumed from the Runs tab after that was closed, and Minimize goes back to the list', async () => {
    const { user, answer } = await resumeFromTheTab();
    await user.click(closeButton('Runs'));
    expect(screen.queryByRole('tab', { name: 'Runs' })).not.toBeInTheDocument();
    await answer();

    expect(runTab()).toHaveAttribute('aria-selected', 'true');
    await user.click(await screen.findByRole('button', { name: 'Minimize' }));
    expect(runsStripTab()).toHaveAttribute('aria-selected', 'true');
    expect(queryRunTab()).not.toBeInTheDocument();
  });

  it('opens the run’s tab when the project’s tab was closed because it was unbound', async () => {
    const listProjects = list();
    const { user, answer } = await resumeFromTheTab({ listProjects });
    // The list is read again each time All projects comes back on show.
    await user.click(screen.getByRole('tab', { name: 'All projects' }));
    await user.click(runsStripTab());
    listProjects.mockImplementation(() => Promise.resolve(ok({ current: '2.48.0', projects: [two()[1]!] })));
    await user.click(screen.getByRole('tab', { name: 'All projects' }));
    await waitFor(() => expect(projectTab('project-1')).not.toBeInTheDocument());
    await answer();

    expect(runTab()).toHaveAttribute('aria-selected', 'true');
    expect(await screen.findByRole('button', { name: 'Minimize' })).toBeInTheDocument();
  });

  it('resumes from the detail the run it shows, by its id', async () => {
    const { user, release, workflowResume } = await resumeFromTheTab();
    expect(workflowResume).toHaveBeenLastCalledWith('/repo/project-1', 'static-site', 'w1');
    await act(async () => {
      release({ started: true, snapshot: workflowSnapshot({ projectPath: '/repo/project-1', run_id: 'w2', state: 'ended', end: { reason: 'failed', failed_step: null } }) });
      await Promise.resolve();
    });
    // The history row behind the detail has a Resume of its own; a failed detail offers it in its header and in its alert.
    const inDetail = () => screen.queryAllByRole('button', { name: 'Resume' }).filter((button) => button.closest('tr') === null);
    await waitFor(() => expect(inDetail()).not.toHaveLength(0));
    await user.click(inDetail()[0]!);
    expect(workflowResume).toHaveBeenLastCalledWith('/repo/project-1', 'static-site', 'w2');
  });

  it('leaves the history unfiltered when a run’s detail opens over a project tab', async () => {
    const workflowHistory = vi.fn(() => Promise.resolve(ok({ runs: [waitingRun], next_cursor: null, total: 1, facets: { projects: [], standalone: false } })));
    const { user, answer } = await resumeFromTheTab({ workflowHistory });
    await user.click(projectTabButton('project-1'));
    await answer();

    expect(runTab()).toHaveAttribute('aria-selected', 'true');
    expect(await screen.findByRole('button', { name: 'Minimize' })).toBeInTheDocument();
    expect(JSON.stringify(workflowHistory.mock.calls)).not.toContain('projectIds');
  });

  it('shows the filtered list, not the detail left open, when Runs is opened from a project tab', async () => {
    const { user, answer } = await resumeFromTheTab();
    await answer();
    expect(await screen.findByRole('button', { name: 'Minimize' })).toBeInTheDocument();

    await user.click(projectTabButton('project-1'));
    await user.click(sectionButton('Runs'));
    expect(await screen.findByRole('searchbox', { name: 'Search by name' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Minimize' })).not.toBeInTheDocument();
  });
});

describe('the loading screen', () => {
  it('shows neither sidebar nor tab strip until the start-up checks end', async () => {
    let release: () => void = () => undefined;
    const resolveCli = vi.fn(() => new Promise<ReturnType<typeof cliResolutionFound>>((resolve) => (release = () => resolve(cliResolutionFound()))));
    installBridge(fakeBridge({ resolveCli }));
    render(<App />);
    expect(await screen.findByText(/running the first-run checks/i)).toBeInTheDocument();
    expect(screen.queryByRole('navigation', { name: 'Sections' })).not.toBeInTheDocument();
    expect(screen.queryByRole('tablist')).not.toBeInTheDocument();

    await act(async () => {
      release();
      await Promise.resolve();
    });
    expect(await screen.findByRole('navigation', { name: 'Sections' })).toBeInTheDocument();
    expect(screen.getByRole('tablist')).toBeInTheDocument();
  });
});

describe('notifications', () => {
  it('focuses the project’s tab in the section it is on', async () => {
    const bridge = fakeBridge({ listProjects: list() });
    installBridge(bridge);
    const state = twoTabs(null);
    const view = render(<Shell environment={environment()} initialState={state} />);
    await screen.findByRole('tab', { name: /^project-2/ });
    view.rerender(<Shell environment={environment()} initialState={state} request={{ projectId: 'proj-2', healthCheck: false, nonce: 1 }} />);
    await waitFor(() => expect(projectTab('project-2')).toHaveAttribute('aria-selected', 'true'));
    expect(sectionButton('Preferences')).toHaveAttribute('aria-current', 'page');
    expect(within(tabStrip()).getAllByRole('tab')).toHaveLength(3);
  });

  it('opens a tab on Health check, even over unsaved settings, and returns focus to the bell', async () => {
    const bridge = fakeBridge({ listProjects: list() });
    installBridge(bridge);
    const state = projectState('preferences');
    const view = render(<Shell environment={environment()} initialState={state} />);
    const user = userEvent.setup();
    await edit(user);
    view.rerender(<Shell environment={environment()} initialState={state} request={{ projectId: 'proj-2', healthCheck: true, nonce: 1 }} />);

    const check = await screen.findByRole('group', { name: 'Health check' });
    await waitFor(() => expect(check).toHaveFocus());
    expect(bridge.projectHealthCheck).toHaveBeenCalledWith('proj-2');
    await user.keyboard('{Escape}');
    await waitFor(() => expect(screen.getByRole('button', { name: /^Notifications/ })).toHaveFocus());
    await user.click(projectTabButton('project-1'));
    expect(screen.getAllByText('1 unsaved change').length).toBeGreaterThan(0);
  });
});

describe('sibling tabs', () => {
  it('reload after a save and keep their drafts', async () => {
    const state: NavigationState = {
      ...DEFAULT_NAVIGATION_STATE,
      tabs: [TAB_ID, 'tab-2'].map((id) => ({ id, projectId: 'proj-1', section: 'preferences' as const, boardView: 'board' as const })),
      activeTabId: TAB_ID,
    };
    const { bridge, user } = renderShell(state);
    await screen.findByRole('switch', { name: 'Learn before every commit' });
    const [first, second] = screen.getAllByRole('tab', { name: /^project-1/ });
    await user.click(second!);
    await screen.findByRole('switch', { name: 'Learn before every commit' });
    await user.click(screen.getByRole('switch', { name: 'Anonymous usage telemetry' }));
    expect(bridge.projectPreferences).toHaveBeenCalledTimes(2);

    await user.click(first!);
    await edit(user);
    await user.click(screen.getByRole('button', { name: /^Save/ }));
    // The saving tab reloads once and its sibling once.
    await waitFor(() => expect(bridge.projectPreferences).toHaveBeenCalledTimes(4));

    await user.click(second!);
    expect(screen.getAllByText('1 unsaved change').length).toBeGreaterThan(0);
  });
});

describe('Account', () => {
  it('is a section of the sidebar, with the focus on the person', async () => {
    const { user } = renderProject();
    await screen.findByRole('navigation', { name: 'Sections' });
    await user.click(sectionButton('Account'));
    expect(await screen.findByRole('heading', { level: 2, name: 'Account' })).toBeInTheDocument();
    await waitFor(() => expect(document.getElementById('account-heading')).not.toBeNull());
    expect(await screen.findByRole('tab', { name: /^project-1/ })).toBeInTheDocument();
  });
});
