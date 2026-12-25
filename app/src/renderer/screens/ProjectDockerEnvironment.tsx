import { Container, Loader2, Play, RefreshCw, Square, TriangleAlert } from 'lucide-react';
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';

import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import { Hint } from '@/components/ui/tooltip';
import type { DockerStack, DockerStatusAnswer, ProjectRecord } from '../../shared/api.js';
import { ComposeFilesStrip } from '../docker/ComposeFilesStrip.js';
import { DiskUsageCard } from '../docker/DiskUsageCard.js';
import {
  cleanDisabledReason,
  cleanFeedback,
  downDisabledReason,
  downFeedback,
  engineAlert,
  engineLine,
  feedbackSummary,
  logServices,
  orderStacks,
  stopDisabledReason,
  stopFeedback,
  upDisabledReason,
  upFeedback,
  type Feedback,
} from '../docker/format.js';
import { normalizeWorktreePath } from '../git/format.js';
import { Slot } from '../git/Slot.js';
import { LogsPanel } from '../docker/LogsPanel.js';
import { MapComposeDialog } from '../docker/MapComposeDialog.js';
import { OrphansSection } from '../docker/OrphansSection.js';
import { DockerStarting, isStartingFailure, STARTING_RETRIES, STARTING_RETRY_MS } from '../docker/DockerStarting.js';
import { StackCard } from '../docker/StackCard.js';
import { StackRunLog } from '../docker/StackRunLog.js';
import { useRunLog } from '../docker/useRunLog.js';
import { WorktreeGroup } from '../docker/WorktreeGroup.js';
import { useScopedId } from '../navigation/tabScope.js';
import { useWorkspaceOptional } from '../navigation/WorkspaceProvider.js';
import { PageLayout } from '../PageLayout.js';
import { pathUnderRoot } from '../pathDisplay.js';
import { Loading, Problem } from '../Problem.js';
import { toastAnswer, toastFailure, toastInfo, toastPartialFailure, toastRefusal } from '../toasts.js';
import { useAction, useOperation } from '../useOperation.js';
import { formatMoment, regionalLocale } from '../i18n/format.js';
import { useT } from '../i18n/LanguageProvider.js';

/** How often the status alone is read while the tab is on show. */
export const DOCKER_AUTO_REFRESH_MS = 10_000;

const CODE = 'rounded bg-muted px-1 py-0.5 font-mono text-xs text-foreground';

function applyFeedback(feedback: Feedback, id: string): void {
  switch (feedback.kind) {
    case 'none':
      return;
    case 'info':
      toastInfo(feedback.message, id);
      return;
    case 'success':
      toastAnswer({ ok: true }, feedback.message, '', id);
      return;
    case 'partial':
      toastPartialFailure(feedback.title, feedback.notice);
      return;
    case 'failure':
      toastFailure(feedback.result, id);
      return;
  }
}

function useDocumentVisible(): boolean {
  const [visible, setVisible] = useState(() => typeof document === 'undefined' || document.visibilityState !== 'hidden');
  useEffect(() => {
    const update = () => setVisible(document.visibilityState !== 'hidden');
    document.addEventListener('visibilitychange', update);
    return () => document.removeEventListener('visibilitychange', update);
  }, []);
  return visible;
}

const formatClock = (at: Date): string => formatMoment(at, regionalLocale(), { hour: '2-digit', minute: '2-digit', second: '2-digit' });

/**
 * The Docker tab of one project's screen (ADR-0081, S53-S60, S75-S78): what runs in Docker for this
 * checkout, its logs and disk use, and Stop, Clean orphans, Up and Down. It acts only through
 * `devteam docker`; every confirmation is a native dialog opened by the main process.
 */
