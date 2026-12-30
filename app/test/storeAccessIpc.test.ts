/**
 * The `storeAccessRepair` channel: a fixed argv, one run at a time, and how each answer of the CLI comes back.
 * `electron` is mocked as in `ipc.test.ts`; the CLI is `fixtures/fake-devteam-write.mjs`.
 */

import { mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { CHANNELS } from '../src/shared/api.js';
import { readLauncherManifest, resolveFixtureBinary } from './fixtures/launcher-manifest.js';

const FAKE = fileURLToPath(new URL('./fixtures/fake-devteam-write.mjs', import.meta.url));
const { binary, available } = resolveFixtureBinary(FAKE, readLauncherManifest()?.fakeDevteamWrite);
const RENDERER = { indexUrl: 'file:///app/dist/renderer/index.html', devServerOrigin: null } as const;
const TRUSTED = { senderFrame: { url: RENDERER.indexUrl, parent: null } };

type Handler = (...args: unknown[]) => Promise<unknown>;

let dir: string;
beforeEach(async () => {
  dir = await mkdtemp(join(tmpdir(), 'devteam-app-access-'));
});
afterEach(async () => {
  vi.doUnmock('electron');
  await rm(dir, { recursive: true, force: true });
});

async function repairHandler(fixture: Record<string, unknown> = {}): Promise<Handler> {
  vi.resetModules();
  const handlers = new Map<string, Handler>();
  vi.doMock('electron', () => ({
    ipcMain: { handle: (channel: string, listener: Handler) => void handlers.set(channel, listener) },
    dialog: {},
  }));
  const { registerIpc } = await import('../src/main/ipc.js');
  await writeFile(join(dir, 'settings.json'), JSON.stringify({ cliPath: binary }), 'utf8');
  await writeFile(join(dir, 'store-access-fixture.json'), JSON.stringify(fixture), 'utf8');
  registerIpc({ userDataDir: dir, appVersion: '0.0.0-test', electronVersion: '39.8.10', packaged: false, trustedRenderer: RENDERER });
  return handlers.get(CHANNELS.storeAccessRepair)!;
}

const calls = async (): Promise<string[][]> =>
  (await readFile(join(dir, 'store-access.log'), 'utf8')).trim().split('\n').map((line) => JSON.parse(line) as string[]);

const report = (state: string, extra: Record<string, unknown> = {}) => ({
  ok: false, state, core: null, group: null, changed: false, problems: [], problem_count: 0, detail: null, fix: null, tool_folders: { state: 'skipped', paths: [], changed: false, problems: [], problem_count: 0 }, ...extra,
});

/** Runs everywhere: the CLI lookup and the operation are stood in for, so no binary is spawned. */
describe('storeAccessRepair, one run at a time', () => {
  afterEach(() => {
    vi.doUnmock('../src/cli/resolve.js');
    vi.doUnmock('../src/cli/operations.js');
  });

  it('shares the run in flight between callers, and starts another only after it ended', async () => {
    let finish!: (value: unknown) => void;
    const repairStoreAccess = vi.fn<(context: unknown) => Promise<unknown>>(() => new Promise((resolve) => { finish = resolve; }));
    vi.doMock('../src/cli/resolve.js', () => ({ resolveDevteam: () => Promise.resolve({ found: true, cli: { path: '/x/devteam' }, rejected: [] }) }));
    vi.doMock('../src/cli/operations.js', async (original) => ({ ...(await original<object>()), repairStoreAccess }));
    const repair = await repairHandler();

    const first = repair(TRUSTED, 'ignored');
    const second = repair(TRUSTED);
    await vi.waitFor(() => expect(repairStoreAccess).toHaveBeenCalledTimes(1));
    // The context main built is the only thing the operation is handed.
    expect(repairStoreAccess.mock.calls[0]).toHaveLength(1);
    finish({ ok: true });
    await expect(first).resolves.toEqual({ ok: true });
    await expect(second).resolves.toEqual({ ok: true });
    expect(repairStoreAccess).toHaveBeenCalledTimes(1);

    const third = repair(TRUSTED);
    await vi.waitFor(() => expect(repairStoreAccess).toHaveBeenCalledTimes(2));
    finish({ ok: true });
    await third;
  });

  it('refuses a sender that is not the app renderer', async () => {
    const repair = await repairHandler();
    expect(() => repair({ senderFrame: { url: 'https://example.test/', parent: null } })).toThrow(/refused/);
  });
});

describe.skipIf(process.platform === 'win32' && !available)('storeAccessRepair against a fake CLI', () => {
  it('runs exactly `store access --repair`, whatever the renderer sends', async () => {
    const repair = await repairHandler();
    const result = await repair(TRUSTED, '--mode', { path: '/etc' });
    expect(result).toMatchObject({ ok: true, data: { state: 'repaired', changed: true } });
    expect(await calls()).toEqual([['store', 'access', '--repair']]);
  });

  it('spawns once for concurrent calls, then again for a later one', async () => {
    const repair = await repairHandler({ delayMs: 300 });
    const [first, second] = await Promise.all([repair(TRUSTED), repair(TRUSTED)]);
    expect(second).toBe(first);
    expect(await calls()).toHaveLength(1);
    await repair(TRUSTED);
    expect(await calls()).toHaveLength(2);
  });

  it('reads an exit 1 with a well-formed body as an answer carrying detail and fix', async () => {
    const repair = await repairHandler({ exit: 1, body: report('not-set-up', { detail: 'No sandbox group.', fix: 'Run `codex` once.' }) });
    expect(await repair(TRUSTED)).toMatchObject({ ok: true, outcome: 'findings', data: { state: 'not-set-up', detail: 'No sandbox group.', fix: 'Run `codex` once.' } });
  });

  it('reports a body it cannot read', async () => {
    const repair = await repairHandler({ body: report('mystery') });
    expect(await repair(TRUSTED)).toMatchObject({ ok: false, kind: 'contract-breach' });
  });

  it('reports an older CLI through the usual failure', async () => {
    const repair = await repairHandler({ oldCli: true });
    expect(await repair(TRUSTED)).toMatchObject({ ok: false, kind: 'usage', message: expect.stringContaining('invalid choice') });
  });
});
