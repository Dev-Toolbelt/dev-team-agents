/**
 * The supervisor of project-workflow runs (ADR-0073): one `devteam workflow run` child per
 * project folder, and the latest state of each run.
 *
 * **It lives in the main process on purpose**, for the reason `notifications.ts` does: a run
 * takes minutes, the user navigates away, and the renderer's screen is gone while the child is
 * not. The supervisor keeps a snapshot a screen reads when it mounts and forwards every event on
 * one channel, so the screen is a view of the run and never its owner.
 *
 * Stopping is closing the child's stdin (`StreamHandle.stop`): the CLI terminates its provider
 * child, marks the step `interrupted` and ends with `stdin-closed`. A child that dies without
 * writing `end` is given one here, so the renderer always sees a run finish.
 *
 * Imports nothing from `electron`; `index.ts` injects the native pieces, which is what lets the
 * supervisor be tested against a real fake child.
 */

import { isAbsolute, resolve } from 'node:path';

import type { StreamEnd, StreamHandle, StreamStopLine } from '../cli/stream.js';
import type { WorkflowStreamHandlers } from '../cli/workflowOperations.js';
import type {
  WorkflowEndReason,
  WorkflowEvent,
  WorkflowEventMessage,
  WorkflowSnapshot,
  WorkflowStopCause,
} from '../shared/api.js';
import { WORKFLOW_FINDING_LIMIT, reduceWorkflowEvent } from '../shared/workflowReducer.js';
import type { NativeNotice } from './notifications.js';
import { currentMainTranslator, mainTranslator } from './mainTranslator.js';
import type { Translate } from '../shared/i18n/index.js';
import { journalLine, newJournal, type LogLaunch, type RunJournal } from './runLog.js';

/** Activity lines a snapshot keeps; the oldest are dropped past it. */
export const WORKFLOW_ACTIVITY_LIMIT = 200;
/** A finished run's snapshot stays for this many folders; the oldest finished one is dropped past it. */
export const WORKFLOW_SNAPSHOT_LIMIT = 16;

export interface WorkflowSupervisorDeps {
  /** One event of one run, in order. */
  readonly emit: (message: WorkflowEventMessage) => void;
  /** A run ended in a state the user should hear about. */
  readonly notify: (notice: NativeNotice) => void;
  /** A notification was clicked: show the window. */
  readonly showWindow: () => void;
  readonly log?: (message: string) => void;
  /** How long a standalone start waits for the CLI's `run` line before the child is stopped; default 30 s. */
  readonly standaloneStartTimeoutMs?: number;
  /** A supervised run ended, whatever the reason: the folder it held, now free or waiting on an approval. The queue starts its next run from here. */
  readonly onEnded?: (projectPath: string) => void;
}

/** What the app knows of a run before the CLI's `run` line says it: its label, and that the app started it. */
export interface WorkflowStartMeta {
  readonly label?: string;
  /** Set when an existing run is resumed: the snapshot names it before the CLI's `run` line does. */
  readonly runId?: string;
  readonly workflow?: string;
  /** What the run was started with, for its downloadable log. */
  readonly launch?: LogLaunch;
}

/** A run the app supervises that still holds its project: running, or paused on an approval (ADR-0094 section 12). */
export interface WorkflowLiveRun {
  readonly projectPath: string;
  readonly label: string | null;
  readonly workflow: string | null;
  /** `true` for a run paused on an approval: its child has gone, its next step still writes the project. */
  readonly waiting: boolean;
}

/** What a standalone start came to: the run, held under the folder the CLI named, or why there is none. */
export type StandaloneStartAnswer =
  | { readonly ok: true; readonly snapshot: WorkflowSnapshot }
  /** `journal` is what main heard of a start that never named a run, for its downloadable log. */
  | { readonly ok: false; readonly message: string; readonly journal: RunJournal };

interface Run {
  /** Replaced, never changed in place: the shared reducer is pure. */
  snapshot: WorkflowSnapshot;
  /** Every line main heard, past the snapshot's cap, and how the child ended. */
  readonly journal: RunJournal;
  handle: StreamHandle | null;
  stopRequested: boolean;
  /** The line main wrote on stdin before closing it; the end carries it when the CLI did not say one. */
  stopCause: WorkflowStopCause | null;
  ended: boolean;
  seq: number;
}

