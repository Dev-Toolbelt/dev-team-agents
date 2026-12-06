import { Suspense, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { CheckCircle2, Info, RotateCcw, Undo2 } from 'lucide-react';

import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { RadioGroup, RadioGroupItem } from '@/components/ui/radio-group';
import { Switch } from '@/components/ui/switch';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { Hint } from '@/components/ui/tooltip';
import { cn } from '@/lib/utils';
import { ErrorBoundary, lazyScreen } from '../ErrorBoundary.js';
import { SaveBar } from '../SaveBar.js';
import { SELECT_CLASS } from '../formStyles.js';
import { Loading, LoadingScreen, Problem } from '../Problem.js';
import { PinDialog, UnbindDialog } from './ProjectDialogs.js';
import { HealthCheckButton, HealthCheckResult, useProjectHealthCheck } from './ProjectHealthCheck.js';
import { ProjectIntegrations } from './ProjectIntegrations.js';
import { EditableProjectTitle } from './EditableProjectTitle.js';
import { basename } from './ProjectRow.js';
import { ProjectPath } from './ProjectPath.js';
import { ProjectPlugins } from './ProjectPlugins.js';
import { ProjectDockerEnvironment } from './ProjectDockerEnvironment.js';
import { ProjectGit } from './ProjectGit.js';
import { ProjectRunOutputs, type LibraryFocus, type OutputRunRef } from './ProjectRunOutputs.js';
import { useRunOutputs } from './useRunOutputs.js';
import { toastInfo } from '../toasts.js';
import { ProjectCredentials } from '../credentials/ProjectCredentials.js';
import { useAction, useOperation } from '../useOperation.js';
import { isWithheld, type Withheld } from '../writeActionGating.js';
import { BackNav } from '../BackNav.js';
import { bindModeDescription, bindModeLabel } from '../bindModes.js';
import { useOnDeactivate } from '../useOnDeactivate.js';
import { WriteButton } from '../WriteButton.js';
import {
  BOOLEAN_SELECT_KEYS,
  FIELD_BY_KEY,
  FIELDS,
  INERT_KEYS,
  RETIRED_KEYS,
  GROUPS,
  crossFieldErrors,
  formatInteger,
  parseDraft,
  sameValue,
  type DraftInput,
  type Field,
  type GroupId,
} from '../preferences/schema.js';
import type {
  EnvironmentReport,
  PreferenceChange,
  PreferenceOrigin,
  PreferenceUpdateReport,
  PreferenceValue,
  ProjectPreferencesView,
  ProjectRecord,
} from '../../shared/api.js';
import { formatNumber, regionalLocale } from '../i18n/format.js';
import { useAppLanguage, useT } from '../i18n/LanguageProvider.js';
import type { Translate } from '../../shared/i18n/index.js';

/** The CLI subcommand the save runs — what `EnvironmentReport.withheld` is keyed by. */
const SAVE_COMMAND = 'prefs set';

type Drafts = Readonly<Record<string, DraftInput>>;

/** One field's state, derived on every render from the loaded values plus the draft. */
interface FieldState {
  readonly original: unknown;
  readonly origin: PreferenceOrigin | undefined;
  /** What a reset falls back to — the cascade without the project layer. `undefined` when unknown. */
  readonly inherited: unknown;
  readonly draft: DraftInput | undefined;
  readonly resetPending: boolean;
  /** The value the field would have after saving, or `undefined` while it cannot be known. */
  readonly effective: unknown;
  /**
   * What the control shows. Separate from `effective` because `null` is a real value here —
   * "Ask on first use", "Auto-detect" — and `effective ?? original` read it as absent, so
   * choosing it snapped the control back to the old value while the save would send `null`.
   */
  readonly display: unknown;
  readonly error: string | null;
  /** The error comes from a rule spanning two fields, not from this field's own input. */
  readonly crossError: boolean;
  readonly changed: boolean;
}

/** A just-saved batch, waiting for the reload that proves it landed. */
interface AwaitingReload {
  readonly written: ReadonlySet<string>;
  readonly before: ProjectPreferencesView;
}

const SETTINGS_TABS = ['metrics', 'preferences', 'plugins', 'integrations', 'credentials', 'docker', 'git', 'library'] as const;
type SettingsTab = (typeof SETTINGS_TABS)[number];

const ProjectMetrics = lazyScreen(() => import('./ProjectMetrics.js').then((module) => module.ProjectMetrics));

function isSettingsTab(value: string): value is SettingsTab {
  return (SETTINGS_TABS as readonly string[]).includes(value);
}

/**
 * Every preference of one bound project, grouped and validated, written to **that
 * project's layer only** (`prefs set --scope project`).
 *
 * Edits are staged, not written per keystroke: each write is a CLI process that also
 * re-materialises `resolved/preferences.json`, and a half-applied form is harder to reason
 * about than an explicit Save. A failed save stops at the failing key and says which keys
 * were written before it — the batch is not a transaction and the screen does not pretend
 * otherwise.
 */
export function ProjectSettings({
  project,
  name,
  environment,
  active,
  onBack,
  onDismiss,
  onChanged,
  onUnbound,
  onOpenIntegrations,
  integrationsNonce = 0,
  storedName,
  onRenamed,
  healthCheckNonce = 0,
  onHealthCheckConsumed,
  onOpenRun,
  libraryRequest,
  onLibraryRequestHandled,
}: {
  project: ProjectRecord;
  name: string;
  /** The app's own name for this project, absent when it shows the folder's name. */
  storedName?: string | undefined;
  /** The name was set or reset; the caller's name map is now stale. */
  onRenamed?: ((projectId: string, name: string | undefined) => void) | undefined;
  environment: EnvironmentReport | null;
  /** Whether the tab holding this screen is the visible one; it stays mounted while hidden. */
  active: boolean;
  onBack: () => void;
  /**
   * The app switched to another tab while nothing here was unsaved or running: close this
   * screen quietly, so the tab reopens on the list. Not `onBack`, which also moves focus —
   * into a tab that is no longer on show.
   */
  onDismiss?: (() => void) | undefined;
  /** A pin was set or released: the list's record for this project is now stale. */
  onChanged: () => void;
  /** The project was unbound and its dialog dismissed: leave this screen and refresh the list. */
  onUnbound: () => void;
  /** The Integrations tab's "connect" hint: switch the app to its top-level Integrations tab. */
  onOpenIntegrations?: (() => void) | undefined;
  /** Bumped when an account write made the account readouts in the Integrations tab stale. */
  integrationsNonce?: number;
  /** Above zero, and new: a notification click asked to run the health check (ADR-0078). */
  healthCheckNonce?: number;
  /** The health check request was taken; the caller drops it so a later visit does not rerun it. */
  onHealthCheckConsumed?: (() => void) | undefined;
  /** A run link in the Library tab: the shell opens that run's detail on the Runs screen. */
  onOpenRun?: ((ref: OutputRunRef) => void) | undefined;
  /** A run detail's "View in the project library": a new `token` opens the Library tab, scrolled to the run's files. */
  libraryRequest?: LibraryFocus | undefined;
  /** The request was taken (the tab opened, or the project has no files): the caller drops it. */
  onLibraryRequestHandled?: (() => void) | undefined;
}) {
  const t = useT();
  const [dialog, setDialog] = useState<'pin' | 'unbind' | null>(null);
  const projectId = project.project_id;
  const healthCheck = useProjectHealthCheck(projectId, healthCheckNonce, onHealthCheckConsumed ?? (() => undefined), environment);
  const { state, refreshing, reload } = useOperation(() => window.devteam.projectPreferences(projectId), [projectId]);
  const [drafts, setDrafts] = useState<Drafts>({});
  const [resets, setResets] = useState<ReadonlySet<string>>(new Set());
  const [confirmLeave, setConfirmLeave] = useState(false);
  const [tab, setTab] = useState<SettingsTab>('metrics');
  // The Plugins tab loads (and runs each plugin's status script) on first visit, then stays
  // mounted so switching tabs never discards a half-edited config form.
  const [pluginsVisited, setPluginsVisited] = useState(false);
  const [pluginDirty, setPluginDirty] = useState(0);
  const onPluginDirty = useCallback((count: number) => setPluginDirty(count), []);
  const [pluginRunning, setPluginRunning] = useState(0);
  const onPluginRunning = useCallback((count: number) => setPluginRunning(count), []);
  const [integrationsVisited, setIntegrationsVisited] = useState(false);
  const [integrationDirty, setIntegrationDirty] = useState(0);
  const onIntegrationDirty = useCallback((count: number) => setIntegrationDirty(count), []);
  const [integrationRunning, setIntegrationRunning] = useState(0);
  const onIntegrationRunning = useCallback((count: number) => setIntegrationRunning(count), []);
  const [credentialsVisited, setCredentialsVisited] = useState(false);
  const [credentialsDirty, setCredentialsDirty] = useState(0);
  const onCredentialsDirty = useCallback((count: number) => setCredentialsDirty(count), []);
  const [credentialsRunning, setCredentialsRunning] = useState(0);
  const onCredentialsRunning = useCallback((count: number) => setCredentialsRunning(count), []);
  // The Docker tab holds no draft: it is kept mounted for the last result and the logs panel.
  const [dockerVisited, setDockerVisited] = useState(false);
  // The Git tab (ADR-0082) is read-only: no draft, no running action. It stays mounted for the viewed worktree and sub-tab.
  const [gitVisited, setGitVisited] = useState(false);
  const [libraryVisited, setLibraryVisited] = useState(false);
  const [libraryFocus, setLibraryFocus] = useState<LibraryFocus | null>(null);
  const outputs = useRunOutputs(project);
  const libraryShown = outputs.state.phase === 'ready' || tab === 'library';
  const handledRequest = useRef(0);
  useEffect(() => {
    if (libraryRequest === undefined || libraryRequest.token === handledRequest.current) return;
    // Still reading: the tab opens on its own "Reading the files" line for this navigation only.
    if (outputs.state.phase === 'none') {
      handledRequest.current = libraryRequest.token;
      toastInfo(t('projects.runOutputs.emptyRedirect'), 'library-empty');
      setTab('metrics');
      onLibraryRequestHandled?.();
      return;
    }
    setTab('library');
    setLibraryVisited(true);
    if (outputs.state.phase === 'ready') {
      handledRequest.current = libraryRequest.token;
      setLibraryFocus(libraryRequest);
      onLibraryRequestHandled?.();
    }
  }, [libraryRequest, outputs.state.phase, t]);
  useEffect(() => {
    // The Library tab went away (the files are gone): do not stay on a panel with no trigger.
    if (tab === 'library' && outputs.state.phase === 'none') setTab('metrics');
  }, [tab, outputs.state.phase]);
  /** Set by a worktree's Docker icon in the Git tab; the Docker tab scrolls to that group. A new `token` asks again for the same path. */
  const [focusWorktree, setFocusWorktree] = useState<{ readonly path: string; readonly token: number } | null>(null);
  const openDockerFor = useCallback((path: string) => {
    setDockerVisited(true);
    setTab('docker');
    setFocusWorktree((previous) => ({ path, token: (previous?.token ?? 0) + 1 }));
  }, []);
  const [dockerRunning, setDockerRunning] = useState(0);
  const onDockerRunning = useCallback((count: number) => setDockerRunning(count), []);
  const [saved, setSaved] = useState<PreferenceUpdateReport | null>(null);
  const [awaiting, setAwaiting] = useState<AwaitingReload | null>(null);
  const headingRef = useRef<HTMLHeadingElement>(null);
  const save = useAction((changes: readonly PreferenceChange[]) =>
    window.devteam.updateProjectPreferences(projectId, changes),
  );

  const loaded = state.phase === 'done' && state.result.ok ? state.result.data : null;

  // Focus moves to the screen that just replaced the list, or a keyboard user is left on <body>.
  useEffect(() => {
    headingRef.current?.focus();
  }, []);

  // The section the user is reading, highlighted in the side nav: the last one whose top
  // has scrolled past a line near the top of the viewport, or the last one at the bottom
  // of the page (a short final section never reaches that line). Listened for in the
  // capture phase because the scrolling element is an ancestor, not the window.
  const [activeSection, setActiveSection] = useState<string>(GROUPS[0]?.id ?? '');
  //
  // Not computed while the Preferences panel is hidden (Plugins tab, or the whole Projects
  // tab in the background): every section is `display: none` then, all tops read 0, and the
  // last group would be highlighted. Re-running on activation recomputes from real layout.
  const spyActive = tab === 'preferences' && active;
  useEffect(() => {
    if (!spyActive) return;
    const update = () => {
      const sections = GROUPS.map((group) => document.getElementById(`settings-${group.id}`)).filter(
        (element): element is HTMLElement => element !== null,
      );
      if (sections.length === 0) return;
      const scroller = sections[0]!.closest('main') ?? document.scrollingElement ?? null;
      // "At the bottom" only means something when there is anything to scroll.
      const atBottom =
        scroller != null &&
        scroller.scrollHeight > scroller.clientHeight &&
        scroller.scrollTop + scroller.clientHeight >= scroller.scrollHeight - 2;
      const current = atBottom
        ? sections[sections.length - 1]!
        : (sections.filter((section) => section.getBoundingClientRect().top <= 140).pop() ?? sections[0]!);
      setActiveSection(current.id.replace(/^settings-/, ''));
    };
    update();
    document.addEventListener('scroll', update, { capture: true, passive: true });
    return () => document.removeEventListener('scroll', update, { capture: true });
  }, [loaded !== null, spyActive]);

  // A saved draft is dropped only once the reload has brought the value back from the CLI,
  // so the form never flashes the old value between the save and the reload.
  useEffect(() => {
    if (awaiting === null || loaded === null || loaded === awaiting.before) return;
    setDrafts((previous) => Object.fromEntries(Object.entries(previous).filter(([key]) => !awaiting.written.has(key))));
    setResets((previous) => new Set([...previous].filter((key) => !awaiting.written.has(key))));
    setAwaiting(null);
  }, [loaded, awaiting]);

  const labelOf = (key: string): string => {
    const known = FIELD_BY_KEY.get(key);
    return known === undefined ? key : t(known.label);
  };

  const fieldStates = useMemo(() => {
    const states = new Map<string, FieldState>();
    if (loaded === null) return states;
    const effective: Record<string, PreferenceValue | undefined> = {};
    for (const field of FIELDS) {
      if (!(field.key in loaded.values)) continue;
      const original = loaded.values[field.key];
      const inherited = loaded.inherited !== null && field.key in loaded.inherited ? loaded.inherited[field.key] : undefined;
      const draft = drafts[field.key];
      const resetPending = resets.has(field.key);
      let value: unknown = original;
      let display: unknown = original;
      let error: string | null = null;
      if (resetPending) {
        value = inherited;
        display = inherited === undefined ? original : inherited;
      } else if (draft !== undefined) {
        const parsed = parseDraft(field, draft, t);
        if (parsed.ok) {
          value = parsed.value;
          display = parsed.value;
        } else {
          value = undefined;
          error = parsed.error;
        }
      }
      effective[field.key] = value as PreferenceValue | undefined;
      states.set(field.key, {
        original,
        origin: loaded.origin[field.key],
        inherited,
        draft,
        resetPending,
        effective: value,
        display,
        error,
        crossError: false,
        changed: resetPending || (draft !== undefined && (error !== null || !sameValue(value, original))),
      });
    }
    const cross = crossFieldErrors(effective, t);
    for (const [key, message] of Object.entries(cross)) {
      const current = states.get(key);
      if (current !== undefined && current.error === null) states.set(key, { ...current, error: message, crossError: true });
    }
    return states;
  }, [loaded, drafts, resets, t]);

  const changes: PreferenceChange[] = [];
  let invalid = 0;
  for (const [key, field] of fieldStates) {
    if (!field.changed) continue;
    if (field.resetPending) changes.push({ key, action: 'unset' });
    else if (field.error !== null) invalid += 1;
    else changes.push({ key, action: 'set', value: field.effective as PreferenceValue });
  }
  // A cross-field error blocks the save only when this batch touches the pair: a pair that
  // was already invalid in the store (set from the CLI) must not hold unrelated edits hostage.
  const crossPairChanged = [...fieldStates.values()].some((field) => field.crossError && field.changed);
  const blockingErrors = [...fieldStates.values()].filter(
    (field) => field.error !== null && (!field.crossError || crossPairChanged || field.changed),
  ).length;
  const dirtyCount = changes.length + invalid;
  const dirty = dirtyCount > 0;

  const gate: Withheld =
    environment === null
      ? { withheld: true, reason: t('projects.settings.gateStarting') }
      : isWithheld(environment.withheld, SAVE_COMMAND);
  // Busy until the reload lands, not only while the CLI runs: the form is disabled for the
  // whole window, so an edit made in it cannot be dropped along with the saved drafts.
  const busy = save.state.phase === 'pending' || awaiting !== null;
  const canSave = dirty && blockingErrors === 0 && !gate.withheld && !busy;

  function setDraft(key: string, input: DraftInput) {
    setSaved(null);
    setDrafts((previous) => ({ ...previous, [key]: input }));
    setResets((previous) => {
      if (!previous.has(key)) return previous;
      const next = new Set(previous);
      next.delete(key);
      return next;
    });
  }

  function undo(key: string) {
    setDrafts((previous) => Object.fromEntries(Object.entries(previous).filter(([name]) => name !== key)));
    setResets((previous) => {
      const next = new Set(previous);
      next.delete(key);
      return next;
    });
  }

  function markReset(key: string) {
    setSaved(null);
    undo(key);
    setResets((previous) => new Set(previous).add(key));
  }

  function discard() {
    setDrafts({});
    setResets(new Set());
    save.reset();
  }

  async function runSave() {
    if (!canSave || loaded === null) return;
    const before = loaded;
    const result = await save.run(changes);
    if (!result.ok) return;
    setSaved(result.data.failed === null ? result.data : null);
    setAwaiting({ written: new Set(result.data.applied.map((change) => change.key)), before });
    reload();
  }

  // ⌘S / Ctrl+S saves, the shortcut every settings form on the platform honours — but only
  // while this screen is the one on show. It stays mounted behind another tab, and a
  // listener on `window` would otherwise save from the Catalog. Read through refs so the
  // listener is attached once and still sees this render's state.
  const saveShortcut = useRef(runSave);
  saveShortcut.current = runSave;
  const shortcutLive = useRef(false);
  shortcutLive.current = active && !confirmLeave && tab === 'preferences';
  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      if (!shortcutLive.current) return;
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 's') {
        event.preventDefault();
        void saveShortcut.current();
      }
    }
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

  const unsavedTotal = dirtyCount + pluginDirty + integrationDirty + credentialsDirty;
  const runningTotal = pluginRunning + integrationRunning + credentialsRunning + dockerRunning;

  // Same rule as the back button: what would make it ask keeps the screen open instead.
  useOnDeactivate(active, () => {
    if (unsavedTotal === 0 && runningTotal === 0) onDismiss?.();
  });

  function requestBack() {
    if (unsavedTotal > 0 || runningTotal > 0) setConfirmLeave(true);
    else onBack();
  }

  const status =
    blockingErrors > 0
      ? t(blockingErrors === 1 ? 'projects.settings.needFixingOne' : 'projects.settings.needFixingMany', { count: blockingErrors })
      : dirty
        ? t(dirtyCount === 1 ? 'projects.settings.unsavedOne' : 'projects.settings.unsavedMany', { count: dirtyCount })
        : '';

  const header = (
    <header className="space-y-3">
      <BackNav to={t('projects.settings.back')} onBack={requestBack} />
      <div className="flex flex-wrap items-baseline justify-between gap-3">
        <div className="min-w-0">
          <EditableProjectTitle
            projectId={projectId}
            folderName={basename(project.path)}
            storedName={storedName}
            onRenamed={onRenamed ?? (() => undefined)}
            headingId="settings-heading"
            headingRef={headingRef}
            suffix={<span className="font-normal text-muted-foreground">{t('projects.settings.suffix')}</span>}
          />
          <ProjectPath projectId={projectId} path={project.path} />
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {project.mode != null ? (
            <Hint content={bindModeDescription(project.mode) || bindModeLabel(project.mode)}>
              <Badge
                variant="outline"
                aria-label={[t('projects.settings.bindModeAria', { label: bindModeLabel(project.mode) }), bindModeDescription(project.mode)].filter(Boolean).join(': ')}
              >
                {t('projects.settings.bindBadge', { label: bindModeLabel(project.mode) })}
              </Badge>
            </Hint>
          ) : null}
          {loaded !== null ? <Badge variant="outline">{t('projects.settings.harness', { version: loaded.version })}</Badge> : null}
          <HealthCheckButton running={healthCheck.running} environment={environment} onRun={healthCheck.run} />
          <WriteButton
            command="pin"
            environment={environment}
            variant="outline"
            size="sm"
            tooltip={t('projects.settings.pinTip')}
            onClick={() => setDialog('pin')}
          >
            {t('projects.settings.pin')}
          </WriteButton>
          <WriteButton
            command="unbind"
            environment={environment}
            variant="destructive"
            size="sm"
            tooltip={t('projects.settings.unbindTip')}
            onClick={() => setDialog('unbind')}
          >
            {t('projects.settings.unbind')}
          </WriteButton>
        </div>
      </div>
      <HealthCheckResult running={healthCheck.running} result={healthCheck.result} />
    </header>
  );

  const problem = state.phase === 'done' && !state.result.ok ? state.result : null;
  const others = (loaded === null ? [] : Object.keys(loaded.values))
    .filter((key) => !FIELD_BY_KEY.has(key) && !RETIRED_KEYS.has(key) && !INERT_KEYS.has(key) && !key.startsWith('_'))
    .sort();
  const groups = GROUPS.map((group) => ({
    group,
    fields: FIELDS.filter((field) => field.group === group.id && field.hidden !== true && fieldStates.has(field.key)),
  })).filter((entry) => entry.fields.length > 0);
  const changedIn = (id: GroupId) =>
    FIELDS.filter((field) => field.group === id && fieldStates.get(field.key)?.changed === true).length;

  const lastSave = save.state.phase === 'done' ? save.state.result : null;

  return (
    <section aria-labelledby="settings-heading" className="space-y-5">
      {header}

      <Tabs
        value={tab}
        onValueChange={(next) => {
          if (!isSettingsTab(next)) return;
          setTab(next);
          if (next === 'plugins') setPluginsVisited(true);
          if (next === 'integrations') setIntegrationsVisited(true);
          if (next === 'credentials') setCredentialsVisited(true);
          if (next === 'docker') setDockerVisited(true);
          if (next === 'git') setGitVisited(true);
          if (next === 'library') setLibraryVisited(true);
        }}
      >
        <TabsList aria-label={t('projects.settings.tabsAria')}>
          <TabsTrigger value="metrics">{t('projects.settings.tabMetrics')}</TabsTrigger>
          <TabsTrigger value="preferences">
            {t('projects.settings.tabPreferences')}
            <TabCount count={dirtyCount} />
          </TabsTrigger>
          <TabsTrigger value="plugins">
            {t('projects.settings.tabPlugins')}
            <TabCount count={pluginDirty} />
          </TabsTrigger>
          <TabsTrigger value="integrations">
            {t('projects.settings.tabIntegrations')}
            <TabCount count={integrationDirty} />
          </TabsTrigger>
          <TabsTrigger value="credentials">
            {t('projects.settings.tabCredentials')}
            <TabCount count={credentialsDirty} />
          </TabsTrigger>
          <TabsTrigger value="docker">Docker</TabsTrigger>
          <TabsTrigger value="git">Git</TabsTrigger>
          {libraryShown ? <TabsTrigger value="library">{t('projects.settings.tabLibrary')}</TabsTrigger> : null}
        </TabsList>

        {/* Both panels stay mounted (`forceMount`) so switching tabs keeps every draft. */}
        <TabsContent value="metrics" forceMount className="mt-3 space-y-5 data-[state=inactive]:hidden">
          <ErrorBoundary label={t('projects.settings.metricsBoundary')}>
            <Suspense fallback={<LoadingScreen what="the project metrics dashboard" />}>
              <ProjectMetrics projectId={projectId} active={active && tab === 'metrics'} />
            </Suspense>
          </ErrorBoundary>
        </TabsContent>
        <TabsContent value="preferences" forceMount className="mt-3 space-y-5 data-[state=inactive]:hidden">
          {/* Mounted for the screen's whole life, so a change of text is announced; a region
              created together with its text is often missed by screen readers. */}
          <p aria-live="polite" className="sr-only">
            {busy ? t('projects.settings.saving') : refreshing ? t('projects.settings.reloading') : status}
          </p>


          {state.phase === 'loading' ? <Loading what="devteam prefs list" /> : null}
          {problem !== null ? (
            <div className="space-y-4">
              <Problem problem={problem} />
              <Button variant="outline" size="sm" onClick={reload}>
                {t('projects.common.tryAgain')}
              </Button>
            </div>
          ) : null}

          {loaded !== null ? (
            <>
              {gate.withheld ? (
                <Alert>
                  <Info />
                  <AlertTitle>{t('projects.settings.gateTitle')}</AlertTitle>
                  <AlertDescription>{t('projects.settings.gateBody', { reason: gate.reason })}</AlertDescription>
                </Alert>
              ) : null}

              {saved !== null ? (
                <div
                  role="status"
                  className="flex items-center gap-2 rounded-md border border-green-600 bg-green-50 px-3 py-2 text-sm text-green-900 dark:border-green-500 dark:bg-green-950 dark:text-green-200"
                >
                  <CheckCircle2 className="size-4 shrink-0" aria-hidden="true" />
                  {t(saved.applied.length === 1 ? 'projects.settings.savedOne' : 'projects.settings.savedMany', { count: saved.applied.length })}
                </div>
              ) : null}
              {lastSave !== null && !lastSave.ok ? <Problem problem={lastSave} /> : null}
              {lastSave !== null && lastSave.ok && lastSave.data.failed !== null ? (
                <div className="space-y-2">
                  <p className="text-sm">
                    {lastSave.data.applied.length === 0
                      ? t('projects.settings.nothingSaved')
                      : t(lastSave.data.applied.length === 1 ? 'projects.settings.partialOne' : 'projects.settings.partialMany', {
                          count: lastSave.data.applied.length,
                          list: lastSave.data.applied.map((change) => labelOf(change.key)).join(', '),
                        })}{' '}
                    <span className="font-medium">
                      {labelOf(lastSave.data.failed.change.key)}
                    </span>{' '}
                    {t('projects.settings.andAfter')}
                  </p>
                  <Problem problem={lastSave.data.failed.problem} />
                </div>
              ) : null}

              <div className="grid gap-6 lg:grid-cols-[11rem_minmax(0,1fr)]">
                <nav aria-label={t('projects.settings.sectionsNav')} className="hidden lg:block">
                  <ul className="sticky top-0 space-y-1 text-sm">
                    {groups.map(({ group }) => {
                      const count = changedIn(group.id);
                      return (
                        <li key={group.id}>
                          <a
                            href={`#settings-${group.id}`}
                            aria-current={activeSection === group.id ? 'location' : undefined}
                            onClick={(event) => {
                              event.preventDefault();
                              setActiveSection(group.id);
                              document.getElementById(`settings-${group.id}`)?.scrollIntoView({ behavior: 'smooth', block: 'start' });
                            }}
                            className={cn(
                              'flex items-center justify-between rounded-md border-l-2 px-2 py-1.5 hover:bg-accent hover:text-accent-foreground',
                              activeSection === group.id
                                ? 'border-primary bg-accent font-medium text-foreground'
                                : 'border-transparent text-muted-foreground',
                            )}
                          >
                            {t(group.title)}
                            {count > 0 ? (
                              <span className="rounded-full bg-primary px-1.5 text-xs font-medium text-primary-foreground">
                                <span className="sr-only">{t('projects.settings.changedSr')}</span>
                                {count}
                              </span>
                            ) : null}
                          </a>
                        </li>
                      );
                    })}
                  </ul>
                </nav>

                {/* Disabled while a save is in flight and until its reload lands — see `busy`. */}
                <fieldset disabled={busy} aria-busy={busy} className="min-w-0 space-y-6">
                  {groups.map(({ group, fields }) => (
                    <section
                      key={group.id}
                      id={`settings-${group.id}`}
                      aria-labelledby={`settings-${group.id}-title`}
                      className="scroll-mt-4 rounded-xl border bg-card text-card-foreground shadow-sm"
                    >
                      <header className="rounded-t-xl border-b bg-muted/40 px-5 py-4">
                        <h3 id={`settings-${group.id}-title`} className="text-base font-semibold tracking-tight">
                          {t(group.title)}
                        </h3>
                        <p className="text-sm text-muted-foreground">{t(group.description)}</p>
                      </header>
                      <div className="divide-y px-5">
                        {fields.map((field) => {
                          const fieldState = fieldStates.get(field.key) as FieldState;
                          const dependency = field.dependsOn;
                          const dimmed =
                            dependency !== undefined && fieldStates.get(dependency.key)?.effective === false;
                          return (
                            <div key={field.key}>
                              <FieldRow
                                field={field}
                                state={fieldState}
                                dimmed={dimmed}
                                onDraft={(input) => setDraft(field.key, input)}
                                onUndo={() => undo(field.key)}
                                onReset={() => markReset(field.key)}
                              />
                              {/* Right under the pair it draws, not at the end of the group. */}
                              {field.key === 'context_window_percent_limit' ? <ContextMeter states={fieldStates} /> : null}
                            </div>
                          );
                        })}
                      </div>
                    </section>
                  ))}

                  {others.length > 0 ? (
                    <section
                      aria-labelledby="settings-other-title"
                      className="rounded-xl border bg-card text-card-foreground shadow-sm"
                    >
                      <header className="rounded-t-xl border-b bg-muted/40 px-5 py-4">
                        <h3 id="settings-other-title" className="text-base font-semibold tracking-tight">
                          {t('projects.settings.other')}
                        </h3>
                        <p className="text-sm text-muted-foreground">
                          {t('projects.settings.otherBody')}{' '}
                          <code className="font-mono text-xs">devteam prefs set</code>.
                        </p>
                      </header>
                      <dl className="divide-y px-5">
                        {others.map((key) => (
                          <div key={key} className="flex flex-wrap items-center justify-between gap-2 py-3">
                            <dt className="flex items-center gap-2 font-mono text-xs">
                              {key}
                              <OriginBadge origin={loaded?.origin[key]} />
                              {loaded?.unknown.includes(key) ? <Badge variant="destructive">{t('projects.settings.unknownKey')}</Badge> : null}
                            </dt>
                            <dd className="font-mono text-xs text-muted-foreground">{JSON.stringify(loaded?.values[key])}</dd>
                          </div>
                        ))}
                      </dl>
                    </section>
                  ) : null}
                </fieldset>
              </div>

              <SaveBar
                dirtyCount={dirtyCount}
                invalid={blockingErrors}
                status={status}
                saving={busy}
                canSave={canSave}
                withheld={gate.withheld ? gate.reason : null}
                onDiscard={discard}
                onSave={() => void runSave()}
              />
            </>
          ) : null}
        </TabsContent>

        <TabsContent value="plugins" forceMount className="mt-3 data-[state=inactive]:hidden">
          {pluginsVisited ? (
            <ProjectPlugins
              project={project}
              environment={environment}
              onDirtyChange={onPluginDirty}
              onRunningChange={onPluginRunning}
            />
          ) : null}
        </TabsContent>
        {/* Mounted on first visit, then kept (`forceMount`) like the other panels. */}
        {integrationsVisited ? (
          <TabsContent value="integrations" forceMount className="mt-3 data-[state=inactive]:hidden">
            <ProjectIntegrations
              project={project}
              environment={environment}
              onDirtyChange={onIntegrationDirty}
              onRunningChange={onIntegrationRunning}
              onConnectAccount={onOpenIntegrations}
              active={active && tab === 'integrations'}
              refreshNonce={integrationsNonce}
            />
          </TabsContent>
        ) : null}
        {credentialsVisited ? (
          <TabsContent value="credentials" forceMount className="mt-3 data-[state=inactive]:hidden">
            <ProjectCredentials
              project={project}
              environment={environment}
              onDirtyChange={onCredentialsDirty}
              onRunningChange={onCredentialsRunning}
              active={active && tab === 'credentials'}
            />
          </TabsContent>
        ) : null}
        {dockerVisited ? (
          <TabsContent value="docker" forceMount className="mt-3 data-[state=inactive]:hidden">
            <ProjectDockerEnvironment
              project={project}
              active={active && tab === 'docker'}
              onRunningChange={onDockerRunning}
              focusWorktree={focusWorktree}
            />
          </TabsContent>
        ) : null}
        {gitVisited ? (
          <TabsContent value="git" forceMount className="mt-3 data-[state=inactive]:hidden">
            <ProjectGit project={project} active={active && tab === 'git'} onOpenDocker={openDockerFor} />
          </TabsContent>
        ) : null}
        {libraryVisited && libraryShown ? (
          <TabsContent value="library" forceMount className="mt-3 data-[state=inactive]:hidden">
            <ProjectRunOutputs
              project={project}
              state={outputs.state}
              active={active && tab === 'library'}
              revision={outputs.revision}
              focus={libraryFocus}
              onOpenRun={onOpenRun}
            />
          </TabsContent>
        ) : null}
      </Tabs>

      <Dialog open={confirmLeave} onOpenChange={setConfirmLeave}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{unsavedTotal > 0 ? t('projects.settings.leaveUnsavedTitle') : t('projects.settings.leaveRunningTitle')}</DialogTitle>
            <DialogDescription>
              {unsavedTotal > 0 ? (
                <>
                  {t(unsavedTotal === 1 ? 'projects.settings.leaveUnsavedOne' : 'projects.settings.leaveUnsavedMany', { count: unsavedTotal, name })}
                </>
              ) : null}
              {unsavedTotal > 0 && runningTotal > 0 ? ' ' : null}
              {runningTotal > 0 ? (
                <>
                  {t(runningTotal === 1 ? 'projects.settings.leaveRunningOne' : 'projects.settings.leaveRunningMany', { count: runningTotal })}
                </>
              ) : null}
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="outline" onClick={() => setConfirmLeave(false)}>
              {unsavedTotal > 0 ? t('projects.settings.keepEditing') : t('projects.settings.stay')}
            </Button>
            <Button
              variant="destructive"
              onClick={() => {
                setConfirmLeave(false);
                onBack();
              }}
            >
              {unsavedTotal > 0 ? t('projects.settings.discardLeave') : t('projects.settings.leave')}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <PinDialog
        open={dialog === 'pin'}
        onOpenChange={(open) => setDialog(open ? 'pin' : null)}
        projectId={projectId}
        name={name}
        currentPin={project.pin}
        onChanged={onChanged}
      />
      <UnbindDialog
        open={dialog === 'unbind'}
        onOpenChange={(open) => setDialog(open ? 'unbind' : null)}
        project={project}
        name={name}
        onUnbound={onUnbound}
      />
    </section>
  );
}

