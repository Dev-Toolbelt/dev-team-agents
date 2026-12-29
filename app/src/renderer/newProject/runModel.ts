import type {
  WorkflowActivityEntry,
  WorkflowApproval,
  WorkflowDefinition,
  WorkflowEvent,
  WorkflowRunRecord,
  WorkflowSnapshot,
  WorkflowStepState,
  WorkflowStepStatus,
} from '../../shared/api.js';
import { WORKFLOW_FINDING_LIMIT, reduceWorkflowEvent } from '../../shared/workflowReducer.js';

/** The activity lines a screen keeps; the main process keeps fewer, so this is only a guard. */
export const ACTIVITY_KEEP = 1000;

export type EndKind = 'completed' | 'failed' | 'needs-input' | 'stopped';

/** One event applied to the snapshot a screen draws; the rules are the shared reducer's. */
export function applyEvent(snapshot: WorkflowSnapshot, event: WorkflowEvent): WorkflowSnapshot {
  return reduceWorkflowEvent(snapshot, event, { activity: ACTIVITY_KEEP, findings: WORKFLOW_FINDING_LIMIT });
}

/** Whether the run is still going: started but not ended. */
export function isLive(snapshot: WorkflowSnapshot): boolean {
  return snapshot.state !== 'ended';
}

export function endKind(snapshot: WorkflowSnapshot): EndKind | null {
  if (snapshot.state !== 'ended') return null;
  switch (snapshot.end?.reason) {
    case 'completed':
      return 'completed';
    case 'needs-input':
      return 'needs-input';
    case 'stdin-closed':
      return 'stopped';
    case 'failed':
    case undefined:
      return 'failed';
  }
}

/**
 * The decision the run is waiting for, or `null`: only a run that ended asking for input, at the
 * step the decision belongs to, is waiting for one.
 */
export function pendingApproval(snapshot: WorkflowSnapshot): WorkflowApproval | null {
  const { approval, end } = snapshot;
  if (approval === undefined || approval === null || snapshot.state !== 'ended' || end?.reason !== 'needs-input') return null;
  const step = snapshot.steps.find((entry) => entry.id === approval.step);
  return step !== undefined && step.status === 'needs-input' && approval.choices.length > 0 ? approval : null;
}

/** The step to say is current: the running one, else the first not done, else the last. */
export function currentStep(snapshot: WorkflowSnapshot): { readonly step: WorkflowStepState; readonly index: number } | null {
  const { steps } = snapshot;
  if (steps.length === 0) return null;
  let at = steps.findIndex((step) => step.status === 'running');
  if (at === -1) at = steps.findIndex((step) => step.status !== 'done');
  if (at === -1) at = steps.length - 1;
  const step = steps[at];
  return step === undefined ? null : { step, index: at };
}

/** Seconds a step has taken: live while it runs, fixed once finished, `null` before it started. */
export function stepSeconds(step: WorkflowStepState, nowSeconds: number): number | null {
  if (step.started_at === null) return null;
  if (step.finished_at !== null) return Math.max(0, step.finished_at - step.started_at);
  return step.status === 'running' ? Math.max(0, nowSeconds - step.started_at) : null;
}

/**
 * The run's working time: the sum of the steps' times. A step that ran more than once counts its
 * last attempt, the one its record keeps. Steps `skip` names (the approvals) are left out, so the
 * wait for the person's decision is never counted. `null` while no step has both times.
 */
export function runSeconds(steps: readonly WorkflowStepState[], skip: (stepId: string) => boolean = () => false): number | null {
  let total: number | null = null;
  for (const step of steps) {
    if (step.started_at === null || step.finished_at === null || skip(step.id)) continue;
    total = (total ?? 0) + Math.max(0, step.finished_at - step.started_at);
  }
  return total;
}

