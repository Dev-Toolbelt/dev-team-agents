import { useEffect, useState } from 'react';

import type { TaskGraphResult } from '../shared/api.js';

/**
 * The live graph of one project, read while `active` (ADR-0063): subscribe first, then ask for
 * the latest result; a push that lands before the first answer is newer than it. The last
 * result stays on screen while inactive, and nothing is polled then. Null while loading.
 */
export function useTaskGraph(projectId: string, active: boolean): TaskGraphResult | null {
  const [result, setResult] = useState<TaskGraphResult | null>(null);
  useEffect(() => {
    if (!active) return;
    let live = true;
    let pushed = false;
    const unsubscribe = window.devteam.onTaskGraph(projectId, (next) => {
      if (!live) return;
      pushed = true;
      setResult(next);
    });
    window.devteam.taskGraph(projectId).then(
      (initial) => {
        if (live && !pushed) setResult(initial);
      },
      (error: unknown) => {
        if (live && !pushed) setResult({ ok: false, reason: 'error', detail: error instanceof Error ? error.message : String(error) });
      },
    );
    return () => {
      live = false;
      unsubscribe();
    };
  }, [projectId, active]);
  return result;
}
