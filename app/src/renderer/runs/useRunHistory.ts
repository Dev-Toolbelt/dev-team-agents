import { useCallback, useEffect, useMemo, useRef, useState } from 'react';

import type { WorkflowHistory, WorkflowHistoryEntry } from '../../shared/api.js';
import { useT } from '../i18n/LanguageProvider.js';
import { unreachable } from '../useOperation.js';
import { useRuns } from './RunsProvider.js';
import { NO_FILTERS, entryFromSnapshot, filtersActive, historyTone, toHistoryQuery, type HistoryFilters, type HistoryTone } from './runsModel.js';

/** Runs per page: the CLI's default. */
export const HISTORY_PAGE = 50;

export interface HistoryRow {
  readonly entry: WorkflowHistoryEntry;
  readonly tone: HistoryTone;
}

/** A project to filter the history by, `all` for none; a new `nonce` asks again. */
export interface ProjectFilterRequest {
  readonly project: string;
  readonly nonce: number;
}

type Phase = 'loading' | 'ready' | 'error';

/**
 * The Histórico: search and filters go to the CLI, so they cover the whole history and not only the pages loaded (S34).
 * A CLI that keeps no history lists this session's ended runs instead (contract fallback, S59).
 */
export function useRunHistory(active: boolean, projectRequest: ProjectFilterRequest | null = null) {
  const t = useT();
  const runs = useRuns();
  // A visit from a project tab starts on its project. Clearing the filters shows every project.
  const requested = (): HistoryFilters => (projectRequest === null ? NO_FILTERS : { ...NO_FILTERS, project: projectRequest.project });
  const [filters, setFilters] = useState<HistoryFilters>(requested);
  // Adjusted during render, so the old filter is never read for the new visit.
  const [seenRequest, setSeenRequest] = useState(projectRequest?.nonce);
  if (projectRequest !== null && projectRequest.nonce !== seenRequest) {
    setSeenRequest(projectRequest.nonce);
    setFilters(requested());
  }
  const [phase, setPhase] = useState<Phase>('loading');
  const [message, setMessage] = useState('');
  const [entries, setEntries] = useState<readonly WorkflowHistoryEntry[]>([]);
  const [total, setTotal] = useState(0);
  const [cursor, setCursor] = useState<string | null>(null);
  const [facets, setFacets] = useState<WorkflowHistory['facets']>({ projects: [], standalone: false });
  const [loadingMore, setLoadingMore] = useState(false);
  const [nonce, setNonce] = useState(0);
  const generation = useRef(0);
  const known = runs.workflows !== null && runs.workflows.ok;
  const oldCli = known && !runs.features.includes('history');
  const fallbackLabel = t('runs.unnamed');

  // A run that ended since the list was read makes it stale.
  const endedCount = Object.values(runs.runs).filter((snapshot) => snapshot.state === 'ended').length;
  const filterKey = JSON.stringify(filters);

  const waitingIds = useMemo(
    () =>
      new Set(
        Object.values(runs.runs)
          .filter((snapshot) => snapshot.state === 'ended' && snapshot.end?.reason === 'needs-input' && snapshot.run_id !== null)
          .filter((snapshot) => runs.cards.some((card) => card.state === 'waiting' && card.path === snapshot.projectPath))
          .map((snapshot) => snapshot.run_id as string),
      ),
    [runs.runs, runs.cards],
  );

  useEffect(() => {
    if (!active || !known) return;
    if (oldCli) {
      setPhase('ready');
      return;
    }
    const mine = ++generation.current;
    setPhase((previous) => (previous === 'ready' ? previous : 'loading'));
    void window.devteam
      .workflowHistory(toHistoryQuery(filters, new Date(), HISTORY_PAGE, null))
      .catch(unreachable)
      .then((result) => {
        if (mine !== generation.current) return;
        if (!result.ok) {
          setPhase('error');
          setMessage(result.message);
          return;
        }
        setEntries(result.data.runs);
        setTotal(result.data.total);
        setCursor(result.data.next_cursor);
        setFacets(result.data.facets);
        setPhase('ready');
      });
  }, [active, known, oldCli, filterKey, endedCount, nonce]);

  const loadMore = useCallback(() => {
    if (cursor === null || loadingMore) return;
    const mine = generation.current;
    setLoadingMore(true);
    void window.devteam
      .workflowHistory(toHistoryQuery(filters, new Date(), HISTORY_PAGE, cursor))
      .catch(unreachable)
      .then((result) => {
        if (mine !== generation.current) return;
        if (!result.ok) {
          setMessage(result.message);
          setPhase('error');
          return;
        }
        setEntries((previous) => [...previous, ...result.data.runs.filter((entry) => previous.every((kept) => kept.run_id !== entry.run_id))]);
        setCursor(result.data.next_cursor);
        setTotal(result.data.total);
      })
      .finally(() => setLoadingMore(false));
  }, [cursor, filters, loadingMore]);

  const sessionEntries = useMemo(
    () =>
      oldCli
        ? Object.values(runs.runs)
            .map((snapshot) => entryFromSnapshot(snapshot, runs.definitions, fallbackLabel, null))
            .filter((entry): entry is WorkflowHistoryEntry => entry !== null)
            .sort((a, b) => b.started_at - a.started_at)
        : [],
    [oldCli, runs.runs, runs.definitions, fallbackLabel],
  );

  const source = oldCli ? sessionEntries : entries;
  const rows = useMemo<readonly HistoryRow[]>(
    () =>
      source.flatMap((entry) => {
        const tone = historyTone(entry, waitingIds);
        return tone === null ? [] : [{ entry, tone }];
      }),
    [source, waitingIds],
  );

  return {
    filters,
    setFilters,
    clear: () => setFilters(NO_FILTERS),
    // An older CLI shows no filters and applies none.
    filtersActive: !oldCli && filtersActive(filters),
    phase: known ? phase : 'loading',
    message,
    rows,
    total: oldCli ? rows.length : total,
    facets,
    hasMore: !oldCli && cursor !== null,
    loadingMore,
    loadMore,
    oldCli,
    reload: () => setNonce((n) => n + 1),
  };
}
