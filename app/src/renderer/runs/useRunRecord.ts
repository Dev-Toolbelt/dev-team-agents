import { useCallback, useEffect, useState } from 'react';

import type { WorkflowRunRecord } from '../../shared/api.js';
import { unreachable } from '../useOperation.js';

export type RecordState =
  | { readonly phase: 'loading' }
  | { readonly phase: 'done'; readonly record: WorkflowRunRecord | null }
  | { readonly phase: 'failed'; readonly message: string };

/**
 * The stored record of a run (`status`, or `status --run` for a past one): what a past run is replayed from, and where
 * a live run's input names and AI tool come from once it ended. `refresh` is a value that changes when the record may have.
 */
export function useRunRecord(path: string, tool: string | undefined, runId: string | null, enabled: boolean, refresh: string): { state: RecordState; retry: () => void } {
  const [state, setState] = useState<RecordState>({ phase: 'loading' });
  const [nonce, setNonce] = useState(0);
  useEffect(() => {
    if (!enabled) return;
    let live = true;
    setState((previous) => (previous.phase === 'done' ? previous : { phase: 'loading' }));
    void window.devteam
      .workflowStatus(path, ...(runId !== null ? [tool, runId] : tool !== undefined ? [tool] : []))
      .catch(unreachable)
      .then((result) => {
        if (!live) return;
        setState(result.ok ? { phase: 'done', record: result.data.run } : { phase: 'failed', message: result.message });
      });
    return () => {
      live = false;
    };
  }, [path, tool, runId, enabled, refresh, nonce]);
  const retry = useCallback(() => setNonce((n) => n + 1), []);
  return { state, retry };
}
