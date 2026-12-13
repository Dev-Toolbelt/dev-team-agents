import { describe, expect, it, vi } from 'vitest';
import { IntegratedUpdateCoordinator, type IntegratedUpdatePlan, type IntegratedUpdatePorts } from '../src/main/integratedUpdateCoordinator.js';

const plan = (overrides: Partial<IntegratedUpdatePlan> = {}): IntegratedUpdatePlan => ({
  versions: { app: { installed: '0.11.0', target: null }, cli: { installed: '1.0.0', target: '1.1.0' }, core: { installed: '1.0.0', target: '1.1.0' } },
  cliNeedsUpdate: true, coreNeedsUpdate: true, appNeedsUpdate: false, minAppVersion: null, ...overrides,
});

function create(ports: Partial<IntegratedUpdatePorts> = {}) {
  const all: IntegratedUpdatePorts = {
    automaticUpdates: vi.fn().mockResolvedValue(true),
    discover: vi.fn().mockResolvedValue(plan()),
    prepareApp: vi.fn().mockResolvedValue('0.11.0'), waitForIdle: vi.fn().mockResolvedValue(undefined), acquireMutationLease: vi.fn().mockReturnValue(true), releaseMutationLease: vi.fn(), installCli: vi.fn().mockResolvedValue(undefined), rereadCliVersion: vi.fn().mockResolvedValue('1.1.0'), updateCore: vi.fn().mockResolvedValue({ version: '1.1.0', hasProblems: false }), restartApp: vi.fn().mockResolvedValue(undefined), ...ports,
  };
  return { all, coordinator: new IntegratedUpdateCoordinator(all) };
}

