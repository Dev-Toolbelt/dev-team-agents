/**
 * The project icon channels against a real user-data directory. The image decode, the registry
 * and the native dialog are injected.
 */
import { chmod, mkdtemp, readdir, readFile, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import type { AvatarImage } from '../src/main/accountAvatar.js';
import { registerProjectIconIpc } from '../src/main/projectIconIpc.js';
import { PROJECT_ICON_DIR, PROJECT_ICON_MAX_BYTES, PROJECT_ICON_SIZE } from '../src/main/projectIcons.js';
import { SETTINGS_FILE_NAME } from '../src/main/settings.js';
import { CHANNELS } from '../src/shared/api.js';
import { derivedProjectIconColor, isProjectIconColor, type ProjectIconAnswer, type ProjectIcons } from '../src/shared/projectIcons.js';

const TARGET = { indexUrl: 'file:///app/dist/renderer/index.html', devServerOrigin: null } as const;
const TRUSTED = { senderFrame: { url: TARGET.indexUrl, parent: null } };
const PNG_SIGNATURE = Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]);
const ENCODED = Buffer.concat([PNG_SIGNATURE, Buffer.from('encoded')]);
const DATA_URL = `data:image/png;base64,${ENCODED.toString('base64')}`;

function png(width: number, height: number, length = 33): Buffer {
  const header = Buffer.alloc(length);
  PNG_SIGNATURE.copy(header);
  header.writeUInt32BE(13, 8);
  header.write('IHDR', 12, 'latin1');
  header.writeUInt32BE(width, 16);
  header.writeUInt32BE(height, 20);
  return header;
}

const resizes: number[] = [];
function image(width: number, height: number): AvatarImage {
  return {
    isEmpty: () => false,
    getSize: () => ({ width, height }),
    crop: (rect) => image(rect.width, rect.height),
    resize: (options) => {
      resizes.push(options.width);
      return image(options.width, options.height);
    },
    toPNG: () => ENCODED,
  };
}

let dir: string;
let handlers: Map<string, (...args: unknown[]) => unknown>;
let known: ReadonlySet<string> | null;
const decode = vi.fn(() => image(400, 200));
const showOpenDialog = vi.fn<() => Promise<{ canceled: boolean; filePaths: string[] }>>();

beforeEach(async () => {
  dir = await mkdtemp(join(tmpdir(), 'devteam-app-icons-'));
  handlers = new Map();
  known = new Set(['p1', 'p2']);
  resizes.length = 0;
  decode.mockClear();
  showOpenDialog.mockReset();
  registerProjectIconIpc({
    ipcMain: { handle: (channel, listener) => void handlers.set(channel, listener as (...args: unknown[]) => unknown) },
    rendererTarget: TARGET,
    userDataDir: dir,
    listProjectIds: () => Promise.resolve(known),
    showOpenDialog,
    decode,
  });
});
afterEach(async () => {
  await rm(dir, { recursive: true, force: true });
});

const invoke = async <T = ProjectIconAnswer>(channel: string, ...args: unknown[]): Promise<T> =>
  (await handlers.get(channel)!(TRUSTED, ...args)) as T;
const icons = (ids: unknown): Promise<ProjectIcons> => invoke<ProjectIcons>(CHANNELS.projectIcons, ids);
const settings = async (): Promise<Record<string, unknown>> =>
  JSON.parse(await readFile(join(dir, SETTINGS_FILE_NAME), 'utf8')) as Record<string, unknown>;

describe('projectIcons', () => {
  it('draws a color once for each registered project, even for concurrent reads', async () => {
    const [first, second] = await Promise.all([icons(['p1', 'p2', 'p1', 'unknown', 7]), icons(['p2', 'p1'])]);

    expect(Object.keys(first).sort()).toEqual(['p1', 'p2']);
    expect(isProjectIconColor(first['p1']!.color)).toBe(true);
    expect(second).toEqual(first);
    expect((await settings())['projectIcons']).toEqual({ p1: first['p1']!.color, p2: first['p2']!.color });
  });

  it('falls back to the derived color when the settings file is damaged, and leaves it alone', async () => {
    await writeFile(join(dir, SETTINGS_FILE_NAME), 'not json', 'utf8');

    expect(await icons(['p1'])).toEqual({ p1: { color: derivedProjectIconColor('p1'), image: null } });
    expect(await readFile(join(dir, SETTINGS_FILE_NAME), 'utf8')).toBe('not json');
  });

  it('answers only what is already stored when the project list cannot be read', async () => {
    const before = await icons(['p1']);
    known = null;

    expect(await icons(['p1', 'p2', '../p1'])).toEqual(before);
  });

  it('answers nothing for a request that is not a list', async () => {
    expect(await icons('p1')).toEqual({});
  });
});

