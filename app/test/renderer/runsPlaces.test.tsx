// @vitest-environment jsdom
/**
 * Run links by place (ADR-0124): each run has its own tab, Minimize returns to the tab and section it was
 * opened from, a closed tab is never returned to, and a visit may ask for a project's history.
 */
import './setup.js';
import '@testing-library/jest-dom/vitest';

import { act, cleanup, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useState } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { RunsProvider, useRuns, type RunsContextValue, type ShellPlace } from '../../src/renderer/runs/RunsProvider.js';
import { RunsScreen } from '../../src/renderer/runs/RunsScreen.js';
import type { WorkflowHistory, WorkflowSnapshot } from '../../src/shared/api.js';
import { onTaskTab, TaskPages } from './runsSupport.js';
import { fakeBridge, installBridge, ok, workflowDefinition, workflowSnapshot, workflowStep } from './support.js';

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const tool = workflowDefinition({ name: 'logo-kit', kind: 'tool', title: 'Logo Kit', steps: [{ id: 'logo-kit', title: 'Logo kit', approx_minutes: 3, kind: 'command' }] });
const history: WorkflowHistory = { runs: [], next_cursor: null, total: 0, facets: { projects: [{ project_id: 'p2', path: '/work/other' }], standalone: true } };

function bridge() {
  const fake = fakeBridge({
    workflowList: vi.fn((kind?: 'project' | 'tool') => Promise.resolve(ok({ workflows: kind === 'tool' ? [tool] : [workflowDefinition()], features: ['history', 'outputs', 'run-ref', 'label'] }))),
    workflowHistory: vi.fn(() => Promise.resolve(ok(history))),
  });
  installBridge(fake);
  return fake;
}

const running = (path: string, label: string): WorkflowSnapshot =>
  workflowSnapshot({ projectPath: path, workflow: 'logo-kit', run_id: `run-${path}`, label, steps: [workflowStep({ id: 'logo-kit', title: 'Logo kit', status: 'running', started_at: 1_790_000_000 })] });

let api: RunsContextValue;
let go: (place: ShellPlace) => void;
let shown: ShellPlace;
function Grab() {
  api = useRuns();
  return null;
}

const RUNS = 'section-runs';

function Shell({ initialProjectId }: { initialProjectId?: string }) {
  const [place, setPlace] = useState<ShellPlace>({ tabId: 'a', section: 'board' });
  go = setPlace;
  shown = place;
  return (
    <RunsProvider place={place} onNavigate={setPlace}>
      <Grab />
      <p data-testid="place">{`${place.tabId ?? 'all'}:${place.section}`}</p>
      <div hidden={place.section !== 'runs' || onTaskTab(place)}>
        <RunsScreen
          active={place.section === 'runs'}
          projectRequest={initialProjectId === undefined ? null : { project: initialProjectId, nonce: 1 }}
        />
      </div>
      <TaskPages place={place} />
    </RunsProvider>
  );
}

const adopt = (snapshot: WorkflowSnapshot) =>
  act(async () => {
    api.adoptRun(snapshot);
    await Promise.resolve();
  });
const move = (tabId: string | null, section: ShellPlace['section']) => act(() => go({ tabId, section }));
const open = (path: string) => act(() => api.openDetail({ path, workflow: 'logo-kit', runId: `run-${path}` }));
const anyProjectFilter = { projectIds: expect.anything() as unknown };
const place = () => screen.getByTestId('place');
const minimize = () => screen.getByRole('button', { name: 'Minimize' });

async function twoRuns() {
  bridge();
  render(<Shell />);
  await adopt(running('/a', 'Run A'));
  await adopt(running('/b', 'Run B'));
  open('/a');
}