/** The unsaved-edit count on a tab, announced as text and not only as a number. */
function TabCount({ count }: { count: number }) {
  const t = useT();
  if (count === 0) return null;
  return (
    <span className="rounded-full bg-primary px-1.5 text-xs font-medium text-primary-foreground">
      <span className="sr-only">{t('projects.settings.unsavedSr')}</span>
      {count}
    </span>
  );
}

// ── a field ──────────────────────────────────────────────────────────────────────

const originLabels = (t: Translate): Record<string, { label: string; hint: string; className: string }> => ({
  project: {
    label: t('projects.settings.originProject'),
    hint: t('projects.settings.originProjectHint'),
    className: 'border-primary/40 bg-primary/10 text-foreground',
  },
  global: {
    label: t('projects.settings.originGlobal'),
    hint: t('projects.settings.originGlobalHint'),
    className: 'text-muted-foreground',
  },
  defaults: {
    label: t('projects.settings.originDefault'),
    hint: t('projects.settings.originDefaultHint'),
    className: 'text-muted-foreground',
  },
  'consent-withheld': {
    label: t('projects.settings.originConsent'),
    hint: t('projects.settings.originConsentHint'),
    className: 'border-amber-500/50 text-amber-700 dark:text-amber-400',
  },
});

function OriginBadge({ origin }: { origin: PreferenceOrigin | undefined }) {
  const t = useT();
  if (origin === undefined) return null;
  const known = originLabels(t)[origin] ?? { label: origin, hint: t('projects.settings.originOtherHint', { origin }), className: '' };
  return (
    <Hint content={known.hint}>
      <Badge variant="outline" className={cn('font-normal', known.className)} aria-label={t('projects.settings.originAria', { label: known.label, hint: known.hint })}>
        {known.label}
      </Badge>
    </Hint>
  );
}

