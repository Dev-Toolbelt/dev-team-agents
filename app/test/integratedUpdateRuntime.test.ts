import { describe, expect, it, vi } from 'vitest';

import { customPathPlan, createIntegratedUpdateRuntime, managedChannel, preflightRestriction } from '../src/main/integratedUpdateRuntime.js';
import type { IntegratedUpdatePlan, IntegratedUpdatePorts } from '../src/main/integratedUpdateCoordinator.js';
import type { AboutUpdateState } from '../src/shared/about.js';

describe('preflightRestriction', () => {
  const rateLimited: AboutUpdateState = { kind: 'error', message: 'limited', releaseUrl: 'https://example.test', code: 'rate-limit' };
  const otherError: AboutUpdateState = { kind: 'error', message: 'offline', releaseUrl: 'https://example.test' };
  const current: AboutUpdateState = { kind: 'current', version: '0.11.0' };
  const signed = { codeSigned: true, packaged: true, hasCliTrustKey: true };

  it.each([
    ['unsigned + rate limit', rateLimited, { ...signed, codeSigned: false, hasCliTrustKey: false }, 'update_app_rate_limited'],
    ['unpackaged + rate limit', rateLimited, { ...signed, packaged: false }, 'update_app_rate_limited'],
    ['no CLI key + rate limit', rateLimited, { ...signed, hasCliTrustKey: false }, 'update_app_rate_limited'],
    ['signed + rate limit', rateLimited, signed, 'update_app_rate_limited'],
    ['unsigned + other error', otherError, { ...signed, codeSigned: false }, 'update_trust_unavailable'],
    ['unsigned + current', current, { ...signed, codeSigned: false }, 'update_trust_unavailable'],
    ['unpackaged + current', current, { ...signed, packaged: false }, 'update_trust_unavailable'],
    ['no CLI key + current', current, { ...signed, hasCliTrustKey: false }, 'update_cli_trust_unavailable'],
    ['signed + other error', otherError, signed, null],
    ['signed + current', current, signed, null],
  ])('%s -> %s', (_name, appState, build, expected) => {
    expect(preflightRestriction(appState, build)).toBe(expected);
  });
});

const plan = (overrides: Partial<IntegratedUpdatePlan> = {}): IntegratedUpdatePlan => ({
  versions: { app: { installed: '0.11.0', target: null }, cli: { installed: '1.0.0', target: '1.1.0' }, core: { installed: '1.0.0', target: '1.1.0' } },
  cliNeedsUpdate: true,
  coreNeedsUpdate: true,
  appNeedsUpdate: false,
  minAppVersion: null,
  ...overrides,
});

function runtime(overrides: Partial<Omit<IntegratedUpdatePorts, 'acquireMutationLease' | 'releaseMutationLease'>> = {}) {
  const ports: Omit<IntegratedUpdatePorts, 'acquireMutationLease' | 'releaseMutationLease'> = {
    automaticUpdates: vi.fn().mockResolvedValue(true),
    discover: vi.fn().mockResolvedValue(plan()),
    prepareApp: vi.fn().mockResolvedValue('0.11.0'),
    waitForIdle: vi.fn().mockResolvedValue(undefined),
    installCli: vi.fn().mockResolvedValue(undefined),
    rereadCliVersion: vi.fn().mockResolvedValue('1.1.0'),
    updateCore: vi.fn().mockResolvedValue({ version: '1.1.0', hasProblems: false }),
    restartApp: vi.fn().mockResolvedValue(undefined),
    ...overrides,
  };
  return { ports, value: createIntegratedUpdateRuntime(ports) };
}

