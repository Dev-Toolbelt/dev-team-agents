// @vitest-environment jsdom
/**
 * The Histórico of the Runs tab (spec app-run-center S27-S36, S59-S61): day groups, the filters the CLI is asked for,
 * Carregar mais, a run left waiting, and what an older CLI gets instead.
 */
import './setup.js';
import '@testing-library/jest-dom/vitest';

import { act, cleanup, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useState } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { RunsProvider, useRuns, type RunsContextValue } from '../../src/renderer/runs/RunsProvider.js';
import { RunsScreen } from '../../src/renderer/runs/RunsScreen.js';
import { onTaskTab, placeOfSection, TaskPages } from './runsSupport.js';
import type { OperationResult, WorkflowHistory, WorkflowHistoryEntry, WorkflowRunRecord } from '../../src/shared/api.js';
import { deferred, fail, fakeBridge, installBridge, ok, workflowDefinition, workflowSnapshot, workflowStep } from './support.js';

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.restoreAllMocks();
});

let api: RunsContextValue;
function Grab() {
  api = useRuns();
  return null;
}
function Shell() {
  const [place, setPlace] = useState(() => placeOfSection('runs'));
  const tab = place.section;
  return (
    <RunsProvider place={place} onNavigate={setPlace}>
      <Grab />
      <p data-testid="tab">{tab}</p>
      {onTaskTab(place) ? null : <RunsScreen active={tab === 'runs'} />}
      <TaskPages place={place} />
    </RunsProvider>
  );
}

const tool = workflowDefinition({ name: 'logo-kit', kind: 'tool', title: 'Logo Kit', steps: [{ id: 'logo-kit', title: 'Logo kit', approx_minutes: 3, kind: 'command' }] });
const FEATURES = ['history', 'outputs', 'run-ref', 'label', 'origin', 'stop-cause'];

// Local noon: day grouping uses the process time zone, and noon keeps every offset below on its intended day, DST included.
const now = new Date(2026, 5, 17, 12).getTime() / 1000;
const entry = (id: string, overrides: Partial<WorkflowHistoryEntry> = {}): WorkflowHistoryEntry => ({
  run_id: id,
  workflow: 'logo-kit',
  kind: 'tool',
  destination: 'standalone',
  path: `/runs/${id}`,
  project_id: null,
  provider: 'claude',
  label: `Logo Kit · ${id}.png`,
  origin: 'app',
  started_at: now - 600,
  finished_at: now - 540,
  status: 'completed',
  failed_step: null,
  waiting_on: null,
  stop_cause: null,
  written_count: 3,
  resumable: false,
  folder_exists: true,
  workspace: true,
  ...overrides,
});

const page = (runs: readonly WorkflowHistoryEntry[], next: string | null = null, total = runs.length): OperationResult<WorkflowHistory> =>
  ok({ runs, next_cursor: next, total, facets: { projects: [{ project_id: 'p1', path: '/work/acme' }], standalone: true } });

function bridge(history: ReturnType<typeof vi.fn>, features: readonly string[] = FEATURES) {
  const fake = fakeBridge({
    workflowList: vi.fn((kind?: 'project' | 'tool') => Promise.resolve(ok({ workflows: kind === 'tool' ? [tool] : [workflowDefinition()], features: [...features] }))),
    workflowHistory: history as never,
  });
  installBridge(fake);
  return fake;
}

describe('the history by day', () => {
  it('[spec:app-run-center#S15][spec:app-run-center#S30] groups the rows under Today, Yesterday and a short date, newest first, with each run as a row', async () => {
    // Only Date is faked: waitFor and testing-library need real timers.
    vi.useFakeTimers({ toFake: ['Date'], now: now * 1000 });
    const day = 86_400;
    bridge(
      vi.fn(() =>
        Promise.resolve(
          page([
            entry('r1'),
            entry('r2', { started_at: now - 700, finished_at: now - 650, status: 'failed', failed_step: 'logo-kit' }),
            entry('r3', { started_at: now - day, finished_at: now - day + 30 }),
            entry('r4', { started_at: now - 5 * day, finished_at: now - 5 * day + 30, origin: 'cli' }),
          ]),
        ),
      ),
    );
    render(<Shell />);
    const table = await screen.findByRole('table', { name: 'Run history' });
    const groups = within(table)
      .getAllByRole('rowheader')
      .map((header) => header.textContent);
    expect(groups.slice(0, 2)).toEqual(['Today', 'Yesterday']);
    expect(groups).toHaveLength(3);
    const labels = within(table)
      .getAllByRole('row')
      .map((row) => row.textContent ?? '');
    expect(labels.findIndex((text) => text.includes('r1.png'))).toBeLessThan(labels.findIndex((text) => text.includes('r3.png')));
    expect(within(table).getAllByText('via CLI')).toHaveLength(1);
    expect(screen.getByText('Showing 4 runs, newest first')).toBeInTheDocument();
  });

  it('[spec:app-run-center#S32] says why a failed run failed, and keeps the status words in the row', async () => {
    bridge(vi.fn(() => Promise.resolve(page([entry('r2', { status: 'failed', failed_step: 'logo-kit' })]))));
    render(<Shell />);
    expect(await screen.findByText(/failed at step 1: Logo kit/)).toBeInTheDocument();
  });
});

