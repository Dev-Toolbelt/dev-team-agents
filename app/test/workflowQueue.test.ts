/**
 * The run queue of the main process (ADR-0094 § 8-13, spec app-run-center S16-S26): the line per project, what starts
 * its head and when, the not-started path, removal, and what quitting drops. The start itself is a fake the tests drive.
 */
import { resolve } from 'node:path';

import { describe, expect, it, vi } from 'vitest';

import { QUEUE_RECHECK_MS, QUIT_DIALOG_NAMES, WorkflowQueue, quitDialogSpec, type QueueAttempt, type QueueInput } from '../src/main/workflowQueue.js';
import type { ToolRequest, WorkflowQueueEntry } from '../src/shared/api.js';
import { createTranslator } from '../src/shared/i18n/index.js';

const request = (workflow = 'logo-kit'): ToolRequest => ({ workflow, destination: 'project', path: '/work/acme', provider: 'claude', inputs: {}, options: {} });
const input = (label: string, overrides: Partial<QueueInput> = {}): QueueInput => ({
  request: request(),
  projectPath: '/work/acme',
  projectId: 'p1',
  provider: 'claude',
  label,
  external: false,
  ...overrides,
});

/** A blocker map keyed by the resolved path, as the queue and the supervisor key a project (a drive letter on Windows). */
class PathMap<V> extends Map<string, V> {
  override get(key: string): V | undefined {
    return super.get(resolve(key));
  }
  override set(key: string, value: V): this {
    return super.set(resolve(key), value);
  }
  override delete(key: string): boolean {
    return super.delete(resolve(key));
  }
}

/** The queue with a scripted `attempt`, a supervisor whose blocker the test sets, and timers the test fires. */
function harness() {
  const attempts: { label: string; resolve: (answer: QueueAttempt) => void }[] = [];
  const answers: QueueAttempt[] = [];
  const emitted: (readonly WorkflowQueueEntry[])[] = [];
  const blockers = new PathMap<{ label: string | null }>();
  const timers: { callback: () => void; ms: number; cleared: boolean }[] = [];
  let ids = 0;
  const queue = new WorkflowQueue({
    emit: (entries) => emitted.push(entries),
    supervisorBlocker: (path) => blockers.get(path) ?? null,
    attempt: (_request, label) => {
      const next = answers.shift();
      if (next !== undefined) {
        attempts.push({ label, resolve: () => undefined });
        return Promise.resolve(next);
      }
      return new Promise<QueueAttempt>((resolve) => attempts.push({ label, resolve }));
    },
    setTimer: (callback, ms) => {
      const timer = {
        ms,
        cleared: false,
        callback: () => {
          timer.cleared = true;
          callback();
        },
      };
      timers.push(timer);
      return timer;
    },
    clearTimer: (handle) => {
      (handle as { cleared: boolean }).cleared = true;
    },
    newId: () => `q${String(++ids)}`,
    now: () => 1_000,
  });
  const tick = () => new Promise((resolve) => setTimeout(resolve, 0));
  const live = () => timers.filter((timer) => !timer.cleared);
  return { queue, attempts, answers, emitted, blockers, timers, live, tick };
}

describe('what the queue holds and shows', () => {
  it('[spec:app-run-center#S18][spec:app-run-center#S24] numbers the entries of one project in order, names the blocker the supervisor holds, and keeps projects apart', async () => {
    const { queue, blockers, tick } = harness();
    blockers.set('/work/acme', { label: 'Design System · acme.png' });
    const first = queue.enqueue(input('Logo Kit · a.png'));
    queue.enqueue(input('Logo Kit · b.png'));
    queue.enqueue(input('SEO · c', { projectPath: '/work/beta', projectId: 'p2' }));
    await tick();
    const list = queue.list();
    expect(first.position).toBe(1);
    expect(list.map((entry) => [entry.label, entry.position])).toEqual([
      ['Logo Kit · a.png', 1],
      ['Logo Kit · b.png', 2],
      ['SEO · c', 1],
    ]);
    // The first waits on the supervised run; the second waits on the first, by its label.
    expect(list[0]?.blocker).toEqual({ label: 'Design System · acme.png', external: false });
    expect(list[1]?.blocker).toEqual({ label: 'Logo Kit · a.png', external: false });
    expect(list[2]?.blocker).toBeNull();
  });

  it('[spec:app-run-center#S22] says a blocker the app does not supervise is external', async () => {
    const { queue, answers, tick } = harness();
    answers.push({ kind: 'busy' });
    queue.enqueue(input('Logo Kit · a.png', { external: true }));
    await tick();
    expect(queue.list()[0]?.blocker).toEqual({ label: null, external: true });
  });
});

