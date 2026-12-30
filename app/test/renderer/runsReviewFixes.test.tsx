// @vitest-environment jsdom
/**
 * The scoped-review fixes of the run center: no Resume for a run with no project, the "run folder is gone" line, the
 * dock's Esc and focus return, the live region's queue, the producer files as file cards, and a provider split that
 * keeps a draft keystroke away from the cards.
 */
import './setup.js';
import '@testing-library/jest-dom/vitest';

import { act, cleanup, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Profiler, useState } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { RunDock, RunLiveRegion, RunSegment } from '../../src/renderer/runs/RunSurface.js';
import { RunsProvider, useRunDrafts, useRuns, type RunsContextValue } from '../../src/renderer/runs/RunsProvider.js';
import { onTaskTab, placeOfSection, TaskPages } from './runsSupport.js';
import { RunsScreen } from '../../src/renderer/runs/RunsScreen.js';
import { ProducedFiles } from '../../src/renderer/runs/ProducedFiles.js';
import type { OperationResult, WorkflowEventMessage, WorkflowHistory, WorkflowHistoryEntry, WorkflowSnapshot } from '../../src/shared/api.js';
import { fakeBridge, installBridge, ok, workflowDefinition, workflowSnapshot, workflowStep } from './support.js';

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

let api: RunsContextValue;
function Grab() {
  api = useRuns();
  return null;
}
const tool = workflowDefinition({ name: 'logo-kit', kind: 'tool', title: 'Logo Kit', steps: [{ id: 'logo-kit', title: 'Logo kit', approx_minutes: 3, kind: 'command' }] });
const FEATURES = ['history', 'outputs', 'run-ref', 'label', 'origin', 'stop-cause'];
const now = Math.floor(Date.now() / 1000);
const entry = (id: string, overrides: Partial<WorkflowHistoryEntry> = {}): WorkflowHistoryEntry => ({
  run_id: id, workflow: 'logo-kit', kind: 'tool', destination: 'standalone', path: `/runs/${id}`, project_id: null, provider: 'claude', label: `Logo Kit · ${id}.png`,
  origin: 'app', started_at: now - 600, finished_at: now - 540, status: 'completed', failed_step: null, waiting_on: null, stop_cause: null, written_count: 3,
  resumable: false, folder_exists: true, workspace: true, ...overrides,
});
const page = (runs: readonly WorkflowHistoryEntry[]): OperationResult<WorkflowHistory> => ok({ runs, next_cursor: null, total: runs.length, facets: { projects: [], standalone: true } });

let pushEvent: (message: WorkflowEventMessage) => void = () => undefined;
function bridge(history: WorkflowHistoryEntry[] = []) {
  const fake = fakeBridge({
    workflowList: vi.fn((kind?: 'project' | 'tool') => Promise.resolve(ok({ workflows: kind === 'tool' ? [tool] : [workflowDefinition()], features: FEATURES }))),
    workflowHistory: vi.fn(() => Promise.resolve(page(history))),
    onWorkflowEvent: vi.fn((listener: (message: WorkflowEventMessage) => void) => {
      pushEvent = listener;
      return () => undefined;
    }),
  });
  installBridge(fake);
  return fake;
}
const running = (path: string, label: string): WorkflowSnapshot =>
  workflowSnapshot({ projectPath: path, workflow: 'logo-kit', run_id: `run-${path}`, label, steps: [workflowStep({ id: 'logo-kit', title: 'Logo kit', status: 'running', started_at: 1_790_000_000 })] });
const adopt = (snapshot: WorkflowSnapshot) =>
  act(async () => {
    api.adoptRun(snapshot);
    await Promise.resolve();
  });

function Shell({ children }: { children?: React.ReactNode }) {
  const [place, setPlace] = useState(() => placeOfSection('runs'));
  return (
    <RunsProvider place={place} onNavigate={setPlace}>
      <Grab />
      {children}
      {onTaskTab(place) ? null : <RunsScreen active={place.section === 'runs'} />}
      <TaskPages place={place} />
    </RunsProvider>
  );
}

