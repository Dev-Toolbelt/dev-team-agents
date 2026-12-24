/**
 * The workspace tabs across restarts (ADR-0124): read once on start, written back a moment after
 * the last change. It is view state, so a failed read or write never stops the navigation.
 */
import { useCallback, useEffect, useRef, useState } from 'react';

import { DEFAULT_NAVIGATION_STATE, type NavigationState } from '../../shared/navigationState.js';

export const SAVE_DELAY_MS = 500;

async function readNavigation(): Promise<NavigationState> {
  try {
    return await window.devteam.navigationState();
  } catch {
    return DEFAULT_NAVIGATION_STATE;
  }
}

async function writeNavigation(state: NavigationState): Promise<void> {
  try {
    // A refused write (`ok: false`) is as silent as a rejected one: the tabs live on in memory.
    await window.devteam.saveNavigationState(state);
  } catch {
    // The next change tries again.
  }
}

/** `initialState`, else what was saved; `null` until the read answers. */
export function useRestoredNavigation(initialState: NavigationState | undefined): NavigationState | null {
  const [restored, setRestored] = useState<NavigationState | null>(initialState ?? null);
  const wanted = initialState === undefined;

  useEffect(() => {
    if (!wanted) return undefined;
    let live = true;
    void readNavigation().then((state) => {
      if (live) setRestored(state);
    });
    return () => {
      live = false;
    };
  }, [wanted]);

  return restored;
}

/** Takes each changed state and writes the last one, also when the page or the caller goes away. */
export function useSaveNavigation(): (state: NavigationState) => void {
  const pending = useRef<NavigationState | null>(null);
  const timer = useRef<number | undefined>(undefined);

  const flush = useCallback(() => {
    window.clearTimeout(timer.current);
    const state = pending.current;
    if (state === null) return;
    pending.current = null;
    void writeNavigation(state);
  }, []);

  useEffect(() => {
    window.addEventListener('pagehide', flush);
    return () => {
      window.removeEventListener('pagehide', flush);
      flush();
    };
  }, [flush]);

  return useCallback(
    (state: NavigationState) => {
      pending.current = state;
      window.clearTimeout(timer.current);
      timer.current = window.setTimeout(flush, SAVE_DELAY_MS);
    },
    [flush],
  );
}