describe('only the idle check queues, and the head starts in order', () => {
  it('[spec:app-run-center#S21][spec:app-run-center#S24] starts the head when the supervised run ends, then the next, never two at once, in first-in first-out order', async () => {
    const { queue, attempts, blockers, tick } = harness();
    blockers.set('/work/acme', { label: 'Design System · acme.png' });
    queue.enqueue(input('first'));
    queue.enqueue(input('second'));
    await tick();
    // The supervisor holds the folder: nothing is tried, no preflight is spent.
    expect(attempts).toHaveLength(0);

    blockers.delete('/work/acme');
    queue.kick('/work/acme');
    await tick();
    expect(attempts.map((attempt) => attempt.label)).toEqual(['first']);
    // The first is still starting: the second waits for its answer.
    attempts[0]!.resolve({ kind: 'started' });
    await tick();
    expect(attempts.map((attempt) => attempt.label)).toEqual(['first', 'second']);
    attempts[1]!.resolve({ kind: 'started' });
    await tick();
    expect(queue.size()).toBe(0);
  });

  it('[spec:app-run-center#S22] keeps the project busy while its blocker waits on an approval, and tries the head only once that is released', async () => {
    const { queue, attempts, blockers, tick } = harness();
    blockers.set('/work/acme', { label: 'Static site' });
    queue.enqueue(input('queued'));
    queue.kick('/work/acme');
    await tick();
    expect(attempts).toHaveLength(0);
    expect(queue.list()[0]?.blocker?.label).toBe('Static site');
    blockers.delete('/work/acme');
    queue.kick('/work/acme');
    await tick();
    expect(attempts).toHaveLength(1);
  });

  it('puts a new run behind the entries already waiting for the project', async () => {
    const { queue, blockers, tick } = harness();
    blockers.set('/work/acme', { label: 'x' });
    queue.enqueue(input('a'));
    await tick();
    expect(queue.hasEntries('/work/acme')).toBe(true);
    expect(queue.hasEntries('/work/other')).toBe(false);
  });
});

describe('a blocker the app does not supervise', () => {
  it('[spec:app-run-center#S22] is asked again every 15 seconds, and the head starts once the lock is gone', async () => {
    const { queue, answers, attempts, live, tick } = harness();
    answers.push({ kind: 'busy' });
    queue.enqueue(input('a', { external: true }));
    await tick();
    expect(live()).toHaveLength(1);
    expect(live()[0]?.ms).toBe(QUEUE_RECHECK_MS);
    expect(QUEUE_RECHECK_MS).toBe(15_000);

    answers.push({ kind: 'busy' });
    live()[0]!.callback();
    await tick();
    expect(attempts).toHaveLength(2);
    expect(live()).toHaveLength(1);

    answers.push({ kind: 'started' });
    live()[0]!.callback();
    await tick();
    expect(queue.size()).toBe(0);
    // Nothing is left to wait for: no timer stays armed.
    expect(live()).toHaveLength(0);
  });

  it('does not stack timers while it keeps finding the lock held', async () => {
    const { queue, answers, timers, tick } = harness();
    answers.push({ kind: 'busy' });
    queue.enqueue(input('a', { external: true }));
    queue.enqueue(input('b', { external: true }));
    await tick();
    expect(timers.filter((timer) => !timer.cleared)).toHaveLength(1);
  });
});