/** The key a folder is held under: the same folder reached by two spellings is one run. */
export function workflowRunKey(projectPath: string): string {
  return resolve(projectPath);
}

function emptySnapshot(projectPath: string, meta?: WorkflowStartMeta): WorkflowSnapshot {
  return {
    projectPath,
    workflow: meta?.workflow ?? null,
    run_id: meta?.runId ?? null,
    ...(meta?.label !== undefined ? { label: meta.label } : {}),
    origin: 'app',
    state: 'starting',
    steps: [],
    activity: [],
    end: null,
    approval: null,
    problem: null,
  };
}

function newRun(meta?: WorkflowStartMeta, projectPath = ''): Run {
  return { snapshot: emptySnapshot(projectPath, meta), journal: newJournal(Date.now(), meta?.launch ?? null), handle: null, stopRequested: false, stopCause: null, ended: false, seq: 0 };
}

/** Whether a snapshot is a run paused on an approval: it ended `needs-input` and still shows its decision. */
function awaitsApproval(snapshot: WorkflowSnapshot): boolean {
  return snapshot.state === 'ended' && snapshot.end?.reason === 'needs-input' && snapshot.approval !== null && snapshot.approval !== undefined;
}

export function copySnapshot(snapshot: WorkflowSnapshot): WorkflowSnapshot {
  return JSON.parse(JSON.stringify(snapshot)) as WorkflowSnapshot;
}

/**
 * Apply one event and return the new snapshot with the event to forward: an `activity` line gets
 * the `seq` of its entry before it is reduced, so the renderer can tell a line it already holds.
 * Exported for the tests; the supervisor is its only caller.
 */
export function applyWorkflowEvent(
  snapshot: WorkflowSnapshot,
  event: WorkflowEvent,
  nextSeq: () => number,
): { readonly snapshot: WorkflowSnapshot; readonly forwarded: WorkflowEvent } {
  const forwarded: WorkflowEvent = event.event === 'activity' ? { ...event, seq: nextSeq() } : event;
  return {
    snapshot: reduceWorkflowEvent(snapshot, forwarded, { activity: WORKFLOW_ACTIVITY_LIMIT, findings: WORKFLOW_FINDING_LIMIT }),
    forwarded,
  };
}

function describeEnd(end: StreamEnd, t: Translate): string {
  switch (end.kind) {
    case 'spawn-failed':
      return t('dialog.workflow.startFailed', { detail: end.detail });
    case 'protocol':
      return t('dialog.workflow.streamBroke', { detail: end.detail });
    case 'exited': {
      const tail = end.stderr.trim().split('\n').pop()?.trim().slice(0, 300) ?? '';
      if (end.signal !== null) {
        return tail === ''
          ? t('dialog.workflow.endSignal', { signal: end.signal })
          : t('dialog.workflow.endSignalTail', { signal: end.signal, tail });
      }
      const code = String(end.code);
      return tail === '' ? t('dialog.workflow.endCode', { code }) : t('dialog.workflow.endCodeTail', { code, tail });
    }
  }
}

function journalActivity(journal: RunJournal, event: Extract<WorkflowEvent, { event: 'activity' }>): void {
  journalLine(journal, { at: Date.now(), level: event.level, step: event.step, message: event.message, ...(event.detail !== undefined ? { detail: event.detail } : {}) });
}

/** The child's exit code and stderr, for the log. */
export function keepExit(journal: RunJournal, end: StreamEnd): void {
  journal.exit = end.kind === 'exited' ? { code: end.code, signal: end.signal, stderr: end.stderr } : { code: null, signal: null, stderr: end.detail };
}

const NOTICE_BODY_KEY: Record<Exclude<WorkflowEndReason, 'stdin-closed'>, 'dialog.workflow.noticeCompleted' | 'dialog.workflow.noticeFailed' | 'dialog.workflow.noticeInput'> = {
  completed: 'dialog.workflow.noticeCompleted',
  failed: 'dialog.workflow.noticeFailed',
  'needs-input': 'dialog.workflow.noticeInput',
};

/** Starts the child with the supervisor's handlers; a string is the reason it was refused (no CLI, a refused argv). */
export type WorkflowLaunch = (handlers: WorkflowStreamHandlers) => Promise<StreamHandle | string>;

