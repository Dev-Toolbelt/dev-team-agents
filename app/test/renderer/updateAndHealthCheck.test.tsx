// @vitest-environment jsdom
/**
 * ADR-0078: the update banner a click on `update.available` leads to, and the project's
 * health check a click on `health_check.never` starts. These pin that nothing installs
 * without the button, that both show their progress, and that a request runs once.
 */
import './setup.js';
import '@testing-library/jest-dom/vitest';

import { act, cleanup, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { UpdateBanner } from '../../src/renderer/UpdateBanner.js';
import { ProjectSettings } from '../../src/renderer/screens/ProjectSettings.js';
import type { IntegratedUpdateSnapshot } from '../../src/shared/update.js';
import type { DoctorReport, OperationResult } from '../../src/shared/api.js';
import { doctorReport, environment, fakeBridge, installBridge, ok, project } from './support.js';

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

/** A promise the test settles by hand, to look at the screen while the call is in flight. */
function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((settle) => {
    resolve = settle;
  });
  return { promise, resolve };
}

describe('UpdateBanner', () => {
  const blockedTrust = (code: 'update_trust_unavailable' | 'update_cli_trust_unavailable' | 'update_app_rate_limited'): IntegratedUpdateSnapshot => ({
    phase: 'blocked', automaticUpdates: false,
    versions: { app: { installed: '0.11.0', target: null }, cli: { installed: '2.55.2', target: null }, core: { installed: '2.55.2', target: null } },
    completed: [], progress: { kind: 'indeterminate' }, errorCode: code, retryable: false,
    blockedComponents: { cli: code, core: code },
  });

  it.each(['update_trust_unavailable', 'update_cli_trust_unavailable', 'update_app_rate_limited'] as const)('does not interrupt the app for automatic %s checks with no eligible update', async (errorCode) => {
    const bridge = fakeBridge({ integratedUpdate: { updateSnapshot: vi.fn(), checkForIntegratedUpdate: vi.fn().mockResolvedValue(blockedTrust(errorCode)), startIntegratedUpdate: vi.fn(), retryIntegratedUpdate: vi.fn(), setAutomaticUpdates: vi.fn(), onIntegratedUpdateChanged: vi.fn(() => () => undefined) } });
    installBridge(bridge);
    render(<UpdateBanner environment={environment()} checkNonce={0} />);

    await waitFor(() => expect(bridge.integratedUpdate.checkForIntegratedUpdate).toHaveBeenCalledOnce());
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(screen.queryByRole('region', { name: 'Update available' })).not.toBeInTheDocument();
  });

  it('opens a quiet trust restriction only when the user explicitly checks', async () => {
    const blocked = blockedTrust('update_trust_unavailable');
    const bridge = fakeBridge();
    bridge.integratedUpdate.updateSnapshot = vi.fn().mockResolvedValue(blocked);
    bridge.integratedUpdate.checkForIntegratedUpdate = vi.fn().mockResolvedValue(blocked);
    installBridge(bridge);
    const view = render(<UpdateBanner environment={environment()} checkNonce={0} />);
    await waitFor(() => expect(bridge.integratedUpdate.updateSnapshot).toHaveBeenCalledOnce());
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    view.rerender(<UpdateBanner environment={environment()} checkNonce={1} />);
    const dialog = await screen.findByRole('dialog');
    expect(await within(dialog).findByText('Automatic updates unavailable')).toBeInTheDocument();
    expect(screen.getAllByRole('dialog')).toHaveLength(1);
    expect(within(dialog).queryByRole('button', { name: 'Try again' })).not.toBeInTheDocument();
  });

  it('shows an active attempt without restarting discovery and stays closed on progress', async () => {
    let emit: (snapshot: IntegratedUpdateSnapshot) => void = () => undefined;
    const active: IntegratedUpdateSnapshot = { ...blockedTrust('update_trust_unavailable'), phase: 'downloading-cli', errorCode: null, blockedComponents: {} };
    const bridge = fakeBridge();
    bridge.integratedUpdate.updateSnapshot = vi.fn().mockResolvedValue(active);
    bridge.integratedUpdate.checkForIntegratedUpdate = vi.fn();
    bridge.integratedUpdate.onIntegratedUpdateChanged = vi.fn((listener: (snapshot: IntegratedUpdateSnapshot) => void) => { emit = listener; return () => undefined; });
    installBridge(bridge);
    render(<UpdateBanner environment={environment()} checkNonce={1} />);
    const dialog = await screen.findByRole('dialog');
    await within(dialog).findByRole('progressbar', { name: 'Downloading the CLI update' });
    expect(bridge.integratedUpdate.checkForIntegratedUpdate).not.toHaveBeenCalled();
    await userEvent.setup().click(within(dialog).getByRole('button', { name: 'Close' }));
    act(() => emit({ ...active, phase: 'installing-cli' }));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(bridge.integratedUpdate.startIntegratedUpdate).not.toHaveBeenCalled();
  });

  it('uses the integrated coordinator and starts only after a click', async () => {
    const available = { phase: 'available', automaticUpdates: true, versions: { app: { installed: '1', target: '2' }, cli: { installed: '1', target: null }, core: { installed: '1', target: null } }, completed: [], progress: { kind: 'indeterminate' as const }, errorCode: null, retryable: false };
    const bridge = fakeBridge({ integratedUpdate: { updateSnapshot: vi.fn(), checkForIntegratedUpdate: vi.fn().mockResolvedValue(available), startIntegratedUpdate: vi.fn().mockResolvedValue(available), retryIntegratedUpdate: vi.fn(), setAutomaticUpdates: vi.fn(), onIntegratedUpdateChanged: vi.fn(() => () => undefined) } });
    installBridge(bridge);
    render(<UpdateBanner environment={environment()} checkNonce={0} />);
    const dialog = await screen.findByRole('dialog');
    expect(within(dialog).getByRole('button', { name: 'Update now' })).toBeEnabled();
    await userEvent.setup().click(within(dialog).getByRole('button', { name: 'Update now' }));
    expect(bridge.integratedUpdate.startIntegratedUpdate).toHaveBeenCalledOnce();
  });
  it.each(['available', 'consent-required'] as const)('focuses a notification result in %s without letting an older check overwrite it', async (phase) => {
    const pending = deferred<IntegratedUpdateSnapshot>();
    let emit: (next: IntegratedUpdateSnapshot) => void = () => undefined;
    const bridge = fakeBridge();
    bridge.integratedUpdate.checkForIntegratedUpdate = vi.fn(() => pending.promise);
    bridge.integratedUpdate.onIntegratedUpdateChanged = vi.fn((listener: (next: IntegratedUpdateSnapshot) => void) => { emit = listener; return () => undefined; });
    installBridge(bridge);
    render(<UpdateBanner environment={environment()} checkNonce={1} />);
    const next: IntegratedUpdateSnapshot = { phase, automaticUpdates: phase === 'available', versions: { app: { installed: '1.0.0', target: '2.0.0' }, cli: { installed: null, target: null }, core: { installed: null, target: null } }, completed: [], progress: { kind: 'indeterminate' }, errorCode: null, retryable: true };
    act(() => emit(next));
    await waitFor(() => expect(screen.getByRole('dialog')).toHaveFocus());
    await act(async () => { pending.resolve({ ...next, phase: 'current' }); await Promise.resolve(); });
    expect(within(screen.getByRole('dialog')).getByRole('button', { name: phase === 'available' ? 'Update now' : 'Enable automatic updates' })).toBeEnabled();
  });

  it('keeps a dismissed update dialog closed for unchanged streamed availability', async () => {
    let emit: (next: IntegratedUpdateSnapshot) => void = () => undefined;
    const available: IntegratedUpdateSnapshot = { phase: 'available', automaticUpdates: true, versions: { app: { installed: '1', target: '2' }, cli: { installed: '1', target: null }, core: { installed: '1', target: null } }, completed: [], progress: { kind: 'indeterminate' }, errorCode: null, retryable: false };
    const bridge = fakeBridge({ integratedUpdate: { updateSnapshot: vi.fn(), checkForIntegratedUpdate: vi.fn().mockResolvedValue(available), startIntegratedUpdate: vi.fn(), retryIntegratedUpdate: vi.fn(), setAutomaticUpdates: vi.fn(), onIntegratedUpdateChanged: vi.fn((listener: (next: IntegratedUpdateSnapshot) => void) => { emit = listener; return () => undefined; }) } });
    installBridge(bridge);
    render(<UpdateBanner environment={environment()} checkNonce={1} />);

    const dialog = await screen.findByRole('dialog');
    await userEvent.setup().click(within(dialog).getByRole('button', { name: 'Close' }));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    act(() => emit(available));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(bridge.integratedUpdate.startIntegratedUpdate).not.toHaveBeenCalled();
  });

  it('keeps a retryable partial update visible instead of suppressing every update problem', async () => {
    const partial: IntegratedUpdateSnapshot = { phase: 'partial', automaticUpdates: true, versions: { app: { installed: '1', target: null }, cli: { installed: '1', target: '2' }, core: { installed: '1', target: '2' } }, completed: ['cli'], progress: { kind: 'indeterminate' }, errorCode: 'update_core_failed', retryable: true };
    const bridge = fakeBridge({ integratedUpdate: { updateSnapshot: vi.fn(), checkForIntegratedUpdate: vi.fn().mockResolvedValue(partial), startIntegratedUpdate: vi.fn(), retryIntegratedUpdate: vi.fn(), setAutomaticUpdates: vi.fn(), onIntegratedUpdateChanged: vi.fn(() => () => undefined) } });
    installBridge(bridge);
    render(<UpdateBanner environment={environment()} checkNonce={0} />);

    const dialog = await screen.findByRole('dialog');
    expect(within(dialog).getByRole('button', { name: 'Try again' })).toBeEnabled();
  });

});

