import { createHash } from 'node:crypto';
import { createWriteStream } from 'node:fs';
import { access, mkdtemp, rm } from 'node:fs/promises';
import { pipeline } from 'node:stream/promises';
import { join, resolve } from 'node:path';

import { runTrustedUpdateProcess as run, windowsHelper } from './trustedUpdateProcess.js';

import type { CliReleaseAsset, SignedCliManifest } from './integratedUpdateSecurity.js';
import { trustedReleaseUrl, verifyAndParseCliManifest } from './integratedUpdateSecurity.js';

const MAX_MANIFEST_BYTES = 1024 * 1024;
const RELEASE_BASE = 'https://github.com/Dev-Toolbelt/dev-team-agents/releases/download/';
const TRUSTED_BASH = '/bin/bash';
const TRUSTED_TAR = '/usr/bin/tar';
const TRUSTED_PYTHON = '/usr/bin/python3';

export type ManagedCliChannel = 'homebrew' | 'local' | 'custom';
export interface CliUpdateInstallerDeps {
  readonly tempDir: string;
  readonly platform: NodeJS.Platform;
  readonly arch: string;
  readonly publicKeyPem: string | undefined;
  readonly fetch: typeof fetch;
  readonly channel: () => Promise<ManagedCliChannel>;
  readonly runBrew: () => Promise<void>;
  readonly installLocalArchive: (archive: string, version: string) => Promise<void>;
  readonly verifyWindowsSigner: (installer: string) => Promise<boolean>;
  readonly runWindowsNsis: (installer: string) => Promise<void>;
  readonly stage?: (stage: 'downloading' | 'installing') => void;
  readonly progress?: (bytes: number, total: number, bytesPerSecond: number) => void;
}

export class CliUpdateInstaller {
  public constructor(private readonly deps: CliUpdateInstallerDeps) {}

  public async fetchManifest(url: string, signatureUrl: string): Promise<SignedCliManifest> {
    const [raw, signature] = await Promise.all([this.downloadBytes(url, MAX_MANIFEST_BYTES), this.downloadBytes(signatureUrl, MAX_MANIFEST_BYTES)]);
    return verifyAndParseCliManifest(raw, signature, this.deps.publicKeyPem);
  }

  public async install(manifest: SignedCliManifest): Promise<void> {
    const channel = await this.deps.channel();
    if (channel === 'custom') throw new Error('update_cli_custom_path_blocked');
    if (channel === 'homebrew') return this.deps.runBrew();
    const asset = this.asset(manifest);
    const dir = await mkdtemp(join(this.deps.tempDir, 'devteam-cli-update-'));
    try {
      const path = join(dir, asset.name);
      this.deps.stage?.('downloading');
      await this.downloadAsset(asset, path);
      this.deps.stage?.('installing');
      if (this.deps.platform === 'win32') {
        if (!await this.deps.verifyWindowsSigner(path)) throw new Error('update_cli_authenticode_invalid');
        await this.deps.runWindowsNsis(path);
        return;
      }
      if (this.deps.platform !== 'darwin') throw new Error('update_cli_platform_unsupported');
      await this.deps.installLocalArchive(path, manifest.version);
      return;
    } finally { await rm(dir, { recursive: true, force: true }); }
  }

  private asset(manifest: SignedCliManifest): CliReleaseAsset {
    const platform = `${this.deps.platform}-${this.deps.arch}`;
    const asset = manifest.assets[platform];
    if (asset === undefined) throw new Error('update_cli_asset_unavailable');
    return asset;
  }