describe('the filters', () => {
  it('[spec:app-run-center#S34] sends the search, project, period, tool and status to the CLI each time, never filtering the loaded rows', async () => {
    const user = userEvent.setup();
    const history = vi.fn(() => Promise.resolve(page([entry('r1')])));
    bridge(history);
    render(<Shell />);
    await screen.findByRole('table', { name: 'Run history' });
    expect(history).toHaveBeenLastCalledWith({ statuses: ['completed', 'failed', 'cancelled', 'interrupted', 'needs-input'], limit: 50 });

    await user.type(screen.getByRole('searchbox', { name: 'Search by name' }), 'acme');
    await waitFor(() => expect(history).toHaveBeenLastCalledWith(expect.objectContaining({ query: 'acme' })));

    await user.selectOptions(screen.getByRole('combobox', { name: 'Project' }), 'p1');
    await waitFor(() => expect(history).toHaveBeenLastCalledWith(expect.objectContaining({ projectIds: ['p1'], query: 'acme' })));

    await user.selectOptions(screen.getByRole('combobox', { name: 'Period' }), 'today');
    await waitFor(() => expect(history).toHaveBeenLastCalledWith(expect.objectContaining({ since: expect.any(Number) as number })));
    expect(history).not.toHaveBeenLastCalledWith(expect.objectContaining({ until: expect.anything() as unknown }));

    const tool$ = screen.getByRole('group', { name: 'Tool' });
    await user.click(within(tool$).getByRole('button', { name: 'Logo Kit' }));
    await waitFor(() => expect(history).toHaveBeenLastCalledWith(expect.objectContaining({ workflows: ['logo-kit'] })));

    const status = screen.getByRole('group', { name: 'Status' });
    await user.click(within(status).getByRole('button', { name: 'Failed' }));
    await waitFor(() => expect(history).toHaveBeenLastCalledWith(expect.objectContaining({ statuses: ['failed'], workflows: ['logo-kit'], projectIds: ['p1'] })));
    expect(within(status).getByRole('button', { name: 'Failed' })).toHaveAttribute('aria-pressed', 'true');

    await user.click(screen.getByRole('button', { name: 'Clear filters' }));
    await waitFor(() => expect(history).toHaveBeenLastCalledWith({ statuses: ['completed', 'failed', 'cancelled', 'interrupted', 'needs-input'], limit: 50 }));
  });

  it('keeps a selected chip readable in the dark theme, over the outline variant’s own dark background', async () => {
    bridge(vi.fn(() => Promise.resolve(page([entry('r1')]))));
    render(<Shell />);
    await screen.findByRole('table', { name: 'Run history' });

    const status = screen.getByRole('group', { name: 'Status' });
    const selected = within(status).getByRole('button', { name: 'All' });
    expect(selected).toHaveClass('text-background', 'dark:bg-foreground', 'dark:hover:bg-foreground', 'dark:border-foreground');
    expect(selected).not.toHaveClass('dark:bg-input/30');
  });
  it('[spec:app-run-center#S35] says nothing matched, that the search covers the whole history, and offers to clear', async () => {
    const user = userEvent.setup();
    const history = vi.fn((query: { query?: string }) => Promise.resolve(query.query === 'zzz' ? page([]) : page([entry('r1')])));
    bridge(history);
    render(<Shell />);
    await screen.findByRole('table', { name: 'Run history' });
    await user.type(screen.getByRole('searchbox', { name: 'Search by name' }), 'zzz');
    expect(await screen.findByText('No runs found with these filters.')).toBeInTheDocument();
    expect(screen.getByText(/covers the whole history on this computer/)).toBeInTheDocument();
  });
});

