import { describe, expect, it, onTestFinished, vi } from 'vitest';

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

  it('lets a stable unsigned build see the version published as a GitHub pre-release', async () => {
    const port = updater();
    const published: ReleaseRecord = { tag_name: 'app-v0.8.0', draft: false, prerelease: true, html_url: 'https://example.test/unsigned', assets: [] };
    const service = new AppUpdateService(runtime({ codeSigned: false, platform: 'win32', currentVersion: '0.7.0' }), port, () => Promise.resolve([
      published,
      { tag_name: 'app-v0.9.0', draft: true, prerelease: true, html_url: 'https://example.test/draft', assets: [] },
      { tag_name: 'app-v0.7.0', draft: false, prerelease: false, html_url: 'https://example.test/stable', assets: [] },
    ]));
    expect(await service.check()).toEqual({ kind: 'unsupported', reason: 'unsigned', releaseUrl: published.html_url });
    expect(service.releaseLink()).toBe(published.html_url);
    expect(port.setFeedURL).not.toHaveBeenCalled();
    expect(port.checkForUpdates).not.toHaveBeenCalled();
  });

  describe('a stable signed build and versions published as GitHub pre-releases', () => {
    const feed = (version: string) => ({ provider: 'generic', url: `https://github.com/Dev-Toolbelt/dev-team-agents/releases/download/app-v${version}` });
    const flagged = (version: string, assets: readonly string[] = ['latest-mac.yml']): ReleaseRecord => ({
      tag_name: `app-v${version}`,
      draft: false,
      prerelease: true,
      html_url: `https://example.test/${version}`,
      assets: assets.map((name) => ({ name })),
    });
    const published = [flagged('0.14.0'), flagged('0.13.1'), flagged('0.13.0')];

    it('offers one that carries this platform\'s updater metadata', async () => {
      const port = updater();
      const service = new AppUpdateService(runtime({ currentVersion: '0.13.1' }), port, () => Promise.resolve(published));
      await service.check();
      expect(port.setFeedURL).toHaveBeenCalledWith(feed('0.14.0'));
      port.emit('update-available', { version: '0.14.0' });
      expect(service.snapshot()).toEqual({ kind: 'available', version: '0.14.0' });
    });

    it('offers Windows one that carries latest.yml', async () => {
      const port = updater();
      const service = new AppUpdateService(runtime({ platform: 'win32', currentVersion: '0.13.1' }), port, () => Promise.resolve([flagged('0.14.0', ['latest.yml']), flagged('0.13.1', ['latest.yml'])]));
      await service.check();
      expect(port.setFeedURL).toHaveBeenCalledWith(feed('0.14.0'));
      port.emit('update-available', { version: '0.14.0' });
      expect(service.snapshot()).toEqual({ kind: 'available', version: '0.14.0' });
    });

    it.each([[[]], [['latest.yml']]])('does not offer one whose assets are %j on macOS', async (assets) => {
      const port = updater();
      const service = new AppUpdateService(runtime({ currentVersion: '0.13.1' }), port, () => Promise.resolve([flagged('0.14.0', assets), flagged('0.13.1')]));
      expect(await service.check()).toEqual({ kind: 'current', version: '0.13.1' });
      expect(port.setFeedURL).not.toHaveBeenCalled();
    });

    it('selects an unflagged one without metadata and reports it as unsupported', async () => {
      const release = { ...flagged('0.14.0', []), prerelease: false };
      const service = new AppUpdateService(runtime({ currentVersion: '0.13.1' }), updater(), () => Promise.resolve([release, flagged('0.13.1')]));
      expect(await service.check()).toEqual({ kind: 'unsupported', reason: 'release', releaseUrl: release.html_url });
    });

    it('reports an up-to-date Mac as current', async () => {
      const service = new AppUpdateService(runtime({ currentVersion: '0.14.0' }), updater(), () => Promise.resolve(published));
      expect(await service.check()).toEqual({ kind: 'current', version: '0.14.0' });
    });

    it.each(['0.13.1', '0.14.0'])('offers nothing to Windows %s from releases with macOS metadata only, without claiming it is current', async (currentVersion) => {
      const port = updater();
      const service = new AppUpdateService(runtime({ platform: 'win32', currentVersion }), port, () => Promise.resolve(published));
      expect(await service.check()).toEqual({ kind: 'unsupported', reason: 'release', releaseUrl: 'https://github.com/Dev-Toolbelt/dev-team-agents/releases' });
      expect(port.setFeedURL).not.toHaveBeenCalled();
      expect(port.checkForUpdates).not.toHaveBeenCalled();
    });

    it('ignores a suffixed tag even when it carries metadata and no GitHub flag', async () => {
      const port = updater();
      const service = new AppUpdateService(runtime({ currentVersion: '0.14.0' }), port, () => Promise.resolve([
        flagged('0.15.0-beta.1'),
        { ...flagged('0.15.0-beta.2'), prerelease: false },
        ...published,
      ]));
      expect(await service.check()).toEqual({ kind: 'current', version: '0.14.0' });
      expect(port.setFeedURL).not.toHaveBeenCalled();
    });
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

    expect(service.install()).toEqual({ kind: 'error', message: 'restart denied', releaseUrl: appRelease.html_url });
  });

  describe('the download link after a current check', () => {
    const page = 'https://github.com/Dev-Toolbelt/dev-team-agents/releases';

    it.each(['0.7.0', '0.8.0'])('is the general page when %s is installed and 0.7.0 is the newest published', async (currentVersion) => {
      const service = new AppUpdateService(runtime({ currentVersion }), updater(), () => Promise.resolve([appRelease]));
      expect(await service.check()).toEqual({ kind: 'current', version: currentVersion });
      expect(service.releaseLink()).toBe(page);
    });

    it('drops the page of a newer version seen by an earlier check', async () => {
      let published = [appRelease];
      const service = new AppUpdateService(runtime(), updater(), () => Promise.resolve(published));
      await service.check();
      expect(service.releaseLink()).toBe(appRelease.html_url);
      published = [{ ...appRelease, tag_name: 'app-v0.6.0', html_url: 'https://example.test/installed' }];
      await service.check();
      expect(service.releaseLink()).toBe(page);
    });

    it('drops the selected page when the list no longer has an app version', async () => {
      let published = [appRelease];
      const service = new AppUpdateService(runtime(), updater(), () => Promise.resolve(published));
      await service.check();
      published = [];
      await service.check();
      expect(service.releaseLink()).toBe(page);
    });

    it('is the general page when electron-updater reports nothing newer', async () => {
      const port = updater();
      const service = new AppUpdateService(runtime(), port, () => Promise.resolve([appRelease]));
      await service.check();
      port.emit('update-not-available', { version: '0.6.0' });
      expect(service.snapshot()).toEqual({ kind: 'current', version: '0.6.0' });
      expect(service.releaseLink()).toBe(page);
    });
  });

  describe('every error carries the download page', () => {
    const page = 'https://github.com/Dev-Toolbelt/dev-team-agents/releases';

    it('uses the general page when the version list could not be read', async () => {
      const service = new AppUpdateService(runtime(), updater(), () => Promise.reject(new Error('offline')));
      expect(await service.check()).toEqual({ kind: 'error', message: 'offline', releaseUrl: page });
    });

    it('uses the selected version page when the electron-updater check fails', async () => {
      const port = updater();
      port.checkForUpdates = () => Promise.reject(new Error('bad metadata'));
      const service = new AppUpdateService(runtime(), port, () => Promise.resolve([appRelease]));
      expect(await service.check()).toEqual({ kind: 'error', message: 'bad metadata', releaseUrl: appRelease.html_url });
    });

    it('keeps the link on a failed download', async () => {
      const port = updater();
      port.downloadUpdate = () => Promise.reject(new Error('disk full'));
      const service = new AppUpdateService(runtime(), port, () => Promise.resolve([appRelease]));
      await service.check();
      port.emit('update-available', { version: '0.7.0' });
      expect(await service.download()).toEqual({ kind: 'error', message: 'disk full', releaseUrl: appRelease.html_url });
    });

    it('keeps the link on an error event', async () => {
      const port = updater();
      const service = new AppUpdateService(runtime(), port, () => Promise.resolve([appRelease]));
      await service.check();
      port.emit('error', new Error('socket closed'));
      expect(service.snapshot()).toEqual({ kind: 'error', message: 'socket closed', releaseUrl: appRelease.html_url });
    });
  });

  describe('GitHub rate limit', () => {
    const answer = (status: number, headers: Record<string, string>) => {
      vi.stubGlobal('fetch', vi.fn(() => Promise.resolve(new Response('{}', { status, headers }))));
      onTestFinished(() => { vi.unstubAllGlobals(); });
    };

    it.each([403, 429])('is named on a %i with no requests remaining', async (status) => {
      answer(status, { 'x-ratelimit-remaining': '0' });
      const service = new AppUpdateService(runtime(), updater());
      expect(await service.check()).toMatchObject({ kind: 'error', code: 'rate-limit', message: expect.stringContaining("GitHub's rate limit") });
    });

    it.each([
      [403, { 'x-ratelimit-remaining': '12' }],
      [403, {}],
      [429, {}],
      [500, { 'x-ratelimit-remaining': '0' }],
    ] as [number, Record<string, string>][])('is not claimed for a %i with %o', async (status, headers) => {
      answer(status, headers);
      const state = await new AppUpdateService(runtime(), updater()).check();
      expect(state).toMatchObject({ kind: 'error', message: expect.stringContaining(String(status)) });
      expect(state).not.toHaveProperty('code');
    });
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
