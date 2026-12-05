import { useCallback, useEffect, useRef, useState } from 'react';

import type { OperationResult, WorkflowPreflight, WorkflowPreflightRequest } from '../../shared/api.js';
import { unreachable } from '../useOperation.js';
import { requestSignature } from './intakeModel.js';

/** What answers a preflight request: the project workflow's by default, a tool's for the Tools screens. */
export type Asker = (request: WorkflowPreflightRequest) => Promise<OperationResult<WorkflowPreflight>>;

const askWorkflow: Asker = (request) => window.devteam.workflowPreflight(request);

/** How long the request must hold still before preflight runs. */
export const PREFLIGHT_DEBOUNCE_MS = 400;

export interface PreflightState {
  /** The preflight answer for the request on screen, or null while there is none for it. */
  readonly result: OperationResult<WorkflowPreflight> | null;
  /**
   * The last answer that landed and the request it was for, kept while a newer check runs. A
   * section whose own fields did not change since then can go on showing its part of it, so
   * typing in one field does not blank every other section.
   */
  readonly last: { readonly request: WorkflowPreflightRequest; readonly result: OperationResult<WorkflowPreflight> } | null;
  /** A check is waiting to run or running for the request on screen. */
  readonly checking: boolean;
  /** Whether Start may be enabled: the answer is for the request on screen and says ready. */
  readonly ready: boolean;
  /** Run the checks now, without the wait. */
  readonly recheck: () => void;
}

/**
 * Preflight for the request on screen: debounced, re-run when the request changes, and never two
 * at once — a change while one runs is picked up when it returns. `null` (an incomplete draft)
 * runs nothing and clears the answer.
 */
export function usePreflight(request: WorkflowPreflightRequest | null, ask: Asker = askWorkflow): PreflightState {
  const signature = requestSignature(request);
  const latest = useRef(request);
  latest.current = request;
  const asker = useRef(ask);
  asker.current = ask;
  const inFlight = useRef(false);
  const again = useRef(false);
  const alive = useRef(true);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  // Which run may still land: every new request, change of request and `recheck` moves it on, so
  // an answer that was asked for earlier is dropped instead of shown as current.
  const generation = useRef(0);
  const [answer, setAnswer] = useState<{ readonly signature: string; readonly result: OperationResult<WorkflowPreflight> } | null>(null);
  const [last, setLast] = useState<PreflightState['last']>(null);

  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
      if (timer.current !== null) clearTimeout(timer.current);
    };
  }, []);

  const run = useCallback(async () => {
    if (inFlight.current) {
      again.current = true;
      return;
    }
    inFlight.current = true;
    try {
      do {
        again.current = false;
        const asked = latest.current;
        if (asked === null) return;
        const askedSignature = requestSignature(asked);
        const mine = ++generation.current;
        const result = await asker.current(asked).catch(unreachable);
        if (!alive.current) return;
        if (mine === generation.current) {
          setAnswer({ signature: askedSignature, result });
          setLast({ request: asked, result });
        }
      } while (again.current);
    } finally {
      inFlight.current = false;
    }
  }, []);

  useEffect(() => {
    // A request that comes back to an earlier value must not inherit that value's old answer.
    generation.current += 1;
    setAnswer(null);
    if (timer.current !== null) clearTimeout(timer.current);
    if (request === null) {
      setLast(null);
      return;
    }
    timer.current = setTimeout(() => void run(), PREFLIGHT_DEBOUNCE_MS);
    return () => {
      if (timer.current !== null) clearTimeout(timer.current);
    };
  }, [signature]);

  const recheck = useCallback(() => {
    if (timer.current !== null) clearTimeout(timer.current);
    generation.current += 1;
    setAnswer(null);
    void run();
  }, [run]);

  const current = request !== null && answer !== null && answer.signature === signature ? answer.result : null;
  return {
    result: current,
    last,
    checking: request !== null && current === null,
    ready: current !== null && current.ok && current.data.ready,
    recheck,
  };
}