export function ProjectDockerEnvironment({
  project,
  active,
  onRunningChange,
  focusWorktree = null,
  onMapCompose,
}: {
  project: ProjectRecord;
  /** This tab is shown and so is the project screen. */
  active: boolean;
  onRunningChange: (count: number) => void;
  /** Scrolls to and highlights the group of this worktree; a new `token` asks again for the same path. */
  focusWorktree?: { readonly path: string; readonly token: number } | null;
  /** Called when the mapping dialog opens, for a host that wants to know; the dialog itself is drawn here. */
  onMapCompose?: (() => void) | undefined;
}) {
  const t = useT();
  const scoped = useScopedId();
  // Handlers that finish after an await word their toasts and results with the translator of the latest render.
  const latestT = useRef(t);
  useLayoutEffect(() => {
    latestT.current = t;
  });
  const projectId = project.project_id;
  // The compose files in use are read when the tab opens, after a mapping is saved and after each Up or Down, never on a poll:
  // the next status call carries the request, and the flag is taken so the one after it does not.
  const refreshProject = useRef(true);
  const { state, refreshing, reload } = useOperation(() => {
    const again = refreshProject.current;
    refreshProject.current = false;
    // A read that did not land has not refreshed the project either: ask again with the next one.
    return window.devteam.dockerStatus(projectId, again).then(
      (result) => {
        if (again && !result.ok) refreshProject.current = true;
        return result;
      },
      (error: unknown) => {
        if (again) refreshProject.current = true;
        throw error;
      },
    );
  }, [projectId]);
  const runLog = useRunLog(projectId);
  const { frame, close: closeRunLog } = runLog;
  const root = useRef<HTMLDivElement>(null);
  const closeLog = useCallback(() => {
    closeRunLog();
    // The Close button leaves with the panel: hand focus to the section heading.
    root.current?.querySelector<HTMLElement>('[data-docker-heading]')?.focus();
  }, [closeRunLog]);
  const stop = useAction(() => window.devteam.dockerStop(projectId));
  const clean = useAction((wantVolumes: boolean) => window.devteam.dockerCleanOrphans(projectId, wantVolumes));
  const up = useAction((name: string | null, operationId: string) => window.devteam.dockerUp(projectId, name, operationId));
  const down = useAction((name: string, operationId: string) => window.devteam.dockerDown(projectId, name, operationId));
  /** Which Up or Down is running, so only that button shows its pending label. */
  const [busy, setBusy] = useState<{ readonly kind: 'up' | 'down'; readonly project: string | null } | null>(null);
  const [wantVolumes, setWantVolumes] = useState(false);
  const [mapOpen, setMapOpen] = useState(false);
  const [logsFor, setLogsFor] = useState<string | null>(null);
  const [focusToken, setFocusToken] = useState(0);
  const [usageKey, setUsageKey] = useState(0);
  const [updatedAt, setUpdatedAt] = useState<Date | null>(null);
  const [manual, setManual] = useState(false);
  const [announce, setAnnounce] = useState('');
  const stopButton = useRef<HTMLButtonElement>(null);
  const cleanButton = useRef<HTMLButtonElement>(null);
  const visible = useDocumentVisible();

  const lastGood = useRef<DockerStatusAnswer | null>(null);
  if (state.phase === 'done' && state.result.ok) lastGood.current = state.result.data;
  const answer = lastGood.current;
  const failure = state.phase === 'done' && !state.result.ok ? state.result : null;
  const starting = isStartingFailure(failure);

  // A daemon that is still starting is read again by itself, a bounded number of times.
  const [startAttempts, setStartAttempts] = useState(0);
  useEffect(() => {
    if (state.phase === 'done' && state.result.ok) setStartAttempts(0);
  }, [state]);
  const settledStarting = starting && state.phase === 'done' && !refreshing;
  useEffect(() => {
    if (!settledStarting || startAttempts >= STARTING_RETRIES) return undefined;
    const timer = window.setTimeout(() => {
      setStartAttempts((count) => count + 1);
      reloadRef.current();
    }, STARTING_RETRY_MS);
    return () => window.clearTimeout(timer);
  }, [settledStarting, startAttempts, state]);
  const retryStarting = () => {
    setStartAttempts(0);
    reloadRef.current();
  };

  const [highlighted, setHighlighted] = useState<string | null>(null);
  const groups = useRef(new Map<string, HTMLElement>());
  const handledFocus = useRef(0);
  // Another tab asked for one worktree's group: once it is on screen, scroll to it and mark it for a moment.
  useEffect(() => {
    if (focusWorktree === null || focusWorktree.token === handledFocus.current) return;
    const group = groups.current.get(normalizeWorktreePath(focusWorktree.path));
    if (group === undefined) return;
    handledFocus.current = focusWorktree.token;
    setHighlighted(normalizeWorktreePath(focusWorktree.path));
    if (typeof group.scrollIntoView === 'function') group.scrollIntoView({ block: 'center', behavior: 'smooth' });
    group.querySelector<HTMLElement>('h4')?.focus({ preventScroll: true });
  }, [focusWorktree, answer]);
  useEffect(() => {
    if (highlighted === null) return undefined;
    const timer = window.setTimeout(() => setHighlighted(null), 2500);
    return () => window.clearTimeout(timer);
  }, [highlighted]);

  // Dismissed warnings are held by the workspace while a tab of the project is open (ADR-0124);
  // a screen drawn on its own holds them itself. Another list of warnings shows the alert again.
  const workspace = useWorkspaceOptional();
  const [ownDismissal, setOwnDismissal] = useState<string | null>(null);
  const dismissed = workspace !== null ? workspace.dismissedWarnings[projectId] : (ownDismissal ?? undefined);
  const dismiss = (warnings: string | null) => (workspace !== null ? workspace.dismissWarnings(projectId, warnings) : setOwnDismissal(warnings));
  const readStatus = state.phase === 'done' && state.result.ok ? state.result.data.status : null;
  const warningsKey = readStatus !== null && readStatus.engine.available ? JSON.stringify(readStatus.warnings) : null;
  // Only a read by the screen on show forgets a dismissal: a hidden tab may hold an older list.
  useEffect(() => {
    if (active && warningsKey !== null && dismissed !== undefined && dismissed !== warningsKey) dismiss(null);
  }, [warningsKey]);

  const pending = [stop, clean, up, down].some((action) => action.state.phase === 'pending');
  useEffect(() => {
    onRunningChange(pending ? 1 : 0);
  }, [pending, onRunningChange]);

  // `reload` is a new closure every render; the effects below hold it here so their deps stay stable.
  const reloadRef = useRef(reload);
  reloadRef.current = reload;
  const reloadAll = useCallback(() => {
    refreshProject.current = true;
    reloadRef.current();
    setUsageKey((key) => key + 1);
  }, []);

  // Every time the tab becomes the active one again: status and usage.
  const wasActive = useRef(active);
  useEffect(() => {
    if (active && !wasActive.current) reloadAll();
    wasActive.current = active;
  }, [active, reloadAll]);

  // "Updated HH:MM:SS" and the manual-refresh announcement, once a reload settles with data.
  const seenState = useRef(state);
  useEffect(() => {
    if (seenState.current === state) return;
    seenState.current = state;
    if (state.phase === 'done' && state.result.ok) {
      setUpdatedAt(new Date());
      if (manual) setAnnounce(latestT.current('git.docker.screen.statusUpdated'));
    }
    if (state.phase === 'done') setManual(false);
  }, [state, manual]);

  // Auto-refresh: status only, while shown and visible, never over an action or an earlier failure.
  const autoRefresh = active && visible && !pending && !refreshing && failure === null && answer !== null;
  useEffect(() => {
    if (!autoRefresh) return undefined;
    const timer = window.setInterval(() => reloadRef.current(), DOCKER_AUTO_REFRESH_MS);
    return () => window.clearInterval(timer);
  }, [autoRefresh]);

  function refreshNow() {
    setAnnounce('');
    setManual(true);
    reloadAll();
  }

  async function runStop() {
    const result = await stop.run();
    applyFeedback(stopFeedback(result, latestT.current), 'docker-stop');
    if (!(result.ok && result.data.outcome === 'cancelled')) reloadAll();
    stopButton.current?.focus();
  }

  async function runClean() {
    const result = await clean.run(wantVolumes);
    applyFeedback(cleanFeedback(result, latestT.current), 'docker-clean');
    setWantVolumes(false);
    if (!(result.ok && result.data.outcome === 'cancelled')) reloadAll();
    cleanButton.current?.focus();
  }

  /** The button a settled action should hand focus back to, applied once the reload that follows it has landed. */
  const focusAfter = useRef<string | null>(null);

  /** Focuses the action's own button, else the card's enabled Down button, else the tab heading. */
  function placeFocus(action: string) {
    const scope = root.current;
    if (scope === null) return;
    const usable = (selector: string): HTMLElement | null => {
      const found = scope.querySelector<HTMLElement>(selector);
      return found !== null && !(found as HTMLButtonElement).disabled ? found : null;
    };
    const stack = action.slice(action.indexOf(':') + 1);
    const target =
      usable(`[data-docker-action="${action}"]`) ??
      usable(stack !== '' ? `[data-docker-action="down:${stack}"]` : '[data-docker-action^="down:"]') ??
      usable('[data-docker-heading]');
    target?.focus();
  }

  /** Set once the reload an action started has been seen in flight, so a settled render before it cannot place focus. */
  const sawRefreshing = useRef(false);
  const focusTimer = useRef<number | undefined>(undefined);
  useEffect(() => () => window.clearTimeout(focusTimer.current), []);

  function refocus(action: string, reloading: boolean) {
    if (reloading) {
      sawRefreshing.current = false;
      focusAfter.current = action;
    } else {
      window.clearTimeout(focusTimer.current);
      focusTimer.current = window.setTimeout(() => placeFocus(action), 0);
    }
  }

  // Focus waits for the refresh to start and then to land; the DOM is committed when this runs.
  useEffect(() => {
    const action = focusAfter.current;
    if (action === null) return;
    if (refreshing) {
      sawRefreshing.current = true;
      return;
    }
    if (!sawRefreshing.current || state.phase !== 'done') return;
    focusAfter.current = null;
    sawRefreshing.current = false;
    placeFocus(action);
  }, [refreshing, state]);

  async function runUp(name: string | null) {
    setBusy({ kind: 'up', project: name });
    const operationId = runLog.begin('up', name);
    const result = await up.run(name, operationId);
    setBusy(null);
    const feedback = upFeedback(result, name, latestT.current);
    const done = result.ok && result.data.outcome === 'done' ? result.data.body : null;
    runLog.finish(operationId, feedbackSummary(feedback), done?.output_dropped ?? 0, done?.project ?? name);
    applyFeedback(feedback, 'docker-up');
    const reloading = !(result.ok && result.data.outcome === 'cancelled');
    if (reloading) reloadAll();
    refocus(`up:${name ?? ''}`, reloading);
  }

  async function runDown(name: string) {
    setBusy({ kind: 'down', project: name });
    const operationId = runLog.begin('down', name);
    const result = await down.run(name, operationId);
    setBusy(null);
    const feedback = downFeedback(result, name, latestT.current);
    const done = result.ok && result.data.outcome === 'done' ? result.data.body : null;
    runLog.finish(operationId, feedbackSummary(feedback), done?.output_dropped ?? 0, name);
    applyFeedback(feedback, 'docker-down');
    const reloading = !(result.ok && result.data.outcome === 'cancelled');
    if (reloading) reloadAll();
    refocus(`down:${name}`, reloading);
  }

  async function openPort(service: string, hostPort: number) {
    const opened = await window.devteam.dockerOpenPort(projectId, service, hostPort).catch(() => null);
    const say = latestT.current;
    if (opened === null) toastRefusal(say('git.docker.screen.linkNotOpened'), say('git.mainUnreachable'), 'docker-port');
    else if (!opened.ok) toastRefusal(say('git.docker.screen.linkNotOpened'), opened.message, 'docker-port');
  }

  const trail = [{ label: t('nav.section.docker') }];

  if (answer === null) {
    return (
      <PageLayout trail={trail}>
        {state.phase === 'loading' ? (
          <Loading what="devteam docker status" />
        ) : starting ? (
          <DockerStarting attempts={startAttempts} refreshing={refreshing} onRetry={retryStarting} />
        ) : failure !== null ? (
          <div className="space-y-4">
            <Problem problem={failure} />
            <Button variant="outline" size="sm" onClick={reload}>
              {t('git.tryAgain')}
            </Button>
          </div>
        ) : null}
      </PageLayout>
    );
  }

  const { status, project: compose } = answer;
  const engine = status.engine;
  const stopReason = stopDisabledReason(status, t);
  const cleanReason = cleanDisabledReason(status, t);
  const stacks = orderStacks(status.stacks);
  const services = logServices(status);
  // Close the panel when a refresh leaves nothing to show, so a later tick cannot remount it and take focus.
  if (logsFor !== null && (!engine.available || services.length === 0)) setLogsFor(null);
  const noStackUpReason = upDisabledReason(status, null, t);
  const ownStacks = stacks.filter((stack) => stack.worktree === null);
  const worktreePaths = [...new Set(stacks.flatMap((stack) => (stack.worktree === null ? [] : [stack.worktree])))];
  const idle = stacks.length === 0 && status.orphans.length === 0 && compose !== null;
  // A CLI that predates the mapping reports no `files_source`: it cannot map, and keeps the plain "no Docker" card.
  const canMap = compose !== null && compose.files_source !== null;
  const invalidMapping = idle && canMap && compose.files_source === 'invalid';
  const foundElsewhere = idle && canMap && compose.files_source === 'none' && compose.candidates.length > 0;
  const noDocker = idle && !compose.has_compose && !invalidMapping && !foundElsewhere && (!canMap || compose.files_source === 'none');
  // Stacks are running but no compose file is known for the project: Up and Down stay off until it is mapped.
  const unmapped = canMap && compose.files_source === 'none' && !idle;
  const openMap = () => {
    onMapCompose?.();
    setMapOpen(true);
  };
  // The strip names the files a root or mapped source uses; an invalid or missing mapping keeps its own card.
  const stripSource = compose !== null && (compose.files_source === 'root' || compose.files_source === 'mapped') ? compose.files_source : null;
  // The CLI refuses a new mapping while one of this checkout's own stacks has running containers (S98): say so before the click.
  const ownRunning = ownStacks.some((stack) => stack.services.some((service) => service.state === 'running'));
  const changeReason = ownRunning ? t('git.docker.mapStackRunning') : pending ? t('git.docker.actionRunning') : null;


  const renderStack = (stack: DockerStack) => (
    <StackCard
      key={`${stack.project}:${stack.working_dir}`}
      stack={stack}
      disabled={pending}
      upReason={upDisabledReason(status, stack, t)}
      downReason={downDisabledReason(status, stack, t)}
      pendingAction={busy !== null && busy.project === stack.project ? busy.kind : null}
      onUp={() => void runUp(stack.project)}
      onDown={() => void runDown(stack.project)}
      logsEnabled={stack.worktree === null}
      onLogs={(service) => {
        setLogsFor(service);
        setFocusToken((token) => token + 1);
      }}
      onOpenPort={(service, port) => void openPort(service, port)}
      {...(unmapped ? { onMapCompose: openMap } : {})}
    />
  );

  return (
    <div ref={root}>
    <PageLayout
      trail={trail}
      className="gap-5"
      description={noDocker ? undefined : engine.available ? engineLine(engine, t) : t('git.docker.engine.name')}
      actions={
        <>
          {unmapped ? (
            <Button variant="outline" size="sm" onClick={openMap}>
              {t('git.docker.card.map')}
            </Button>
          ) : null}
          {updatedAt !== null ? <span className="text-xs tabular-nums text-muted-foreground">{t('git.updatedAt', { time: formatClock(updatedAt) })}</span> : null}
          <Button variant="outline" size="sm" aria-busy={manual && refreshing} onClick={refreshNow}>
            <RefreshCw className={manual && refreshing ? 'animate-spin' : undefined} aria-hidden="true" />
            {t('git.refresh')}
          </Button>
        </>
      }
    >
      <span role="status" className="sr-only">
        {announce}
      </span>

      {starting ? (
        <DockerStarting attempts={startAttempts} refreshing={refreshing} onRetry={retryStarting} />
      ) : failure !== null ? (
        <div className="space-y-2">
          <Problem problem={failure} />
          <Button variant="outline" size="sm" onClick={refreshNow}>
            {t('git.tryAgain')}
          </Button>
        </div>
      ) : null}

      {noDocker ? (
        <div className="flex flex-col items-center gap-2 rounded-xl border border-dashed py-10 text-center">
          <Container className="size-6 text-muted-foreground" aria-hidden="true" />
          <h3 data-docker-heading="" tabIndex={-1} className="font-medium outline-none">
            {t('git.docker.screen.noDocker')}
          </h3>
          <p className="max-w-md text-sm text-muted-foreground">
            {t('git.docker.screen.noDockerBody')}
          </p>
          {canMap ? (
            <Button variant="link" size="sm" onClick={openMap}>
              {t('git.docker.card.map')}
            </Button>
          ) : null}
        </div>
      ) : null}

      {foundElsewhere || invalidMapping ? (
        <div className="flex flex-col items-center gap-2 rounded-xl border border-dashed py-10 text-center">
          <Container className="size-6 text-muted-foreground" aria-hidden="true" />
          <h3 data-docker-heading="" tabIndex={-1} className="font-medium outline-none">
            {invalidMapping ? t('git.docker.screen.invalidMapping') : t('git.docker.screen.foundElsewhere')}
          </h3>
          <p className="max-w-md text-sm text-muted-foreground">
            {invalidMapping
              ? (compose?.mapping_error ?? t('git.docker.screen.mappedMissing'))
              : t('git.docker.screen.foundBody', { count: compose?.candidates.length ?? 0, files: `${(compose?.candidates ?? []).slice(0, 3).join(', ')}${(compose?.candidates.length ?? 0) > 3 ? ', …' : ''}` })}
          </p>
          <Button variant="outline" size="sm" onClick={openMap}>
            {invalidMapping ? t('git.docker.screen.fixMapping') : t('git.docker.card.map')}
          </Button>
        </div>
      ) : null}

      {!noDocker && !engine.available ? (
        <Alert className="border-warning text-foreground">
          <TriangleAlert />
          <AlertTitle>{engineAlert(engine.reason, t).title}</AlertTitle>
          <AlertDescription>
            <p>{engineAlert(engine.reason, t).body}</p>
            <p className="text-xs text-muted-foreground">{t('git.docker.engine.doctor')}</p>
          </AlertDescription>
        </Alert>
      ) : null}

      {!noDocker && engine.available && (engine.remote || (status.warnings.length > 0 && dismissed !== JSON.stringify(status.warnings))) ? (
        <Alert className="border-warning text-foreground" role="status">
          <TriangleAlert />
          <AlertTitle>{engine.remote ? t('git.docker.screen.remoteTitle') : t('git.docker.screen.warningsTitle')}</AlertTitle>
          <AlertDescription>
            {engine.remote ? (
              <p>{t('git.docker.screen.remoteBody', { context: engine.context ?? t('git.unknown'), endpoint: engine.endpoint !== null ? ` (${engine.endpoint})` : '' })}</p>
            ) : null}
            {status.warnings.length > 0 ? (
              <ul className="list-disc pl-5">
                {status.warnings.map((warning) => (
                  <li key={warning}>{warning}</li>
                ))}
              </ul>
            ) : null}
            {/* The remote engine notice stays: only plain warnings can be dismissed. */}
            {engine.remote ? null : (
              <Button
                variant="outline"
                size="sm"
                className="mt-1"
                aria-label={t('git.docker.screen.dismissLabel')}
                onClick={() => {
                  dismiss(JSON.stringify(status.warnings));
                  // The button goes with the alert.
                  requestAnimationFrame(() => document.getElementById(scoped('docker-stacks-heading'))?.focus());
                }}
              >
                {t('git.docker.screen.dismiss')}
              </Button>
            )}
          </AlertDescription>
        </Alert>
      ) : null}

      {!noDocker && compose !== null && stripSource !== null ? (
        <ComposeFilesStrip compose={compose} source={stripSource} disabledReason={changeReason} onChange={openMap} />
      ) : null}

      {!noDocker ? (
      <section aria-labelledby={scoped('docker-stacks-heading')} className="space-y-3">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="space-y-1">
            <h3 id={scoped('docker-stacks-heading')} data-docker-heading="" tabIndex={-1} className="text-sm font-semibold outline-none">
              {t('git.docker.screen.stacks')}
            </h3>
            <p className="text-xs text-muted-foreground">{t('git.docker.screen.stacksNote')}</p>
          </div>
          <div className="space-y-1 text-right">
            <Hint content={stopReason ?? t('git.docker.screen.stopTip')}>
              <span className="inline-flex">
                <Button
                  ref={stopButton}
                  variant="outline"
                  size="sm"
                  disabled={pending || stopReason !== null}
                  aria-label={stopReason !== null ? t('git.docker.screen.stopDisabled', { reason: stopReason }) : undefined}
                  onClick={() => void runStop()}
                >
                  {stop.state.phase === 'pending' ? <Loader2 className="animate-spin" aria-hidden="true" /> : <Square aria-hidden="true" />}
                  {stop.state.phase === 'pending' ? t('git.docker.screen.stopping') : t('git.docker.screen.stop')}
                </Button>
              </span>
            </Hint>
            {stopReason !== null ? <p className="max-w-xs text-xs text-muted-foreground">{stopReason}</p> : null}
          </div>
        </div>

        {engine.available && stacks.length > 0 ? (
          <>
            {ownStacks.map(renderStack)}
            {worktreePaths.map((path) => (
              <WorktreeGroup
                key={path}
                ref={(element) => {
                  if (element === null) groups.current.delete(normalizeWorktreePath(path));
                  else groups.current.set(normalizeWorktreePath(path), element);
                }}
                path={path}
                label={pathUnderRoot(path, project.path)}
                highlighted={highlighted === normalizeWorktreePath(path)}
              >
                {stacks.filter((stack) => stack.worktree === path).map(renderStack)}
              </WorktreeGroup>
            ))}
          </>
        ) : null}

        {engine.available && stacks.length === 0 ? (
          <div className="flex flex-col items-center gap-2 rounded-xl border border-dashed py-10 text-center">
            <Container className="size-6 text-muted-foreground" aria-hidden="true" />
            {compose !== null && !compose.has_compose ? (
              <p className="max-w-md text-sm text-muted-foreground">
                <span className="block font-medium text-foreground">{t('git.docker.screen.noComposeTitle')}</span>
                {t('git.docker.screen.noComposeBody')}
              </p>
            ) : (
              <>
                <p className="max-w-md text-sm text-muted-foreground">
                  <span className="block font-medium text-foreground">{t('git.docker.screen.noStackTitle')}</span>
                  <Slot text={t('git.docker.screen.noStackBody')} slots={{ command: <code className={CODE}>/devteam:up</code> }} />
                </p>
                <Hint content={noStackUpReason ?? t('git.docker.screen.upTip')}>
                  <span className="inline-flex">
                    <Button
                      size="sm"
                      data-docker-action="up:"
                      disabled={pending || noStackUpReason !== null}
                      aria-label={noStackUpReason !== null ? t('git.docker.screen.upDisabled', { reason: noStackUpReason }) : t('git.docker.screen.upLabel')}
                      onClick={() => void runUp(null)}
                    >
                      {busy?.kind === 'up' && busy.project === null ? <Loader2 className="animate-spin" aria-hidden="true" /> : <Play aria-hidden="true" />}
                      {busy?.kind === 'up' && busy.project === null ? t('git.docker.card.starting') : t('git.docker.card.up')}
                    </Button>
                  </span>
                </Hint>
                {noStackUpReason !== null ? <p className="text-xs text-muted-foreground">{noStackUpReason}</p> : null}
              </>
            )}
          </div>
        ) : null}

        {frame !== null && (frame.hasOutput || (frame.finished && frame.summary !== null)) ? (
          <StackRunLog key={frame.operationId} frame={frame} store={runLog.store} onClose={closeLog} />
        ) : null}
      </section>
      ) : null}

      {!noDocker && engine.available && logsFor !== null && services.length > 0 ? (
        <LogsPanel
          projectId={projectId}
          services={services}
          service={logsFor}
          disabled={pending}
          onService={setLogsFor}
          onClose={() => setLogsFor(null)}
          onStale={() => reloadRef.current()}
          focusToken={focusToken}
        />
      ) : null}

      {!noDocker && engine.available && status.orphans.length > 0 ? (
        <OrphansSection
          ref={cleanButton}
          orphans={status.orphans}
          wantVolumes={wantVolumes}
          onWantVolumes={setWantVolumes}
          pending={clean.state.phase === 'pending'}
          disabledReason={pending && clean.state.phase !== 'pending' ? t('git.docker.screen.actionRunningDot') : cleanReason}
          onClean={() => void runClean()}
        />
      ) : null}

      {noDocker ? null : !engine.available ? (
        <div className="space-y-1">
          <Button variant="destructive" size="sm" disabled aria-label={t('git.docker.orphans.cleanDisabled', { reason: cleanReason ?? '' })}>
            {t('git.docker.orphans.clean')}
          </Button>
          <p className="text-xs text-muted-foreground">{cleanReason}</p>
        </div>
      ) : (
        <DiskUsageCard projectId={projectId} reloadKey={usageKey} />
      )}

      <MapComposeDialog
        open={mapOpen}
        projectId={projectId}
        compose={compose}
        onClose={() => setMapOpen(false)}
        onSaved={(result) => {
          setMapOpen(false);
          const cleared = result.ok && result.data.cleared;
          toastAnswer({ ok: true }, latestT.current(cleared ? 'git.docker.map.cleared' : 'git.docker.map.saved'), '', 'docker-map');
          reloadAll();
        }}
      />
    </PageLayout>
    </div>
  );
}
