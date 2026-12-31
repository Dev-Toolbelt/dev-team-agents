// @vitest-environment jsdom
/**
 * The run surface (spec app-run-center S1-S15, S16-S26): the dock and its segment, the cards and their order, the queued
 * text, the collision suffix, Minimize, the toast position and what happens to a queued or waiting run.
 */
import './setup.js';
import '@testing-library/jest-dom/vitest';

import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useState } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { RunDock, RunLiveRegion, RunSegment, RunsToaster } from '../../src/renderer/runs/RunSurface.js';
import { RunsProvider, useRuns, type RunsContextValue } from '../../src/renderer/runs/RunsProvider.js';
import { RunsScreen } from '../../src/renderer/runs/RunsScreen.js';
import { onTaskTab, placeOfSection, TaskPages } from './runsSupport.js';
import { toastInfo } from '../../src/renderer/toasts.js';
import type { WorkflowEventMessage, WorkflowQueueEntry, WorkflowSnapshot } from '../../src/shared/api.js';
import { LanguageProvider } from '../../src/renderer/i18n/LanguageProvider.js';
import { ToolIntakeScreen } from '../../src/renderer/tools/ToolIntakeScreen.js';
import { detectReport, fakeBridge, installBridge, ok, workflowDefinition, workflowSnapshot, workflowStep } from './support.js';

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

let api: RunsContextValue;
function Grab() {
  api = useRuns();
  return null;
}

function Shell({ initialTab = 'projects' }: { initialTab?: string }) {
  const [place, setPlace] = useState(() => placeOfSection(initialTab));
  const tab = place.section;
  return (
    <RunsProvider place={place} onNavigate={setPlace}>
      <Grab />
      <p data-testid="tab">{tab}</p>
      <input aria-label="a field" />
      <RunSegment />
      <RunDock />
      <RunLiveRegion />
      <RunsToaster />
      {tab === 'runs' && !onTaskTab(place) ? <RunsScreen active /> : null}
      <TaskPages place={place} />
    </RunsProvider>
  );
}

const tool = workflowDefinition({ name: 'logo-kit', kind: 'tool', title: 'Logo Kit', steps: [{ id: 'logo-kit', title: 'Logo kit', approx_minutes: 3, kind: 'command' }] });

function bridge(extra: Parameters<typeof fakeBridge>[0] = {}) {
  let pushQueue: (entries: readonly WorkflowQueueEntry[]) => void = () => undefined;
  let pushEvent: (message: WorkflowEventMessage) => void = () => undefined;
  const fake = fakeBridge({
    workflowList: vi.fn((kind?: 'project' | 'tool') => Promise.resolve(ok({ workflows: kind === 'tool' ? [tool] : [workflowDefinition()], features: ['history', 'outputs', 'run-ref', 'label'] }))),
    onWorkflowQueue: vi.fn((listener: (entries: readonly WorkflowQueueEntry[]) => void) => {
      pushQueue = listener;
      return () => undefined;
    }),
    onWorkflowEvent: vi.fn((listener: (message: WorkflowEventMessage) => void) => {
      pushEvent = listener;
      return () => undefined;
    }),
    ...extra,
  });
  installBridge(fake);
  return { fake, queue: async (entries: readonly WorkflowQueueEntry[]) => {
      act(() => pushQueue(entries));
      await Promise.resolve();
    }, event: (message: WorkflowEventMessage) => {
      act(() => pushEvent(message));
      return Promise.resolve();
    },
  };
}

const running = (path: string, label: string, overrides: Partial<WorkflowSnapshot> = {}) =>
  workflowSnapshot({ projectPath: path, workflow: 'logo-kit', run_id: `run-${path}`, label, steps: [workflowStep({ id: 'logo-kit', title: 'Logo kit', status: 'running', started_at: 1_790_000_000 })], ...overrides });

const waiting = (path: string, label: string) =>
  running(path, label, {
    workflow: 'static-site',
    state: 'ended',
    end: { reason: 'needs-input', failed_step: 'approval' },
    approval: { step: 'approval', choices: [{ id: 'a', label: 'Quiet', thesis: 'x' }] },
    steps: [workflowStep({ id: 'approval', title: 'Approve', status: 'needs-input', started_at: 1_790_000_100 })],
  });

