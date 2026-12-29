import { useEffect, useRef, useState } from 'react';
import { Loader2, ShieldCheck } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { AppDialog } from '../components/AppDialog.js';
import type { OperationResult, StoreAccessReport } from '../shared/api.js';
import type { MessageKey, Translate } from '../shared/i18n/index.js';
import { useT } from './i18n/LanguageProvider.js';
import { Problem } from './Problem.js';
import { toastFailure, toastRefusal, toastResult } from './toasts.js';

/** The states that mean Codex's sandbox can read what it needs, each with what to say. Every other state is a failure. */
const DONE: Partial<Record<StoreAccessReport['state'], MessageKey>> = {
  repaired: 'shell.repair.repaired',
  granted: 'shell.repair.alreadyReadable',
  'already-readable': 'shell.repair.alreadyReadable',
  'not-applicable': 'shell.repair.notApplicable',
};

/** The CLI's reason codes for a folder; a code this app does not know is said as another problem. */
const REASONS: Readonly<Record<string, MessageKey>> = {
  'no-grant': 'shell.repair.reason.noGrant',
  deny: 'shell.repair.reason.deny',
  'not-listable': 'shell.repair.reason.notListable',
  'not-inherited': 'shell.repair.reason.notInherited',
  link: 'shell.repair.reason.link',
  network: 'shell.repair.reason.network',
  'not-a-folder': 'shell.repair.reason.notAFolder',
  'hard-link': 'shell.repair.reason.hardLink',
  'no-attributes': 'shell.repair.reason.noAttributes',
  'too-large': 'shell.repair.reason.tooLarge',
};

/** Folders named on screen; the rest are only counted. */
export const REPAIR_PROBLEMS_SHOWN = 5;
const TOAST_ID = 'store-access-repair';

/** Why a repair did not work: the CLI's sentences, then the folders. Spans only, so a toast can hold it too. */
function failureBody(t: Translate, report: StoreAccessReport) {
  const shown = report.problems.slice(0, REPAIR_PROBLEMS_SHOWN);
  const more = report.problemCount - shown.length;
  return (
    <>
      {report.detail !== null ? <span className="block break-words whitespace-pre-wrap">{report.detail}</span> : null}
      {shown.length > 0 ? (
        <span role="list" className="block">
          {shown.map((problem, index) => (
            <span role="listitem" key={index} className="block [overflow-wrap:anywhere]">
              {problem.path}: {t(Object.hasOwn(REASONS, problem.reason) ? REASONS[problem.reason]! : 'shell.repair.reason.other')}
            </span>
          ))}
        </span>
      ) : null}
      {shown.length > 0 && more > 0 ? <span className="block">{t('shell.repair.more', { count: more })}</span> : null}
      {report.fix !== null ? <span className="block break-words whitespace-pre-wrap opacity-80">{report.fix}</span> : null}
    </>
  );
}

type Phase = { readonly phase: 'idle' } | { readonly phase: 'running' } | { readonly phase: 'answered'; readonly result: OperationResult<StoreAccessReport> };

/**
 * **Repair access**: offered beside a failure the CLI marked `repair: "store-access"`. It changes who may read devteam's
 * folders, so it runs only after the confirmation; trying again stays with the screen's own button (`nextAction`, its label).
 * A repair whose screen went away reports by toast.
 */
export function RepairAccess({ nextAction, onRunningChange }: { nextAction: string | null; onRunningChange?: ((running: boolean) => void) | undefined }) {
  const t = useT();
  const [state, setState] = useState<Phase>({ phase: 'idle' });
  const [confirming, setConfirming] = useState(false);
  const running = state.phase === 'running';
  const result = state.phase === 'answered' ? state.result : null;
  const doneKey = result?.ok === true ? DONE[result.data.state] : undefined;
  const done = doneKey !== undefined;
  const report = result?.ok === true && !done ? result.data : null;

  const mounted = useRef(true);
  const started = useRef(false);
  const outcome = useRef<HTMLParagraphElement | null>(null);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);
  // Whoever holds its own try-again button off meanwhile is told, also when this goes away.
  useEffect(() => {
    if (!running) return;
    onRunningChange?.(true);
    return () => onRunningChange?.(false);
  }, [running, onRunningChange]);
  // The button goes away on success: focus that was on it moves to what happened instead of falling to the page.
  useEffect(() => {
    if (done && document.activeElement === document.body) outcome.current?.focus();
  }, [done]);

  function reportAway(answer: OperationResult<StoreAccessReport>) {
    if (!answer.ok) return toastFailure(answer, TOAST_ID);
    const key = DONE[answer.data.state];
    if (key !== undefined) toastResult(answer, t(key), TOAST_ID);
    else toastRefusal(t('shell.repair.failed'), failureBody(t, answer.data), TOAST_ID);
  }

  async function repair() {
    setConfirming(false);
    if (started.current) return;
    started.current = true;
    setState({ phase: 'running' });
    let answer: OperationResult<StoreAccessReport>;
    try {
      answer = await window.devteam.storeAccessRepair();
    } catch (error) {
      answer = { ok: false, kind: 'unavailable', message: t('shell.ipc.unreachable', { error: String(error) }), exitCode: null, command: '(ipc)', durationMs: 0 };
    }
    started.current = false;
    if (mounted.current) setState({ phase: 'answered', result: answer });
    else reportAway(answer);
  }

  return (
    <div className="mt-2 space-y-2 text-sm text-foreground">
      {done ? null : (
        // `aria-disabled`, not `disabled`: the dialog hands focus back here when it closes.
        <Button
          type="button"
          variant="outline"
          size="sm"
          aria-haspopup="dialog"
          aria-disabled={running}
          className="aria-disabled:cursor-default aria-disabled:opacity-50"
          onClick={() => {
            if (!running) setConfirming(true);
          }}
        >
          {running ? <Loader2 className="motion-safe:animate-spin" aria-hidden="true" /> : <ShieldCheck aria-hidden="true" />}
          {running ? t('shell.repair.running') : t('shell.repair.button')}
        </Button>
      )}
      <AppDialog
        open={confirming}
        onOpenChange={setConfirming}
        title={t('shell.repair.title')}
        description={t('shell.repair.body')}
        footer={
          <>
            <Button type="button" variant="outline" onClick={() => setConfirming(false)}>
              {t('shell.repair.cancel')}
            </Button>
            <Button type="button" onClick={() => void repair()}>
              {t('shell.repair.button')}
            </Button>
          </>
        }
      >
        <p className="text-sm text-muted-foreground">{t('shell.repair.stays')}</p>
      </AppDialog>
      {/* Always mounted, so a change of state is announced. */}
      <div aria-live="polite" className="space-y-1">
        {running ? <p className="text-muted-foreground">{t('shell.repair.wait')}</p> : null}
        {doneKey !== undefined ? (
          <p ref={outcome} tabIndex={-1} className="outline-none">
            {t(doneKey)}
            {nextAction === null ? '' : ' ' + t('shell.repair.next', { action: nextAction })}
          </p>
        ) : null}
        {report !== null ? (
          <div className="space-y-1">
            <p className="font-medium">{t('shell.repair.failed')}</p>
            {failureBody(t, report)}
          </div>
        ) : null}
      </div>
      {result !== null && !result.ok ? <Problem problem={result} /> : null}
    </div>
  );
}
