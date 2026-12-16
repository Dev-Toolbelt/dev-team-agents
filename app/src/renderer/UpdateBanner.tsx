import { useCallback, useEffect, useRef, useState } from 'react';

import { AppDialog } from '@/components/AppDialog';
import { useT } from './i18n/LanguageProvider.js';
import { UpdateApp } from './update/UpdateApp.js';
import type { IntegratedUpdateSnapshot, UpdateBridge } from '../shared/update.js';
import './update/update.css';

const EMPTY: IntegratedUpdateSnapshot = { phase: 'checking', automaticUpdates: false, versions: { app: { installed: '', target: null }, cli: { installed: null, target: null }, core: { installed: null, target: null } }, completed: [], progress: { kind: 'indeterminate' }, errorCode: null, retryable: false };
const ACTIVE = new Set(['preparing-app', 'downloading-cli', 'waiting-for-idle', 'installing-cli', 'updating-core', 'ready-to-restart', 'restarting']);
// A background check that meets one of these has nothing to install and nothing to ask of the user now.
const QUIET_ERRORS = new Set(['update_trust_unavailable', 'update_cli_trust_unavailable', 'update_app_rate_limited']);

function isQuietRestriction(snapshot: IntegratedUpdateSnapshot): boolean {
  const hasTarget = (['app', 'cli', 'core'] as const).some((component) => snapshot.versions[component].target !== null);
  const reasons = Object.values(snapshot.blockedComponents ?? {});
  return snapshot.phase === 'blocked' && !hasTarget && snapshot.errorCode !== null
    && QUIET_ERRORS.has(snapshot.errorCode) && reasons.every((reason) => QUIET_ERRORS.has(reason));
}

/** One update surface in the main App; closing it never cancels main-process work. */
export function UpdateBanner({ checkNonce }: { environment: unknown; checkNonce: number }) {
  const t = useT();
  const bridge: UpdateBridge = window.devteam.integratedUpdate;
  const [snapshot, setSnapshot] = useState(EMPTY);
  const [open, setOpen] = useState(false);
  const dismissed = useRef(false);
  const streamRevision = useRef(0);
  const lastAttention = useRef('');
  const previousNonce = useRef(0);
  const showDialog = useCallback(() => setOpen(true), []);

  useEffect(() => {
    let mounted = true;
    const manual = checkNonce > 0 && checkNonce !== previousNonce.current;
    previousNonce.current = checkNonce;
    if (manual) { dismissed.current = false; showDialog(); }
    const receive = (next: IntegratedUpdateSnapshot) => {
      if (!mounted) return;
      setSnapshot(next);
      const attention = next.phase === 'error' || next.phase === 'partial';
      const attentionKey = attention ? `${next.phase}:${next.errorCode}:${next.completed.join(',')}` : '';
      const newFailure = attention && attentionKey !== lastAttention.current;
      lastAttention.current = attentionKey;
      const actionable = next.phase !== 'idle' && next.phase !== 'checking' && next.phase !== 'current' && !isQuietRestriction(next);
      if (actionable && (!dismissed.current || newFailure)) showDialog();
    };
    const unsubscribe = bridge.onIntegratedUpdateChanged((next) => {
      streamRevision.current += 1;
      receive(next);
    });
    const revision = streamRevision.current;
    void (async () => {
      const current = await bridge.updateSnapshot();
      if (!mounted || revision !== streamRevision.current) return;
      if (current !== undefined) receive(current);
      // Opening the modal never restarts discovery during an active attempt.
      if (current !== undefined && (ACTIVE.has(current.phase) || current.phase === 'checking')) return;
      if (!manual && current !== undefined && current.phase !== 'idle' && current.phase !== 'current') return;
      const checked = await bridge.checkForIntegratedUpdate();
      if (revision === streamRevision.current) receive(checked);
    })().catch(() => {
      if (revision === streamRevision.current) receive({ ...EMPTY, phase: 'error', errorCode: 'update-check-failed', retryable: true });
    });
    return () => { mounted = false; unsubscribe(); };
  }, [bridge, checkNonce, showDialog]);

  return (
    <AppDialog open={open} onOpenChange={(next) => { dismissed.current = !next; setOpen(next); }}
      title={t('shell.update.region')} titleHidden focusContent>
      <UpdateApp bridge={bridge} snapshot={snapshot} onSnapshotChange={setSnapshot} />
    </AppDialog>
  );
}