describe('setProjectIcon', () => {
  it('stores a 128 px PNG, keeps it across an unbind and removes it keeping the color', async () => {
    const stored = await invoke(CHANNELS.setProjectIcon, 'p1', new Uint8Array(png(400, 200)));

    expect(stored).toMatchObject({ ok: true, icon: { image: DATA_URL } });
    expect(resizes).toEqual([PROJECT_ICON_SIZE]);
    expect(await readdir(join(dir, PROJECT_ICON_DIR))).toEqual(['p1.png']);

    known = new Set();
    await icons([]);
    known = new Set(['p1']);
    expect((await icons(['p1']))['p1']!.image).toBe(DATA_URL);

    const removed = await invoke(CHANNELS.removeProjectIcon, 'p1');
    expect(removed).toEqual({ ok: true, icon: { color: stored.ok ? stored.icon.color : null, image: null } });
    expect(await readdir(join(dir, PROJECT_ICON_DIR))).toEqual([]);
  });

  it.each([
    ['not bytes', 'data:image/png;base64,AAAA', 'wrong-type'],
    ['an ArrayBuffer', new ArrayBuffer(8), 'wrong-type'],
    ['another type', new Uint8Array(Buffer.from('<svg xmlns="x"/>')), 'wrong-type'],
    ['more than 1 MB', new Uint8Array(png(10, 10, PROJECT_ICON_MAX_BYTES + 1)), 'too-large'],
    ['too many pixels', new Uint8Array(png(100_000, 100_000)), 'too-large'],
    ['a cut header', new Uint8Array(PNG_SIGNATURE), 'unreadable'],
  ])('refuses %s without decoding', async (_name, bytes, reason) => {
    const answer = await invoke(CHANNELS.setProjectIcon, 'p1', bytes);

    expect(answer).toMatchObject({ ok: false, reason });
    expect(decode).not.toHaveBeenCalled();
    await expect(readdir(join(dir, PROJECT_ICON_DIR))).rejects.toMatchObject({ code: 'ENOENT' });
  });

  it('answers unreadable when the decode fails', async () => {
    decode.mockImplementationOnce(() => {
      throw new Error('bad image');
    });
    expect(await invoke(CHANNELS.setProjectIcon, 'p1', new Uint8Array(png(10, 10)))).toMatchObject({ ok: false, reason: 'unreadable' });
  });

  it.each(['unknown', '../p1', '', 42])('refuses the project id %j', async (id) => {
    for (const channel of [CHANNELS.setProjectIcon, CHANNELS.chooseProjectIcon, CHANNELS.removeProjectIcon]) {
      expect(await invoke(channel, id, new Uint8Array(png(10, 10)))).toMatchObject({ ok: false, reason: 'unknown-project' });
    }
    expect(showOpenDialog).not.toHaveBeenCalled();
    expect(await readdir(dir)).toEqual([]);
  });

  it('never builds a path from a registered id that is not a plain name', async () => {
    known = new Set(['../escape']);
    const answer = await invoke(CHANNELS.setProjectIcon, '../escape', new Uint8Array(png(10, 10)));

    expect(answer).toMatchObject({ ok: false, reason: 'write-failed' });
    expect(await readdir(dir)).toEqual([]);
  });

  it.skipIf(process.platform === 'win32' || process.getuid?.() === 0)('reports an image that cannot be written', async () => {
    await chmod(dir, 0o500);
    try {
      expect(await invoke(CHANNELS.setProjectIcon, 'p1', new Uint8Array(png(10, 10)))).toMatchObject({ ok: false, reason: 'write-failed' });
    } finally {
      await chmod(dir, 0o700);
    }
  });
});

describe('chooseProjectIcon', () => {
  const pick = async (content: Buffer): Promise<void> => {
    const path = join(dir, 'picked.png');
    await writeFile(path, content);
    showOpenDialog.mockResolvedValue({ canceled: false, filePaths: [path] });
  };

  it('says nothing went wrong when the picker is closed', async () => {
    showOpenDialog.mockResolvedValue({ canceled: true, filePaths: [] });
    expect(await invoke(CHANNELS.chooseProjectIcon, 'p1')).toEqual({ ok: false, reason: 'cancelled' });
  });

  it('stores the picked image', async () => {
    await pick(png(64, 64));
    expect(await invoke(CHANNELS.chooseProjectIcon, 'p1')).toMatchObject({ ok: true, icon: { image: DATA_URL } });
  });

  it('refuses a picked file larger than 1 MB', async () => {
    await pick(png(10, 10, PROJECT_ICON_MAX_BYTES + 1));
    expect(await invoke(CHANNELS.chooseProjectIcon, 'p1')).toMatchObject({ ok: false, reason: 'too-large' });
    expect(decode).not.toHaveBeenCalled();
  });

  it('answers unreadable for a picked path that is gone', async () => {
    showOpenDialog.mockResolvedValue({ canceled: false, filePaths: [join(dir, 'missing.png')] });
    expect(await invoke(CHANNELS.chooseProjectIcon, 'p1')).toMatchObject({ ok: false, reason: 'unreadable' });
  });
});
