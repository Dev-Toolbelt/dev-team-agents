import { mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

import { afterEach, describe, expect, it, vi } from 'vitest';

import type { CliContext, StoreGcReport } from '../src/cli/operations.js';
import {
  STORE_GC_CHECK_MS,
  STORE_GC_FILE_NAME,
  STORE_GC_INITIAL_DELAY_MS,
  STORE_GC_INTERVAL_MS,
  StoreGcScheduler,
  isDue,
  readStoreGcLastRun,
  writeStoreGcLastRun,
  type StoreGcDeps,
} from '../src/main/storeGc.js';
import type { OperationResult } from '../src/shared/api.js';

const NOW = 1_800_000_000_000;
const CONTEXT: CliContext = { binary: '/bin/devteam', cwd: '/work', declarationFile: '/data/client-schemas.json' };

function ok(removed: string[] = []): OperationResult<StoreGcReport> {
  return { ok: true, outcome: 'success', data: { removed, kept: ['3.2.0'] }, command: 'devteam store gc --apply --json', durationMs: 1 };
}

function harness(overrides: Partial<StoreGcDeps> = {}) {
  const lines: string[] = [];
  const writes: number[] = [];
  const collect = vi.fn((context: CliContext) => Promise.resolve(context === CONTEXT ? ok(['3.0.0']) : ok()));
  const deps: StoreGcDeps = {
    gatedContext: () => Promise.resolve(CONTEXT),
    collect,
    workflowRunning: () => false,
    readLastRun: () => Promise.resolve(null),
    writeLastRun: (at) => {
      writes.push(at);
      return Promise.resolve();
    },
    log: (line) => lines.push(line),
    now: () => NOW,
    ...overrides,
  };
  return { scheduler: new StoreGcScheduler(deps), collect, lines, writes };
}

describe('isDue', () => {
  it('is due when it never ran, after the interval, or when the clock moved back', () => {
    expect(isDue(null, NOW)).toBe(true);
    expect(isDue(NOW - STORE_GC_INTERVAL_MS, NOW)).toBe(true);
    expect(isDue(NOW - STORE_GC_INTERVAL_MS + 1, NOW)).toBe(false);
    expect(isDue(NOW + 1, NOW)).toBe(true);
  });
});

describe('StoreGcScheduler.tick', () => {
  it('runs gc through the gated context, records the run and logs what was removed', async () => {
    const { scheduler, collect, lines, writes } = harness();
    expect(await scheduler.tick()).toBe('ran');
    expect(collect).toHaveBeenCalledWith(CONTEXT);
    expect(writes).toEqual([NOW]);
    expect(lines).toEqual(['store gc: removed 3.0.0']);
  });

  it('does nothing when the last run is recent', async () => {
    const { scheduler, collect } = harness({ readLastRun: () => Promise.resolve(NOW - 1000) });
    expect(await scheduler.tick()).toBe('not-due');
    expect(collect).not.toHaveBeenCalled();
  });

  it('never runs while a workflow is running, and does not record a run', async () => {
    const { scheduler, collect, writes } = harness({ workflowRunning: () => true });
    expect(await scheduler.tick()).toBe('workflow-running');
    expect(collect).not.toHaveBeenCalled();
    expect(writes).toEqual([]);
  });

  it('does nothing without a CLI or a schema declaration', async () => {
    const { scheduler, collect, writes } = harness({ gatedContext: () => Promise.resolve(null) });
    expect(await scheduler.tick()).toBe('no-cli');
    expect(collect).not.toHaveBeenCalled();
    expect(writes).toEqual([]);
  });

  it('logs a refusal (a newer store answers exit 4) and still records the attempt', async () => {
    const refused: OperationResult<StoreGcReport> = {
      ok: false,
      kind: 'conflict',
      message: 'the store is ahead of this client',
      exitCode: 4,
      command: 'devteam store gc --apply --json',
      durationMs: 1,
    };
    const { scheduler, lines, writes } = harness({ collect: () => Promise.resolve(refused) });
    expect(await scheduler.tick()).toBe('failed');
    expect(lines).toEqual(['store gc: the store is ahead of this client']);
    expect(writes).toEqual([NOW]);
  });

  it('never overlaps two runs', async () => {
    let release: () => void = () => undefined;
    const pending = new Promise<OperationResult<StoreGcReport>>((resolve) => {
      release = () => resolve(ok());
    });
    const { scheduler } = harness({ collect: () => pending });
    const first = scheduler.tick();
    await Promise.resolve();
    expect(await scheduler.tick()).toBe('in-flight');
    release();
    expect(await first).toBe('ran');
  });
});

describe('StoreGcScheduler timers', () => {
  it('waits the initial delay, then checks every hour, and stop() cancels the next check', async () => {
    const timers: { callback: () => void; ms: number }[] = [];
    const cleared: unknown[] = [];
    const { scheduler, collect } = harness({
      setTimer: (callback, ms) => {
        timers.push({ callback, ms });
        return timers.length;
      },
      clearTimer: (handle) => cleared.push(handle),
    });
    scheduler.start();
    expect(timers.map((timer) => timer.ms)).toEqual([STORE_GC_INITIAL_DELAY_MS]);
    timers[0]!.callback();
    await vi.waitFor(() => expect(timers).toHaveLength(2));
    expect(collect).toHaveBeenCalledTimes(1);
    expect(timers[1]!.ms).toBe(STORE_GC_CHECK_MS);
    scheduler.stop();
    expect(cleared).toEqual([2]);
  });
});

describe('StoreGcScheduler.stop during a run', () => {
  it('does not arm another check once stopped, even when the run in flight ends afterwards', async () => {
    const timers: { callback: () => void; ms: number }[] = [];
    let release: () => void = () => undefined;
    const pending = new Promise<OperationResult<StoreGcReport>>((resolve) => {
      release = () => resolve(ok());
    });
    const { scheduler } = harness({
      collect: () => pending,
      setTimer: (callback, ms) => {
        timers.push({ callback, ms });
        return timers.length;
      },
      clearTimer: () => undefined,
    });
    scheduler.start();
    timers[0]!.callback();
    await Promise.resolve();
    scheduler.stop();
    release();
    await pending;
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(timers).toHaveLength(1);
  });
});

describe('the last-run file', () => {
  let dir: string | null = null;
  afterEach(() => {
    if (dir !== null) rmSync(dir, { recursive: true, force: true });
    dir = null;
  });

  it('round-trips, and a missing or damaged file reads as never ran', async () => {
    dir = mkdtempSync(join(tmpdir(), 'store-gc-'));
    expect(await readStoreGcLastRun(dir)).toBeNull();
    await writeStoreGcLastRun(dir, NOW);
    expect(await readStoreGcLastRun(dir)).toBe(NOW);
    writeFileSync(join(dir, STORE_GC_FILE_NAME), '{"lastRunAt": "yesterday"}');
    expect(await readStoreGcLastRun(dir)).toBeNull();
    writeFileSync(join(dir, STORE_GC_FILE_NAME), 'not json');
    expect(await readStoreGcLastRun(dir)).toBeNull();
  });
});
