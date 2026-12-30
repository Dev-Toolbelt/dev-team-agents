import { useCallback, useLayoutEffect, useRef, useState, type RefObject } from 'react';

import type { WorkflowHistoryEntry, WorkflowSnapshot } from '../../shared/api.js';
import { endKind } from '../newProject/runModel.js';
import type { FlowView } from '../newProject/flowView.js';
import type { RunStatus } from './runTones.js';
import { endToneOf } from './runsModel.js';
import type { ShellPlace } from './RunsProvider.js';

/** A run's detail: a live one by folder, a past one by its reference. */
export interface RunDetailTarget {
  readonly path: string;
  readonly workflow: string | null;
  readonly runId: string | null;
  /** The history row the detail was opened from, when there was one: it knows the folder, the project and whether the run is resumable. */
  readonly entry: WorkflowHistoryEntry | null;
  /** Where the user came from, so Minimize can return there. */
  readonly from: ShellPlace;
}

/** What the tab of a run shows about it. */
export interface RunSummary {
  readonly label: string | null;
  readonly workflow: string | null;
  readonly status: RunStatus | null;
}

export interface RunPage extends RunSummary {
  readonly kind: 'run';
  readonly target: RunDetailTarget;
}

export interface IntakePage {
  readonly kind: 'intake';
  readonly view: FlowView;
  /** Where the intake was opened from: a queued run goes back there. */
  readonly returnPlace: ShellPlace;
  /** New when Run again fills an open intake, which then starts over from the view. */
  readonly revision: number;
}

/** What the tab of an intake or a run holds, by tab id. It lives in memory only. */
export type TaskPage = RunPage | IntakePage;

/** The shell's tabs, as far as intakes and runs need them. */
export interface TaskTabs {
  /** `false` when the tab limit refused it, which the user is told. */
  readonly open: (tabId: string, section: 'projects' | 'runs') => boolean;
  readonly setSection: (tabId: string, section: 'projects' | 'runs') => void;
  readonly close: (tabId: string) => void;
}

/** A screen rendered without a tab strip: its owner draws the pages by the place on show. */
export const NO_TABS: TaskTabs = { open: () => true, setSection: () => undefined, close: () => undefined };

export function runStatusOf(snapshot: WorkflowSnapshot): RunStatus {
  const kind = endKind(snapshot);
  if (kind === null) return 'running';
  if (kind === 'needs-input') return 'waiting';
  return endToneOf(snapshot) ?? 'failed';
}

/** Whether a tab already holds this run: by run id when both are known, else by folder. */
export function sameRun(target: RunDetailTarget, path: string, runId: string | null): boolean {
  return target.runId !== null && runId !== null ? target.runId === runId : target.path === path;
}

export function useTaskPages(tabs: RefObject<TaskTabs>) {
  const [pages, setPages] = useState<Readonly<Record<string, TaskPage>>>({});
  // Read where several changes happen in one event, before React has rendered the first.
  const pagesRef = useRef(pages);
  useLayoutEffect(() => {
    pagesRef.current = pages;
  }, [pages]);

  const write = useCallback((next: Readonly<Record<string, TaskPage>>) => {
    pagesRef.current = next;
    setPages(next);
  }, []);
  const put = useCallback((tabId: string, page: TaskPage) => write({ ...pagesRef.current, [tabId]: page }), [write]);
  const remove = useCallback(
    (tabId: string) => {
      if (!Object.hasOwn(pagesRef.current, tabId)) return;
      const next = { ...pagesRef.current };
      delete next[tabId];
      write(next);
    },
    [write],
  );
  /** A new tab holding the page; `null` when the tab limit refused it. */
  const add = useCallback(
    (page: TaskPage): string | null => {
      const tabId = `task-${crypto.randomUUID()}`;
      if (!tabs.current.open(tabId, page.kind === 'run' ? 'runs' : 'projects')) return null;
      put(tabId, page);
      return tabId;
    },
    [put, tabs],
  );

  return { pages, pagesRef, put, remove, add };
}
