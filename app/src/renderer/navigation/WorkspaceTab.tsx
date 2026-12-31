/**
 * The pages of the tabs (ADR-0124): All projects, a global section's own tab, a project tab, and the
 * tab of an intake or a run. A project section mounts on its first visit and stays mounted until the tab closes, reloads or
 * changes project; hidden ones get `active={false}`. Settings, Account, Catalog and Global Skills
 * mount only while shown.
 */
import { Suspense, useCallback, useEffect, useState, type ReactNode } from 'react';

import { Button } from '@/components/ui/button';
import { cn } from '@/lib/utils';
import type { EnvironmentReport, ProjectRecord } from '../../shared/api.js';
import type { ProjectNavigationTab, SectionId, SectionNavigationTab } from '../../shared/navigationState.js';
import { Profile } from '../account/Profile.js';
import { ErrorBoundary, lazyScreen } from '../ErrorBoundary.js';
import { useT } from '../i18n/LanguageProvider.js';
import { PageLayout } from '../PageLayout.js';
import { Loading, LoadingScreen, Problem } from '../Problem.js';
import { useRuns } from '../runs/RunsProvider.js';
import { RunsScreen } from '../runs/RunsScreen.js';
import { GlobalPlugins } from '../screens/GlobalPlugins.js';
import { Integrations } from '../screens/Integrations.js';
import { ProjectBoard } from '../screens/ProjectBoard.js';
import { isWorkspaceSection, ProjectWorkspace, type WorkspaceStatus } from '../screens/ProjectWorkspace.js';
import { Projects, type ProjectsCommand } from '../screens/Projects.js';
import { Settings } from '../screens/Settings.js';
import { useProjectsDirectory } from './ProjectsDirectory.js';
import { sectionById } from './sections.js';
import { TaskPage } from './TaskPage.js';
import { TabScope } from './tabScope.js';
import type { IntakeHold } from '../tools/ToolIntakeScreen.js';
import { stripTabId } from './TabStrip.js';
import { useWorkspace } from './WorkspaceProvider.js';

const Catalog = lazyScreen(() => import('../screens/Catalog.js').then((module) => module.Catalog));
const Skills = lazyScreen(() => import('../screens/Skills.js').then((module) => module.Skills));

/** `null` is the All projects tab. */
export function workspacePanelId(tabId: string | null): string {
  return tabId === null ? 'workspace-panel-all' : `workspace-panel-project-${tabId}`;
}

/** What every tab's page needs from the shell. */
export interface WorkspaceShared {
  readonly environment: EnvironmentReport | null;
  /** Bumped by an account-level integration write. */
  readonly integrationsNonce: number;
  readonly onIntegrationsChanged: () => void;
  /** The Integrations tab. */
  readonly onOpenIntegrations: () => void;
  /** The group Account was asked to land on. */
  readonly accountGroup: string | undefined;
  /** A dialog of the shell is open, so ⌘S must not save behind it. */
  readonly dialogOpen: boolean;
}

/** The sections this tab has been on while it was on show. */
function useVisited(section: SectionId, active: boolean): (id: SectionId) => boolean {
  const [visited, setVisited] = useState<ReadonlySet<SectionId>>(() => new Set());
  if (active && !visited.has(section)) setVisited(new Set(visited).add(section));
  return (id) => visited.has(id) || (active && section === id);
}

/** A page grows with its content, so the main area's padding stays below it; `fill` holds it to the window instead. */
function Panel({ tabId, active, fill = false, children }: { tabId: string | null; active: boolean; fill?: boolean; children: ReactNode }) {
  return (
    <div
      role="tabpanel"
      id={workspacePanelId(tabId)}
      aria-labelledby={stripTabId(tabId)}
      tabIndex={-1}
      hidden={!active}
      className={cn('flex flex-col outline-hidden', fill ? 'min-h-0 flex-1' : 'shrink-0 grow')}
    >
      {children}
    </div>
  );
}

