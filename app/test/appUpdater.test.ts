import { describe, expect, it, vi } from 'vitest';

import { AppUpdateService, type AppUpdateRuntime, type ReleaseRecord, type UpdaterPort } from '../src/main/appUpdater.js';

const runtime = (overrides: Partial<AppUpdateRuntime> = {}): AppUpdateRuntime => ({
  isPackaged: true,
  codeSigned: true,
  platform: 'darwin',
  currentVersion: '0.6.0',
  ...overrides,
});

function updater(): UpdaterPort & { readonly emit: (name: string, value: unknown) => void } {
  const listeners = new Map<string, (value: never) => void>();
  const value = {
    autoDownload: true,
    autoInstallOnAppQuit: true,
    setFeedURL: vi.fn(),
    checkForUpdates: vi.fn(() => Promise.resolve()),
    downloadUpdate: vi.fn(() => Promise.resolve()),
    quitAndInstall: vi.fn(),
    on: vi.fn((name: string, listener: (event: never) => void) => {
      listeners.set(name, listener);
      return value;
    }),
    emit: (name: string, event: unknown) => listeners.get(name)?.(event as never),
  };
  return value;
}

const appRelease: ReleaseRecord = { tag_name: 'app-v0.7.0', draft: false, prerelease: false, html_url: 'https://example.test/release', assets: [{ name: 'latest-mac.yml' }] };

describe('AppUpdateService', () => {
  it('uses only the app-tagged release and waits for the explicit download action', async () => {
    const port = updater();
    const service = new AppUpdateService(runtime(), port, () => Promise.resolve([
      { tag_name: 'v2.52.0', draft: false, prerelease: false, html_url: 'https://example.test/framework', assets: [] },
      appRelease,
    ]));

    await service.check();
    expect(port.autoDownload).toBe(false);
    expect(port.autoInstallOnAppQuit).toBe(false);
    expect(port.setFeedURL).toHaveBeenCalledWith({ provider: 'generic', url: 'https://github.com/Dev-Toolbelt/dev-team-agents/releases/download/app-v0.7.0' });
    expect(port.downloadUpdate).not.toHaveBeenCalled();

    port.emit('update-available', { version: '0.7.0' });
    await service.download();
    expect(port.downloadUpdate).toHaveBeenCalledOnce();
  });

  it('chooses the highest valid app semver even when framework and older app releases precede it', async () => {
    const port = updater();
    const service = new AppUpdateService(runtime(), port, () => Promise.resolve([
      { tag_name: 'app-v0.10.0-beta.1', draft: false, prerelease: true, html_url: 'https://example.test/beta', assets: [{ name: 'latest-mac.yml' }] },
      { tag_name: 'v9.99.0', draft: false, prerelease: false, html_url: 'https://example.test/framework', assets: [] },
      { tag_name: 'app-v0.9.9', draft: false, prerelease: false, html_url: 'https://example.test/old', assets: [{ name: 'latest-mac.yml' }] },
      { tag_name: 'app-v0.10.0', draft: false, prerelease: false, html_url: 'https://example.test/current', assets: [{ name: 'latest-mac.yml' }] },
    ]));
    await service.check();
    expect(port.setFeedURL).toHaveBeenCalledWith({ provider: 'generic', url: 'https://github.com/Dev-Toolbelt/dev-team-agents/releases/download/app-v0.10.0' });
  });

  it('keeps a stable build on stable GitHub releases, ignoring beta-tagged prereleases', async () => {
    const port = updater();
    const service = new AppUpdateService(runtime({ currentVersion: '0.7.0' }), port, () => Promise.resolve([
      { tag_name: 'app-v0.8.0-beta.1', draft: false, prerelease: true, html_url: 'https://example.test/beta', assets: [{ name: 'latest-mac.yml' }] },
      { tag_name: 'app-v0.7.1', draft: false, prerelease: false, html_url: 'https://example.test/stable', assets: [{ name: 'latest-mac.yml' }] },
    ]));
    await service.check();
    expect(port.setFeedURL).toHaveBeenCalledWith({ provider: 'generic', url: 'https://github.com/Dev-Toolbelt/dev-team-agents/releases/download/app-v0.7.1' });
  });

  it('allows a prerelease build to promote to the next stable release', async () => {
    const port = updater();
    const service = new AppUpdateService(runtime({ currentVersion: '0.8.0-beta.1' }), port, () => Promise.resolve([
      { tag_name: 'app-v0.8.0', draft: false, prerelease: false, html_url: 'https://example.test/stable', assets: [{ name: 'latest-mac.yml' }] },
    ]));
    await service.check();
    expect(port.setFeedURL).toHaveBeenCalledWith({ provider: 'generic', url: 'https://github.com/Dev-Toolbelt/dev-team-agents/releases/download/app-v0.8.0' });
  });

  it('allows a signed packaged build to install only after the explicit download completed', async () => {
    const port = updater();
    const service = new AppUpdateService(runtime(), port, () => Promise.resolve([appRelease]));
    await service.check();
    port.emit('update-available', { version: '0.7.0' });
    await service.download();
    port.emit('update-downloaded', { version: '0.7.0' });
    expect(service.install()).toEqual({ kind: 'restarting', version: '0.7.0' });
    expect(port.quitAndInstall).toHaveBeenCalledWith(false, true);
  });

  it('retains one-click install intent after download and refuses duplicate handoff', async () => {
    const port = updater();
    const service = new AppUpdateService(runtime(), port, () => Promise.resolve([appRelease]));
    await service.check();
    port.emit('update-available', { version: '0.7.0' });
    await service.download();
    port.emit('update-downloaded', { version: '0.7.0' });

    expect(service.shouldInstallAfterDownload()).toBe(true);
    service.install();
    service.install();
    expect(port.quitAndInstall).toHaveBeenCalledOnce();
  });

  it('returns a retryable error when electron-updater cannot hand off the restart', async () => {
    const port = updater();
    port.quitAndInstall = () => { throw new Error('restart denied'); };
    const service = new AppUpdateService(runtime(), port, () => Promise.resolve([appRelease]));
    await service.check();
    port.emit('update-available', { version: '0.7.0' });
    await service.download();
    port.emit('update-downloaded', { version: '0.7.0' });

    expect(service.install()).toEqual({ kind: 'error', message: 'restart denied' });
  });

  it('allows unsigned packaged builds to discover availability but never download or install', async () => {
    const port = updater();
    const service = new AppUpdateService(runtime({ codeSigned: false }), port, () => Promise.resolve([appRelease]));
    await service.check();
    expect(port.checkForUpdates).toHaveBeenCalledOnce();
    port.emit('update-available', { version: '0.7.0' });
    expect(await service.download()).toMatchObject({ kind: 'unsupported', reason: 'unsigned' });
    expect(port.downloadUpdate).not.toHaveBeenCalled();
  });

  it('never reaches the network from a development build', async () => {
    const port = updater();
    const releases = vi.fn(() => Promise.resolve([appRelease]));
    const service = new AppUpdateService(runtime({ isPackaged: false }), port, releases);
    expect(await service.check()).toMatchObject({ kind: 'unsupported', reason: 'development' });
    expect(releases).not.toHaveBeenCalled();
  });

  it('does not interrupt an active download with a later About open', async () => {
    const port = updater();
    const service = new AppUpdateService(runtime(), port, () => Promise.resolve([appRelease]));
    await service.check();
    port.emit('update-available', { version: '0.7.0' });
    await service.download();
    await service.check();
    expect(port.checkForUpdates).toHaveBeenCalledOnce();
  });
});