describe('an entry that cannot start any more', () => {
  const problem: QueueAttempt = { kind: 'problem', check: 'provider-auth', message: 'claude is not signed in.' };

  it('[spec:app-run-center#S23] becomes not-started with the reason, stays in the list, and the next entry is tried', async () => {
    const { queue, answers, attempts, tick } = harness();
    answers.push(problem, { kind: 'started' });
    queue.enqueue(input('first'));
    queue.enqueue(input('second'));
    await tick();
    await tick();
    expect(attempts.map((attempt) => attempt.label)).toEqual(['first', 'second']);
    const [first] = queue.list();
    expect(first).toMatchObject({ label: 'first', state: 'not-started', position: 0, problem: { check: 'provider-auth', message: 'claude is not signed in.' } });
    expect(queue.size()).toBe(1);
  });

  it('[spec:app-run-center#S23] is started again by Tentar de novo when every check now passes', async () => {
    const { queue, answers, tick } = harness();
    answers.push(problem);
    queue.enqueue(input('first'));
    await tick();
    const id = queue.list()[0]!.id;
    answers.push({ kind: 'started' });
    expect(await queue.retry(id)).toEqual({ ok: true });
    expect(queue.size()).toBe(0);
  });

  it('[spec:app-run-center#S23] keeps the entry, with the new reason, when Tentar de novo still finds a failing check', async () => {
    const { queue, answers, tick } = harness();
    answers.push(problem);
    queue.enqueue(input('first'));
    await tick();
    const id = queue.list()[0]!.id;
    answers.push({ kind: 'problem', check: 'workspace', message: 'The folder is read-only.' });
    const answer = await queue.retry(id);
    expect(answer).toMatchObject({ ok: false, message: 'The folder is read-only.' });
    expect(queue.list()[0]).toMatchObject({ state: 'not-started', problem: { check: 'workspace', message: 'The folder is read-only.' } });
  });

  it('[spec:app-run-center#S23] goes to the end of the line when Tentar de novo finds the project busy again', async () => {
    const { queue, answers, blockers, tick } = harness();
    blockers.set('/work/acme', { label: 'x' });
    queue.enqueue(input('stuck'));
    await tick();
    // Force `stuck` into not-started through a try that failed.
    blockers.delete('/work/acme');
    answers.push(problem);
    queue.kick('/work/acme');
    await tick();
    expect(queue.list()[0]?.state).toBe('not-started');
    blockers.set('/work/acme', { label: 'y' });
    queue.enqueue(input('later'));
    const id = queue.list().find((entry) => entry.label === 'stuck')!.id;
    expect(await queue.retry(id)).toEqual({ ok: true });
    expect(queue.list().map((entry) => [entry.label, entry.state])).toEqual([
      ['later', 'queued'],
      ['stuck', 'queued'],
    ]);
  });

  it('refuses Tentar de novo on an entry that is only waiting, and on an unknown id', async () => {
    const { queue, blockers, tick } = harness();
    blockers.set('/work/acme', { label: 'x' });
    queue.enqueue(input('waiting'));
    await tick();
    expect((await queue.retry(queue.list()[0]!.id)).ok).toBe(false);
    expect((await queue.retry('nope')).ok).toBe(false);
  });

  it('[spec:app-run-center#S23] is dropped by Remover', async () => {
    const { queue, answers, tick } = harness();
    answers.push(problem);
    queue.enqueue(input('first'));
    await tick();
    expect(queue.remove(queue.list()[0]!.id)).toEqual({ ok: true });
    expect(queue.size()).toBe(0);
  });

  it('turns a start that throws into a not-started entry, never an unhandled rejection', async () => {
    const log = vi.fn();
    const queue = new WorkflowQueue({
      emit: () => undefined,
      supervisorBlocker: () => null,
      attempt: () => Promise.reject(new Error('spawn exploded')),
      log,
    });
    queue.enqueue(input('boom'));
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(queue.list()[0]).toMatchObject({ state: 'not-started', problem: { check: 'start' } });
    expect(log).toHaveBeenCalledWith(expect.stringContaining('spawn exploded'));
  });
});