const queued = (id: string, label: string, overrides: Partial<WorkflowQueueEntry> = {}): WorkflowQueueEntry => ({
  id,
  workflow: 'logo-kit',
  projectPath: '/work/acme',
  projectId: 'p1',
  label,
  provider: 'claude',
  enqueuedAt: Date.now(),
  position: 1,
  state: 'queued',
  blocker: { label: 'Design System · a.png', external: false },
  problem: null,
  ...overrides,
});

const adopt = (snapshot: WorkflowSnapshot) =>
  act(async () => {
    api.adoptRun(snapshot);
    await Promise.resolve();
  });

describe('the cards and their order', () => {
  it('[spec:app-run-center#S5][spec:app-run-center#S28] puts the run waiting for the user first, then the running ones, then the queued ones', async () => {
    bridge();
    render(<Shell initialTab="runs" />);
    await adopt(running('/a', 'Running A'));
    await adopt(waiting('/b', 'Waiting B'));
    act(() => undefined);
    const section = await screen.findByRole('region', { name: /In progress/ });
    await waitFor(() => expect(within(section).getAllByRole('listitem')).toHaveLength(2));
    const order = within(section)
      .getAllByRole('listitem')
      .map((item) => item.querySelector('p')?.textContent);
    expect(order).toEqual(['Waiting B', 'Running A']);
  });

  it('[spec:app-run-center#S15][spec:app-run-center#S18] says what a queued run waits for, by the blocker label and the project, and its place when more than one waits', async () => {
    const { queue } = bridge();
    render(<Shell initialTab="runs" />);
    await queue([
      queued('q1', 'Logo Kit · b.png'),
      queued('q2', 'Logo Kit · c.png', { position: 2, blocker: { label: 'Logo Kit · b.png', external: false } }),
      queued('q3', 'SEO · d', { projectPath: '/work/beta', projectId: 'p2', blocker: { label: null, external: true } }),
    ]);
    expect(await screen.findByText("Queued: waiting for 'Design System · a.png' to free project acme")).toBeInTheDocument();
    expect(screen.getByText("Queued: waiting for 'Logo Kit · b.png' to free project acme")).toBeInTheDocument();
    expect(screen.getByText('Queued: waiting for \'a run started outside the app\' to free project beta')).toBeInTheDocument();
    expect(screen.getByText('Position 2 in line')).toBeInTheDocument();
    // A queued card has no progress bar and no elapsed time: it says how long it has been in line.
    expect(screen.queryByRole('progressbar')).not.toBeInTheDocument();
    expect(screen.getAllByText(/in line for/).length).toBe(3);
  });

  it('[spec:app-run-center#S14] numbers a second run with the same name (2), then (3), counting runs and queued entries alike', async () => {
    const { queue } = bridge();
    render(<Shell />);
    expect(api.uniqueLabel('Logo Kit · a.png')).toBe('Logo Kit · a.png');
    await adopt(running('/a', 'Logo Kit · a.png'));
    expect(api.uniqueLabel('Logo Kit · a.png')).toBe('Logo Kit · a.png (2)');
    await queue([queued('q1', 'Logo Kit · a.png (2)')]);
    await waitFor(() => expect(api.uniqueLabel('Logo Kit · a.png')).toBe('Logo Kit · a.png (3)'));
  });
});

describe('Minimizar', () => {
  it.each(['board', 'integrations', 'projects'])('[spec:app-run-center#S9] returns to the %s tab the run was opened from, and opens the dock once', async (from) => {
    const user = userEvent.setup();
    bridge();
    render(<Shell initialTab={from} />);
    await adopt(running('/a', 'Logo Kit · a.png'));
    act(() => api.openDetail({ path: '/a', workflow: 'logo-kit', runId: 'run-/a' }));
    expect(screen.getByTestId('tab')).toHaveTextContent('runs');
    await user.click(await screen.findByRole('button', { name: 'Minimize' }));
    expect(screen.getByTestId('tab')).toHaveTextContent(from);
    expect(await screen.findByRole('region', { name: /Runs · 1 in total/ })).toBeInTheDocument();
  });

  it('[spec:app-run-center#S9] opens the dock for a run only once: closing it and minimizing the same run again does not reopen it', async () => {
    const user = userEvent.setup();
    bridge();
    render(<Shell initialTab="board" />);
    await adopt(running('/a', 'Logo Kit · a.png'));
    act(() => api.openDetail({ path: '/a' }));
    await user.click(await screen.findByRole('button', { name: 'Minimize' }));
    await screen.findByRole('region', { name: /Runs · 1 in total/ });
    await user.click(screen.getByRole('button', { name: 'Collapse the runs panel' }));
    act(() => api.openDetail({ path: '/a' }));
    await user.click(await screen.findByRole('button', { name: 'Minimize' }));
    expect(screen.queryByRole('region', { name: /Runs ·/ })).not.toBeInTheDocument();
  });
});

