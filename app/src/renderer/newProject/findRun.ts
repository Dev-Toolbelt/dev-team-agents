import type { OperationResult, WorkflowDefinition, WorkflowSnapshot } from '../../shared/api.js';
import { unreachable } from '../useOperation.js';
import { snapshotFromRecord } from './runModel.js';

export type FoundRun =
  | { readonly found: 'cancelled' }
  | { readonly found: 'none'; readonly path: string }
  | { readonly found: 'error'; readonly result: Extract<OperationResult<never>, { ok: false }> }
  | { readonly found: 'run'; readonly snapshot: WorkflowSnapshot };

/**
 * "Resume a workflow…": the folder the person picks, and the run that folder holds. A run of
 * this session comes first (it is the live one); otherwise the stored record of the last run.
 */
export async function findRun(definitions: readonly WorkflowDefinition[]): Promise<FoundRun> {
  let choice;
  try {
    choice = await window.devteam.chooseWorkflowFolder();
  } catch (error) {
    return { found: 'error', result: unreachable(error) };
  }
  if (!choice.chosen) return { found: 'cancelled' };
  const { path } = choice;
  const session = await window.devteam.workflowSnapshot(path).catch(() => null);
  if (session !== null) return { found: 'run', snapshot: session };
  const status = await window.devteam.workflowStatus(path).catch(unreachable);
  if (!status.ok) return { found: 'error', result: status };
  const record = status.data.run;
  if (record === null) return { found: 'none', path };
  return { found: 'run', snapshot: snapshotFromRecord(path, record, definitions.find((definition) => definition.name === record.workflow)) };
}
