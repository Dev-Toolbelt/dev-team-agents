import type { ProgressInfo, UpdateInfo } from 'electron-updater';

import { RELEASES_PAGE_URL as RELEASE_PAGE, type AboutUpdateState } from '../shared/about.js';
import { currentMainTranslator } from './mainTranslator.js';

const OWNER = 'Dev-Toolbelt';
const REPOSITORY = 'dev-team-agents';
const RELEASES_API = `https://api.github.com/repos/${OWNER}/${REPOSITORY}/releases`;
const RELEASE_TIMEOUT_MS = 10_000;
const MAX_RELEASE_PAGES = 5;

export interface AppUpdateRuntime {
  readonly isPackaged: boolean;
  readonly codeSigned: boolean;
  readonly platform: NodeJS.Platform;
  readonly currentVersion: string;
}

export interface ReleaseRecord {
  readonly tag_name: string;
  readonly draft: boolean;
  readonly prerelease: boolean;
  readonly html_url: string;
  readonly assets: readonly { readonly name: string }[];
}

export interface UpdaterPort {
  autoDownload: boolean;
  autoInstallOnAppQuit: boolean;
  setFeedURL(this: void, options: { provider: 'generic'; url: string }): void;
  checkForUpdates(this: void): Promise<unknown>;
  downloadUpdate(this: void): Promise<unknown>;
  quitAndInstall(this: void, isSilent?: boolean, isForceRunAfter?: boolean): void;
  on(this: void, event: 'update-available' | 'update-not-available' | 'update-downloaded', listener: (info: UpdateInfo) => void): this;
  on(this: void, event: 'download-progress', listener: (info: ProgressInfo) => void): this;
  on(this: void, event: 'error', listener: (error: Error) => void): this;
}

export type ReleaseReader = () => Promise<readonly ReleaseRecord[]>;

export class GitHubRateLimitError extends Error {}

function isRateLimited(response: Response): boolean {
  return (response.status === 403 || response.status === 429) && response.headers.get('x-ratelimit-remaining') === '0';
}

function updaterUrl(tag: string): string {
  return `https://github.com/${OWNER}/${REPOSITORY}/releases/download/${encodeURIComponent(tag)}`;
}

export async function readAppReleases(): Promise<readonly ReleaseRecord[]> {
  const all: ReleaseRecord[] = [];
  for (let page = 1; page <= MAX_RELEASE_PAGES; page += 1) {
    const response = await fetch(`${RELEASES_API}?per_page=100&page=${page}`, {
      headers: { Accept: 'application/vnd.github+json' },
      signal: AbortSignal.timeout(RELEASE_TIMEOUT_MS),
    });
    if (isRateLimited(response)) throw new GitHubRateLimitError(currentMainTranslator()('dialog.update.rateLimited'));
    if (!response.ok) throw new Error(currentMainTranslator()('dialog.update.releasesFailed', { status: response.status }));
    const value: unknown = await response.json();
    if (!Array.isArray(value)) throw new Error(currentMainTranslator()('dialog.update.invalidResponse'));
    const records = value.filter(asRelease);
    all.push(...records);
    if (value.length < 100) return all;
  }
  throw new Error(currentMainTranslator()('dialog.update.tooManyPages'));
}

function appRelease(releases: readonly ReleaseRecord[], runtime: AppUpdateRuntime): ReleaseRecord | null {
  const current = appVersion(`app-v${runtime.currentVersion}`);
  // Unsigned builds are published as GitHub pre-releases, so a stable-only filter would hide them.
  const prereleaseTrack = !runtime.codeSigned || (current !== null && current[3] !== null);
  const candidates = releases
    .filter((release) => {
      const version = appVersion(release.tag_name);
      if (release.draft || version === null) return false;
      if (prereleaseTrack) return true;
      // ADR-0028 flags app releases as pre-releases; metadata is attached only for a verified signature.
      return version[3] === null && (!release.prerelease || hasMetadata(release, runtime.platform));
    })
    .sort((left, right) => compareVersions(appVersion(right.tag_name)!, appVersion(left.tag_name)!));
  return candidates[0] ?? null;
}

