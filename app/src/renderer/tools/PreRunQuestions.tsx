import { useEffect, useId, useRef, useState } from 'react';
import { FileDown, Loader2, Play, RefreshCw, X } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { Label } from '@/components/ui/label';
import { Textarea } from '@/components/ui/textarea';
import type { WorkflowCheck } from '../../shared/api.js';
import { CLARIFY_ANSWER_MAX, CLARIFY_ROUND_CAP, hasMarker } from '../../shared/clarify.js';
import { useT } from '../i18n/LanguageProvider.js';
import type { SectionState } from '../newProject/intakeModel.js';
import { SectionProblems } from '../newProject/SectionProblems.js';
import { SectionTitle } from '../newProject/SectionTitle.js';
import { useCopy } from '../newProject/copy.js';
import { RepairAccess } from '../RepairAccess.js';
import { canCheckAgain, isChecking, markerField, type ClarifyState } from './clarifyModel.js';
import { useToolsCopy } from './copy.js';

export interface PreRunQuestionsProps {
  readonly state: ClarifyState;
  /** The latest line of work the running check reported; the CLI's own text. */
  readonly activity: string | null;
  /** The run is being started: nothing here changes meanwhile. */
  readonly disabled: boolean;
  /** The destination cannot take a run now: nothing here starts a check or a run, the fields stay editable. */
  readonly notReady: boolean;
  /** Saves the failed check's log; absent when there is none to save. */
  readonly onDownloadLog?: (() => void) | undefined;
  readonly onEdit: (id: string, text: string) => void;
  readonly onUseRecommendation: (id: string) => void;
  readonly onCheckAgain: () => void;
  readonly onRunAnyway: () => void;
  /** Stops the running check. */
  readonly onCancel: () => void;
  /** Leaves the cap's choice with the answers kept and nothing started. */
  readonly onDismiss: () => void;
  /** Asks again after a failure. */
  readonly onRetry: () => void;
}

function sectionState(state: ClarifyState): SectionState {
  if (isChecking(state)) return 'checking';
  if (state.phase === 'failed') return 'problem';
  if (state.phase === 'clear') return 'ok';
  return 'optional';
}

/**
 * The tool's pre-run check on the intake (ADR-0120, S22 to S30): what it is doing, the numbered
 * questions with one field each, and the choices that come with them. The model owns every
 * transition; this only draws the state and says what the user pressed.
 */
