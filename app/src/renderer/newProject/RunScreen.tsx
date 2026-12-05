import { useCallback, useMemo, useRef, useState } from 'react';
import { CheckCircle2, CircleAlert, Hand, Loader2, OctagonX, Play, RotateCcw, Square } from 'lucide-react';

import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import type { WorkflowActivityEntry, WorkflowDefinition, WorkflowSnapshot, WorkflowStepState } from '../../shared/api.js';
import { BackNav } from '../BackNav.js';
import { useFocusOnMount } from '../onboarding/CopyButton.js';
import { toastAnswer, toastRefusal } from '../toasts.js';
import { ApprovalPanel } from './ApprovalPanel.js';
import { StepCard } from './StepCard.js';
import { useCopy } from './copy.js';
import { useToolsCopy } from '../tools/copy.js';
import { ToolResults } from '../tools/ToolResults.js';
import { WrittenFiles } from '../tools/WrittenFiles.js';
import { formatDuration } from '../boardModel.js';
import { currentStep, endKind, groupActivity, pendingApproval, runSeconds, type EndKind } from './runModel.js';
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

/**
 * One folder's run, drawn from its snapshot: the steps, what each is doing and produced, and what
 * to do when it stopped. The run belongs to the main process; leaving this screen does not stop it.
 */
