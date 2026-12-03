// @vitest-environment jsdom
import './setup.js';
import '@testing-library/jest-dom/vitest';

import { act, cleanup, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { AboutPreview } from '../../src/renderer/about/Preview.js';
import { AboutApp, UpdateCard } from '../../src/renderer/about/AboutApp.js';
import type { AboutBridge, AboutFactsView, AboutUpdateState } from '../../src/shared/about.js';

afterEach(cleanup);

function deferred<Value>() {
  let resolve!: (value: Value) => void;
  return { promise: new Promise<Value>((next) => { resolve = next; }), resolve };
}

describe('About preview', () => {
  it('renders a deterministic available-update state without an IPC bridge', async () => {
    render(<AboutPreview state="available" />);

    expect(await screen.findByRole('heading', { name: 'Version 0.8.0 is available' })).toBeVisible();
    expect(screen.getByRole('button', { name: 'Update now' })).toBeEnabled();
    expect(screen.getByText('Dev Team Agents 0.7.0')).toBeVisible();
    await userEvent.setup().click(screen.getByText('Technical details'));
    expect(screen.getByText('Homebrew')).toBeVisible();
    expect(screen.getByText('Found: /usr/local/bin/devteam')).toBeVisible();
    expect(screen.getByText('skills sync')).toBeVisible();
  });

  it('renders the unsigned fallback with a release action', async () => {
    render(<AboutPreview state="unsigned" />);

    expect(await screen.findByText('Automatic updates are unavailable')).toBeVisible();
    expect(screen.getByRole('button', { name: 'Open release' })).toBeEnabled();
  });
});

describe('About update actions', () => {
  it('keeps a pushed update state when the initial snapshot resolves later', async () => {
    const facts = deferred<AboutFactsView>();
    const snapshot = deferred<AboutUpdateState>();
    let emit: (state: AboutUpdateState) => void = () => undefined;
    const bridge: AboutBridge = {
      facts: () => facts.promise,
      updateState: () => snapshot.promise,
      checkForAppUpdate: () => Promise.resolve({ kind: 'current', version: '0.7.0' }),
      downloadAppUpdate: () => Promise.resolve({ kind: 'current', version: '0.7.0' }),
      installAppUpdate: () => Promise.resolve({ kind: 'current', version: '0.7.0' }),
      openLink: () => Promise.resolve(),
      onUpdateState: (next) => { emit = next; return () => undefined; },
      appLanguage: () => Promise.resolve({ choice: 'auto', resolved: 'en', systemLanguage: 'en-US', regionalLocale: 'en-US', enabled: false }),
      onAppLanguageChanged: () => () => undefined,
    };
    render(<AboutApp bridge={bridge} />);
    act(() => emit({ kind: 'available', version: '0.8.0' }));
    expect(await screen.findByRole('heading', { name: 'Version 0.8.0 is available' })).toBeVisible();
    await act(async () => {
      facts.resolve({ appVersion: '0.7.0', electronVersion: '44.5.1', packaged: true, codeSigned: true });
      snapshot.resolve({ kind: 'current', version: '0.7.0' });
      await Promise.resolve();
    });
    expect(screen.getByRole('heading', { name: 'Version 0.8.0 is available' })).toBeVisible();
  });

  it('requires an explicit click before asking the bridge to download', async () => {
    const user = userEvent.setup();
    const download = vi.fn().mockResolvedValue(undefined);
    const card = { current: null };

    render(
      <UpdateCard
        ref={card}
        state={{ kind: 'available', version: '0.8.0' }}
        action={null}
        onCheck={vi.fn().mockResolvedValue(undefined)}
        onDownload={download}
        onInstall={vi.fn().mockResolvedValue(undefined)}
        onRelease={vi.fn().mockResolvedValue(undefined)}
      />,
    );

    expect(download).not.toHaveBeenCalled();
    await user.click(screen.getByRole('button', { name: 'Update now' }));
    expect(download).toHaveBeenCalledOnce();
  });

  it('opens only allowlisted footer links through the bridge', async () => {
    const user = userEvent.setup();
    const openLink = vi.fn().mockResolvedValue(undefined);
    render(
      <AboutApp bridge={{
        facts: () => Promise.resolve({ appVersion: '0.7.0', electronVersion: '44.5.1', packaged: true, codeSigned: true }),
        updateState: () => Promise.resolve({ kind: 'current', version: '0.7.0' } as const),
        checkForAppUpdate: () => Promise.resolve({ kind: 'current', version: '0.7.0' } as const),
        downloadAppUpdate: vi.fn(), installAppUpdate: vi.fn(), openLink,
        onUpdateState: () => () => undefined,
        appLanguage: () => Promise.resolve({ choice: 'auto', resolved: 'en', systemLanguage: 'en-US', regionalLocale: 'en-US', enabled: false }),
        onAppLanguageChanged: () => () => undefined,
      }} />,
    );
    await screen.findByText('App is up to date');
    await user.click(screen.getByRole('button', { name: 'Privacy' }));
    expect(openLink).toHaveBeenCalledWith('privacy');
  });
});
