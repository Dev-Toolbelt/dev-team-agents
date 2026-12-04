import { useEffect, useRef, useState } from 'react';
import { AlertTriangle, CircleArrowUp, CircleCheck, Loader2 } from 'lucide-react';

import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import { Problem } from './Problem.js';
import { useT } from './i18n/LanguageProvider.js';
import { unreachable } from './useOperation.js';
import { WriteButton } from './WriteButton.js';
import type { EnvironmentReport, OperationResult, UpdateCheck, UpdateReport } from '../shared/api.js';

/**
 * "Version X available" with an Update button (ADR-0078), on every screen while a newer
 * release than the active core exists.
 *
 * Asks the read-only `update --check` once on start, and again whenever `checkNonce` changes —
 * a click on the `update.available` notification bumps it, so the banner reflects the release
 * that notice named and takes focus. Nothing installs until the button is pressed.
 */
export function UpdateBanner({ environment, checkNonce }: { environment: EnvironmentReport | null; checkNonce: number }) {
  const t = useT();
  const [check, setCheck] = useState<UpdateCheck | null>(null);
  const [updating, setUpdating] = useState(false);
  const [outcome, setOutcome] = useState<OperationResult<UpdateReport> | null>(null);
  const [dismissed, setDismissed] = useState(false);
  const banner = useRef<HTMLDivElement>(null);
  const generation = useRef(0);
  // Focus is moved after the banner renders: on the first click the banner does not exist yet
  // when the check answers, so focusing in that callback would land nowhere.
  const [focusWanted, setFocusWanted] = useState(false);

  useEffect(() => {
    const mine = ++generation.current;
    window.devteam
      .checkForUpdate()
      .then((result) => {
        if (mine !== generation.current) return;
        // A failed check (offline, rate-limited) shows nothing: the notification already
        // told the user, and a banner saying "could not check" on every start is noise.
        setCheck(result.ok ? result.data : null);
        if (checkNonce > 0 && result.ok && result.data.available) setFocusWanted(true);
      })
      .catch(() => undefined);
  }, [checkNonce]);

  const shown = check !== null && check.available;
  useEffect(() => {
    if (!focusWanted || !shown) return;
    banner.current?.focus();
    setFocusWanted(false);
  }, [focusWanted, shown]);

  const update = async () => {
    setUpdating(true);
    setOutcome(null);
    setDismissed(false);
    // A rejection means IPC itself failed: shown like any other failure, with the button back.
    const result = await window.devteam.applyUpdate().catch((error: unknown) => unreachable(error));
    setUpdating(false);
    setOutcome(result);
    if (result.ok) setCheck((previous) => (previous === null ? null : { ...previous, current: result.data.version, available: false }));
  };

  if (outcome !== null && outcome.ok) {
    if (dismissed) return null;
    const { version, synced, problems, integrityVerified } = outcome.data;
    return (
      <Alert role="status" variant={problems.length > 0 ? 'destructive' : 'default'} className="mb-4">
        {problems.length > 0 ? <AlertTriangle aria-hidden="true" /> : <CircleCheck aria-hidden="true" />}
        <AlertTitle>{t('shell.update.done', { version })}</AlertTitle>
        <AlertDescription>
          <p>
            {problems.length > 0
              ? t(problems.length === 1 ? 'shell.update.problemsOne' : 'shell.update.problemsMany', {
                  count: problems.length,
                  errors: problems.map((problem) => problem.error).join('; '),
                })
              : synced === 0
                ? t('shell.update.noneMoved')
                : t(synced === 1 ? 'shell.update.syncedOne' : 'shell.update.syncedMany', { count: synced })}
          </p>
          {integrityVerified === false ? (
            <p className="text-muted-foreground">{t('shell.update.unverified')}</p>
          ) : null}
          <Button variant="outline" size="sm" onClick={() => setDismissed(true)}>
            {t('shell.update.dismiss')}
          </Button>
        </AlertDescription>
      </Alert>
    );
  }
  if (!shown) return null;

  return (
    <div
      ref={banner}
      tabIndex={-1}
      role="region"
      aria-label={t('shell.update.region')}
      className="mb-4 space-y-3 rounded-lg outline-none focus-visible:ring-2 focus-visible:ring-ring"
    >
      <Alert>
        <CircleArrowUp aria-hidden="true" />
        <AlertTitle>{t('shell.update.title', { version: check.latest_version })}</AlertTitle>
        <AlertDescription>
          <p>
            {check.current === null ? t('shell.update.noActive') : t('shell.update.machineRuns', { version: check.current })}{' '}
            {t('shell.update.explain', { version: check.latest_version })}
          </p>
          <WriteButton
            command="update"
            environment={environment}
            size="sm"
            onClick={() => void update()}
            disabled={updating}
          >
            {updating ? (
              <>
                <Loader2 className="size-4 motion-safe:animate-spin" aria-hidden="true" />
                {t('shell.update.updating')}
              </>
            ) : (
              t('shell.update.now')
            )}
          </WriteButton>
          <p role="status" className="sr-only">
            {updating ? t('shell.update.updating') : ''}
          </p>
        </AlertDescription>
      </Alert>
      {outcome !== null && !outcome.ok ? <Problem problem={outcome} /> : null}
    </div>
  );
}
