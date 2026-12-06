import type { OperationResult, WorkflowDefinition, WorkflowSnapshot } from '../../shared/api.js';
import { unreachable } from '../useOperation.js';
import { snapshotFromRecord } from './runModel.js';

export type FoundRun =
  | { readonly found: 'none'; readonly path: string }
  | { readonly found: 'error'; readonly result: Extract<OperationResult<never>, { ok: false }> }
  /** `live`: the snapshot is this session's own run, not a replay of a stored record. */
  | { readonly found: 'run'; readonly snapshot: WorkflowSnapshot; readonly live: boolean };

/**
 * The run a project folder holds, for "Resume a workflow…": a run of this session comes first (it
 * is the live one); otherwise the stored record of the last run, replayed into a snapshot.
 */
export async function runAt(path: string, definitions: readonly WorkflowDefinition[]): Promise<FoundRun> {
  const session = await window.devteam.workflowSnapshot(path).catch(() => null);
  if (session !== null) return { found: 'run', snapshot: session, live: true };
  const status = await window.devteam.workflowStatus(path).catch(unreachable);
  if (!status.ok) return { found: 'error', result: status };
  const record = status.data.run;
  if (record === null) return { found: 'none', path };
  return { found: 'run', snapshot: snapshotFromRecord(path, record, definitions.find((definition) => definition.name === record.workflow)), live: false };
}
