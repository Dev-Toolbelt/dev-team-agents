/**
 * A run paused on an approval keeps its project busy until the user stops or dismisses it (ADR-0094 § 12, spec
 * app-run-center S19-S20): the supervisor releases it then and kicks the queue. The child is a fake handle the test drives.
 */
import { describe, expect, it, vi } from 'vitest';

import type { StreamHandle } from '../src/cli/stream.js';
import type { WorkflowStreamHandlers } from '../src/cli/workflowOperations.js';
import { WorkflowSupervisor } from '../src/main/workflowSupervisor.js';

function harness() {
  const ended = vi.fn();
  const supervisor = new WorkflowSupervisor({ emit: () => undefined, notify: () => undefined, showWindow: () => undefined, onEnded: ended });
  let handlers!: WorkflowStreamHandlers;
  const stop = vi.fn();
  const handle: StreamHandle = { stop, pid: 1 };
  const start = (path = '/work/acme', label = 'Static site · Acme') =>
    supervisor.start(path, (given) => {
      handlers = given;
      return Promise.resolve(handle);
    }, { label });
  const events = {
    run: () => handlers.onEvent({ event: 'run', workflow: 'static-site', run_id: 'r1', steps: [{ id: 'layouts', title: 'Layouts', approx_minutes: 5, status: 'running' }] } as never),
    approval: () => handlers.onEvent({ event: 'approval', step: 'approval', choices: [{ id: 'a', label: 'Quiet', thesis: 'x' }] } as never),
    end: (reason: 'needs-input' | 'completed') => handlers.onEvent({ event: 'end', reason, failed_step: null } as never),
  };
  return { supervisor, ended, start, events, stop };
}

describe('a run paused on an approval', () => {
  it('[spec:app-run-center#S22][spec:app-run-center#S26] keeps the project busy, and lists it as waiting for the quit confirmation', async () => {
    const { supervisor, start, events, ended } = harness();
    await start();
    events.run();
    events.approval();
    events.end('needs-input');
    expect(supervisor.busyWith('/work/acme')).toEqual({ label: 'Static site · Acme', waiting: true });
    expect(supervisor.liveRuns()).toEqual([expect.objectContaining({ projectPath: '/work/acme', label: 'Static site · Acme', waiting: true })]);
    // The end told the queue once; the pause is not a release.
    expect(ended).toHaveBeenCalledTimes(1);
  });

  it('is released by Stop (or Dismiss): the decision is forgotten, the project is free and the queue is kicked', async () => {
    const { supervisor, start, events, ended } = harness();
    await start();
    events.run();
    events.approval();
    events.end('needs-input');
    ended.mockClear();
    expect(supervisor.stop('/work/acme')).toBe(true);
    expect(supervisor.snapshot('/work/acme')?.approval).toBeNull();
    expect(supervisor.busyWith('/work/acme')).toBeNull();
    expect(supervisor.liveRuns()).toEqual([]);
    expect(ended).toHaveBeenCalledWith('/work/acme');
    // A second Stop has nothing to release.
    expect(supervisor.stop('/work/acme')).toBe(false);
  });

  it('is not released when the run only ended: a finished run has nothing to stop', async () => {
    const { supervisor, start, events, ended } = harness();
    await start();
    events.run();
    events.end('completed');
    ended.mockClear();
    expect(supervisor.stop('/work/acme')).toBe(false);
    expect(ended).not.toHaveBeenCalled();
    expect(supervisor.busyWith('/work/acme')).toBeNull();
  });

  it('writes cancel on a live run and app-quit on quitting, and the first cause stays', async () => {
    const { supervisor, start, events, stop } = harness();
    await start();
    events.run();
    expect(supervisor.busyWith('/work/acme')).toEqual({ label: 'Static site · Acme', waiting: false });
    supervisor.stop('/work/acme');
    supervisor.stopAll();
    expect(stop).toHaveBeenNthCalledWith(1, 'cancel');
    expect(stop).toHaveBeenNthCalledWith(2, 'cancel');
  });
});

describe('a run that needs the user', () => {
  it('[spec:app-run-center#S53][spec:app-run-center#S15] sends a native notification named by the run label that says it waits for an approval, and the run stays a card to review', async () => {
    const notices: { title: string; body: string }[] = [];
    const supervisor = new WorkflowSupervisor({ emit: () => undefined, notify: (notice) => notices.push(notice), showWindow: () => undefined });
    let handlers!: WorkflowStreamHandlers;
    await supervisor.start('/work/acme', (given) => {
      handlers = given;
      return Promise.resolve({ stop: vi.fn(), pid: 1 });
    }, { label: 'Static site · Acme' });
    handlers.onEvent({ event: 'run', workflow: 'static-site', run_id: 'r1', steps: [{ id: 'approval', title: 'Approve', approx_minutes: null, status: 'running' }] } as never);
    handlers.onEvent({ event: 'approval', step: 'approval', choices: [{ id: 'a', label: 'Quiet', thesis: 'x' }] } as never);
    handlers.onEvent({ event: 'end', reason: 'needs-input', failed_step: null } as never);
    expect(notices).toEqual([expect.objectContaining({ title: 'Static site · Acme', body: expect.stringMatching(/waiting for your approval/) as string })]);
  });

  it('[spec:app-run-center#S54][spec:app-run-center#S15] names a finished run by its label in the native notification', async () => {
    const notices: { title: string }[] = [];
    const supervisor = new WorkflowSupervisor({ emit: () => undefined, notify: (notice) => notices.push(notice), showWindow: () => undefined });
    let handlers!: WorkflowStreamHandlers;
    await supervisor.start('/work/acme', (given) => {
      handlers = given;
      return Promise.resolve({ stop: vi.fn(), pid: 1 });
    }, { label: 'Logo Kit · a.png' });
    handlers.onEvent({ event: 'run', workflow: 'logo-kit', run_id: 'r1', steps: [] } as never);
    handlers.onEvent({ event: 'end', reason: 'completed', failed_step: null } as never);
    expect(notices).toEqual([expect.objectContaining({ title: 'Logo Kit · a.png' })]);
  });
});
