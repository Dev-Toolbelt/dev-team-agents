import { Suspense, useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';

import type { EnvironmentReport, ProjectRecord } from '../../shared/api.js';
import type { ProjectSectionId } from '../../shared/navigationState.js';
import { ProjectCredentials } from '../credentials/ProjectCredentials.js';
import { ErrorBoundary, lazyScreen } from '../ErrorBoundary.js';
import { useT } from '../i18n/LanguageProvider.js';
import { LoadingScreen } from '../Problem.js';
import { toastInfo } from '../toasts.js';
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
  /** Whether the project has a Library to offer: it has files, or the section is on show. */
  readonly libraryShown: boolean;
  /** The harness version read with the preferences, `null` while none is loaded. */
  readonly harnessVersion: string | null;
}

export const EMPTY_WORKSPACE_STATUS: WorkspaceStatus = {
  unsaved: { preferences: 0, plugins: 0, integrations: 0, credentials: 0 },
  unsavedTotal: 0,
  runningTotal: 0,
  libraryShown: false,
  harnessVersion: null,
};

const ProjectMetrics = lazyScreen(() => import('./ProjectMetrics.js').then((module) => module.ProjectMetrics));

const hiddenPanel = (section: WorkspaceSection, shown: boolean, children: ReactNode) => (
  <div hidden={!shown} className={section === 'metrics' || section === 'preferences' ? 'space-y-5' : undefined}>
    {children}
  </div>
);

