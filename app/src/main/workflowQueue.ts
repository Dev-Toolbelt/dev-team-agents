/**
 * The run queue of the main process (ADR-0094 sections 11 to 17): a first-in, first-out line per project
 * for a tool run "in a project" that found the project busy and nothing else wrong.
 *
 * It holds the start request the intake built and nothing else. The CLI has no queue and is never told
 * about an entry; a run reaches it only when it starts. The queue lives for the session: quitting drops it,
 * because a run restored after a restart would start against a project the user may have changed since.
 *
 * What it knows of the world arrives through `deps`, which is what lets the tests drive it with a fake
 * start and a fake clock, and what keeps it free of `electron`:
 * - `supervisorBlocker`: whether the supervisor holds the project (a run in progress, or paused on an approval);
 * - `attempt`: the full preflight and, when every check passes, the start. `busy` is the answer when the
 *   project's lock is the only check that fails.
 *
 * A blocker the app does not supervise (a CLI run, another app window) cannot call back, so while an entry
 * waits on one the queue asks again every `QUEUE_RECHECK_MS`.
 */

import { randomUUID } from 'node:crypto';
import { resolve } from 'node:path';

import type { Translate } from '../shared/i18n/index.js';
import type { ToolRequest, WorkflowActionAnswer, WorkflowQueueEntry } from '../shared/api.js';
import type { Provider } from '../shared/providers.js';
import { currentMainTranslator } from './mainTranslator.js';
import type { WorkflowLiveRun } from './workflowSupervisor.js';

/** How often an entry blocked by a run the app does not supervise asks again. */
export const QUEUE_RECHECK_MS = 15_000;
/** Names the quit confirmation lists per section before it says how many more there are. */
export const QUIT_DIALOG_NAMES = 8;

/** What one try at starting an entry came to. */
export type QueueAttempt =
  /** Every check passed and the run started: the entry leaves the queue. */
  | { readonly kind: 'started' }
  /** The project's lock is the only check that fails. */
  | { readonly kind: 'busy' }
  /** Another check fails, or the start was refused: the check's id and its message in plain words. */
  | { readonly kind: 'problem'; readonly check: string; readonly message: string };

export interface WorkflowQueueDeps {
  /** The whole queue, after every change. */
  readonly emit: (entries: readonly WorkflowQueueEntry[]) => void;
  /** What the supervisor holds for a project folder: its label, or `null` when it holds nothing. */
  readonly supervisorBlocker: (projectPath: string) => { readonly label: string | null } | null;
  readonly attempt: (request: ToolRequest, label: string) => Promise<QueueAttempt>;
  readonly recheckMs?: number;
  readonly setTimer?: (callback: () => void, ms: number) => unknown;
  readonly clearTimer?: (handle: unknown) => void;
  readonly now?: () => number;
  readonly newId?: () => string;
  readonly log?: (message: string) => void;
}

/** What the queue is given to hold. `external` is `true` when the project was busy with a run the app does not supervise. */
export interface QueueInput {
  readonly request: ToolRequest;
  readonly projectPath: string;
  readonly projectId: string;
  readonly provider: Provider;
  readonly label: string;
  readonly external: boolean;
}

interface Held {
  readonly id: string;
  readonly request: ToolRequest;
  readonly key: string;
  readonly projectPath: string;
  readonly projectId: string;
  readonly workflow: string;
  readonly provider: Provider;
  readonly label: string;
  enqueuedAt: number;
  state: 'queued' | 'not-started';
  problem: { readonly check: string; readonly message: string } | null;
}

const tx: Translate = (key, vars) => currentMainTranslator()(key, vars);

export class WorkflowQueue {
  private entries: Held[] = [];
  /** Projects whose last try found a lock the app does not supervise. */
  private readonly external = new Set<string>();
  private readonly timers = new Map<string, unknown>();
  private readonly pumping = new Set<string>();
  private readonly again = new Set<string>();
  private readonly retrying = new Set<string>();
  /** Set by `dropAll`, for good: the app is quitting, so nothing may start from here on. */
  private closed = false;

  constructor(private readonly deps: WorkflowQueueDeps) {}