/** The snapshot of a stored run: what a folder shows when nothing runs in this session. */
export function snapshotFromRecord(projectPath: string, record: WorkflowRunRecord, definition: WorkflowDefinition | undefined): WorkflowSnapshot {
  const known = new Map(record.steps.map((step) => [step.id, step]));
  const ids = [...(definition?.steps.map((step) => step.id) ?? []), ...record.steps.map((step) => step.id).filter((id) => definition?.steps.every((step) => step.id !== id) ?? true)];
  const steps: WorkflowStepState[] = ids.map((id) => {
    const defined = definition?.steps.find((step) => step.id === id);
    const stored = known.get(id);
    // A stored `running` belongs to a process that is gone.
    const status: WorkflowStepStatus = stored === undefined ? 'pending' : stored.status === 'running' ? 'interrupted' : stored.status;
    return {
      id,
      title: defined?.title ?? id,
      approx_minutes: defined?.approx_minutes ?? null,
      status,
      started_at: stored?.started_at ?? null,
      finished_at: stored?.finished_at ?? null,
      message: stored?.message ?? null,
      ...(stored?.repair !== undefined ? { repair: stored.repair } : {}),
      substeps: [],
      findings: [],
    };
  });
  const failed = steps.find((step) => step.status === 'failed');
  const needsInput = steps.find((step) => step.status === 'needs-input');
  const allDone = steps.length > 0 && steps.every((step) => step.status === 'done');
  const waiting = record.steps.find((step) => step.status === 'needs-input' && step.choices !== undefined && step.choices.length > 0);
  const end = allDone
    ? { reason: 'completed' as const, failed_step: null }
    : failed !== undefined
      ? { reason: 'failed' as const, failed_step: failed.id }
      : needsInput !== undefined
        ? { reason: 'needs-input' as const, failed_step: needsInput.id }
        : { reason: 'stdin-closed' as const, failed_step: null };
  const base: WorkflowSnapshot = {
    projectPath,
    workflow: record.workflow,
    run_id: record.run_id,
    state: 'ended',
    steps,
    activity: [],
    end,
    approval: waiting?.choices !== undefined ? { step: waiting.id, choices: waiting.choices, ...(waiting.preview !== undefined ? { preview: waiting.preview } : {}) } : null,
    problem: null,
  };
  // What each step reported while it ran, kept by the record: replayed through the live reducer so
  // a reopened run reads like the one that was watched. A step the definition dropped is skipped.
  const replayed = record.steps.flatMap((step) => step.events);
  return replayed.reduce((snapshot, event) => applyEvent(snapshot, event), base);
}

/** The messages about the run as a whole, which belong to no step. */
export function runMessages(entries: readonly WorkflowActivityEntry[]): readonly WorkflowActivityEntry[] {
  return entries.filter((entry) => entry.step === null);
}

/**
 * A refused shell call. Unattended runs expect these and the session carries on without the call, so
 * the log leaves them out; the run record and the CLI's events keep them. Other refusals stay shown.
 */
export function isHiddenActivity(entry: Pick<WorkflowActivityEntry, 'level' | 'message'>): boolean {
  return entry.level === 'warn' && entry.message.startsWith('Refused: Shell:');
}

/**
 * The activity lines of each step, without the hidden ones. An array whose lines did not change is the one `previous` held,
 * so a step that got no new line keeps its identity and a memoized view of it does not re-render.
 */
export function groupActivity(
  entries: readonly WorkflowActivityEntry[],
  previous: ReadonlyMap<string, readonly WorkflowActivityEntry[]>,
): ReadonlyMap<string, readonly WorkflowActivityEntry[]> {
  const fresh = new Map<string, WorkflowActivityEntry[]>();
  for (const entry of entries) {
    if (entry.step === null || isHiddenActivity(entry)) continue;
    const list = fresh.get(entry.step);
    if (list === undefined) fresh.set(entry.step, [entry]);
    else list.push(entry);
  }
  const next = new Map<string, readonly WorkflowActivityEntry[]>();
  for (const [step, list] of fresh) {
    const old = previous.get(step);
    const same = old !== undefined && old.length === list.length && old[0]?.seq === list[0]?.seq && old.at(-1)?.seq === list.at(-1)?.seq;
    next.set(step, same ? old : list);
  }
  return next;
}