describe('a run with no project is never resumed', () => {
  // [spec:app-run-center#S33]
  it('offers Run again, and no Resume, on a waiting standalone run; Resume stays for a project run', async () => {
    const user = userEvent.setup();
    bridge([
      entry('s1', { status: 'needs-input', waiting_on: 'decision', resumable: true, label: 'Standalone waiting' }),
      entry('p1', { workflow: 'static-site', kind: 'project', destination: null, project_id: 'p1', path: '/work/acme', label: 'Project waiting', status: 'needs-input', waiting_on: 'approval', resumable: true, workspace: false }),
    ]);
    render(<Shell />);
    const standalone = (await screen.findByText('Standalone waiting')).closest('tr') as HTMLElement;
    const project = (await screen.findByText('Project waiting')).closest('tr') as HTMLElement;
    expect(within(standalone).queryByRole('button', { name: 'Resume' })).not.toBeInTheDocument();
    expect(within(project).getByRole('button', { name: 'Resume' })).toBeInTheDocument();
    await user.click(within(standalone).getByRole('button', { name: /More actions/ }));
    expect(await screen.findByRole('menuitem', { name: 'Run again' })).toBeInTheDocument();
    expect(screen.queryByRole('menuitem', { name: 'Resume' })).not.toBeInTheDocument();
  });
});

describe('a run folder that is gone', () => {
  // [spec:app-run-center#S46]
  it('says so as a line in the row menu, not only as a tooltip', async () => {
    const user = userEvent.setup();
    bridge([entry('g1', { folder_exists: false })]);
    render(<Shell />);
    const row = (await screen.findByText('Logo Kit · g1.png')).closest('tr') as HTMLElement;
    await user.click(within(row).getByRole('button', { name: /More actions/ }));
    expect(await screen.findByText('The run folder is gone.')).toBeVisible();
  });

  // [spec:app-run-center#S46]
  it('says so in the detail header when the record of a run opened without a history row cannot be read', async () => {
    const fake = bridge();
    vi.mocked(fake.workflowStatus).mockResolvedValue({ ok: false, kind: 'unavailable', message: 'no such path', exitCode: 2, command: 'status', durationMs: 0 });
    render(<Shell />);
    await adopt(workflowSnapshot({ projectPath: '/runs/gone', workflow: 'logo-kit', run_id: 'r9', destination: 'standalone', state: 'ended', end: { reason: 'completed', failed_step: null }, steps: [workflowStep({ id: 'logo-kit', status: 'done' })] }));
    act(() => api.openDetail({ path: '/runs/gone', workflow: 'logo-kit', runId: 'r9' }));
    expect(await screen.findByText('The run folder is gone.')).toBeInTheDocument();
  });
});

describe('the dock', () => {
  const dockShell = () =>
    render(
      <Shell>
        <input aria-label="a field" />
        <RunSegment />
        <RunDock />
        <RunLiveRegion />
      </Shell>,
    );

  // [spec:app-run-center#S3]
  it('closes on Esc from anywhere, since an auto-opened dock holds no focus, but not while a dialog is open', async () => {
    const user = userEvent.setup();
    bridge();
    dockShell();
    await adopt(running('/a', 'Logo Kit · a.png'));
    act(() => api.autoOpenDock('/a'));
    expect(await screen.findByRole('region', { name: /Runs ·/ })).toBeInTheDocument();
    expect(document.body).toHaveFocus();
    await user.keyboard('{Escape}');
    await waitFor(() => expect(screen.queryByRole('region', { name: /Runs ·/ })).not.toBeInTheDocument());

    act(() => api.setDockOpen(true));
    await screen.findByRole('region', { name: /Runs ·/ });
    const dialog = document.createElement('div');
    dialog.setAttribute('role', 'dialog');
    document.body.append(dialog);
    await user.keyboard('{Escape}');
    expect(screen.getByRole('region', { name: /Runs ·/ })).toBeInTheDocument();
    dialog.remove();
  });

  // [spec:app-run-center#S3]
  it('gives focus back to the control that had it when it opened, however it opened, and forgets it after', async () => {
    const user = userEvent.setup();
    bridge();
    dockShell();
    await adopt(running('/a', 'Logo Kit · a.png'));
    const field = screen.getByRole('textbox', { name: 'a field' });
    field.focus();
    act(() => api.autoOpenDock('/a'));
    await screen.findByRole('region', { name: /Runs ·/ });
    await user.click(screen.getByRole('button', { name: 'Collapse the runs panel' }));
    await waitFor(() => expect(field).toHaveFocus());
    // The next open starts from the segment, not from the control remembered before.
    const segment = screen.getByRole('button', { name: /^Runs:/ });
    segment.focus();
    await user.click(segment);
    await screen.findByRole('region', { name: /Runs ·/ });
    await user.click(screen.getByRole('button', { name: 'Collapse the runs panel' }));
    await waitFor(() => expect(segment).toHaveFocus());
  });
});