  /** The queue as the renderer sees it, in the order entries were queued. */
  list(): readonly WorkflowQueueEntry[] {
    const rank = new Map<string, number>();
    const last = new Map<string, Held>();
    return this.entries.map((held): WorkflowQueueEntry => {
      let position = 0;
      let blocker: WorkflowQueueEntry['blocker'] = null;
      if (held.state === 'queued') {
        position = (rank.get(held.key) ?? 0) + 1;
        rank.set(held.key, position);
        const ahead = last.get(held.key);
        const supervised = this.deps.supervisorBlocker(held.key);
        if (ahead !== undefined) blocker = { label: ahead.label, external: false };
        else if (supervised !== null) blocker = { label: supervised.label, external: false };
        else if (this.external.has(held.key)) blocker = { label: null, external: true };
        last.set(held.key, held);
      }
      return {
        id: held.id,
        workflow: held.workflow,
        projectPath: held.projectPath,
        projectId: held.projectId,
        label: held.label,
        provider: held.provider,
        enqueuedAt: held.enqueuedAt,
        position,
        state: held.state,
        blocker,
        problem: held.problem,
      };
    });
  }

  /** Whether the queue was dropped for a quit. A start in flight reads it right before it launches. */
  get isClosed(): boolean {
    return this.closed;
  }

  size(): number {
    return this.entries.length;
  }

  /** Whether the project has an entry waiting or stuck: a new run for it queues behind them rather than jumping the line. */
  hasEntries(projectPath: string): boolean {
    const key = resolve(projectPath);
    return this.entries.some((held) => held.key === key && held.state === 'queued');
  }

  enqueue(input: QueueInput): WorkflowQueueEntry {
    const key = resolve(input.projectPath);
    const held: Held = {
      id: this.deps.newId?.() ?? randomUUID(),
      request: input.request,
      key,
      projectPath: input.projectPath,
      projectId: input.projectId,
      workflow: input.request.workflow,
      provider: input.provider,
      label: input.label,
      enqueuedAt: (this.deps.now ?? Date.now)(),
      state: 'queued',
      problem: null,
    };
    this.entries.push(held);
    if (input.external) this.external.add(key);
    const view = this.list().find((entry) => entry.id === held.id) as WorkflowQueueEntry;
    this.changed();
    void this.pump(key);
    return view;
  }

  /** Removes a queued or not-started entry. */
  remove(id: string): WorkflowActionAnswer {
    const held = this.entries.find((entry) => entry.id === id);
    if (held === undefined) return { ok: false, message: tx('dialog.runs.queueUnknown') };
    this.entries = this.entries.filter((entry) => entry !== held);
    this.settle(held.key);
    this.changed();
    return { ok: true };
  }

  /**
   * Another try at a `not-started` entry, with every check run again: it starts when they pass, goes to the end of its
   * project's line when only the project is busy, and otherwise stays `not-started` with the new reason.
   */
  async retry(id: string): Promise<WorkflowActionAnswer> {
    if (this.closed) return { ok: false, message: tx('dialog.runs.queueUnknown') };
    const held = this.entries.find((entry) => entry.id === id);
    if (held === undefined) return { ok: false, message: tx('dialog.runs.queueUnknown') };
    if (held.state !== 'not-started' || this.retrying.has(id)) return { ok: false, message: tx('dialog.runs.queueNotRetryable') };
    this.retrying.add(id);
    try {
      if (this.deps.supervisorBlocker(held.key) !== null) {
        this.requeue(held);
        return { ok: true };
      }
      const result = await this.try(held);
      if (!this.entries.includes(held)) return { ok: true };
      if (result.kind === 'started') {
        this.entries = this.entries.filter((entry) => entry !== held);
        this.external.delete(held.key);
        this.settle(held.key);
        this.changed();
        void this.pump(held.key);
        return { ok: true };
      }
      if (result.kind === 'busy') {
        this.external.add(held.key);
        this.requeue(held);
        return { ok: true };
      }
      held.problem = { check: result.check, message: result.message };
      this.changed();
      return { ok: false, message: result.message };
    } finally {
      this.retrying.delete(id);
    }
  }

  /** A run the supervisor held for this folder ended: the head of its line is tried. */
  kick(projectPath: string): void {
    void this.pump(resolve(projectPath));
  }

  /** Quitting: every entry goes, nothing is kept. Returns what was dropped. */
  dropAll(): readonly WorkflowQueueEntry[] {
    this.closed = true;
    const dropped = this.list();
    this.entries = [];
    this.external.clear();
    for (const handle of this.timers.values()) (this.deps.clearTimer ?? clearTimeout)(handle as never);
    this.timers.clear();
    if (dropped.length > 0) this.changed();
    return dropped;
  }

  private changed(): void {
    this.deps.emit(this.list());
  }

  /** Back in line, at the end, as if just queued. */
  private requeue(held: Held): void {
    this.entries = [...this.entries.filter((entry) => entry !== held), held];
    held.state = 'queued';
    held.problem = null;
    held.enqueuedAt = (this.deps.now ?? Date.now)();
    this.changed();
    void this.pump(held.key);
  }

