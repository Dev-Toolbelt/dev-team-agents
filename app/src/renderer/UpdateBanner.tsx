import { useEffect, useRef, useState } from 'react';
import { AlertTriangle, CircleArrowUp, Loader2, ShieldCheck } from 'lucide-react';

import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import { UpdateRestrictions } from './UpdateRestrictions.js';
import { useT } from './i18n/LanguageProvider.js';
import type { IntegratedUpdateSnapshot, UpdateBridge } from '../shared/update.js';

const EMPTY: IntegratedUpdateSnapshot = { phase: 'checking', automaticUpdates: false, versions: { app: { installed: '', target: null }, cli: { installed: null, target: null }, core: { installed: null, target: null } }, completed: [], progress: { kind: 'indeterminate' }, errorCode: null, retryable: false };

function hasTarget(snapshot: IntegratedUpdateSnapshot) {
  return snapshot.versions.app.target !== null || snapshot.versions.cli.target !== null || snapshot.versions.core.target !== null;
}

export function UpdateBanner({ checkNonce }: { environment: unknown; checkNonce: number }) {
  const t = useT();
  const bridge: UpdateBridge = window.devteam.integratedUpdate;
  const [snapshot, setSnapshot] = useState(EMPTY);
  const [acting, setActing] = useState(false);
  const banner = useRef<HTMLDivElement>(null);
  const [focusWanted, setFocusWanted] = useState(false);
  const streamRevision = useRef(0);

  useEffect(() => {
    let active = true;
    let focusPending = checkNonce > 0;
    const receive = (next: IntegratedUpdateSnapshot) => {
      if (!active) return;
      setSnapshot(next);
      if (focusPending && (next.phase === 'available' || next.phase === 'consent-required')) {
        focusPending = false;
        setFocusWanted(true);
      }
    };
    const unsubscribe = bridge.onIntegratedUpdateChanged((next) => {
      streamRevision.current += 1;
      receive(next);
    });
    const revision = streamRevision.current;
    void bridge.checkForIntegratedUpdate().then((next) => {
      if (revision === streamRevision.current) receive(next);
    }).catch(() => {
      if (revision === streamRevision.current) receive({ ...EMPTY, phase: 'error', errorCode: 'update-check-failed', retryable: true });
    });
    return () => { active = false; unsubscribe(); };
  }, [bridge, checkNonce]);

  const phase = snapshot.phase;
  const attention = phase === 'blocked' || phase === 'error' || phase === 'partial';
  const consent = phase === 'consent-required';
  const active = phase === 'checking' || phase === 'preparing-app' || phase === 'downloading-cli' || phase === 'waiting-for-idle' || phase === 'installing-cli' || phase === 'updating-core' || phase === 'ready-to-restart' || phase === 'restarting';
  const shown = phase !== 'current' && (hasTarget(snapshot) || attention || consent || active || phase === 'available');
  useEffect(() => {
    if (!focusWanted || !shown) return;
    banner.current?.focus();
    setFocusWanted(false);
  }, [focusWanted, shown]);
  const action = async () => {
    setActing(true);
    const revision = streamRevision.current;
    try {
      const next = consent ? (await bridge.setAutomaticUpdates(true), await bridge.startIntegratedUpdate()) : attention ? await bridge.retryIntegratedUpdate() : await bridge.startIntegratedUpdate();
      if (revision === streamRevision.current) setSnapshot(next);
    } catch {
      if (revision === streamRevision.current) setSnapshot((current) => ({ ...current, phase: 'error', retryable: true, errorCode: 'update-action-failed' }));
    } finally { setActing(false); }
  };

  if (!shown) return null;
  const label = consent ? t('update.enable') : attention ? t('update.retry') : t('update.start');
  const detail = consent ? t('update.bannerConsent') : attention ? t(snapshot.retryable ? 'update.bannerRetry' : 'update.restartRequired') : t('update.bannerDetail');
  return (
    <div ref={banner} tabIndex={-1} role="region" aria-label={t('shell.update.region')} className="mb-4 space-y-3 rounded-lg outline-none focus-visible:ring-2 focus-visible:ring-ring">
      <Alert variant={attention ? 'destructive' : 'default'}>
        {attention ? <AlertTriangle aria-hidden="true" /> : consent ? <ShieldCheck aria-hidden="true" /> : <CircleArrowUp aria-hidden="true" />}
        <AlertTitle>{t(attention ? 'update.error' : consent ? 'update.consent' : 'update.title')}</AlertTitle>
        <AlertDescription>
          <p>{detail}</p>
          <UpdateRestrictions blocked={snapshot.blockedComponents} />
          {active ? <p role="status">{t('update.indeterminate')}</p> : <Button size="sm" onClick={() => void action()} disabled={acting || (attention && !snapshot.retryable)}>
            {acting ? <><Loader2 className="size-4 motion-safe:animate-spin" aria-hidden="true" />{t('update.indeterminate')}</> : label}
          </Button>}
          <p role="status" className="sr-only">{acting ? t('update.indeterminate') : ''}</p>
        </AlertDescription>
      </Alert>
    </div>
  );
}