describe('the live region', () => {
  // [spec:app-run-center#S55]
  it('says every announcement in order, none dropped for a newer one', async () => {
    bridge();
    render(
      <Shell>
        <RunLiveRegion />
      </Shell>,
    );
    await adopt(running('/a', 'Alpha'));
    await adopt(running('/b', 'Beta'));
    const region = document.querySelector('p[aria-live="polite"]') as HTMLElement;
    await act(async () => {
      pushEvent({ projectPath: '/a', event: { event: 'end', reason: 'completed', failed_step: null } });
      pushEvent({ projectPath: '/b', event: { event: 'end', reason: 'completed', failed_step: null } });
      await Promise.resolve();
    });
    await waitFor(() => expect(region).toHaveTextContent('Alpha finished.'), { timeout: 3000 });
    await waitFor(() => expect(region).toHaveTextContent('Beta finished.'), { timeout: 4000 });
  });

  it('cancels its pending frame when it unmounts', async () => {
    bridge();
    // A frame that never fires: the region must cancel it itself when it goes away.
    vi.spyOn(globalThis, 'requestAnimationFrame').mockReturnValue(4242);
    const cancel = vi.spyOn(globalThis, 'cancelAnimationFrame');
    const view = render(
      <Shell>
        <RunLiveRegion />
      </Shell>,
    );
    await adopt(running('/a', 'Alpha'));
    await act(async () => {
      pushEvent({ projectPath: '/a', event: { event: 'end', reason: 'completed', failed_step: null } });
      await new Promise((resolve) => setTimeout(resolve, 1200));
    });
    view.unmount();
    expect(cancel).toHaveBeenCalledWith(4242);
  });
});

describe('what a card re-renders for', () => {
  it('leaves a card alone when another run changes or a draft is typed', async () => {
    bridge();
    const renders: string[] = [];
    let drafts!: ReturnType<typeof useRunDrafts>;
    const Draft = () => {
      drafts = useRunDrafts();
      return null;
    };
    render(
      <Shell>
        <Draft />
        <Profiler id="cards" onRender={(_id, phase) => renders.push(phase)}>
          <RunDock />
        </Profiler>
      </Shell>,
    );
    await adopt(running('/a', 'Alpha'));
    act(() => api.setDockOpen(true));
    await screen.findByRole('region', { name: /Runs ·/ });
    await new Promise((resolve) => setTimeout(resolve, 50));
    renders.length = 0;
    act(() => drafts.setDraft('logo-kit', { draft: 1 }));
    act(() => drafts.setDraft('logo-kit', { draft: 2 }));
    expect(renders).toHaveLength(0);
  });
});

describe('the files a run produced', () => {
  // [spec:app-run-center#S46]
  it('draws each as a file card with a translated type, and keeps the actions of a missing one visible but off', async () => {
    const fake = bridge();
    vi.mocked(fake.workflowOutputs).mockResolvedValue(ok({ groups: [{ workflow: 'logo-kit', kind: 'tool', title: 'Logo kit', run_id: 'r1', finished_at: 1, items: [{ step: 's', key: 'doc', title: 'doc', path: 'out/guide.md', type: 'file', kind: 'text', exists: false }] }], count: 1 }));
    render(
      <RunsProvider>
        <ProducedFiles
          projectPath="/work/acme"
          workflow="logo-kit"
          loading={false}
          listed
          steps={[{ stepId: 's', stepTitle: 'Step', state: { phase: 'done', artifacts: [{ key: 'doc', path: 'out/guide.md', kind: 'markdown', content: null }] } }]}
        />
      </RunsProvider>,
    );
    expect(await screen.findByText('guide.md')).toBeInTheDocument();
    expect(screen.queryByText('markdown')).not.toBeInTheDocument();
    expect(await screen.findByText('Not found')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Open guide.md' })).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Show guide.md in folder' })).toBeDisabled();
  });
});

