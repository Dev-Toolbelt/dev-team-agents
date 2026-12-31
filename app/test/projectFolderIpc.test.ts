import { mkdir, mkdtemp, realpath, rm, symlink, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { createProjectFolderHandler, registerProjectFolderIpc } from '../src/main/projectFolderIpc.js';
import { CHANNELS } from '../src/shared/api.js';
import type * as FsModule from 'node:fs/promises';

// Stands for a folder the account may not open: `realpath` of this path is refused, on every OS.
const { refusedPaths } = vi.hoisted(() => ({ refusedPaths: new Set<string>() }));
vi.mock('node:fs/promises', async (importOriginal) => {
  const original = await importOriginal<typeof FsModule>();
  return {
    ...original,
    realpath: (path: string) => (refusedPaths.has(path) ? Promise.reject(Object.assign(new Error('EPERM'), { code: 'EPERM' })) : original.realpath(path)),
  };
});

let dir = '';
beforeEach(async () => {
  dir = await mkdtemp(join(tmpdir(), 'folder-ipc-'));
});
afterEach(async () => {
  await rm(dir, { recursive: true, force: true });
});

const unknown = { ok: false as const, kind: 'refused' as const, message: 'not a project this app knows', exitCode: null, command: 'devteam list', durationMs: 0 };

function handler(path: string | null, platform: NodeJS.Platform = 'linux', openPath = vi.fn<(path: string) => Promise<string>>(() => Promise.resolve(''))) {
  const resolveProject = vi.fn((id: string) => Promise.resolve(path !== null && id === 'p1' ? { path } : unknown));
  const showItemInFolder = vi.fn<(path: string) => void>();
  return { open: createProjectFolderHandler({ resolveProject, openPath, showItemInFolder, platform }), resolveProject, openPath, showItemInFolder };
}

describe('openProjectFolder', () => {
  it('refuses a non-string id before looking anything up', async () => {
    const { open, resolveProject, openPath } = handler(dir);
    for (const bad of [undefined, null, 7, {}, '']) expect(await open(bad)).toMatchObject({ ok: false });
    expect(resolveProject).not.toHaveBeenCalled();
    expect(openPath).not.toHaveBeenCalled();
  });

  it('refuses an id the registry does not know', async () => {
    const { open, openPath } = handler(dir);
    expect(await open('other')).toEqual({ ok: false, message: 'not a project this app knows' });
    expect(openPath).not.toHaveBeenCalled();
  });

  it('refuses a folder that is gone', async () => {
    const { open, openPath } = handler(join(dir, 'missing'));
    expect(await open('p1')).toMatchObject({ ok: false });
    expect(openPath).not.toHaveBeenCalled();
  });

  it('says access was denied, not that the folder is missing', async () => {
    refusedPaths.add(dir);
    const { open, openPath } = handler(dir);
    expect(await open('p1')).toEqual({ ok: false, message: expect.stringContaining('denied') });
    expect(openPath).not.toHaveBeenCalled();
    refusedPaths.clear();
  });

  it('refuses a path that is a file, and a link to one', async () => {
    const file = join(dir, 'a.txt');
    await writeFile(file, 'x');
    await symlink(file, join(dir, 'link-to-file'));
    for (const path of [file, join(dir, 'link-to-file')]) {
      const { open, openPath } = handler(path);
      expect(await open('p1')).toMatchObject({ ok: false });
      expect(openPath).not.toHaveBeenCalled();
    }
  });

  it('opens the resolved real directory', async () => {
    const { open, openPath } = handler(dir);
    expect(await open('p1')).toEqual({ ok: true });
    expect(openPath).toHaveBeenCalledWith(await realpath(dir));
  });

  it('opens the exact real path behind a link to a directory', async () => {
    const link = join(dir, 'link-to-dir');
    await mkdir(join(dir, 'real'));
    await symlink(join(dir, 'real'), link);
    const { open, openPath } = handler(link);
    expect(await open('p1')).toEqual({ ok: true });
    expect(openPath).toHaveBeenCalledWith(await realpath(join(dir, 'real')));
  });

  it('reports the operating system failure', async () => {
    const { open } = handler(dir, 'linux', vi.fn(() => Promise.resolve('no handler')));
    expect(await open('p1')).toEqual({ ok: false, message: 'The folder could not be opened: no handler' });
  });

  it('answers a refusal when the lookup or the open throws', async () => {
    const throwing = createProjectFolderHandler({
      resolveProject: () => Promise.reject(new Error('registry down')),
      openPath: () => Promise.resolve(''),
      showItemInFolder: () => undefined,
      platform: 'linux',
    });
    expect(await throwing('p1')).toEqual({ ok: false, message: 'registry down' });
    const { open } = handler(dir, 'linux', vi.fn(() => Promise.reject(new Error('boom'))));
    expect(await open('p1')).toEqual({ ok: false, message: 'boom' });
  });

  it('reveals an application bundle on macOS instead of launching it', async () => {
    const byName = join(dir, 'Foo.APP');
    const byPlist = join(dir, 'Tool');
    await mkdir(byName);
    await mkdir(join(byPlist, 'Contents'), { recursive: true });
    await writeFile(join(byPlist, 'Contents', 'Info.plist'), '');
    for (const path of [byName, byPlist]) {
      const { open, openPath, showItemInFolder } = handler(path, 'darwin');
      expect(await open('p1')).toEqual({ ok: true });
      expect(showItemInFolder).toHaveBeenCalledWith(await realpath(path));
      expect(openPath).not.toHaveBeenCalled();
    }
  });

  it('opens a plain folder on macOS, and a bundle elsewhere is just a folder', async () => {
    const bundle = join(dir, 'Foo.app');
    await mkdir(bundle);
    const mac = handler(dir, 'darwin');
    await mac.open('p1');
    expect(mac.openPath).toHaveBeenCalled();
    expect(mac.showItemInFolder).not.toHaveBeenCalled();
    const linux = handler(bundle, 'linux');
    await linux.open('p1');
    expect(linux.openPath).toHaveBeenCalled();
  });
});

describe('registerProjectFolderIpc', () => {
  it('registers its channel and delegates to the handler', async () => {
    const handle = vi.fn();
    const openPath = vi.fn<(path: string) => Promise<string>>(() => Promise.resolve(''));
    registerProjectFolderIpc({ handle, resolveProject: () => Promise.resolve({ path: dir }), openPath, platform: 'linux' });
    expect(handle).toHaveBeenCalledTimes(1);
    const [channel, listener] = handle.mock.calls[0] as [string, (event: unknown, id: unknown) => Promise<unknown>];
    expect(channel).toBe(CHANNELS.openProjectFolder);
    expect(await listener({}, 'p1')).toEqual({ ok: true });
    expect(openPath).toHaveBeenCalledWith(await realpath(dir));
  });
});