describe('the dock', () => {
  it('[spec:app-run-center#S3] toggles with Ctrl+J (Cmd+J on a Mac) from anywhere but a text field, and closes with Esc', async () => {
    const user = userEvent.setup();
    bridge();
    render(<Shell />);
    await adopt(running('/a', 'Logo Kit · a.png'));
    expect(screen.queryByRole('region', { name: /Runs ·/ })).not.toBeInTheDocument();
    const key = { key: 'j', ctrlKey: !/mac/i.test(navigator.platform), metaKey: /mac/i.test(navigator.platform) };
    fireEvent.keyDown(document.body, key);
    const dock = await screen.findByRole('region', { name: /Runs · 1 in total/ });
    expect(screen.getByRole('button', { name: /^Runs:/ })).toHaveAttribute('aria-expanded', 'true');
    fireEvent.keyDown(dock, { key: 'Escape' });
    expect(screen.queryByRole('region', { name: /Runs ·/ })).not.toBeInTheDocument();

    // A text field keeps the key.
    await user.click(screen.getByRole('textbox', { name: 'a field' }));
    fireEvent.keyDown(screen.getByRole('textbox', { name: 'a field' }), key);
    expect(screen.queryByRole('region', { name: /Runs ·/ })).not.toBeInTheDocument();
  });

  it('[spec:app-run-center#S1][spec:app-run-center#S2][spec:app-run-center#S3] opens from the segment, which counts what runs and what waits, and is hidden when nothing runs', async () => {
    const user = userEvent.setup();
    bridge();
    render(<Shell />);
    expect(screen.queryByRole('button', { name: /^Runs:/ })).not.toBeInTheDocument();
    await adopt(running('/a', 'A'));
    await adopt(waiting('/b', 'B'));
    const segment = await screen.findByRole('button', { name: /^Runs:/ });
    expect(segment).toHaveAccessibleName('Runs: 1 running, 1 waiting for you');
    await user.click(segment);
    expect(await screen.findByRole('region', { name: /Runs · 2 in total/ })).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Collapse the runs panel' }));
    expect(screen.queryByRole('region', { name: /Runs ·/ })).not.toBeInTheDocument();
  });

  it('[spec:app-run-center#S3] opens the Runs tab from its footer link and closes', async () => {
    const user = userEvent.setup();
    bridge();
    render(<Shell />);
    await adopt(running('/a', 'A'));
    await user.click(await screen.findByRole('button', { name: /^Runs:/ }));
    await user.click(await screen.findByRole('button', { name: 'See all runs' }));
    expect(screen.getByTestId('tab')).toHaveTextContent('runs');
    expect(screen.queryByRole('region', { name: /Runs · / })).not.toBeInTheDocument();
  });

  it('shows the toasts at the top right while the dock is open, and at the bottom right otherwise', async () => {
    const user = userEvent.setup();
    bridge();
    render(<Shell />);
    await adopt(running('/a', 'A'));
    act(() => toastInfo('first toast', 'toast-1'));
    await screen.findByText('first toast');
    const toaster = () => document.querySelector('[data-sonner-toaster]') as HTMLElement;
    await waitFor(() => expect(toaster()).toHaveAttribute('data-y-position', 'bottom'));
    await user.click(await screen.findByRole('button', { name: /^Runs:/ }));
    await waitFor(() => expect(toaster()).toHaveAttribute('data-y-position', 'top'));
    expect(toaster()).toHaveAttribute('data-x-position', 'right');
    await user.click(screen.getByRole('button', { name: 'Collapse the runs panel' }));
    await waitFor(() => expect(toaster()).toHaveAttribute('data-y-position', 'bottom'));
  });

  it('[spec:app-run-center#S3] is not closed by a click on a toast, but is by a click outside it', async () => {
    const user = userEvent.setup();
    bridge();
    render(<Shell />);
    await adopt(running('/a', 'A'));
    await user.click(await screen.findByRole('button', { name: /^Runs:/ }));
    await screen.findByRole('region', { name: /Runs ·/ });
    act(() => toastInfo('a toast', 'toast-2'));
    await user.click(await screen.findByText('a toast'));
    expect(screen.getByRole('region', { name: /Runs ·/ })).toBeInTheDocument();
    fireEvent.pointerDown(screen.getByTestId('tab'));
    await waitFor(() => expect(screen.queryByRole('region', { name: /Runs ·/ })).not.toBeInTheDocument());
  });
});

