import { useState } from 'react';
import { ExternalLink, Hand, Loader2, Play } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { Label } from '@/components/ui/label';
import { RadioGroup, RadioGroupItem } from '@/components/ui/radio-group';
import { cn } from '@/lib/utils';
import { WORKFLOW_NOTES_MAX, type WorkflowApproval, type WorkflowSnapshot } from '../../shared/api.js';
import { useScopedId } from '../navigation/tabScope.js';
import { useFocusOnMount } from '../onboarding/CopyButton.js';
import { toastAnswer } from '../toasts.js';
import { useCopy } from './copy.js';

type Phase = 'idle' | 'saving' | 'saved' | 'resuming';

/**
 * The decision a run stopped at (ADR-0086): the layouts to choose from, a way to look at them, and
 * an optional note. Approving records the choice with `workflow answer`, then resumes the run. The
 * label and thesis of each choice come from the CLI as plain text and are drawn as text only.
 */
export function ApprovalPanel({
  projectPath,
  approval,
  onResumed,
}: {
  projectPath: string;
  approval: WorkflowApproval;
  onResumed: (snapshot: WorkflowSnapshot) => void;
}) {
  const COPY = useCopy();
  const scopedId = useScopedId();
  const [choice, setChoice] = useState<string | null>(null);
  const [notes, setNotes] = useState('');
  const [phase, setPhase] = useState<Phase>('idle');
  const [problem, setProblem] = useState<string | null>(null);
  const busy = phase === 'saving' || phase === 'resuming';
  const headingRef = useFocusOnMount<HTMLHeadingElement>();
  const { preview } = approval;

  async function openPage() {
    if (preview === undefined) return;
    try {
      toastAnswer(
        await window.devteam.openWorkflowArtifact(projectPath, preview.step, preview.key),
        COPY.run.approval.pageOpened,
        COPY.run.approval.pageRefused,
        'workflow-approval-page',
      );
    } catch (error) {
      toastAnswer({ ok: false, message: String(error) }, '', COPY.run.approval.pageRefused, 'workflow-approval-page');
    }
  }

  async function resume() {
    setPhase('resuming');
    try {
      const answer = await window.devteam.workflowResume(projectPath);
      if (answer.started) onResumed(answer.snapshot);
      else if (answer.queued !== true) {
        setProblem(answer.message);
        setPhase('saved');
      }
    } catch (error) {
      setProblem(String(error));
      setPhase('saved');
    }
  }

  async function approve() {
    if (choice === null || busy) return;
    setProblem(null);
    // Answering again is safe while the step still waits, so a retry after a failed resume may also change the choice.
    setPhase('saving');
    try {
      const answer = await window.devteam.workflowAnswer(projectPath, approval.step, choice, notes.trim());
      if (!answer.ok) {
        setProblem(answer.message);
        setPhase('idle');
        return;
      }
    } catch (error) {
      setProblem(String(error));
      setPhase('idle');
      return;
    }
    setPhase('saved');
    await resume();
  }

  const over = notes.length > WORKFLOW_NOTES_MAX;
  const atLimit = notes.length >= WORKFLOW_NOTES_MAX;
  return (
    <section aria-labelledby={scopedId('approval-heading')} className="space-y-4 rounded-md border border-amber-600/50 p-4 dark:border-amber-400/50">
      <header className="space-y-1">
        <h3 id={scopedId('approval-heading')} ref={headingRef} tabIndex={-1} className="flex outline-hidden items-center gap-2 text-sm font-semibold">
          <Hand className="size-4 text-amber-700 dark:text-amber-400" aria-hidden="true" />
          {COPY.run.approval.title}
        </h3>
        <p className="text-sm text-muted-foreground">{COPY.run.approval.intro}</p>
      </header>
      {preview !== undefined ? (
        <Button type="button" variant="outline" size="sm" onClick={() => void openPage()}>
          <ExternalLink aria-hidden="true" />
          {COPY.run.approval.openPage}
        </Button>
      ) : null}
      <RadioGroup
        aria-label={COPY.run.approval.choices}
        value={choice ?? ''}
        disabled={busy}
        onValueChange={setChoice}
        className="grid gap-3 sm:grid-cols-3"
      >
        {approval.choices.map((entry) => (
          <div
            key={entry.id}
            className={cn('flex items-start gap-3 rounded-md border p-3', choice === entry.id && 'border-primary bg-primary/5')}
          >
            <RadioGroupItem id={scopedId(`approval-choice-${entry.id}`)} value={entry.id} className="mt-0.5" />
            <Label htmlFor={scopedId(`approval-choice-${entry.id}`)} className="block min-w-0 cursor-pointer space-y-1 leading-snug">
              <span className="block text-sm font-medium break-words">{entry.label}</span>
              <span className="block text-sm font-normal break-words text-muted-foreground">{entry.thesis}</span>
            </Label>
          </div>
        ))}
      </RadioGroup>
      <div className="space-y-1">
        <Label htmlFor={scopedId('approval-notes')}>{COPY.run.approval.notes}</Label>
        <textarea
          id={scopedId('approval-notes')}
          value={notes}
          rows={3}
          disabled={busy}
          maxLength={WORKFLOW_NOTES_MAX}
          aria-describedby={['approval-notes-hint', 'approval-notes-count', ...(atLimit ? ['approval-notes-limit'] : [])].map(scopedId).join(' ')}
          aria-invalid={over}
          onChange={(event) => setNotes(event.target.value)}
          className="w-full min-w-0 rounded-md border border-input bg-transparent px-3 py-2 text-sm shadow-xs outline-none focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50 disabled:cursor-not-allowed disabled:opacity-50 aria-invalid:border-destructive dark:bg-input/30"
        />
        <div className="flex justify-between gap-3 text-xs text-muted-foreground">
          <span id={scopedId('approval-notes-hint')}>{COPY.run.approval.notesHint}</span>
          <span id={scopedId('approval-notes-count')} className={cn('shrink-0 tabular-nums', over && 'text-destructive')}>
            {COPY.run.approval.notesCount(notes.length, WORKFLOW_NOTES_MAX)}
          </span>
        </div>
        {atLimit ? (
          <p id={scopedId('approval-notes-limit')} className="text-xs text-muted-foreground">
            {COPY.run.approval.notesLimit}
          </p>
        ) : null}
      </div>
      {problem !== null ? (
        <p role="alert" className="text-sm break-words whitespace-pre-wrap text-destructive">
          {phase === 'saved' ? COPY.run.approval.savedNotResumed : COPY.run.approval.answerRefused}: {problem}
        </p>
      ) : null}
      <div className="flex flex-wrap items-center justify-end gap-3">
        <p role="status" className="min-w-0 flex-1 text-xs text-muted-foreground">
          {phase === 'saving' ? COPY.run.approval.approving : phase === 'resuming' ? COPY.run.approval.resumingAfter : choice === null ? COPY.run.approval.pick : ''}
        </p>
        <Button type="button" disabled={choice === null || over || busy} onClick={() => void approve()}>
          {busy ? <Loader2 className="motion-safe:animate-spin" aria-hidden="true" /> : <Play aria-hidden="true" />}
          {COPY.run.approval.approve}
        </Button>
      </div>
    </section>
  );
}
