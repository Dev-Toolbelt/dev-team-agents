/**
 * Background removal of the core versions no project uses (ADR-0076).
 *
 * The app runs `devteam store gc --apply` a few minutes after it starts, then at most once
 * a day while it stays open in the tray. It decides nothing about which versions go: that
 * is the CLI's keep-set. It only chooses when, and it never runs while a workflow does,
 * because a workflow session reads its commands from a core version.
 *
 * The time of the last attempt that reached the CLI is kept in its own file in the app's
 * user-data directory, so a restart does not run it again the same day.
 */

import { readFile } from 'node:fs/promises';
import { join } from 'node:path';

import type { CliContext, StoreGcReport } from '../cli/operations.js';
import { replaceFile } from '../cli/replaceFile.js';
import type { OperationResult } from '../shared/api.js';

export const STORE_GC_FILE_NAME = 'store-gc.json';
/** Wait after start, so the first gc does not compete with the app's own start-up calls. */
export const STORE_GC_INITIAL_DELAY_MS = 5 * 60_000;
/** At most one run per this interval. */
export const STORE_GC_INTERVAL_MS = 24 * 60 * 60_000;
/** How often an open app checks whether a run is due. */
export const STORE_GC_CHECK_MS = 60 * 60_000;

export type StoreGcOutcome = 'ran' | 'failed' | 'not-due' | 'workflow-running' | 'no-cli' | 'in-flight';

export interface StoreGcDeps {
  /** `IpcHandle.gatedContext('store gc')`: `null` when there is no CLI or no schema declaration. */
  readonly gatedContext: () => Promise<CliContext | null>;
  readonly collect: (context: CliContext) => Promise<OperationResult<StoreGcReport>>;
  readonly workflowRunning: () => boolean;
  readonly readLastRun: () => Promise<number | null>;
  readonly writeLastRun: (at: number) => Promise<void>;
  readonly log: (message: string) => void;
  readonly now?: () => number;
  readonly setTimer?: (callback: () => void, ms: number) => unknown;
  readonly clearTimer?: (handle: unknown) => void;
}

/** Whether a run is due, given the last attempt's time. A clock that moved back counts as due. */
export function isDue(lastRun: number | null, now: number): boolean {
  if (lastRun === null) return true;
  return now - lastRun >= STORE_GC_INTERVAL_MS || now < lastRun;
}

export class StoreGcScheduler {
  private timer: unknown = null;
  private running = false;
  private stopped = false;

  constructor(private readonly deps: StoreGcDeps) {}

  start(): void {
    this.stopped = false;
    this.schedule(STORE_GC_INITIAL_DELAY_MS);
  }

  stop(): void {
    this.stopped = true;
    if (this.timer !== null) (this.deps.clearTimer ?? ((handle) => clearTimeout(handle as NodeJS.Timeout)))(this.timer);
    this.timer = null;
  }

  /** One check. Exported through the class so a test can drive it without timers. */
  async tick(): Promise<StoreGcOutcome> {
    if (this.running) return 'in-flight';
    this.running = true;
    try {
      const now = (this.deps.now ?? Date.now)();
      if (!isDue(await this.deps.readLastRun(), now)) return 'not-due';
      if (this.deps.workflowRunning()) return 'workflow-running';
      const context = await this.deps.gatedContext();
      if (context === null) return 'no-cli';
      const result = await this.deps.collect(context);
      await this.deps.writeLastRun(now).catch((error: unknown) => {
        this.deps.log(`store gc: could not record the run: ${String(error)}`);
      });
      if (!result.ok) {
        this.deps.log(`store gc: ${result.message}`);
        return 'failed';
      }
      if (result.data.removed.length > 0) {
        this.deps.log(`store gc: removed ${result.data.removed.join(', ')}`);
      }
      return 'ran';
    } catch (error) {
      this.deps.log(`store gc: ${String(error)}`);
      return 'failed';
    } finally {
      this.running = false;
    }
  }

  private schedule(ms: number): void {
    if (this.stopped) return;
    const setTimer =
      this.deps.setTimer ??
      ((callback: () => void, delay: number) => {
        const handle = setTimeout(callback, delay);
        // A pending check never keeps the process alive on its own.
        handle.unref();
        return handle;
      });
    this.timer = setTimer(() => {
      void this.tick().finally(() => this.schedule(STORE_GC_CHECK_MS));
    }, ms);
  }
}

/** The last-run record, read leniently: a missing or damaged file means "never ran". */
export async function readStoreGcLastRun(userDataDir: string): Promise<number | null> {
  try {
    const parsed: unknown = JSON.parse(await readFile(join(userDataDir, STORE_GC_FILE_NAME), 'utf8'));
    if (parsed !== null && typeof parsed === 'object' && !Array.isArray(parsed)) {
      const value = (parsed as Record<string, unknown>)['lastRunAt'];
      if (typeof value === 'number' && Number.isFinite(value)) return value;
    }
    return null;
  } catch {
    return null;
  }
}

export async function writeStoreGcLastRun(userDataDir: string, at: number): Promise<void> {
  await replaceFile(join(userDataDir, STORE_GC_FILE_NAME), `${JSON.stringify({ lastRunAt: at }, null, 2)}\n`);
}
