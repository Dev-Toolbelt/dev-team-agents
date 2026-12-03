import { useEffect, useRef, useState, type ReactNode, type RefObject } from 'react';
import { CheckCircle2, ChevronDown, CircleAlert, Download, ExternalLink, LoaderCircle, MonitorCog, RefreshCw, ShieldCheck, Wrench } from 'lucide-react';

import { Button } from '@/components/ui/button';
import logo from '../logo/logo-principal-dark-mono-branca.png';
import type { AboutBridge, AboutFactsView, AboutUpdateState } from '../../shared/about.js';

const emptyFacts: AboutFactsView = {
  appVersion: 'Unknown',
  electronVersion: 'Unknown',
  packaged: false,
  codeSigned: false,
};

type Action = 'check' | 'download' | 'install' | 'link' | null;
type AboutLink = 'release' | 'acknowledgments' | 'privacy';

export function AboutApp({ bridge = (window as unknown as { devteamAbout: AboutBridge }).devteamAbout }: { bridge?: AboutBridge } = {}) {
  const heading = useRef<HTMLHeadingElement>(null);
  const updateCard = useRef<HTMLElement>(null);
  const [facts, setFacts] = useState<AboutFactsView>(emptyFacts);
  const [state, setState] = useState<AboutUpdateState>({ kind: 'checking' });
  const [action, setAction] = useState<Action>(null);
  const [announceError, setAnnounceError] = useState(false);
  const requestedCheck = useRef(false);

  useEffect(() => {
    let active = true;
    let receivedUpdateEvent = false;
    heading.current?.focus();
    const unsubscribe = bridge.onUpdateState((next) => {
      receivedUpdateEvent = true;
      setState(next);
      if (requestedCheck.current && next.kind === 'available') updateCard.current?.focus();
      if (next.kind !== 'checking') requestedCheck.current = false;
    });
    void Promise.all([bridge.facts(), bridge.updateState()])
      .then(([nextFacts, nextState]) => {
        if (!active) return;
        setFacts(nextFacts);
        if (receivedUpdateEvent) return;
        setState(nextState);
        if (nextState.kind !== 'downloading' && nextState.kind !== 'ready' && nextState.kind !== 'restarting') void check();
      })
      .catch(() => {
        if (active && !receivedUpdateEvent) setState({ kind: 'error', message: 'The About window could not reach the application service.' });
      });
    return () => {
      active = false;
      unsubscribe();
    };
  }, [bridge]);

  async function check(userInitiated = false) {
    setAction('check');
    setAnnounceError(false);
    requestedCheck.current = true;
    try {
      setState(await bridge.checkForAppUpdate());
    } catch {
      setAnnounceError(userInitiated);
      setState({ kind: 'error', message: 'Could not check for updates. Try again.' });
    } finally {
      setAction(null);
    }
  }

  async function download() {
    setAction('download');
    setAnnounceError(false);
    try {
      setState(await bridge.downloadAppUpdate());
    } catch {
      setAnnounceError(true);
      setState({ kind: 'error', message: 'Could not download the update. Try again.' });
    } finally {
      setAction(null);
    }
  }

  async function install() {
    setAction('install');
    setAnnounceError(false);
    try {
      setState(await bridge.installAppUpdate());
    } catch {
      setAnnounceError(true);
      setState({ kind: 'error', message: 'Could not start the installer. Try again.' });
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
          <img src={logo} alt="Dev Team Agents" className="about-logo" />
          <p className="about-version"><span>Version</span> {facts.appVersion}</p>
        </div>
      </header>

      <main className="about-content">
        <section aria-labelledby="about-details-title">
          <h1 ref={heading} id="about-details-title" tabIndex={-1} className="sr-only">About Dev Team Agents</h1>
          <div className="about-facts">
            <Fact icon={<MonitorCog />} label="Application" value={`Dev Team Agents ${facts.appVersion}`} />
            <Fact icon={<Wrench />} label="Electron" value={facts.electronVersion} />
            <Fact icon={<ShieldCheck />} label="Build" value={facts.packaged ? (facts.codeSigned ? 'Packaged and signed' : 'Packaged beta') : 'Development'} />
            <Fact icon={<CheckCircle2 />} label="Update channel" value="Signed application releases" />
          </div>
          <TechnicalDetails facts={facts} />
        </section>
        <UpdateCard ref={updateCard} state={state} action={action} announceError={announceError} onCheck={() => check(true)} onDownload={download} onInstall={install} onRelease={() => openLink('release')} />
      </main>

      <footer className="about-footer">
        <nav aria-label="About links" className="about-footer-links">
          <Button variant="link" size="sm" onClick={() => void openLink('release')} disabled={action === 'link'}>Release notes <ExternalLink aria-hidden="true" /></Button>
          <Button variant="link" size="sm" onClick={() => void openLink('acknowledgments')} disabled={action === 'link'}>Acknowledgments <ExternalLink aria-hidden="true" /></Button>
          <Button variant="link" size="sm" onClick={() => void openLink('privacy')} disabled={action === 'link'}>Privacy <ExternalLink aria-hidden="true" /></Button>
        </nav>
        <p>© {new Date().getFullYear()} Dev Team Agents contributors</p>
      </footer>
    </div>
  );
}

export function Fact({ icon, label, value }: { icon: ReactNode; label: string; value: string }) {
  return <div className="about-fact"><span aria-hidden="true">{icon}</span><span>{label}</span><strong>{value}</strong></div>;
}

export function TechnicalDetails({ facts }: { facts: AboutFactsView }) {
  const cli = facts.cli;
  const cliState = cli === undefined ? 'Unavailable' : cli.state === 'found' ? `Found${cli.path === null ? '' : `: ${cli.path}`}` : cli.state === 'missing' ? 'Not installed' : 'Not resolved';
  const writeActions = facts.mutatingCommandsRun?.length ? facts.mutatingCommandsRun.join(', ') : 'None in this session';
  return (
    <details className="about-technical" aria-label="Technical details">
      <summary>Technical details <ChevronDown aria-hidden="true" /></summary>
      <dl>
        <Diagnostic label="CLI resolution" value={cliState} />
        <Diagnostic label="CLI source" value={cli?.source ?? 'Unavailable'} />
        <Diagnostic label="Harness/store version" value={cli?.storeVersion ?? 'Unavailable'} />
        <Diagnostic label="JSON contract" value={cli?.jsonContract === null || cli?.jsonContract === undefined ? 'Unavailable' : `v${cli.jsonContract}`} />
        <Diagnostic label="Write actions" value={writeActions} />
      </dl>
    </details>
  );
}

function Diagnostic({ label, value }: { label: string; value: string }) {
  return <div><dt>{label}</dt><dd>{value}</dd></div>;
}

export const UpdateCard = ({ state, action, announceError = false, onCheck, onDownload, onInstall, onRelease, ref }: {
  state: AboutUpdateState; action: Action; announceError?: boolean; onCheck: () => Promise<void>; onDownload: () => Promise<void>; onInstall: () => Promise<void>; onRelease: () => Promise<void>; ref: RefObject<HTMLElement | null>;
}) => {
  const content = stateCopy(state);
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
        {state.kind === 'available' ? <Button size="lg" onClick={() => void onDownload()} disabled={busy}>{action === 'download' ? 'Downloading…' : <><Download />Update now</>}</Button> : null}
        {state.kind === 'ready' ? <Button size="lg" onClick={() => void onInstall()} disabled={busy}>Restart and install</Button> : null}
        {state.kind === 'current' || state.kind === 'error' ? <Button variant="outline" onClick={() => void onCheck()} disabled={busy}><RefreshCw />{state.kind === 'error' ? 'Try again' : 'Check again'}</Button> : null}
        {state.kind === 'unsupported' && state.releaseUrl !== null ? <Button variant="outline" onClick={() => void onRelease()} disabled={busy}><ExternalLink />Open release</Button> : null}
        {(state.kind === 'checking' || state.kind === 'downloading' || state.kind === 'restarting') ? <Button variant="outline" disabled><LoaderCircle className="animate-spin" />{state.kind === 'downloading' && state.percent !== null ? `${state.percent}%` : 'Please wait'}</Button> : null}
      </div>
    </section>
  );
};

