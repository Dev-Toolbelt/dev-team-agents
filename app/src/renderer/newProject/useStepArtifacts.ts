import { useCallback, useEffect, useRef, useState } from 'react';

import { workflowTail } from './toolWorkflow.js';
import type { WorkflowArtifact, WorkflowStepState } from '../../shared/api.js';

/** `failed` is a call that did not answer, and stays apart from `done` with no documents. */
export type ArtifactsState =
  | { readonly phase: 'loading' }
  | { readonly phase: 'done'; readonly artifacts: readonly WorkflowArtifact[] }
  | { readonly phase: 'failed'; readonly message: string };

/**
 * The documents of every finished step, fetched once per finish (a step that runs again and
 * finishes again is fetched again). `retry` asks again for one step whose call failed.
 */
export function useStepArtifacts(
  projectPath: string,
  steps: readonly WorkflowStepState[],
  workflow?: string,
  runId?: string,
): { readonly byStep: Readonly<Record<string, ArtifactsState>>; readonly retry: (stepId: string) => void } {
  const [byStep, setByStep] = useState<Readonly<Record<string, ArtifactsState>>>({});
  const requested = useRef(new Map<string, string>());
  const latestSteps = useRef(steps);
  latestSteps.current = steps;

  const load = useCallback(
    (stepId: string, stamp: string) => {
      requested.current.set(stepId, stamp);
      setByStep((previous) => ({ ...previous, [stepId]: { phase: 'loading' } }));
      void window.devteam
        .workflowArtifact(projectPath, stepId, ...workflowTail(workflow, runId))
        .then((result): ArtifactsState => (result.ok ? { phase: 'done', artifacts: result.data.artifacts } : { phase: 'failed', message: result.message }))
        .catch((error: unknown): ArtifactsState => ({ phase: 'failed', message: String(error) }))
        .then((next) => {
          if (requested.current.get(stepId) === stamp) setByStep((previous) => ({ ...previous, [stepId]: next }));
        });
    },
    [projectPath, workflow, runId],
  );

  useEffect(() => {
    requested.current = new Map();
    setByStep({});
  }, [projectPath, workflow, runId]);

  useEffect(() => {
    // A step that left the list (it turned out to make no documents) takes what was fetched for it along.
    const listed = new Set(steps.map((step) => step.id));
    const gone = [...requested.current.keys()].filter((id) => !listed.has(id));
    if (gone.length > 0) {
      for (const id of gone) requested.current.delete(id);
      setByStep((previous) => Object.fromEntries(Object.entries(previous).filter(([id]) => listed.has(id))));
    }
    for (const step of steps) {
      if (step.status !== 'done') {
        if (requested.current.delete(step.id)) setByStep((previous) => Object.fromEntries(Object.entries(previous).filter(([id]) => id !== step.id)));
        continue;
      }
      const stamp = String(step.finished_at);
      if (requested.current.get(step.id) !== stamp) load(step.id, stamp);
    }
  }, [steps, load]);

  const retry = useCallback(
    (stepId: string) => {
      const step = latestSteps.current.find((entry) => entry.id === stepId);
      if (step !== undefined && step.status === 'done') load(stepId, String(step.finished_at));
    },
    [load],
  );

  return { byStep, retry };
}
