/**
 * The one subscription to the task board (ADR-0018) that every board surface under it shares:
 * the first read, the pushes, a manual refresh, the failure of either, and the board settings.
 * Several boards, of one project or of many, read the same snapshot (ADR-0124).
 */
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';

import { BOARD_SETTING_BOUNDS, type BoardFeed, type BoardSettings } from '../shared/api.js';

const EMPTY_FEED: BoardFeed = { status: 'starting', detail: null, projects: [] };
const DEFAULT_SETTINGS: BoardSettings = {
  staleAfterMinutes: BOARD_SETTING_BOUNDS.staleAfterMinutes.fallback,
  doneRetentionHours: BOARD_SETTING_BOUNDS.doneRetentionHours.fallback,
  directTodoTtlHours: BOARD_SETTING_BOUNDS.directTodoTtlHours.fallback,
};

/** What went wrong, kept as a key and the CLI's detail so the sentence follows the language. */
export interface BoardProblem {
  readonly key: 'board.problem.load' | 'board.problem.refresh';
  readonly detail: string;
}

export interface BoardFeedState {
  readonly feed: BoardFeed;
  readonly settings: BoardSettings;
  readonly refreshing: boolean;
  /** The first read failed and no push has arrived since: there is nothing to draw. */
  readonly loadFailed: boolean;
  readonly problem: BoardProblem | null;
  readonly refresh: () => Promise<void>;
  /** Drops the notice of a failure, for a surface that is left. */
  readonly dismissProblem: () => void;
  readonly setSettings: (settings: BoardSettings) => void;
}

const BoardFeedContext = createContext<BoardFeedState | null>(null);

export function errorText(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}

export function BoardFeedProvider({ children }: { children: ReactNode }) {
  const [feed, setFeed] = useState<BoardFeed>(EMPTY_FEED);
  const [settings, setSettings] = useState<BoardSettings>(DEFAULT_SETTINGS);
  const [refreshing, setRefreshing] = useState(false);
  const [loadFailed, setLoadFailed] = useState(false);
  const [problem, setProblem] = useState<BoardProblem | null>(null);
  const loadFailedRef = useRef(false);

  useEffect(() => {
    let live = true;
    // Subscribe first: a push that lands before the initial read answers is newer than it.
    let pushed = false;
    const unsubscribe = window.devteam.onTaskBoard((next) => {
      pushed = true;
      if (loadFailedRef.current) {
        // A push that recovers from a failed first load also retires that load's alert.
        loadFailedRef.current = false;
        setProblem(null);
      }
      setLoadFailed(false);
      setFeed(next);
    });
    window.devteam.taskBoard().then(
      (initial) => {
        if (live && !pushed) setFeed(initial);
      },
      (error: unknown) => {
        // A push that already delivered a feed is newer than this failure; keep showing it.
        if (!live || pushed) return;
        loadFailedRef.current = true;
        setLoadFailed(true);
        setProblem({ key: 'board.problem.load', detail: errorText(error) });
      },
    );
    window.devteam.boardSettings().then(
      (each) => {
        if (live) setSettings(each);
      },
      () => undefined, // the board falls back to the default thresholds
    );
    return () => {
      live = false;
      unsubscribe();
    };
  }, []);

  const refresh = useCallback(async () => {
    setRefreshing(true);
    setProblem(null);
    try {
      const next = await window.devteam.refreshTaskBoard();
      setFeed(next);
      if (next.refreshError !== undefined) setProblem({ key: 'board.problem.refresh', detail: next.refreshError });
      loadFailedRef.current = false;
      setLoadFailed(false);
    } catch (error) {
      setProblem({ key: 'board.problem.refresh', detail: errorText(error) });
    } finally {
      setRefreshing(false);
    }
  }, []);
  const dismissProblem = useCallback(() => setProblem(null), []);

  const value = useMemo(
    () => ({ feed, settings, refreshing, loadFailed, problem, refresh, dismissProblem, setSettings }),
    [feed, settings, refreshing, loadFailed, problem, refresh, dismissProblem],
  );
  return <BoardFeedContext.Provider value={value}>{children}</BoardFeedContext.Provider>;
}

/** Whether a provider is already above, so a screen mounted on its own can supply one. */
export function useHasBoardFeed(): boolean {
  return useContext(BoardFeedContext) !== null;
}

export function useBoardFeed(): BoardFeedState {
  const state = useContext(BoardFeedContext);
  if (state === null) throw new Error('useBoardFeed needs a BoardFeedProvider above it');
  return state;
}