/**
 * Whether a `run` line is the one a standalone start of `tool` expects: destination `standalone`, the
 * tool's own name, and an absolute folder two levels under a `tool-outputs` folder, named for the tool.
 */
export function isRunFolderOf(event: Extract<WorkflowEvent, { event: 'run' }>, tool: string): boolean {
  if (event.destination !== 'standalone' || event.workflow !== tool || event.path === undefined || !isAbsolute(event.path)) return false;
  const parts = event.path.split(/[\\/]+/).filter((part) => part !== '');
  const [root, owner, run] = parts.slice(-3);
  return root === 'tool-outputs' && owner === tool && run !== undefined && run !== '..' && run !== '.';
}

export const STANDALONE_START_TIMEOUT_MS = 30_000;

export class WorkflowSupervisor {
  private readonly runs = new Map<string, Run>();
  /** Standalone runs whose `run` line has not come yet: they hold no folder, so no key. */
  private readonly unnamed = new Set<Run>();

  constructor(private readonly deps: WorkflowSupervisorDeps) {}

  /** Whether this folder has a child running right now. */
  isRunning(projectPath: string): boolean {
    const run = this.runs.get(workflowRunKey(projectPath));
    return run !== undefined && !run.ended;
  }

  /**
   * What holds this folder: a child running, or a run paused on an approval. `null` when neither. The paused run released
   * the CLI's lock but its next step writes the project, so the queue treats it as a blocker (ADR-0094 section 12).
   */
  busyWith(projectPath: string): { readonly label: string | null; readonly waiting: boolean } | null {
    const run = this.runs.get(workflowRunKey(projectPath));
    if (run === undefined) return null;
    if (!run.ended) return { label: run.snapshot.label ?? null, waiting: false };
    return awaitsApproval(run.snapshot) ? { label: run.snapshot.label ?? null, waiting: true } : null;
  }

  /** Every run that is running or paused on an approval, for the quit confirmation. */
  liveRuns(): readonly WorkflowLiveRun[] {
    const live: WorkflowLiveRun[] = [];
    for (const run of this.unnamed) live.push({ projectPath: run.snapshot.projectPath, label: run.snapshot.label ?? null, workflow: run.snapshot.workflow, waiting: false });
    for (const run of this.runs.values()) {
      if (!run.ended) live.push({ projectPath: run.snapshot.projectPath, label: run.snapshot.label ?? null, workflow: run.snapshot.workflow, waiting: false });
      else if (awaitsApproval(run.snapshot)) live.push({ projectPath: run.snapshot.projectPath, label: run.snapshot.label ?? null, workflow: run.snapshot.workflow, waiting: true });
    }
    return live;
  }

  /** Whether any folder has a child running right now. */
  anyRunning(): boolean {
    if (this.unnamed.size > 0) return true;
    for (const run of this.runs.values()) if (!run.ended) return true;
    return false;
  }

  snapshot(projectPath: string): WorkflowSnapshot | null {
    const run = this.runs.get(workflowRunKey(projectPath));
    return run === undefined ? null : copySnapshot(run.snapshot);
  }

  /** Everything main heard from this folder's latest run: more lines than the snapshot keeps, with their times. */
  journal(projectPath: string): RunJournal | null {
    return this.runs.get(workflowRunKey(projectPath))?.journal ?? null;
  }

  /**
   * Start a run for a folder. One run per folder: a second `start` while one is live is
   * refused, and a finished run's snapshot is replaced.
   */
  async start(
    projectPath: string,
    launch: WorkflowLaunch,
    meta?: WorkflowStartMeta,
  ): Promise<{ readonly ok: true; readonly snapshot: WorkflowSnapshot } | { readonly ok: false; readonly message: string }> {
    const key = workflowRunKey(projectPath);
    if (this.runs.get(key)?.ended === false) return { ok: false, message: (await mainTranslator())('dialog.workflow.runInProgress') };
    const run = newRun(meta, projectPath);
    // Registered before the child exists: a second `start` that arrives while the CLI is being
    // resolved must see this one.
    this.runs.set(key, run);
    const handlers: WorkflowStreamHandlers = {
      onEvent: (event) => this.apply(run, event),
      onInvalid: (detail) => this.ignored(run, detail),
      onEnd: (end) => this.finish(run, end),
    };
    let started: StreamHandle | string;
    try {
      started = await launch(handlers);
    } catch (error) {
      started = (await mainTranslator())('dialog.workflow.startFailed', { detail: String(error) });
    }
    if (typeof started === 'string') {
      this.runs.delete(key);
      return { ok: false, message: started };
    }
    run.handle = started;
    if (run.stopRequested) started.stop(run.stopCause ?? undefined);
    this.prune();
    return { ok: true, snapshot: copySnapshot(run.snapshot) };
  }

