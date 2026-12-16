import { useEffect, useRef, useState, type ReactNode, type RefObject } from 'react';
import { CheckCircle2, ChevronDown, CircleAlert, Download, ExternalLink, LoaderCircle, MonitorCog, RefreshCw, ShieldCheck, Wrench } from 'lucide-react';

import { Button } from '@/components/ui/button';
import logo from '../logo/logo-principal-dark-mono-branca.png';
import { UpdateRestrictions } from '../UpdateRestrictions.js';
import { useT } from '../i18n/LanguageProvider.js';
import { DISPLAY_NAME as APP_NAME, RELEASES_PAGE_URL, type AboutBridge, type AboutFactsView, type AboutUpdateState } from '../../shared/about.js';
import type { Translate } from '../../shared/i18n/index.js';
import type { IntegratedUpdateSnapshot } from '../../shared/update.js';

type LocalError = 'about.errorService' | 'about.errorCheck' | 'about.errorDownload' | 'about.errorInstall';

type Action = 'check' | 'download' | 'install' | 'link' | null;
type AboutLink = 'release' | 'acknowledgments' | 'privacy';

function integratedAboutState(snapshot: IntegratedUpdateSnapshot, facts: AboutFactsView | null = null): AboutUpdateState {
  const version = (snapshot.versions.app.target ?? snapshot.versions.cli.target ?? snapshot.versions.core.target ?? snapshot.versions.app.installed) || '—';
  if (snapshot.phase === 'current') return { kind: 'current', version };
  if (snapshot.phase === 'ready-to-restart') return { kind: 'ready', version };
  if (snapshot.phase === 'restarting') return { kind: 'restarting', version };
  if (snapshot.phase === 'blocked' && snapshot.errorCode === 'update_trust_unavailable') {
    const reason = facts?.packaged === false ? 'development' : facts?.codeSigned === false ? 'unsigned' : 'release';
    return { kind: 'unsupported', reason, releaseUrl: 'release' };
  }
  if (snapshot.phase === 'error' || snapshot.phase === 'blocked' || snapshot.phase === 'partial') return { kind: 'error', message: snapshot.errorCode ?? 'integrated-update-failed', releaseUrl: RELEASES_PAGE_URL, ...(snapshot.errorCode === 'update_app_rate_limited' ? { code: 'rate-limit' as const } : {}) };
  if (snapshot.phase === 'idle' || snapshot.phase === 'available' || snapshot.phase === 'consent-required') return { kind: 'available', version };
  if (snapshot.phase === 'downloading-cli') return { kind: 'downloading', version, percent: snapshot.progress.kind === 'determinate' ? snapshot.progress.percent : null };
  return { kind: 'checking' };
}

