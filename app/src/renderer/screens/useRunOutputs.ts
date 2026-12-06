import { useCallback, useEffect, useRef, useState } from 'react';

import type { ProjectRecord, WorkflowOrigin, WorkflowOutputs } from '../../shared/api.js';

/** What the project's run history says of one run; only a run listed there can be linked to. */
export interface OutputRunFacts {
  readonly label: string | null;
  readonly origin: WorkflowOrigin;
}

/**
 * `loading` until the first read lands, `none` for a project with no outputs, a failed read or a CLI
 * without the `outputs` feature (the tab is hidden, never an error), `ready` otherwise.
 */
export type RunOutputsState =
  | { readonly phase: 'loading' }
  | { readonly phase: 'none' }
  | { readonly phase: 'ready'; readonly outputs: WorkflowOutputs; readonly runs: ReadonlyMap<string, OutputRunFacts> };

const HISTORY_LIMIT = 200;

function samePath(a: string, b: string): boolean {
  return a.replace(/[\\/]+$/, '') === b.replace(/[\\/]+$/, '');
}

/**
 * The outputs of one bound project, read when its screen opens and again when a run on it ends, so
 * the Library tab appears the moment the first file exists. A refresh keeps what is on screen until
 * the new answer lands; `revision` counts the refreshes that followed a run's end.
 */
export function useRunOutputs(project: ProjectRecord): { readonly state: RunOutputsState; readonly revision: number } {
  const [state, setState] = useState<RunOutputsState>({ phase: 'loading' });
  const [revision, setRevision] = useState(0);
  const alive = useRef(true);
  const sequence = useRef(0);

  const read = useCallback(
    async (afterRun: boolean) => {
      const mine = ++sequence.current;
      let next: RunOutputsState = { phase: 'none' };
      try {
        const outputs = await window.devteam.workflowOutputs(project.path);
        if (outputs.ok && outputs.data.count > 0) {
          const runs = new Map<string, OutputRunFacts>();
          try {
            const history = await window.devteam.workflowHistory({ projectIds: [project.project_id], limit: HISTORY_LIMIT });
            if (history.ok) for (const run of history.data.runs) runs.set(run.run_id, { label: run.label, origin: run.origin });
          } catch {
            // No history: the run blocks simply carry no link.
          }
          next = { phase: 'ready', outputs: outputs.data, runs };
        }
      } catch {
        next = { phase: 'none' };
      }
      if (!alive.current || mine !== sequence.current) return;
      setState(next);
      if (afterRun) setRevision((count) => count + 1);
    },
    [project.path, project.project_id],
  );

  useEffect(() => {
    alive.current = true;
    void read(false);
    const unsubscribe = window.devteam.onWorkflowEvent((message) => {
      if (message.event.event === 'end' && samePath(message.projectPath, project.path)) void read(true);
    });
    return () => {
      alive.current = false;
      unsubscribe();
    };
  }, [read, project.path]);

  return { state, revision };
}
