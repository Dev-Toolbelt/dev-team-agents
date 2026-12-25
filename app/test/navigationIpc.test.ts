/** The workspace tabs channels: what is written is the normalized state, beside everything else. */
import { mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

import { afterEach, beforeEach, describe, expect, it } from 'vitest';

import { registerNavigationIpc } from '../src/main/navigationIpc.js';
import { SETTINGS_FILE_NAME } from '../src/main/settings.js';
import { CHANNELS } from '../src/shared/api.js';
import { DEFAULT_NAVIGATION_STATE } from '../src/shared/navigationState.js';

const TARGET = { indexUrl: 'file:///app/dist/renderer/index.html', devServerOrigin: null } as const;
const TRUSTED = { senderFrame: { url: TARGET.indexUrl, parent: null } };

let dir: string;
let handlers: Map<string, (...args: unknown[]) => unknown>;

beforeEach(async () => {
  dir = await mkdtemp(join(tmpdir(), 'devteam-app-navigation-'));
  handlers = new Map();
  registerNavigationIpc({
    ipcMain: { handle: (channel, listener) => void handlers.set(channel, listener as (...args: unknown[]) => unknown) },
    rendererTarget: TARGET,
    userDataDir: dir,
  });
});
afterEach(async () => {
  await rm(dir, { recursive: true, force: true });
});

const invoke = (channel: string, ...args: unknown[]): unknown => handlers.get(channel)!(TRUSTED, ...args);
const file = (): string => join(dir, SETTINGS_FILE_NAME);

const TAB = { id: 't1', projectId: 'gone-project', section: 'git', boardView: 'canvas' } as const;

describe('navigation channels', () => {
  it('answers the default state when nothing is stored', async () => {
    expect(await invoke(CHANNELS.navigationState)).toEqual(DEFAULT_NAVIGATION_STATE);
  });

  it('writes only the model fields, keeps the other settings and keeps a tab of an unlisted project', async () => {
    await writeFile(file(), JSON.stringify({ cliPath: '/opt/devteam', projectNames: { p1: 'Shop' }, fromANewerBuild: 1 }), 'utf8');
    const expected = { tabs: [TAB], activeTabId: 't1', sidebarCollapsed: true };

    const answer = await invoke(CHANNELS.saveNavigationState, { ...expected, tabs: [{ ...TAB, secret: 'x' }], extra: true });

    expect(answer).toEqual({ ok: true, state: expected });
    expect(JSON.parse(await readFile(file(), 'utf8'))).toEqual({
      cliPath: '/opt/devteam',
      projectNames: { p1: 'Shop' },
      fromANewerBuild: 1,
      navigation: expected,
    });
    expect(await invoke(CHANNELS.navigationState)).toEqual(expected);
  });

  it('keeps the outline panel across a write and a read', async () => {
    const expected = { ...DEFAULT_NAVIGATION_STATE, outline: { collapsed: true, width: 432 } };

    expect(await invoke(CHANNELS.saveNavigationState, expected)).toEqual({ ok: true, state: expected });
    expect(await invoke(CHANNELS.navigationState)).toEqual(expected);
  });

  it('refuses to write over a damaged file and still answers reads', async () => {
    await writeFile(file(), 'not json', 'utf8');

    const answer = await invoke(CHANNELS.saveNavigationState, DEFAULT_NAVIGATION_STATE);

    expect(answer).toMatchObject({ ok: false, message: expect.stringContaining('The tabs could not be saved') });
    expect(await readFile(file(), 'utf8')).toBe('not json');
    expect(await invoke(CHANNELS.navigationState)).toEqual(DEFAULT_NAVIGATION_STATE);
  });

  it('refuses an untrusted sender', () => {
    const handler = handlers.get(CHANNELS.saveNavigationState)!;
    expect(() => handler({ senderFrame: { url: 'https://example.test/', parent: null } }, {})).toThrow();
  });
});
