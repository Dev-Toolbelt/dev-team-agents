import { useCallback, useEffect, useRef, useState } from 'react';

import type { OperationResult, ProjectRecord, WorkflowOrigin, WorkflowOutputs } from '../../shared/api.js';
import { useOnActivate } from '../useOnDeactivate.js';
import { unreachable } from '../useOperation.js';

/** What the project's run history says of one run; only a run listed there can be linked to. */
export interface OutputRunFacts {
  readonly label: string | null;
  readonly origin: WorkflowOrigin;
}

/**
 * `loading` until the first read lands, `empty` for a project with no outputs, `failed` for a read
 * that did not succeed (a CLI without the `outputs` feature included), `ready` otherwise.
 */
export type RunOutputsState =
  | { readonly phase: 'loading' }
  | { readonly phase: 'empty' }
  | { readonly phase: 'failed'; readonly problem: Extract<OperationResult<never>, { ok: false }> }
  | { readonly phase: 'ready'; readonly outputs: WorkflowOutputs; readonly runs: ReadonlyMap<string, OutputRunFacts> };

const HISTORY_LIMIT = 200;

function samePath(a: string, b: string): boolean {
  return a.replace(/[\\/]+$/, '') === b.replace(/[\\/]+$/, '');
}

/**
 * The outputs of one bound project, read when its Library first opens and again when a run on it
 * ends; a run that ends while the Library is hidden is read on return. A refresh keeps what is on
 * screen until the new answer lands; `revision` counts the refreshes that followed a run's end, and
 * `stale` is true from a run's end until the read that covers it lands.
 */
export function useRunOutputs(
  project: ProjectRecord,
  active: boolean,
): {
  readonly state: RunOutputsState;
  readonly stale: boolean;
  readonly revision: number;
  readonly retry: () => void;
} {
  const [state, setState] = useState<RunOutputsState>({ phase: 'loading' });
  const [revision, setRevision] = useState(0);
  const [stale, setStale] = useState(false);
  const shown = useRef(active);
  shown.current = active;
  const missedEnd = useRef(false);
  const alive = useRef(true);
  const sequence = useRef(0);

  const read = useCallback(
    async (afterRun: boolean) => {
      const mine = ++sequence.current;
      let next: RunOutputsState;
      try {
        const outputs = await window.devteam.workflowOutputs(project.path);
        if (!outputs.ok) {
          next = { phase: 'failed', problem: outputs };
        } else if (outputs.data.count === 0) {
          next = { phase: 'empty' };
        } else {
          const runs = new Map<string, OutputRunFacts>();
          try {
            const history = await window.devteam.workflowHistory({ projectIds: [project.project_id], limit: HISTORY_LIMIT });
            if (history.ok) for (const run of history.data.runs) runs.set(run.run_id, { label: run.label, origin: run.origin });
          } catch {
            // No history: the run blocks simply carry no link.
          }
          next = { phase: 'ready', outputs: outputs.data, runs };
        }
      } catch (error) {
        next = { phase: 'failed', problem: unreachable(error) };
      }
      if (!alive.current || mine !== sequence.current) return;
      setState(next);
      if (!missedEnd.current) setStale(false);
      if (afterRun) setRevision((count) => count + 1);
    },
    [project.path, project.project_id],
  );

  useEffect(() => {
    alive.current = true;
    void read(false);
    const unsubscribe = window.devteam.onWorkflowEvent((message) => {
      if (message.event.event !== 'end' || !samePath(message.projectPath, project.path)) return;
      setStale(true);
      if (shown.current) void read(true);
      else missedEnd.current = true;
    });
    return () => {
      alive.current = false;
      unsubscribe();
    };
  }, [read, project.path]);

  useOnActivate(active, () => {
    if (!missedEnd.current) return;
    missedEnd.current = false;
    void read(true);
  });

  const retry = useCallback(() => {
    setState({ phase: 'loading' });
    missedEnd.current = false;
    void read(false);
  }, [read]);

  return { state, stale, revision, retry };
}
