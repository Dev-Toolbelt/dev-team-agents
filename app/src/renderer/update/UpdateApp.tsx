import { CheckCircle2, CircleAlert, Download, ExternalLink, LoaderCircle, RefreshCw, ShieldCheck } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';

import type { IntegratedUpdatePhase, IntegratedUpdateSnapshot, UpdateBridge } from '../../shared/update.js';
import type { MessageKey } from '../../shared/i18n/index.js';
import { Button } from '@/components/ui/button';
import { UpdateRestrictions } from '../UpdateRestrictions.js';
import { formatBytes } from '../i18n/format.js';
import { useT } from '../i18n/LanguageProvider.js';

function emptySnapshot(): IntegratedUpdateSnapshot {
  return {
    phase: 'checking', automaticUpdates: false,
    versions: { app: { installed: '', target: null }, cli: { installed: null, target: null }, core: { installed: null, target: null } },
    completed: [], progress: { kind: 'indeterminate' }, errorCode: null, retryable: false,
  };
}

const phaseText: Record<IntegratedUpdatePhase, MessageKey> = {
  idle: 'update.checking', checking: 'update.checking', available: 'update.available', 'consent-required': 'update.consent',
  'preparing-app': 'update.preparingApp', 'downloading-cli': 'update.downloadingCli',
  'waiting-for-idle': 'update.waiting', 'installing-cli': 'update.installingCli',
  'updating-core': 'update.updatingCore', 'ready-to-restart': 'update.ready', restarting: 'update.restarting',
  current: 'update.current', blocked: 'update.blocked', partial: 'update.partial', error: 'update.error',
};

const MUTATING = new Set<IntegratedUpdatePhase>(['preparing-app', 'downloading-cli', 'waiting-for-idle', 'installing-cli', 'updating-core', 'ready-to-restart', 'restarting']);
const TRUST_ERRORS = new Set(['update_trust_unavailable', 'update_cli_trust_unavailable']);

