import { useEffect, useState } from 'react';
import { CheckCircle2, Info, Loader2, XCircle } from 'lucide-react';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Hint } from '@/components/ui/tooltip';
import type { PluginAction, PluginRunResult, ProjectRecord } from '../../shared/api.js';
import { useScopedId } from '../navigation/tabScope.js';
import { Problem } from '../Problem.js';
import { useAction } from '../useOperation.js';
import { formatNumber, regionalLocale } from '../i18n/format.js';
import { useT } from '../i18n/LanguageProvider.js';
import type { Translate } from '../../shared/i18n/index.js';

export function formatDuration(ms: number): string {
  return ms < 1000 ? `${Math.round(ms)} ms` : `${formatNumber(ms / 1000, regionalLocale(), { minimumFractionDigits: 1, maximumFractionDigits: 1, useGrouping: false })} s`;
}

/** What a `config` action's answer did to the form, kept as a fact so it reads in the language shown now. */
export interface ProposalNotice {
  readonly filled: boolean;
  readonly skipped: readonly string[];
}

export function proposalText(notice: ProposalNotice, t: Translate): string {
  const base = t(notice.filled ? 'integrations.plugin.proposalFilled' : 'integrations.plugin.proposalSame');
  if (notice.skipped.length === 0) return base;
  const skipped = t(notice.skipped.length === 1 ? 'integrations.plugin.proposalSkippedOne' : 'integrations.plugin.proposalSkippedMany', {
    count: notice.skipped.length,
    keys: notice.skipped.join(', '),
  });
  return `${base} ${skipped}`;
}

type Notice = { readonly kind: 'nothing' } | { readonly kind: 'proposal'; readonly proposal: ProposalNotice };

/**
 * One button per manifest action, and its result.
 *
 * What the result means depends only on the action's declared `output`: `config` answers are
 * handed to `onProposal` to fill the form's draft (never saved from here), `json` is shown
 * as text, `log` as a collapsible tail. A script that exited non-zero arrives as a normal
 * answer with `ok: false` and is shown as a failure with its tail — it is not a CLI error.
 */
export function ActionRow({
  projectId,
  pluginName,
  action,
  disabledReason,
  managedRepairAvailable,
  onProposal,
  onRan,
  onRunningChange,
}: {
  projectId: ProjectRecord['project_id'];
  pluginName: string;
  action: PluginAction;
  /** Why the button cannot be used right now, or `null`. */
  disabledReason: string | null;
  /** A missing requirement has an in-app repair, so stale terminal advice stays out of the way. */
  managedRepairAvailable: boolean;
  /** Fill the form with a `config` action's answer; returns what it did, for the sentence to show. */
  onProposal: (output: Readonly<Record<string, unknown>>) => ProposalNotice;
  /** The action may have changed what the card shows (status, built files); reload it. */
  onRan: () => void;
  /** Reports whether this action is running, so leaving the screen can warn. */
  onRunningChange: (actionId: string, running: boolean) => void;
}) {
  const t = useT();
  const scoped = useScopedId();
  const runner = useAction(() => window.devteam.runPluginAction(projectId, pluginName, action.id));
  const [notice, setNotice] = useState<Notice | null>(null);
  const pending = runner.state.phase === 'pending';
  const result = runner.state.phase === 'done' ? runner.state.result : null;
  const idle = disabledReason === null && !pending;

  useEffect(() => {
    onRunningChange(action.id, pending);
    return () => onRunningChange(action.id, false);
  }, [action.id, pending, onRunningChange]);

  async function click() {
    setNotice(null);
    const answer = await runner.run();
    if (!answer.ok) {
      onRan();
      return;
    }
    if (action.output === 'config' && answer.data.ok) {
      setNotice(
        answer.data.output === null || isEmptyProposal(answer.data.output)
          ? { kind: 'nothing' }
          : { kind: 'proposal', proposal: onProposal(answer.data.output) },
      );
    }
    if (action.output !== 'config' || action.writes) onRan();
  }

  const helpId = scoped(`${pluginName}-${action.id}-help`);
  const button = (
    <Button type="button" variant="outline" size="sm" disabled={!idle} aria-describedby={action.help !== null ? helpId : undefined} onClick={() => void click()}>
      {pending ? <Loader2 className="animate-spin" aria-hidden="true" /> : null}
      {pending ? t('integrations.action.running') : action.label}
    </Button>
  );

  return (
    <div className="space-y-2 py-3">
      <div className="flex flex-wrap items-center gap-3">
        {disabledReason !== null ? (
          <Hint content={disabledReason}>
            <span className="inline-flex">{button}</span>
          </Hint>
        ) : (
          button
        )}
        {action.help !== null ? (
          <p id={helpId} className="min-w-0 flex-1 text-xs text-muted-foreground">
            {action.help}
          </p>
        ) : null}
      </div>
      {disabledReason !== null ? <p className="text-xs italic text-muted-foreground">{disabledReason}</p> : null}

      <p aria-live="polite" className="sr-only">
        {pending
          ? t('integrations.action.runningLabel', { label: action.label })
          : result !== null && result.ok
            ? t(result.data.ok ? 'integrations.action.finished' : 'integrations.action.failed', { label: action.label })
            : ''}
      </p>

      {result !== null && !result.ok ? <Problem problem={result} /> : null}
      {result !== null && result.ok ? <Outcome action={action} run={result.data} hideFailureOutput={managedRepairAvailable} /> : null}
      {notice !== null ? (
        <div role="status" className="flex items-start gap-2 rounded-md border bg-muted/50 px-3 py-2 text-sm">
          <Info className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
          {notice.kind === 'nothing' ? t('integrations.plugin.proposalNothing') : proposalText(notice.proposal, t)}
        </div>
      ) : null}
    </div>
  );
}

/** No keys, or only empty lists/strings/nulls: the script ran and found nothing, which is not "matches current settings". */
function isEmptyProposal(output: Readonly<Record<string, unknown>>): boolean {
  return Object.values(output).every(
    (value) => value === null || value === '' || (Array.isArray(value) && value.length === 0),
  );
}

function Outcome({ action, run, hideFailureOutput }: { action: PluginAction; run: PluginRunResult; hideFailureOutput: boolean }) {
  const t = useT();
  const json = action.output === 'json' && run.output !== null ? JSON.stringify(run.output, null, 2) : null;
  const text = hideFailureOutput && !run.ok ? '' : json ?? run.log_tail;
  const summary = json !== null ? t('integrations.action.result') : t('integrations.action.output');
  return (
    <div className="space-y-1.5 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        {run.ok ? (
          <Badge variant="outline" className="gap-1 border-green-600 text-green-800 dark:text-green-300">
            <CheckCircle2 className="size-3.5" aria-hidden="true" />
            {t('integrations.action.succeeded')}
          </Badge>
        ) : (
          <Badge variant="destructive" className="gap-1">
            <XCircle className="size-3.5" aria-hidden="true" />
            {t('integrations.action.failedExit', { code: run.exit_code })}
          </Badge>
        )}
        <span className="text-xs text-muted-foreground">{formatDuration(run.duration_ms)}</span>
      </div>
      {text.trim() !== '' ? (
        <details open={!run.ok} className="rounded-md border">
          <summary className="cursor-pointer px-3 py-1.5 text-xs font-medium">{summary}</summary>
          <pre className="max-h-72 overflow-auto border-t bg-muted/40 px-3 py-2 font-mono text-xs whitespace-pre-wrap">{text}</pre>
        </details>
      ) : null}
    </div>
  );
}