describe('the second review round', () => {
  // [spec:app-run-center#S55]
  it('lets a remounted live region say what comes next, and not what it already said', async () => {
    bridge();
    function Toggle() {
      const [on, setOn] = useState(true);
      return (
        <>
          <button onClick={() => setOn((value) => !value)}>toggle</button>
          {on ? <RunLiveRegion /> : null}
        </>
      );
    }
    const user = userEvent.setup();
    render(
      <Shell>
        <Toggle />
      </Shell>,
    );
    await adopt(running('/a', 'Alpha'));
    await adopt(running('/b', 'Beta'));
    await act(async () => {
      pushEvent({ projectPath: '/a', event: { event: 'end', reason: 'completed', failed_step: null } });
      await Promise.resolve();
    });
    await waitFor(() => expect(document.querySelector('p[aria-live="polite"]')).toHaveTextContent('Alpha finished.'), { timeout: 3000 });
    await user.click(screen.getByRole('button', { name: 'toggle' }));
    await user.click(screen.getByRole('button', { name: 'toggle' }));
    // Nothing is replayed, and the timer of the first mount did not stall the queue.
    expect(document.querySelector('p[aria-live="polite"]')).toHaveTextContent('');
    await act(async () => {
      pushEvent({ projectPath: '/b', event: { event: 'end', reason: 'completed', failed_step: null } });
      await Promise.resolve();
    });
    await waitFor(() => expect(document.querySelector('p[aria-live="polite"]')).toHaveTextContent('Beta finished.'), { timeout: 3000 });
  });

  // [spec:app-run-center#S21]
  it('stops looking for a queued run that started once the provider is gone', async () => {
    const fake = bridge();
    let pushQueue: (entries: never[]) => void = () => undefined;
    vi.mocked(fake.onWorkflowQueue).mockImplementation(((listener: typeof pushQueue) => {
      pushQueue = listener;
      return () => undefined;
    }));
    // The folder still shows the blocker's ended run, so the start is looked for again.
    vi.mocked(fake.workflowSnapshot).mockResolvedValue(workflowSnapshot({ projectPath: '/work/acme', state: 'ended', label: 'Blocker', end: { reason: 'completed', failed_step: null } }));
    const view = render(<Shell />);
    const queued = { id: 'q1', workflow: 'logo-kit', projectPath: '/work/acme', projectId: 'p1', label: 'Mine', provider: 'claude', enqueuedAt: Date.now(), position: 1, state: 'queued', blocker: null, problem: null };
    act(() => pushQueue([queued] as never));
    act(() => pushQueue([]));
    await waitFor(() => expect(fake.workflowSnapshot).toHaveBeenCalledTimes(1));
    view.unmount();
    await new Promise((resolve) => setTimeout(resolve, 700));
    expect(fake.workflowSnapshot).toHaveBeenCalledTimes(1);
  });

  // [spec:app-run-center#S46]
  it('never shows the folder-gone note next to an enabled Run again', async () => {
    const user = userEvent.setup();
    bridge([entry('w1', { workspace: false }), entry('w2', { workspace: true })]);
    render(<Shell />);
    const gone = (await screen.findByText('Logo Kit · w1.png')).closest('tr') as HTMLElement;
    await user.click(within(gone).getByRole('button', { name: /More actions/ }));
    expect(await screen.findByText('The run folder is gone.')).toBeInTheDocument();
    expect(screen.getByRole('menuitem', { name: 'Run again' })).toHaveAttribute('aria-disabled', 'true');
    await user.keyboard('{Escape}');
    const fine = screen.getByText('Logo Kit · w2.png').closest('tr') as HTMLElement;
    await user.click(within(fine).getByRole('button', { name: /More actions/ }));
    expect(screen.queryByText('The run folder is gone.')).not.toBeInTheDocument();
    expect(await screen.findByRole('menuitem', { name: 'Run again' })).not.toHaveAttribute('aria-disabled', 'true');
  });

  // [spec:app-run-center#S3]
  it('keeps the dock open on Esc while a listbox is open or the focus is in a text field', async () => {
    const user = userEvent.setup();
    bridge();
    render(
      <Shell>
        <input aria-label="a field" />
        <RunDock />
      </Shell>,
    );
    await adopt(running('/a', 'Alpha'));
    act(() => api.setDockOpen(true));
    await screen.findByRole('region', { name: /Runs ·/ });
    screen.getByRole('textbox', { name: 'a field' }).focus();
    await user.keyboard('{Escape}');
    expect(screen.getByRole('region', { name: /Runs ·/ })).toBeInTheDocument();
    (document.activeElement as HTMLElement).blur();
    const listbox = document.createElement('div');
    listbox.setAttribute('role', 'listbox');
    document.body.append(listbox);
    await user.keyboard('{Escape}');
    expect(screen.getByRole('region', { name: /Runs ·/ })).toBeInTheDocument();
    listbox.remove();
    await user.keyboard('{Escape}');
    await waitFor(() => expect(screen.queryByRole('region', { name: /Runs ·/ })).not.toBeInTheDocument());
  });
});
