import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { AlertTriangle, CheckCircle2, Loader2 } from 'lucide-react';

import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert';
import { useT } from '../i18n/LanguageProvider.js';
import { Problem } from '../Problem.js';
import { unreachable } from '../useOperation.js';
import { isWithheld } from '../writeActionGating.js';
import { WriteButton } from '../WriteButton.js';
import type { DoctorReport, EnvironmentReport, OperationResult } from '../../shared/api.js';

interface HealthCheck {
  readonly running: boolean;
  readonly result: OperationResult<DoctorReport> | null;
}

interface HealthChecks {
  readonly checks: Readonly<Record<string, HealthCheck>>;
  /** Starts one check for the project; a second one while it runs is ignored. */
  readonly run: (projectId: string) => void;
}

const HealthChecksContext = createContext<HealthChecks | null>(null);

const NOT_RUN: HealthCheck = { running: false, result: null };

/**
 * Every project's last health check, held above the project menu: the menu is drawn only for the
 * tab on show, and a running check or its result must survive a tab change.
 */
export function ProjectHealthChecks({ children }: { children: ReactNode }) {
  const [checks, setChecks] = useState<HealthChecks['checks']>({});
  const pending = useRef(new Set<string>());
  const run = useCallback((projectId: string) => {
    if (pending.current.has(projectId)) return;
    pending.current.add(projectId);
    setChecks((previous) => ({ ...previous, [projectId]: { running: true, result: null } }));
    void Promise.resolve()
      .then(() => window.devteam.projectHealthCheck(projectId))
      .catch(unreachable)
      .then((result) => {
        pending.current.delete(projectId);
        setChecks((previous) => ({ ...previous, [projectId]: { running: false, result } }));
      });
  }, []);
  const value = useMemo(() => ({ checks, run }), [checks, run]);
  return <HealthChecksContext.Provider value={value}>{children}</HealthChecksContext.Provider>;
}

/** Uses the store above when there is one; a menu rendered on its own brings it. */
export function EnsureProjectHealthChecks({ children }: { children: ReactNode }) {
  return useContext(HealthChecksContext) === null ? <ProjectHealthChecks>{children}</ProjectHealthChecks> : <>{children}</>;
}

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
): HealthCheck & { readonly run: () => void } {
  const store = useContext(HealthChecksContext);
  if (store === null) throw new Error('useProjectHealthCheck needs ProjectHealthChecks');
  const handled = useRef(0);
  const { running, result } = store.checks[projectId] ?? NOT_RUN;

  useEffect(() => {
    if (requestNonce <= 0 || requestNonce === handled.current) return;
    handled.current = requestNonce;
    onRequestConsumed();
    const withheld = environment === null || isWithheld(environment.withheld, 'doctor').withheld;
    if (!withheld) store.run(projectId);
  }, [requestNonce]);

  return { running, result, run: () => store.run(projectId) };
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