describe('each run has its own tab', () => {
  it('keeps two runs side by side, and opening an open run shows its tab', async () => {
    await twoRuns();
    const first = shown.tabId;
    expect(shown.section).toBe('runs');
    move('b', 'metrics');
    open('/b');
    expect(shown.tabId).not.toBe(first);
    expect(screen.getByRole('heading', { level: 2, name: 'Run B' })).toBeInTheDocument();
    open('/a');
    expect(shown.tabId).toBe(first);
    expect(Object.keys(api.pages)).toHaveLength(2);
    expect(screen.getAllByRole('button', { name: 'Minimize' })).toHaveLength(1);
  });

  it('leaves the list in the Runs tab, with no detail over it', async () => {
    await twoRuns();
    move(RUNS, 'runs');
    expect(screen.getByRole('heading', { level: 2, name: 'Runs' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Minimize' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Runs' })).not.toBeInTheDocument();
  });

  it('minimizes back to the tab and section it was opened from, closing the run tab', async () => {
    const user = userEvent.setup();
    await twoRuns();
    await user.click(minimize());
    expect(place()).toHaveTextContent('a:board');
    expect(api.pages).toEqual({});
  });

  it('gives a run opened from another run tab the same way back, and one opened from the list the list', async () => {
    const user = userEvent.setup();
    await twoRuns();
    open('/b');
    await user.click(minimize());
    expect(place()).toHaveTextContent('a:board');
    move(RUNS, 'runs');
    open('/b');
    await user.click(minimize());
    expect(place()).toHaveTextContent(`${RUNS}:runs`);
  });
});

describe('a closed tab', () => {
  it('takes its page with it, and the run can be opened again', async () => {
    await twoRuns();
    const tabId = shown.tabId as string;
    act(() => api.dropTab(tabId));
    expect(api.pages).toEqual({});
    open('/a');
    expect(shown.tabId).not.toBe(tabId);
    expect(Object.keys(api.pages)).toHaveLength(1);
  });

  it('is never returned to', async () => {
    await twoRuns();
    act(() => api.dropTab('a'));
    act(() => api.minimize(shown.tabId as string));
    expect(place()).toHaveTextContent('all:projects');
  });

  it('is not the place a queued intake returns to', () => {
    bridge();
    render(<Shell />);
    move('b', 'metrics');
    act(() => api.requestIntake({ kind: 'tool-intake', workflow: 'logo-kit' }));
    const tabId = shown.tabId as string;
    expect(shown.section).toBe('projects');
    expect(api.pages[tabId]).toMatchObject({ kind: 'intake', returnPlace: { tabId: 'b', section: 'metrics' } });
    act(() => api.dropTab('b'));
    act(() => api.queuedFromIntake(tabId, 0, { id: 'q1', label: 'Logo Kit' } as never));
    expect(place()).toHaveTextContent('all:projects');
    expect(api.pages).toEqual({});
  });
});

describe('a Library link', () => {
  it('carries the place it was asked from', () => {
    bridge();
    render(<Shell />);
    act(() => api.openLibrary('p1', 'run-1'));
    expect(api.libraryRequest).toMatchObject({ projectId: 'p1', runId: 'run-1', from: { tabId: 'a', section: 'board' } });
  });
});

describe('the history of a visit from a project tab', () => {
  it('starts on the project, and the user can clear it', async () => {
    const user = userEvent.setup();
    const fake = bridge();
    render(<Shell initialProjectId="p1" />);
    move(RUNS, 'runs');
    const select = await screen.findByRole('combobox', { name: 'Project' });
    // The project has no run yet, so it is not among the facets: it is still the one selected.
    expect(select).toHaveValue('p1');
    await waitFor(() => expect(fake.workflowHistory).toHaveBeenLastCalledWith(expect.objectContaining({ projectIds: ['p1'] })));
    // The start cards are there although the filter matches no run.
    expect(await screen.findByRole('button', { name: 'Start Logo Kit' })).toBeInTheDocument();
    await user.click(screen.getAllByRole('button', { name: 'Clear filters' })[0] as HTMLElement);
    expect(select).toHaveValue('all');
    await waitFor(() => expect(fake.workflowHistory).toHaveBeenLastCalledWith(expect.not.objectContaining(anyProjectFilter)));
  });

  it('has no filter by default', async () => {
    const fake = bridge();
    render(<Shell />);
    move(RUNS, 'runs');
    expect(await screen.findByRole('combobox', { name: 'Project' })).toHaveValue('all');
    await waitFor(() => expect(fake.workflowHistory).toHaveBeenLastCalledWith(expect.not.objectContaining(anyProjectFilter)));
  });
});
