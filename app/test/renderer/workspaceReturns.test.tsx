// @vitest-environment jsdom
/**
 * The workspace shell (ADR-0124), what crosses a tab change: requests made before a screen mounts,
 * state held above the tab on show, hidden sections read again, and a project list that failed.
 */
import './setup.js';
import '@testing-library/jest-dom/vitest';

import { act, cleanup, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import type { WorkflowEventMessage }from '../../src/shared/api.js';
import { DEFAULT_NAVIGATION_STATE, type NavigationState, type ProjectSectionId } from '../../src/shared/navigationState.js';
import { boardProject, boardSession, tasksOf } from '../fixtures/board.js';
import { projectTabButton, renderProject, sectionButton, Shell, TAB_ID } from './projectShell.js';
import {
  boardFeed,
  deferred,
  environment,
  fail,
  fakeBridge,
  installBridge,
  ok,
  pluginList,
  project,
  workflowDefinition,
} from './support.js';

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const two = () => [project(), project({ project_id: 'proj-2', path: '/repo/project-2' })];

const twoTabs = (section: ProjectSectionId, second = 'proj-2'): NavigationState => ({
  ...DEFAULT_NAVIGATION_STATE,
  tabs: [
    { id: TAB_ID, projectId: 'proj-1', section, boardView: 'board' },
    { id: 'tab-2', projectId: second, section, boardView: 'board' },
  ],
  activeTabId: TAB_ID,
});

function renderShell(initialState: NavigationState, overrides: Parameters<typeof fakeBridge>[0] = {}) {
  const bridge = fakeBridge({ listProjects: vi.fn(() => Promise.resolve(ok({ current: '2.48.0', projects: two() }))), ...overrides });
  installBridge(bridge);
  render(<Shell environment={environment()} initialState={initialState} />);
  return { bridge, user: userEvent.setup() };
}

describe('an intake asked for before Projects mounts', () => {
  it('opens from a start card in a restored project tab', async () => {
    const tool = workflowDefinition({ name: 'logo-kit', title: 'Logo Kit' });
    const { user } = renderProject({
      section: 'preferences',
      overrides: {
        workflowList: vi.fn((kind?: string) =>
          Promise.resolve(ok({ workflows: kind === 'tool' ? [tool] : [], features: ['history'] })),
        ),
        workflowHistory: vi.fn(() => Promise.resolve(ok({ runs: [], next_cursor: null, total: 0, facets: { projects: [], standalone: false } }))),
      },
    });
    await screen.findByRole('navigation', { name: 'Sections' });
    await user.click(sectionButton('Runs'));

    // The history starts filtered by the project, and the start cards show all the same.
    expect((await screen.findAllByRole('button', { name: 'Clear filters' })).length).toBeGreaterThan(0);
    await user.click(await screen.findByRole('button', { name: 'Start Logo Kit' }));

    expect(await screen.findByRole('heading', { level: 2, name: /Logo Kit/ })).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: 'All projects' })).toHaveAttribute('aria-selected', 'true');
  });
});

describe('the health check', () => {
  it('keeps a running check and its result across a tab change', async () => {
    const answer = deferred<never>();
    const projectHealthCheck = vi.fn(() => answer.promise);
    const { user } = renderShell(twoTabs('preferences'), { projectHealthCheck });
    const openMenu = async (name: string) => user.click(await screen.findByRole('button', { name: `Project menu for ${name}` }));
    await openMenu('project-1');
    await user.click(screen.getByRole('button', { name: /^Run health check|^Health check$/ }));
    await user.keyboard('{Escape}');

    await user.click(projectTabButton('project-2'));
    await user.click(projectTabButton('project-1'));
    await openMenu('project-1');
    expect(screen.getByRole('button', { name: /Checking/ })).toBeDisabled();

    await act(() => {
      answer.resolve(ok({ status: 'ok', findings: [] }) as never);
      return Promise.resolve();
    });
    await user.keyboard('{Escape}');
    await user.click(projectTabButton('project-2'));
    await user.click(projectTabButton('project-1'));
    await openMenu('project-1');
    expect(within(screen.getByRole('group', { name: 'Health check' })).getByRole('status')).toBeInTheDocument();
    expect(projectHealthCheck).toHaveBeenCalledOnce();
  });
});

describe('a task dialog with the same card in two tabs', () => {
  it('gives the focus back to the card of the board that opened it', async () => {
    const recent = Math.floor(Date.now() / 1000);
    const sessions = [boardSession({ session_id: 's1', last_activity_at: recent, tasks: tasksOf('a-', 1, 0, 0) })];
    const feed = boardFeed({ projects: [boardProject({ project_id: 'proj-1', root: '/repo/project-1', sessions })] });
    const { user } = renderShell(twoTabs('board', 'proj-1'), { taskBoard: vi.fn(() => Promise.resolve(feed)) });
    const shownOpener = () => document.querySelector<HTMLElement>('[role="tabpanel"]:not([hidden]) [data-card-open]');
    await waitFor(() => expect(shownOpener()).not.toBeNull());
    await user.click(screen.getAllByRole('tab', { name: /^project-1/ })[1]!);
    await waitFor(() => expect(shownOpener()).not.toBeNull());
    const opener = shownOpener()!;

    await user.click(opener);
    await screen.findByRole('dialog');
    await user.keyboard('{Escape}');

    await waitFor(() => expect(opener).toHaveFocus());
  });
});

describe('the plugins of a project open in two tabs', () => {
  it('are read again when the section comes back on show', async () => {
    const projectPlugins = vi.fn(() => Promise.resolve(ok(pluginList())));
    const { user } = renderShell(twoTabs('plugins', 'proj-1'), { projectPlugins });
    await screen.findByRole('heading', { level: 4, name: 'Indexer' });
    expect(projectPlugins).toHaveBeenCalledTimes(1);
    await user.click(sectionButton('Preferences'));

    await user.click(sectionButton('Plugins'));

    await waitFor(() => expect(projectPlugins).toHaveBeenCalledTimes(2));
  });
});

describe('a hidden Library', () => {
  it('waits to read a run’s end until it is on show again', async () => {
    const listeners = new Set<(message: WorkflowEventMessage) => void>();
    const workflowOutputs = vi.fn(() => Promise.resolve(ok({ groups: [], count: 0 })));
    const { user } = renderProject({
      section: 'library',
      overrides: {
        workflowOutputs,
        onWorkflowEvent: vi.fn((listener: (message: WorkflowEventMessage) => void) => {
          listeners.add(listener);
          return () => listeners.delete(listener);
        }),
      },
    });
    await screen.findByText('This project has no generated files yet.');
    await user.click(sectionButton('Preferences'));

    act(() => {
      for (const listener of listeners) {
        listener({ projectPath: '/repo/project-1', event: { event: 'end' } } as unknown as WorkflowEventMessage);
      }
    });
    await act(() => Promise.resolve());
    expect(workflowOutputs).toHaveBeenCalledTimes(1);

    await user.click(sectionButton('Library'));
    await waitFor(() => expect(workflowOutputs).toHaveBeenCalledTimes(2));
  });
});

describe('restored tabs after a failed project list', () => {
  it('say the project is unavailable instead of loading', async () => {
    renderShell(twoTabs('preferences'), { listProjects: vi.fn(() => Promise.resolve(fail('no list'))) });
    expect(await screen.findByText('no list')).toBeInTheDocument();
    expect(screen.getAllByRole('tab', { name: /^Project unavailable/ })).toHaveLength(2);
    expect(screen.getByRole('button', { name: 'Project unavailable, switch project' })).toBeInTheDocument();
  });
});