export function UpdateApp({ bridge = window.devteam.integratedUpdate, snapshot: suppliedSnapshot, onSnapshotChange }: { readonly bridge?: UpdateBridge; readonly snapshot?: IntegratedUpdateSnapshot; readonly onSnapshotChange?: (snapshot: IntegratedUpdateSnapshot) => void }) {
  const t = useT();
  const [localSnapshot, setSnapshot] = useState<IntegratedUpdateSnapshot>(emptySnapshot);
  const snapshot = suppliedSnapshot ?? localSnapshot;
  const latestSnapshot = useRef(snapshot);
  latestSnapshot.current = snapshot;
  const [requesting, setRequesting] = useState(false);
  const [downloadPageFailed, setDownloadPageFailed] = useState(false);
  const openDownloadPage = () => {
    setDownloadPageFailed(false);
    window.devteam.openReleasesPage().catch(() => setDownloadPageFailed(true));
  };
  const streamRevision = useRef(0);
  const isMounted = useRef(true);
  useEffect(() => { isMounted.current = true; return () => { isMounted.current = false; }; }, []);

  useEffect(() => {
    if (suppliedSnapshot !== undefined) return;
    let mounted = true;
    const receive = (next: IntegratedUpdateSnapshot) => {
      if (!mounted) return;
      streamRevision.current += 1;
      setSnapshot(next);
    };
    const unsubscribe = bridge.onIntegratedUpdateChanged(receive);
    const initialRevision = streamRevision.current;
    void (async () => {
      const beforeSnapshot = streamRevision.current;
      const initial = await bridge.updateSnapshot();
      if (mounted && streamRevision.current === beforeSnapshot) setSnapshot(initial);
      const beforeCheck = streamRevision.current;
      const checked = await bridge.checkForIntegratedUpdate();
      if (mounted && streamRevision.current === beforeSnapshot && streamRevision.current === beforeCheck) setSnapshot(checked);
    })().catch(() => {
      if (mounted && streamRevision.current === initialRevision) receive({ ...emptySnapshot(), phase: 'error', errorCode: 'update-check-failed', retryable: true });
    });
    return () => { mounted = false; unsubscribe(); };
  }, [bridge, suppliedSnapshot]);

  const action = async (run: () => Promise<IntegratedUpdateSnapshot>) => {
    setRequesting(true);
    const revision = streamRevision.current;
    try {
      const next = await run();
      if (isMounted.current && revision === streamRevision.current && latestSnapshot.current === snapshot) { setSnapshot(next); onSnapshotChange?.(next); }
    } catch {
      if (isMounted.current && revision === streamRevision.current && latestSnapshot.current === snapshot) {
        const failed: IntegratedUpdateSnapshot = { ...snapshot, phase: 'error', progress: { kind: 'indeterminate' }, errorCode: 'update-action-failed', retryable: true };
        setSnapshot(failed); onSnapshotChange?.(failed);
      }
    } finally { if (isMounted.current) setRequesting(false); }
  };

  const progress = snapshot.progress;
  const phase = snapshot.phase;
  const busy = requesting || MUTATING.has(phase) || phase === 'checking';
  const active = MUTATING.has(phase) || phase === 'checking';
  const trustBlocked = snapshot.errorCode !== null && TRUST_ERRORS.has(snapshot.errorCode);
  const canRetry = (phase === 'blocked' || phase === 'partial' || phase === 'error') && snapshot.retryable && !trustBlocked;
  const actionLabel = phase === 'consent-required' ? 'update.enable' : canRetry ? 'update.retry' : phase === 'current' ? 'update.checkAgain' : 'update.start';
  const invoke = phase === 'consent-required'
    ? async () => { await bridge.setAutomaticUpdates(true); return bridge.startIntegratedUpdate(); }
    : canRetry ? () => bridge.retryIntegratedUpdate()
      : phase === 'current' ? () => bridge.checkForIntegratedUpdate()
        : () => bridge.startIntegratedUpdate();
  const canAct = phase === 'consent-required' || phase === 'available' || canRetry || phase === 'current' || phase === 'idle';
  const completed = snapshot.completed.map((component) => t(`update.component.${component}`)).join(', ');
  const detail = phase === 'consent-required' ? t('update.consentDetail')
    : snapshot.errorCode === 'update_trust_unavailable' ? t('update.buildTrustMissing')
      : snapshot.errorCode === 'update_cli_trust_unavailable' ? t('update.trustMissing')
        : snapshot.errorCode === 'update_app_rate_limited' ? t('update.rateLimited')
        : phase === 'current' ? t('update.currentDetail')
          : phase === 'blocked' ? t('update.blockedDetail')
            : phase === 'error' ? t('update.errorDetail') : t('update.subtitle');
  const title = snapshot.errorCode === 'update_trust_unavailable' ? t('update.buildTrustTitle')
    : snapshot.errorCode === 'update_cli_trust_unavailable' ? t('update.cliTrustTitle')
      : phase === 'current' ? t('update.current')
        : phase === 'blocked' ? t('update.blocked')
          : phase === 'error' ? t('update.error') : t('update.title');
  const statusIcon = phase === 'blocked' || phase === 'error' || phase === 'partial' ? <CircleAlert />
    : phase === 'current' ? <CheckCircle2 />
      : phase === 'consent-required' ? <ShieldCheck /> : <Download />;

  return (
    <div className="update-window" aria-labelledby="update-title">
      <section className="update-card" aria-live="polite">
        <div className={`update-icon${active ? ' is-active' : ''}`} aria-hidden="true">{statusIcon}</div>
        <div className="update-copy">
          <h1 id="update-title">{title}</h1>
          <p>{detail}</p>
        </div>
        <section className="update-stage" aria-label={t(phaseText[phase])} aria-live="polite">
          <div className="update-stage-heading"><strong>{t(phaseText[phase])}</strong>{active && progress.kind === 'determinate' ? <span>{progress.percent}%</span> : active ? <LoaderCircle className="update-spinner" aria-label={t('update.indeterminate')} /> : null}</div>
          {active ? <div className="update-progress" role="progressbar" aria-label={t(phaseText[phase])} aria-valuemin={0} aria-valuemax={100} aria-valuenow={progress.kind === 'determinate' ? progress.percent : undefined} aria-valuetext={progress.kind === 'determinate' ? `${progress.percent}%` : t('update.indeterminate')}><span className={progress.kind === 'determinate' ? '' : 'is-indeterminate'} style={progress.kind === 'determinate' ? { width: `${progress.percent}%` } : undefined} /></div> : null}
          {progress.kind === 'determinate' ? <div className="update-metrics"><span>{t('update.downloaded', { done: formatBytes(progress.transferred), total: formatBytes(progress.total) })}</span><span>{progress.etaSeconds === null ? t('update.rate', { rate: formatBytes(progress.bytesPerSecond) }) : t('update.eta', { seconds: progress.etaSeconds })}</span></div> : null}
        </section>
        {phase === 'partial' && snapshot.completed.length > 0 ? <p className="update-note">{t(snapshot.retryable ? 'update.partialDetail' : 'update.completedDetail', { components: completed })}</p> : null}
        {snapshot.errorCode === 'update-action-failed' || snapshot.errorCode === 'update-check-failed' ? <p className="update-note" role="status">{t('update.actionFailed')}</p> : null}
        <UpdateRestrictions blocked={snapshot.blockedComponents} condensedTrust={trustBlocked} />
        {snapshot.errorCode === 'update_cli_process_cleanup_failed' ? <p role="status">{t('update.restartRequired')}</p> : null}
        {canAct ? <Button size="lg" className="update-action" disabled={busy} onClick={() => void action(invoke)}>{phase === 'consent-required' ? <ShieldCheck /> : <RefreshCw />}{t(actionLabel)}</Button> : null}
        {(phase === 'blocked' || phase === 'partial' || phase === 'error') ? <>
          <Button variant="outline" onClick={openDownloadPage}><ExternalLink />{t('update.openDownloads')}</Button>
          {downloadPageFailed ? <p className="update-note" role="status">{t('shell.handshake.downloadAppFailed')}</p> : null}
        </> : null}
        {(phase === 'ready-to-restart' || phase === 'restarting') ? <footer>{t('update.footer')}</footer> : null}
        {snapshot.errorCode !== null ? <details className="update-technical"><summary>{t('update.technical')}</summary><code>{snapshot.errorCode}</code></details> : null}
      </section>
    </div>
  );
}
