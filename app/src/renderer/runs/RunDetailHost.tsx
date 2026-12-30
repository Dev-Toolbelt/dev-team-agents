import { useEffect, useMemo, type ReactNode } from 'react';
import { Loader2 } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { useT } from '../i18n/LanguageProvider.js';
import { RunScreen } from '../newProject/RunScreen.js';
import { snapshotFromRecord } from '../newProject/runModel.js';
import { PageLayout } from '../PageLayout.js';
import { Problem } from '../Problem.js';
import { useRunNames, useRuns } from './RunsProvider.js';
import { useRunRecord } from './useRunRecord.js';
import { runStatusOf, type RunDetailTarget } from './useTaskPages.js';

/**
 * The run's detail, in the run's own tab: a run of this session is drawn from its live snapshot, any other from
 * its kept record, read-only (S42). A record that cannot be read says so and offers to try again; it is never a blank page.
 */
export function RunDetailHost({ tabId, target }: { tabId: string; target: RunDetailTarget }) {
  const t = useT();
  const runs = useRuns();
  const names = useRunNames();
  const session = runs.runs[target.path];
  const sameRun = session !== undefined && (target.runId === null || session.run_id === null || session.run_id === target.runId);
  const live = sameRun ? session : undefined;
  const definition = runs.definitions.find((candidate) => candidate.name === (live?.workflow ?? target.workflow ?? target.entry?.workflow));
  const standalone = live?.destination === 'standalone' || target.entry?.destination === 'standalone';
  const tool = definition?.kind === 'tool' ? definition.name : standalone ? (live?.workflow ?? target.workflow ?? undefined) : undefined;
  const runId = live === undefined ? target.runId : null;
  const { state, retry } = useRunRecord(
    live?.projectPath ?? target.path,
    tool,
    runId,
    true,
    live === undefined ? 'past' : [live.state, live.run_id ?? ''].join('|'),
  );
  const record = state.phase === 'done' ? state.record : null;
  // A run folder with no project is gone when its history row says so, or when its record cannot be read from it.
  const folderGone = standalone && ((target.entry !== null && (!target.entry.folder_exists || !target.entry.workspace)) || state.phase === 'failed');
  const replay = useMemo(
    () => {
      if (live !== undefined || record === null) return null;
      const read = snapshotFromRecord(target.path, { ...record }, definition);
      // A run that failed before any step (the folder could not be prepared) leaves no failed step in its record,
      // which alone reads as stopped: the history row knows it failed.
      return target.entry?.status === 'failed' && read.end?.reason === 'stdin-closed'
        ? { ...read, end: { reason: 'failed' as const, failed_step: null } }
        : read;
    },
    [live, record, target.path, target.entry, definition],
  );
  const snapshot = live ?? (replay === null ? null : { ...replay, ...(standalone ? { destination: 'standalone' as const } : {}), ...(record?.label != null ? { label: record.label } : {}) });
  const described = snapshot === null ? null : {
    label: target.entry?.label ?? snapshot.label ?? definition?.title ?? snapshot.workflow ?? '',
    workflow: snapshot.workflow,
    status: runStatusOf(snapshot),
  };
  const { describeRun } = runs;
  useEffect(() => {
    if (described !== null) describeRun(tabId, described, snapshot?.run_id ?? null);
  }, [describeRun, tabId, described?.label, described?.workflow, described?.status, snapshot?.run_id]);
  // The states with no run to draw yet are headed by the run's label, when the tab knows it.
  const held = runs.pages[tabId];
  const page = (children: ReactNode) => (
    <PageLayout trail={[{ label: (held?.kind === 'run' ? held.label : null) ?? t('runs.screen.heading') }]} className="gap-3">
      <div className="space-y-3">{children}</div>
    </PageLayout>
  );

  if (snapshot === null) {
    if (live === undefined && state.phase === 'loading') {
      return page(
        <p role="status" className="flex items-center gap-2 text-sm text-muted-foreground">
          <Loader2 className="size-4 motion-safe:animate-spin" aria-hidden="true" />
          {t('runs.detail.pastLoading')}
        </p>,
      );
    }
    return page(
      <>
        {state.phase === 'failed' ? (
          <>
            <Problem problem={{ ok: false, kind: 'unavailable', message: state.message, exitCode: null, command: '(ipc)', durationMs: 0 }} />
            {standalone ? <p className="text-sm text-muted-foreground">{t('runs.table.folderGone')}</p> : null}
          </>
        ) : (
          <>
            <p className="text-sm font-medium">{t('runs.detail.pastProblemTitle')}</p>
            <p className="text-sm text-muted-foreground">{t('runs.detail.pastProblemBody')}</p>
          </>
        )}
        <Button type="button" variant="outline" size="sm" onClick={retry}>
          {t('runs.detail.tryAgain')}
        </Button>
      </>,
    );
  }

  const projectId = standalone ? null : (target.entry?.project_id ?? (names.directory.find((entry) => entry.path === snapshot.projectPath)?.id || null));
  const ref = { path: snapshot.projectPath, workflow: snapshot.workflow ?? target.workflow ?? definition?.name ?? '', runId: snapshot.run_id ?? target.runId ?? '' };
  return (
    <RunScreen
      snapshot={snapshot}
      definition={definition}
      projectName={names.nameOf(snapshot.projectPath, projectId ?? undefined)}
      projectId={projectId}
      past={live === undefined ? { runId: target.runId ?? snapshot.run_id ?? '', entry: target.entry } : null}
      record={record}
      folderGone={folderGone}
      provider={runs.cards.find((card) => card.path === snapshot.projectPath)?.provider ?? null}
      onMinimize={live !== undefined && live.state !== 'ended' || live?.end?.reason === 'needs-input' ? () => runs.minimize(tabId) : undefined}
      onResumed={(next) => runs.adoptRun(next)}
      onRunAgain={ref.runId === '' ? undefined : () => void runs.runAgain(ref)}
      onResume={() => void runs.resumeRun(snapshot.projectPath, snapshot.workflow ?? undefined, ref.runId === '' ? undefined : ref.runId)}
      onOpenProject={(id) => runs.openProject(id)}
      onOpenLibrary={(id) => runs.openLibrary(id, ref.runId === '' ? null : ref.runId)}
    />
  );
}
