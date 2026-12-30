/**
 * What the tab of an intake or a run shows (ADR-0124): the page the run center holds for that tab.
 * Each tab draws its own, so two intakes or two runs never share what was typed in them.
 */
import { Suspense, useCallback } from 'react';

import { ErrorBoundary, lazyScreen } from '../ErrorBoundary.js';
import { useT } from '../i18n/LanguageProvider.js';
import { LoadingScreen } from '../Problem.js';
import { RunDetailHost } from '../runs/RunDetailHost.js';
import { useRuns } from '../runs/RunsProvider.js';
import type { IntakePage } from '../runs/useTaskPages.js';
import type { IntakeHold } from '../tools/ToolIntakeScreen.js';
import { EnsureProjectsDirectory, useProjectsDirectory } from './ProjectsDirectory.js';

// Split into its own chunk: the intakes load only when one is opened.
const NewProjectFlow = lazyScreen(() => import('../newProject/NewProjectFlow.js').then((module) => module.NewProjectFlow));

interface TaskPageProps {
  readonly tabId: string;
  /** What closing the tab would lose or interrupt. */
  readonly onHeldChange?: ((tabId: string, hold: IntakeHold) => void) | undefined;
  readonly onOpenIntegrations?: (() => void) | undefined;
}

export function TaskPage({ tabId, onHeldChange, onOpenIntegrations }: TaskPageProps) {
  const t = useT();
  const page = useRuns().pages[tabId];
  if (page === undefined) return null;
  if (page.kind === 'run') {
    return (
      <ErrorBoundary label={t('runs.tab.label')}>
        <RunDetailHost tabId={tabId} target={page.target} />
      </ErrorBoundary>
    );
  }
  return (
    // Its own boundary: a flow chunk that fails to load must not unmount the rest of the app.
    <ErrorBoundary label={t('projects.page.flowBoundary')}>
      <EnsureProjectsDirectory>
        <Intake key={page.revision} tabId={tabId} page={page} onHeldChange={onHeldChange} onOpenIntegrations={onOpenIntegrations} />
      </EnsureProjectsDirectory>
    </ErrorBoundary>
  );
}

function Intake({ tabId, page, onHeldChange, onOpenIntegrations }: TaskPageProps & { readonly page: IntakePage }) {
  const runs = useRuns();
  const directory = useProjectsDirectory();
  const { holdIntake, startFromIntake, queuedFromIntake } = runs;

  const held = useCallback(
    (hold: IntakeHold) => {
      holdIntake(tabId, hold.dirty || hold.busy !== null);
      onHeldChange?.(tabId, hold);
    },
    [holdIntake, onHeldChange, tabId],
  );

  return (
    <Suspense fallback={<LoadingScreen what="the new-project flow" />}>
      <NewProjectFlow
        view={page.view}
        list={runs.workflows}
        tools={runs.tools}
        bound={(directory.projects ?? []).map((entry) => ({ id: entry.project_id, path: entry.path, name: directory.nameOf(entry.path, entry.project_id) }))}
        onStarted={(snapshot, name) => {
          // A name typed at intake is kept for the folder, `''` dropping one left from an earlier run there.
          if (name !== undefined) directory.keepPendingName(snapshot.projectPath, name);
          startFromIntake(tabId, page.revision, snapshot);
        }}
        onToolStarted={(snapshot, provider) => startFromIntake(tabId, page.revision, snapshot, provider)}
        onToolQueued={(entry) => queuedFromIntake(tabId, page.revision, entry)}
        onHeldChange={held}
        onOpenIntegrations={onOpenIntegrations}
      />
    </Suspense>
  );
}