function SectionSlot({ shown, fill = false, label, children }: { shown: boolean; fill?: boolean; label: string; children: ReactNode }) {
  return (
    <div hidden={!shown} className={fill ? 'flex min-h-0 flex-1 flex-col' : undefined}>
      <ErrorBoundary label={label} resetKey={String(shown)}>
        {children}
      </ErrorBoundary>
    </div>
  );
}

function AccountSection({ group }: { group: string | undefined }) {
  const t = useT();
  // Opening Account puts the focus on the person's name, unless they are only passing tabs.
  useEffect(() => {
    if (document.activeElement?.getAttribute('role') === 'tab') return;
    document.getElementById('account-heading')?.focus({ preventScroll: true });
  }, []);
  return (
    <PageLayout trail={[{ label: t('nav.section.account') }]}>
      <ErrorBoundary label={t('account.screen')}>
        <Profile group={group} />
      </ErrorBoundary>
    </PageLayout>
  );
}

export function AllProjectsTab({
  active,
  shared,
  command,
  onCommandTaken,
  onOpenProject,
}: {
  active: boolean;
  shared: WorkspaceShared;
  command: ProjectsCommand | null;
  onCommandTaken: () => void;
  onOpenProject: (projectId: string) => void;
}) {
  const t = useT();
  return (
    <Panel tabId={null} active={active}>
      <ErrorBoundary label={t('shell.screen.projects')}>
        <Projects
          environment={shared.environment}
          active={active}
          onOpenProject={onOpenProject}
          command={command}
          onCommandTaken={onCommandTaken}
        />
      </ErrorBoundary>
    </Panel>
  );
}

/** What a tab reports about work that closing or reloading it would lose. */
export type TabStatus = Pick<WorkspaceStatus, 'unsavedTotal' | 'runningTotal'> & Partial<Pick<WorkspaceStatus, 'unsaved'>> & {
    /** Set by an intake's tab: what it holds is a form, and this is what is in flight there. */
    readonly intake?: { readonly busy: 'check' | 'start' | null } | undefined;
  };

export function TaskTab({
  tabId,
  active,
  shared,
  onStatusChange,
}: {
  tabId: string;
  active: boolean;
  shared: WorkspaceShared;
  onStatusChange: (tabId: string, status: TabStatus) => void;
}) {
  const held = useCallback(
    (id: string, { dirty, busy }: IntakeHold) => onStatusChange(id, { unsavedTotal: dirty ? 1 : 0, runningTotal: busy === null ? 0 : 1, intake: { busy } }),
    [onStatusChange],
  );
  return (
    <Panel tabId={tabId} active={active}>
      <TabScope tabId={tabId}>
        <TaskPage tabId={tabId} onHeldChange={held} onOpenIntegrations={shared.onOpenIntegrations} />
      </TabScope>
    </Panel>
  );
}

export function SectionTab({
  tab,
  active,
  shared,
  onStatusChange,
}: {
  tab: SectionNavigationTab;
  active: boolean;
  shared: WorkspaceShared;
  onStatusChange: (tabId: string, status: TabStatus) => void;
}) {
  const t = useT();
  const { runsFilter } = useWorkspace();
  const section = tab.section;
  const [unsavedTotal, setUnsaved] = useState(0);
  const [runningTotal, setRunning] = useState(0);
  useEffect(() => onStatusChange(tab.id, { unsavedTotal, runningTotal }), [unsavedTotal, runningTotal]);

  let page: ReactNode = null;
  if (section === 'runs') {
    page = (
      <ErrorBoundary label={t('runs.tab.label')}>
        <RunsScreen active={active} projectRequest={runsFilter} />
      </ErrorBoundary>
    );
  } else if (section === 'globalIntegrations') {
    page = (
      <ErrorBoundary label={t('shell.screen.integrations')}>
        <Integrations
          environment={shared.environment}
          active={active}
          onAccountChanged={shared.onIntegrationsChanged}
          onDirtyChange={setUnsaved}
          onRunningChange={setRunning}
        />
      </ErrorBoundary>
    );
  } else if (section === 'globalPlugins') {
    page = (
      <ErrorBoundary label={t('shell.screen.plugins')}>
        <GlobalPlugins environment={shared.environment} active={active} onDirtyChange={setUnsaved} onRunningChange={setRunning} />
      </ErrorBoundary>
    );
  } else if (!active) {
    // The rest hold nothing between visits.
  } else if (section === 'catalog') {
    page = (
      <ErrorBoundary label={t('shell.screen.catalog')}>
        <Suspense fallback={<LoadingScreen what={t('shell.loading.catalog')} />}>
          <Catalog />
        </Suspense>
      </ErrorBoundary>
    );
  } else if (section === 'skills') {
    page = (
      <ErrorBoundary label={t('shell.screen.skills')}>
        <Suspense fallback={<LoadingScreen what={t('shell.loading.skills')} />}>
          <Skills environment={shared.environment} />
        </Suspense>
      </ErrorBoundary>
    );
  } else if (section === 'settings') {
    page = (
      <ErrorBoundary label={t('shell.screen.settings')}>
        <Settings />
      </ErrorBoundary>
    );
  } else {
    page = <AccountSection group={shared.accountGroup} />;
  }

  return (
    <Panel tabId={tab.id} active={active}>
      {page}
    </Panel>
  );
}

