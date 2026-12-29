/**
 * Which deadline `run()` hands to `invokeDevteam`. `invoke.ts` is replaced by a recorder so
 * the assertion is on the option itself rather than on a wall-clock race.
 */

import { beforeEach, describe, expect, it, vi } from 'vitest';

const invokeDevteam = vi.hoisted(() => vi.fn());

vi.mock('../src/cli/invoke.js', () => ({
  invokeDevteam,
  DEFAULT_TIMEOUT_MS: 20_000,
}));

import {
  GATED_COMMANDS,
  GATED_TIMEOUT_MS,
  STORE_ACCESS_TIMEOUT_MS,
  TOOLS_INSTALL_TIMEOUT_MS,
  installTools,
  bindProject,
  listTools,
  INTEGRATION_NETWORK_TIMEOUT_MS,
  integrationConnect,
  integrationPrepare,
  integrationResources,
  integrationTest,
  run,
  asStoreAccessReport,
  repairStoreAccess,
} from '../src/cli/operations.js';
import { WORKFLOW_EXPORT_TIMEOUT_MS, workflowExport, workflowExportWritten } from '../src/cli/workflowOperations.js';

beforeEach(() => {
  invokeDevteam.mockReset();
  invokeDevteam.mockResolvedValue({
    outcome: 'contract-breach',
    reason: 'no-document',
    detail: 'recorded only',
    exitCode: 0,
    stdout: '',
    stderr: '',
    command: { binary: 'x', args: [], display: 'x' },
    durationMs: 0,
  });
});

const CONTEXT = { binary: '/x/devteam', cwd: '/x' };

/** A spelled-out, allow-list-valid argv for each gated command. */
const GATED_ARGV: Readonly<Record<string, readonly string[]>> = {
  doctor: ['doctor', '--machine'],
  bind: ['bind', '/p'],
  unbind: ['unbind', '--project-id', 'p'],
  sync: ['sync', '--all'],
  pin: ['pin', '--path', '/p', '--release'],
  upgrade: ['upgrade', '/p'],
  migrate: ['migrate', '/p', '--apply', '--untrack'],
  'prefs set': ['prefs', 'set', 'language', 'en', '--scope', 'project', '--path', '/p'],
  'prefs unset': ['prefs', 'unset', 'language', '--scope', 'project', '--path', '/p'],
  'notifications ack': ['notifications', 'ack', '1-2-3'],
  'skills install': ['skills', 'install', '--source', '/s'],
  'skills remove': ['skills', 'remove', 'a', '--root', 'claude'],
  'plugin enable': ['plugin', 'enable', 'demo', '--path', '/p'],
  'plugin disable': ['plugin', 'disable', 'demo', '--path', '/p'],
  'plugin install': ['plugin', 'install', 'demo', '--path', '/p'],
  'plugin config set': ['plugin', 'config', 'set', 'demo', 'key', 'v', '--path', '/p'],
  'plugin config unset': ['plugin', 'config', 'unset', 'demo', 'key', '--path', '/p'],
  'plugin run': ['plugin', 'run', 'demo', 'detect', '--path', '/p'],
  'plugin global install': ['plugin', 'global', 'install', 'demo'],
  'plugin global enable': ['plugin', 'global', 'enable', 'demo'],
  'plugin global disable': ['plugin', 'global', 'disable', 'demo'],
  'plugin global config set': ['plugin', 'global', 'config', 'set', 'demo', 'key', 'v'],
  'plugin global config unset': ['plugin', 'global', 'config', 'unset', 'demo', 'key'],
  'integration connect': ['integration', 'connect', 'github', '--field', 'api_url=https://x', '--path', '/p'],
  'integration disconnect': ['integration', 'disconnect', 'github', '--keep-token'],
  'integration test': ['integration', 'test', 'github', '--path', '/p'],
  'integration config set': ['integration', 'config', 'set', 'github', 'repository', 'a/b', '--path', '/p'],
  'integration config unset': ['integration', 'config', 'unset', 'github', 'repository', '--path', '/p'],
  'integration prepare': ['integration', 'prepare', 'github', 'repository', 'a/b', '--path', '/p'],
  'cred local init': ['cred', 'local', 'init', '--path', '/p'],
  'cred local patch': ['cred', 'local', 'patch', '--path', '/p', '--expect-hash', 'h'],
  'cred local secure': ['cred', 'local', 'secure', '--path', '/p', '--apply'],
  'tools install': ['tools', 'install'],
  'store gc': ['store', 'gc', '--apply'],
  'store access': ['store', 'access', '--repair'],
  update: ['update'],
  start: ['start', '--path', '/p', '--provider', 'claude', '--type', 'new', '--no-tools'],
  'workflow run': ['workflow', 'run', 'static-site', '--path', '/p', '--provider', 'claude', '--repo', 'acme/site'],
  'workflow answer': ['workflow', 'answer', 'approve-layout', '--choice', 'layout-1', '--path', '/p'],
  'workflow clarify': ['workflow', 'clarify', 'logo-kit', '--standalone', '--provider', 'claude'],
  'docker map': ['docker', 'map', '--apply', '--path', '/p', '--file', 'compose.yaml'],
};

