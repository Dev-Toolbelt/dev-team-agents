// @vitest-environment jsdom
/**
 * Run links by place (ADR-0124): the Runs tab holds the run detail, Minimize returns to the tab and section it was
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
function Grab() {
  api = useRuns();
  return null;
}

const RUNS = 'section-runs';

function Shell({ initialProjectId }: { initialProjectId?: string }) {
  const [place, setPlace] = useState<ShellPlace>({ tabId: 'a', section: 'board' });
  go = setPlace;
  return (
    <RunsProvider place={place} onNavigate={setPlace}>
      <Grab />
      <p data-testid="place">{`${place.tabId ?? 'all'}:${place.section}`}</p>
      <div hidden={place.section !== 'runs'}>
        <RunsScreen
          active={place.section === 'runs'}
          projectRequest={initialProjectId === undefined ? null : { project: initialProjectId, nonce: 1 }}
        />
      </div>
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

describe('the run detail lives in the Runs tab', () => {
  it('shows one detail at a time, whichever place opens it', async () => {
    await twoRuns();
    expect(place()).toHaveTextContent(`${RUNS}:runs`);
    move('b', 'metrics');
    open('/b');
    expect(api.detail?.path).toBe('/b');
    expect(screen.getAllByRole('button', { name: 'Minimize' })).toHaveLength(1);
  });

  it('minimizes back to the tab and section it was opened from', async () => {
    const user = userEvent.setup();
    await twoRuns();
    await user.click(minimize());
    expect(place()).toHaveTextContent('a:board');
    expect(api.detail).toBeNull();
  });

  it('keeps the first way back when a second detail is opened from the Runs tab, and Back stays there', async () => {
    const user = userEvent.setup();
    await twoRuns();
    open('/b');
    expect(api.detail?.from).toEqual({ tabId: 'a', section: 'board' });
    act(() => api.closeDetail());
    expect(api.detail).toBeNull();
    expect(place()).toHaveTextContent(`${RUNS}:runs`);
    open('/a');
    // Opened from the history itself: Minimize goes to All projects.
    await user.click(minimize());
    expect(place()).toHaveTextContent('all:projects');
  });
});

describe('a closed tab', () => {
  it('takes the detail with it when it is the Runs tab, which can be opened again', async () => {
    await twoRuns();
    act(() => api.dropTab(RUNS));
    expect(api.detail).toBeNull();
    act(() => api.navigate({ tabId: RUNS, section: 'runs' }));
    expect(place()).toHaveTextContent(`${RUNS}:runs`);
  });

  it('is never returned to', async () => {
    await twoRuns();
    act(() => api.dropTab('a'));
    act(() => api.minimize());
    expect(place()).toHaveTextContent('all:projects');
  });

  it('is not the place an intake returns to', () => {
    bridge();
    render(<Shell />);
    move('b', 'metrics');
    act(() => api.requestIntake({ kind: 'tool-intake', workflow: 'logo-kit' }));
    expect(place()).toHaveTextContent('all:projects');
    expect(api.intakeRequest?.returnPlace).toEqual({ tabId: 'b', section: 'metrics' });
    act(() => api.dropTab('b'));
    act(() => api.navigate(api.intakeRequest?.returnPlace as ShellPlace));
    expect(place()).toHaveTextContent('all:projects');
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