function FieldRow({
  field,
  state,
  dimmed,
  onDraft,
  onUndo,
  onReset,
}: {
  field: Field;
  state: FieldState;
  dimmed: boolean;
  onDraft: (input: DraftInput) => void;
  onUndo: () => void;
  onReset: () => void;
}) {
  const t = useT();
  const appLanguageEnabled = useAppLanguage().enabled;
  const id = `pref-${field.key}`;
  const helpId = `${id}-help`;
  const errorId = `${id}-error`;
  const describedBy = [helpId, state.error !== null ? errorId : null].filter(Boolean).join(' ');
  const readonly = field.control.type === 'readonly';

  return (
    <div
      className={cn(
        'grid gap-3 py-4',
        // Radio cards need the width to read as cards; everything else sits beside its label.
        field.control.type !== 'cards' && 'md:grid-cols-[minmax(0,1fr)_minmax(0,22rem)] md:gap-6',
        dimmed && 'opacity-60',
      )}
      data-changed={state.changed || undefined}
    >
      <div className="min-w-0 space-y-1">
        <div className="flex flex-wrap items-center gap-2">
          {state.changed ? (
            <span className="size-1.5 rounded-full bg-primary" aria-hidden="true" title={t('projects.settings.changed')} />
          ) : null}
          <Label id={`${id}-label`} htmlFor={readonly ? undefined : id} className="text-sm font-medium">
            {t(field.label)}
          </Label>
          {state.resetPending ? (
            <Badge variant="outline" className="font-normal text-muted-foreground">
              {state.inherited === undefined
                ? t('projects.settings.revertsInherited')
                : t('projects.settings.revertsTo', { value: describeValue(t, state.inherited) })}
            </Badge>
          ) : state.draft === undefined ? (
            <OriginBadge origin={state.origin} />
          ) : null}
          {field.consent === true ? (
            <Badge variant="outline" className="font-normal text-muted-foreground">
              {t('projects.settings.consent')}
            </Badge>
          ) : null}
        </div>
        <p id={helpId} className="text-xs text-muted-foreground">
          {t(field.key === 'language' && !appLanguageEnabled ? 'preferences.field.language.helpLocked' : field.help)}
          {dimmed && field.dependsOn !== undefined ? <span className="block italic">{t(field.dependsOn.note)}</span> : null}
        </p>
        <div className="flex gap-3 pt-0.5">
          {state.changed ? (
            <Button variant="link" size="sm" className="h-auto p-0 text-xs" onClick={onUndo}>
              <Undo2 aria-hidden="true" />
              {t('projects.settings.undo')}
            </Button>
          ) : state.origin === 'project' && !readonly ? (
            <Hint content={t('projects.settings.resetTip')}>
              <Button variant="link" size="sm" className="h-auto p-0 text-xs text-muted-foreground" onClick={onReset}>
                <RotateCcw aria-hidden="true" />
                {t('projects.settings.reset')}
              </Button>
            </Hint>
          ) : null}
        </div>
      </div>

      <div className="min-w-0 space-y-1.5">
        <Control
          id={id}
          field={field}
          state={state}
          describedBy={describedBy}
          onDraft={onDraft}
        />
        {state.error !== null ? (
          <p id={errorId} className="text-xs text-destructive">
            {state.error}
          </p>
        ) : null}
      </div>
    </div>
  );
}