describe('run() deadlines', () => {
  it('gives every gated command the long write deadline', async () => {
    for (const command of GATED_COMMANDS) {
      const argv = GATED_ARGV[command.join(' ')];
      if (argv === undefined) throw new Error(`no argv for gated command ${command.join(' ')}`);
      invokeDevteam.mockClear();
      await run(CONTEXT, argv, (body) => body);
      // Mutation: dropping the gated branch leaves `timeoutMs` unset (20 s) for a write.
      expect(invokeDevteam.mock.calls[0]?.[0].timeoutMs, command.join(' ')).toBe(
        command.join(' ') === 'tools install' ? TOOLS_INSTALL_TIMEOUT_MS : command.join(' ') === 'store access' ? STORE_ACCESS_TIMEOUT_MS : GATED_TIMEOUT_MS,
      );
    }
    expect(GATED_TIMEOUT_MS).toBeGreaterThan(20_000);
  });

  it('repairs store access with a fixed argv, and reads an exit 1 with a body as an answer', async () => {
    const body = { ok: false, state: 'not-set-up', changed: false, detail: 'No sandbox\u202e group.', fix: 'Run `codex` once.' };
    invokeDevteam.mockResolvedValue({
      outcome: 'findings',
      exitCode: 1,
      document: { kind: 'payload', ok: false, body },
      stderr: '',
      command: { binary: 'x', args: [], display: 'devteam store access --repair' },
      durationMs: 1,
    });
    const result = await repairStoreAccess(CONTEXT);
    expect(invokeDevteam.mock.calls[0]?.[0]).toMatchObject({ args: ['store', 'access', '--repair'], timeoutMs: STORE_ACCESS_TIMEOUT_MS });
    expect(result).toMatchObject({ ok: true, outcome: 'findings', data: { state: 'not-set-up', detail: 'No sandbox  group.', fix: 'Run `codex` once.' } });

    const listed = {
      state: 'failed',
      changed: false,
      detail: null,
      fix: null,
      problems: [{ path: '/core/a\u202e', reason: 'deny' }, { path: 1, reason: 'deny' }],
      problem_count: 30,
      tool_folders: { problems: [{ path: '/tools', reason: 'hard-link' }], problem_count: 1 },
    };
    expect(asStoreAccessReport(listed)).toMatchObject({
      problems: [{ path: '/core/a', reason: 'deny' }, { path: '/tools', reason: 'hard-link' }],
      problemCount: 31,
    });

    for (const bad of [{ ...body, state: 'mystery' }, { ...body, changed: 'no' }, { ...body, fix: 3 }]) {
      expect(asStoreAccessReport(bad)).toEqual(expect.any(String));
    }
  });

  it('leaves a read-only command on invokeDevteam\'s default', async () => {
    await run(CONTEXT, ['list'], (body) => body);
    expect(invokeDevteam.mock.calls[0]?.[0]).not.toHaveProperty('timeoutMs');
    await run(CONTEXT, ['prefs', 'list', '--path', '/p'], (body) => body);
    expect(invokeDevteam.mock.calls[1]?.[0]).not.toHaveProperty('timeoutMs');
  });

  it('lets the caller\'s own timeoutMs win', async () => {
    await run({ ...CONTEXT, timeoutMs: 1234 }, ['sync', '--all'], (body) => body);
    expect(invokeDevteam.mock.calls[0]?.[0].timeoutMs).toBe(1234);
  });
});

describe('the tools install deadline (ADR-0060)', () => {
  it('gives tools install its own long deadline and bind the ordinary gated one', async () => {
    // Mutation: sharing GATED_TIMEOUT_MS would kill a first-run download mid-install.
    await installTools(CONTEXT);
    await bindProject(CONTEXT, '/p');
    const [install, bind] = invokeDevteam.mock.calls.map((call: { timeoutMs?: number }[]) => call[0]?.timeoutMs);
    expect(install).toBe(TOOLS_INSTALL_TIMEOUT_MS);
    expect(bind).toBe(GATED_TIMEOUT_MS);
    expect(TOOLS_INSTALL_TIMEOUT_MS).toBeGreaterThan(GATED_TIMEOUT_MS);
  });

  it('leaves tools list on the short read default', async () => {
    await listTools(CONTEXT);
    expect(invokeDevteam.mock.calls[0]?.[0]).not.toHaveProperty('timeoutMs');
  });
});

describe('integration network deadlines', () => {
  it('gives connect, prepare and test the gated deadline, never the short read one', async () => {
    // Mutation: restoring the 30 s override would kill a write whose side effects already landed.
    await integrationConnect(CONTEXT, null, 'github', {}, null);
    await integrationPrepare(CONTEXT, '/p', 'github', 'repository', 'a/b');
    await integrationTest(CONTEXT, null, 'github');
    expect(invokeDevteam.mock.calls.map((call: { timeoutMs?: number }[]) => call[0]?.timeoutMs)).toEqual([GATED_TIMEOUT_MS, GATED_TIMEOUT_MS, GATED_TIMEOUT_MS]);
  });

  it('keeps the short deadline for the read-only resources call', async () => {
    await integrationResources(CONTEXT, null, 'github', 'repos');
    expect(invokeDevteam.mock.calls[0]?.[0].timeoutMs).toBe(INTEGRATION_NETWORK_TIMEOUT_MS);
    expect(INTEGRATION_NETWORK_TIMEOUT_MS).toBeLessThan(GATED_TIMEOUT_MS);
  });
});

describe('workflow export deadline', () => {
  it('gives both exports their own long deadline, never the read one', async () => {
    await workflowExport(CONTEXT, { path: '/p', step: 'logo', key: 'kit', to: '/out/kit.zip' });
    await workflowExportWritten(CONTEXT, { path: '/p', workflow: 'logo-kit', to: '/out/all.zip' });
    expect(invokeDevteam.mock.calls.map((call: { timeoutMs?: number }[]) => call[0]?.timeoutMs)).toEqual([WORKFLOW_EXPORT_TIMEOUT_MS, WORKFLOW_EXPORT_TIMEOUT_MS]);
    expect(WORKFLOW_EXPORT_TIMEOUT_MS).toBeGreaterThan(20_000);
  });
});
