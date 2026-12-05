import type { WorkflowDefinition, WorkflowSnapshot } from '../../shared/api.js';

/**
 * The trailing argument the artifact calls take for a standalone tool run (ADR-0092): its workflow
 * name, so the CLI reads that tool's record. A project run passes nothing, as it always did.
 */
export function workflowTail(workflow: string | undefined): readonly [] | readonly [string] {
  return workflow === undefined ? [] : [workflow];
}

/** The tool a snapshot belongs to: its name when `tools` lists it, else `undefined` (a project workflow). */
export function toolOf(snapshot: WorkflowSnapshot, tools: readonly WorkflowDefinition[]): string | undefined {
  return snapshot.workflow !== null && tools.some((tool) => tool.name === snapshot.workflow) ? snapshot.workflow : undefined;
}
