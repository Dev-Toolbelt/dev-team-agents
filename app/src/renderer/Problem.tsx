import { AlertTriangle, Loader2 } from 'lucide-react';

import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert';
import type { OperationResult, ProblemKind } from '../shared/api.js';
import type { MessageKey, Translate } from '../shared/i18n/index.js';
import { useT } from './i18n/LanguageProvider.js';
import { storeTranslator } from './i18n/languageStore.js';

/**
 * How a failed operation is shown. One component, so every screen reports a problem the
 * same way and none of them can quietly render an empty list instead.
 *
 * The CLI's own `error` and `hint` are shown verbatim. They are written to be actionable
 * ("Run `devteam bind`."), and a paraphrase would lose that while sounding tidier.
 */
const TITLES: Record<ProblemKind, MessageKey> = {
  usage: 'shell.problem.usage',
  environment: 'shell.problem.environment',
  conflict: 'shell.problem.conflict',
  // Exit 1 carrying an error document. It used to fall through to `environment`, so a
  // finding was titled "The environment is not ready".
  findings: 'shell.problem.findings',
  refused: 'shell.problem.refused',
  'contract-breach': 'shell.problem.contractBreach',
  unavailable: 'shell.problem.unavailable',
  timeout: 'shell.problem.timeout',
};

/** Titles for a `reason` the CLI attaches, where it says more than the exit code does. */
const REASON_TITLES: Record<string, MessageKey> = {
  'invalid-source': 'shell.problem.reason.invalidSource',
  'v2-install': 'shell.problem.reason.v2Install',
  'not-bound': 'shell.problem.reason.notBound',
  'up-to-date': 'shell.problem.reason.upToDate',
};

/**
 * The reasons a project's files are out of step with its registration — a v2 tree still
 * vendored, or a `project.json` that is gone. Sync and Upgrade can only fail on them; the
 * answer is the bind dialog's migrate-or-rebind check, which the screen offers instead.
 */
const REPAIR_REASONS: ReadonlySet<string> = new Set(['v2-install', 'not-bound']);

type Failure = Extract<OperationResult<never>, { ok: false }>;

/**
 * The heading a failure is reported under — shared by the inline alert and the toast.
 * `t` defaults to the store's translator, for a caller that is not a component.
 */
export function problemTitle(problem: Failure, t: Translate = storeTranslator()): string {
  const reasonKey = problem.reason !== undefined ? REASON_TITLES[problem.reason] : undefined;
  return t(reasonKey ?? TITLES[problem.kind]);
}

/** Whether a failure is one the project's Repair flow answers — see `REPAIR_REASONS`. */
export function needsRepair(result: OperationResult<unknown>): boolean {
  return !result.ok && result.reason !== undefined && REPAIR_REASONS.has(result.reason);
}

export function Problem({ problem }: { problem: Failure }) {
  const t = useT();
  const title = problemTitle(problem, t);
  return (
    <Alert variant="destructive">
      <AlertTriangle />
      <AlertTitle>{title}</AlertTitle>
      <AlertDescription>
        <p>{problem.message}</p>
        {problem.hint !== undefined ? <p className="text-muted-foreground">{problem.hint}</p> : null}
        <p className="font-mono text-xs text-muted-foreground">
          {problem.command}
          {problem.exitCode !== null ? ` ${t('shell.problem.exit', { code: problem.exitCode })}` : ''}
        </p>
      </AlertDescription>
    </Alert>
  );
}

export function Loading({ what }: { what: string }) {
  const t = useT();
  return (
    <p className="flex items-center gap-2 py-8 text-sm text-muted-foreground" aria-live="polite">
      <Loader2 className="size-4 animate-spin" aria-hidden="true" />
      {t('shell.loading.running', { what })}
    </p>
  );
}

/** The `Suspense` fallback of a screen whose code is split into its own chunk. */
export function LoadingScreen({ what }: { what: string }) {
  const t = useT();
  return (
    <p className="flex items-center gap-2 py-8 text-sm text-muted-foreground" role="status">
      <Loader2 className="size-4 animate-spin" aria-hidden="true" />
      {t('shell.loading.loading', { what })}
    </p>
  );
}

export function Empty({ children }: { children: React.ReactNode }) {
  return <p className="py-8 text-sm text-muted-foreground">{children}</p>;
}

/**
 * What a command said on stderr **while succeeding**.
 *
 * `OperationResult.notice` exists because the CLI uses stderr to tell the user something
 * the JSON payload has no field for — `bind` outside a git repository exits 0 with a
 * complete document and warns there that the bind artifacts were added to no ignore file,
 * which is how they get committed by accident. Rendering the payload alone would show a
 * clean success and drop exactly the sentence that mattered. Not `destructive`: the command
 * worked, and styling a warning as a failure teaches the user to ignore both.
 */
export function Notice({ result }: { result: { readonly ok: boolean; readonly notice?: string } }) {
  const t = useT();
  if (!result.ok || result.notice === undefined) return null;
  return (
    <Alert className="mt-2">
      <AlertTitle>{t('shell.notice.title')}</AlertTitle>
      <AlertDescription>
        <p className="whitespace-pre-wrap font-mono text-xs">{result.notice}</p>
      </AlertDescription>
    </Alert>
  );
}