describe('Carregar mais', () => {
  it('[spec:app-run-center#S36] asks for the next page with the cursor, appends it without repeating a run, and goes away at the end', async () => {
    const user = userEvent.setup();
    const history = vi.fn((query: { cursor?: string }) =>
      Promise.resolve(query.cursor === undefined ? page([entry('r1'), entry('r2')], 'cursor-2', 3) : page([entry('r2'), entry('r3')], null, 3)),
    );
    bridge(history);
    render(<Shell />);
    await screen.findByRole('table', { name: 'Run history' });
    expect(screen.getByText('Showing 2 of 3 runs')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Load more' }));
    await waitFor(() => expect(history).toHaveBeenLastCalledWith(expect.objectContaining({ cursor: 'cursor-2' })));
    expect(await screen.findByText(/r3\.png/)).toBeInTheDocument();
    expect(screen.getAllByText(/r2\.png/)).toHaveLength(1);
    expect(screen.queryByRole('button', { name: 'Load more' })).not.toBeInTheDocument();
    expect(screen.getByText('Showing 3 runs, newest first')).toBeInTheDocument();
  });
});

describe('a run left waiting for the user', () => {
  const waitingRow = entry('w1', {
    workflow: 'static-site',
    kind: 'project',
    destination: null,
    path: '/work/acme',
    project_id: 'p1',
    label: 'Static site · Acme',
    status: 'needs-input',
    waiting_on: 'approval',
    resumable: true,
    workspace: false,
    finished_at: null,
  });

  it('[spec:app-run-center#S32][spec:app-run-center#S33] is listed as Waiting for you with Resume, which continues it in the app', async () => {
    const user = userEvent.setup();
    const fake = bridge(vi.fn(() => Promise.resolve(page([waitingRow]))));
    vi.mocked(fake.workflowResume).mockResolvedValue({ started: true, snapshot: workflowSnapshot({ projectPath: '/work/acme', run_id: 'w1' }) });
    render(<Shell />);
    const row = (await screen.findByText('Static site · Acme')).closest('tr') as HTMLElement;
    expect(within(row).getByText('Waiting for you')).toBeInTheDocument();
    expect(within(row).getByText(/waiting for your approval of the layout/)).toBeInTheDocument();
    await user.click(within(row).getByRole('button', { name: 'Resume' }));
    expect(fake.workflowResume).toHaveBeenCalledWith('/work/acme', 'static-site', 'w1');
  });

  it('[spec:app-run-center#S32] is not listed twice when the same run is a live waiting card on the screen', async () => {
    bridge(vi.fn(() => Promise.resolve(page([waitingRow, entry('r1')]))));
    render(<Shell />);
    await screen.findByRole('table', { name: 'Run history' });
    expect(screen.getByText('Static site · Acme')).toBeInTheDocument();
    act(() =>
      api.adoptRun(
        workflowSnapshot({
          projectPath: '/work/acme',
          run_id: 'w1',
          label: 'Static site · Acme',
          state: 'ended',
          end: { reason: 'needs-input', failed_step: 'approval' },
          approval: { step: 'approval', choices: [{ id: 'a', label: 'Quiet', thesis: 'x' }] },
          steps: [workflowStep({ id: 'approval', title: 'Approve', status: 'needs-input', started_at: now })],
        }),
      ),
    );
    await waitFor(() => expect(within(screen.getByRole('table', { name: 'Run history' })).queryByText('Static site · Acme')).not.toBeInTheDocument());
    expect(screen.getAllByText('Static site · Acme').length).toBeGreaterThan(0);
  });
});

describe('an older CLI', () => {
  it('[spec:app-run-center#S59] lists this session only, says so, offers no filters and never asks for the history', async () => {
    const history = vi.fn(() => Promise.resolve(page([entry('r1')])));
    bridge(history, []);
    render(<Shell />);
    expect(await screen.findByText('History limited in this version of the CLI')).toBeInTheDocument();
    expect(screen.queryByRole('searchbox', { name: 'Search by name' })).not.toBeInTheDocument();
    act(() =>
      api.adoptRun(
        workflowSnapshot({
          projectPath: '/runs/s1',
          workflow: 'logo-kit',
          destination: 'standalone',
          run_id: 's1',
          label: 'Logo Kit · session.png',
          state: 'ended',
          end: { reason: 'completed', failed_step: null, written: ['a.svg'] },
          steps: [workflowStep({ id: 'logo-kit', title: 'Logo kit', status: 'done', started_at: now - 30, finished_at: now - 5 })],
        }),
      ),
    );
    expect(await screen.findByRole('table', { name: 'Run history' })).toBeInTheDocument();
    expect(screen.getAllByText('Logo Kit · session.png').length).toBeGreaterThan(0);
    expect(history).not.toHaveBeenCalled();
  });

  it('[spec:app-run-center#S59] turns Run again off without the run reference feature', async () => {
    const user = userEvent.setup();
    bridge(vi.fn(() => Promise.resolve(page([entry('r1')]))), ['history']);
    render(<Shell />);
    await user.click(await screen.findByRole('button', { name: 'More actions for Logo Kit · r1.png' }));
    expect(await screen.findByRole('menuitem', { name: 'Run again' })).toHaveAttribute('aria-disabled', 'true');
  });

  it('keeps a failed history read as a problem with Try again, never an empty list', async () => {
    const user = userEvent.setup();
    const history = vi.fn().mockResolvedValueOnce(fail('The history file is locked.')).mockResolvedValue(page([entry('r1')]));
    bridge(history);
    render(<Shell />);
    expect(await screen.findByText(/The history file is locked\./)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Try again' }));
    expect(await screen.findByRole('table', { name: 'Run history' })).toBeInTheDocument();
  });
});

describe('nothing has run yet', () => {
  it('[spec:app-run-center#S29] offers a start card for each tool and the Static site, each saying what the user gets, and Start asks for its intake', async () => {
    const user = userEvent.setup();
    bridge(vi.fn(() => Promise.resolve(page([]))));
    render(<Shell />);
    const cards = await screen.findByRole('region', { name: 'Start here' });
    expect(within(cards).getByText('Logo Kit')).toBeInTheDocument();
    expect(within(cards).getByText('A full site from the briefing: layouts, prototype and content')).toBeInTheDocument();
    await user.click(within(cards).getByRole('button', { name: 'Start Logo Kit' }));
    expect(Object.values(api.pages)).toMatchObject([{ kind: 'intake', view: { kind: 'tool-intake', workflow: 'logo-kit' } }]);
    act(() => api.navigate(placeOfSection('runs')));
    await user.click(await screen.findByRole('button', { name: 'Start Static site' }));
    expect(Object.values(api.pages)).toMatchObject([{ view: { workflow: 'logo-kit' } }, { kind: 'intake', view: { kind: 'intake', workflow: 'static-site' } }]);
  });
});

describe('what never reaches the history', () => {
  it('[spec:app-run-center#S37] lists a queued or not-started run nowhere in the history, which holds only what ran', async () => {
    const history = vi.fn(() => Promise.resolve(page([entry('r1')])));
    const fake = bridge(history);
    let pushQueue: (entries: never[]) => void = () => undefined;
    vi.mocked(fake.onWorkflowQueue).mockImplementation(((listener: typeof pushQueue) => {
      pushQueue = listener;
      return () => undefined;
    }));
    render(<Shell />);
    const table = await screen.findByRole('table', { name: 'Run history' });
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 0));
      pushQueue([
        { id: 'q1', workflow: 'logo-kit', projectPath: '/work/acme', projectId: 'p1', label: 'Ghost queued', provider: 'claude', enqueuedAt: 1, position: 1, state: 'queued', blocker: null, problem: null },
        { id: 'q2', workflow: 'logo-kit', projectPath: '/work/acme', projectId: 'p1', label: 'Ghost stuck', provider: 'claude', enqueuedAt: 2, position: 0, state: 'not-started', blocker: null, problem: { check: 'x', message: 'nope' } },
      ] as never[]);
    });
    await screen.findByText('Ghost queued');
    expect(within(table).queryByText(/Ghost/)).not.toBeInTheDocument();
    // The history is asked for what ended or waits, never for a run that has not started.
    expect(history).toHaveBeenCalledTimes(1);
    expect((history.mock.calls[0] as unknown[])[0]).toMatchObject({ statuses: ['completed', 'failed', 'cancelled', 'interrupted', 'needs-input'] });
  });
});