export function PreRunQuestions({ state, activity, disabled, notReady, onDownloadLog, onEdit, onUseRecommendation, onCheckAgain, onRunAnyway, onCancel, onDismiss, onRetry }: PreRunQuestionsProps) {
  const COPY = useToolsCopy().intake.clarify;
  // The problem box's own button asks again after a failure: what a repair points at.
  const recheckLabel = useCopy().intake.checks.recheck;
  const [repairing, setRepairing] = useState(false);
  const headingId = useId();
  const t = useT();
  const checking = isChecking(state);
  const showFields = state.fields.length > 0;
  const firstField = useRef<HTMLTextAreaElement | null>(null);
  const cancelButton = useRef<HTMLButtonElement | null>(null);
  const heading = useRef<HTMLHeadingElement | null>(null);

  // Focus follows the check, so a keyboard user is never left on a button that went away: Cancel while it runs, the first
  // field when it brings questions, and this section's heading after a cancel or a failure.
  const wasChecking = useRef(false);
  useEffect(() => {
    const was = wasChecking.current;
    wasChecking.current = checking;
    if (checking && !was) cancelButton.current?.focus();
    else if (!checking && was) {
      if (state.notice === 'cancelled' || state.phase === 'failed' || state.phase === 'cancelled') heading.current?.focus();
      else if (state.phase === 'questions' || state.phase === 'cap-reached') firstField.current?.focus();
    }
  }, [checking, state.phase, state.notice]);

  const failedMessage = state.phase === 'failed' ? state.failure?.message : undefined;
  const status =
    state.phase === 'checking'
      ? COPY.checking
      : state.phase === 'rechecking'
        ? COPY.rechecking
        : state.phase === 'questions'
          ? COPY.questions(state.fields.length)
          : state.phase === 'cap-reached'
            ? COPY.capReached(CLARIFY_ROUND_CAP)
            : state.phase === 'clear'
              ? COPY.clear
              : state.notice === 'stale'
                ? COPY.stale
                : state.notice === 'cancelled'
                  ? COPY.cancelled
                  : state.phase === 'idle' || state.phase === 'cancelled'
                    ? showFields
                      ? COPY.prefilled
                      : COPY.idle
                    : '';
  const failure: WorkflowCheck[] =
    state.phase === 'failed' && state.failure !== null
      ? [
          {
            id: 'clarify',
            ok: false,
            message: state.failure.message,
            fix: state.failure.signin !== null ? COPY.signinFix : COPY.failedFix,
            ...(state.failure.signin !== null ? { command: state.failure.signin } : {}),
          },
        ]
      : [];
  const explanation = state.phase === 'failed' ? state.failure?.answer : undefined;
  const blocked = markerField(state) !== null;
  const lock = disabled || checking;

  return (
    <section aria-labelledby={headingId} aria-busy={checking} className="space-y-4 rounded-md border p-3">
      <div className="flex flex-wrap items-center gap-3">
        <SectionTitle id={headingId} icon="questions" state={sectionState(state)} headingRef={heading}>
          {COPY.title}
        </SectionTitle>
        {state.round > 0 && (state.phase === 'questions' || state.phase === 'cap-reached' || checking) ? (
          <span className="rounded-full border px-2 py-0.5 text-xs text-muted-foreground">{COPY.round(Math.min(checking ? state.round + 1 : state.round, CLARIFY_ROUND_CAP), CLARIFY_ROUND_CAP)}</span>
        ) : null}
      </div>

      {/* Always mounted, so a change of state is announced. */}
      <div aria-live="polite" className="space-y-1 text-sm text-muted-foreground">
        {/* A failure is already on screen below, so here it is only for a screen reader. */}
        {failedMessage !== undefined ? <p className="sr-only">{failedMessage}</p> : <p>{status}</p>}
        {/* A cancelled re-check returns to its questions, whose status would otherwise hide that it was cancelled. */}
        {state.notice === 'cancelled' && (state.phase === 'questions' || state.phase === 'cap-reached') ? <p>{COPY.cancelled}</p> : null}
      </div>

      {checking ? (
        <div className="flex flex-wrap items-center gap-3">
          <Loader2 className="size-4 text-muted-foreground motion-safe:animate-spin" aria-hidden="true" />
          {activity !== null ? <span className="min-w-0 flex-1 truncate text-xs text-muted-foreground">{activity}</span> : <span className="flex-1" />}
          <Button ref={cancelButton} type="button" variant="outline" size="sm" onClick={onCancel}>
            <X aria-hidden="true" />
            {COPY.cancel}
          </Button>
        </div>
      ) : null}

      {state.phase === 'questions' || state.phase === 'cap-reached' || showFields ? (
        <>
          {state.phase === 'questions' || state.phase === 'cap-reached' ? <p className="text-sm">{COPY.intro}</p> : null}
          <ol role="list" className="list-none space-y-4 p-0">
            {state.fields.map((field, index) => (
              <Question
                key={field.id}
                field={field}
                disabled={lock}
                inputRef={index === 0 ? firstField : undefined}
                onEdit={(text) => onEdit(field.id, text)}
                onUseRecommendation={() => onUseRecommendation(field.id)}
              />
            ))}
          </ol>
        </>
      ) : null}

      <SectionProblems
        problems={failure}
        onRecheck={onRetry}
        recheckDisabled={repairing || notReady}
        checking={false}
        onOpenIntegrations={undefined}
        renderDetail={explanation !== undefined ? () => <Explanation text={explanation} /> : undefined}
      />
      {state.phase === 'failed' && onDownloadLog !== undefined ? (
        <div className="flex flex-wrap items-center gap-2">
          <Button type="button" variant="outline" size="xs" onClick={onDownloadLog}>
            <FileDown aria-hidden="true" />
            {t('runs.log.download')}
          </Button>
          <p className="text-xs text-muted-foreground">{t('runs.log.privacy')}</p>
        </div>
      ) : null}
      {state.phase === 'failed' && state.failure?.repair === 'store-access' ? <RepairAccess nextAction={recheckLabel} onRunningChange={setRepairing} /> : null}

      {state.phase === 'questions' || state.phase === 'cap-reached' ? (
        <div className="flex flex-wrap items-center gap-2">
          {canCheckAgain(state) ? (
            <Button type="button" variant="outline" size="sm" disabled={lock || blocked || notReady} onClick={onCheckAgain}>
              <RefreshCw aria-hidden="true" />
              {COPY.checkAgain}
            </Button>
          ) : null}
          {state.phase === 'cap-reached' ? (
            <>
              <Button type="button" size="sm" disabled={lock || blocked || notReady} onClick={onRunAnyway}>
                <Play aria-hidden="true" />
                {COPY.runAnyway}
              </Button>
              <Button type="button" variant="outline" size="sm" disabled={lock} onClick={onDismiss}>
                {COPY.cancel}
              </Button>
            </>
          ) : null}
        </div>
      ) : null}
    </section>
  );
}

