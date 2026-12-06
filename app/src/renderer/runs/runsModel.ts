import type {
  WorkflowDefinition,
  WorkflowHistoryEntry,
  WorkflowHistoryQuery,
  WorkflowHistoryStatus,
  WorkflowQueueEntry,
  WorkflowSnapshot,
} from '../../shared/api.js';
import { currentStep, endKind, pendingApproval } from '../newProject/runModel.js';

/** The label limit the CLI and main enforce (ADR-0094 § 6). */
export const LABEL_MAX = 80;

export type CardState = 'waiting' | 'running' | 'queued' | 'not-started' | 'unseen';
export type EndTone = 'completed' | 'failed' | 'cancelled' | 'interrupted';

/** Everything a card shows about one run, so a card draws and never computes. */
export interface RunCardModel {
  /** Stable across renders: the folder of a live run, the queue id of a queued one, the run id of a finished one. */
  readonly key: string;
  readonly state: CardState;
  readonly label: string;
  readonly workflow: string | null;
  /** The folder of the run (live and unseen cards) or of the project it waits for (queue cards). */
  readonly path: string;
  /** A tool run with no project: the folder is the CLI's own. */
  readonly standalone: boolean;
  /** Epoch milliseconds; `null` before the first step started. */
  readonly startedAt: number | null;
  readonly endedAt: number | null;
  readonly step: { readonly current: number; readonly total: number; readonly title: string } | null;
  /** Steps done over total, 0 to 100. */
  readonly progress: number;
  readonly endTone: EndTone | null;
  readonly failedStep: { readonly index: number; readonly title: string } | null;
  readonly fileCount: number;
  /** A run waiting on an approval step (the button opens it) or on a decision a step asked. */
  readonly hasApproval: boolean;
  readonly provider: string | null;
  readonly queue: {
    readonly id: string;
    readonly position: number;
    readonly total: number;
    readonly blockerLabel: string | null;
    readonly external: boolean;
    readonly enqueuedAt: number;
    readonly problem: string | null;
    readonly projectId: string;
  } | null;
}

/** What the provider keeps about a finished run that left the folder's snapshot. */
export interface UnseenRun {
  readonly key: string;
  readonly snapshot: WorkflowSnapshot;
  readonly endedAt: number;
}

export function runKey(snapshot: WorkflowSnapshot): string {
  return snapshot.run_id ?? snapshot.projectPath;
}

export function isWaitingSnapshot(snapshot: WorkflowSnapshot): boolean {
  return snapshot.state === 'ended' && snapshot.end?.reason === 'needs-input';
}

/** How the run ended, in the card's words; `null` while it has not ended or waits. */
export function endToneOf(snapshot: WorkflowSnapshot): EndTone | null {
  const kind = endKind(snapshot);
  switch (kind) {
    case null:
    case 'needs-input':
      return null;
    case 'completed':
      return 'completed';
    case 'failed':
      return 'failed';
    case 'stopped':
      return snapshot.end?.stop_cause === 'app-quit' ? 'interrupted' : 'cancelled';
  }
}

export function titleOf(definitions: readonly WorkflowDefinition[], workflow: string | null): string | null {
  if (workflow === null) return null;
  return definitions.find((definition) => definition.name === workflow)?.title ?? workflow;
}

/** The label a snapshot is shown under: its own, else the workflow's title. `fallback` is the localized last resort. */
export function labelOf(snapshot: WorkflowSnapshot, definitions: readonly WorkflowDefinition[], fallback: string): string {
  const own = snapshot.label?.trim();
  if (own !== undefined && own !== '') return own;
  return titleOf(definitions, snapshot.workflow) ?? fallback;
}

/** `base`, or `base (2)`, `base (3)` … the first form no label in `taken` uses. Compared as typed. */
export function uniqueLabel(base: string, taken: readonly string[]): string {
  const used = new Set(taken);
  if (!used.has(base)) return base;
  for (let n = 2; ; n += 1) {
    const candidate = `${base} (${n})`;
    if (!used.has(candidate)) return candidate;
  }
}

/** Control characters out, line breaks included, and the length the CLI accepts. */
export function cleanLabel(value: string): string {
  // eslint-disable-next-line no-control-regex
  return value.replace(/[\u0000-\u001f\u007f-\u009f]+/g, ' ').slice(0, LABEL_MAX);
}

function progressOf(snapshot: WorkflowSnapshot): number {
  const total = snapshot.steps.length;
  if (total === 0) return 0;
  return Math.round((snapshot.steps.filter((step) => step.status === 'done').length / total) * 100);
}