describe('a queued run', () => {
  it('[spec:app-run-center#S25] is removed from the queue only after the confirmation', async () => {
    const user = userEvent.setup();
    const { fake, queue } = bridge();
    render(<Shell initialTab="runs" />);
    await queue([queued('q1', 'Logo Kit · b.png')]);
    await user.click(await screen.findByRole('button', { name: 'Remove from queue' }));
    expect(fake.workflowQueueRemove).not.toHaveBeenCalled();
    await user.click(await screen.findByRole('button', { name: 'Keep in queue' }));
    expect(fake.workflowQueueRemove).not.toHaveBeenCalled();
    await user.click(screen.getByRole('button', { name: 'Remove from queue' }));
    await user.click(await within(await screen.findByRole('dialog')).findByRole('button', { name: 'Remove from queue' }));
    expect(fake.workflowQueueRemove).toHaveBeenCalledWith('q1');
  });

  it('[spec:app-run-center#S23] shows what was not started with Try again and Remove, and asks the main process for each', async () => {
    const user = userEvent.setup();
    const { fake, queue } = bridge();
    render(<Shell initialTab="runs" />);
    await queue([queued('q1', 'Logo Kit · b.png', { state: 'not-started', position: 0, blocker: null, problem: { check: 'provider-auth', message: 'claude is not signed in.' } })]);
    expect(await screen.findByText('claude is not signed in.')).toBeInTheDocument();
    expect(screen.getByText('Did not start')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Try again' }));
    expect(fake.workflowQueueRetry).toHaveBeenCalledWith('q1');
    await user.click(screen.getByRole('button', { name: 'Remove' }));
    expect(fake.workflowQueueRemove).toHaveBeenCalledWith('q1');
  });

  it('[spec:app-run-center#S21] is followed when it leaves the queue by starting, and not when the user removed it', async () => {
    const started = running('/work/acme', 'Logo Kit · b.png');
    const { fake, queue } = bridge({ workflowSnapshot: vi.fn(() => Promise.resolve(started)) });
    render(<Shell />);
    await queue([queued('q1', 'Logo Kit · b.png'), queued('q2', 'Logo Kit · c.png', { position: 2 })]);
    await queue([queued('q2', 'Logo Kit · c.png')]);
    await waitFor(() => expect(fake.workflowSnapshot).toHaveBeenCalledWith('/work/acme'));
    expect(await screen.findByText('Started: Logo Kit · b.png')).toBeInTheDocument();
    await waitFor(() => expect(api.cards.some((card) => card.state === 'running' && card.label === 'Logo Kit · b.png')).toBe(true));

    vi.mocked(fake.workflowSnapshot).mockClear();
    await act(async () => {
      const done = api.removeFromQueue('q2');
      await queue([]);
      await done;
    });
    expect(fake.workflowQueueRemove).toHaveBeenCalledWith('q2');
    expect(fake.workflowSnapshot).not.toHaveBeenCalled();
  });
});

describe('a run waiting on an approval', () => {
  it('[spec:app-run-center#S6] is released by Stop waiting, which stops the run in main and drops the card', async () => {
    const user = userEvent.setup();
    const { fake } = bridge();
    render(<Shell initialTab="runs" />);
    await adopt(waiting('/b', 'Static site · B'));
    const card = (await screen.findByText('Static site · B')).closest('li') as HTMLElement;
    await user.click(within(card).getByRole('button', { name: 'Cancel' }));
    expect(fake.workflowStop).not.toHaveBeenCalled();
    await user.click(await screen.findByRole('button', { name: 'Stop waiting' }));
    expect(fake.workflowStop).toHaveBeenCalledWith('/b');
    await waitFor(() => expect(api.cards).toHaveLength(0));
  });

  it('keeps the card, with a toast, when main refuses to release it', async () => {
    const user = userEvent.setup();
    const { fake } = bridge({ workflowStop: vi.fn(() => Promise.resolve({ ok: false as const, message: 'nothing to stop' })) });
    render(<Shell initialTab="runs" />);
    await adopt(waiting('/b', 'Static site · B'));
    const card = (await screen.findByText('Static site · B')).closest('li') as HTMLElement;
    await user.click(within(card).getByRole('button', { name: 'Cancel' }));
    await user.click(await screen.findByRole('button', { name: 'Stop waiting' }));
    expect(fake.workflowStop).toHaveBeenCalled();
    expect(await screen.findByText('nothing to stop')).toBeInTheDocument();
    expect(api.cards).toHaveLength(1);
  });
});

describe('a run that finishes while its screen is closed', () => {
  it('[spec:app-run-center#S15][spec:app-run-center#S54] becomes a finished card and a toast with an action, and Dismiss drops the card', async () => {
    const user = userEvent.setup();
    const { event } = bridge();
    render(<Shell />);
    await adopt(running('/a', 'Logo Kit · a.png'));
    await event({ projectPath: '/a', event: { event: 'end', reason: 'completed', failed_step: null, written: ['a.svg'] } });
    expect(await screen.findByText('Logo Kit · a.png finished.')).toBeInTheDocument();
    await waitFor(() => expect(api.cards.map((card) => card.state)).toEqual(['unseen']));
    await user.click(await screen.findByRole('button', { name: /^Runs:/ }));
    await user.click(await screen.findByRole('button', { name: 'Dismiss' }));
    expect(api.cards).toHaveLength(0);
  });

  it('keeps the finished run as its own card when the same project starts its next run', async () => {
    const { event } = bridge();
    render(<Shell />);
    await adopt(running('/a', 'First'));
    await event({ projectPath: '/a', event: { event: 'end', reason: 'completed', failed_step: null } });
    await waitFor(() => expect(api.cards.map((card) => card.state)).toEqual(['unseen']));
    await adopt(running('/a', 'Second', { run_id: 'run-2' }));
    await waitFor(() => expect(api.cards.map((card) => [card.label, card.state])).toEqual([['Second', 'running'], ['First', 'unseen']]));
  });
});

describe('what a card says and offers', () => {
  it('[spec:app-run-center#S4] shows the label, destination, state chip, current step, step count, progress bar and elapsed time of a running run', async () => {
    bridge();
    render(<Shell initialTab="runs" />);
    await adopt(running('/work/acme', 'Logo Kit · a.png', { destination: 'project' }));
    const card = (await screen.findByText('Logo Kit · a.png')).closest('li') as HTMLElement;
    expect(within(card).getByText(/^Project: acme · \d\d:\d\d$/)).toBeInTheDocument();
    expect(within(card).getByText('Running')).toBeInTheDocument();
    expect(within(card).getByText('Logo kit')).toBeInTheDocument();
    expect(within(card).getAllByText('Step 1 of 1').length).toBeGreaterThan(0);
    expect(within(card).getByRole('progressbar', { name: 'Progress of Logo Kit · a.png' })).toHaveAttribute('aria-valuenow', '0');
    expect(card.querySelector('.font-mono')).not.toBeNull();
  });

  it('[spec:app-run-center#S4] names a run with no project No project, and the folder only in a tooltip', async () => {
    bridge();
    render(<Shell initialTab="runs" />);
    await adopt(running('/runs/1', 'Design System · a.png', { destination: 'standalone' }));
    const card = (await screen.findByText('Design System · a.png')).closest('li') as HTMLElement;
    expect(within(card).getByText(/^No project/)).toHaveAttribute('title', 'Run folder: /runs/1');
    expect(card).not.toHaveTextContent('/runs/1');
  });

  it('[spec:app-run-center#S6] offers Details and Cancel on a running card, a review button on a waiting one, and View result and Dismiss on an ended one', async () => {
    const { event } = bridge();
    render(<Shell initialTab="runs" />);
    await adopt(running('/a', 'Running A'));
    await adopt(waiting('/b', 'Waiting B'));
    const run = (await screen.findByText('Running A')).closest('li') as HTMLElement;
    expect(within(run).getByRole('button', { name: 'Details of Running A' })).toBeInTheDocument();
    expect(within(run).getByRole('button', { name: 'Details of Running A' })).toHaveTextContent('Details');
    expect(within(run).getByRole('button', { name: 'Cancel' })).toBeInTheDocument();
    const wait = screen.getByText('Waiting B').closest('li') as HTMLElement;
    expect(within(wait).getAllByText('Waiting for your approval').length).toBeGreaterThan(0);
    expect(within(wait).getByRole('button', { name: 'Review layout' })).toBeInTheDocument();
    await event({ projectPath: '/a', event: { event: 'end', reason: 'completed', failed_step: null } });
    await waitFor(() => expect(api.cards.some((card) => card.state === 'unseen')).toBe(true));
    await userEvent.setup().click(await screen.findByRole('button', { name: /^Runs:/ }));
    const dock = await screen.findByRole('region', { name: /Runs ·/ });
    const ended = within(dock).getByText('Running A').closest('li') as HTMLElement;
    expect(within(ended).getByRole('button', { name: 'View result' })).toBeInTheDocument();
    expect(within(ended).getByRole('button', { name: 'Dismiss' })).toBeInTheDocument();
  });

  it('[spec:app-run-center#S6] asks the same confirmation before cancelling a running card as the run screen does', async () => {
    const user = userEvent.setup();
    const { fake } = bridge();
    render(<Shell initialTab="runs" />);
    await adopt(running('/a', 'Running A'));
    const run = (await screen.findByText('Running A')).closest('li') as HTMLElement;
    await user.click(within(run).getByRole('button', { name: 'Cancel' }));
    expect(fake.workflowStop).not.toHaveBeenCalled();
    await user.click(await screen.findByRole('button', { name: 'Stop tool' }));
    expect(fake.workflowStop).toHaveBeenCalledWith('/a');
  });
});

describe('several runs of the same tool', () => {
  it('[spec:app-run-center#S7] keeps two runs with no project side by side, each card opening its own run', async () => {
    const user = userEvent.setup();
    bridge();
    render(<Shell initialTab="runs" />);
    await adopt(running('/runs/1', 'Design System · a.png', { destination: 'standalone', workflow: 'logo-kit' }));
    await adopt(running('/runs/2', 'Design System · a.png (2)', { destination: 'standalone', workflow: 'logo-kit' }));
    expect(await screen.findAllByRole('button', { name: /^Details of / })).toHaveLength(2);
    const second = screen.getByText('Design System · a.png (2)').closest('li') as HTMLElement;
    await user.click(within(second).getByRole('button', { name: 'Details of Design System · a.png (2)' }));
    expect(await screen.findByRole('heading', { level: 2, name: 'Design System · a.png (2)' })).toBeInTheDocument();
    expect(Object.values(api.pages)).toMatchObject([{ kind: 'run', target: { path: '/runs/2' } }]);
  });
});

describe('a restart', () => {
  it('[spec:app-run-center#S8] holds no finished card in a new session: they are kept in memory only, and the history has them', async () => {
    const { event } = bridge();
    const first = render(<Shell />);
    await adopt(running('/a', 'Logo Kit · a.png'));
    await event({ projectPath: '/a', event: { event: 'end', reason: 'completed', failed_step: null } });
    await waitFor(() => expect(api.cards.map((card) => card.state)).toEqual(['unseen']));
    first.unmount();
    render(<Shell />);
    await waitFor(() => expect(api.cards).toHaveLength(0));
    expect(screen.queryByRole('button', { name: /^Runs:/ })).not.toBeInTheDocument();
  });
});

describe('announcements and motion', () => {
  it('[spec:app-run-center#S55] announces a run ending once, politely, and never a step', async () => {
    const { event } = bridge();
    render(<Shell />);
    await adopt(running('/a', 'Logo Kit · a.png'));
    const region = document.querySelector('p[aria-live="polite"]') as HTMLElement;
    expect(region).toHaveTextContent('');
    await event({ projectPath: '/a', event: { event: 'step', step: 'logo-kit', status: 'done', started_at: 1, finished_at: 2, message: null } });
    await new Promise((resolve) => setTimeout(resolve, 1200));
    expect(region).toHaveTextContent('');
    await event({ projectPath: '/a', event: { event: 'end', reason: 'failed', failed_step: 'logo-kit' } });
    await waitFor(() => expect(region).toHaveTextContent('Logo Kit · a.png failed.'), { timeout: 3000 });
  });

  it('[spec:app-run-center#S55] draws every spinner, progress fill and panel animation only under motion-safe', async () => {
    bridge();
    render(<Shell />);
    await adopt(running('/a', 'Logo Kit · a.png'));
    const segment = await screen.findByRole('button', { name: /^Runs:/ });
    expect(segment.querySelector('svg')?.getAttribute('class')).toContain('motion-safe:animate-spin');
    await userEvent.setup().click(segment);
    const dock = await screen.findByRole('region', { name: /Runs ·/ });
    expect(dock.className).toContain('motion-safe:animate-in');
    expect(dock.innerHTML).toContain('motion-safe:animate-spin');
    expect(dock.innerHTML).not.toMatch(/(^|[\s"])animate-(spin|pulse|in)\b/);
  });
});

describe('the interface language', () => {
  it('[spec:app-run-center#S60] words the segment, the dock and a card in Portuguese', async () => {
    const user = userEvent.setup();
    bridge();
    const pt = { choice: 'pt-BR', resolved: 'pt-BR', systemLanguage: 'pt-BR', regionalLocale: 'pt-BR', enabled: true } as const;
    render(
      <LanguageProvider initial={pt}>
        <Shell initialTab="runs" />
      </LanguageProvider>,
    );
    await adopt(running('/work/acme', 'Logo Kit · a.png', { destination: 'project' }));
    expect(await screen.findByRole('heading', { level: 2, name: 'Execuções' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { level: 3, name: /Em andamento/ })).toBeInTheDocument();
    const segment = await screen.findByRole('button', { name: /^Execuções:/ });
    expect(segment).toHaveAccessibleName('Execuções: 1 em andamento');
    await user.click(segment);
    expect(await screen.findByRole('region', { name: /Execuções · 1 no total/ })).toBeInTheDocument();
    expect(screen.getAllByText(/^Projeto: acme/).length).toBeGreaterThan(0);
    expect(screen.getAllByRole('button', { name: 'Detalhes de Logo Kit · a.png' }).length).toBeGreaterThan(0);
  });
});

describe('an intake that is minimized', () => {
  it('[spec:app-run-center#S11] keeps its files, name and the like for the session, per tool, until it starts', async () => {
    const user = userEvent.setup();
    bridge({
      chooseWorkflowInputs: vi.fn(() => Promise.resolve({ chosen: true as const, files: [{ id: 'f1', name: 'mark.png', size: 10 }], refused: [] })),
      toolPreflight: vi.fn(() => Promise.resolve(ok({ ready: true, checks: [] }))),
      workflowDetect: vi.fn(() => Promise.resolve(ok(detectReport()))),
    });
    function Host() {
      const [open, setOpen] = useState(true);
      return (
        <>
          <button type="button" onClick={() => setOpen((value) => !value)}>
            toggle
          </button>
          {open ? <ToolIntakeScreen definition={{ ...tool, inputs: [{ key: 'logo-reference', label: 'Logo references', min: 1, extensions: ['png'] }] }} bound={[]} onStarted={vi.fn()} /> : null}
        </>
      );
    }
    render(
      <RunsProvider>
        <Host />
      </RunsProvider>,
    );
    const region = await screen.findByRole('region', { name: /Logo references/ });
    await user.click(within(region).getByRole('button', { name: /Add files/ }));
    await screen.findByText('mark.png');
    await user.type(screen.getByRole('textbox', { name: /Name this run/ }), 'My logo');
    await user.click(screen.getByRole('button', { name: 'toggle' }));
    expect(screen.queryByText('mark.png')).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'toggle' }));
    expect(await screen.findByText('mark.png')).toBeInTheDocument();
    expect(screen.getByRole('textbox', { name: /Name this run/ })).toHaveValue('My logo');
  });
});