function asRelease(entry: unknown): entry is ReleaseRecord {
  if (typeof entry !== 'object' || entry === null) return false;
  const record = entry as Record<string, unknown>;
  return typeof record.tag_name === 'string' && typeof record.draft === 'boolean' && typeof record.prerelease === 'boolean' && typeof record.html_url === 'string' && Array.isArray(record.assets) && record.assets.every((asset) => typeof asset === 'object' && asset !== null && typeof (asset as Record<string, unknown>).name === 'string');
}

type AppVersion = readonly [number, number, number, string | null];
function appVersion(tag: string): AppVersion | null {
  const match = /^app-v(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z.-]+))?$/.exec(tag);
  if (match === null) return null;
  return [Number(match[1]), Number(match[2]), Number(match[3]), match[4] ?? null];
}
function compareVersions(left: AppVersion, right: AppVersion): number {
  for (const index of [0, 1, 2] as const) if (left[index] !== right[index]) return left[index] - right[index];
  if (left[3] === null) return right[3] === null ? 0 : 1;
  if (right[3] === null) return -1;
  const a = left[3].split('.');
  const b = right[3].split('.');
  for (let index = 0; index < Math.max(a.length, b.length); index += 1) {
    const aPart = a[index];
    const bPart = b[index];
    if (aPart === undefined) return -1;
    if (bPart === undefined) return 1;
    const an = /^\d+$/.test(aPart);
    const bn = /^\d+$/.test(bPart);
    if (an && bn) { const difference = Number(aPart) - Number(bPart); if (difference !== 0) return difference; }
    else if (an) return -1;
    else if (bn) return 1;
    else if (aPart !== bPart) return aPart < bPart ? -1 : 1;
  }
  return 0;
}

export class AppUpdateService {
  private state: AboutUpdateState;
  private readonly listeners = new Set<(state: AboutUpdateState) => void>();
  private checking: Promise<AboutUpdateState> | null = null;
  private selectedRelease: ReleaseRecord | null = null;
  private requestedDownload = false;

  public constructor(
    private readonly runtime: AppUpdateRuntime,
    private readonly updater: UpdaterPort,
    private readonly releases: ReleaseReader = readAppReleases,
  ) {
    this.state = this.canCheck() ? { kind: 'current', version: runtime.currentVersion } : this.unsupported();
    this.updater.autoDownload = false;
    this.updater.autoInstallOnAppQuit = false;
    this.updater
      .on('update-available', (info) => this.set(this.canInstall() ? { kind: 'available', version: info.version } : { kind: 'unsupported', reason: 'unsigned', releaseUrl: this.releaseLink() }))
      .on('update-not-available', () => this.current())
      .on('download-progress', (info) => this.set({ kind: 'downloading', version: this.version(), percent: Number.isFinite(info.percent) ? Math.round(info.percent) : null }))
      .on('update-downloaded', (info) => this.set({ kind: 'ready', version: info.version }))
      .on('error', (error) => this.set(this.failure(error)));
  }

  public snapshot(): AboutUpdateState { return this.state; }
  public subscribe(listener: (state: AboutUpdateState) => void): () => void { this.listeners.add(listener); return () => this.listeners.delete(listener); }

  public async check(): Promise<AboutUpdateState> {
    if (!this.canCheck()) return this.set(this.unsupported());
    if (this.state.kind === 'downloading' || this.state.kind === 'ready' || this.state.kind === 'restarting') return this.state;
    if (this.checking !== null) return this.checking;
    this.checking = this.checkFresh();
    try { return await this.checking; } finally { this.checking = null; }
  }

