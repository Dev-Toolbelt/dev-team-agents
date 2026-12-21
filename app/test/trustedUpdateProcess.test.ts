import { realpathSync } from 'node:fs';
import { mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { runTrustedUpdateProcess, updateProcessOptions, windowsHelper, windowsSystemRoot } from '../src/main/trustedUpdateProcess.js';
import { installLocalCliArchive } from '../src/main/cliUpdateInstaller.js';

afterEach(() => { vi.unstubAllEnvs(); vi.restoreAllMocks(); });

describe('trusted updater processes', () => {
  it('resolves Windows helpers through the OS namespace despite a poisoned launch environment', () => {
    const nativeRoot = vi.spyOn(realpathSync, 'native').mockReturnValue('D:\\Windows');
    const options = updateProcessOptions('win32', {
      SystemRoot: 'Z:\\Windows', USERPROFILE: 'D:\\Users\\Ada', LOCALAPPDATA: 'D:\\Users\\Ada\\AppData\\Local',
      PATH: 'C:\\untrusted', NODE_OPTIONS: '--require evil', PYTHONPATH: 'evil',
    });
    expect(options.cwd).toBe('D:\\Windows');
    expect(options.env).toMatchObject({ PATH: 'D:\\Windows\\System32', SystemRoot: 'D:\\Windows', USERPROFILE: 'D:\\Users\\Ada', TEMP: 'D:\\Users\\Ada\\AppData\\Local\\Temp' });
    expect(options.env['NODE_OPTIONS']).toBeUndefined();
    expect(options.env['PYTHONPATH']).toBeUndefined();
    expect(nativeRoot).toHaveBeenCalledWith(String.raw`\\?\GLOBALROOT\SystemRoot`);
    expect(windowsHelper('powershell')).toBe('D:\\Windows\\System32\\WindowsPowerShell\\v1.0\\powershell.exe');
    nativeRoot.mockImplementation(() => { throw new Error('unavailable'); });
    expect(() => windowsSystemRoot()).toThrow('update_cli_system_root_unavailable');
  });

  it.each(['darwin', 'linux', 'win32'] as const)('forwards only a non-empty DEVTEAM_HOSTNAME to the updater on %s', (platform) => {
    vi.spyOn(realpathSync, 'native').mockReturnValue('D:\\Windows');
    expect(updateProcessOptions(platform, { DEVTEAM_HOSTNAME: 'studio-pc' }).env['DEVTEAM_HOSTNAME']).toBe('studio-pc');
    expect(updateProcessOptions(platform, { DEVTEAM_HOSTNAME: '' }).env).not.toHaveProperty('DEVTEAM_HOSTNAME');
    expect(updateProcessOptions(platform, {}).env).not.toHaveProperty('DEVTEAM_HOSTNAME');
  });

  it.runIf(process.platform === 'win32')('starts genuine Windows PowerShell with a poisoned SystemRoot', async () => {
    const root = windowsSystemRoot();
    vi.stubEnv('SystemRoot', 'Z:\\Windows');
    vi.stubEnv('SYSTEMROOT', 'Z:\\Windows');
    expect(windowsSystemRoot()).toBe(root);
    await expect(runTrustedUpdateProcess(windowsHelper('powershell'), ['-NoProfile', '-NonInteractive', '-Command', 'exit 0'])).resolves.toBeUndefined();
  });

  it.runIf(process.platform === 'darwin')('installs a temporary payload despite poisoned PATH and shell startup variables', async () => {
    const directory = await mkdtemp(join(tmpdir(), 'updater-trusted-'));
    const archive = join(directory, 'fixture.tar.gz');
    const marker = join(directory, 'installed');
    const poison = join(directory, 'poison');
    try {
      for (const name of ['bash', 'python3', 'tar']) await writeFile(join(directory, name), '#!/bin/sh\nexit 99\n', { mode: 0o755 });
      await writeFile(poison, 'exit 98\n');
      const script = `test -n "$HOME" || exit 97\npython3 -c 'from pathlib import Path; Path(${JSON.stringify(marker)}).write_text("installed")'\n`;
      await runTrustedUpdateProcess('/usr/bin/python3', ['-c', 'import io,sys,tarfile; data=sys.argv[2].encode(); t=tarfile.open(sys.argv[1],"w:gz"); entry=tarfile.TarInfo("scripts/install-cli.sh"); entry.size=len(data); t.addfile(entry,io.BytesIO(data)); t.close()', archive, script]);
      vi.stubEnv('PATH', directory);
      vi.stubEnv('BASH_ENV', poison);
      vi.stubEnv('PYTHONPATH', directory);
      await installLocalCliArchive(archive, '1.2.3', directory);
      expect(await readFile(marker, 'utf8')).toBe('installed');
    } finally { await rm(directory, { recursive: true, force: true }); }
  });

  it.runIf(process.platform !== 'win32')('terminates an unresponsive process group before reporting timeout', async () => {
    const directory = await mkdtemp(join(tmpdir(), 'updater-timeout-'));
    const heartbeat = join(directory, 'heartbeat');
    try {
      const script = 'trap "" TERM; (while :; do echo tick >> "$1"; /bin/sleep 0.05; done) & wait';
      await expect(runTrustedUpdateProcess('/bin/bash', ['-c', script, '--', heartbeat], 250)).rejects.toThrow('update_cli_process_timeout');
      const stopped = await readFile(heartbeat, 'utf8');
      await new Promise<void>((resolve) => setTimeout(resolve, 150));
      expect(await readFile(heartbeat, 'utf8')).toBe(stopped);
    } finally { await rm(directory, { recursive: true, force: true }); }
  });

  it('refuses executable search through PATH', async () => {
    await expect(runTrustedUpdateProcess('powershell.exe', [])).rejects.toThrow('update_cli_helper_path_invalid');
  });
});