export function stateCopy(state: AboutUpdateState): { title: string; detail: string; icon: ReactNode } {
  switch (state.kind) {
    case 'checking': return { title: 'Checking for updates…', detail: 'Looking for a newer signed version of Dev Team Agents.', icon: <LoaderCircle className="animate-spin" /> };
    case 'current': return { title: 'App is up to date', detail: `Version ${state.version} is the newest signed version available.`, icon: <CheckCircle2 /> };
    case 'available': return { title: `Version ${state.version} is available`, detail: 'Update now downloads the signed update, then restarts the app to finish installation.', icon: <Download /> };
    case 'downloading': return { title: `Downloading version ${state.version}`, detail: state.percent === null ? 'Preparing the signed update…' : `Downloaded ${state.percent}%`, icon: <LoaderCircle className="animate-spin" /> };
    case 'ready': return { title: 'Update ready', detail: 'Restart Dev Team Agents to finish installation.', icon: <CheckCircle2 /> };
    case 'restarting': return { title: 'Restarting to install update…', detail: 'The app will close and reopen automatically.', icon: <LoaderCircle className="animate-spin" /> };
    case 'unsupported': return { title: 'Automatic updates are unavailable', detail: unsupportedCopy(state.reason), icon: <ShieldCheck /> };
    case 'error': return { title: 'Could not check for updates', detail: state.message, icon: <CircleAlert /> };
  }
}

function unsupportedCopy(reason: Extract<AboutUpdateState, { kind: 'unsupported' }>['reason']): string {
  if (reason === 'development') return 'Automatic updates are unavailable in a development build.';
  if (reason === 'unsigned') return 'This unsigned build can only be updated manually from its release page.';
  if (reason === 'platform') return 'Automatic updates are not available on this platform.';
  return 'No signed application release is available yet.';
}