  public async download(): Promise<AboutUpdateState> {
    if (!this.canInstall()) return this.set(this.unsupported());
    if (this.state.kind !== 'available') return this.state;
    this.requestedDownload = true;
    this.set({ kind: 'downloading', version: this.state.version, percent: null });
    try { await this.updater.downloadUpdate(); return this.state; } catch (error) { return this.set(this.failure(error)); }
  }

  public install(): AboutUpdateState {
    if (!this.canInstall()) return this.set(this.unsupported());
    if (this.state.kind !== 'ready' || !this.requestedDownload) return this.state;
    this.set({ kind: 'restarting', version: this.state.version });
    try {
      this.updater.quitAndInstall(false, true);
      return this.state;
    } catch (error) {
      return this.set(this.failure(error));
    }
  }

  /** The main process owns the eventual quit; this preserves one-click intent across About window lifecycles. */
  public shouldInstallAfterDownload(): boolean { return this.requestedDownload && this.state.kind === 'ready'; }

  public releaseLink(): string { return this.selectedRelease?.html_url ?? RELEASE_PAGE; }

  private async checkFresh(): Promise<AboutUpdateState> {
    this.set({ kind: 'checking' });
    try {
      const release = appRelease(await this.releases(), this.runtime);
      if (release === null) {
        this.selectedRelease = null;
        return this.set({ kind: 'unsupported', reason: 'release', releaseUrl: RELEASE_PAGE });
      }
      const installed = appVersion(`app-v${this.runtime.currentVersion}`);
      const candidate = appVersion(release.tag_name);
      if (installed !== null && candidate !== null && compareVersions(candidate, installed) <= 0) {
        return this.current();
      }
      this.selectedRelease = release;
      // An unsigned build never installs through electron-updater, so missing metadata does not hide the newer version.
      if (!hasMetadata(release, this.runtime.platform)) return this.set({ kind: 'unsupported', reason: this.runtime.codeSigned ? 'release' : 'unsigned', releaseUrl: release.html_url });
      this.updater.setFeedURL({ provider: 'generic', url: updaterUrl(release.tag_name) });
      await this.updater.checkForUpdates();
      return this.state;
    } catch (error) { return this.set(this.failure(error)); }
  }

  private current(): AboutUpdateState {
    this.selectedRelease = null;
    return this.set({ kind: 'current', version: this.runtime.currentVersion });
  }

  private failure(error: unknown): Extract<AboutUpdateState, { kind: 'error' }> {
    return { kind: 'error', message: message(error), releaseUrl: this.releaseLink(), ...(error instanceof GitHubRateLimitError ? { code: 'rate-limit' as const } : {}) };
  }

  private canCheck(): boolean { return this.runtime.isPackaged && (this.runtime.platform === 'darwin' || this.runtime.platform === 'win32'); }
  private canInstall(): boolean { return this.canCheck() && this.runtime.codeSigned; }
  private unsupported(): Extract<AboutUpdateState, { kind: 'unsupported' }> {
    if (!this.runtime.isPackaged) return { kind: 'unsupported', reason: 'development', releaseUrl: null };
    if (!this.runtime.codeSigned) return { kind: 'unsupported', reason: 'unsigned', releaseUrl: RELEASE_PAGE };
    return { kind: 'unsupported', reason: 'platform', releaseUrl: RELEASE_PAGE };
  }
  private version(): string { return this.state.kind === 'downloading' ? this.state.version : this.selectedRelease?.tag_name.replace(/^app-v/, '') ?? this.runtime.currentVersion; }
  private set(state: AboutUpdateState): AboutUpdateState { this.state = state; for (const listener of this.listeners) listener(state); return state; }
}

function message(error: unknown): string { return error instanceof Error && error.message !== '' ? error.message : currentMainTranslator()('dialog.update.notCompleted'); }

function hasMetadata(release: ReleaseRecord, platform: NodeJS.Platform): boolean {
  const metadata = platform === 'darwin' ? 'latest-mac.yml' : platform === 'win32' ? 'latest.yml' : null;
  return metadata !== null && release.assets.some((asset) => asset.name === metadata);
}