/** A value as a person reads it, for the reset badge. */
function describeValue(t: Translate, value: unknown): string {
  if (value === null) return t('projects.settings.valueNotSet');
  if (typeof value === 'boolean') return value ? t('projects.settings.valueOn') : t('projects.settings.valueOff');
  if (typeof value === 'number') return formatNumber(value, regionalLocale());
  if (typeof value === 'string') return `“${value}”`;
  return JSON.stringify(value);
}

// ── controls ─────────────────────────────────────────────────────────────────────

const NULL_OPTION = '__null__';
const OTHER_OPTION = '__other__';

function encode(value: unknown): string {
  if (value === null || value === undefined) return NULL_OPTION;
  return typeof value === 'string' ? value : JSON.stringify(value);
}

function Control({
  id,
  field,
  state,
  describedBy,
  onDraft,
}: {
  id: string;
  field: Field;
  state: FieldState;
  describedBy: string;
  onDraft: (input: DraftInput) => void;
}) {
  const t = useT();
  const { control } = field;
  const invalid = state.error !== null;
  const disabled = state.resetPending;
  const shown = state.display;

  if (control.type === 'readonly') {
    return (
      <div className="flex items-center gap-2">
        <span className="font-mono text-sm">{JSON.stringify(state.original)}</span>
        <Badge variant="secondary" className="font-normal">
          {t(control.reason)}
        </Badge>
      </div>
    );
  }

  if (control.type === 'switch') {
    const list = Array.isArray(state.original) && state.draft === undefined ? (state.original as unknown[]) : null;
    const checked = list !== null ? list.length > 0 : shown === true;
    return (
      <div className="space-y-1">
        <div className="flex h-9 items-center gap-3">
          <Switch
            id={id}
            checked={checked}
            disabled={disabled}
            aria-describedby={describedBy}
            onCheckedChange={(next) => onDraft({ kind: 'value', value: next })}
          />
          <span className="text-sm text-muted-foreground" aria-hidden="true">
            {checked ? t('projects.common.on') : t('projects.common.off')}
          </span>
        </div>
        {list !== null ? (
          <p className="text-xs text-muted-foreground">
            {t('projects.settings.mutedFor', { list: list.map(String).join(', ') })}
          </p>
        ) : null}
      </div>
    );
  }

  if (control.type === 'integer') {
    const grouped = control.grouped === true;
    // The auto value is shown as an empty field with an "Auto" placeholder, not as a number.
    const isAuto = (value: unknown) => control.auto !== undefined && value === control.auto;
    const text =
      state.draft?.kind === 'text'
        ? state.draft.text
        : typeof shown === 'number' && !isAuto(shown)
          ? formatInteger(shown, grouped)
          : '';
    const current = typeof state.effective === 'number' ? state.effective : null;
    // A `null` the CLI stored for an empty value is auto too, as long as nothing is being typed.
    const autoNow =
      control.auto !== undefined && (isAuto(current) || (current === null && shown === null && state.draft === undefined));
    const step = (delta: number) => {
      // From auto there is no number to step from: start at the first real preset (200K), not at `min`.
      const seed = control.presets?.find((preset) => !isAuto(preset.value))?.value ?? control.min;
      const base = current !== null && !isAuto(current) ? current : autoNow ? seed : control.min;
      const next = Math.min(control.max, Math.max(control.min, base + delta));
      onDraft({ kind: 'text', text: formatInteger(next, grouped) });
    };
    const autoId = `${id}-auto`;
    return (
      <div className="space-y-2">
        <div className="relative">
          <Input
            id={id}
            inputMode="numeric"
            autoComplete="off"
            value={text}
            disabled={disabled}
            aria-invalid={invalid || undefined}
            aria-describedby={autoNow ? `${describedBy} ${autoId}` : describedBy}
            className="pr-20 tabular-nums"
            placeholder={control.auto !== undefined ? t('projects.settings.auto') : undefined}
            onChange={(event) => onDraft({ kind: 'text', text: event.target.value })}
            onBlur={() => {
              // Masking on blur, not per keystroke, so the caret never jumps mid-edit.
              if (current !== null && state.draft?.kind === 'text') {
                onDraft({ kind: 'text', text: isAuto(current) ? '' : formatInteger(current, grouped) });
              }
            }}
            onKeyDown={(event) => {
              if (event.key === 'ArrowUp' || event.key === 'ArrowDown') {
                event.preventDefault();
                const size = event.shiftKey ? (grouped ? 100_000 : 10) : grouped ? 1_000 : 1;
                step(event.key === 'ArrowUp' ? size : -size);
              }
            }}
          />
          <span
            className="pointer-events-none absolute inset-y-0 right-3 flex items-center text-sm text-muted-foreground"
            aria-hidden="true"
          >
            {t(control.unit)}
          </span>
          {autoNow ? (
            <span id={autoId} className="sr-only">
              {t('projects.settings.autoSr')}
            </span>
          ) : null}
        </div>
        {control.presets !== undefined ? (
          <div className="flex flex-wrap gap-1.5" role="group" aria-label={t('projects.settings.presets', { label: t(field.label) })}>
            {control.presets.map((preset) => (
              <Button
                key={preset.label}
                type="button"
                variant={(isAuto(preset.value) ? autoNow : current === preset.value) ? 'secondary' : 'outline'}
                size="xs"
                disabled={disabled}
                aria-pressed={isAuto(preset.value) ? autoNow : current === preset.value}
                onClick={() => onDraft({ kind: 'text', text: isAuto(preset.value) ? '' : formatInteger(preset.value, grouped) })}
              >
                {t(preset.label)}
              </Button>
            ))}
          </div>
        ) : null}
      </div>
    );
  }

  if (control.type === 'text') {
    const text = state.draft?.kind === 'text' ? state.draft.text : typeof shown === 'string' ? shown : '';
    return (
      <div className="space-y-2">
        <Input
            id={id}
            value={text}
            placeholder={t(control.placeholder)}
            spellCheck={false}
            autoComplete="off"
            disabled={disabled}
            aria-invalid={invalid || undefined}
            aria-describedby={describedBy}
            className="font-mono"
            onChange={(event) => onDraft({ kind: 'text', text: event.target.value })}
          />
        {control.nullable && text.trim() !== '' ? (
          <Button
            type="button"
            variant="link"
            size="sm"
            className="h-auto p-0 text-xs"
            disabled={disabled}
            onClick={() => onDraft({ kind: 'text', text: '' })}
          >
            {t(control.placeholder)}
          </Button>
        ) : null}
      </div>
    );
  }

  if (control.type === 'cards') {
    return (
      <RadioGroup
        value={encode(shown)}
        disabled={disabled}
        aria-labelledby={`${id}-label`}
        aria-describedby={describedBy}
        onValueChange={(value) => onDraft({ kind: 'value', value: value === NULL_OPTION ? null : value })}
        className="grid-cols-2 lg:grid-cols-4"
      >
        {control.options.map((option, index) => {
          const optionId = index === 0 ? id : `${id}-${encode(option.value)}`;
          const selected = encode(shown) === encode(option.value);
          return (
            <label
              key={encode(option.value)}
              htmlFor={optionId}
              className={cn(
                'flex cursor-pointer items-start gap-2.5 rounded-lg border p-3 transition-colors hover:bg-accent/50',
                selected && 'border-primary bg-primary/5',
              )}
            >
              <RadioGroupItem value={encode(option.value)} id={optionId} className="mt-0.5" />
              <span className="space-y-0.5">
                <span className="block text-sm font-medium">{t(option.label)}</span>
                {option.description !== undefined ? (
                  <span className="block text-xs text-muted-foreground">{t(option.description)}</span>
                ) : null}
              </span>
            </label>
          );
        })}
      </RadioGroup>
    );
  }

  // select
  const booleanValues = BOOLEAN_SELECT_KEYS.has(field.key);
  const listed = new Set(control.options.map((option) => encode(option.value)));
  const otherMode =
    control.other !== undefined &&
    (state.draft?.kind === 'text' || (state.draft === undefined && !listed.has(encode(shown))));
  const otherText =
    state.draft?.kind === 'text' ? state.draft.text : typeof shown === 'string' && !listed.has(shown) ? shown : '';
  return (
    <div className="space-y-2">
      <select
        id={id}
        value={otherMode ? OTHER_OPTION : encode(shown)}
        disabled={disabled}
        aria-describedby={describedBy}
        aria-invalid={invalid || undefined}
        className={SELECT_CLASS}
        onChange={(event) => {
          const raw = event.target.value;
          if (raw === OTHER_OPTION) {
            onDraft({ kind: 'text', text: otherText });
            return;
          }
          const value: PreferenceValue =
            raw === NULL_OPTION ? null : booleanValues ? raw === 'true' : raw;
          onDraft({ kind: 'value', value });
        }}
      >
        {control.options.map((option) => (
          <option key={encode(option.value)} value={encode(option.value)}>
            {t(option.label)}
          </option>
        ))}
        {control.other !== undefined ? <option value={OTHER_OPTION}>{t(control.other.label)}</option> : null}
      </select>
      {otherMode && control.other !== undefined ? (
        <Input
          aria-label={t('projects.settings.customValue', { label: t(field.label) })}
          value={otherText}
          placeholder={t(control.other.placeholder)}
          spellCheck={false}
          autoComplete="off"
          autoFocus={state.draft?.kind === 'text' && otherText === ''}
          disabled={disabled}
          aria-invalid={invalid || undefined}
          aria-describedby={describedBy}
          className="font-mono"
          onChange={(event) => onDraft({ kind: 'text', text: event.target.value })}
        />
      ) : null}
    </div>
  );
}