function startedAtOf(snapshot: WorkflowSnapshot, seen: number | undefined): number | null {
  const first = snapshot.steps.map((step) => step.started_at).find((at): at is number => at !== null);
  return first !== undefined ? first * 1000 : (seen ?? null);
}

export function cardFromSnapshot(
  snapshot: WorkflowSnapshot,
  state: Exclude<CardState, 'queued' | 'not-started'>,
  label: string,
  seenAt: number | undefined,
  endedAt: number | null,
  provider: string | null,
): RunCardModel {
  const current = currentStep(snapshot);
  const failedId = snapshot.end?.failed_step ?? null;
  const failedIndex = failedId === null ? -1 : snapshot.steps.findIndex((step) => step.id === failedId);
  const failedStep = failedIndex === -1 ? null : { index: failedIndex + 1, title: snapshot.steps[failedIndex]?.title ?? failedId ?? '' };
  return {
    key: runKey(snapshot),
    state,
    label,
    workflow: snapshot.workflow,
    path: snapshot.projectPath,
    standalone: snapshot.destination === 'standalone',
    startedAt: startedAtOf(snapshot, seenAt),
    endedAt,
    step: current === null ? null : { current: current.index + 1, total: snapshot.steps.length, title: current.step.title },
    progress: progressOf(snapshot),
    endTone: endToneOf(snapshot),
    failedStep,
    fileCount: snapshot.end?.written?.length ?? 0,
    hasApproval: pendingApproval(snapshot) !== null,
    provider,
    queue: null,
  };
}

export function cardFromQueue(entry: WorkflowQueueEntry, total: number): RunCardModel {
  return {
    key: entry.id,
    state: entry.state === 'queued' ? 'queued' : 'not-started',
    label: entry.label,
    workflow: entry.workflow,
    path: entry.projectPath,
    standalone: false,
    startedAt: null,
    endedAt: null,
    step: null,
    progress: 0,
    endTone: null,
    failedStep: null,
    fileCount: 0,
    hasApproval: false,
    provider: entry.provider,
    queue: {
      id: entry.id,
      position: entry.position,
      total,
      blockerLabel: entry.blocker?.label ?? null,
      external: entry.blocker?.external ?? false,
      enqueuedAt: entry.enqueuedAt,
      problem: entry.problem?.message ?? null,
      projectId: entry.projectId,
    },
  };
}

const ORDER: Readonly<Record<CardState, number>> = { waiting: 0, 'not-started': 1, running: 2, queued: 3, unseen: 4 };

/** Waiting, not started, running, queued, finished-unseen; the oldest start first, finished runs newest first. */
export function sortCards(cards: readonly RunCardModel[]): readonly RunCardModel[] {
  return [...cards].sort((a, b) => {
    if (a.state !== b.state) return ORDER[a.state] - ORDER[b.state];
    if (a.state === 'unseen') return (b.endedAt ?? 0) - (a.endedAt ?? 0);
    if (a.state === 'queued') return (a.queue?.enqueuedAt ?? 0) - (b.queue?.enqueuedAt ?? 0);
    return (a.startedAt ?? Number.MAX_SAFE_INTEGER) - (b.startedAt ?? Number.MAX_SAFE_INTEGER);
  });
}

export interface CardInputs {
  readonly runs: Readonly<Record<string, WorkflowSnapshot>>;
  readonly queue: readonly WorkflowQueueEntry[];
  readonly unseen: readonly UnseenRun[];
  /** Keys of waiting runs the user stopped waiting for: no longer cards. */
  readonly released: ReadonlySet<string>;
  readonly definitions: readonly WorkflowDefinition[];
  readonly fallbackLabel: string;
  readonly seenAt: Readonly<Record<string, number>>;
  readonly providers: Readonly<Record<string, string>>;
}

