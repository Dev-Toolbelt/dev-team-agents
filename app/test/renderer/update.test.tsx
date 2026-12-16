// @vitest-environment jsdom
import './setup.js';
import '@testing-library/jest-dom/vitest';

import { act, cleanup, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { AppDialog } from '../../src/components/AppDialog.js';
import { UpdateApp } from '../../src/renderer/update/UpdateApp.js';
import { LanguageProvider } from '../../src/renderer/i18n/LanguageProvider.js';
import type { AppLanguageState } from '../../src/shared/api.js';
import type { IntegratedUpdateSnapshot, UpdateBridge } from '../../src/shared/update.js';
import { fakeBridge, installBridge } from './support.js';

afterEach(cleanup);

function snapshot(overrides: Partial<IntegratedUpdateSnapshot> = {}): IntegratedUpdateSnapshot {
  return {
    phase: 'consent-required', automaticUpdates: false,
    versions: { app: { installed: '0.11.0', target: null }, cli: { installed: '0.11.0', target: null }, core: { installed: '0.11.0', target: null } },
    completed: [], progress: { kind: 'indeterminate' }, errorCode: null, retryable: false,
    ...overrides,
  };
}

function bridge(initial: IntegratedUpdateSnapshot) {
  let emit: (next: IntegratedUpdateSnapshot) => void = () => undefined;
  const methods: UpdateBridge = {
    updateSnapshot: vi.fn().mockResolvedValue(initial),
    checkForIntegratedUpdate: vi.fn().mockResolvedValue(initial),
    startIntegratedUpdate: vi.fn().mockResolvedValue(initial),
    retryIntegratedUpdate: vi.fn().mockResolvedValue(initial),
    setAutomaticUpdates: vi.fn().mockResolvedValue(initial),
    onIntegratedUpdateChanged: vi.fn((listener: Parameters<UpdateBridge['onIntegratedUpdateChanged']>[0]) => { emit = listener; return () => undefined; }),
  };
  return { methods, emit: (next: IntegratedUpdateSnapshot) => act(() => emit(next)) };
}

function appLanguage(resolved: AppLanguageState['resolved'] = 'en'): AppLanguageState {
  return { choice: resolved, resolved, systemLanguage: resolved, regionalLocale: resolved, enabled: true };
}

function renderUpdate(testBridge: UpdateBridge, language: AppLanguageState['resolved'] = 'en') {
  return render(
    <LanguageProvider initial={appLanguage(language)} subscribe={() => () => undefined}>
      <AppDialog open onOpenChange={() => undefined} title="Update" titleHidden><UpdateApp bridge={testBridge} /></AppDialog>
    </LanguageProvider>,
  );
}

function deferred<Value>() {
  let resolve!: (value: Value) => void;
  return { promise: new Promise<Value>((next) => { resolve = next; }), resolve };
}

describe('integrated updater', () => {
  it('requires an explicit opt-in before enabling automatic updates', async () => {
    const testBridge = bridge(snapshot());
    render(<UpdateApp bridge={testBridge.methods} />);

    await userEvent.setup().click(await screen.findByRole('button', { name: 'Enable automatic updates' }));
    expect(testBridge.methods.setAutomaticUpdates).toHaveBeenCalledWith(true);
    expect(testBridge.methods.startIntegratedUpdate).toHaveBeenCalledOnce();
  });

  it('announces real determinate progress and localizes completed components', async () => {
    const testBridge = bridge(snapshot({
      phase: 'downloading-cli', completed: ['app'],
      progress: { kind: 'determinate', transferred: 1024 * 1024, total: 2 * 1024 * 1024, bytesPerSecond: 1024 * 512, etaSeconds: 12, percent: 50 },
    }));
    render(<UpdateApp bridge={testBridge.methods} />);

    expect(await screen.findByRole('progressbar', { name: 'Downloading the CLI update' })).toHaveAttribute('aria-valuenow', '50');
    expect(screen.getByText('1 MB of 2 MB')).toBeVisible();
    expect(screen.getByText('12s remaining')).toBeVisible();
  });

  it('shows a localized retry state when an IPC update action rejects', async () => {
    const testBridge = bridge(snapshot({ phase: 'error', retryable: true }));
    testBridge.methods.retryIntegratedUpdate = vi.fn().mockRejectedValue(new Error('IPC failed'));
    render(<UpdateApp bridge={testBridge.methods} />);

    await userEvent.setup().click(await screen.findByRole('button', { name: 'Try again' }));
    expect(await screen.findByText('The update action did not complete. You can try again.')).toBeVisible();
    expect(screen.getByRole('button', { name: 'Try again' })).toBeEnabled();
  });

  it('keeps a fresher streamed state when initial IPC calls resolve later', async () => {
    const initial = deferred<IntegratedUpdateSnapshot>();
    const checked = deferred<IntegratedUpdateSnapshot>();
    const testBridge = bridge(snapshot());
    testBridge.methods.updateSnapshot = vi.fn().mockReturnValue(initial.promise);
    testBridge.methods.checkForIntegratedUpdate = vi.fn().mockReturnValue(checked.promise);
    render(<UpdateApp bridge={testBridge.methods} />);

    await waitFor(() => expect(testBridge.methods.onIntegratedUpdateChanged).toHaveBeenCalledOnce());
    testBridge.emit(snapshot({ phase: 'error', errorCode: 'streamed-error', retryable: true }));
    await act(async () => {
      initial.resolve(snapshot({ phase: 'current' }));
      checked.resolve(snapshot({ phase: 'current' }));
      await Promise.resolve();
    });
    expect((await screen.findAllByText(/could not finish the update/i))[0]).toBeVisible();
    expect(screen.queryByText('Code: streamed-error')).not.toBeInTheDocument();
  });
  it('explains withheld components while allowing an eligible App update', async () => {
    const testBridge = bridge(snapshot({ phase: 'available', automaticUpdates: true, blockedComponents: { cli: 'update_cli_custom_path_blocked', core: 'update_cli_custom_path_blocked' } }));
    render(<UpdateApp bridge={testBridge.methods} />);
    expect(await screen.findByRole('list', { name: 'Updates requiring attention' })).toBeVisible();
    expect(screen.getAllByText(/This custom CLI installation must be updated manually/)).toHaveLength(1);
    expect(screen.getByRole('list')).toHaveTextContent('CLI, shared core');
    await userEvent.setup().click(screen.getByRole('button', { name: 'Update now' }));
    expect(testBridge.methods.startIntegratedUpdate).toHaveBeenCalledOnce();
  });

  it('does not offer retry when process cleanup could not be confirmed', async () => {
    const testBridge = bridge(snapshot({ phase: 'partial', errorCode: 'update_cli_process_cleanup_failed', retryable: false }));
    render(<UpdateApp bridge={testBridge.methods} />);
    expect(await screen.findByText('Restart the app before attempting another update.')).toBeVisible();
    expect(screen.queryByRole('button', { name: /Try again|Update now/ })).not.toBeInTheDocument();
  });

  it('uses the product logo and explains an unsigned or development build without a technical code', async () => {
    const testBridge = bridge(snapshot({
      phase: 'blocked', errorCode: 'update_trust_unavailable', retryable: true,
      blockedComponents: { cli: 'update_trust_unavailable', core: 'update_trust_unavailable' },
    }));
    renderUpdate(testBridge.methods);

    expect(await screen.findByRole('img', { name: 'Dev Team Agents' })).toBeVisible();
    expect(screen.getByText(/development or unsigned build, so automatic updates are unavailable/i)).toBeVisible();
    expect(screen.queryByText('Code: update_trust_unavailable')).not.toBeInTheDocument();
    expect(screen.getByText('Technical details')).not.toHaveAttribute('open');
    expect(screen.queryByText('We are preparing the latest verified update.')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Try again' })).not.toBeInTheDocument();
  });

  it('explains the CLI trust boundary in Portuguese without offering a retry that cannot succeed', async () => {
    const testBridge = bridge(snapshot({
      phase: 'blocked', errorCode: 'update_cli_trust_unavailable', retryable: true,
      blockedComponents: { cli: 'update_cli_trust_unavailable', core: 'update_cli_trust_unavailable' },
    }));
    renderUpdate(testBridge.methods, 'pt-BR');

    expect((await screen.findAllByText(/esta versão do app não consegue verificar atualizações da CLI/i))[0]).toBeVisible();
    expect(screen.queryByText('Código: update_cli_trust_unavailable')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Tentar novamente' })).not.toBeInTheDocument();
  });

  it.each(['blocked', 'partial', 'error'] as const)('offers the download page in the %s phase', async (phase) => {
    const devteam = fakeBridge();
    installBridge(devteam);
    const testBridge = bridge(snapshot({ phase, errorCode: 'update_check_failed', retryable: true }));
    renderUpdate(testBridge.methods);

    await userEvent.setup().click(await screen.findByRole('button', { name: 'Open the download page' }));
    expect(devteam.openReleasesPage).toHaveBeenCalledOnce();
  });

  it('says so when the download page could not be opened, and clears it on a new attempt', async () => {
    const openReleasesPage = vi.fn(() => Promise.reject(new Error('no browser')));
    installBridge(fakeBridge({ openReleasesPage }));
    const testBridge = bridge(snapshot({ phase: 'error', errorCode: 'update_check_failed', retryable: true }));
    renderUpdate(testBridge.methods);

    const user = userEvent.setup();
    const button = await screen.findByRole('button', { name: 'Open the download page' });
    expect(screen.queryByText(/Could not open the download page/)).not.toBeInTheDocument();
    await user.click(button);
    expect(await screen.findByText(/Could not open the download page/)).toBeVisible();

    openReleasesPage.mockImplementation(() => Promise.resolve() as Promise<never>);
    await user.click(button);
    await waitFor(() => expect(screen.queryByText(/Could not open the download page/)).not.toBeInTheDocument());
  });

  it('offers no download page while everything is current', async () => {
    const testBridge = bridge(snapshot({ phase: 'current' }));
    renderUpdate(testBridge.methods);
    await screen.findByRole('button', { name: 'Check again' });
    expect(screen.queryByRole('button', { name: 'Open the download page' })).not.toBeInTheDocument();
  });

  it('names GitHub’s rate limit when that is what stopped the check', async () => {
    const testBridge = bridge(snapshot({
      phase: 'blocked', errorCode: 'update_app_rate_limited', retryable: true,
      blockedComponents: { cli: 'update_app_rate_limited', core: 'update_app_rate_limited' },
    }));
    renderUpdate(testBridge.methods);
    expect(await screen.findByRole('button', { name: 'Try again' })).toBeEnabled();
    expect(screen.getAllByText(/GitHub's rate limit stopped the update check/)).toHaveLength(1);
    expect(screen.queryByRole('list')).not.toBeInTheDocument();
  });

  it('keeps an eligible App update actionable when CLI and core trust are withheld', async () => {
    const testBridge = bridge(snapshot({
      phase: 'available', automaticUpdates: true, retryable: true,
      blockedComponents: { cli: 'update_cli_trust_unavailable', core: 'update_cli_trust_unavailable' },
    }));
    renderUpdate(testBridge.methods);

    await userEvent.setup().click(await screen.findByRole('button', { name: 'Update now' }));
    expect(testBridge.methods.startIntegratedUpdate).toHaveBeenCalledOnce();
  });

});