  private async try(held: Held): Promise<QueueAttempt> {
    if (this.closed) return { kind: 'problem', check: 'closed', message: tx('dialog.runs.queueAttemptFailed') };
    try {
      return await this.deps.attempt(held.request, held.label);
    } catch (error) {
      this.deps.log?.(`queued run could not be tried: ${String(error)}`);
      return { kind: 'problem', check: 'start', message: tx('dialog.runs.queueAttemptFailed') };
    }
  }

  /** One drain at a time per project; a kick that arrives during one makes it go round again. */
  private async pump(key: string): Promise<void> {
    if (this.closed) return;
    if (this.pumping.has(key)) {
      this.again.add(key);
      return;
    }
    this.pumping.add(key);
    try {
      do {
        this.again.delete(key);
        await this.drain(key);
      } while (this.again.has(key));
    } finally {
      this.pumping.delete(key);
    }
  }

  private async drain(key: string): Promise<void> {
    for (;;) {
      if (this.closed) return;
      const head = this.entries.find((held) => held.key === key && held.state === 'queued');
      if (head === undefined) {
        this.settle(key);
        return;
      }
      // A supervised run (or its approval) will call `kick` when it ends: no timer, no preflight.
      if (this.deps.supervisorBlocker(key) !== null) {
        this.clearTimer(key);
        this.changed();
        return;
      }
      const result = await this.try(head);
      if (this.closed) return;
      if (!this.entries.includes(head)) continue;
      if (result.kind === 'started') {
        this.entries = this.entries.filter((held) => held !== head);
        this.external.delete(key);
        this.changed();
        continue;
      }
      if (result.kind === 'busy') {
        this.external.add(key);
        this.armTimer(key);
        this.changed();
        return;
      }
      // Another check fails now. It stays in the list until the user retries or removes it; the next one is tried.
      this.external.delete(key);
      head.state = 'not-started';
      head.problem = { check: result.check, message: result.message };
      this.changed();
    }
  }

  private armTimer(key: string): void {
    if (this.timers.has(key)) return;
    const handle = (this.deps.setTimer ?? defaultSetTimer)(() => {
      this.timers.delete(key);
      void this.pump(key);
    }, this.deps.recheckMs ?? QUEUE_RECHECK_MS);
    this.timers.set(key, handle);
  }

  private clearTimer(key: string): void {
    const handle = this.timers.get(key);
    if (handle === undefined) return;
    (this.deps.clearTimer ?? clearTimeout)(handle as never);
    this.timers.delete(key);
  }

  /** The project has nothing left to wait for: no timer, no stale external flag. */
  private settle(key: string): void {
    if (this.entries.some((held) => held.key === key && held.state === 'queued')) return;
    this.clearTimer(key);
    this.external.delete(key);
  }
}

function defaultSetTimer(callback: () => void, ms: number): unknown {
  const handle = setTimeout(callback, ms);
  handle.unref?.();
  return handle;
}

/** What `dialog.showMessageBox` is given for the quit confirmation. */
export interface QuitDialogSpec {
  readonly type: 'warning';
  readonly buttons: readonly [string, string];
  readonly defaultId: 1;
  readonly cancelId: 1;
  readonly message: string;
  readonly detail: string;
}

function nameLines(names: readonly string[], t: Translate): string[] {
  const shown = names.slice(0, QUIT_DIALOG_NAMES).map((name) => `• ${name}`);
  return names.length > QUIT_DIALOG_NAMES ? [...shown, t('dialog.runs.quit.more', { count: names.length - QUIT_DIALOG_NAMES })] : shown;
}

/**
 * The quit confirmation (spec S26): the runs that are running or waiting, and, apart, the queued ones, each by
 * its label. Confirming stops the first and drops the second; the second button keeps everything as it was.
 */
export function quitDialogSpec(live: readonly WorkflowLiveRun[], queued: readonly WorkflowQueueEntry[], t: Translate): QuitDialogSpec {
  const sections: string[] = [];
  if (live.length > 0) {
    const names = live.map((run) => {
      const name = run.label ?? run.workflow ?? t('dialog.runs.quit.unnamed');
      return run.waiting ? t('dialog.runs.quit.waiting', { label: name }) : name;
    });
    sections.push([t('dialog.runs.quit.live'), ...nameLines(names, t)].join('\n'));
  }
  if (queued.length > 0) sections.push([t('dialog.runs.quit.queued'), ...nameLines(queued.map((entry) => entry.label), t)].join('\n'));
  sections.push(t('dialog.runs.quit.note'));
  return {
    type: 'warning',
    buttons: [t('dialog.runs.quit.confirm'), t('dialog.runs.quit.cancel')],
    defaultId: 1,
    cancelId: 1,
    message: t('dialog.runs.quit.title'),
    detail: sections.join('\n\n'),
  };
}
