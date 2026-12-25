/**
 * The page of one workspace tab (ADR-0124). A section mounts on its first visit and stays mounted
 * until the tab closes or changes project; hidden sections get `active={false}`. Settings, Account,
 * Catalog and Global Skills mount only while shown.
 */
import { Suspense, useEffect, useState, type ReactNode } from 'react';

import { Button } from '@/components/ui/button';
import { cn } from '@/lib/utils';
import type { EnvironmentReport, ProjectRecord } from '../../shared/api.js';
import type { NavigationTab, SectionId } from '../../shared/navigationState.js';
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
import { useProjectEntries } from './ProjectPicker.js';
import { useProjectsDirectory } from './ProjectsDirectory.js';
import { sectionById } from './sections.js';
import { TabScope } from './tabScope.js';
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
  /** The All projects tab's Integrations section. */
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

/** Settings and Account belong to both scopes and hold nothing between visits. */
function SharedSections({ section, active, accountGroup }: { section: SectionId; active: boolean; accountGroup: string | undefined }) {
  const t = useT();
  if (!active) return null;
  if (section === 'settings') {
    return (
      <ErrorBoundary label={t('shell.screen.settings')}>
        <Settings />
      </ErrorBoundary>
    );
  }
  if (section === 'account') return <AccountSection group={accountGroup} />;
  return null;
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
  const section = useWorkspace().state.allProjectsSection;
  const mounted = useVisited(section, active);
  const shown = (id: SectionId) => section === id;
  const onShow = (id: SectionId) => active && section === id;

  return (
    <Panel tabId={null} active={active}>
      {mounted('projects') ? (
        <SectionSlot shown={shown('projects')} label={t('shell.screen.projects')}>
          <Projects
            environment={shared.environment}
            active={onShow('projects')}
            onOpenIntegrations={shared.onOpenIntegrations}
            onOpenProject={onOpenProject}
            command={command}
            onCommandTaken={onCommandTaken}
          />
        </SectionSlot>
      ) : null}
      {mounted('runs') ? (
        <SectionSlot shown={shown('runs')} label={t('runs.tab.label')}>
          <RunsScreen active={onShow('runs')} />
        </SectionSlot>
      ) : null}
      {mounted('globalIntegrations') ? (
        <SectionSlot shown={shown('globalIntegrations')} label={t('shell.screen.integrations')}>
          <Integrations environment={shared.environment} active={onShow('globalIntegrations')} onAccountChanged={shared.onIntegrationsChanged} />
        </SectionSlot>
      ) : null}
      {mounted('globalPlugins') ? (
        <SectionSlot shown={shown('globalPlugins')} label={t('shell.screen.plugins')}>
          <GlobalPlugins environment={shared.environment} active={onShow('globalPlugins')} />
        </SectionSlot>
      ) : null}
      {onShow('catalog') ? (
        <ErrorBoundary label={t('shell.screen.catalog')}>
          <Suspense fallback={<LoadingScreen what={t('shell.loading.catalog')} />}>
            <Catalog />
          </Suspense>
        </ErrorBoundary>
      ) : null}
      {onShow('skills') ? (
        <ErrorBoundary label={t('shell.screen.skills')}>
          <Suspense fallback={<LoadingScreen what={t('shell.loading.skills')} />}>
            <Skills environment={shared.environment} />
          </Suspense>
        </ErrorBoundary>
      ) : null}
      <SharedSections section={section} active={active} accountGroup={shared.accountGroup} />
    </Panel>
  );
}

export function ProjectTab({
  tab,
  active,
  shared,
  onStatusChange,
}: {
  tab: NavigationTab;
  active: boolean;
  shared: WorkspaceShared;
  onStatusChange: (tabId: string, status: WorkspaceStatus) => void;
}) {
  const t = useT();
  const workspace = useWorkspace();
  const runs = useRuns();
  const { projects, list, reload } = useProjectsDirectory();
  const entries = useProjectEntries();
  const listed = projects?.find((each) => each.project_id === tab.projectId);
  // A later list read that fails must not take the sections, and their drafts, off the screen.
  const [record, setRecord] = useState<ProjectRecord | undefined>(listed);
  if (listed !== undefined && listed !== record) setRecord(listed);
  const section = tab.section;
  const mounted = useVisited(section, active);
  const hosted = isWorkspaceSection(section) ? section : null;
  const name = entries.find((each) => each.id === tab.projectId)?.name;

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
                  name={name}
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
        {mounted('runs') ? (
          <SectionSlot shown={section === 'runs'} label={t('runs.tab.label')}>
            <RunsScreen active={active && section === 'runs'} tabId={tab.id} initialProjectId={tab.projectId} />
          </SectionSlot>
        ) : null}
        <SharedSections section={section} active={active} accountGroup={shared.accountGroup} />
      </TabScope>
    </Panel>
  );
}