export function ProjectTab({
  tab,
  active,
  shared,
  onStatusChange,
}: {
  tab: ProjectNavigationTab;
  active: boolean;
  shared: WorkspaceShared;
  onStatusChange: (tabId: string, status: TabStatus) => void;
}) {
  const t = useT();
  const workspace = useWorkspace();
  const runs = useRuns();
  const { projects, list, reload } = useProjectsDirectory();
  const listed = projects?.find((each) => each.project_id === tab.projectId);
  // A later list read that fails must not take the sections, and their drafts, off the screen.
  const [record, setRecord] = useState<ProjectRecord | undefined>(listed);
  if (listed !== undefined && listed !== record) setRecord(listed);
  const section = tab.section;
  const mounted = useVisited(section, active);
  const hosted = isWorkspaceSection(section) ? section : null;

  return (
    <Panel tabId={tab.id} active={active} fill={section === 'board' && tab.boardView === 'canvas'}>
      <TabScope tabId={tab.id}>
        {record === undefined ? (
          list.phase === 'done' && !list.result.ok ? (
            <div className="space-y-3">
              <Problem problem={list.result} />
              <Button variant="outline" size="sm" onClick={reload}>
                {t('projects.common.tryAgain')}
              </Button>
            </div>
          ) : (
            <Loading what="devteam list" />
          )
        ) : (
          <>
            {mounted('board') ? (
              <SectionSlot shown={section === 'board'} fill={tab.boardView === 'canvas'} label={t(sectionById('board').labelKey)}>
                <ProjectBoard
                  projectId={tab.projectId}
                  view={tab.boardView}
                  onViewChange={(view) => workspace.setBoardView(tab.id, view)}
                  active={active && section === 'board'}
                />
              </SectionSlot>
            ) : null}
            <ErrorBoundary label={t('shell.screen.projects')} resetKey={section}>
              <ProjectWorkspace
                project={record}
                environment={shared.environment}
                active={active}
                section={hosted}
                onSectionChange={(next) => workspace.setSection(tab.id, next)}
                onStatusChange={(status) => onStatusChange(tab.id, status)}
                saveShortcutBlocked={shared.dialogOpen}
                onOpenIntegrations={shared.onOpenIntegrations}
                integrationsNonce={shared.integrationsNonce}
                preferencesRevision={workspace.savedPreferences[tab.projectId] ?? 0}
                onPreferencesSaved={() => workspace.notePreferencesSaved(tab.projectId)}
                onOpenRun={(ref) => runs.openDetail({ path: ref.projectPath, workflow: ref.workflow, runId: ref.runId })}
                libraryRequest={active && runs.libraryRequest?.projectId === tab.projectId ? runs.libraryRequest : undefined}
                onLibraryRequestHandled={runs.clearLibraryRequest}
              />
            </ErrorBoundary>
          </>
        )}
      </TabScope>
    </Panel>
  );
}
