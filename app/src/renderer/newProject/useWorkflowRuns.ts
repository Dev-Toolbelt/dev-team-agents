import { useCallback, useEffect, useRef, useState } from 'react';

import type { WorkflowEventMessage, WorkflowSnapshot } from '../../shared/api.js';
import { applyEvent } from './runModel.js';

/**
 * The runs this window knows about, by folder: those started or opened here. One subscription
 * for the whole Projects screen, so a run keeps updating while its screen is closed and the
 * banner can say what it is doing. Events for a folder nobody adopted are ignored.
 */
export function useWorkflowRuns(): {
  readonly runs: Readonly<Record<string, WorkflowSnapshot>>;
  /** Start following a run from a snapshot, then take the main process's current one. */
  readonly adopt: (snapshot: WorkflowSnapshot) => Promise<void>;
} {
  const [runs, setRuns] = useState<Readonly<Record<string, WorkflowSnapshot>>>({});

  // Events are queued and applied in one state update per animation frame: a burst of activity
  // lines is one render of the Projects screen, not one per line.
  const queue = useRef<WorkflowEventMessage[]>([]);
  const frame = useRef<{ cancel: () => void } | null>(null);

  useEffect(() => {
    const flush = () => {
      frame.current = null;
      const batch = queue.current;
      queue.current = [];
      if (batch.length === 0) return;
      setRuns((previous) => {
        let next = previous;
        for (const { projectPath, event } of batch) {
          const current = next[projectPath];
          if (current !== undefined) next = { ...next, [projectPath]: applyEvent(current, event) };
        }
        return next;
      });
    };
    const unsubscribe = window.devteam.onWorkflowEvent((message) => {
      queue.current.push(message);
      if (frame.current !== null) return;
      if (typeof requestAnimationFrame === 'function') {
        const id = requestAnimationFrame(flush);
        frame.current = { cancel: () => cancelAnimationFrame(id) };
      } else {
        const id = setTimeout(flush, 16);
        frame.current = { cancel: () => clearTimeout(id) };
      }
    });
    return () => {
      unsubscribe();
      frame.current?.cancel();
      frame.current = null;
      queue.current = [];
    };
  }, []);

  const adopt = useCallback(async (snapshot: WorkflowSnapshot) => {
    const path = snapshot.projectPath;
    setRuns((previous) => ({ ...previous, [path]: snapshot }));
    // Events sent between the main process taking `snapshot` and this window following the run
    // were ignored above; its current snapshot already holds them.
    const fresh = await window.devteam.workflowSnapshot(path).catch(() => null);
    if (fresh === null) return;
    // Whatever is still queued for this folder was sent before the main process took `fresh`, so
    // `fresh` already holds it. Applying it again would repeat a finding, which has no `seq` to
    // tell a repeat by.
    queue.current = queue.current.filter((message) => message.projectPath !== path);
    setRuns((previous) => ({ ...previous, [path]: fresh }));
  }, []);

  return { runs, adopt };
}
