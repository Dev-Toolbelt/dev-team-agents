import { useCallback, useMemo, useRef, useState } from 'react';
import { CircleAlert, Download, FileDown, FolderSearch, Hand, Library, Loader2, OctagonX, PanelBottomClose, Play, RotateCcw, Square } from 'lucide-react';

import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Hint } from '@/components/ui/tooltip';
import { cn } from '@/lib/utils';
import type { WorkflowActivityEntry, WorkflowDefinition, WorkflowHistoryEntry, WorkflowRunRecord, WorkflowSnapshot, WorkflowStepState } from '../../shared/api.js';
import { formatDuration } from '../boardModel.js';
import { useT } from '../i18n/LanguageProvider.js';
import { useScopedId } from '../navigation/tabScope.js';
import { useFocusOnMount } from '../onboarding/CopyButton.js';
import { PageLayout } from '../PageLayout.js';
import { ProviderIcon, providerLabel } from '../providers/ProviderIcon.js';
import { ProducedFiles } from '../runs/ProducedFiles.js';
import { STATUS_TONES } from '../runs/runTones.js';
import { StopRunDialog } from '../runs/StopRunDialog.js';
import { clockTime } from '../runs/runsText.js';
import { saveRunLog } from '../runs/saveLog.js';
import { endToneOf } from '../runs/runsModel.js';
import { toastAnswer, toastInfo, toastRefusal } from '../toasts.js';
import { RepairAccess } from '../RepairAccess.js';
import { useToolsCopy } from '../tools/copy.js';
import { ApprovalPanel } from './ApprovalPanel.js';
import { hasPreRunAnswers, PreRunAnswers } from './PreRunAnswers.js';
import { ActivityLog } from './ActivityLog.js';
import { StepCard } from './StepCard.js';
import { StepStatus } from './stepStatus.js';
import { useCopy } from './copy.js';
import { currentStep, endKind, groupActivity, pendingApproval, runMessages, runSeconds, stepSeconds } from './runModel.js';
import { RunRefContext } from './toolWorkflow.js';
import { useNow } from './useNow.js';
import { useStepArtifacts, type ArtifactsState } from './useStepArtifacts.js';

/** Whether a step starts open: the one that is running or stopped, and a finished one that left a document to read or files to look at. */
function defaultOpen(step: WorkflowStepState, artifacts: ArtifactsState | undefined): boolean {
  if (step.status === 'done') {
    return (
      artifacts?.phase === 'done' &&
      artifacts.artifacts.some(
        (artifact) => (artifact.kind === 'markdown' && artifact.content !== null) || (artifact.files !== undefined && artifact.files.length > 0),
      )
    );
  }
  return step.status !== 'pending';
}

const NO_ACTIVITY: readonly WorkflowActivityEntry[] = [];

/** Whether an AI tool runs the step, with activity to follow and documents at the end: a built-in step has neither, and a step the definition does not know might. */
function runsAgent(definition: WorkflowDefinition | undefined, stepId: string): boolean {
  const kind = definition?.steps.find((step) => step.id === stepId)?.kind;
  return kind !== 'builtin' && kind !== 'approval';
}

function isApprovalStep(definition: WorkflowDefinition | undefined, stepId: string): boolean {
  return definition?.steps.find((step) => step.id === stepId)?.kind === 'approval';
}

const baseName = (path: string): string => path.split(/[\\/]/).filter(Boolean).at(-1) ?? path;

function inputNames(record: WorkflowRunRecord | null): readonly string[] {
  return Object.values(record?.inputs ?? {})
    .flat()
    .map(baseName);
}

/** What a past run is read from: its id, and the history row it was opened from when there was one. */
export interface PastRun {
  readonly runId: string;
  readonly entry: WorkflowHistoryEntry | null;
}

/**
 * One run's detail, live or past: header with the actions, what was done, the files produced, the activity folded
 * behind Ver detalhes, and the steps and inputs beside them. The run belongs to the main process; leaving this
 * screen does not stop it. A past run (`past`) is replayed from its record and read-only.
 */