export function buildCards(input: CardInputs): readonly RunCardModel[] {
  const cards: RunCardModel[] = [];
  const shown = new Set<string>();
  for (const snapshot of Object.values(input.runs)) {
    const key = runKey(snapshot);
    const label = labelOf(snapshot, input.definitions, input.fallbackLabel);
    const provider = input.providers[snapshot.projectPath] ?? null;
    if (snapshot.state !== 'ended') {
      cards.push(cardFromSnapshot(snapshot, 'running', label, input.seenAt[snapshot.projectPath], null, provider));
      shown.add(key);
    } else if (isWaitingSnapshot(snapshot)) {
      if (input.released.has(key)) continue;
      cards.push(cardFromSnapshot(snapshot, 'waiting', label, input.seenAt[snapshot.projectPath], null, provider));
      shown.add(key);
    }
  }
  for (const entry of input.unseen) {
    if (shown.has(entry.key)) continue;
    cards.push(cardFromSnapshot(entry.snapshot, 'unseen', labelOf(entry.snapshot, input.definitions, input.fallbackLabel), input.seenAt[entry.snapshot.projectPath], entry.endedAt, input.providers[entry.snapshot.projectPath] ?? null));
  }
  const queued = input.queue.filter((entry) => entry.state === 'queued');
  for (const entry of input.queue) {
    const total = queued.filter((other) => other.projectPath === entry.projectPath).length;
    cards.push(cardFromQueue(entry, total));
  }
  return sortCards(cards);
}

/** Labels of every run that still counts for the collision suffix (S14). */
export function takenLabels(cards: readonly RunCardModel[]): readonly string[] {
  return cards.map((card) => card.label);
}

/** The status the history shows for a CLI entry, or `null` for a run it does not list (S61 and live waiting runs). */
export type HistoryTone = 'completed' | 'failed' | 'cancelled' | 'interrupted' | 'waiting';

export function historyTone(entry: WorkflowHistoryEntry, liveWaitingRunIds: ReadonlySet<string>): HistoryTone | null {
  switch (entry.status) {
    case 'running':
      return null;
    case 'needs-input':
      return liveWaitingRunIds.has(entry.run_id) ? null : 'waiting';
    case 'completed':
    case 'failed':
    case 'cancelled':
    case 'interrupted':
      return entry.status;
  }
}

const TONE_TO_CLI: Readonly<Record<HistoryTone, WorkflowHistoryStatus>> = {
  completed: 'completed',
  failed: 'failed',
  cancelled: 'cancelled',
  interrupted: 'interrupted',
  waiting: 'needs-input',
};

export type PeriodFilter = 'any' | 'today' | 'yesterday' | 'week';
export interface HistoryFilters {
  readonly query: string;
  /** `all`, `none` (no project) or a project id. */
  readonly project: string;
  readonly period: PeriodFilter;
  /** `all`, `site` (every project workflow) or a tool name. */
  readonly tool: string;
  readonly status: 'all' | HistoryTone;
}

export const NO_FILTERS: HistoryFilters = { query: '', project: 'all', period: 'any', tool: 'all', status: 'all' };

export function filtersActive(filters: HistoryFilters): boolean {
  return filters.query.trim() !== '' || filters.project !== 'all' || filters.period !== 'any' || filters.tool !== 'all' || filters.status !== 'all';
}

function startOfDay(at: Date): number {
  return new Date(at.getFullYear(), at.getMonth(), at.getDate()).getTime() / 1000;
}

/** `since` and `until` in epoch seconds for a period, in the computer's local days. */
export function periodRange(period: PeriodFilter, now: Date): { readonly since?: number; readonly until?: number } {
  const today = startOfDay(now);
  const day = 24 * 60 * 60;
  switch (period) {
    case 'any':
      return {};
    case 'today':
      return { since: today };
    case 'yesterday':
      return { since: today - day, until: today };
    case 'week':
      return { since: today - 6 * day };
  }
}

/** The CLI query for a filter state: the whole history is searched, never only the loaded pages (S34). */
export function toHistoryQuery(filters: HistoryFilters, now: Date, pageSize: number, cursor: string | null): WorkflowHistoryQuery {
  const query = filters.query.trim().slice(0, 80);
  return {
    ...(filters.tool === 'site' ? { kind: 'project' as const } : filters.tool !== 'all' ? { workflows: [filters.tool] } : {}),
    ...(filters.project === 'none' ? { noProject: true } : filters.project !== 'all' ? { projectIds: [filters.project] } : {}),
    statuses: filters.status === 'all' ? ['completed', 'failed', 'cancelled', 'interrupted', 'needs-input'] : [TONE_TO_CLI[filters.status]],
    ...periodRange(filters.period, now),
    ...(query !== '' ? { query } : {}),
    limit: pageSize,
    ...(cursor !== null ? { cursor } : {}),
  };
}

export interface DayGroup<T> {
  readonly key: string;
  /** Noon of the day, epoch seconds: the header formats it. */
  readonly at: number;
  readonly rows: readonly T[];
}

