import { createHash } from 'node:crypto';
import { mkdtemp, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { spawn } from 'node:child_process';
import { describe, expect, it, vi } from 'vitest';

import { CliUpdateInstaller, runWindowsNsisInstaller, validateLocalCliArchive } from '../src/main/cliUpdateInstaller.js';
import type { SignedCliManifest } from '../src/main/integratedUpdateSecurity.js';
import { runTrustedUpdateProcess } from '../src/main/trustedUpdateProcess.js';
import type * as TrustedUpdateProcess from '../src/main/trustedUpdateProcess.js';

vi.mock('../src/main/trustedUpdateProcess.js', async (importOriginal) => {
  const actual = await importOriginal<typeof TrustedUpdateProcess>();
  return { ...actual, runTrustedUpdateProcess: vi.fn(actual.runTrustedUpdateProcess) };
});

const bytes = Buffer.from('verified payload');
const manifest: SignedCliManifest = { schema: 1, tag: 'v1.2.3', version: '1.2.3', minAppVersion: '0.11.0', assets: { 'darwin-arm64': { name: 'devteam-cli-1.2.3-darwin-arm64.tar.gz', url: 'https://github.com/Dev-Toolbelt/dev-team-agents/releases/download/v1.2.3/devteam-cli-1.2.3-darwin-arm64.tar.gz', size: bytes.length, sha256: createHash('sha256').update(bytes).digest('hex') } } };
const response = (body: Buffer, status = 200, headers: Record<string, string> = {}) => new Response(new Uint8Array(body), { status, headers });

function subject(overrides: Partial<ConstructorParameters<typeof CliUpdateInstaller>[0]> = {}) {
  const local = vi.fn().mockResolvedValue(undefined);
  return { local, updater: new CliUpdateInstaller({ tempDir: tmpdir(), platform: 'darwin', arch: 'arm64', publicKeyPem: undefined, fetch: vi.fn().mockResolvedValue(response(bytes, 200, { 'content-length': String(bytes.length) })), channel: vi.fn().mockResolvedValue('local'), runBrew: vi.fn(), installLocalArchive: local, verifyWindowsSigner: vi.fn(), runWindowsNsis: vi.fn(), ...overrides }) };
}

describe('verified CLI installer', () => {
  it('installs only a digest-matching local managed asset', async () => { const { updater, local } = subject(); await updater.install(manifest); expect(local).toHaveBeenCalledWith(expect.stringContaining('.tar.gz'), '1.2.3'); });
  it('never replaces a custom path', async () => { const { updater, local } = subject({ channel: vi.fn().mockResolvedValue('custom') }); await expect(updater.install(manifest)).rejects.toThrow('update_cli_custom_path_blocked'); expect(local).not.toHaveBeenCalled(); });
  it('rejects untrusted redirect targets', async () => { const { updater } = subject({ fetch: vi.fn().mockResolvedValue(response(Buffer.alloc(0), 302, { location: 'https://evil.example/file' })) }); await expect(updater.install(manifest)).rejects.toThrow('update_cli_url_invalid'); });
  it('requires Authenticode verification before NSIS', async () => { const win: SignedCliManifest = { ...manifest, assets: { ...manifest.assets } }; const asset = win.assets['darwin-arm64']; (win.assets as Record<string, unknown>)['win32-x64'] = { ...asset, name: 'devteam-setup-1.2.3-x64.exe' }; const run = vi.fn(); const { updater } = subject({ platform: 'win32', arch: 'x64', verifyWindowsSigner: vi.fn().mockResolvedValue(false), runWindowsNsis: run }); await expect(updater.install(win)).rejects.toThrow('update_cli_authenticode_invalid'); expect(run).not.toHaveBeenCalled(); });
  it('runs the Windows installer silently and CLI-only', async () => { vi.mocked(runTrustedUpdateProcess).mockResolvedValueOnce(undefined); await runWindowsNsisInstaller('devteam-setup.exe'); expect(runTrustedUpdateProcess).toHaveBeenLastCalledWith('devteam-setup.exe', ['/S', '/CLIONLY']); });
  it('keeps the staged asset until the local installer settles', async () => { let inspected = false; const { updater } = subject({ installLocalArchive: async (path) => { inspected = await import('node:fs/promises').then(({ access }) => access(path).then(() => true)); } }); await updater.install(manifest); expect(inspected).toBe(true); });
  it('reports download before platform installation', async () => { const stages: string[] = []; const { updater } = subject({ stage: (stage) => stages.push(stage) }); await updater.install(manifest); expect(stages).toEqual(['downloading', 'installing']); });
  it.runIf(process.platform === 'darwin')('accepts the macOS CI archive shape but rejects traversal and symlinks', async () => {
    const dir = await mkdtemp(join(tmpdir(), 'devteam-cli-test-'));
    const archive = join(dir, 'payload.tar.gz');
    const make = (kind: string) => new Promise<void>((resolve, reject) => { const script = "import sys,tarfile,io; p,k=sys.argv[1:]; t=tarfile.open(p,'w:gz'); d=tarfile.TarInfo('scripts'); d.type=tarfile.DIRTYPE; t.addfile(d); x=tarfile.TarInfo('scripts/install-cli.sh'); x.size=1; t.addfile(x,io.BytesIO(b'x')); z=tarfile.TarInfo('../escape' if k=='traversal' else 'link'); z.type=tarfile.SYMTYPE if k=='symlink' else tarfile.REGTYPE; z.linkname='scripts/install-cli.sh'; z.size=0; t.addfile(z); t.close()"; const child = spawn('python3', ['-c', script, archive, kind]); child.once('error', reject); child.once('close', (code) => code === 0 ? resolve() : reject(new Error(String(code)))); });
    await make('regular'); await expect(validateLocalCliArchive(archive)).resolves.toBeUndefined();
    await rm(archive); await make('traversal'); await expect(validateLocalCliArchive(archive)).rejects.toThrow('update_cli_archive_unsafe');
    await rm(archive); await make('symlink'); await expect(validateLocalCliArchive(archive)).rejects.toThrow('update_cli_archive_unsafe');
    await rm(dir, { recursive: true, force: true });
  });
});
