/**
 * The account avatar the main process hands the renderer (`main/accountAvatar.ts`), without
 * Electron: the filesystem and the image decode are injected.
 */
import { join, resolve } from 'node:path';

import { describe, expect, it, vi } from 'vitest';

import {
  AVATAR_MAX_BYTES,
  AVATAR_MAX_PIXELS,
  AVATAR_SIZE,
  loadAvatar,
  type AvatarDeps,
  type AvatarHandle,
  type AvatarImage,
} from '../src/main/accountAvatar.js';
import type { AuthAvatarAnswer } from '../src/shared/api.js';

// Platform-native on purpose: `loadAvatar` resolves its paths, which on Windows turns `/cache` into
// `D:\cache`, so the mocks below must compare and return the same resolved form.
const ROOT = resolve('/cache/.avatar-cache');
const UUID = '0b9e6a3c-5d1f-4c2a-9a77-3f1e8d2b4c60';
const FILE = join(ROOT, UUID, 'provider.img');
const ENCODED = (bytes: string) => `data:image/png;base64,${Buffer.from(bytes).toString('base64')}`;

function pngHeader(width: number, height: number): Buffer {
  const header = Buffer.alloc(33);
  Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]).copy(header);
  header.writeUInt32BE(13, 8);
  header.write('IHDR', 12, 'latin1');
  header.writeUInt32BE(width, 16);
  header.writeUInt32BE(height, 20);
  return header;
}

/** A WebP file's first bytes: a RIFF container, which the CLI no longer caches. */
const WEBP = Buffer.concat([Buffer.from('RIFF'), Buffer.from([0x24, 0, 0, 0]), Buffer.from('WEBPVP8 '), Buffer.alloc(40)]);

interface FakeImage extends AvatarImage {
  readonly crops: { x: number; y: number; width: number; height: number }[];
  readonly resizes: { width: number; height: number }[];
}

function image(
  width = 400,
  height = 200,
  empty = false,
  log: Pick<FakeImage, 'crops' | 'resizes'> = { crops: [], resizes: [] },
): FakeImage {
  return {
    crops: log.crops,
    resizes: log.resizes,
    isEmpty: () => empty,
    getSize: () => ({ width, height }),
    crop: (rect) => {
      log.crops.push({ ...rect });
      return image(rect.width, rect.height, false, log);
    },
    resize: (options) => {
      log.resizes.push({ width: options.width, height: options.height });
      return image(options.width, options.height, false, log);
    },
    toPNG: () => Buffer.from('avatar-png'),
  };
}

interface Setup {
  readonly content?: Buffer;
  readonly size?: number;
  readonly isFile?: boolean;
  readonly symlink?: boolean;
  readonly regular?: boolean;
  readonly realpath?: (path: string) => Promise<string>;
  readonly decode?: AvatarDeps['decode'];
  readonly open?: AvatarDeps['open'];
}

function deps(setup: Setup = {}) {
  const content = setup.content ?? pngHeader(400, 200);
  const decoded = image();
  const close = vi.fn(() => Promise.resolve());
  const read = vi.fn<AvatarHandle['read']>((buffer, offset, length, position) => {
    const bytesRead = Math.max(0, Math.min(length, content.length - position));
    content.copy(buffer, offset, position, position + bytesRead);
    return Promise.resolve({ bytesRead });
  });
  const handle: AvatarHandle = {
    stat: () => Promise.resolve({ isFile: () => setup.isFile ?? true, size: setup.size ?? content.length }),
    read,
    close,
  };
  const open = vi.fn<AvatarDeps['open']>(setup.open ?? (() => Promise.resolve(handle)));
  const lstat = vi.fn<AvatarDeps['lstat']>(() =>
    Promise.resolve({ isSymbolicLink: () => setup.symlink ?? false, isFile: () => setup.regular ?? true }),
  );
  const realpath = vi.fn<AvatarDeps['realpath']>(setup.realpath ?? ((path) => Promise.resolve(path)));
  const decode = vi.fn<AvatarDeps['decode']>(setup.decode ?? (() => decoded));
  const all: AvatarDeps = { lstat, realpath, open, decode };
  return { all, open, lstat, realpath, decode, read, close, decoded };
}

const answer = (overrides: Partial<AuthAvatarAnswer> = {}): AuthAvatarAnswer => ({
  source: 'google',
  path: FILE,
  root: ROOT,
  updated_at: '2026-12-03T10:00:00Z',
  ...overrides,
});

