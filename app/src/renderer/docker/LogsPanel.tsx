import { useEffect, useRef, useState } from 'react';

import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { Label } from '@/components/ui/label';
import { Switch } from '@/components/ui/switch';
import type { DockerLogs, OperationResult } from '../../shared/api.js';
import { SELECT_CLASS } from '../formStyles.js';
import { useT } from '../i18n/LanguageProvider.js';
import { useScopedId } from '../navigation/tabScope.js';
import { Loading, Problem } from '../Problem.js';
import { useOperation } from '../useOperation.js';
import { logsFailureMessage } from './format.js';

const TAILS = [50, 200, 500, 1000, 2000] as const;
const STALE_REASONS: ReadonlySet<string> = new Set(['no_stack', 'unknown_service']);

/**
 * The logs of one service of this checkout (S55). Lines are untrusted text from containers: they are
 * rendered as a plain text child of a `<pre>`, never as HTML, markdown or ANSI. Logs load on open and
 * when the service, the line count or the errors-only switch changes, and otherwise only on the button.
 */
export function LogsPanel({
  projectId,
  services,
  service,
  disabled,
  onService,
  onClose,
  onStale,
  focusToken,
}: {
  projectId: string;
  /** This checkout's services from the latest status. */
  services: readonly string[];
  service: string;
  disabled: boolean;
  onService: (service: string) => void;
  onClose: () => void;
  /** The status the panel was opened from is out of date; the owner reloads it. */
  onStale: () => void;
  /** Changes when the owner retargets an already-open panel from a row button; focus follows. Select changes never move it. */
  focusToken: number;
}) {
  const t = useT();
  const scoped = useScopedId();
  const [tail, setTail] = useState<number>(200);
  const [errorsOnly, setErrorsOnly] = useState(false);
  const headingRef = useRef<HTMLHeadingElement>(null);
  const { state, refreshing, reload } = useOperation(
    () => window.devteam.dockerLogs(projectId, service, tail, errorsOnly),
    [projectId, service, tail, errorsOnly],
  );
  const lastGood = useRef<{ readonly key: string; readonly data: DockerLogs } | null>(null);
  const key = `${projectId}\n${service}`;
  if (state.phase === 'done' && state.result.ok) lastGood.current = { key, data: state.result.data };
  const kept = lastGood.current !== null && lastGood.current.key === key ? lastGood.current.data : null;

  useEffect(() => {
    headingRef.current?.focus();
    headingRef.current?.scrollIntoView?.({ block: 'nearest' });
  }, [focusToken]);

  const failure: Extract<OperationResult<unknown>, { ok: false }> | null = state.phase === 'done' && !state.result.ok ? state.result : null;
  const stale = failure?.reason !== undefined && STALE_REASONS.has(failure.reason);
  useEffect(() => {
    if (stale) onStale();
  }, [failure]);

  const gone = !services.includes(service);
  const data = state.phase === 'done' && state.result.ok ? state.result.data : kept;

  return (
    <Card className="space-y-3 p-4" role="group" aria-labelledby={scoped('docker-logs-heading')}>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3 id={scoped('docker-logs-heading')} ref={headingRef} tabIndex={-1} className="text-sm font-semibold outline-none">
            {t('git.docker.logs.heading')}
          </h3>
          <p className="text-xs text-muted-foreground">{t('git.docker.logs.plainText')}</p>
        </div>
        <Button variant="ghost" size="sm" onClick={onClose}>
          {t('git.docker.logs.close')}
        </Button>
      </div>

      <div className="flex flex-wrap items-end gap-3">
        <div className="space-y-1">
          <Label htmlFor={scoped('docker-logs-service')}>{t('git.docker.logs.service')}</Label>
          <select
            id={scoped('docker-logs-service')}
            className={`${SELECT_CLASS} w-auto`}
            value={service}
            disabled={disabled}
            onChange={(event) => onService(event.target.value)}
          >
            {!services.includes(service) ? <option value={service}>{service}</option> : null}
            {services.map((name) => (
              <option key={name} value={name}>
                {name}
              </option>
            ))}
          </select>
        </div>
        <div className="space-y-1">
          <Label htmlFor={scoped('docker-logs-tail')}>{t('git.docker.logs.lastLines')}</Label>
          <select
            id={scoped('docker-logs-tail')}
            className={`${SELECT_CLASS} w-auto`}
            value={tail}
            disabled={disabled}
            onChange={(event) => setTail(Number(event.target.value))}
          >
            {TAILS.map((count) => (
              <option key={count} value={count}>
                {count}
              </option>
            ))}
          </select>
        </div>
        <div className="flex items-center gap-2 pb-1.5">
          <Switch id={scoped('docker-logs-errors')} checked={errorsOnly} disabled={disabled} onCheckedChange={setErrorsOnly} aria-describedby={scoped('docker-logs-errors-help')} />
          <Label htmlFor={scoped('docker-logs-errors')}>{t('git.docker.logs.errorsOnly')}</Label>
        </div>
        <Button variant="outline" size="sm" disabled={disabled || gone || refreshing} aria-busy={refreshing} onClick={reload}>
          {t('git.docker.logs.refresh')}
        </Button>
      </div>
      <p id={scoped('docker-logs-errors-help')} className="text-xs text-muted-foreground">
        {t('git.docker.logs.errorsHelp')}
      </p>
      {gone ? <p className="text-sm text-muted-foreground">{t('git.docker.logs.gone')}</p> : null}

      {failure !== null ? (
        <div className="space-y-2">
          <Problem problem={{ ...failure, message: logsFailureMessage(failure.reason, failure.message, t) }} />
          <Button variant="outline" size="sm" onClick={reload}>
            {t('git.tryAgain')}
          </Button>
        </div>
      ) : null}

      {data === null ? (
        <div className="min-h-24">{state.phase === 'loading' ? <Loading what="devteam docker logs" /> : null}</div>
      ) : (
        <>
          {data.lines.length === 0 ? (
            <p className="text-sm text-muted-foreground">
              {errorsOnly ? t('git.docker.logs.noErrors', { tail }) : t('git.docker.logs.noLines')}
            </p>
          ) : (
            <pre
              tabIndex={0}
              role="region"
              aria-label={t('git.docker.logs.label', { service })}
              className="max-h-[min(24rem,50vh)] overflow-auto whitespace-pre-wrap break-words rounded-md border bg-muted/40 p-3 font-mono text-xs"
            >
              {data.lines.join('\n')}
            </pre>
          )}
          <p className="text-xs text-muted-foreground">
            {t('git.docker.logs.showing', { count: data.lines.length })}
            {data.tail_capped ? ` · ${t('git.docker.logs.capped')}` : ''}
            {data.redactions > 0 ? ` · ${t('git.docker.logs.redacted', { count: data.redactions })}` : ''}
            {data.truncated ? ` · ${t('git.docker.logs.shortened')}` : ''}
          </p>
        </>
      )}
    </Card>
  );
}