function renderSettings(nonce: number, overrides: Parameters<typeof fakeBridge>[0] = {}) {
  const bridge = fakeBridge(overrides);
  installBridge(bridge);
  const onConsumed = vi.fn();
  const view = render(
    <ProjectSettings
      project={project()}
      name="project-1"
      environment={environment()}
      active
      onBack={vi.fn()}
      onChanged={vi.fn()}
      onUnbound={vi.fn()}
      healthCheckNonce={nonce}
      onHealthCheckConsumed={onConsumed}
    />,
  );
  return { bridge, onConsumed, view };
}

describe('the project health check', () => {
  it('runs from its button, shows a loading state, then the result', async () => {
    const user = userEvent.setup();
    const pending = deferred<OperationResult<DoctorReport>>();
    const { bridge } = renderSettings(0, { projectHealthCheck: vi.fn(() => pending.promise) });

    await user.click(await screen.findByRole('button', { name: 'Health check' }));
    expect(bridge.projectHealthCheck).toHaveBeenCalledWith(project().project_id);
    expect(screen.getByRole('button', { name: /Checking/ })).toBeDisabled();
    expect(screen.getByText('Running the health check…')).toBeInTheDocument();

    pending.resolve(ok(doctorReport({ status: 'ok', findings: [{ level: 'ok', category: 'store', message: 'store is fine' }] })));
    expect(await screen.findByText('Health check passed')).toBeInTheDocument();
  });

  it('lists the findings that need attention', async () => {
    const user = userEvent.setup();
    renderSettings(0, {
      projectHealthCheck: vi.fn(() =>
        Promise.resolve(
          ok(
            doctorReport({
              status: 'warn',
              findings: [
                { level: 'ok', category: 'store', message: 'store is fine' },
                { level: 'warn', category: 'bind', message: 'a link points at an old version', hint: 'Run `devteam sync`.' },
              ],
            }),
            { outcome: 'findings' },
          ),
        ),
      ),
    });
    await user.click(await screen.findByRole('button', { name: 'Health check' }));
    expect(await screen.findByText('The health check found 1 issue')).toBeInTheDocument();
    expect(screen.getByText('a link points at an old version')).toBeInTheDocument();
    expect(screen.queryByText('store is fine')).not.toBeInTheDocument();
  });

  it('a notification request does not run it while doctor is withheld', async () => {
    const bridge = fakeBridge();
    installBridge(bridge);
    const onConsumed = vi.fn();
    render(
      <ProjectSettings
        project={project()}
        name="project-1"
        environment={environment({ withheld: [{ command: 'doctor', reason: 'the schema declaration could not be written' }] })}
        active
        onBack={vi.fn()}
        onChanged={vi.fn()}
        onUnbound={vi.fn()}
        healthCheckNonce={1}
        onHealthCheckConsumed={onConsumed}
      />,
    );
    await waitFor(() => expect(onConsumed).toHaveBeenCalledTimes(1));
    expect(bridge.projectHealthCheck).not.toHaveBeenCalled();
  });

  it('a notification request starts it once and is handed back as consumed', async () => {
    const { bridge, onConsumed, view } = renderSettings(1);
    await waitFor(() => expect(bridge.projectHealthCheck).toHaveBeenCalledTimes(1));
    expect(onConsumed).toHaveBeenCalledTimes(1);

    // The caller drops the request; the same screen does not run it a second time.
    view.rerender(
      <ProjectSettings
        project={project()}
        name="project-1"
        environment={environment()}
        active
        onBack={vi.fn()}
        onChanged={vi.fn()}
        onUnbound={vi.fn()}
        healthCheckNonce={0}
        onHealthCheckConsumed={onConsumed}
      />,
    );
    expect(await screen.findByText('Health check passed')).toBeInTheDocument();
    expect(bridge.projectHealthCheck).toHaveBeenCalledTimes(1);
  });
});
