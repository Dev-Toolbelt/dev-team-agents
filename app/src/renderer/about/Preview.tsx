import { useMemo } from 'react';

import { AboutApp } from './AboutApp.js';
import type { AboutBridge, AboutUpdateState } from '../../shared/about.js';

const previews: Record<string, AboutUpdateState> = {
  checking: { kind: 'checking' },
  current: { kind: 'current', version: '0.7.0' },
  available: { kind: 'available', version: '0.8.0' },
  downloading: { kind: 'downloading', version: '0.8.0', percent: 64 },
  ready: { kind: 'ready', version: '0.8.0' },
  restarting: { kind: 'restarting', version: '0.8.0' },
  unsigned: { kind: 'unsupported', reason: 'unsigned', releaseUrl: 'preview' },
  // eslint-disable-next-line i18n/no-untranslated-text -- an updater error arrives as received
  error: { kind: 'error', message: 'Could not reach the release service. Try again.' },
};

/** A no-IPC visual harness: `about.html?preview=available` renders the production screen with fixed bridge answers. */
export function AboutPreview({ state: name }: { state: string }) {
  const bridge = useMemo<AboutBridge>(() => {
    const state = previews[name] ?? previews.current!;
    return {
      facts: () => Promise.resolve({
        appVersion: '0.7.0', electronVersion: '44.5.1', packaged: true, codeSigned: true,
        cli: { state: 'found', path: '/usr/local/bin/devteam', source: 'Homebrew', storeVersion: '2.4.0', jsonContract: 1 },
        mutatingCommandsRun: ['skills sync'],
      }),
      updateState: () => Promise.resolve(state),
      checkForAppUpdate: () => Promise.resolve(state),
      downloadAppUpdate: () => Promise.resolve(state),
      installAppUpdate: () => Promise.resolve(state),
      openLink: () => Promise.resolve(),
      onUpdateState: () => () => undefined,
      appLanguage: () => Promise.resolve({ choice: 'auto', resolved: 'en', systemLanguage: 'en-US', regionalLocale: 'en-US', enabled: false }),
      onAppLanguageChanged: () => () => undefined,
    };
  }, [name]);
  return <AboutApp bridge={bridge} />;
}