  private async response(url: string, maximum: number): Promise<Response> {
    let next = url;
    for (let hops = 0; hops < 6; hops += 1) {
      if (!trustedReleaseUrl(next) || !next.startsWith(RELEASE_BASE) && !/^https:\/\/(objects|release-assets)\.githubusercontent\.com\//.test(next)) throw new Error('update_cli_url_invalid');
      const response = await this.deps.fetch(next, { redirect: 'manual', signal: AbortSignal.timeout(5 * 60_000), headers: { Accept: 'application/octet-stream' } });
      const location = response.headers.get('location');
      if (response.status >= 300 && response.status < 400 && location !== null) { next = new URL(location, next).toString(); continue; }
      if (!response.ok) throw new Error(`update_cli_download_http_${response.status}`);
      const declared = Number(response.headers.get('content-length') ?? 0);
      if (!Number.isSafeInteger(declared) || declared < 0 || declared > maximum) throw new Error('update_cli_download_size_invalid');
      return response;
    }
    throw new Error('update_cli_redirect_limit');
  }

  private async downloadBytes(url: string, maximum: number): Promise<Buffer> {
    const response = await this.response(url, maximum); const declared = Number(response.headers.get('content-length') ?? 0);
    const chunks: Uint8Array[] = []; let total = 0;
    for await (const chunk of responseChunks(response)) { total += chunk.length; if (total > maximum) throw new Error('update_cli_download_size_invalid'); chunks.push(chunk); }
    if (declared > 0 && total !== declared) throw new Error('update_cli_download_size_invalid');
    return Buffer.concat(chunks);
  }

  private async downloadAsset(asset: CliReleaseAsset, path: string): Promise<void> {
    const response = await this.response(asset.url, asset.size); const declared = Number(response.headers.get('content-length') ?? 0);
    if (declared !== asset.size) throw new Error('update_cli_download_size_invalid');
    const output = createWriteStream(path, { flags: 'wx', mode: 0o700 }); const hash = createHash('sha256'); let total = 0; const started = Date.now();
    const progress = this.deps.progress;
    await pipeline(responseChunks(response), async function* (source: AsyncIterable<unknown>) {
      for await (const value of source) {
        if (!(value instanceof Uint8Array)) throw new Error('update_cli_download_invalid');
        total += value.length;
        if (total > asset.size) throw new Error('update_cli_download_size_invalid');
        hash.update(value);
        progress?.(total, asset.size, Math.floor(total / Math.max(0.001, (Date.now() - started) / 1000)));
        yield value;
      }
    }, output);
    if (total !== asset.size || hash.digest('hex') !== asset.sha256) throw new Error('update_cli_digest_invalid');
  }
}

/** Concrete Homebrew invocation: fixed executable and fixed formula, never a manifest value. */
export async function upgradeHomebrewCli(): Promise<void> {
  for (const brew of ['/opt/homebrew/bin/brew', '/usr/local/bin/brew']) {
    try { await access(brew); await run(brew, ['upgrade', 'dev-toolbelt/devteam/devteam']); return; } catch (error) { if (!(error instanceof Error) || !error.message.startsWith('ENOENT')) throw error; }
  }
  throw new Error('update_cli_homebrew_missing');
}

/**
 * Concrete NSIS invocation: silent mode only after `verifyWindowsAuthenticode` succeeds.
 * `/CLIONLY` leaves the framework, sync and tools to the update coordinator (ADR-0101).
 */
export function runWindowsNsisInstaller(installer: string): Promise<void> { return run(installer, ['/S', '/CLIONLY']); }

/** PowerShell exposes Windows' trusted publisher decision; callers also pin the accepted signer subject. */
export async function verifyWindowsAuthenticode(installer: string, acceptedSubject: string): Promise<boolean> {
  const script = "$s=Get-AuthenticodeSignature -LiteralPath $env:DEVTEAM_INSTALLER; if($s.Status -eq 'Valid' -and $s.SignerCertificate.Subject -ceq $env:DEVTEAM_SIGNER_SUBJECT){exit 0};exit 1";
  try { await run(windowsHelper('powershell'), ['-NoProfile', '-NonInteractive', '-EncodedCommand', Buffer.from(script, 'utf16le').toString('base64')], undefined, { DEVTEAM_INSTALLER: installer, DEVTEAM_SIGNER_SUBJECT: acceptedSubject }); return true; } catch { return false; }
}

/** Reject unsafe tar entries before extraction and invoke the existing user-owned atomic installer. */
export async function installLocalCliArchive(archive: string, version: string, tempRoot: string): Promise<void> {
  const stage = await mkdtemp(join(tempRoot, 'devteam-cli-extract-'));
  try {
    await validateLocalCliArchive(archive);
    await run(TRUSTED_TAR, ['-xzf', archive, '-C', stage, '--no-same-owner']);
    const source = resolve(stage);
    await run(TRUSTED_BASH, [join(source, 'scripts', 'install-cli.sh'), '--from', source, '--version', `v${version}`, '--cli-only']);
  } finally { await rm(stage, { recursive: true, force: true }); }
}

const TAR_VALIDATOR = "import sys,tarfile; t=tarfile.open(sys.argv[1]); m=t.getmembers(); safe=lambda n: not n.startswith('/') and '..' not in n.replace('\\\\','/').split('/'); ok=len(m)<=10000 and sum(x.size for x in m)<=1073741824 and any(x.name=='scripts/install-cli.sh' and x.isfile() for x in m) and all((x.isfile() or x.isdir()) and safe(x.name) for x in m); sys.exit(0 if ok else 1)";
export function validateLocalCliArchive(path: string): Promise<void> { return run(TRUSTED_PYTHON, ['-c', TAR_VALIDATOR, path]).catch(() => { throw new Error('update_cli_archive_unsafe'); }); }

/** Use the common reader API: Electron's DOM and Node stream declarations differ. */
async function* responseChunks(response: Response): AsyncGenerator<Uint8Array> {
  if (response.body === null) throw new Error('update_cli_download_empty');
  const reader = response.body.getReader();
  try {
    for (;;) {
      const result = await reader.read();
      if (result.done) return;
      yield result.value;
    }
  } finally {
    await reader.cancel().catch(() => undefined);
    reader.releaseLock();
  }
}