describe('integrated update runtime composition', () => {
  it('holds the production mutation lease through CLI and core work, then releases it', async () => {
    // Arrange
    const installCli = vi.fn(() => { expect(runtimeValue.mutationBlocked()).toBe(true); return Promise.resolve(); });
    const updateCore = vi.fn(() => { expect(runtimeValue.mutationBlocked()).toBe(true); return Promise.resolve({ version: '1.1.0', hasProblems: false }); });
    const { value: runtimeValue } = runtime({ installCli, updateCore });

    // Act
    const result = await runtimeValue.coordinator.start();

    // Assert
    expect(result.phase).toBe('current');
    expect(installCli).toHaveBeenCalledOnce();
    expect(updateCore).toHaveBeenCalledOnce();
    expect(runtimeValue.mutationBlocked()).toBe(false);
  });

  it('releases the production lease after a failed mutation so later writes can proceed', async () => {
    // Arrange
    const { value } = runtime({ installCli: vi.fn().mockRejectedValue(new Error('update_cli_download_failed')), rereadCliVersion: vi.fn().mockResolvedValue('1.0.0') });

    // Act
    const result = await value.coordinator.start();

    // Assert
    expect(result).toMatchObject({ phase: 'error', errorCode: 'update_cli_download_failed' });
    expect(value.mutationBlocked()).toBe(false);
  });

  it('keeps the lease after restart until the safe-shutdown handoff rejects', async () => {
    // Arrange
    const { value } = runtime({ discover: vi.fn().mockResolvedValue(plan({
      versions: { app: { installed: '0.11.0', target: '0.12.0' }, cli: { installed: '1.1.0', target: '1.1.0' }, core: { installed: '1.1.0', target: '1.1.0' } },
      cliNeedsUpdate: false, coreNeedsUpdate: false, appNeedsUpdate: true,
    })), prepareApp: vi.fn().mockResolvedValue('0.12.0') });

    // Act
    await value.coordinator.start();
    const held = value.mutationBlocked();
    value.coordinator.releaseAfterRejectedHandoff();

    // Assert
    expect(held).toBe(true);
    expect(value.mutationBlocked()).toBe(false);
    expect(value.coordinator.current()).toMatchObject({ phase: 'error', errorCode: 'update_app_handoff_rejected', retryable: true });
  });

  it('releases the lease when automatic consent is withdrawn after waiting without cancelling work', async () => {
    // Arrange
    const automaticUpdates = vi.fn().mockResolvedValueOnce(true).mockResolvedValueOnce(true).mockResolvedValueOnce(true).mockResolvedValueOnce(true).mockResolvedValueOnce(false);
    const waitForIdle = vi.fn().mockResolvedValue(undefined);
    const { ports, value } = runtime({ automaticUpdates, waitForIdle });

    // Act
    const result = await value.coordinator.automatic();

    // Assert
    expect(result.phase).toBe('consent-required');
    expect(waitForIdle).toHaveBeenCalledOnce();
    expect(ports.installCli).not.toHaveBeenCalled();
    expect(ports.updateCore).not.toHaveBeenCalled();
    expect(value.mutationBlocked()).toBe(false);
  });

  it('maps only managed platform channels to replacement paths', () => {
    // Arrange / Act / Assert
    expect(managedChannel('darwin', 'homebrew')).toBe('homebrew');
    expect(managedChannel('darwin', 'installer')).toBe('local');
    expect(managedChannel('darwin', 'winget')).toBe('custom');
    expect(managedChannel('win32', 'winget')).toBe('local');
    expect(managedChannel('win32', 'installer')).toBe('local');
    expect(managedChannel('win32', 'configured')).toBe('custom');
    expect(managedChannel('linux', 'path')).toBe('custom');
  });

  it('blocks a configured or PATH CLI before app preparation can begin', async () => {
    // Arrange
    const { ports, value } = runtime({ discover: vi.fn().mockResolvedValue(customPathPlan(plan(), 'configured')) });

    // Act
    const result = await value.coordinator.start();

    // Assert
    expect(result).toMatchObject({ phase: 'blocked', errorCode: 'update_cli_custom_path_blocked' });
    expect(ports.prepareApp).not.toHaveBeenCalled();
    expect(ports.installCli).not.toHaveBeenCalled();
  });
});