describe('a folder that is gone', () => {
  it('[spec:app-run-center#S46] turns Download .zip and Show in folder off in the row, with the line that says the folder is gone', async () => {
    const user = userEvent.setup();
    bridge(vi.fn(() => Promise.resolve(page([entry('r1', { folder_exists: false })]))));
    render(<Shell />);
    await user.click(await screen.findByRole('button', { name: 'More actions for Logo Kit · r1.png' }));
    for (const name of ['Download .zip', 'Show in folder']) {
      const item = await screen.findByRole('menuitem', { name });
      expect(item).toHaveAttribute('aria-disabled', 'true');
      expect(item).toHaveAttribute('title', 'The run folder is gone.');
    }
  });

  it('offers each run its log from the row menu', async () => {
    const user = userEvent.setup();
    const api = bridge(vi.fn(() => Promise.resolve(page([entry('r1')]))));
    render(<Shell />);
    await user.click(await screen.findByRole('button', { name: 'More actions for Logo Kit · r1.png' }));
    await user.click(await screen.findByRole('menuitem', { name: 'Download log' }));
    expect(api.saveRunLog).toHaveBeenCalledWith('/runs/r1', 'logo-kit', 'r1');
  });

  it('[spec:app-run-center#S33] offers Details and a More actions menu on every row, and Run again only on a tool run', async () => {
    const user = userEvent.setup();
    bridge(vi.fn(() => Promise.resolve(page([entry('r1'), entry('r2', { workflow: 'static-site', kind: 'project', destination: null, project_id: 'p1', path: '/work/acme', label: 'Site', status: 'failed', resumable: true, workspace: false })]))));
    render(<Shell />);
    expect(await screen.findByRole('button', { name: 'Details of Logo Kit · r1.png' })).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'More actions for Logo Kit · r1.png' }));
    expect(await screen.findByRole('menuitem', { name: 'Run again' })).toBeInTheDocument();
    await user.keyboard('{Escape}');
    await user.click(screen.getByRole('button', { name: 'More actions for Site' }));
    expect(await screen.findByRole('menuitem', { name: 'Resume' })).toBeInTheDocument();
    expect(screen.queryByRole('menuitem', { name: 'Run again' })).not.toBeInTheDocument();
  });
});

