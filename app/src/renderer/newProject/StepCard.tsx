import { memo } from 'react';
import { CheckCircle2, ChevronRight, CircleSlash, Loader2, Lock, XCircle, type LucideIcon } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { cn } from '@/lib/utils';
import type { WorkflowActivityEntry, WorkflowStepState, WorkflowSubstepState } from '../../shared/api.js';
import { useScopedId } from '../navigation/tabScope.js';
import { ActivityLog } from './ActivityLog.js';
import { ArtifactPanel } from './ArtifactPanel.js';
import { useCopy } from './copy.js';
import { Elapsed } from './Elapsed.js';
import { StepStatus } from './stepStatus.js';
import type { ArtifactsState } from './useStepArtifacts.js';

/** How each part of a step is marked: a different shape per state, so the colour is never the only cue. */
const SUBSTEP_MARKS: Readonly<Record<WorkflowSubstepState['status'], { readonly icon: LucideIcon; readonly className: string }>> = {
  done: { icon: CheckCircle2, className: 'text-emerald-700 dark:text-emerald-400' },
  skipped: { icon: CircleSlash, className: 'text-muted-foreground' },
  failed: { icon: XCircle, className: 'text-destructive' },
  running: { icon: Loader2, className: 'text-muted-foreground motion-safe:animate-spin' },
};

