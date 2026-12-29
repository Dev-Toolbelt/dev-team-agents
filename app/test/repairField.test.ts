/** The additive `repair` field of a failed outcome: read from every place the CLI puts it, and only its known value. */

import { describe, expect, it } from 'vitest';

import { parseClarifyEvent, parseWorkflowEvent, parseWorkflowStatus } from '../src/cli/workflowOperations.js';
import { clarifyOutcome } from '../src/main/workflowIpc.js';
import { snapshotFromRecord } from '../src/renderer/newProject/runModel.js';
import { reduceWorkflowEvent } from '../src/shared/workflowReducer.js';
import type { WorkflowEvent, WorkflowSnapshot } from '../src/shared/api.js';

const step = (repair?: unknown) => ({ event: 'step', step: 'logo-kit', status: 'failed', started_at: 1, finished_at: 2, message: 'no', ...(repair !== undefined ? { repair } : {}) });
const end = (repair?: unknown) => ({ event: 'end', reason: 'failed', failed_step: 'logo-kit', ...(repair !== undefined ? { repair } : {}) });
const clarifyEnd = (repair?: unknown) => ({ event: 'clarify-end', status: 'failed', round: 0, message: 'no', ...(repair !== undefined ? { repair } : {}) });

describe('repair', () => {
  it('is read from the step, end and clarify-end lines', () => {
    for (const parsed of [parseWorkflowEvent(step('store-access')), parseWorkflowEvent(end('store-access')), parseClarifyEvent(clarifyEnd('store-access'))]) {
      expect(parsed).toMatchObject({ repair: 'store-access' });
    }
  });

  it('is ignored when it is any other value', () => {
    for (const value of ['reinstall', true, 1, null]) {
      for (const parsed of [parseWorkflowEvent(step(value)), parseWorkflowEvent(end(value)), parseClarifyEvent(clarifyEnd(value))]) {
        expect(parsed).not.toHaveProperty('repair');
      }
    }
  });

  it('reaches the check outcome from its end line', () => {
    const ended = parseClarifyEvent(clarifyEnd('store-access'));
    expect(clarifyOutcome(ended as never, false, false, { kind: 'exited' }, null)).toMatchObject({ status: 'failed', repair: 'store-access' });
    expect(clarifyOutcome(null, false, false, { kind: 'exited' }, 'refused')).not.toHaveProperty('repair');
  });

  it('reaches the snapshot from the live events, and a later step event without it clears it', () => {
    const empty: WorkflowSnapshot = { projectPath: '/p', workflow: 'logo-kit', run_id: 'r', state: 'running', steps: [], activity: [], end: null, problem: null };
    const limits = { activity: 10, findings: 10 };
    const apply = (snapshot: WorkflowSnapshot, raw: Record<string, unknown>) => reduceWorkflowEvent(snapshot, parseWorkflowEvent(raw) as WorkflowEvent, limits);
    const failed = apply(apply(empty, step('store-access')), end('store-access'));
    expect(failed.steps[0]).toMatchObject({ repair: 'store-access' });
    expect(failed.end).toMatchObject({ repair: 'store-access' });
    expect(apply(failed, step()).steps[0]).not.toHaveProperty('repair');
  });

  it('is kept by the stored record, on the step', () => {
    const run = (stepExtra: object) => {
      const status = parseWorkflowStatus({ run: { workflow: 'logo-kit', run_id: 'r', steps: [{ id: 'logo-kit', status: 'failed', ...stepExtra }] } });
      if (typeof status === 'string' || status.run === null) throw new Error('the record did not parse');
      return snapshotFromRecord('/p', status.run, undefined);
    };
    expect(run({ repair: 'store-access' }).steps[0]).toMatchObject({ repair: 'store-access' });
    expect(run({ repair: 'other' }).steps[0]).not.toHaveProperty('repair');
  });
});