export function RunScreen({
  snapshot,
  definition,
  projectName,
  projectId,
  past = null,
  record,
  folderGone = false,
  provider,
  onMinimize,
  onBack,
  onResumed,
  onRunAgain,
  onResume,
  onOpenProject,
  onOpenLibrary,
}: {
  snapshot: WorkflowSnapshot;
  definition: WorkflowDefinition | undefined;
  /** The project's name in this app, else its folder's name. */
  projectName: string;
  /** The project's id when the run belongs to one this app lists: the project link and the Library action need it. */
  projectId: string | null;
  past?: PastRun | null;
  /** The stored record, when it was read: the input names, the AI tool, and whether the run can resume. */
  record: WorkflowRunRecord | null;
  /** The run folder of a run with no project is gone (the history row, or the record could not be read): zip and reveal are off. */
  folderGone?: boolean;
  /** The AI tool the app knows the run used, when the record does not say. */
  provider: string | null;
  /** A live run only: back to the screen the user came from, the run keeps going. */
  onMinimize: (() => void) | undefined;
  /** Back to the Execuções list. */
  onBack: () => void;
  onResumed: (snapshot: WorkflowSnapshot) => void;
  /** A tool run starts over from an intake filled in with the same files; a Static site run resumes instead. */
  onRunAgain?: (() => void) | undefined;
  onResume?: (() => void) | undefined;
  onOpenProject?: ((projectId: string) => void) | undefined;
  /** "View in the project library": the project's Library tab, at this run's files. */
  onOpenLibrary?: ((projectId: string) => void) | undefined;
}) {
  const t = useT();
  const COPY = useCopy();
  const scopedId = useScopedId();
  const TOOLS = useToolsCopy();
  const readOnly = past !== null;
  const standalone = snapshot.destination === 'standalone' || past?.entry?.destination === 'standalone';
  const toolName = definition?.kind === 'tool' ? definition.name : standalone ? (snapshot.workflow ?? undefined) : undefined;
  const isTool = toolName !== undefined || standalone;
  const [opened, setOpened] = useState<Readonly<Record<string, boolean>>>({});
  const [confirmStop, setConfirmStop] = useState(false);
  const [activityOpen, setActivityOpen] = useState<boolean | null>(null);
  const [busy, setBusy] = useState<'zip' | null>(null);
  const [repairing, setRepairing] = useState(false);
  const headingRef = useFocusOnMount<HTMLHeadingElement>();
  const agentSteps = useMemo(() => snapshot.steps.filter((step) => runsAgent(definition, step.id)), [snapshot.steps, definition]);
  const { byStep: artifacts, retry } = useStepArtifacts(snapshot.projectPath, agentSteps, toolName, past?.runId);
  const toggle = useCallback((stepId: string, open: boolean) => setOpened((previous) => ({ ...previous, [stepId]: open })), []);
  const grouped = useRef<ReadonlyMap<string, readonly WorkflowActivityEntry[]>>(new Map());
  const activityByStep = useMemo(() => {
    grouped.current = groupActivity(snapshot.activity, grouped.current);
    return grouped.current;
  }, [snapshot.activity]);

  const kind = endKind(snapshot);
  const tone = endToneOf(snapshot);
  const current = currentStep(snapshot);
  const approval = readOnly ? null : pendingApproval(snapshot);
  const live = !readOnly && kind === null;
  const failedIndex = snapshot.steps.findIndex((step) => step.id === snapshot.end?.failed_step);
  const failedStep = failedIndex === -1 ? undefined : snapshot.steps[failedIndex];
  const repair = snapshot.end?.repair ?? failedStep?.repair ?? snapshot.steps.find((step) => step.status === 'failed')?.repair;
  // A run that failed with no failed step says why in its last run-level error; the list below leaves that line out.
  const messages = useMemo(() => runMessages(snapshot.activity), [snapshot.activity]);
  const failureReason = kind === 'failed' && failedStep === undefined ? [...messages].reverse().find((entry) => entry.level === 'error') : undefined;
  const otherMessages = failureReason === undefined ? messages : messages.filter((entry) => entry !== failureReason);
  const title = past?.entry?.label ?? snapshot.label ?? definition?.title ?? snapshot.workflow ?? t('runs.unnamed');
  const toolTitle = definition?.title ?? snapshot.workflow ?? '';
  const now = useNow(live);
  const startedAt = snapshot.steps.map((step) => step.started_at).find((at): at is number => at !== null) ?? past?.entry?.started_at ?? null;
  const endedAt = kind === null ? null : (past?.entry?.finished_at ?? snapshot.steps.map((step) => step.finished_at).filter((at): at is number => at !== null).at(-1) ?? null);
  const totalSeconds = kind === null ? (startedAt === null ? null : now - startedAt) : endedAt !== null && startedAt !== null ? endedAt - startedAt : runSeconds(snapshot.steps, (id) => isApprovalStep(definition, id));
  // The Etapas total is working time: the steps' own times, never the wait for an approval. The header Duração above is wall clock.
  const workingSeconds = runSeconds(snapshot.steps, (id) => isApprovalStep(definition, id));
  // The CLI ended before it named a run or a step: there is nothing to resume, and the record kept for this folder, if any, is an earlier run's.
  const neverStarted = past === null && kind !== null && snapshot.run_id === null && snapshot.steps.length === 0;
  const kept = neverStarted ? null : record;
  const names = inputNames(kept);
  const aiTool = kept?.provider ?? past?.entry?.provider ?? provider;
  const written = snapshot.end?.written?.length ?? past?.entry?.written_count ?? 0;
  const filesLoading = agentSteps.some((step) => step.status === 'done' && (artifacts[step.id] === undefined || artifacts[step.id]?.phase === 'loading'));
  const stepArtifacts = agentSteps.map((step) => ({ stepId: step.id, stepTitle: step.title, state: artifacts[step.id] }));
  const producedCount = stepArtifacts.reduce((sum, step) => sum + (step.state?.phase === 'done' ? step.state.artifacts.length : 0), 0);
  const resumable = !neverStarted && !isTool && kind !== null && kind !== 'completed' && (kept?.resumable ?? past?.entry?.resumable ?? true);
  const showActivity = activityOpen ?? (kind !== null && kind !== 'completed');
  const activityId = scopedId('run-activity-body');

  async function stop() {
    setConfirmStop(false);
    try {
      toastAnswer(await window.devteam.workflowStop(snapshot.projectPath), isTool ? TOOLS.run.stopping : COPY.run.stopping, isTool ? TOOLS.run.stopRefused : COPY.run.stopRefused, 'workflow-stop');
    } catch (error) {
      toastRefusal(isTool ? TOOLS.run.stopRefused : COPY.run.stopRefused, String(error), 'workflow-stop');
    }
  }

  async function download() {
    if (toolName === undefined) return;
    setBusy('zip');
    try {
      const answer = await window.devteam.saveToolResults(snapshot.projectPath, toolName);
      if (answer.saved) toastInfo(TOOLS.run.results.saved, 'tool-results-save');
      else if (!answer.cancelled) toastRefusal(TOOLS.run.results.saveFailed, answer.message ?? '', 'tool-results-save');
    } catch (error) {
      toastRefusal(TOOLS.run.results.saveFailed, String(error), 'tool-results-save');
    } finally {
      setBusy(null);
    }
  }

  async function reveal() {
    try {
      const answer = await window.devteam.revealToolFolder(snapshot.projectPath);
      if (!answer.ok) toastRefusal(TOOLS.run.results.revealFailed, answer.message, 'tool-results-reveal');
    } catch (error) {
      toastRefusal(TOOLS.run.results.revealFailed, String(error), 'tool-results-reveal');
    }
  }

  // One condition for the line and for every action that needs the folder (the same as the history row's).
  const entryGone = past?.entry !== null && past?.entry !== undefined && (!past.entry.folder_exists || (standalone && !past.entry.workspace));
  const runAgainGone = folderGone || entryGone;
  const runAgainButton =
    isTool && onRunAgain !== undefined ? (
      <Hint content={runAgainGone ? t('runs.detail.runAgainGone') : null}>
        <span>
          <Button type="button" size="sm" disabled={runAgainGone || repairing} onClick={onRunAgain}>
            <RotateCcw aria-hidden="true" />
            {kind === 'completed' ? t('runs.detail.runAgainSame') : t('runs.detail.runAgain')}
          </Button>
        </span>
      </Hint>
    ) : null;
  const primary =
    kind === null || kind === 'needs-input' ? null : isTool ? (
      runAgainButton
    ) : resumable && onResume !== undefined ? (
      <Button type="button" size="sm" disabled={repairing} onClick={onResume}>
        <Play aria-hidden="true" />
        {t('runs.detail.resume')}
      </Button>
    ) : null;
  const waitingResume =
    readOnly && !standalone && kind === 'needs-input' && onResume !== undefined && (kept?.resumable ?? past?.entry?.resumable ?? false) ? (
      <Button type="button" size="sm" onClick={onResume}>
        <Play aria-hidden="true" />
        {t('runs.detail.resume')}
      </Button>
    ) : null;
  const waitingTool = isTool && waitingResume === null && (standalone || !(kept?.resumable ?? past?.entry?.resumable ?? false));

  // A run that is going or waiting on this computer is minimized rather than left by an arrow.
  const running = live || (!readOnly && kind === 'needs-input');
  const status = live ? 'running' : kind === 'needs-input' ? 'waiting' : (tone ?? 'failed');
  const { icon: StatusIcon, chip, spin } = STATUS_TONES[status];
  const steps = snapshot.steps;
  const doneCount = steps.filter((step) => step.status === 'done').length;

  const summary = live
    ? approval !== null || kind === 'needs-input'
      ? t('runs.detail.summary.waiting')
      : t('runs.detail.summary.now', { step: current?.step.title ?? '…' })
    : [
        names.length > 0 ? t('runs.detail.summary.used', { inputs: names.join(', ') }) : null,
        standalone ? t('runs.detail.summary.standalone') : t('runs.detail.summary.project', { project: projectName }),
        kind === 'completed' ? (written > 0 ? t('runs.detail.summary.wrote', { count: written }) : t('runs.detail.summary.wroteNone')) : null,
      ]
        .filter((part): part is string => part !== null)
        .join(' ');

  return (
    <RunRefContext.Provider value={past?.runId}>
      <PageLayout
        back={running ? undefined : { to: t('runs.detail.back'), onBack }}
        trail={[{ label: title }]}
        headingRef={headingRef}
        stickyHeader={live}
        className="mx-auto max-w-6xl gap-5"
        titleAside={
          <>
            <Badge variant="ghost" className={cn('whitespace-nowrap', chip)}>
              <StatusIcon className={cn(spin === true && 'motion-safe:animate-spin')} aria-hidden="true" />
              {t(('runs.status.' + status) as 'runs.status.running')}
            </Badge>
            <Badge variant="outline">{(snapshot.origin ?? past?.entry?.origin ?? record?.origin ?? 'app') === 'cli' ? t('runs.origin.cli') : t('runs.origin.app')}</Badge>
          </>
        }
        actions={
          <>
            {running ? (
              <>
                {onMinimize === undefined ? null : (
                  <Hint content={t('runs.detail.minimizeHint')}>
                    <Button type="button" variant="ghost" size="sm" onClick={onMinimize}>
                      <PanelBottomClose aria-hidden="true" />
                      {t('runs.detail.minimize')}
                    </Button>
                  </Hint>
                )}
                <Button type="button" variant="ghost" size="sm" onClick={onBack}>
                  {t('runs.detail.back')}
                </Button>
              </>
            ) : null}
            {live ? (
              <Button type="button" variant="outline" size="sm" onClick={() => setConfirmStop(true)}>
                <Square aria-hidden="true" />
                {t('runs.detail.stop')}
              </Button>
            ) : null}
            {primary}
            {waitingResume}
            {!neverStarted && !standalone && projectId !== null && onOpenLibrary !== undefined && kind !== null ? (
              <Button type="button" variant="outline" size="sm" onClick={() => onOpenLibrary(projectId)}>
                <Library aria-hidden="true" />
                {t('runs.detail.library')}
              </Button>
            ) : null}
            {standalone && kind !== null && toolName !== undefined ? (
              <>
                <Button type="button" variant="outline" size="sm" disabled={busy === 'zip' || runAgainGone} aria-busy={busy === 'zip'} onClick={() => void download()}>
                  {busy === 'zip' ? <Loader2 className="motion-safe:animate-spin" aria-hidden="true" /> : <Download aria-hidden="true" />}
                  {t('runs.detail.download')}
                </Button>
                <Button type="button" variant="outline" size="sm" disabled={runAgainGone} onClick={() => void reveal()}>
                  <FolderSearch aria-hidden="true" />
                  {t('runs.detail.reveal')}
                </Button>
              </>
            ) : null}
          </>
        }
        headerExtra={
          <>
            <dl className="flex flex-wrap gap-x-5 gap-y-1 text-sm">
              {toolTitle === '' ? null : <Fact label={t('runs.detail.facts.tool')}>{toolTitle}</Fact>}
              <Fact label={t('runs.detail.facts.project')}>
                {standalone ? (
                  <span title={snapshot.projectPath}>{t('runs.noProject')}</span>
                ) : projectId !== null && onOpenProject !== undefined ? (
                  <Button type="button" variant="link" size="xs" className="h-auto p-0" title={snapshot.projectPath} onClick={() => onOpenProject(projectId)}>
                    {projectName}
                  </Button>
                ) : (
                  <span title={snapshot.projectPath}>{projectName}</span>
                )}
              </Fact>
              {startedAt !== null ? <Fact label={t('runs.detail.facts.started')}>{clockTime(startedAt * 1000)}</Fact> : null}
              {endedAt !== null ? <Fact label={t('runs.detail.facts.ended')}>{clockTime(endedAt * 1000)}</Fact> : null}
              {totalSeconds !== null ? <Fact label={t('runs.detail.facts.duration')}><span className="font-mono tabular-nums">{formatDuration(totalSeconds)}</span></Fact> : null}
              {aiTool !== null ? (
                <Fact label={t('runs.detail.facts.aiTool')}>
                  <span className="inline-flex items-center gap-1.5">
                    <ProviderIcon provider={aiTool} decorative />
                    {providerLabel(aiTool)}
                  </span>
                </Fact>
              ) : null}
            </dl>
            {standalone && runAgainGone ? <p className="text-sm text-muted-foreground">{t('runs.table.folderGone')}</p> : null}
            {live && steps.length > 0 ? (
              <div className="space-y-1">
                <div
                  role="progressbar"
                  aria-valuemin={0}
                  aria-valuemax={100}
                  aria-valuenow={Math.round((doneCount / steps.length) * 100)}
                  aria-valuetext={current === null ? '' : t('runs.detail.progressTitle', { current: current.index + 1, total: steps.length, title: current.step.title })}
                  aria-label={t('runs.detail.stepsLabel')}
                  className="flex gap-1"
                >
                  {steps.length <= 8 ? (
                    steps.map((step) => (
                      <span
                        key={step.id}
                        className={cn('h-1.5 flex-1 rounded-full', step.status === 'done' ? 'bg-emerald-600 dark:bg-emerald-400' : step.status === 'running' ? 'bg-primary motion-safe:animate-pulse' : 'bg-muted')}
                      />
                    ))
                  ) : (
                    <span className="h-1.5 flex-1 overflow-hidden rounded-full bg-muted">
                      <span className="block h-full bg-primary" style={{ width: `${(doneCount / steps.length) * 100}%` }} />
                    </span>
                  )}
                </div>
                <p className="text-xs text-muted-foreground">{current === null ? '' : t('runs.detail.progressTitle', { current: current.index + 1, total: steps.length, title: current.step.title })}</p>
              </div>
            ) : null}
          </>
        }
      >
        {/* One region for the whole screen, mounted from the start so a change is announced: the current
            step and its status, never the timer. */}
        <p role="status" className="sr-only">
          {live && current !== null ? COPY.run.currentStatus(current.step.title, COPY.run.status[current.step.status]) : ''}
        </p>

        <div className="lg:grid lg:grid-cols-[minmax(0,1fr)_20rem] lg:gap-6">
          <div className="min-w-0 space-y-5">
            {approval !== null ? <ApprovalPanel key={approval.step} projectPath={snapshot.projectPath} approval={approval} onResumed={onResumed} /> : null}

            {snapshot.problem !== null ? (
              <Alert variant="destructive" role="alert">
                <CircleAlert aria-hidden="true" />
                <AlertTitle>{COPY.run.end.problem}</AlertTitle>
                <AlertDescription>
                  <p>{snapshot.problem}</p>
                </AlertDescription>
              </Alert>
            ) : null}

            {kind === 'failed' ? (
              <Alert variant="destructive" role="status">
                <CircleAlert aria-hidden="true" />
                <AlertTitle>
                  {failedStep !== undefined
                    ? t('runs.detail.failedTitle', { step: failedIndex + 1, title: failedStep.title })
                    : neverStarted
                      ? t('runs.detail.neverStarted')
                      : // A resumed run that fails again while preparing has finished steps: "before its first step" would be false.
                      t(snapshot.steps.some((step) => step.status === 'done') ? 'runs.detail.failedPlain' : 'runs.detail.failedGeneric')}
                </AlertTitle>
                <AlertDescription>
                  {failedStep !== undefined ? (
                    <p>{t('runs.detail.failedBody')}</p>
                  ) : failureReason !== undefined ? (
                    <p className="break-words whitespace-pre-wrap">{failureReason.message}</p>
                  ) : snapshot.problem === null ? (
                    <p>{t('runs.detail.failedNoReason')}</p>
                  ) : null}
                  {repair === 'store-access' ? (
                    // The button that tries again is the header's: Resume for a project run, Run again for a tool.
                    <RepairAccess nextAction={primary === null ? null : isTool ? t('runs.detail.runAgain') : t('runs.detail.resume')} onRunningChange={setRepairing} />
                  ) : null}
                  {!readOnly && primary !== null ? <div className="mt-2">{primary}</div> : null}
                </AlertDescription>
              </Alert>
            ) : kind === 'needs-input' && (readOnly || approval === null) ? (
              <Alert role="status">
                <Hand aria-hidden="true" />
                <AlertTitle>{t('runs.detail.waitingTitle')}</AlertTitle>
                <AlertDescription>
                  <p>
                    {waitingTool
                      ? t(past?.entry?.waiting_on === 'decision' || !readOnly ? 'runs.detail.waitingToolDecision' : 'runs.detail.waitingToolApproval')
                      : past?.entry?.waiting_on === 'decision'
                        ? t('runs.detail.waitingDecision')
                        : t('runs.detail.waitingApproval')}
                  </p>
                  {waitingTool && runAgainButton !== null ? <div className="mt-2">{runAgainButton}</div> : null}
                </AlertDescription>
              </Alert>
            ) : kind === 'stopped' ? (
              <Alert role="status">
                <OctagonX aria-hidden="true" />
                <AlertTitle>{tone === 'interrupted' ? t('runs.detail.interruptedTitle') : t('runs.detail.cancelledTitle')}</AlertTitle>
                <AlertDescription>
                  <p>{tone === 'interrupted' ? t('runs.detail.interruptedBody') : t('runs.detail.cancelledBody')}</p>
                </AlertDescription>
              </Alert>
            ) : null}

            {otherMessages.length > 0 ? (
              <section aria-labelledby={scopedId('run-messages-heading')} className="space-y-2">
                <h3 id={scopedId('run-messages-heading')} className="text-sm font-semibold">
                  {t('runs.detail.messages')}
                </h3>
                <ActivityLog entries={otherMessages} label={t('runs.detail.messages')} />
              </section>
            ) : null}

            {neverStarted ? null : <section aria-labelledby={scopedId('run-done-heading')} className="space-y-2">
              <h3 id={scopedId('run-done-heading')} className="text-sm font-semibold">
                {t('runs.detail.done')}
              </h3>
              <p className="text-sm">{summary}</p>
            </section>}

            {!neverStarted && (kind !== null || producedCount > 0) ? (
              <section aria-labelledby={scopedId('run-files-heading')} className="space-y-2">
                <h3 id={scopedId('run-files-heading')} className="text-sm font-semibold">
                  {producedCount > 0 ? t('runs.detail.filesCount', { count: producedCount }) : t('runs.detail.files')}
                </h3>
                <p className="text-xs text-muted-foreground">{standalone ? t('runs.detail.filesStandalone') : t('runs.detail.filesProject')}</p>
                <ProducedFiles projectPath={snapshot.projectPath} workflow={toolName} steps={stepArtifacts} loading={filesLoading} listed={!standalone && projectId !== null} />
              </section>
            ) : null}

            <section aria-labelledby={scopedId('run-activity-heading')} className="space-y-2">
              <div className="flex items-center justify-between gap-2">
                <h3 id={scopedId('run-activity-heading')} className="text-sm font-semibold">
                  {t('runs.detail.activity')}
                </h3>
                <div className="flex items-center gap-1">
                  <Button type="button" variant="ghost" size="xs" onClick={() => void saveRunLog(t, snapshot.projectPath, snapshot.workflow ?? undefined, snapshot.run_id ?? past?.runId ?? undefined)}>
                    <FileDown aria-hidden="true" />
                    {t('runs.log.download')}
                  </Button>
                  {neverStarted ? null : (
                    <Button type="button" variant="ghost" size="xs" aria-expanded={showActivity} aria-controls={activityId} onClick={() => setActivityOpen(!showActivity)}>
                      {showActivity ? t('runs.detail.hideDetails') : t('runs.detail.showDetails')}
                    </Button>
                  )}
                </div>
              </div>
              <p className="text-xs text-muted-foreground">{t('runs.log.privacy')}</p>
              <ol id={activityId} hidden={!showActivity} className="space-y-2">
                {/* Mounted only while unfolded: a folded gallery would ask for the same thumbnails a second time. */}
                {(showActivity ? snapshot.steps : []).map((step, index) => (
                  <StepCard
                    key={step.id}
                    projectPath={snapshot.projectPath}
                    step={step}
                    index={index}
                    open={opened[step.id] ?? defaultOpen(step, artifacts[step.id])}
                    onToggle={toggle}
                    activity={activityByStep.get(step.id) ?? NO_ACTIVITY}
                    artifacts={artifacts[step.id]}
                    runsAgent={runsAgent(definition, step.id)}
                    isApproval={isApprovalStep(definition, step.id)}
                    onRetryDocuments={retry}
                    workflow={toolName}
                  />
                ))}
              </ol>
            </section>

            {isTool && hasPreRunAnswers(kept?.clarification) ? <PreRunAnswers clarification={kept.clarification} /> : null}
          </div>

          {neverStarted ? null : <aside className="mt-5 space-y-5 lg:mt-0">
            <section aria-labelledby={scopedId('run-steps-heading')} className="space-y-2 rounded-lg border bg-card p-4">
              <h3 id={scopedId('run-steps-heading')} className="text-sm font-semibold">
                {t('runs.detail.steps')}
              </h3>
              <ol className="space-y-2">
                {steps.map((step, index) => {
                  const notRun = kind !== null && step.status === 'pending';
                  const seconds = stepSeconds(step, now);
                  return (
                    <li key={step.id} className="flex items-start justify-between gap-2 text-sm">
                      <div className="min-w-0">
                        <p className={cn('truncate', notRun && 'text-muted-foreground')} title={step.title}>
                          {index + 1}. {step.title}
                        </p>
                        {notRun ? <p className="text-xs text-muted-foreground">{t('runs.detail.stepNotRun')}</p> : step.status !== 'done' ? <StepStatus status={step.status} approval={isApprovalStep(definition, step.id)} /> : null}
                      </div>
                      {seconds !== null && !isApprovalStep(definition, step.id) ? <span className="shrink-0 font-mono text-xs tabular-nums">{formatDuration(seconds)}</span> : null}
                    </li>
                  );
                })}
              </ol>
              {kind !== null && workingSeconds !== null ? (
                <p className="flex justify-between border-t pt-2 text-sm font-medium">
                  <span>{t('runs.detail.total')}</span>
                  <span className="font-mono tabular-nums">{formatDuration(workingSeconds)}</span>
                </p>
              ) : null}
            </section>

            <section aria-labelledby={scopedId('run-inputs-heading')} className="space-y-2 rounded-lg border bg-card p-4">
              <h3 id={scopedId('run-inputs-heading')} className="text-sm font-semibold">
                {t('runs.detail.inputs')}
              </h3>
              <dl className="space-y-2 text-sm">
                <div>
                  <dt className="text-xs text-muted-foreground">{t('runs.detail.inputsFile')}</dt>
                  {names.length > 0 ? (
                    names.map((name) => (
                      <dd key={name} className="truncate" title={name}>
                        {name}
                        {name.includes('.') ? <span className="text-muted-foreground"> · {name.split('.').at(-1)?.toUpperCase()}</span> : null}
                      </dd>
                    ))
                  ) : (
                    <dd className="text-muted-foreground">{t('runs.detail.inputsNone')}</dd>
                  )}
                </div>
                <div>
                  <dt className="text-xs text-muted-foreground">{t('runs.detail.inputsProject')}</dt>
                  <dd title={snapshot.projectPath}>{standalone ? t('runs.noProject') : projectName}</dd>
                </div>
                <div>
                  <dt className="text-xs text-muted-foreground">{t('runs.detail.inputsName')}</dt>
                  <dd className="break-words">{title}</dd>
                </div>
                {aiTool !== null ? (
                  <div>
                    <dt className="text-xs text-muted-foreground">{t('runs.detail.inputsAiTool')}</dt>
                    <dd>{providerLabel(aiTool)}</dd>
                  </div>
                ) : null}
              </dl>
            </section>
          </aside>}
        </div>

        <StopRunDialog open={confirmStop} onOpenChange={setConfirmStop} tool={isTool} onConfirm={() => void stop()} />
      </PageLayout>
    </RunRefContext.Provider>
  );
}

function Fact({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex items-center gap-1.5">
      <dt className="text-muted-foreground">{label}:</dt>
      <dd>{children}</dd>
    </div>
  );
}