/** What the session itself said about a failed check: untrusted text, drawn as text and bounded so the buttons stay in view. */
function Explanation({ text }: { text: string }) {
  const COPY = useToolsCopy().intake.clarify;
  const labelId = useId();
  return (
    <div className="space-y-1">
      <p id={labelId} className="text-xs font-medium text-muted-foreground">
        {COPY.explanationLabel}
      </p>
      {/* Focusable, so a keyboard user can scroll it. */}
      <div role="region" aria-labelledby={labelId} tabIndex={0} className="max-h-40 overflow-y-auto rounded-md bg-muted/50 p-2 text-xs break-words whitespace-pre-wrap outline-none [overflow-wrap:anywhere] focus-visible:ring-[3px] focus-visible:ring-ring/50">
        {text}
      </div>
    </div>
  );
}

function Question({
  field,
  disabled,
  inputRef,
  onEdit,
  onUseRecommendation,
}: {
  field: ClarifyState['fields'][number];
  disabled: boolean;
  inputRef: React.Ref<HTMLTextAreaElement> | undefined;
  onEdit: (text: string) => void;
  onUseRecommendation: () => void;
}) {
  const COPY = useToolsCopy().intake.clarify;
  const fieldId = useId();
  const hintId = useId();
  const counterId = useId();
  const errorId = useId();
  const refused = hasMarker(field.answer);
  const describedBy = [field.recommended !== null ? hintId : null, counterId, refused ? errorId : null].filter((id): id is string => id !== null).join(' ');
  return (
    <li className="space-y-1.5">
      {/* The question is the CLI's own text, drawn as text. */}
      <Label htmlFor={fieldId} className="break-words leading-snug">
        {COPY.question(field.n, field.text)}
      </Label>
      {field.recommended !== null ? (
        <div className="flex flex-wrap items-center gap-2">
          <p id={hintId} className="min-w-0 flex-1 break-words text-xs text-muted-foreground">
            {COPY.recommended(field.recommended)}
          </p>
          <Button type="button" variant="outline" size="xs" disabled={disabled} aria-label={COPY.useRecommendationFor(field.n)} onClick={onUseRecommendation}>
            {COPY.useRecommendation}
          </Button>
        </div>
      ) : null}
      <Textarea
        id={fieldId}
        ref={inputRef}
        rows={2}
        value={field.answer}
        maxLength={CLARIFY_ANSWER_MAX}
        disabled={disabled}
        aria-invalid={refused}
        aria-describedby={describedBy}
        onChange={(event) => onEdit(event.target.value)}
      />
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground">
        {refused ? (
          <p id={errorId} role="alert" className="text-destructive">
            {COPY.answerMarker}
          </p>
        ) : (
          <span />
        )}
        <p id={counterId}>{COPY.counter(field.answer.length, CLARIFY_ANSWER_MAX)}</p>
      </div>
    </li>
  );
}
