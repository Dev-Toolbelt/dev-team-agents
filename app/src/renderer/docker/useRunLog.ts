import { useCallback, useEffect, useMemo, useRef, useState } from 'react';

import type { RunSummary } from './format.js';

/** The newest lines the panel keeps; older ones are counted in `trimmed`. */
export const RUN_LOG_KEEP = 500;
/** Lines that arrive within this window are added in one render of the panel. */
export const FLUSH_MS = 100;

/** What the screen needs to know about a run: it changes on begin, first output, finish and close, never per line. */
export interface RunFrame {
  readonly operationId: string;
  readonly kind: 'up' | 'down';
  /** The stack's name, or `null` before the CLI has named it (the first Up of a checkout). */
  readonly project: string | null;
  /** Lines the CLI or the main process counted without sending. */
  readonly dropped: number;
  readonly hasOutput: boolean;
  readonly finished: boolean;
  readonly summary: RunSummary | null;
}

export interface RunLines {
  readonly lines: readonly string[];
  /** Lines this panel dropped from the top to stay within `RUN_LOG_KEEP`. */
  readonly trimmed: number;
}

/** The lines live outside React state, so a flush re-renders the panel that subscribes and not the whole screen. */
export interface RunLineStore {
  readonly subscribe: (listener: () => void) => () => void;
  readonly get: () => RunLines;
}

const EMPTY: RunLines = { lines: [], trimmed: 0 };

function appended(current: RunLines, batch: readonly string[]): RunLines {
  if (batch.length === 0) return current;
  const all = [...current.lines, ...batch];
  const over = Math.max(0, all.length - RUN_LOG_KEEP);
  return { lines: over > 0 ? all.slice(over) : all, trimmed: current.trimmed + over };
}

function newOperationId(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') return crypto.randomUUID();
  const hex = (count: number) => Array.from({ length: count }, () => Math.floor(Math.random() * 16).toString(16)).join('');
  return `${hex(8)}-${hex(4)}-4${hex(3)}-a${hex(3)}-${hex(12)}`;
}

/**
 * The output of the Up or Down in flight, and of the last one until it is closed (ADR-0081). Lines are pushed by the main process
 * on `onDockerOutput`; only those of this project and of the operation `begin` named are kept, so a late line of an earlier run
 * never lands under a later one. Lines are plain strings and are only ever rendered as text.
 */
export function useRunLog(projectId: string) {
  const [frame, setFrame] = useState<RunFrame | null>(null);
  const active = useRef<string | null>(null);
  const waiting = useRef<string[]>([]);
  const timer = useRef<number | undefined>(undefined);
  const snapshot = useRef<RunLines>(EMPTY);
  const listeners = useRef(new Set<() => void>());

  const store = useMemo<RunLineStore>(
    () => ({
      subscribe: (listener) => {
        listeners.current.add(listener);
        return () => void listeners.current.delete(listener);
      },
      get: () => snapshot.current,
    }),
    [],
  );

  const publish = useCallback((next: RunLines) => {
    snapshot.current = next;
    for (const listener of [...listeners.current]) listener();
  }, []);

  /** Moves the waiting lines into the store; returns whether there were any. */
  const drain = useCallback((): boolean => {
    window.clearTimeout(timer.current);
    timer.current = undefined;
    const batch = waiting.current;
    waiting.current = [];
    if (batch.length === 0) return false;
    publish(appended(snapshot.current, batch));
    return true;
  }, [publish]);

  useEffect(() => {
    const unsubscribe = window.devteam.onDockerOutput((message) => {
      if (message.projectId !== projectId || message.operationId !== active.current || typeof message.line !== 'string') return;
      waiting.current.push(message.line);
      if (timer.current !== undefined) return;
      timer.current = window.setTimeout(() => {
        if (drain()) setFrame((previous) => (previous !== null && !previous.hasOutput ? { ...previous, hasOutput: true } : previous));
      }, FLUSH_MS);
    });
    return () => {
      unsubscribe();
      window.clearTimeout(timer.current);
      timer.current = undefined;
    };
  }, [projectId, drain]);

  // Another project's screen reuses this component: its panel is not this project's.
  useEffect(() => {
    active.current = null;
    waiting.current = [];
    publish(EMPTY);
    setFrame(null);
  }, [projectId, publish]);

  /** Starts a panel and returns the id the Up or Down must carry. */
  const begin = useCallback(
    (kind: 'up' | 'down', project: string | null): string => {
      const operationId = newOperationId();
      window.clearTimeout(timer.current);
      timer.current = undefined;
      waiting.current = [];
      active.current = operationId;
      publish(EMPTY);
      setFrame({ operationId, kind, project, dropped: 0, hasOutput: false, finished: false, summary: null });
      return operationId;
    },
    [publish],
  );

  /** Ends the run: a dismissed dialog (`summary: null`) that printed nothing leaves no panel. */
  const finish = useCallback(
    (operationId: string, summary: RunSummary | null, dropped: number, project: string | null) => {
      if (active.current !== operationId) return;
      drain();
      active.current = null;
      const printed = snapshot.current.lines.length > 0;
      setFrame((previous) => {
        if (previous === null || previous.operationId !== operationId) return previous;
        if (summary === null && !printed) return null;
        return { ...previous, finished: true, summary, dropped, hasOutput: printed, project: project ?? previous.project };
      });
    },
    [drain],
  );

  const close = useCallback(() => {
    window.clearTimeout(timer.current);
    timer.current = undefined;
    waiting.current = [];
    active.current = null;
    publish(EMPTY);
    setFrame(null);
  }, [publish]);

  return { frame, store, begin, finish, close };
}
