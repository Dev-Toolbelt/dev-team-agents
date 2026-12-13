import { Download, LoaderCircle, RefreshCw, ShieldCheck, Sparkles } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';

import type { IntegratedUpdatePhase, IntegratedUpdateSnapshot, UpdateBridge } from '../../shared/update.js';
import type { MessageKey } from '../../shared/i18n/index.js';
import { Button } from '@/components/ui/button';
import { UpdateRestrictions } from '../UpdateRestrictions.js';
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

function formatBytes(value: number): string {
  if (value < 1024) return `${value} B`;
  const units = ['KB', 'MB', 'GB'];
  let current = value / 1024;
  let index = 0;
  while (current >= 1024 && index < units.length - 1) { current /= 1024; index += 1; }
  return `${Number(current.toFixed(current >= 10 ? 0 : 1))} ${units[index]}`;
}

export function UpdateApp({ bridge = window.devteamUpdate }: { readonly bridge?: UpdateBridge }) {
  const t = useT();
  const [snapshot, setSnapshot] = useState<IntegratedUpdateSnapshot>(emptySnapshot);
  const [requesting, setRequesting] = useState(false);
  const streamRevision = useRef(0);

  useEffect(() => {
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
  }, [bridge]);

  const action = async (run: () => Promise<IntegratedUpdateSnapshot>) => {
    setRequesting(true);
    const revision = streamRevision.current;
    try {
      const next = await run();
      if (revision === streamRevision.current) setSnapshot(next);
    } catch {
      if (revision === streamRevision.current) setSnapshot((current) => ({ ...current, phase: 'error', progress: { kind: 'indeterminate' }, errorCode: 'update-action-failed', retryable: true }));
    } finally { setRequesting(false); }
  };

  const progress = snapshot.progress;
  const phase = snapshot.phase;
  const busy = requesting || MUTATING.has(phase) || phase === 'checking';
  const active = MUTATING.has(phase) || phase === 'checking';
  const actionLabel = phase === 'consent-required' ? 'update.enable' : snapshot.retryable ? 'update.retry' : phase === 'current' ? 'update.checkAgain' : 'update.start';
  const invoke = phase === 'consent-required'
    ? async () => { await bridge.setAutomaticUpdates(true); return bridge.startIntegratedUpdate(); }
    : snapshot.retryable ? () => bridge.retryIntegratedUpdate()
      : phase === 'current' ? () => bridge.checkForIntegratedUpdate()
        : () => bridge.startIntegratedUpdate();
  const canAct = phase === 'consent-required' || phase === 'available' || ((phase === 'blocked' || phase === 'partial' || phase === 'error') && snapshot.retryable) || phase === 'current' || phase === 'idle';
  const completed = snapshot.completed.map((component) => t(`update.component.${component}`)).join(', ');

  return (
    <main className="update-window" aria-labelledby="update-title">
      <section className="update-card" aria-live="polite">
        <header className="update-brand"><Sparkles aria-hidden="true" /><span>{t('update.brand')}</span></header>
        <div className={`update-orbit${active ? ' is-active' : ''}`} aria-hidden="true"><div className="update-orbit-ring" /><div className="update-orbit-core"><Download /></div></div>
        <div className="update-copy">
          <h1 id="update-title">{t('update.title')}</h1>
          <p>{phase === 'consent-required' ? t('update.consentDetail') : t('update.subtitle')}</p>
        </div>
        <section className="update-stage" aria-label={t(phaseText[phase])} aria-live="polite">
          <div className="update-stage-heading"><strong>{t(phaseText[phase])}</strong>{active && progress.kind === 'determinate' ? <span>{progress.percent}%</span> : active ? <LoaderCircle className="update-spinner" aria-label={t('update.indeterminate')} /> : null}</div>
          {active ? <div className="update-progress" role="progressbar" aria-label={t(phaseText[phase])} aria-valuemin={0} aria-valuemax={100} aria-valuenow={progress.kind === 'determinate' ? progress.percent : undefined} aria-valuetext={progress.kind === 'determinate' ? `${progress.percent}%` : t('update.indeterminate')}><span className={progress.kind === 'determinate' ? '' : 'is-indeterminate'} style={progress.kind === 'determinate' ? { width: `${progress.percent}%` } : undefined} /></div> : null}
          {progress.kind === 'determinate' ? <div className="update-metrics"><span>{t('update.downloaded', { done: formatBytes(progress.transferred), total: formatBytes(progress.total) })}</span><span>{progress.etaSeconds === null ? t('update.rate', { rate: formatBytes(progress.bytesPerSecond) }) : t('update.eta', { seconds: progress.etaSeconds })}</span></div> : null}
        </section>
        {phase === 'partial' && snapshot.completed.length > 0 ? <p className="update-note">{t(snapshot.retryable ? 'update.partialDetail' : 'update.completedDetail', { components: completed })}</p> : null}
        {snapshot.errorCode !== null ? <p className="update-note" role="status">{snapshot.errorCode === 'update-action-failed' || snapshot.errorCode === 'update-check-failed' ? t('update.actionFailed') : t('update.problem', { code: snapshot.errorCode })}</p> : null}
        <UpdateRestrictions blocked={snapshot.blockedComponents} />
        {snapshot.errorCode === 'update_cli_process_cleanup_failed' ? <p role="status">{t('update.restartRequired')}</p> : null}
        {canAct ? <Button size="lg" className="update-action" disabled={busy} onClick={() => void action(invoke)}>{phase === 'consent-required' ? <ShieldCheck /> : <RefreshCw />}{t(actionLabel)}</Button> : null}
        {(phase === 'ready-to-restart' || phase === 'restarting') ? <footer>{t('update.footer')}</footer> : null}
      </section>
    </main>
  );
}