/** One step of the run: a header that opens its details — parts, health-check findings, activity and documents. */
export const StepCard = memo(function StepCard({
  projectPath,
  step,
  index,
  open,
  onToggle,
  activity,
  artifacts,
  runsAgent,
  isApproval,
  onRetryDocuments,
  workflow,
}: {
  projectPath: string;
  step: WorkflowStepState;
  index: number;
  open: boolean;
  /** Stable across renders, so a step whose own data did not change is not drawn again. */
  onToggle: (stepId: string, open: boolean) => void;
  activity: readonly WorkflowActivityEntry[];
  artifacts: ArtifactsState | undefined;
  /** False for a step the CLI runs by itself (the project setup): it has parts, but no agent activity and no documents. */
  runsAgent: boolean;
  /** A step that waits for the person's decision: no agent, no estimate, no clock. */
  isApproval: boolean;
  onRetryDocuments: (stepId: string) => void;
  /** The standalone tool the run belongs to; absent for a project workflow. */
  workflow?: string | undefined;
}) {
  const COPY = useCopy();
  const bodyId = useScopedId()(`step-body-${step.id}`);
  // A step that has not started is locked: there is nothing in it to open yet. It reads as a
  // dashed, flat card with a lock in place of the chevron and a muted title, and it is not a
  // control (no button, so no tab stop and nothing announced as expandable).
  const locked = step.status === 'pending';
  const expanded = open && !locked;
  const header = (
    <>
      {locked ? (
        <Lock className="size-4 shrink-0 text-muted-foreground opacity-60" aria-hidden="true" />
      ) : (
        <ChevronRight className={cn('size-4 shrink-0 motion-safe:transition-transform', expanded && 'rotate-90')} aria-hidden="true" />
      )}
      <span className="w-5 shrink-0 text-sm text-muted-foreground">{index + 1}.</span>
      <span className={cn('min-w-0 flex-1 text-sm font-medium', locked && 'text-muted-foreground')}>{step.title}</span>
      {step.approx_minutes !== null && !isApproval ? <span className="hidden shrink-0 text-xs text-muted-foreground sm:inline">{COPY.run.minutes(step.approx_minutes)}</span> : null}
      {isApproval ? null : <Elapsed step={step} />}
      <StepStatus status={step.status} approval={isApproval} />
    </>
  );
  return (
    <li
      className={cn(
        'group rounded-md border bg-card motion-safe:transition-colors',
        step.status === 'running' && 'border-primary/50',
        step.status === 'done' && 'border-emerald-600/50 dark:border-emerald-400/50',
        locked && 'border-dashed bg-transparent',
      )}
    >
      <h3>
        {locked ? (
          <div className="flex w-full cursor-not-allowed items-center gap-3 px-3 py-2.5 text-left select-none">
            {header}
            <span className="sr-only">{COPY.run.locked}</span>
          </div>
        ) : (
          <button
            type="button"
            aria-expanded={expanded}
            aria-controls={expanded ? bodyId : undefined}
            onClick={() => onToggle(step.id, !open)}
            className="flex w-full items-center gap-3 rounded-md px-3 py-2.5 text-left outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50"
          >
            {header}
          </button>
        )}
      </h3>
      {expanded ? (
        <div id={bodyId} className="space-y-4 border-t px-4 py-3">
          {step.message !== null && step.message !== '' ? <p className="text-sm whitespace-pre-wrap break-words">{step.message}</p> : null}
          {step.substeps.length > 0 ? (
            <div className="space-y-1">
              <h4 id={`${bodyId}-parts`} className="text-xs font-semibold text-muted-foreground uppercase">
                {COPY.run.substeps}
              </h4>
              {/* One row per part, in three aligned columns: its state, its name, what happened. In a narrow window what happened goes under the name. */}
              <ul aria-labelledby={`${bodyId}-parts`} className="divide-y rounded-md border text-sm">
                {step.substeps.map((substep) => {
                  const mark = SUBSTEP_MARKS[substep.status];
                  return (
                    <li
                      key={substep.id}
                      className="grid grid-cols-[1rem_minmax(0,1fr)] items-start gap-x-3 px-3 py-1.5 sm:grid-cols-[1rem_minmax(0,12rem)_minmax(0,1fr)]"
                      data-status={substep.status}
                    >
                      <mark.icon className={cn('mt-0.5 size-4 shrink-0', mark.className)} aria-hidden="true" />
                      <span className="truncate font-medium" title={substep.title}>
                        {substep.title}
                      </span>
                      <span className="col-start-2 min-w-0 break-words text-muted-foreground sm:col-auto">
                        {/* The state in words too: always for a screen reader, on screen where the icon alone could be misread. */}
                        <span className={substep.status === 'done' ? 'sr-only' : 'mr-2 text-xs uppercase'}>{COPY.run.substepStatus[substep.status]}</span>{' '}
                        {substep.message !== null && substep.message !== '' ? substep.message : null}
                      </span>
                    </li>
                  );
                })}
              </ul>
            </div>
          ) : null}
          {step.findings.length > 0 ? (
            <div className="space-y-1">
              <h4 className="text-xs font-semibold text-muted-foreground uppercase">{COPY.run.findings}</h4>
              <ul className="space-y-1 text-sm">
                {step.findings.map((finding, at) => (
                  <li key={`${finding.category}-${at}`} className="space-y-0.5">
                    <p>
                      <span className="font-medium">{finding.level}</span> · {finding.category}: {finding.message}
                      {finding.fixed ? <span className="ml-2 rounded-full border border-emerald-600/40 px-2 py-0.5 text-xs text-emerald-700 dark:text-emerald-400">{COPY.run.fixed}</span> : null}
                    </p>
                    {finding.hint !== null ? <p className="text-xs text-muted-foreground">{finding.hint}</p> : null}
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
          {/* A step the CLI runs by itself has no agent, so no activity log and no documents to show. */}
          {runsAgent ? (
            <div className="space-y-1">
              <h4 className="text-xs font-semibold text-muted-foreground uppercase">{COPY.run.activity}</h4>
              <ActivityLog entries={activity} label={`${COPY.run.activity}: ${step.title}`} />
            </div>
          ) : null}
          {runsAgent && step.status === 'done' ? (
            <div className="space-y-1">
              <h4 className="text-xs font-semibold text-muted-foreground uppercase">{COPY.run.documents}</h4>
              {artifacts === undefined || artifacts.phase === 'loading' ? (
                <p className="text-sm text-muted-foreground">{COPY.run.loadingDocs}</p>
              ) : artifacts.phase === 'failed' ? (
                <div role="alert" className="space-y-2 text-sm">
                  <p className="text-destructive">{COPY.run.docsFailed}</p>
                  <p className="whitespace-pre-wrap break-words text-muted-foreground">{artifacts.message}</p>
                  <Button type="button" variant="outline" size="sm" onClick={() => onRetryDocuments(step.id)}>
                    {COPY.run.tryAgain}
                  </Button>
                </div>
              ) : (
                <ArtifactPanel projectPath={projectPath} stepId={step.id} stepTitle={step.title} artifacts={artifacts.artifacts} workflow={workflow} />
              )}
            </div>
          ) : null}
        </div>
      ) : null}
    </li>
  );
});
