import { spawn, type ChildProcess } from 'node:child_process';
import { realpathSync } from 'node:fs';
import { homedir, tmpdir } from 'node:os';
import { isAbsolute, win32 } from 'node:path';

const PROCESS_TIMEOUT_MS = 15 * 60_000;
const KILL_GRACE_MS = 1_000;

/** GLOBALROOT resolves through the kernel object namespace, independent of launch environment. */
export function windowsSystemRoot(): string {
  try {
    const native = realpathSync.native("\\\\?\\GLOBALROOT\\SystemRoot");
    const root = native.startsWith("\\\\?\\") ? native.slice(4) : native;
    if (!win32.isAbsolute(root)) throw new Error('invalid OS directory');
    return root;
  } catch {
    throw new Error('update_cli_system_root_unavailable');
  }
}

export function windowsHelper(name: 'powershell' | 'taskkill'): string {
  const root = windowsSystemRoot();
  return name === 'powershell'
    ? win32.join(root, 'System32', 'WindowsPowerShell', 'v1.0', 'powershell.exe')
    : win32.join(root, 'System32', 'taskkill.exe');
}

/** Retain only installer essentials; shell startup, Python, Node and loader overrides never cross. */
export function updateProcessOptions(platform: NodeJS.Platform = process.platform, environment: NodeJS.ProcessEnv = process.env): { cwd: string; env: NodeJS.ProcessEnv } {
  // The CLI derives this machine's identity from the host name, so the updater must see the same override as the app.
  const hostname = environment['DEVTEAM_HOSTNAME'];
  const identity: NodeJS.ProcessEnv = hostname ? { DEVTEAM_HOSTNAME: hostname } : {};
  if (platform === 'win32') {
    const root = windowsSystemRoot();
    const profile = environment['USERPROFILE'] ?? homedir();
    const local = environment['LOCALAPPDATA'] ?? win32.join(profile, 'AppData', 'Local');
    const temp = environment['TEMP'] ?? win32.join(local, 'Temp');
    if (![profile, local, temp].every((path) => win32.isAbsolute(path))) throw new Error('update_cli_environment_invalid');
    return { cwd: root, env: {
      SystemRoot: root, WINDIR: root, PATH: win32.join(root, 'System32'),
      USERPROFILE: profile, LOCALAPPDATA: local, APPDATA: win32.join(profile, 'AppData', 'Roaming'),
      TEMP: temp, TMP: temp, ...identity,
    } };
  }
  return { cwd: '/', env: { PATH: '/usr/bin:/bin:/usr/sbin:/sbin', LANG: 'C', HOME: environment['HOME'] ?? homedir(), TMPDIR: environment['TMPDIR'] ?? tmpdir(), ...identity } };
}

function signalGroup(pid: number, signal: NodeJS.Signals): boolean {
  try { process.kill(-pid, signal); return true; }
  catch (error) {
    if ((error as NodeJS.ErrnoException).code === 'ESRCH') return false;
    throw error;
  }
}

async function terminateTree(child: ChildProcess): Promise<void> {
  if (child.pid === undefined) return;
  if (process.platform !== 'win32') {
    if (!signalGroup(child.pid, 'SIGTERM')) return;
    await new Promise<void>((resolve) => setTimeout(resolve, KILL_GRACE_MS));
    signalGroup(child.pid, 'SIGKILL');
    return;
  }
  const pid = child.pid;
  await new Promise<void>((resolve, reject) => {
    const killer = spawn(windowsHelper('taskkill'), ['/pid', String(pid), '/t', '/f'], {
      ...updateProcessOptions(), shell: false, stdio: 'ignore', windowsHide: true,
    });
    const timer = setTimeout(() => {
      killer.kill();
      reject(new Error('update_cli_process_cleanup_failed'));
    }, 5_000);
    killer.once('error', () => { clearTimeout(timer); reject(new Error('update_cli_process_cleanup_failed')); });
    killer.once('close', (code) => {
      clearTimeout(timer);
      if (code === 0) resolve();
      else reject(new Error('update_cli_process_cleanup_failed'));
    });
  });
}

export function runTrustedUpdateProcess(command: string, args: readonly string[], timeoutMs = PROCESS_TIMEOUT_MS, extraEnv: Readonly<Record<string, string>> = {}): Promise<void> {
  if (!isAbsolute(command)) return Promise.reject(new Error('update_cli_helper_path_invalid'));
  const options = updateProcessOptions();
  return new Promise((resolve, reject) => {
    const child = spawn(command, [...args], {
      ...options, env: { ...options.env, ...extraEnv }, shell: false, stdio: 'ignore',
      windowsHide: true, detached: process.platform !== 'win32',
    });
    let timedOut = false;
    const timer = setTimeout(() => {
      timedOut = true;
      void terminateTree(child).then(
        () => reject(new Error('update_cli_process_timeout')),
        () => reject(new Error('update_cli_process_cleanup_failed')),
      );
    }, timeoutMs);
    child.once('error', (error) => { if (!timedOut) { clearTimeout(timer); reject(error); } });
    child.once('close', (code) => {
      if (timedOut) return; // Terminate descendants before releasing the coordinator's lease.
      clearTimeout(timer);
      if (code === 0) resolve();
      else reject(new Error(`update_cli_process_${code ?? 'signal'}`));
    });
  });
}
