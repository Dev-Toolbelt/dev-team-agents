import { Suspense, useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';

import type { EnvironmentReport, ProjectRecord } from '../../shared/api.js';
import type { ProjectSectionId } from '../../shared/navigationState.js';
import { ProjectCredentials } from '../credentials/ProjectCredentials.js';
import { ErrorBoundary, lazyScreen } from '../ErrorBoundary.js';
import { useT } from '../i18n/LanguageProvider.js';
import { LoadingScreen } from '../Problem.js';
import { ProjectDockerEnvironment } from './ProjectDockerEnvironment.js';
import { ProjectGit } from './ProjectGit.js';
import { ProjectIntegrations } from './ProjectIntegrations.js';
import { ProjectPlugins } from './ProjectPlugins.js';
import { ProjectPreferences } from './ProjectPreferences.js';
import { ProjectRunOutputs, type LibraryFocus, type OutputRunRef } from './ProjectRunOutputs.js';
import { useRunOutputs } from './useRunOutputs.js';

const WORKSPACE_SECTIONS = [
  'metrics',
  'preferences',
  'plugins',
  'integrations',
  'credentials',
  'docker',
  'git',
  'library',
] as const satisfies readonly ProjectSectionId[];

/** The project sections this component hosts. */
export type WorkspaceSection = (typeof WORKSPACE_SECTIONS)[number];

export function isWorkspaceSection(value: string): value is WorkspaceSection {
  return (WORKSPACE_SECTIONS as readonly string[]).includes(value);
}

/** What the host needs to know about the sections it does not see into. */
export interface WorkspaceStatus {
  /** Unsaved edits per section that can hold a draft. */
  readonly unsaved: Readonly<Record<'preferences' | 'plugins' | 'integrations' | 'credentials', number>>;
  readonly unsavedTotal: number;
  /** Actions still running in any section. */
  readonly runningTotal: number;
}

const ProjectMetrics = lazyScreen(() => import('./ProjectMetrics.js').then((module) => module.ProjectMetrics));

/**
 * The sections of one project. Which one is on show belongs to the host (`section`, `null` while it
 * shows one of its own); a section that asks to be shown says so through `onSectionChange`. A section
 * mounts on its first visit and stays mounted, so changing section keeps its drafts and results.
 *
 * Mount it keyed by project: everything it holds belongs to one project.
 */
export function ProjectWorkspace({
  project,
  environment,
  active,
  section,
  onSectionChange,
  onStatusChange,
  saveShortcutBlocked = false,
  onOpenIntegrations,
  integrationsNonce = 0,
  preferencesRevision = 0,
  onPreferencesSaved,
  onOpenRun,
  libraryRequest,
  onLibraryRequestHandled,
}: {
  project: ProjectRecord;
  environment: EnvironmentReport | null;
  /** Whether the host of these sections is on show; hidden sections do no work. */
  active: boolean;
  section: WorkspaceSection | null;
  onSectionChange: (section: WorkspaceSection) => void;
  /** Called on mount and on each change of the counts. */
  onStatusChange: (status: WorkspaceStatus) => void;
  /** A dialog of the host is open, so ⌘S must not save behind it. */
  saveShortcutBlocked?: boolean | undefined;
  /** The Integrations section's "connect" hint. */
  onOpenIntegrations?: (() => void) | undefined;
  /** Bumped when an account write made the account readouts in Integrations stale. */
  integrationsNonce?: number | undefined;
  /** How many times this project's preferences were saved, here or in another tab. */
  preferencesRevision?: number | undefined;
  onPreferencesSaved?: (() => number) | undefined;
  /** A run link in the Library section. */
  onOpenRun?: ((ref: OutputRunRef) => void) | undefined;
  /** A new `token` asks for the Library section, scrolled to the run's files. */
  libraryRequest?: LibraryFocus | undefined;
  /** The request was taken: the caller drops it. */
  onLibraryRequestHandled?: (() => void) | undefined;
}) {
  const t = useT();
  const projectId = project.project_id;

  // Sections load on first visit (Plugins runs each plugin's status script) and then stay
  // mounted, so changing section never discards a half-edited form.
  const [visited, setVisited] = useState<ReadonlySet<WorkspaceSection>>(() => new Set());
  if (active && section !== null && !visited.has(section)) setVisited(new Set(visited).add(section));

  const [preferencesDirty, setPreferencesDirty] = useState(0);
  const [pluginDirty, setPluginDirty] = useState(0);
  const [pluginRunning, setPluginRunning] = useState(0);
  const [integrationDirty, setIntegrationDirty] = useState(0);
  const [integrationRunning, setIntegrationRunning] = useState(0);
  const [credentialsDirty, setCredentialsDirty] = useState(0);
  const [credentialsRunning, setCredentialsRunning] = useState(0);
  const [dockerRunning, setDockerRunning] = useState(0);

  useEffect(() => {
    if (libraryRequest !== undefined && section !== 'library') onSectionChange('library');
  }, [libraryRequest?.token]);

  /** Set by a worktree's Docker icon in Git; Docker scrolls to that group. A new `token` asks again for the same path. */
  const [focusWorktree, setFocusWorktree] = useState<{ readonly path: string; readonly token: number } | null>(null);
  const openDockerFor = useCallback(
    (path: string) => {
      onSectionChange('docker');
      setFocusWorktree((previous) => ({ path, token: (previous?.token ?? 0) + 1 }));
    },
    [onSectionChange],
  );

  const status = useMemo<WorkspaceStatus>(
    () => ({
      unsaved: {
        preferences: preferencesDirty,
        plugins: pluginDirty,
        integrations: integrationDirty,
        credentials: credentialsDirty,
      },
      unsavedTotal: preferencesDirty + pluginDirty + integrationDirty + credentialsDirty,
      runningTotal: pluginRunning + integrationRunning + credentialsRunning + dockerRunning,
    }),
    [preferencesDirty, pluginDirty, integrationDirty, credentialsDirty, pluginRunning, integrationRunning, credentialsRunning, dockerRunning],
  );
  // Read through a ref, so a host need not memoise the callback.
  const reportStatus = useRef(onStatusChange);
  reportStatus.current = onStatusChange;
  useEffect(() => {
    reportStatus.current(status);
  }, [status]);

  const onShow = (id: WorkspaceSection) => active && section === id;
  const panel = (id: WorkspaceSection, children: ReactNode) =>
    visited.has(id) ? (
      <div hidden={section !== id} className={id === 'metrics' || id === 'preferences' ? 'space-y-5' : undefined}>
        {children}
      </div>
    ) : null;

  return (
    <>
      {panel(
        'metrics',
        <ErrorBoundary label={t('projects.settings.metricsBoundary')}>
          <Suspense fallback={<LoadingScreen what="the project metrics dashboard" />}>
            <ProjectMetrics projectId={projectId} active={onShow('metrics')} />
          </Suspense>
        </ErrorBoundary>,
      )}
      {panel(
        'preferences',
        <ProjectPreferences
          projectId={projectId}
          environment={environment}
          active={onShow('preferences')}
          saveShortcutBlocked={saveShortcutBlocked}
          onDirtyChange={setPreferencesDirty}
          revision={preferencesRevision}
          onSaved={onPreferencesSaved}
        />,
      )}
      {panel(
        'plugins',
        <ProjectPlugins
          project={project}
          environment={environment}
          onDirtyChange={setPluginDirty}
          onRunningChange={setPluginRunning}
          active={onShow('plugins')}
        />,
      )}
      {panel(
        'integrations',
        <ProjectIntegrations
          project={project}
          environment={environment}
          onDirtyChange={setIntegrationDirty}
          onRunningChange={setIntegrationRunning}
          onConnectAccount={onOpenIntegrations}
          active={onShow('integrations')}
          refreshNonce={integrationsNonce}
        />,
      )}
      {panel(
        'credentials',
        <ProjectCredentials
          project={project}
          environment={environment}
          onDirtyChange={setCredentialsDirty}
          onRunningChange={setCredentialsRunning}
          active={onShow('credentials')}
        />,
      )}
      {/* Docker holds no draft: it is kept mounted for the last result and the logs panel. */}
      {panel(
        'docker',
        <ProjectDockerEnvironment
          project={project}
          active={onShow('docker')}
          onRunningChange={setDockerRunning}
          focusWorktree={focusWorktree}
        />,
      )}
      {/* Git (ADR-0082) is read-only; it stays mounted for the viewed worktree and sub-tab. */}
      {panel('git', <ProjectGit project={project} active={onShow('git')} onOpenDocker={openDockerFor} />)}
      {panel(
        'library',
        <Library
          project={project}
          active={onShow('library')}
          onOpenRun={onOpenRun}
          request={libraryRequest}
          onRequestHandled={onLibraryRequestHandled}
        />,
      )}
    </>
  );
}

/** The outputs are read on the first visit, and a run link's request is taken once they are in. */
function Library({
  project,
  active,
  onOpenRun,
  request,
  onRequestHandled,
}: {
  project: ProjectRecord;
  active: boolean;
  onOpenRun: ((ref: OutputRunRef) => void) | undefined;
  request: LibraryFocus | undefined;
  onRequestHandled: (() => void) | undefined;
}) {
  const outputs = useRunOutputs(project, active);
  const [focus, setFocus] = useState<LibraryFocus | null>(null);
  const handled = useRef(0);
  useEffect(() => {
    // A stale list may not hold the run asked for yet: the request waits for the read on return.
    if (request === undefined || request.token === handled.current || outputs.state.phase === 'loading' || outputs.stale) return;
    handled.current = request.token;
    if (outputs.state.phase === 'ready') setFocus(request);
    onRequestHandled?.();
  }, [request, outputs.state.phase, outputs.stale]);

  return (
    <ProjectRunOutputs
      project={project}
      state={outputs.state}
      active={active}
      revision={outputs.revision}
      focus={focus}
      onOpenRun={onOpenRun}
      onRetry={outputs.retry}
    />
  );
}