/**
 * The sections of one project. Which one is on show belongs to the host (`section`); a section
 * that asks to be shown, or that has to be left, says so through `onSectionChange`. A visited
 * section stays mounted, so changing section keeps its drafts and results.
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
  renderPanel,
  saveShortcutBlocked = false,
  onOpenIntegrations,
  integrationsNonce = 0,
  onOpenRun,
  libraryRequest,
  onLibraryRequestHandled,
}: {
  project: ProjectRecord;
  environment: EnvironmentReport | null;
  /** Whether the host of these sections is on show; hidden sections do no work. */
  active: boolean;
  section: WorkspaceSection;
  onSectionChange: (section: WorkspaceSection) => void;
  /** Called on mount and on each change of the counts. */
  onStatusChange: (status: WorkspaceStatus) => void;
  /** Wraps one section's content, for a host with panels of its own. It must hide what is not on show. */
  renderPanel?: ((section: WorkspaceSection, children: ReactNode) => ReactNode) | undefined;
  /** A dialog of the host is open, so ⌘S must not save behind it. */
  saveShortcutBlocked?: boolean | undefined;
  /** The Integrations section's "connect" hint. */
  onOpenIntegrations?: (() => void) | undefined;
  /** Bumped when an account write made the account readouts in Integrations stale. */
  integrationsNonce?: number | undefined;
  /** A run link in the Library section. */
  onOpenRun?: ((ref: OutputRunRef) => void) | undefined;
  /** A new `token` asks for the Library section, scrolled to the run's files. */
  libraryRequest?: LibraryFocus | undefined;
  /** The request was taken (the section opened, or the project has no files): the caller drops it. */
  onLibraryRequestHandled?: (() => void) | undefined;
}) {
  const t = useT();
  const projectId = project.project_id;

  // Sections that load on first visit (Plugins runs each plugin's status script) and then stay
  // mounted, so changing section never discards a half-edited form.
  const [visited, setVisited] = useState<ReadonlySet<WorkspaceSection>>(() => new Set([section]));
  if (!visited.has(section)) setVisited(new Set(visited).add(section));

  const [preferencesDirty, setPreferencesDirty] = useState(0);
  const [pluginDirty, setPluginDirty] = useState(0);
  const [pluginRunning, setPluginRunning] = useState(0);
  const [integrationDirty, setIntegrationDirty] = useState(0);
  const [integrationRunning, setIntegrationRunning] = useState(0);
  const [credentialsDirty, setCredentialsDirty] = useState(0);
  const [credentialsRunning, setCredentialsRunning] = useState(0);
  const [dockerRunning, setDockerRunning] = useState(0);
  const [harnessVersion, setHarnessVersion] = useState<string | null>(null);

  const outputs = useRunOutputs(project);
  const libraryShown = outputs.state.phase === 'ready' || section === 'library';
  const [libraryFocus, setLibraryFocus] = useState<LibraryFocus | null>(null);
  const handledRequest = useRef(0);
  useEffect(() => {
    if (libraryRequest === undefined || libraryRequest.token === handledRequest.current) return;
    // Still reading: the section opens on its own "Reading the files" line for this navigation only.
    if (outputs.state.phase === 'none') {
      handledRequest.current = libraryRequest.token;
      toastInfo(t('projects.runOutputs.emptyRedirect'), 'library-empty');
      onSectionChange('metrics');
      onLibraryRequestHandled?.();
      return;
    }
    onSectionChange('library');
    if (outputs.state.phase === 'ready') {
      handledRequest.current = libraryRequest.token;
      setLibraryFocus(libraryRequest);
      onLibraryRequestHandled?.();
    }
  }, [libraryRequest, outputs.state.phase, t]);
  useEffect(() => {
    // The Library went away (the files are gone): do not stay on a section with no way in.
    if (section === 'library' && outputs.state.phase === 'none') onSectionChange('metrics');
  }, [section, outputs.state.phase]);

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
      libraryShown,
      harnessVersion,
    }),
    [
      preferencesDirty,
      pluginDirty,
      integrationDirty,
      credentialsDirty,
      pluginRunning,
      integrationRunning,
      credentialsRunning,
      dockerRunning,
      libraryShown,
      harnessVersion,
    ],
  );
  // Read through a ref, so a host need not memoise the callback.
  const reportStatus = useRef(onStatusChange);
  reportStatus.current = onStatusChange;
  useEffect(() => {
    reportStatus.current(status);
  }, [status]);

  const onShow = (id: WorkspaceSection) => active && section === id;
  const panel = (id: WorkspaceSection, children: ReactNode) =>
    renderPanel !== undefined ? renderPanel(id, children) : hiddenPanel(id, section === id, children);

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
          onVersionChange={setHarnessVersion}
        />,
      )}
      {panel(
        'plugins',
        visited.has('plugins') ? (
          <ProjectPlugins
            project={project}
            environment={environment}
            onDirtyChange={setPluginDirty}
            onRunningChange={setPluginRunning}
          />
        ) : null,
      )}
      {visited.has('integrations')
        ? panel(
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
          )
        : null}
      {visited.has('credentials')
        ? panel(
            'credentials',
            <ProjectCredentials
              project={project}
              environment={environment}
              onDirtyChange={setCredentialsDirty}
              onRunningChange={setCredentialsRunning}
              active={onShow('credentials')}
            />,
          )
        : null}
      {/* Docker holds no draft: it is kept mounted for the last result and the logs panel. */}
      {visited.has('docker')
        ? panel(
            'docker',
            <ProjectDockerEnvironment
              project={project}
              active={onShow('docker')}
              onRunningChange={setDockerRunning}
              focusWorktree={focusWorktree}
            />,
          )
        : null}
      {/* Git (ADR-0082) is read-only; it stays mounted for the viewed worktree and sub-tab. */}
      {visited.has('git')
        ? panel('git', <ProjectGit project={project} active={onShow('git')} onOpenDocker={openDockerFor} />)
        : null}
      {visited.has('library') && libraryShown
        ? panel(
            'library',
            <ProjectRunOutputs
              project={project}
              state={outputs.state}
              active={onShow('library')}
              revision={outputs.revision}
              focus={libraryFocus}
              onOpenRun={onOpenRun}
            />,
          )
        : null}
    </>
  );
}