export function AboutApp({ bridge = (window as unknown as { devteamAbout: AboutBridge }).devteamAbout }: { bridge?: AboutBridge } = {}) {
  const t = useT();
  const heading = useRef<HTMLHeadingElement>(null);
  const updateCard = useRef<HTMLElement>(null);
  const [facts, setFacts] = useState<AboutFactsView | null>(null);
  const [snapshot, setSnapshot] = useState<IntegratedUpdateSnapshot | null>(null);
  const updateState: AboutUpdateState = snapshot === null ? { kind: 'checking' } : integratedAboutState(snapshot, facts);
  const streamRevision = useRef(0);
  const [localError, setLocalError] = useState<LocalError | null>(null);
  const state: AboutUpdateState = localError === null ? updateState : { kind: 'error', message: t(localError), releaseUrl: RELEASES_PAGE_URL };
  const setState = (next: IntegratedUpdateSnapshot) => { setLocalError(null); setSnapshot(next); };
  const [action, setAction] = useState<Action>(null);
  const [announceError, setAnnounceError] = useState(false);
  const requestedCheck = useRef(false);

  // Runs once per bridge, at mount: it only starts the first check and reads facts; texts are translated at render.
  useEffect(() => {
    let active = true;
    let receivedUpdateEvent = false;
    heading.current?.focus();
    const unsubscribe = bridge.integratedUpdate.onIntegratedUpdateChanged((next) => {
      if (!active) return;
      receivedUpdateEvent = true;
      streamRevision.current += 1;
      const integrated = integratedAboutState(next);
      setState(next);
      if (requestedCheck.current && integrated.kind === 'available') updateCard.current?.focus();
      if (integrated.kind !== 'checking') requestedCheck.current = false;
    });
    void Promise.all([bridge.facts(), bridge.integratedUpdate.updateSnapshot()])
      .then(([nextFacts, nextState]) => {
        if (!active) return;
        setFacts(nextFacts);
        if (receivedUpdateEvent) return;
        const integrated = integratedAboutState(nextState, nextFacts);
        setState(nextState);
        if (integrated.kind !== 'downloading' && integrated.kind !== 'ready' && integrated.kind !== 'restarting') void check();
      })
      .catch(() => {
        if (active && !receivedUpdateEvent) setLocalError('about.errorService');
      });
    return () => {
      active = false;
      unsubscribe();
    };
  }, [bridge]);

  const appVersion = facts?.appVersion ?? t('about.unknown');

  async function check(userInitiated = false) {
    setAction('check');
    setAnnounceError(false);
    requestedCheck.current = true;
    const revision = streamRevision.current;
    try {
      const next = await (userInitiated && updateState.kind === 'error' ? bridge.integratedUpdate.retryIntegratedUpdate() : bridge.integratedUpdate.checkForIntegratedUpdate());
      if (revision === streamRevision.current) setState(next);
    } catch {
      if (revision === streamRevision.current) {
        setAnnounceError(userInitiated);
        setLocalError('about.errorCheck');
      }
    } finally {
      setAction(null);
    }
  }

  async function download() {
    setAction('download');
    setAnnounceError(false);
    try {
      setState(await bridge.integratedUpdate.startIntegratedUpdate());
    } catch {
      setAnnounceError(true);
      setLocalError('about.errorDownload');
    } finally {
      setAction(null);
    }
  }

  async function install() {
    setAction('install');
    setAnnounceError(false);
    try {
      setState(await bridge.integratedUpdate.startIntegratedUpdate());
    } catch {
      setAnnounceError(true);
      setLocalError('about.errorInstall');
      setAction(null);
    }
  }

  async function openLink(kind: AboutLink) {
    setAction('link');
    try {
      await bridge.openLink(kind);
    } finally {
      setAction(null);
    }
  }

  return (
    <div className="about-window">
      <header className="about-hero">
        <div className="about-hero-plane" aria-hidden="true" />
        <div className="about-hero-content">
          <img src={logo} alt={APP_NAME} className="about-logo" />
          <p className="about-version"><span>{t('about.version')}</span> {appVersion}</p>
        </div>
      </header>

      <main className="about-content">
        <section aria-labelledby="about-details-title">
          <h1 ref={heading} id="about-details-title" tabIndex={-1} className="sr-only">{t('about.title', { app: APP_NAME })}</h1>
          <div className="about-facts">
            <Fact icon={<MonitorCog />} label={t('about.application')} value={t('about.applicationValue', { app: APP_NAME, version: appVersion })} />
            <Fact icon={<Wrench />} label={t('about.electron')} value={facts?.electronVersion ?? t('about.unknown')} />
            <Fact icon={<ShieldCheck />} label={t('about.build')} value={facts?.packaged === true ? (facts.codeSigned ? t('about.buildSigned') : t('about.buildBeta')) : t('about.buildDevelopment')} />
            <Fact icon={<CheckCircle2 />} label={t('about.channel')} value={t('about.channelValue')} />
          </div>
          <TechnicalDetails facts={facts ?? { appVersion, electronVersion: t('about.unknown'), packaged: false, codeSigned: false }} />
        </section>
        <UpdateRestrictions blocked={snapshot?.blockedComponents} />
        <UpdateCard ref={updateCard} retryable={localError !== null || snapshot?.retryable === true} state={state} action={action} announceError={announceError} onCheck={() => check(true)} onDownload={download} onInstall={install} onRelease={() => openLink('release')} />
      </main>

      <footer className="about-footer">
        <nav aria-label={t('about.links')} className="about-footer-links">
          <Button variant="link" size="sm" onClick={() => void openLink('release')} disabled={action === 'link'}>{t('about.releaseNotes')} <ExternalLink aria-hidden="true" /></Button>
          <Button variant="link" size="sm" onClick={() => void openLink('acknowledgments')} disabled={action === 'link'}>{t('about.acknowledgments')} <ExternalLink aria-hidden="true" /></Button>
          <Button variant="link" size="sm" onClick={() => void openLink('privacy')} disabled={action === 'link'}>{t('about.privacy')} <ExternalLink aria-hidden="true" /></Button>
        </nav>
        <p>{t('about.copyright', { year: new Date().getFullYear(), app: APP_NAME })}</p>
      </footer>
    </div>
  );
}

export function Fact({ icon, label, value }: { icon: ReactNode; label: string; value: string }) {
  return <div className="about-fact"><span aria-hidden="true">{icon}</span><span>{label}</span><strong>{value}</strong></div>;
}

export function TechnicalDetails({ facts }: { facts: AboutFactsView }) {
  const t = useT();
  const cli = facts.cli;
  const unavailable = t('about.unavailable');
  const cliState = cli === undefined ? unavailable : cli.state === 'found' ? (cli.path === null ? t('about.cliFound') : t('about.cliFoundAt', { path: cli.path })) : cli.state === 'missing' ? t('about.cliMissing') : t('about.cliUnresolved');
  const writeActions = facts.mutatingCommandsRun?.length ? facts.mutatingCommandsRun.join(', ') : t('about.writeActionsNone');
  return (
    <details className="about-technical" aria-label={t('about.technical')}>
      <summary>{t('about.technical')} <ChevronDown aria-hidden="true" /></summary>
      <dl>
        <Diagnostic label={t('about.cliResolution')} value={cliState} />
        <Diagnostic label={t('about.cliSource')} value={cli?.source ?? unavailable} />
        <Diagnostic label={t('about.storeVersion')} value={cli?.storeVersion ?? unavailable} />
        <Diagnostic label={t('about.jsonContract')} value={cli?.jsonContract === null || cli?.jsonContract === undefined ? unavailable : `v${cli.jsonContract}`} />
        <Diagnostic label={t('about.writeActions')} value={writeActions} />
      </dl>
    </details>
  );
}