describe('loadAvatar', () => {
  it('crops the centre square, resizes it to 256 and returns a PNG data URL', async () => {
    const { all, decoded } = deps();
    expect(await loadAvatar(all, answer())).toBe(ENCODED('avatar-png'));
    // A 400x200 picture: the 200 px square in the middle.
    expect(decoded.crops).toEqual([{ x: 100, y: 0, width: 200, height: 200 }]);
    expect(decoded.resizes).toEqual([{ width: AVATAR_SIZE, height: AVATAR_SIZE }]);
    expect(AVATAR_SIZE).toBe(256);
  });

  it('centres a tall picture on its middle too', async () => {
    const tall = image(100, 300);
    const { all } = deps({ decode: () => tall });
    expect(await loadAvatar(all, answer())).not.toBeNull();
    expect(tall.crops).toEqual([{ x: 0, y: 100, width: 100, height: 100 }]);
  });

  it.each([
    ['the source is initials', answer({ source: 'initials', path: null })],
    ['there is no path', answer({ path: null })],
    ['there is no root', answer({ root: null })],
    ['the path is relative', answer({ path: `cache/${UUID}/provider.img` })],
    ['the root is relative', answer({ root: 'cache/.avatar-cache' })],
  ])('is null when %s, and touches nothing', async (_name, given) => {
    const { all, lstat, open } = deps();
    expect(await loadAvatar(all, given)).toBeNull();
    expect(lstat).not.toHaveBeenCalled();
    expect(open).not.toHaveBeenCalled();
  });

  it.each([
    ['a deeper path', `${ROOT}/${UUID}/nested/provider.img`],
    ['another file name', `${ROOT}/${UUID}/avatar.png`],
    ['a folder that is not a UUID', `${ROOT}/someone/provider.img`],
    ['the file straight in the root', `${ROOT}/provider.img`],
    ['a path outside the root', resolve('/etc/passwd')],
    ['a sibling folder that only shares the root name as a prefix', `${ROOT}-other/${UUID}/provider.img`],
    ['a way out through ..', `${ROOT}/${UUID}/../../../etc/provider.img`],
  ])('is null for %s, and opens nothing', async (_name, path) => {
    const { all, open } = deps();
    expect(await loadAvatar(all, answer({ path }))).toBeNull();
    expect(open).not.toHaveBeenCalled();
  });

  it('is null when the path, a link inside the root, resolves outside it', async () => {
    const { all, open } = deps({ realpath: (path) => Promise.resolve(path === FILE ? resolve('/home/me/private.png') : path) });
    expect(await loadAvatar(all, answer())).toBeNull();
    expect(open).not.toHaveBeenCalled();
  });

  it('compares real paths: a root reached through a link still contains its own files', async () => {
    const real = resolve('/private/cache/.avatar-cache');
    const realFile = join(real, UUID, 'provider.img');
    const { all, open } = deps({
      realpath: (path) => Promise.resolve(path === ROOT ? real : path === FILE ? realFile : path),
    });
    expect(await loadAvatar(all, answer())).not.toBeNull();
    expect(open).toHaveBeenCalledWith(realFile);
  });

  it('is null for a symlink, and opens nothing', async () => {
    const { all, open } = deps({ symlink: true });
    expect(await loadAvatar(all, answer())).toBeNull();
    expect(open).not.toHaveBeenCalled();
  });

  it('is null for a FIFO, a device or a directory, and opens nothing', async () => {
    const { all, open } = deps({ regular: false });
    expect(await loadAvatar(all, answer())).toBeNull();
    expect(open).not.toHaveBeenCalled();
  });

  it('is null when the open itself refuses (a link swapped in after the check)', async () => {
    const { all } = deps({ open: () => Promise.reject(new Error('ELOOP')) });
    expect(await loadAvatar(all, answer())).toBeNull();
  });

  it('is null for something that is not a file', async () => {
    const { all, read } = deps({ isFile: false });
    expect(await loadAvatar(all, answer())).toBeNull();
    expect(read).not.toHaveBeenCalled();
  });

  it('is null for a file over 1 MB by its handle, without reading it', async () => {
    const { all, read } = deps({ size: AVATAR_MAX_BYTES + 1 });
    expect(await loadAvatar(all, answer())).toBeNull();
    expect(read).not.toHaveBeenCalled();
  });

  it('reads at most 1 MB + 1 bytes, and is null when the file grew past 1 MB after its size was taken', async () => {
    const big = Buffer.concat([pngHeader(400, 200), Buffer.alloc(AVATAR_MAX_BYTES * 2)]);
    const { all, read, decode } = deps({ content: big, size: 2048 });
    expect(await loadAvatar(all, answer())).toBeNull();
    const asked = read.mock.calls.reduce((total, call) => total + call[2], 0);
    expect(asked).toBeLessThanOrEqual(AVATAR_MAX_BYTES + 1);
    expect(decode).not.toHaveBeenCalled();
  });

  it('closes the handle on every path', async () => {
    for (const setup of [
      {},
      { size: AVATAR_MAX_BYTES + 1 },
      { content: WEBP },
      {
        decode: () => {
          throw new Error('bad image');
        },
      },
    ] as Setup[]) {
      const { all, close } = deps(setup);
      await loadAvatar(all, answer());
      expect(close).toHaveBeenCalledOnce();
    }
  });

  it('is null for a WebP file, and never decodes it', async () => {
    const { all, decode } = deps({ content: WEBP });
    expect(await loadAvatar(all, answer())).toBeNull();
    expect(decode).not.toHaveBeenCalled();
  });

  it('is null for a header that is neither PNG nor JPEG, and never decodes it', async () => {
    const { all, decode } = deps({ content: Buffer.from('GIF89a-not-an-avatar-at-all-really-not') });
    expect(await loadAvatar(all, answer())).toBeNull();
    expect(decode).not.toHaveBeenCalled();
  });

  it('is null for a small file that claims too many pixels, and never decodes it', async () => {
    const side = Math.ceil(Math.sqrt(AVATAR_MAX_PIXELS)) + 1;
    const { all, decode } = deps({ content: pngHeader(side, side) });
    expect(await loadAvatar(all, answer())).toBeNull();
    expect(decode).not.toHaveBeenCalled();
  });

  it('is null when the decode fails or gives an empty image', async () => {
    const throwing = deps({
      decode: () => {
        throw new Error('bad image');
      },
    });
    expect(await loadAvatar(throwing.all, answer())).toBeNull();
    const empty = deps({ decode: () => image(0, 0, true) });
    expect(await loadAvatar(empty.all, answer())).toBeNull();
  });

  it('is null, never a throw, when the filesystem fails', async () => {
    const { all } = deps();
    const failing: AvatarDeps = { ...all, lstat: () => Promise.reject(new Error('EACCES')) };
    expect(await loadAvatar(failing, answer())).toBeNull();
  });
});
