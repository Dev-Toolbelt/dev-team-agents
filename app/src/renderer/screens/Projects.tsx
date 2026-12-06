import { Suspense, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { AlertTriangle, CheckCircle2, FolderSync, Plus, RefreshCw } from 'lucide-react';

import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import { Checkbox } from '@/components/ui/checkbox';
import {
  Dialog,
  DialogBody,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Hint } from '@/components/ui/tooltip';
import { cn } from '@/lib/utils';
import { ErrorBoundary, lazyScreen } from '../ErrorBoundary.js';
import { Empty, Loading, LoadingScreen, Problem } from '../Problem.js';
import { ProjectList, useProjectSyncs } from './ProjectList.js';
import { basename, displayName, settingsButtonId } from './ProjectRow.js';
import { ProjectSettings } from './ProjectSettings.js';
import { useAction, useOperation } from '../useOperation.js';
import { runToolsInstall } from '../toolsInstall.js';
import { toastFailure, toastInfo, toastPartialFailure, toastRefusal, toastResult } from '../toasts.js';
import { Notice, WriteButton } from '../WriteButton.js';
import { ProviderIcon, providerChoiceLabel } from '../providers/ProviderIcon.js';
import { NewProjectMenu } from '../newProject/NewProjectMenu.js';
import { ToolsMenu } from '../tools/ToolsMenu.js';
import type { Provider } from '../../shared/providers.js';
import { useCopy } from '../newProject/copy.js';
import { useT } from '../i18n/LanguageProvider.js';
import type { Translate } from '../../shared/i18n/index.js';
import { runAt } from '../newProject/findRun.js';
import type { FlowView } from '../newProject/flowView.js';
import { EnsureRuns, useRuns , useRunNames } from '../runs/RunsProvider.js';
import { hostPlatformFrom, isSameDirectory, isSameOrInside } from '../../shared/directoryPaths.js';
import { MODES, MODE_LABELS, RECOMMENDED_MODE } from '../bindModes.js';
import { ModeChoice } from '../ModeChoice.js';
import { NATIVE_SELECT_CLASS } from '../nativeSelect.js';
import { PROVIDERS } from '../../shared/providers.js';
import type {
  BindMode,
  BindProvider,
  BindReport,
  EnvironmentReport,
  MigrateRequest,
  MigrationPlan,
  MigrationReport,
  OperationResult,
  WorkflowQueueEntry,
  WorkflowSnapshot,
  PreferencesImport,
  SyncAllReport,
  ProjectRecord,
} from '../../shared/api.js';

// Split into its own chunk: the new-project flow loads only when it is opened.
const NewProjectFlow = lazyScreen(() => import('../newProject/NewProjectFlow.js').then((module) => module.NewProjectFlow));

/** A bound project as the bind dialog needs it: where it is, and what the list calls it. */
interface BoundDirectory {
  readonly path: string;
  readonly name: string;
}

const HOST_PLATFORM = hostPlatformFrom(typeof navigator === 'undefined' ? undefined : navigator.platform);

/**
 * The bound project `chosen` is, or sits inside — or `undefined`. Compared by whole path
 * components, so `/repo/app-2` is not read as inside `/repo/app`.
 */
function boundDirectory(chosen: string, bound: readonly BoundDirectory[]): BoundDirectory | undefined {
  return bound.find((project) => isSameOrInside(chosen, project.path, HOST_PLATFORM));
}

/**
 * `devteam list --json`, plus the project lifecycle: bind, sync, pin, unbind, upgrade.
 *
 * A real `<table>`, not a grid of divs: the data is tabular, the browser gives row/column
 * semantics to a screen reader for free, and there is no interaction here that a kit
 * component would buy anything for.
 */
interface ProjectsProps {
  environment: EnvironmentReport | null;
  /** Whether this tab is the visible one. The tab stays mounted (see `App.tsx`), so it refetches on return. */
  active?: boolean;
  /**
   * A notification asked to show this project. The nonce makes a second request for the
   * same project a new request rather than an unchanged prop.
   */
  openRequest?: { readonly projectId: string; readonly nonce: number; readonly healthCheck?: boolean } | null;
  /** A project's Integrations tab asked to go to the top-level Integrations tab. */
  onOpenIntegrations?: (() => void) | undefined;
  /** Bumped when an account write made each project's Integrations tab stale. */
  integrationsNonce?: number;
}

/** The Projects tab. It reads the run state from the shell's provider; rendered on its own it brings one. */
export function Projects(props: ProjectsProps) {
  return (
    <EnsureRuns>
      <ProjectsScreen {...props} />
    </EnsureRuns>
  );
}

function ProjectsScreen({
  environment,
  active = true,
  openRequest = null,
  onOpenIntegrations,
  integrationsNonce = 0,
}: ProjectsProps) {
  const t = useT();
  const COPY = useCopy();
  // The latest texts, read where an async result lands: a toast follows the language at that moment.
  const tRef = useRef(t);
  const copyRef = useRef(COPY);
  useLayoutEffect(() => {
    tRef.current = t;
    copyRef.current = COPY;
  });
  const { state, refreshing, reload: reloadList } = useOperation((): ReturnType<typeof window.devteam.listProjects> => window.devteam.listProjects());
  const [bindOpen, setBindOpen] = useState(false);
  const syncAll = useAction(() => window.devteam.syncAllProjects());
  // The New project flow (ADR-0073). The runs live in the app-level provider (ADR-0094), not in this tab, so a
  // run keeps updating on any tab; this screen holds only the intakes and hands each started run to it.
  const runsCtx = useRuns();
  const { runs, workflows, tools } = runsCtx;
  const [flow, setFlow] = useState<FlowView | null>(null);
  // The tab the intake was opened from (the Runs start cards): closing it goes back there.
  const flowReturnTab = useRef<string | null>(null);
  const [selectedIds, setSelectedIds] = useState<readonly string[]>([]);
  const definitions = workflows !== null && workflows.ok ? workflows.data.workflows : [];

  // An intake another tab asked for: the Runs start cards, or Run again.
  const handledIntake = useRef(runsCtx.intakeRequest?.nonce ?? 0);
  useEffect(() => {
    const request = runsCtx.intakeRequest;
    if (request === null || request.nonce === handledIntake.current) return;
    handledIntake.current = request.nonce;
    flowReturnTab.current = request.returnTab;
    setFlow(request.view.kind === 'intake' ? request.view : { ...request.view, prefill: request.prefill });
  }, [runsCtx.intakeRequest]);

  // Leaving the flow puts the list back; focus goes to the button the flow was opened from
  // instead of dropping to the top of the page.
  const returnFocus = useRef(false);
  const returnFocusSelector = useRef('[data-new-project-trigger]');
  useEffect(() => {
    if (flow !== null || !returnFocus.current) return;
    returnFocus.current = false;
    document.querySelector<HTMLElement>(returnFocusSelector.current)?.focus();
  }, [flow]);

  // The name typed at intake, by folder, until the run's project step has bound the folder and the
  // store has an id to keep it under (`renameProject`, app-local like the bind dialog's name).
  const [pendingNames, setPendingNames] = useState<Readonly<Record<string, string>>>({});

  function dropPendingName(path: string) {
    setPendingNames((previous) => {
      if (!Object.hasOwn(previous, path)) return previous;
      const rest = { ...previous };
      delete rest[path];
      return rest;
    });
  }

  /**
   * Follow a run and show it. `name` is what intake gave: a name to keep for the folder, or `''`
   * for none (a name left from an earlier run there is dropped). A resumed run passes nothing and
   * keeps whatever is pending, since its project step may still have to bind the folder.
   */
  function openRun(snapshot: WorkflowSnapshot, name?: string, provider?: Provider) {
    runsCtx.adoptRun(snapshot, provider);
    const path = snapshot.projectPath;
    if (name === '') dropPendingName(path);
    else if (name !== undefined) setPendingNames((previous) => ({ ...previous, [path]: name }));
    flowReturnTab.current = null;
    setFlow(null);
    runsCtx.openDetail({ path, workflow: snapshot.workflow, runId: snapshot.run_id });
  }

  function openToolRun(snapshot: WorkflowSnapshot, provider: Provider) {
    openRun(snapshot, undefined, provider);
  }

  // A tool run that joined a busy project's queue: back to where the user was, and the dock shows the queued card.
  function queuedToolRun(entry: WorkflowQueueEntry) {
    const back = flowReturnTab.current;
    flowReturnTab.current = null;
    setFlow(null);
    returnFocus.current = true;
    if (back !== null) runsCtx.navigate(back);
    toastInfo(tRef.current('runs.toast.queued', { label: entry.label }), ['run-queued', entry.id].join('-'), {
      label: tRef.current('runs.toast.see'),
      onClick: () => runsCtx.setDockOpen(true),
    });
    runsCtx.autoOpenDock(entry.id);
  }

  async function openResumable(path: string) {
    const found = await runAt(path, definitions);
    if (found.found === 'run') {
      setFlow(null);
      if (found.live) runsCtx.adoptRun(found.snapshot);
      runsCtx.openDetail({ path, workflow: found.snapshot.workflow, runId: found.snapshot.run_id });
    } else if (found.found === 'none') toastInfo(copyRef.current.resume.none(found.path), 'workflow-resume-none');
    else toastFailure(found.result, 'workflow-resume-error');
  }

  // The app's own names, fetched separately from `list` because they live in this app's
  // settings file, not the store. Re-fetched every time the project list itself reloads —
  // the only write action that can change this map is `bind`, but re-fetching on every
  // reload is one effect instead of threading a second, bind-specific refresh through
  // every call site that already calls `reload()`.
  const [projectNames, setProjectNames] = useState<Readonly<Record<string, string>>>({});
  const [namesNonce, setNamesNonce] = useState(0);
  useEffect(() => {
    let live = true;
    // A failed read leaves the map as it was: every name falls back to the directory's
    // basename, which is what the map being empty already means.
    void window.devteam
      .projectNames()
      .then((names) => {
        if (live) setProjectNames(names);
      })
      .catch(() => {
        if (live) setProjectNames({});
      });
    return () => {
      live = false;
    };
  }, [namesNonce]);
  const listed = state.phase === 'done' && state.result.ok ? state.result.data.projects : null;
  function projectIdAt(path: string): string | undefined {
    return listed?.find((entry) => isSameDirectory(entry.path, path, HOST_PLATFORM))?.project_id;
  }
  function nameOf(path: string, projectId?: string): string {
    const id = projectId ?? projectIdAt(path);
    // A name typed at intake wins until it is saved: it is the newest word on what this project is called.
    return pendingNames[path] ?? (id !== undefined ? projectNames[id] : undefined) ?? basename(path);
  }

  // The Runs tab and the run cards name projects the way this list does.
  const { publishDirectory } = useRunNames();
  useEffect(() => {
    const known = (listed ?? []).map((entry) => ({ id: entry.project_id, path: entry.path, name: nameOf(entry.path, entry.project_id) }));
    // A name typed at intake reaches the run before its folder is in the list (the id is empty until then).
    const typed = Object.entries(pendingNames)
      .filter(([path]) => known.every((entry) => entry.path !== path))
      .map(([path, name]) => ({ id: '', path, name }));
    publishDirectory([...known, ...typed]);
  }, [listed, projectNames, pendingNames, publishDirectory]);

  // A pending name is saved once its run's project step is done: the list is asked again for the
  // folder's id once, and the name is stored under it. A folder the new list still does not hold,
  // or a save that fails, is said in a toast and the name is dropped, never kept waiting unseen.
  const askedForId = useRef(new Map<string, unknown>());
  const savingName = useRef(new Set<string>());
  useEffect(() => {
    for (const [path, name] of Object.entries(pendingNames)) {
      const bound = runs[path]?.steps.find((step) => step.id === 'project')?.status === 'done';
      if (!bound || savingName.current.has(path)) continue;
      const id = projectIdAt(path);
      if (id === undefined) {
        // Asked only once the first list is in: that list's arrival must not read as the reload's answer.
        if (listed === null) continue;
        if (!askedForId.current.has(path)) {
          askedForId.current.set(path, listed);
          reloadList();
        } else if (askedForId.current.get(path) !== listed) {
          askedForId.current.delete(path);
          dropPendingName(path);
          toastRefusal(copyRef.current.intake.name.notSaved, copyRef.current.intake.name.notListed, 'workflow-project-name');
        }
        continue;
      }
      askedForId.current.delete(path);
      savingName.current.add(path);
      const settle = (problem: string | null) => {
        savingName.current.delete(path);
        if (problem === null) {
          setProjectNames((previous) => ({ ...previous, [id]: name }));
          setNamesNonce((n) => n + 1);
        } else {
          toastRefusal(copyRef.current.intake.name.notSaved, problem, 'workflow-project-name');
        }
        dropPendingName(path);
      };
      void window.devteam
        .renameProject(id, name)
        .then((answer) => settle(answer.ok ? null : answer.message))
        .catch((error: unknown) => settle(String(error)));
    }
  }, [pendingNames, runs, listed]);

  function reload() {
    reloadList();
    setNamesNonce((n) => n + 1);
    // A list of project types that failed to load is asked for again; one that loaded is not,
    // since it only changes with the CLI itself.
    if ((workflows !== null && !workflows.ok) || (tools !== null && !tools.ok)) runsCtx.reloadDefinitions();
  }

  // Every sync on the screen goes through one coordinator, so none runs beside another.
  // The project whose Sync or Upgrade was refused for a reason the bind dialog answers (a v2
  // tree still vendored, a lost `project.json`), by id — see `needsRepair`.
  const [repairId, setRepairId] = useState<string | null>(null);
  const syncs = useProjectSyncs(reload, setRepairId);

  const [filterText, setFilterText] = useState('');
  const [filterMode, setFilterMode] = useState<BindMode | 'all'>('all');
  const [filterProviders, setFilterProviders] = useState<ReadonlySet<BindProvider>>(new Set());
  // The project whose settings are open, by id — the record itself is looked up in the
  // current listing, so a reload never leaves the screen holding a stale one.
  const [openSettings, setOpenSettings] = useState<string | null>(null);
  // The project whose settings just closed: focus goes back to its name, not to <body>.
  const [returnFocusTo, setReturnFocusTo] = useState<string | null>(null);
  useEffect(() => {
    if (returnFocusTo === null || openSettings !== null) return;
    document.getElementById(settingsButtonId(returnFocusTo))?.focus();
    setReturnFocusTo(null);
  });

  // A project a notification asked for while another one's settings were open.
  const [deferredOpen, setDeferredOpen] = useState<string | null>(null);
  // Never over an open settings screen: it may hold unsaved edits, and its own "leave with
  // unsaved changes?" guard must not be bypassed by a notification. The request waits,
  // is said out loud above that screen, and is honoured when the user leaves it.
  // A `health_check.never` click (ADR-0078): the check starts when that project's screen
  // opens — now, or after the deferred open above — and is dropped once it has started.
  const [healthCheck, setHealthCheck] = useState<{ readonly projectId: string; readonly nonce: number } | null>(null);
  useEffect(() => {
    if (openRequest === null) return;
    // A later request replaces an unconsumed one, so a check asked for once never runs on a
    // visit nobody asked it for.
    setHealthCheck(openRequest.healthCheck === true ? { projectId: openRequest.projectId, nonce: openRequest.nonce } : null);
    if (openSettings === null) setOpenSettings(openRequest.projectId);
    else if (openSettings !== openRequest.projectId) setDeferredOpen(openRequest.projectId);
  }, [openRequest?.nonce]);

  // Keeping the tab mounted preserves unsaved settings, but it also stopped the refetch a
  // remount used to give for free; returning to the tab asks `list` again.
  const wasActive = useRef(active);
  useEffect(() => {
    if (active && !wasActive.current) reload();
    wasActive.current = active;
  });

  if (flow !== null) {
    return (
      // Its own boundary: a flow chunk that fails to load must not unmount Projects and
      // drop the runs it is tracking.
      <ErrorBoundary label={t('projects.page.flowBoundary')}>
        <Suspense fallback={<LoadingScreen what="the new-project flow" />}>
          <NewProjectFlow
            view={flow}
            list={workflows}
            tools={tools}
            bound={(listed ?? []).map((entry) => ({ id: entry.project_id, path: entry.path, name: nameOf(entry.path, entry.project_id) }))}
            onClose={() => {
              setFlow(null);
              if (flowReturnTab.current !== null) runsCtx.navigate(flowReturnTab.current);
              flowReturnTab.current = null;
              returnFocus.current = true;
              reload();
            }}
            onStarted={openRun}
            onToolStarted={openToolRun}
            onToolQueued={queuedToolRun}
            onOpenResumable={openResumable}
            nameOf={nameOf}
            onOpenIntegrations={
              onOpenIntegrations === undefined
                ? undefined
                : () => {
                    setFlow(null);
                    onOpenIntegrations();
                  }
            }
          />
        </Suspense>
      </ErrorBoundary>
    );
  }

  if (state.phase === 'loading') return <Loading what="devteam list" />;
  if (!state.result.ok) {
    return (
      <div className="space-y-3">
        <Problem problem={state.result} />
        <Button variant="outline" size="sm" onClick={reload}>
          {t('projects.common.tryAgain')}
        </Button>
      </div>
    );
  }

  const { current, projects } = state.result.data;
  const repairTarget = repairId === null ? undefined : projects.find((project) => project.project_id === repairId);

  const settingsFor = openSettings === null ? undefined : projects.find((project) => project.project_id === openSettings);
  if (settingsFor !== undefined) {
    const waiting = deferredOpen === null ? undefined : projects.find((project) => project.project_id === deferredOpen);
    return (
      <>
        {waiting !== undefined ? (
          <Alert className="mb-4" role="status">
            <AlertTitle>
              {t('projects.page.notification', { name: displayName(waiting.path, waiting.project_id, projectNames) })}
            </AlertTitle>
            <AlertDescription>
              {healthCheck !== null && healthCheck.projectId === waiting.project_id
                ? t('projects.page.opensWithCheck')
                : t('projects.page.opensLater')}
            </AlertDescription>
          </Alert>
        ) : null}
        <ProjectSettings
          // Keyed by project: drafts, tabs and pending flags belong to one project, and
          // must not carry over when a notification opens another.
          key={settingsFor.project_id}
          project={settingsFor}
          name={displayName(settingsFor.path, settingsFor.project_id, projectNames)}
          storedName={projectNames[settingsFor.project_id]}
          onRenamed={(projectId, renamed) =>
            setProjectNames((previous) => {
              const rest = Object.fromEntries(Object.entries(previous).filter(([id]) => id !== projectId));
              return renamed === undefined ? rest : { ...rest, [projectId]: renamed };
            })
          }
          environment={environment}
          active={active}
          onOpenIntegrations={onOpenIntegrations}
          integrationsNonce={integrationsNonce}
          healthCheckNonce={healthCheck !== null && healthCheck.projectId === settingsFor.project_id ? healthCheck.nonce : 0}
          onHealthCheckConsumed={() => setHealthCheck(null)}
          libraryRequest={runsCtx.libraryRequest !== null && runsCtx.libraryRequest.projectId === settingsFor.project_id ? runsCtx.libraryRequest : undefined}
          onLibraryRequestHandled={runsCtx.clearLibraryRequest}
          onOpenRun={(ref) => runsCtx.openDetail({ path: ref.projectPath, workflow: ref.workflow, runId: ref.runId })}
          onBack={() => {
            if (waiting !== undefined) {
              setOpenSettings(waiting.project_id);
            } else {
              setReturnFocusTo(settingsFor.project_id);
              setOpenSettings(null);
            }
            setDeferredOpen(null);
            reload();
          }}
          onDismiss={() => {
            // Like Back: a project a notification is waiting to open is what the tab shows next.
            setOpenSettings(waiting !== undefined ? waiting.project_id : null);
            setDeferredOpen(null);
          }}
          onChanged={reload}
          onUnbound={() => {
            // The project is gone, so there is no row to return focus to.
            setOpenSettings(null);
            setDeferredOpen(null);
            reload();
          }}
        />
      </>
    );
  }

  const normalizedFilterText = filterText.trim().toLowerCase();
  // Alphabetical by what the row shows, with the folders' own collation, so a rename moves
  // the row at once. Folders only group these rows; they carry no order of their own.
  const byName = (a: ProjectRecord, b: ProjectRecord): number =>
    displayName(a.path, a.project_id, projectNames).localeCompare(displayName(b.path, b.project_id, projectNames), undefined, {
      sensitivity: 'base',
      numeric: true,
    });
  const filteredProjects = [...projects].sort(byName).filter((project) => {
    if (normalizedFilterText !== '') {
      const name = displayName(project.path, project.project_id, projectNames).toLowerCase();
      if (!name.includes(normalizedFilterText) && !project.path.toLowerCase().includes(normalizedFilterText)) {
        return false;
      }
    }
    if (filterMode !== 'all' && project.mode !== filterMode) return false;
    // Any-of, not all-of: three checkboxes that all narrow together would need every one
    // checked to see a project bound with just one provider, which reads as "everything
    // is filtered out" the first time someone tries it.
    if (filterProviders.size > 0 && !project.providers.some((provider) => filterProviders.has(provider as BindProvider))) {
      return false;
    }
    return true;
  });

  const filtering = normalizedFilterText !== '' || filterMode !== 'all' || filterProviders.size > 0;

  const refreshButton = (
    <Hint content={t('projects.page.refreshTip')}>
      <Button variant="outline" size="xs" onClick={reload}>
        <RefreshCw className={refreshing ? 'animate-spin' : ''} aria-hidden="true" />
        {t('projects.common.refresh')}
      </Button>
    </Hint>
  );

  return (
    <section aria-labelledby="projects-heading" className="space-y-4">
      <header className="flex flex-wrap items-baseline justify-between gap-4">
        <div>
          <h2 id="projects-heading" className="text-base font-semibold">
            {t('projects.page.title')}
          </h2>
          {/* A reload no longer replaces the table — see `useOperation`'s `refreshing`. This
              is how the refresh stays visible without unmounting the row that a write action
              just wrote a notice into. `aria-live` so it is announced rather than only seen. */}
          <p aria-live="polite" className="text-xs text-muted-foreground">
            {refreshing ? t('projects.page.refreshing') : null}
          </p>
        </div>
        <div className="flex items-center gap-2">
          {/* With no projects there is no table toolbar to hold Refresh, so it stays here. */}
          {projects.length === 0 ? refreshButton : null}
          <ToolsMenu
            list={tools}
            onPick={(workflow) => {
              returnFocusSelector.current = '[data-tools-trigger]';
              // The one project selected in the list starts the tool on "In a project".
              setFlow({ kind: 'tool-intake', workflow, ...(selectedIds.length === 1 ? { projectId: selectedIds[0] } : {}) });
            }}
          />
          <NewProjectMenu
            list={workflows}
            onPick={(workflow) => {
              returnFocusSelector.current = '[data-new-project-trigger]';
              setFlow({ kind: 'intake', workflow });
            }}
            onResume={() => {
              returnFocusSelector.current = '[data-new-project-trigger]';
              setFlow({ kind: 'resume' });
            }}
          />
          <WriteButton
            command="bind"
            environment={environment}
            size="sm"
            tooltip={t('projects.page.bindTip')}
            onClick={() => setBindOpen(true)}
          >
            <Plus />
            {t('projects.page.bind')}
          </WriteButton>
        </div>
      </header>


      {projects.length === 0 ? (
        <Empty>{t('projects.page.empty')}</Empty>
      ) : (
        <>
          <ProjectFilters
            text={filterText}
            onText={setFilterText}
            mode={filterMode}
            onMode={setFilterMode}
            providers={filterProviders}
            onToggleProvider={(provider, checked) => {
              setFilterProviders((previous) => {
                const next = new Set(previous);
                if (checked) next.add(provider);
                else next.delete(provider);
                return next;
              });
            }}
          />
          <ProjectList
            projects={projects}
            filteredProjects={filteredProjects}
            filtering={filtering}
            textFiltering={normalizedFilterText !== ''}
            projectNames={projectNames}
            environment={environment}
            current={current}
            syncs={syncs}
            syncAllPending={syncAll.state.phase === 'pending'}
            onChanged={reload}
            onOpenSettings={setOpenSettings}
            onSelectionChange={setSelectedIds}
            onRepair={setRepairId}
            toolbar={
              <>
                <WriteButton
                  command="sync"
                  environment={environment}
                  variant="outline"
                  size="xs"
                  tooltip={t('projects.page.syncAllTip')}
                  disabled={syncAll.state.phase === 'pending' || syncs.busy}
                  onClick={() => {
                    void syncAll.run().then((result) => {
                      if (!result.ok) {
                        toastFailure(result);
                        return;
                      }
                      if (result.data.problems.length > 0) toastPartialFailure(syncAllSummary(tRef.current, result.data), result.notice);
                      else toastResult(result, syncAllSummary(tRef.current, result.data));
                      reload();
                    });
                  }}
                >
                  <FolderSync aria-hidden="true" />
                  {syncAll.state.phase === 'pending' ? t('projects.page.syncingAll') : t('projects.page.syncAll')}
                </WriteButton>
                {refreshButton}
              </>
            }
          />
        </>
      )}

      <BindDialog
        open={bindOpen}
        onOpenChange={setBindOpen}
        environment={environment}
        onBound={reload}
        bound={projects.map((project) => ({
          path: project.path,
          name: displayName(project.path, project.project_id, projectNames),
        }))}
      />
      {/* The same dialog, aimed at a project already in the list: its own path is not
          "already bound" here, because repairing that binding is the point. */}
      <BindDialog
        open={repairTarget !== undefined}
        onOpenChange={(next) => {
          if (!next) setRepairId(null);
        }}
        environment={environment}
        onBound={reload}
        repair={
          repairTarget !== undefined
            ? { path: repairTarget.path, name: displayName(repairTarget.path, repairTarget.project_id, projectNames) }
            : undefined
        }
        bound={projects
          .filter((project) => project.project_id !== repairId)
          .map((project) => ({
            path: project.path,
            name: displayName(project.path, project.project_id, projectNames),
          }))}
      />
    </section>
  );
}

function syncAllSummary(t: Translate, report: SyncAllReport): string {
  return (
    t(report.synced.length === 1 ? 'projects.page.syncedOne' : 'projects.page.syncedMany', { count: report.synced.length }) +
    (report.problems.length > 0 ? ' ' + t('projects.page.syncProblems', { count: report.problems.length }) : '')
  );
}

/**
 * Client-side filtering over the list `Projects` already loaded — there is no `list
 * --filter`, and the row counts here (a handful, not thousands) do not need one.
 *
 * The mode control is a native `<select>` rather than a kit component: this codebase has
 * no shadcn Select wrapper yet (only `RadioGroup` and `Checkbox` wrap a Radix primitive
 * here), and a native select is the more accessible and more testable choice for a plain
 * single-value dropdown — it needs no extra wiring to be keyboard- and
 * screen-reader-operable. Styled to match `Input` so it does not look like a stray
 * browser default beside it.
 */
function ProjectFilters({
  text,
  onText,
  mode,
  onMode,
  providers,
  onToggleProvider,
}: {
  text: string;
  onText: (value: string) => void;
  mode: BindMode | 'all';
  onMode: (value: BindMode | 'all') => void;
  providers: ReadonlySet<BindProvider>;
  onToggleProvider: (provider: BindProvider, checked: boolean) => void;
}) {
  const t = useT();
  return (
    <div className="flex flex-wrap items-end gap-4 rounded-md border border-border p-3">
      <div className="grid gap-1.5">
        <Label htmlFor="project-filter-text">{t('projects.filter.text')}</Label>
        <Input
          id="project-filter-text"
          value={text}
          onChange={(event) => onText(event.target.value)}
          placeholder={t('projects.filter.placeholder')}
          className="w-64"
        />
      </div>

      <div className="grid gap-1.5">
        <Label htmlFor="project-filter-mode">{t('projects.filter.mode')}</Label>
        <select
          id="project-filter-mode"
          value={mode}
          onChange={(event) => onMode(event.target.value as BindMode | 'all')}
          className={NATIVE_SELECT_CLASS}
        >
          <option value="all">{t('projects.filter.allModes')}</option>
          {MODES.map((candidate) => (
            <option key={candidate} value={candidate}>
              {MODE_LABELS[candidate]}
            </option>
          ))}
        </select>
      </div>

      {/* A `role="group"` rather than a `<fieldset>`: a `<legend>` is laid out by the
          browser's fieldset rules and would not sit on the same baseline as the two `Label`s
          beside it. `h-9` puts the checkboxes on the input's centre line. */}
      <div role="group" aria-labelledby="project-filter-providers" className="grid gap-1.5">
        <Label id="project-filter-providers" asChild>
          <span>{t('projects.filter.providers')}</span>
        </Label>
        <div className="flex h-9 flex-wrap items-center gap-3">
          {PROVIDERS.map((provider) => (
            <div key={provider} className="flex items-center gap-2">
              <Checkbox
                id={`filter-provider-${provider}`}
                checked={providers.has(provider)}
                onCheckedChange={(checked) => onToggleProvider(provider, checked === true)}
              />
              <Label htmlFor={`filter-provider-${provider}`}>
                <ProviderIcon provider={provider} decorative />
                {providerChoiceLabel(provider)}
              </Label>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

/**
 * Bind a new project: choose a directory in the main process, pick providers and a mode,
 * confirm.
 *
 * The renderer never types or constructs a path — `chooseProjectDirectory()` opens the
 * native picker in the main process, and `{ chosen: false }` means the user dismissed it:
 * nothing is shown and nothing changes. `providers` stays omitted from the request until the
 * user checks something, so the CLI's own default stays authoritative there — this dialog
 * never invents a provider default of its own. `mode` is different: the app *does* have an
 * opinion (`RECOMMENDED_MODE`), so the radio starts pre-selected on it and the choice — link
 * or whatever the user switches to — is always sent, never omitted.
 */
function BindDialog({
  open,
  onOpenChange,
  environment,
  onBound,
  bound: boundProjects,
  repair,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  environment: EnvironmentReport | null;
  onBound: () => void;
  /** The projects already bound, from the list on screen — a directory among them is refused. */
  bound: readonly BoundDirectory[];
  /**
   * A listed project whose Sync or Upgrade was refused. The dialog opens on its directory and
   * runs the usual check: a v2 install is offered the migration, anything else the bind,
   * which restores a lost `project.json` with the registered id.
   */
  repair?: { readonly path: string; readonly name: string } | undefined;
}) {
  const t = useT();
  const [path, setPath] = useState<string | null>(null);
  const [name, setName] = useState('');
  const [providers, setProviders] = useState<ReadonlySet<BindProvider>>(new Set());
  const [mode, setMode] = useState<BindMode>(RECOMMENDED_MODE);
  const choose = useAction(
    () => window.devteam.chooseProjectDirectory(),
    // A picker that could not open is the same as one the user dismissed.
    () => ({ chosen: false }) as const,
  );
  const bind = useAction(() => {
    if (path === null) throw new Error('bind requested with no directory chosen');
    const trimmedName = name.trim();
    return window.devteam.bindProject({
      path,
      ...(providers.size > 0 ? { providers: Array.from(providers) } : {}),
      mode,
      // An empty field means "no name" — the fallback to the directory's basename lives at
      // render time (`displayName`), not here, so an empty string is never what gets
      // stored. See `BindRequest.name`'s doc comment in `shared/api.ts`.
      ...(trimmedName !== '' ? { name: trimmedName } : {}),
    });
  });

  // ── a v2 install in the chosen directory ─────────────────────────────────────
  //
  // Asked as soon as a directory is chosen: `migrate`'s plan writes nothing, and it is the
  // one question that tells a v2 install (in either shape) from a fresh directory. Exit 2
  // is "no v2 install here" — the ordinary bind applies. A plan means the Bind button
  // would only be refused, so the dialog offers the migration instead.
  const [detection, setDetection] = useState<{
    readonly path: string;
    readonly result: OperationResult<MigrationPlan> | null;
  } | null>(null);
  const detectionFor = useRef<string | null>(null);
  const [reviewing, setReviewing] = useState(false);

  function migrateRequest(): MigrateRequest {
    if (path === null) throw new Error('migration requested with no directory chosen');
    const trimmedName = name.trim();
    return {
      path,
      ...(providers.size > 0 ? { providers: Array.from(providers) } : {}),
      mode,
      ...(trimmedName !== '' ? { name: trimmedName } : {}),
    };
  }
  // The reviewed plan is fetched with the options on screen, so what Migrate runs is what
  // the user just read.
  const review = useAction(() => window.devteam.planMigration(migrateRequest()));
  const migrate = useAction(() => window.devteam.applyMigration(migrateRequest()));

  function chooseDirectory() {
    void choose.run().then((choice) => {
      // `{ chosen: false }` is a dismissed picker, not an error — say nothing, change
      // nothing, leave any previously chosen path (and name) as it was.
      if (!choice.chosen) return;
      setPath(choice.path);
      setName(basename(choice.path));
      setReviewing(false);
      review.reset();
      migrate.reset();
      bind.reset();
      // Already bound: refused on the spot, so nothing is asked of the CLI.
      if (boundDirectory(choice.path, boundProjects) === undefined) void detect(choice.path);
    });
  }

  async function detect(chosen: string) {
    detectionFor.current = chosen;
    setDetection({ path: chosen, result: null });
    const result = await window.devteam
      .planMigration({ path: chosen })
      .catch((): OperationResult<MigrationPlan> => ({
        ok: false,
        kind: 'unavailable',
        message: t('projects.bind.detectFailed'),
        exitCode: null,
        command: 'devteam migrate',
        durationMs: 0,
      }));
    // A slower answer for a directory the user has since replaced is dropped.
    if (detectionFor.current === chosen) setDetection({ path: chosen, result });
  }

  function resetForm() {
    setPath(null);
    setName('');
    setProviders(new Set());
    setMode(RECOMMENDED_MODE);
    setDetection(null);
    detectionFor.current = null;
    setReviewing(false);
    choose.reset();
    bind.reset();
    review.reset();
    migrate.reset();
  }

  function close() {
    if (bind.state.phase === 'pending' || migrate.state.phase === 'pending') return;
    resetForm();
    onOpenChange(false);
  }

  // Reset on every **open**, not only on close: the parent can flip `open` without going
  // through `close()` above, and a dialog that stayed mounted with `bind.state.phase ===
  // 'done'` reopened still showing the last "Bound …" result instead of a fresh form. Keyed
  // on `open` alone: a reset is idempotent, so running it on an already-blank form (the
  // ordinary first-open case) costs nothing.
  useEffect(() => {
    if (open) {
      resetForm();
      if (repair !== undefined) {
        setPath(repair.path);
        setName(repair.name);
        void detect(repair.path);
      }
    }
    // Keyed on `open` alone, deliberately: `resetForm` is a fresh closure every render
    // and is not itself part of what should re-trigger this effect — see `UpgradeDialog`'s
    // identical `[open, projectId]` effect above for the same reasoning.
  }, [open]);

  const bound = bind.state.phase === 'done' && bind.state.result.ok ? bind.state.result.data : null;
  const boundName = name.trim() !== '' ? name.trim() : path !== null ? basename(path) : '';

  // A directory that is, or sits inside, a bound project. The CLI resolves a sub-directory to
  // its project root, so binding one would re-bind that project rather than add a new one.
  const alreadyBound = path !== null ? boundDirectory(path, boundProjects) : undefined;
  const detected = detection !== null && detection.path === path ? detection.result : null;
  const checking = path !== null && alreadyBound === undefined && detected === null;
  // exit 2 is the CLI's "no v2 install to migrate" — anything else that failed is a real
  // problem with this directory, and binding would fail on it too.
  const notV2 = detected !== null && !detected.ok && detected.exitCode === 2;
  const v2 = detected !== null && detected.ok ? detected.data : null;
  const detectionProblem = detected !== null && !detected.ok && !notV2 ? detected : null;
  const reviewed = review.state.phase === 'done' && review.state.result.ok ? review.state.result.data : null;
  const migrated = migrate.state.phase === 'done' && migrate.state.result.ok ? migrate.state.result.data : null;

  return (
    <Dialog open={open} onOpenChange={(next) => (next ? onOpenChange(true) : close())}>
      <DialogContent className="sm:max-w-xl">
        <DialogHeader>
          <DialogTitle>{repair !== undefined ? t('projects.bind.titleRepair', { name: repair.name }) : t('projects.bind.title')}</DialogTitle>
          <DialogDescription>
            {repair !== undefined
              ? t('projects.bind.descRepair')
              : t('projects.bind.desc')}
          </DialogDescription>
        </DialogHeader>

        {/* The body scrolls and the header and footer stay: the dialog never runs past the
            window, and Bind / Migrate is always on screen. */}
        <DialogBody>
        {bound !== null ? (
          <BindResultSummary report={bound} name={boundName} />
        ) : migrated !== null ? (
          <MigrationReportSummary report={migrated} name={boundName} />
        ) : reviewing ? (
          <div className="space-y-3">
            {review.state.phase !== 'done' ? <Loading what="devteam migrate (plan)" /> : null}
            {review.state.phase === 'done' && !review.state.result.ok ? <Problem problem={review.state.result} /> : null}
            {reviewed !== null ? <MigrationPlanSummary plan={reviewed} /> : null}
            {migrate.state.phase === 'done' && !migrate.state.result.ok ? <Problem problem={migrate.state.result} /> : null}
            {migrate.state.phase === 'done' ? <Notice result={migrate.state.result} /> : null}
          </div>
        ) : (
          <div className="space-y-4">
            {path === null ? (
              <div className="space-y-2">
                <Button type="button" variant="outline" size="sm" onClick={chooseDirectory}>
                  {t('projects.bind.choose')}
                </Button>
                <p className="font-mono text-xs text-muted-foreground">{t('projects.bind.none')}</p>
              </div>
            ) : (
              // Colour is never the only signal: the icon and the word "chosen" carry the
              // same fact for a colour-blind user, and both are in the accessible name a
              // screen reader announces — the border alone would tell neither. The change
              // control sits inside the box it changes, instead of a line of its own above it.
              <div
                className={cn(
                  'flex items-center gap-2 rounded-md border py-1.5 pr-1.5 pl-3 text-sm',
                  alreadyBound === undefined
                    ? 'border-green-600 bg-green-50 text-green-900 dark:border-green-500 dark:bg-green-950 dark:text-green-200'
                    : 'border-destructive bg-destructive/10 text-destructive',
                )}
              >
                {alreadyBound === undefined ? (
                  <CheckCircle2 className="size-4 shrink-0" aria-hidden="true" />
                ) : (
                  <AlertTriangle className="size-4 shrink-0" aria-hidden="true" />
                )}
                <span className="min-w-0 flex-1 truncate" title={path}>
                  {alreadyBound === undefined ? t('projects.bind.chosen') : t('projects.bind.alreadyBound')}
                  <span className="font-mono text-xs">{path}</span>
                </span>
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  className="h-7 shrink-0"
                  aria-label={t('projects.bind.chooseDifferentAria')}
                  onClick={chooseDirectory}
                >
                  {t('projects.bind.change')}
                </Button>
              </div>
            )}

            {alreadyBound !== undefined ? (
              <p role="alert" className="text-sm text-destructive">
                {isSameDirectory(alreadyBound.path, path ?? '', HOST_PLATFORM)
                  ? t('projects.bind.sameProject', { name: alreadyBound.name })
                  : t('projects.bind.inside', { name: alreadyBound.name })}{' '}
                {t('projects.bind.chooseDifferent')}
              </p>
            ) : null}
            {checking ? (
              <p className="text-xs text-muted-foreground" aria-live="polite">
                {t('projects.bind.checking')}
              </p>
            ) : null}
            {v2 !== null ? <V2Detected plan={v2} /> : null}
            {detectionProblem !== null ? <Problem problem={detectionProblem} /> : null}

            {/* Nothing but the picker until there is a directory to bind — providers and a
                mode asked for decisions about nothing yet. */}
            {path !== null && alreadyBound === undefined ? (
              <>
                <div className="grid gap-2">
                  <Label htmlFor="bind-project-name">{t('projects.bind.name')}</Label>
                  <Input
                    id="bind-project-name"
                    value={name}
                    onChange={(event) => setName(event.target.value)}
                    placeholder={basename(path)}
                  />
                  <p className="text-xs text-muted-foreground">
                    {t('projects.bind.nameNote')}
                  </p>
                </div>

                <fieldset className="space-y-2">
                  <legend className="text-sm font-medium">{t('projects.bind.providers')}</legend>
                  <p className="text-xs text-muted-foreground">{t('projects.bind.providersNote')}</p>
                  <div className="flex flex-wrap gap-x-5 gap-y-2">
                  {PROVIDERS.map((provider) => (
                    <div key={provider} className="flex items-center gap-2">
                      <Checkbox
                        id={`provider-${provider}`}
                        checked={providers.has(provider)}
                        onCheckedChange={(checked) => {
                          setProviders((current) => {
                            const next = new Set(current);
                            if (checked === true) next.add(provider);
                            else next.delete(provider);
                            return next;
                          });
                        }}
                      />
                      <Label htmlFor={`provider-${provider}`}>
                        <ProviderIcon provider={provider} decorative />
                        {providerChoiceLabel(provider)}
                      </Label>
                    </div>
                  ))}
                  </div>
                </fieldset>

                <fieldset className="space-y-2">
                  <legend id="bind-mode-legend" className="text-sm font-medium">
                    {t('projects.bind.mode')}
                  </legend>
                  <ModeChoice labelledBy="bind-mode-legend" idPrefix="mode" value={mode} onChange={setMode} />
                </fieldset>
              </>
            ) : null}

            {bind.state.phase === 'done' && !bind.state.result.ok ? <Problem problem={bind.state.result} /> : null}
            {bind.state.phase === 'done' ? <Notice result={bind.state.result} /> : null}
          </div>
        )}
        </DialogBody>

        <DialogFooter>
          {reviewing && migrated === null ? (
            <Button variant="outline" disabled={migrate.state.phase === 'pending'} onClick={() => setReviewing(false)}>
              {t('projects.bind.back')}
            </Button>
          ) : (
            <Button
              variant="outline"
              disabled={bind.state.phase === 'pending' || migrate.state.phase === 'pending'}
              onClick={close}
            >
              {bound || migrated ? t('projects.common.close') : t('projects.common.cancel')}
            </Button>
          )}
          {bound || migrated ? (
            <Button onClick={close}>{t('projects.common.done')}</Button>
          ) : v2 !== null && reviewing ? (
            <WriteButton
              command="migrate"
              environment={environment}
              tooltip={t('projects.bind.migrateTip')}
              disabled={reviewed === null || migrate.state.phase === 'pending'}
              onClick={() => {
                void migrate.run().then((result) => {
                  if (result.ok) onBound();
                });
              }}
            >
              {migrate.state.phase === 'pending' ? t('projects.bind.migrating') : t('projects.bind.migrate')}
            </WriteButton>
          ) : v2 !== null ? (
            <WriteButton
              command="migrate"
              environment={environment}
              tooltip={t('projects.bind.reviewTip')}
              onClick={() => {
                setReviewing(true);
                void review.run();
              }}
            >
              {t('projects.bind.review')}
            </WriteButton>
          ) : (
            <WriteButton
              command="bind"
              environment={environment}
              disabled={
                path === null ||
                alreadyBound !== undefined ||
                checking ||
                detectionProblem !== null ||
                bind.state.phase === 'pending'
              }
              onClick={() => {
                void bind.run().then((result) => {
                  if (!result.ok) return;
                  onBound();
                  // ADR-0060: the bind skips helper tools; they install as a step of their own.
                  void runToolsInstall();
                });
              }}
            >
              {bind.state.phase === 'pending' ? t('projects.bind.binding') : t('projects.bind.bind')}
            </WriteButton>
          )}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function v2Label(t: Translate, plan: { readonly layout: string; readonly install_dir: string }): string {
  if (plan.layout === 'root') return t('projects.migration.layoutRoot');
  if (plan.layout === 'pre-root') return t('projects.migration.layoutPreRoot');
  return t('projects.migration.layoutOther', { dir: plan.install_dir });
}

/** Shown as soon as the chosen directory turns out to hold a v2 install. */
function V2Detected({ plan }: { plan: MigrationPlan }) {
  const t = useT();
  return (
    <Alert>
      <AlertTriangle aria-hidden="true" />
      <AlertTitle>{t('projects.migration.foundTitle')}</AlertTitle>
      <AlertDescription>
        {/* Two lines at most (reuse guideline `app_support_copy`): what happens, what to do.
            The quarantine, the kept memory and the untracked paths are itemised in the plan. */}
        <p>
          {t('projects.migration.foundBody', { label: v2Label(t, plan) })}
        </p>
      </AlertDescription>
    </Alert>
  );
}

/** A long path list, collapsed: a v2 install commits one link per skill. */
function PathList({ title, paths }: { title: string; paths: readonly string[] }) {
  if (paths.length === 0) return null;
  return (
    <details>
      <summary className="cursor-pointer font-medium">
        {title} ({paths.length})
      </summary>
      <ul className="mt-1 max-h-40 list-inside list-disc overflow-y-auto font-mono text-xs text-muted-foreground">
        {paths.map((path) => (
          <li key={path}>{path}</li>
        ))}
      </ul>
    </details>
  );
}

function MigrationPlanSummary({ plan }: { plan: MigrationPlan }) {
  const t = useT();
  const untrack = [...plan.git_tracked, ...plan.git_tracked_artifacts];
  return (
    <div className="space-y-2 text-sm">
      <p>
        {t('projects.migration.planLine', { label: v2Label(t, plan), providers: plan.providers.join(', ') || t('projects.migration.detected'), mode: plan.mode })}
      </p>
      <div>
        <p className="font-medium">{t('projects.migration.does')}</p>
        <ul className="list-inside list-disc text-xs text-muted-foreground">
          {plan.actions.map((action, index) => (
            <li key={index}>{action}</li>
          ))}
        </ul>
      </div>
      <PathList title={t('projects.migration.leavesIndex')} paths={untrack} />
    </div>
  );
}

/**
 * What the migration did, and what is left for the user: one commit. The untracked paths
 * are the whole reason this is its own summary — they are staged deletions in `git status`,
 * and a user who did not expect them would think something went wrong.
 */
function MigrationReportSummary({ report, name }: { report: MigrationReport; name: string }) {
  const t = useT();
  return (
    <div className="space-y-2 text-sm">
      <div className="flex items-center gap-2 text-green-700 dark:text-green-400">
        <CheckCircle2 className="size-4 shrink-0" aria-hidden="true" />
        <p className="font-medium">
          {t('projects.migration.done', { name, version: report.version })}
        </p>
      </div>
      {report.quarantine_dir !== null ? (
        <p>
          {t('projects.migration.oldIn')} <span className="font-mono text-xs">{report.quarantine_dir}</span>.
        </p>
      ) : null}
      {report.memory_moved.map((move) => (
        <p key={move.from}>
          {t('projects.migration.memoryKept')} <span className="font-mono text-xs">{move.from}</span> →{' '}
          <span className="font-mono text-xs">{move.to}</span>
          {t('projects.migration.memoryAfter')}
        </p>
      ))}
      {report.context_paths_added.length > 0 ? (
        <p>
          {t('projects.migration.agentsRead')} <span className="font-mono text-xs">{report.context_paths_added.join(', ')}</span>.
        </p>
      ) : null}
      {report.untracked.length > 0 ? (
        <p>
          {t(report.untracked.length === 1 ? 'projects.migration.untrackedOne' : 'projects.migration.untrackedMany', { count: report.untracked.length })}{' '}
          <code className="font-mono text-xs">git status</code> {t('projects.migration.andCommit')}
        </p>
      ) : null}
      {report.untrack_problem !== null ? (
        <p className="text-amber-700 dark:text-amber-400">{t('projects.migration.untrackProblem', { problem: report.untrack_problem })}</p>
      ) : null}
      <PathList title={t('projects.migration.removedIndex')} paths={report.untracked} />
    </div>
  );
}

/**
 * `merged_project_files` is repeated here in plain language, not just listed: a bind that
 * silently dirties the working tree is discovered days later from `git status`.
 */
/**
 * What `bind` adopted from a v2 `preferences.json`. Worth a line of its own: those values
 * had silently stopped applying, and the file the user may remember editing is now gone
 * from the project — the sentence says where it went.
 */
function PreferencesImportSummary({ report }: { report: PreferencesImport }) {
  const t = useT();
  if (report.problem !== null) {
    return (
      <p className="text-amber-700 dark:text-amber-400">
        {t('projects.prefsImport.before')} <span className="font-mono text-xs">{report.source}</span>{' '}
        {t('projects.prefsImport.after', { problem: report.problem })}
      </p>
    );
  }
  const count = report.imported.length;
  return (
    <div className="space-y-1">
      <p>
        {count === 0
          ? t('projects.prefsImport.none')
          : t(count === 1 ? 'projects.prefsImport.one' : 'projects.prefsImport.many', { count })}{' '}
        {t('projects.prefsImport.moved')}
      </p>
      {report.conflicts.length > 0 ? (
        <p className="text-xs text-muted-foreground">
          {t('projects.prefsImport.kept')} <span className="font-mono">{report.conflicts.join(', ')}</span>.
        </p>
      ) : null}
      {report.ignored.length > 0 ? (
        <p className="text-xs text-muted-foreground">
          {t('projects.prefsImport.ignored')} <span className="font-mono">{report.ignored.map((item) => `${item.key} (${item.reason})`).join(', ')}</span>.
        </p>
      ) : null}
    </div>
  );
}

function BindResultSummary({ report, name }: { report: BindReport | null; name: string }) {
  const t = useT();
  if (report === null) return null;
  return (
    <div className="space-y-2 text-sm">
      <p>
        <strong className="font-semibold">{name}</strong>
        {t('projects.bindResult.tail', { version: report.version, mode: report.mode })}
      </p>
      {report.preferences_import != null ? <PreferencesImportSummary report={report.preferences_import} /> : null}
      {report.merged_project_files.length > 0 ? (
        <div>
          <p className="font-medium">
            {t('projects.bindResult.merged')}
          </p>
          <ul className="list-inside list-disc font-mono text-xs text-muted-foreground">
            {report.merged_project_files.map((path) => (
              <li key={path}>{path}</li>
            ))}
          </ul>
        </div>
      ) : null}
    </div>
  );
}