function Diagnostic({ label, value }: { label: string; value: string }) {
  return <div><dt>{label}</dt><dd>{value}</dd></div>;
}

export const UpdateCard = ({ state, action, retryable = true, announceError = false, onCheck, onDownload, onInstall, onRelease, ref }: {
  state: AboutUpdateState; action: Action; retryable?: boolean; announceError?: boolean; onCheck: () => Promise<void>; onDownload: () => Promise<void>; onInstall: () => Promise<void>; onRelease: () => Promise<void>; ref: RefObject<HTMLElement | null>;
}) => {
  const t = useT();
  const content = stateCopy(state, t);
  const busy = state.kind === 'checking' || state.kind === 'downloading' || state.kind === 'restarting' || action !== null;
  const isError = state.kind === 'error';
  return (
    <section ref={ref} className="about-update" aria-labelledby="about-update-title" aria-live="polite" tabIndex={-1} {...(isError && announceError ? { role: 'alert' } : {})}>
      <div className="about-update-copy">
        <span className="about-update-icon" aria-hidden="true">{content.icon}</span>
        <div>
          <h2 id="about-update-title">{content.title}</h2>
          <p>{content.detail}</p>
        </div>
      </div>
      <div className="about-update-action">
        {state.kind === 'available' ? <Button size="lg" onClick={() => void onDownload()} disabled={busy}>{action === 'download' ? t('about.downloading') : <><Download />{t('about.updateNow')}</>}</Button> : null}
        {state.kind === 'ready' ? <Button size="lg" onClick={() => void onInstall()} disabled={busy}>{t('about.restartInstall')}</Button> : null}
        {state.kind === 'current' || (state.kind === 'error' && retryable) ? <Button variant="outline" onClick={() => void onCheck()} disabled={busy}><RefreshCw />{state.kind === 'error' ? t('about.tryAgain') : t('about.checkAgain')}</Button> : null}
        {(state.kind === 'unsupported' || state.kind === 'error') && state.releaseUrl !== null ? <Button variant="outline" onClick={() => void onRelease()} disabled={busy}><ExternalLink />{t('about.openRelease')}</Button> : null}
        {(state.kind === 'checking' || state.kind === 'downloading' || state.kind === 'restarting') ? <Button variant="outline" disabled><LoaderCircle className="animate-spin" />{state.kind === 'downloading' && state.percent !== null ? `${state.percent}%` : t('about.wait')}</Button> : null}
      </div>
    </section>
  );
};

export function stateCopy(state: AboutUpdateState, t: Translate): { title: string; detail: string; icon: ReactNode } {
  switch (state.kind) {
    case 'checking': return { title: t('about.checking'), detail: t('about.checkingDetail', { app: APP_NAME }), icon: <LoaderCircle className="animate-spin" /> };
    case 'current': return { title: t('about.current'), detail: t('about.currentDetail', { version: state.version }), icon: <CheckCircle2 /> };
    case 'available': return { title: t('about.availableTitle', { version: state.version }), detail: t('about.availableDetail'), icon: <Download /> };
    case 'downloading': return { title: t('about.downloadingTitle', { version: state.version }), detail: state.percent === null ? t('about.downloadingPreparing') : t('about.downloadingPercent', { percent: state.percent }), icon: <LoaderCircle className="animate-spin" /> };
    case 'ready': return { title: t('about.readyTitle'), detail: t('about.readyDetail', { app: APP_NAME }), icon: <CheckCircle2 /> };
    case 'restarting': return { title: t('about.restartingTitle'), detail: t('about.restartingDetail'), icon: <LoaderCircle className="animate-spin" /> };
    case 'unsupported': return { title: t('about.unsupportedTitle'), detail: unsupportedCopy(state.reason, t), icon: <ShieldCheck /> };
    case 'error': return { title: t('about.errorTitle'), detail: state.code === 'rate-limit' ? t('about.errorRateLimited') : state.message, icon: <CircleAlert /> };
  }
}

function unsupportedCopy(reason: Extract<AboutUpdateState, { kind: 'unsupported' }>['reason'], t: Translate): string {
  if (reason === 'development') return t('about.unsupportedDevelopment');
  if (reason === 'unsigned') return t('about.unsupportedUnsigned');
  if (reason === 'platform') return t('about.unsupportedPlatform');
  return t('about.unsupportedNoRelease');
}