  /**
   * Start a standalone tool run (ADR-0092). No folder is known yet: the CLI creates it and names it
   * on its `run` line, so the answer waits for that line. The run is then held under that folder like
   * any other. A child that ends first, or stays silent past the timeout, is a refusal with its message.
   * The `run` line is judged before anything is named, held or forwarded: it must say `standalone`, name the
   * `expected` tool, and give a folder at `.../tool-outputs/<tool>/<run>`; otherwise the child is stopped.
   */
  async startStandalone(launch: WorkflowLaunch, expected: { readonly workflow: string }, meta?: WorkflowStartMeta): Promise<StandaloneStartAnswer> {
    const run = newRun(meta);
    this.unnamed.add(run);
    let settle: (answer: StandaloneStartAnswer) => void = () => undefined;
    const answered = new Promise<StandaloneStartAnswer>((resolve) => {
      settle = resolve;
    });
    let named = false;
    let timer: ReturnType<typeof setTimeout> | null = null;
    const giveUp = (message: string): void => {
      if (run.ended) return;
      if (timer !== null) clearTimeout(timer);
      this.unnamed.delete(run);
      run.ended = true;
      run.journal.endedAt = Date.now();
      journalLine(run.journal, { at: run.journal.endedAt, level: 'error', step: null, message });
      settle({ ok: false, message, journal: run.journal });
    };
    const handlers: WorkflowStreamHandlers = {
      onEvent: (event) => {
        if (named) return this.apply(run, event);
        // Nothing before the `run` line names a folder, so nothing before it is kept.
        if (event.event !== 'run') {
          if (event.event === 'activity') journalActivity(run.journal, event);
          return;
        }
        if (!isRunFolderOf(event, expected.workflow)) {
          run.handle?.stop();
          giveUp(currentMainTranslator()('dialog.workflow.runLineMismatch'));
          return;
        }
        const key = workflowRunKey(event.path as string);
        if (this.runs.get(key)?.ended === false) {
          run.handle?.stop();
          giveUp((currentMainTranslator())('dialog.workflow.runInProgress'));
          return;
        }
        named = true;
        if (timer !== null) clearTimeout(timer);
        this.unnamed.delete(run);
        run.snapshot = emptySnapshot(event.path as string, meta);
        this.runs.set(key, run);
        this.apply(run, event);
        this.prune();
        settle({ ok: true, snapshot: copySnapshot(run.snapshot) });
      },
      onInvalid: (detail) => this.ignored(run, detail),
      onEnd: (end) => {
        keepExit(run.journal, end);
        if (named) return this.finish(run, end);
        giveUp(describeEnd(end, currentMainTranslator()));
      },
    };
    let started: StreamHandle | string;
    try {
      started = await launch(handlers);
    } catch (error) {
      started = (await mainTranslator())('dialog.workflow.startFailed', { detail: String(error) });
    }
    if (typeof started === 'string') {
      if (!run.ended) giveUp(started);
      return answered;
    }
    run.handle = started;
    if (run.stopRequested || run.ended) started.stop(run.stopCause ?? undefined);
    else if (!named) {
      timer = setTimeout(() => {
        if (named || run.ended) return;
        started.stop();
        giveUp((currentMainTranslator())('dialog.workflow.startSilent'));
      }, this.deps.standaloneStartTimeoutMs ?? STANDALONE_START_TIMEOUT_MS);
    }
    return answered;
  }

  /** Close the run's stream after writing `cancel`: the user stopped it. A run paused on an approval is released instead. Returns whether there was one to stop. */
  stop(projectPath: string): boolean {
    const run = this.runs.get(workflowRunKey(projectPath));
    if (run === undefined) return false;
    if (run.ended) return this.release(run);
    this.halt(run, 'cancel');
    return true;
  }