describe('cancel', () => {
  it('[spec:app-run-center#S25] removes a waiting entry, tells the renderer, and lets the one behind it take its place', async () => {
    const { queue, blockers, emitted, attempts, tick } = harness();
    blockers.set('/work/acme', { label: 'x' });
    queue.enqueue(input('a'));
    queue.enqueue(input('b'));
    await tick();
    const [a] = queue.list();
    expect(queue.remove(a!.id)).toEqual({ ok: true });
    expect(queue.list().map((entry) => [entry.label, entry.position])).toEqual([['b', 1]]);
    expect(emitted.at(-1)?.map((entry) => entry.label)).toEqual(['b']);
    blockers.delete('/work/acme');
    queue.kick('/work/acme');
    await tick();
    expect(attempts.map((attempt) => attempt.label)).toEqual(['b']);
  });

  it('answers an unknown id with a refusal and leaves the queue alone', async () => {
    const { queue, blockers, tick } = harness();
    blockers.set('/work/acme', { label: 'x' });
    queue.enqueue(input('a'));
    await tick();
    expect(queue.remove('nope').ok).toBe(false);
    expect(queue.size()).toBe(1);
  });

  it('[spec:app-run-center#S25] never starts an entry removed while its try was in flight', async () => {
    const { queue, attempts, tick } = harness();
    queue.enqueue(input('a'));
    await tick();
    const id = queue.list()[0]!.id;
    queue.remove(id);
    attempts[0]!.resolve({ kind: 'started' });
    await tick();
    expect(queue.size()).toBe(0);
  });
});

describe('quitting', () => {
  it('refuses to start anything once dropped: an attempt in flight, a kick and a retry all do nothing', async () => {
    const { queue, attempts, tick } = harness();
    queue.enqueue(input('a'));
    queue.enqueue(input('b'));
    await tick();
    expect(attempts).toHaveLength(1);
    queue.dropAll();
    expect(queue.isClosed).toBe(true);
    // The attempt in flight answers after the quit was confirmed: it must not make the queue try the next entry.
    attempts[0]!.resolve({ kind: 'started' });
    await tick();
    queue.kick('/work/acme');
    queue.enqueue(input('c'));
    await tick();
    expect(attempts).toHaveLength(1);
    expect(await queue.retry(queue.list()[0]?.id ?? 'x')).toMatchObject({ ok: false });
  });

  it('[spec:app-run-center#S26] drops every entry and its timers, and says what was dropped', async () => {
    const { queue, answers, live, emitted, tick } = harness();
    answers.push({ kind: 'busy' });
    queue.enqueue(input('a', { external: true }));
    queue.enqueue(input('b', { external: true }));
    await tick();
    expect(live()).toHaveLength(1);
    const dropped = queue.dropAll();
    expect(dropped.map((entry) => entry.label)).toEqual(['a', 'b']);
    expect(queue.size()).toBe(0);
    expect(live()).toHaveLength(0);
    expect(emitted.at(-1)).toEqual([]);
  });

  it('[spec:app-run-center#S15][spec:app-run-center#S26] lists live and queued runs apart in the quit confirmation, names each by its label, and keeps everything on the second button', () => {
    const t = createTranslator('en');
    const queued = [{ label: 'Logo Kit · b.png' }, { label: 'SEO · c' }] as WorkflowQueueEntry[];
    const spec = quitDialogSpec(
      [
        { projectPath: '/a', label: 'Design System · a.png', workflow: 'design-system', waiting: false },
        { projectPath: '/b', label: null, workflow: 'static-site', waiting: true },
      ],
      queued,
      t,
    );
    expect(spec.defaultId).toBe(1);
    expect(spec.cancelId).toBe(1);
    expect(spec.detail).toContain('Design System · a.png');
    expect(spec.detail).toContain('static-site');
    expect(spec.detail).toContain('Logo Kit · b.png');
    expect(spec.detail).toContain('SEO · c');
    // Two sections: the running ones first, the queued ones after, never mixed.
    expect(spec.detail.indexOf('Design System · a.png')).toBeLessThan(spec.detail.indexOf('Logo Kit · b.png'));
    expect(spec.detail.split('\n\n').length).toBeGreaterThanOrEqual(3);
  });

  it('has no queued section when nothing is queued, and says how many more past the names it lists', () => {
    const t = createTranslator('en');
    const many = Array.from({ length: QUIT_DIALOG_NAMES + 3 }, (_, index) => ({ label: `Run ${String(index)}` })) as WorkflowQueueEntry[];
    const without = quitDialogSpec([{ projectPath: '/a', label: 'Only', workflow: null, waiting: false }], [], t);
    const withMany = quitDialogSpec([], many, t);
    expect(without.detail.split('\n\n')).toHaveLength(2);
    expect(withMany.detail).toContain('Run 0');
    expect(withMany.detail).not.toContain(`Run ${String(QUIT_DIALOG_NAMES)}`);
    expect(withMany.detail).toContain('3');
  });
});
