// @vitest-environment jsdom
import './setup.js';
import '@testing-library/jest-dom/vitest';

import { act, cleanup, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { AboutApp } from '../../src/renderer/about/AboutApp.js';
import type { AboutBridge, AboutFactsView } from '../../src/shared/about.js';
import type { IntegratedUpdateSnapshot } from '../../src/shared/update.js';

afterEach(cleanup);

function snapshot(phase: IntegratedUpdateSnapshot['phase'], over: Partial<IntegratedUpdateSnapshot> = {}): IntegratedUpdateSnapshot {
  return { phase, automaticUpdates: false, versions: { app: { installed: '0.7.0', target: phase === 'available' ? '0.8.0' : null }, cli: { installed: null, target: null }, core: { installed: null, target: null } }, completed: [], progress: { kind: 'indeterminate' }, errorCode: null, retryable: false, ...over };
}

function bridge(initial: IntegratedUpdateSnapshot) {
  let emit: (next: IntegratedUpdateSnapshot) => void = () => undefined;
  const integratedUpdate = { updateSnapshot: vi.fn().mockResolvedValue(initial), checkForIntegratedUpdate: vi.fn().mockResolvedValue(initial), startIntegratedUpdate: vi.fn().mockResolvedValue(initial), retryIntegratedUpdate: vi.fn().mockResolvedValue(initial), setAutomaticUpdates: vi.fn().mockResolvedValue(initial), onIntegratedUpdateChanged: vi.fn((next: (snapshot: IntegratedUpdateSnapshot) => void) => { emit = next; return () => undefined; }) };
  const value = { integratedUpdate, facts: vi.fn().mockResolvedValue({ appVersion: '0.7.0', electronVersion: '44.5.1', packaged: true, codeSigned: true }), updateState: vi.fn(), checkForAppUpdate: vi.fn(), downloadAppUpdate: vi.fn(), installAppUpdate: vi.fn(), openLink: vi.fn().mockResolvedValue(undefined), onUpdateState: vi.fn(), appLanguage: vi.fn().mockResolvedValue({ choice: 'auto', resolved: 'en', systemLanguage: 'en-US', regionalLocale: 'en-US', enabled: false }), onAppLanguageChanged: vi.fn(() => () => undefined) } as unknown as AboutBridge;
  return { value, integratedUpdate, emit: (next: IntegratedUpdateSnapshot) => act(() => emit(next)) };
}

describe('About integrated updates', () => {
  it('shows an available coordinator update and starts it only after a click', async () => {
    const fixture = bridge(snapshot('available'));
    render(<AboutApp bridge={fixture.value} />);
    await userEvent.setup().click(await screen.findByRole('button', { name: 'Update now' }));
    expect(fixture.integratedUpdate.startIntegratedUpdate).toHaveBeenCalledOnce();
  });

  it('keeps a fresher streamed error instead of an older initial snapshot', async () => {
    const fixture = bridge(snapshot('current'));
    let resolve!: (next: IntegratedUpdateSnapshot) => void;
    fixture.integratedUpdate.updateSnapshot.mockReturnValue(new Promise<IntegratedUpdateSnapshot>((settle) => { resolve = settle; }));
    render(<AboutApp bridge={fixture.value} />);
    fixture.emit(snapshot('error', { errorCode: 'manifest-invalid', retryable: true }));
    expect(await screen.findByText('manifest-invalid')).toBeVisible();
    await act(async () => { resolve(snapshot('current')); await Promise.resolve(); });
    expect(screen.getByText('manifest-invalid')).toBeVisible();
    expect(fixture.integratedUpdate.checkForIntegratedUpdate).not.toHaveBeenCalled();
  });

  it('offers retry for a partial coordinator outcome', async () => {
    const fixture = bridge(snapshot('partial', { errorCode: 'core-failed', retryable: true }));
    render(<AboutApp bridge={fixture.value} />);
    await userEvent.setup().click(await screen.findByRole('button', { name: 'Try again' }));
    expect(fixture.integratedUpdate.retryIntegratedUpdate).toHaveBeenCalledOnce();
  });

  it('uses the coordinator retry operation after an integrated error', async () => {
    const fixture = bridge(snapshot('error', { errorCode: 'network', retryable: true }));
    render(<AboutApp bridge={fixture.value} />);
    await userEvent.setup().click(await screen.findByRole('button', { name: 'Try again' }));
    expect(fixture.integratedUpdate.retryIntegratedUpdate).toHaveBeenCalledOnce();
  });

  it.each([
    ['error', 'update_check_failed', true],
    ['partial', 'update_core_sync_incomplete', true],
    ['blocked', 'update_app_check_failed', false],
  ] as const)('offers the download page on a %s outcome (%s)', async (phase, errorCode, retryable) => {
    const fixture = bridge(snapshot(phase, { errorCode, retryable }));
    render(<AboutApp bridge={fixture.value} />);
    await userEvent.setup().click(await screen.findByRole('button', { name: 'Open release' }));
    expect(fixture.value.openLink).toHaveBeenCalledWith('release');
  });

  it('names GitHub’s rate limit instead of showing the error code, with the download page', async () => {
    const fixture = bridge(snapshot('blocked', { errorCode: 'update_app_rate_limited', retryable: true, blockedComponents: { cli: 'update_app_rate_limited', core: 'update_app_rate_limited' } }));
    render(<AboutApp bridge={fixture.value} />);
    expect(await screen.findByText(/GitHub's rate limit stopped the update check/)).toBeVisible();
    expect(screen.getAllByText(/GitHub's rate limit stopped the update check/)).toHaveLength(1);
    expect(screen.queryByRole('list', { name: /restrictions/i })).not.toBeInTheDocument();
    expect(screen.queryByText('update_app_rate_limited')).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Open release' })).toBeInTheDocument();
  });

  it('offers the allowlisted release page when signed update trust is unavailable', async () => {
    const fixture = bridge(snapshot('blocked', { errorCode: 'update_trust_unavailable' }));
    render(<AboutApp bridge={fixture.value} />);
    await userEvent.setup().click(await screen.findByRole('button', { name: 'Open release' }));
    expect(fixture.value.openLink).toHaveBeenCalledWith('release');
  });
  it.each([
    [false, false, 'Automatic updates are unavailable in a development build.'],
    [true, false, 'This unsigned build can only be updated manually from its release page.'],
  ])('explains build eligibility from facts (%s/%s)', async (packaged, codeSigned, detail) => {
    const fixture = bridge(snapshot('blocked', { errorCode: 'update_trust_unavailable' }));
    fixture.value.facts = vi.fn().mockResolvedValue({ appVersion: '0.7.0', electronVersion: '44.5.1', packaged, codeSigned });
    render(<AboutApp bridge={fixture.value} />);
    expect(await screen.findByText(detail)).toBeVisible();
    expect(fixture.integratedUpdate.startIntegratedUpdate).not.toHaveBeenCalled();
  });

  it('preserves technical facts and allowlisted footer link actions', async () => {
    const fixture = bridge(snapshot('current'));
    const facts: AboutFactsView = { appVersion: '0.7.0', electronVersion: '44.5.1', packaged: true, codeSigned: true, cli: { state: 'found', path: '/usr/local/bin/devteam', source: 'Homebrew', storeVersion: '3.1.0', jsonContract: 2 }, mutatingCommandsRun: ['skills sync'] };
    fixture.value.facts = vi.fn().mockResolvedValue(facts);
    render(<AboutApp bridge={fixture.value} />);
    await screen.findByText('Dev Team Agents 0.7.0');
    await userEvent.setup().click(screen.getByText('Technical details'));
    expect(screen.getByText('Found: /usr/local/bin/devteam')).toBeVisible();
    expect(screen.getByText('Homebrew')).toBeVisible();
    expect(screen.getByText('skills sync')).toBeVisible();
    for (const [label, kind] of [['Release notes', 'release'], ['Acknowledgments', 'acknowledgments'], ['Privacy', 'privacy']] as const) {
      await userEvent.setup().click(screen.getByRole('button', { name: label }));
      expect(fixture.value.openLink).toHaveBeenLastCalledWith(kind);
    }
  });

});
