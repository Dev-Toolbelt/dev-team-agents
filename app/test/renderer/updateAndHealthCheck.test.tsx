// @vitest-environment jsdom
/**
 * ADR-0078: the update banner a click on `update.available` leads to, and the project's
 * health check a click on `health_check.never` starts. These pin that nothing installs
 * without the button, that both show their progress, and that a request runs once.
 */
import './setup.js';
import '@testing-library/jest-dom/vitest';

import { cleanup, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { UpdateBanner } from '../../src/renderer/UpdateBanner.js';
import { ProjectSettings } from '../../src/renderer/screens/ProjectSettings.js';
import type { DoctorReport, OperationResult, UpdateReport } from '../../src/shared/api.js';
import { doctorReport, environment, fail, fakeBridge, installBridge, ok, project } from './support.js';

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
  it('shows nothing while the active core is the newest release', async () => {
    const bridge = fakeBridge();
    installBridge(bridge);
    render(<UpdateBanner environment={environment()} checkNonce={0} />);
    await waitFor(() => expect(bridge.checkForUpdate).toHaveBeenCalled());
    expect(screen.queryByText(/available/)).not.toBeInTheDocument();
  });

  it('offers a newer release, and installs it only when the button is pressed, with a loading state', async () => {
    const user = userEvent.setup();
    const pending = deferred<OperationResult<UpdateReport>>();
    const bridge = fakeBridge({
      checkForUpdate: vi.fn(() => Promise.resolve(ok({ latest_version: '2.51.0', current: '2.50.3', available: true }))),
      applyUpdate: vi.fn(() => pending.promise),
    });
    installBridge(bridge);
    render(<UpdateBanner environment={environment()} checkNonce={0} />);

    expect(await screen.findByText('Version 2.51.0 available')).toBeInTheDocument();
    expect(bridge.applyUpdate).not.toHaveBeenCalled();

    await user.click(screen.getByRole('button', { name: 'Update now' }));
    expect(bridge.applyUpdate).toHaveBeenCalledTimes(1);
    expect(screen.getByRole('button', { name: /Updating/ })).toBeDisabled();

    pending.resolve(ok({ version: '2.51.0', integrityVerified: true, synced: 3, problems: [] }));
    expect(await screen.findByText('Updated to 2.51.0')).toBeInTheDocument();
    expect(screen.getByText('3 projects now run the new version.')).toBeInTheDocument();
  });

  it('keeps the button when the update fails, and says why', async () => {
    const user = userEvent.setup();
    installBridge(
      fakeBridge({
        checkForUpdate: vi.fn(() => Promise.resolve(ok({ latest_version: '2.51.0', current: '2.50.3', available: true }))),
        applyUpdate: vi.fn(() => Promise.resolve(fail('could not reach GitHub'))),
      }),
    );
    render(<UpdateBanner environment={environment()} checkNonce={0} />);
    await user.click(await screen.findByRole('button', { name: 'Update now' }));
    expect(await screen.findByText('could not reach GitHub')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Update now' })).toBeEnabled();
  });

  it('shows why when the update could not even be started, and gives the button back', async () => {
    const user = userEvent.setup();
    installBridge(
      fakeBridge({
        checkForUpdate: vi.fn(() => Promise.resolve(ok({ latest_version: '2.51.0', current: '2.50.3', available: true }))),
        applyUpdate: vi.fn(() => Promise.reject(new Error('IPC is gone'))),
      }),
    );
    render(<UpdateBanner environment={environment()} checkNonce={0} />);
    await user.click(await screen.findByRole('button', { name: 'Update now' }));
    expect(await screen.findByText(/IPC is gone/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Update now' })).toBeEnabled();
  });

  it('says when the download was not checked against a digest, and can be dismissed', async () => {
    const user = userEvent.setup();
    installBridge(
      fakeBridge({
        checkForUpdate: vi.fn(() => Promise.resolve(ok({ latest_version: '2.51.0', current: '2.50.3', available: true }))),
        applyUpdate: vi.fn(() => Promise.resolve(ok({ version: '2.51.0', integrityVerified: false, synced: 0, problems: [] }))),
      }),
    );
    render(<UpdateBanner environment={environment()} checkNonce={0} />);
    await user.click(await screen.findByRole('button', { name: 'Update now' }));
    expect(await screen.findByText(/checksum was not verified/)).toBeInTheDocument();
    expect(screen.getByText(/No project was moved/)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Dismiss' }));
    expect(screen.queryByText('Updated to 2.51.0')).not.toBeInTheDocument();
  });

  it('a notification click moves focus to the banner once it is on screen', async () => {
    installBridge(
      fakeBridge({
        checkForUpdate: vi.fn(() => Promise.resolve(ok({ latest_version: '2.51.0', current: '2.50.3', available: true }))),
      }),
    );
    render(<UpdateBanner environment={environment()} checkNonce={1} />);
    const region = await screen.findByRole('region', { name: 'Update available' });
    await waitFor(() => expect(document.activeElement).toBe(region));
  });

  it('checks again when a notification click bumps the nonce', async () => {
    const bridge = fakeBridge();
    installBridge(bridge);
    const { rerender } = render(<UpdateBanner environment={environment()} checkNonce={0} />);
    await waitFor(() => expect(bridge.checkForUpdate).toHaveBeenCalledTimes(1));
    rerender(<UpdateBanner environment={environment()} checkNonce={1} />);
    await waitFor(() => expect(bridge.checkForUpdate).toHaveBeenCalledTimes(2));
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