export function dayKey(epochSeconds: number): string {
  const date = new Date(epochSeconds * 1000);
  return [date.getFullYear(), date.getMonth() + 1, date.getDate()].join('-');
}

/** Rows grouped by local day, keeping their order (newest first). */
export function groupByDay<T>(rows: readonly T[], startedAt: (row: T) => number): readonly DayGroup<T>[] {
  const groups: { key: string; at: number; rows: T[] }[] = [];
  for (const row of rows) {
    const key = dayKey(startedAt(row));
    const last = groups.at(-1);
    if (last !== undefined && last.key === key) last.rows.push(row);
    else groups.push({ key, at: startedAt(row), rows: [row] });
  }
  return groups;
}

/** `today`, `yesterday` or `date` for a day group header. */
export function dayRelation(at: number, now: Date): 'today' | 'yesterday' | 'date' {
  const key = dayKey(at);
  if (key === dayKey(now.getTime() / 1000)) return 'today';
  if (key === dayKey(now.getTime() / 1000 - 86_400)) return 'yesterday';
  return 'date';
}

/** A history row for a run of this session, for a CLI that keeps no history (contract fallback). */
export function entryFromSnapshot(snapshot: WorkflowSnapshot, definitions: readonly WorkflowDefinition[], fallbackLabel: string, provider: string | null): WorkflowHistoryEntry | null {
  if (snapshot.state !== 'ended' || snapshot.run_id === null || snapshot.workflow === null) return null;
  const kind = definitions.find((definition) => definition.name === snapshot.workflow)?.kind ?? (snapshot.destination !== undefined ? 'tool' : 'project');
  const tone = endToneOf(snapshot);
  const status: WorkflowHistoryStatus = tone === null ? 'needs-input' : tone === 'completed' ? 'completed' : tone === 'failed' ? 'failed' : tone === 'cancelled' ? 'cancelled' : 'interrupted';
  const started = snapshot.steps.map((step) => step.started_at).find((at): at is number => at !== null) ?? Date.now() / 1000;
  const finished = snapshot.steps.map((step) => step.finished_at).filter((at): at is number => at !== null).at(-1) ?? null;
  return {
    run_id: snapshot.run_id,
    workflow: snapshot.workflow,
    kind,
    destination: snapshot.destination ?? null,
    path: snapshot.projectPath,
    project_id: null,
    provider,
    label: labelOf(snapshot, definitions, fallbackLabel),
    origin: snapshot.origin ?? 'app',
    started_at: started,
    finished_at: finished,
    status,
    failed_step: snapshot.end?.failed_step ?? null,
    waiting_on: status === 'needs-input' ? (pendingApproval(snapshot) !== null ? 'approval' : 'decision') : null,
    stop_cause: snapshot.end?.stop_cause ?? null,
    written_count: snapshot.end?.written?.length ?? 0,
    resumable: status !== 'completed' && kind === 'project',
    folder_exists: true,
    workspace: snapshot.destination === 'standalone',
  };
}

/** The start time of a run, for the default card sort of runs the app did not see start. */
export function minutesWaiting(enqueuedAt: number, now: number): number {
  return Math.max(0, Math.floor((now - enqueuedAt) / 60_000));
}

function sameCard(a: RunCardModel, b: RunCardModel): boolean {
  return (
    a.state === b.state && a.label === b.label && a.workflow === b.workflow && a.path === b.path && a.standalone === b.standalone &&
    a.startedAt === b.startedAt && a.endedAt === b.endedAt && a.progress === b.progress && a.endTone === b.endTone &&
    a.fileCount === b.fileCount && a.hasApproval === b.hasApproval && a.provider === b.provider &&
    JSON.stringify(a.step) === JSON.stringify(b.step) && JSON.stringify(a.failedStep) === JSON.stringify(b.failedStep) && JSON.stringify(a.queue) === JSON.stringify(b.queue)
  );
}

/**
 * The cards rebuilt from the state, with each one that did not change kept as the same object, so a memoized card
 * is not drawn again for another run's step event.
 */
export function stabilizeCards(previous: readonly RunCardModel[], next: readonly RunCardModel[]): readonly RunCardModel[] {
  const before = new Map(previous.map((card) => [card.key, card]));
  const kept = next.map((card) => {
    const old = before.get(card.key);
    return old !== undefined && sameCard(old, card) ? old : card;
  });
  return kept.length === previous.length && kept.every((card, index) => card === previous[index]) ? previous : kept;
}
