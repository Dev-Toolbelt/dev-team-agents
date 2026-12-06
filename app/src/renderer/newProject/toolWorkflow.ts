import { createContext, useContext } from 'react';

import type { WorkflowDefinition, WorkflowSnapshot } from '../../shared/api.js';

/**
 * The trailing arguments the artifact calls take: a standalone tool's workflow name (ADR-0092), so the CLI reads
 * that tool's record, and the run id of a past run (ADR-0094), so it reads that run's kept record. A live project
 * run passes nothing, as it always did.
 */
export function workflowTail(workflow: string | undefined, runId?: string): readonly [] | readonly [string] | readonly [string | undefined, string] {
  if (runId !== undefined) return [workflow, runId];
  return workflow === undefined ? [] : [workflow];
}

/** The past run a step's documents belong to, for the cards below `RunScreen`; `undefined` for a live run. */
export const RunRefContext = createContext<string | undefined>(undefined);

export function useRunRef(): string | undefined {
  return useContext(RunRefContext);
}

/** The tool a snapshot belongs to: its name when `tools` lists it, else `undefined` (a project workflow). */
export function toolOf(snapshot: WorkflowSnapshot, tools: readonly WorkflowDefinition[]): string | undefined {
  return snapshot.workflow !== null && tools.some((tool) => tool.name === snapshot.workflow) ? snapshot.workflow : undefined;
}