// ── the context meter ───────────────────────────────────────────────────────────

/**
 * The two thresholds drawn on one bar, in tokens as well as percent — "55%" of an unknown
 * window is not something a person can judge, "110,000 tokens" is.
 */
function ContextMeter({ states }: { states: ReadonlyMap<string, FieldState> }) {
  const t = useT();
  const warning = states.get('context_window_percent_warning')?.effective;
  const limit = states.get('context_window_percent_limit')?.effective;
  const contextWindow = states.get('model_max_tokens')?.effective;
  if (typeof warning !== 'number' || typeof limit !== 'number' || warning >= limit) return null;
  // `0` is auto: the window depends on the model that runs, so there is no token count to show.
  const tokens = (percent: number) =>
    typeof contextWindow === 'number' && contextWindow > 0
      ? ' ' + t('projects.settings.meterTokens', { count: formatNumber(Math.round((contextWindow * percent) / 100), regionalLocale()) })
      : '';
  return (
    <div className="space-y-2 pb-4">
      <div
        className="relative h-2 overflow-hidden rounded-full bg-muted"
        role="img"
        aria-label={t('projects.settings.meterAria', { warning, limit })}
      >
        <div className="absolute inset-y-0 bg-amber-500/70" style={{ left: `${warning}%`, width: `${limit - warning}%` }} />
        <div className="absolute inset-y-0 right-0 bg-destructive/70" style={{ left: `${limit}%` }} />
      </div>
      <p className="text-xs text-muted-foreground">
        {t('projects.settings.meterWarn')} <span className="font-medium text-foreground">{warning}%</span>
        {tokens(warning)} {t('projects.settings.meterCritical')} <span className="font-medium text-foreground">{limit}%</span>
        {tokens(limit)}.
      </p>
    </div>
  );
}