  /**
   * The user stopped or dismissed a run paused on an approval: it no longer holds its project. The snapshot forgets its
   * decision and the queue is kicked, so the next entry starts after its full preflight. A run that is merely waiting
   * keeps the project busy; nothing here is called for it.
   */
  private release(run: Run): boolean {
    if (!awaitsApproval(run.snapshot)) return false;
    run.snapshot = { ...run.snapshot, approval: null };
    this.deps.onEnded?.(run.snapshot.projectPath);
    return true;
  }

  /** Every live run, for app quit: `app-quit` is written first, so the history tells a quit from a cancel. */
  stopAll(): void {
    for (const run of this.unnamed) this.halt(run, 'app-quit');
    for (const run of this.runs.values()) if (!run.ended) this.halt(run, 'app-quit');
  }

  private halt(run: Run, cause: StreamStopLine): void {
    // The first cause stays: a run the user cancelled is not turned into a quit by the quit that follows.
    run.stopCause ??= cause;
    run.stopRequested = true;
    run.handle?.stop(run.stopCause);
  }

  private emit(run: Run, event: WorkflowEvent): void {
    this.deps.emit({ projectPath: run.snapshot.projectPath, event });
  }

  private ignored(run: Run, detail: string): void {
    this.deps.log?.(`workflow event ignored: ${detail}`);
    // The log file's labels are fixed English, whatever the app's language.
    // eslint-disable-next-line i18n/no-untranslated-text
    journalLine(run.journal, { at: Date.now(), level: 'warn', step: null, message: `workflow event ignored: ${detail}` });
  }

  private apply(run: Run, event: WorkflowEvent): void {
    if (run.ended) return;
    if (event.event === 'activity') journalActivity(run.journal, event);
    // A CLI that predates the stop line says nothing about it; what main wrote is what the end then carries.
    const given = event.event === 'end' && event.stop_cause === undefined && run.stopCause !== null ? { ...event, stop_cause: run.stopCause } : event;
    const applied = applyWorkflowEvent(run.snapshot, given, () => ++run.seq);
    run.snapshot = applied.snapshot;
    this.emit(run, applied.forwarded);
    if (event.event === 'end') this.conclude(run);
  }

  private finish(run: Run, end: StreamEnd): void {
    // Before the early return: a run that wrote its own `end` still has an exit code and stderr to keep.
    keepExit(run.journal, end);
    if (run.ended) return;
    const failedStep = run.snapshot.steps.find((step) => step.status === 'running')?.id ?? null;
    const reason: WorkflowEndReason = run.stopRequested ? 'stdin-closed' : 'failed';
    const event: WorkflowEvent = {
      event: 'end',
      reason,
      failed_step: reason === 'failed' ? failedStep : null,
      ...(run.stopCause !== null ? { stop_cause: run.stopCause } : {}),
      ...(reason === 'failed' ? { problem: describeEnd(end, currentMainTranslator()) } : {}),
    };
    this.apply(run, event);
  }

  private conclude(run: Run): void {
    if (run.ended) return;
    run.ended = true;
    run.journal.endedAt = Date.now();
    const reason = run.snapshot.end?.reason;
    if (reason !== undefined && reason !== 'stdin-closed') {
      const t = currentMainTranslator();
      this.deps.notify({
        // The label names the run wherever it shows (spec S15); the workflow is the fallback for a run that has none.
        title: run.snapshot.label ?? run.snapshot.workflow ?? t('dialog.workflow.noticeTitle'),
        body: t(reason === 'needs-input' && awaitsApproval(run.snapshot) ? 'dialog.workflow.noticeApproval' : NOTICE_BODY_KEY[reason]),
        persistent: reason !== 'completed',
        onClick: () => this.deps.showWindow(),
      });
    }
    // Last: the queue reads the run's final snapshot (a pause on an approval keeps the project busy) from here.
    if (run.snapshot.projectPath !== '') this.deps.onEnded?.(run.snapshot.projectPath);
  }

  private prune(): void {
    const finished = [...this.runs.entries()].filter(([, run]) => run.ended);
    for (const [key] of finished.slice(0, Math.max(0, finished.length - WORKFLOW_SNAPSHOT_LIMIT))) this.runs.delete(key);
  }
}
