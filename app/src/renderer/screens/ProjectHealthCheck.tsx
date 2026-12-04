import { useEffect, useRef } from 'react';
import { AlertTriangle, CheckCircle2, Loader2 } from 'lucide-react';

import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert';
import { useT } from '../i18n/LanguageProvider.js';
import { Problem } from '../Problem.js';
import { useAction } from '../useOperation.js';
import { isWithheld } from '../writeActionGating.js';
import { WriteButton } from '../WriteButton.js';
import type { DoctorReport, EnvironmentReport, OperationResult } from '../../shared/api.js';

/**
 * The project's health check (ADR-0078): `devteam doctor <path>`, which also stamps
 * `last_health_check` so the `health_check.never` notification stops.
 *
 * `requestNonce` is how a click on that notification starts it: the screen opens with a
 * nonce above zero and the check runs once, then `onRequestConsumed` lets the caller drop
 * the request so reopening the project later does not run it again. While `doctor` is
 * withheld the request is dropped without a run: the button already says why.
 */
export function useProjectHealthCheck(
  projectId: string,
  requestNonce: number,
  onRequestConsumed: () => void,
  environment: EnvironmentReport | null,
): { readonly running: boolean; readonly result: OperationResult<DoctorReport> | null; readonly run: () => void } {
  const action = useAction((id: string) => window.devteam.projectHealthCheck(id));
  const handled = useRef(0);
  const running = action.state.phase === 'pending';

  useEffect(() => {
    if (requestNonce <= 0 || requestNonce === handled.current) return;
    handled.current = requestNonce;
    onRequestConsumed();
    const withheld = environment === null || isWithheld(environment.withheld, 'doctor').withheld;
    if (!running && !withheld) void action.run(projectId);
  }, [requestNonce]);

  return {
    running,
    result: action.state.phase === 'done' ? action.state.result : null,
    run: () => {
      if (!running) void action.run(projectId);
    },
  };
}

export function HealthCheckButton({
  running,
  environment,
  onRun,
}: {
  running: boolean;
  environment: EnvironmentReport | null;
  onRun: () => void;
}) {
  const t = useT();
  return (
    <WriteButton
      command="doctor"
      environment={environment}
      variant="outline"
      size="sm"
      tooltip={t('projects.health.tooltip')}
      onClick={onRun}
      disabled={running}
    >
      {running ? (
        <>
          <Loader2 className="size-4 motion-safe:animate-spin" aria-hidden="true" />
          {t('projects.health.checking')}
        </>
      ) : (
        t('projects.health.button')
      )}
    </WriteButton>
  );
}

/** What the last run found: a clean pass, the findings that need attention, or why it could not run. */
export function HealthCheckResult({ running, result }: { running: boolean; result: OperationResult<DoctorReport> | null }) {
  const t = useT();
  if (running) {
    return (
      <Alert role="status">
        <Loader2 className="motion-safe:animate-spin" aria-hidden="true" />
        <AlertTitle>{t('projects.health.runningTitle')}</AlertTitle>
        <AlertDescription>{t('projects.health.runningBody')}</AlertDescription>
      </Alert>
    );
  }
  if (result === null) return null;
  if (!result.ok) return <Problem problem={result} />;

  const attention = result.data.findings.filter((finding) => finding.level === 'warn' || finding.level === 'fail');
  if (attention.length === 0) {
    return (
      <Alert role="status">
        <CheckCircle2 aria-hidden="true" />
        <AlertTitle>{t('projects.health.passedTitle')}</AlertTitle>
        <AlertDescription>
          {result.data.findings.length === 1
            ? t('projects.health.passedOne', { count: 1 })
            : t('projects.health.passedMany', { count: result.data.findings.length })}
        </AlertDescription>
      </Alert>
    );
  }
  return (
    <Alert role="status" variant={result.data.status === 'fail' ? 'destructive' : 'default'}>
      <AlertTriangle aria-hidden="true" />
      <AlertTitle>
        {attention.length === 1 ? t('projects.health.foundOne', { count: 1 }) : t('projects.health.foundMany', { count: attention.length })}
      </AlertTitle>
      <AlertDescription>
        <ul className="list-disc space-y-1 pl-4">
          {attention.map((finding, index) => (
            <li key={`${finding.category}-${index}`}>
              <span className="font-medium">{finding.category}:</span> {finding.message}
              {finding.hint !== undefined ? <span className="block text-muted-foreground">{finding.hint}</span> : null}
            </li>
          ))}
        </ul>
      </AlertDescription>
    </Alert>
  );
}
