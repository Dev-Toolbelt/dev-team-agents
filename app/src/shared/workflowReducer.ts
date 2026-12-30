/**
 * The one reducer of a workflow run's event stream (ADR-0073). The main process keeps the
 * snapshot a window reads on mount, and the renderer keeps the one it draws; both apply the same
 * events, so both call this. Two copies had already drifted apart: one capped findings and the
 * other did not, and only one cleared the end of an earlier run.
 *
 * Pure: the snapshot given is never changed.
 */

import type { RepairKind, WorkflowActivityEntry,WorkflowEvent, WorkflowSnapshot, WorkflowStepState } from './api.js';

/** Findings kept per step; the oldest are dropped past it. */
export const WORKFLOW_FINDING_LIMIT = 100;

/**
 * Messages about the run as a whole (no step) kept apart from the step lines: they are few and said early,
 * and a long step would otherwise push them out of the log.
 */
export const WORKFLOW_RUN_MESSAGE_LIMIT = 20;

/** `entries` with `added` last, without the oldest of its kind (run message or step line) past that kind's cap. */
function appended(entries: readonly WorkflowActivityEntry[], added: WorkflowActivityEntry, stepLimit: number): readonly WorkflowActivityEntry[] {
  const all = [...entries, added];
  const sameKind = (entry: WorkflowActivityEntry): boolean => (entry.step === null) === (added.step === null);
  let excess = all.filter(sameKind).length - (added.step === null ? WORKFLOW_RUN_MESSAGE_LIMIT : stepLimit);
  return excess <= 0 ? all : all.filter((entry) => !sameKind(entry) || excess-- <= 0);
}

/** How many entries each side keeps; `activity` counts the step lines. */
export interface WorkflowReduceLimits {
  readonly activity: number;
  readonly findings: number;
}

const BLANK_STEP = { started_at: null, finished_at: null, message: null, substeps: [], findings: [] } as const;

function withStep(snapshot: WorkflowSnapshot, id: string, change: (step: WorkflowStepState) => WorkflowStepState): WorkflowSnapshot {
  const at = snapshot.steps.findIndex((step) => step.id === id);
  if (at === -1) {
    // A step the `run` line never listed is added rather than losing its event.
    const created = change({ id, title: id, approx_minutes: null, status: 'pending', ...BLANK_STEP });
    return { ...snapshot, steps: [...snapshot.steps, created] };
  }
  return { ...snapshot, steps: snapshot.steps.map((step, index) => (index === at ? change(step) : step)) };
}

/**
 * One event applied to a snapshot. An `activity` event whose `seq` the snapshot already holds
 * (or is older than) changes nothing: the snapshot a screen reads on mount and the events that
 * follow overlap, and a line must not appear twice.
 */
export function reduceWorkflowEvent(snapshot: WorkflowSnapshot, event: WorkflowEvent, limits: WorkflowReduceLimits): WorkflowSnapshot {
  switch (event.event) {
    case 'run':
      return {
        ...snapshot,
        workflow: event.workflow,
        run_id: event.run_id,
        ...(event.destination !== undefined ? { destination: event.destination } : {}),
        ...(event.label !== undefined ? { label: event.label } : {}),
        ...(event.origin !== undefined ? { origin: event.origin } : {}),
        state: 'running',
        end: null,
        approval: null,
        problem: null,
        steps: event.steps.map((step) => ({ ...step, ...BLANK_STEP })),
      };
    case 'step':
      return withStep(snapshot, event.step, (step) => {
        const next: Omit<WorkflowStepState, 'repair'> & { repair?: RepairKind } = {
          ...step,
          status: event.status,
          started_at: event.started_at,
          finished_at: event.finished_at,
          message: event.message,
        };
        // Only the latest line says whether its failure can be repaired.
        if (event.repair !== undefined) next.repair = event.repair;
        else delete next.repair;
        return next;
      });
    case 'substep':
      return withStep(snapshot, event.step, (step) => {
        const next = { id: event.id, title: event.title, status: event.status, message: event.message };
        const at = step.substeps.findIndex((entry) => entry.id === event.id);
        return { ...step, substeps: at === -1 ? [...step.substeps, next] : step.substeps.map((entry, index) => (index === at ? next : entry)) };
      });
    case 'finding':
      return withStep(snapshot, event.step, (step) => ({ ...step, findings: [...step.findings, event.finding].slice(-limits.findings) }));
    case 'approval':
      return { ...snapshot, approval: { step: event.step, choices: event.choices, ...(event.preview !== undefined ? { preview: event.preview } : {}) } };
    case 'activity': {
      const last = snapshot.activity.at(-1)?.seq ?? 0;
      if (event.seq !== undefined && event.seq <= last) return snapshot;
      const entry = {
        seq: event.seq ?? last + 1,
        step: event.step,
        message: event.message,
        level: event.level,
        ...(event.detail !== undefined ? { detail: event.detail } : {}),
      };
      return { ...snapshot, activity: appended(snapshot.activity, entry, limits.activity) };
    }
    case 'end':
      return {
        ...snapshot,
        state: 'ended',
        end: {
          reason: event.reason,
          failed_step: event.failed_step,
          ...(event.written !== undefined ? { written: [...event.written] } : {}),
          ...(event.stop_cause !== undefined ? { stop_cause: event.stop_cause } : {}),
          ...(event.repair !== undefined ? { repair: event.repair } : {}),
        },
        problem: event.problem ?? snapshot.problem,
      };
  }
}