export function RunScreen({
  snapshot,
  definition,
  projectName,
  onBack,
  onResumed,
  onRunAgain,
}: {
  snapshot: WorkflowSnapshot;
  definition: WorkflowDefinition | undefined;
  /** The project's name in this app, else its folder's name: the screen's title. */
  projectName: string;
  onBack: () => void;
  onResumed: (snapshot: WorkflowSnapshot) => void;
  /** A standalone tool's failed or stopped run starts over from its intake; project runs resume instead. */
  onRunAgain?: (() => void) | undefined;
}) {
  const COPY = useCopy();
  const TOOLS = useToolsCopy();
  // A tool run is started again, never resumed: a failed one is run again in a new folder (spec app-tools S20).
  // A standalone run is a tool run even when the tool list did not load.
  const standalone = snapshot.destination === 'standalone';
  const toolName = definition?.kind === 'tool' ? definition.name : standalone ? (snapshot.workflow ?? undefined) : undefined;
  const isTool = toolName !== undefined || standalone;
  const [opened, setOpened] = useState<Readonly<Record<string, boolean>>>({});
  const [confirmStop, setConfirmStop] = useState(false);
  const [resuming, setResuming] = useState(false);
  const headingRef = useFocusOnMount<HTMLHeadingElement>();
  // Only a step an AI tool runs leaves documents; a built-in one is never asked for any.
  const agentSteps = useMemo(() => snapshot.steps.filter((step) => runsAgent(definition, step.id)), [snapshot.steps, definition]);
  const { byStep: artifacts, retry } = useStepArtifacts(snapshot.projectPath, agentSteps, toolName);
  const toggle = useCallback((stepId: string, open: boolean) => setOpened((previous) => ({ ...previous, [stepId]: open })), []);
  const grouped = useRef<ReadonlyMap<string, readonly WorkflowActivityEntry[]>>(new Map());
  const activityByStep = useMemo(() => {
    grouped.current = groupActivity(snapshot.activity, grouped.current);
    return grouped.current;
  }, [snapshot.activity]);
  const kind = endKind(snapshot);
  const current = currentStep(snapshot);
  const workflowTitle = definition?.title ?? snapshot.workflow;
  const live = kind === null;
  const approval = pendingApproval(snapshot);
  const failedStep = snapshot.steps.find((step) => step.id === snapshot.end?.failed_step);

  async function stop() {
    setConfirmStop(false);
    try {
      toastAnswer(await window.devteam.workflowStop(snapshot.projectPath), isTool ? TOOLS.run.stopping : COPY.run.stopping, isTool ? TOOLS.run.stopRefused : COPY.run.stopRefused, 'workflow-stop');
    } catch (error) {
      toastRefusal(isTool ? TOOLS.run.stopRefused : COPY.run.stopRefused, String(error), 'workflow-stop');
    }
  }

  async function resume() {
    setResuming(true);
    try {
      const answer = await window.devteam.workflowResume(snapshot.projectPath);
      if (answer.started) onResumed(answer.snapshot);
      else toastRefusal(COPY.run.resumeRefused, answer.message, 'workflow-resume');
    } catch (error) {
      toastRefusal(COPY.run.resumeRefused, String(error), 'workflow-resume');
    } finally {
      setResuming(false);
    }
  }

  const resumeButton = (
    <Button type="button" size="sm" disabled={resuming} onClick={() => void resume()}>
      {resuming ? <Loader2 className="motion-safe:animate-spin" aria-hidden="true" /> : <Play aria-hidden="true" />}
      {resuming ? COPY.run.resuming : COPY.run.resume}
    </Button>
  );

  const runAgainButton =
    onRunAgain === undefined ? null : (
      <Button type="button" size="sm" onClick={onRunAgain}>
        <RotateCcw aria-hidden="true" />
        {TOOLS.run.runAgain}
      </Button>
    );

  return (
    <section aria-labelledby="run-heading" className="mx-auto max-w-4xl space-y-4">
      <BackNav to={COPY.run.back} onBack={onBack} />
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 space-y-1">
          <h2 id="run-heading" ref={headingRef} tabIndex={-1} className="text-lg font-semibold outline-hidden">
            {standalone ? (workflowTitle ?? projectName) : projectName}
          </h2>
          {workflowTitle !== null && !standalone ? <p className="text-sm text-muted-foreground">{workflowTitle}</p> : null}
          {/* A standalone run's folder is the CLI's own; it is revealed from the results, never shown as a project. */}
          {standalone ? null : (
            <p className="truncate font-mono text-xs text-muted-foreground" title={snapshot.projectPath}>
              {COPY.run.project}: {snapshot.projectPath}
            </p>
          )}
          {current !== null ? (
            <p className="text-sm text-muted-foreground">
              {COPY.run.progress(kind === 'completed' ? snapshot.steps.length : current.index + 1, snapshot.steps.length)}
              {kind === 'completed' ? '' : `: ${current.step.title}`}
            </p>
          ) : (
            <p className="text-sm text-muted-foreground">
              {COPY.run.status.running}…
            </p>
          )}
        </div>
        {live ? (
          <Button type="button" variant="outline" size="sm" onClick={() => setConfirmStop(true)}>
            <Square aria-hidden="true" />
            {COPY.run.stop}
          </Button>
        ) : null}
      </header>

      {/* One region for the whole screen, mounted from the start so a change is announced: the current
          step and its status, never the timer. */}
      <p role="status" className="sr-only">
        {current === null ? '' : COPY.run.currentStatus(current.step.title, COPY.run.status[current.step.status])}
      </p>

      {/* Resuming without an answer would stop at the same step again, so the panel's own button replaces Resume. */}
      <EndNotice
        kind={kind}
        failedStep={failedStep}
        totalSeconds={kind === 'completed' ? runSeconds(snapshot.steps, (stepId) => isApprovalStep(definition, stepId)) : null}
        resumeButton={isTool ? runAgainButton : approval === null ? resumeButton : null}
        tool={isTool}
      />

      {isTool && kind !== null ? (
        standalone ? (
          toolName !== undefined ? <ToolResults projectPath={snapshot.projectPath} workflow={toolName} files={snapshot.end?.written} /> : null
        ) : (
          <WrittenFiles files={snapshot.end?.written} />
        )
      ) : null}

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

      <ol className="space-y-2">
        {snapshot.steps.map((step, index) => (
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

      <Dialog open={confirmStop} onOpenChange={setConfirmStop}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{isTool ? TOOLS.run.stopTitle : COPY.run.stopTitle}</DialogTitle>
            <DialogDescription>{isTool ? TOOLS.run.stopBody : COPY.run.stopBody}</DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => setConfirmStop(false)}>
              {COPY.run.keepRunning}
            </Button>
            <Button type="button" variant="destructive" onClick={() => void stop()}>
              {isTool ? TOOLS.run.stopConfirm : COPY.run.stopConfirm}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </section>
  );
}

function EndNotice({
  kind,
  failedStep,
  totalSeconds,
  resumeButton,
  tool,
}: {
  kind: EndKind | null;
  failedStep: WorkflowStepState | undefined;
  /** The run's working time, shown when it completed. */
  totalSeconds: number | null;
  resumeButton: React.ReactNode;
  /** A standalone tool run: its own wording, since it is run again and never resumed. */
  tool: boolean;
}) {
  const COPY = useCopy();
  const TOOLS = useToolsCopy();
  if (kind === null) return null;
  const end = COPY.run.end;
  if (kind === 'completed') {
    return (
      <Alert role="status">
        <CheckCircle2 className="text-emerald-600 dark:text-emerald-400" aria-hidden="true" />
        <AlertTitle className="line-clamp-none flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
          <span>{tool ? TOOLS.run.completedTitle : end.completedTitle}</span>
          {totalSeconds !== null ? (
            <span className="shrink-0 text-xs font-normal text-muted-foreground">
              {end.totalTime} <span className="font-mono tabular-nums text-foreground">{formatDuration(totalSeconds)}</span>
            </span>
          ) : null}
        </AlertTitle>
        <AlertDescription>
          <p>{tool ? TOOLS.run.completedBody : end.completedBody}</p>
        </AlertDescription>
      </Alert>
    );
  }
  const Icon = kind === 'failed' ? CircleAlert : kind === 'needs-input' ? Hand : OctagonX;
  const heading = kind === 'failed' ? end.failedTitle : kind === 'needs-input' ? end.needsInputTitle : tool ? TOOLS.run.stoppedTitle : end.stoppedTitle;
  const message = failedStep?.message ?? null;
  return (
    <Alert role="status" {...(kind === 'failed' ? { variant: 'destructive' as const } : {})}>
      <Icon aria-hidden="true" />
      <AlertTitle>{heading}</AlertTitle>
      <AlertDescription>
        {failedStep !== undefined ? <p>{kind === 'failed' ? end.failedAt(failedStep.title) : failedStep.title}</p> : null}
        {message !== null && message !== '' ? <p className="whitespace-pre-wrap break-words">{message}</p> : null}
        {kind === 'needs-input' ? <p>{tool ? TOOLS.run.needsInputBody : end.needsInputBody}</p> : null}
        {kind === 'stopped' ? <p>{tool ? TOOLS.run.stoppedBody : end.stoppedBody}</p> : null}
        {kind === 'failed' && tool ? <p>{TOOLS.run.failedBody}</p> : null}
        {resumeButton !== null ? <div className="mt-2">{resumeButton}</div> : null}
      </AlertDescription>
    </Alert>
  );
}