describe('integrated update coordinator', () => {
  it('does not reserve exclusivity while queued work still needs to drain', async () => {
    const waitForIdle = vi.fn().mockResolvedValue(undefined);
    const isIdle = vi.fn().mockReturnValueOnce(false).mockReturnValueOnce(true);
    const { all, coordinator } = create({ waitForIdle, isIdle });
    await coordinator.start();
    expect(waitForIdle).toHaveBeenCalledTimes(2);
    expect(waitForIdle).toHaveBeenCalledBefore(all.acquireMutationLease as ReturnType<typeof vi.fn>);
    expect(all.acquireMutationLease).toHaveBeenCalledOnce();
  });

  it('prevents App preparation when consent is withdrawn during discovery', async () => {
    const automaticUpdates = vi.fn().mockResolvedValueOnce(true).mockResolvedValueOnce(true).mockResolvedValue(false);
    const { all, coordinator } = create({ automaticUpdates, discover: vi.fn().mockResolvedValue(plan({ appNeedsUpdate: true, versions: { app: { installed: '0.11.0', target: '0.12.0' }, cli: { installed: '1.0.0', target: '1.1.0' }, core: { installed: '1.0.0', target: '1.1.0' } } })) });
    expect((await coordinator.automatic()).phase).toBe('consent-required');
    expect(all.prepareApp).not.toHaveBeenCalled();
    expect(all.installCli).not.toHaveBeenCalled();
  });

  it.each(['update_cli_unavailable', 'update_cli_custom_path_blocked', 'update_manifest_unavailable', 'update_cli_asset_unavailable'])('still applies a signed App when CLI/core are blocked by %s', async (reason) => {
    const { all, coordinator } = create({
      discover: vi.fn().mockResolvedValue(plan({ appNeedsUpdate: true, cliNeedsUpdate: false, coreNeedsUpdate: false, blockedReason: reason, blockedComponents: { cli: reason, core: reason }, versions: { app: { installed: '0.11.0', target: '0.12.0' }, cli: { installed: null, target: null }, core: { installed: null, target: null } } })),
      prepareApp: vi.fn().mockResolvedValue('0.12.0'),
    });
    expect(await coordinator.start()).toMatchObject({ phase: 'restarting', blockedComponents: { cli: reason, core: reason } });
    expect(all.waitForIdle).toHaveBeenCalledBefore(all.restartApp as ReturnType<typeof vi.fn>);
    expect(all.installCli).not.toHaveBeenCalled();
    expect(all.updateCore).not.toHaveBeenCalled();
  });

  it('records an activated core even when syncing projects failed', async () => {
    const { coordinator } = create({ discover: vi.fn().mockResolvedValue(plan({ cliNeedsUpdate: false })), updateCore: vi.fn().mockResolvedValue({ version: '1.2.0', hasProblems: true }) });
    expect(await coordinator.start()).toMatchObject({ phase: 'partial', completed: ['core'], versions: { core: { installed: '1.2.0' } }, errorCode: 'update_core_sync_incomplete' });
  });

  it('re-probes a failed installer and reports an observed swap', async () => {
    const { coordinator } = create({ installCli: vi.fn().mockRejectedValue(new Error('update_cli_process_timeout')), rereadCliVersion: vi.fn().mockResolvedValue('1.1.0') });
    expect(await coordinator.start()).toMatchObject({ phase: 'partial', completed: ['cli'], versions: { cli: { installed: '1.1.0' } }, errorCode: 'update_cli_process_timeout' });
  });

  it('reports uncertainty when a failed installer cannot be re-probed', async () => {
    const { coordinator } = create({ installCli: vi.fn().mockRejectedValue(new Error('update_cli_process_timeout')), rereadCliVersion: vi.fn().mockResolvedValue(null) });
    expect(await coordinator.start()).toMatchObject({ phase: 'partial', completed: [], versions: { cli: { installed: null } }, errorCode: 'update_cli_installation_uncertain' });
  });

  it('retains the lease and refuses attempts when process cleanup is unconfirmed', async () => {
    const { all, coordinator } = create({ installCli: vi.fn().mockRejectedValue(new Error('update_cli_process_cleanup_failed')) });
    expect(await coordinator.start()).toMatchObject({ phase: 'partial', retryable: false, errorCode: 'update_cli_process_cleanup_failed' });
    await coordinator.start();
    await coordinator.check();
    expect(all.installCli).toHaveBeenCalledOnce();
    expect(all.releaseMutationLease).not.toHaveBeenCalled();
  });

  it('makes renderer checks read-only', async () => {
    const { all, coordinator } = create();
    expect((await coordinator.check()).phase).toBe('available');
    expect(all.installCli).not.toHaveBeenCalled();
  });
  it('shares duplicate attempts', async () => {
    const { all, coordinator } = create();
    await Promise.all([coordinator.start(), coordinator.start()]);
    expect(all.installCli).toHaveBeenCalledOnce();
  });
  it('reports measured progress and resets for install', () => {
    const { coordinator } = create(); coordinator.reportCliProgress(50, 100, 10);
    expect(coordinator.current().progress).toMatchObject({ kind: 'determinate', percent: 50, etaSeconds: 5 });
    coordinator.reportCliStage('installing'); expect(coordinator.current().progress).toEqual({ kind: 'indeterminate' });
  });
  it('keeps the irreversible CLI boundary truthful', async () => {
    const { coordinator } = create({ rereadCliVersion: vi.fn().mockResolvedValue(null) });
    await expect(coordinator.start()).resolves.toMatchObject({ phase: 'partial', completed: ['cli'], errorCode: 'update_cli_reresolve_failed' });
  });

  it('blocks mutation when a prepared app does not meet the signed target minimum', async () => {
    // Arrange
    const { all, coordinator } = create({ discover: vi.fn().mockResolvedValue(plan({ versions: { app: { installed: '0.10.0', target: '0.12.0' }, cli: { installed: '1.0.0', target: '1.1.0' }, core: { installed: '1.0.0', target: '1.1.0' } }, appNeedsUpdate: true, minAppVersion: '0.12.0' })), prepareApp: vi.fn().mockResolvedValue('0.11.0') });

    // Act
    const result = await coordinator.start();

    // Assert
    expect(result).toMatchObject({ phase: 'blocked', errorCode: 'update_app_minimum_not_met' });
    expect(all.installCli).not.toHaveBeenCalled();
    expect(all.updateCore).not.toHaveBeenCalled();
  });

  it('waits for idle before a core-only mutation and updates the installed core identity', async () => {
    // Arrange
    const { all, coordinator } = create({ discover: vi.fn().mockResolvedValue(plan({ cliNeedsUpdate: false })) });

    // Act
    const result = await coordinator.start();

    // Assert
    expect(all.waitForIdle).toHaveBeenCalledBefore(all.updateCore as ReturnType<typeof vi.fn>);
    expect(all.installCli).not.toHaveBeenCalled();
    expect(result).toMatchObject({ phase: 'current', completed: ['core'], versions: { core: { installed: '1.1.0', target: '1.1.0' } } });
    expect(all.releaseMutationLease).toHaveBeenCalledOnce();
  });

  it('keeps the update lease until a requested restart handoff is rejected', async () => {
    // Arrange
    const { all, coordinator } = create({ discover: vi.fn().mockResolvedValue(plan({ versions: { app: { installed: '0.11.0', target: '0.12.0' }, cli: { installed: '1.1.0', target: '1.1.0' }, core: { installed: '1.1.0', target: '1.1.0' } }, cliNeedsUpdate: false, coreNeedsUpdate: false, appNeedsUpdate: true })), prepareApp: vi.fn().mockResolvedValue('0.12.0') });

    // Act
    await coordinator.start();
    coordinator.releaseAfterRejectedHandoff();

    // Assert
    expect(all.restartApp).toHaveBeenCalledOnce();
    expect(all.releaseMutationLease).toHaveBeenCalledOnce();
    expect(coordinator.current()).toMatchObject({ phase: 'error', errorCode: 'update_app_handoff_rejected', retryable: true });
  });

  it('stops an automatic attempt after idle when consent is withdrawn', async () => {
    // Arrange
    const automaticUpdates = vi.fn().mockResolvedValueOnce(true).mockResolvedValueOnce(true).mockResolvedValueOnce(true).mockResolvedValueOnce(true).mockResolvedValueOnce(false);
    const { all, coordinator } = create({ automaticUpdates, discover: vi.fn().mockResolvedValue(plan()) });

    // Act
    const result = await coordinator.automatic();

    // Assert
    expect(result).toMatchObject({ phase: 'consent-required' });
    expect(all.waitForIdle).toHaveBeenCalledOnce();
    expect(all.installCli).not.toHaveBeenCalled();
    expect(all.updateCore).not.toHaveBeenCalled();
    expect(all.releaseMutationLease).toHaveBeenCalledOnce();
  });

  it('lets an explicit manual update continue after the setting changes', async () => {
    // Arrange
    const automaticUpdates = vi.fn().mockResolvedValueOnce(true).mockResolvedValueOnce(false);
    const { all, coordinator } = create({ automaticUpdates, discover: vi.fn().mockResolvedValue(plan()) });

    // Act
    const result = await coordinator.start();

    // Assert
    expect(result.phase).toBe('current');
    expect(all.installCli).toHaveBeenCalledOnce();
    expect(all.updateCore).toHaveBeenCalledOnce();
  });

  it('normalizes unexpected mutation failures to a stable code', async () => {
    // Arrange
    const { coordinator } = create({ installCli: vi.fn().mockRejectedValue(new Error('/private/tmp/host detail')), rereadCliVersion: vi.fn().mockResolvedValue('1.0.0') });

    // Act
    const result = await coordinator.start();

    // Assert
    expect(result).toMatchObject({ phase: 'error', errorCode: 'update_mutation_failed' });
  });
});