describe('a past run with no failed step', () => {
  const pending: WorkflowRunRecord = { workflow: 'logo-kit', run_id: 'r1', provider: 'claude', repository: null, visibility: null, mode: null, options: {}, answers: {}, steps: [], resumable: false };
  const open = async (status: 'failed' | 'cancelled') => {
    const user = userEvent.setup();
    const fake = bridge(vi.fn(() => Promise.resolve(page([entry('r1', { status })]))));
    vi.mocked(fake.workflowStatus).mockResolvedValue(ok({ run: pending }));
    render(<Shell />);
    await user.click(await screen.findByRole('button', { name: 'Details of Logo Kit · r1.png' }));
  };

  it('reads as failed when the history says it failed before any step', async () => {
    await open('failed');
    expect(await screen.findByText('The run failed before its first step finished.')).toBeInTheDocument();
    expect(screen.getByText('No reason was recorded for this failure.')).toBeInTheDocument();
  });

  it('stays cancelled when the history says it was cancelled', async () => {
    await open('cancelled');
    expect(await screen.findByText('You stopped this run before it finished.')).toBeInTheDocument();
    expect(screen.queryByText('The run failed before its first step finished.')).not.toBeInTheDocument();
  });
});

describe('a zip being saved from the row', () => {
  it('says Saving until the save answers', async () => {
    const user = userEvent.setup();
    const save = deferred<{ saved: false; cancelled: true }>();
    const fake = bridge(vi.fn(() => Promise.resolve(page([entry('r1')]))));
    vi.mocked(fake.saveToolResults).mockReturnValue(save.promise);
    render(<Shell />);
    await user.click(await screen.findByRole('button', { name: 'More actions for Logo Kit · r1.png' }));
    await user.click(await screen.findByRole('menuitem', { name: 'Download .zip' }));
    expect(await screen.findByText('Saving…')).toBeInTheDocument();
    await act(() => {
      save.resolve({ saved: false, cancelled: true });
      return save.promise.then(() => undefined);
    });
    await waitFor(() => expect(screen.queryByText('Saving…')).not.toBeInTheDocument());
  });
});
