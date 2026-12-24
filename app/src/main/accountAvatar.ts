/**
 * The account's avatar, as a `data:` URL the renderer can show.
 *
 * The CLI fetches and caches the sign-in provider's picture (`auth profile avatar show`) and
 * answers with the cache's directory (`root`) and the file inside it (`path`). The renderer's CSP
 * is `img-src 'self' data:` and it is never given a path or a URL, so main reads the file, checks
 * it, normalises it (a centred square, 256 px) and hands back a PNG as a `data:` URL. Every check
 * fails closed: a path that is not exactly `<root>/<uuid>/provider.img`, one that resolves outside
 * the root, a symlink, a large file, a header that is not a small PNG or JPEG, an image that will
 * not decode, all answer `null` and the screens fall back to initials.
 *
 * The root comes from the CLI's own answer: the app does not know where the CLI keeps its store.
 * `loadAvatar` takes the filesystem and the image decode as dependencies, so it runs without
 * Electron. The size cap, header read and pixel cap follow `workflowThumbnail.ts`.
 */

import { constants } from 'node:fs';
import { lstat, open, realpath } from 'node:fs/promises';
import { isAbsolute, relative, resolve, sep } from 'node:path';

import { nativeImage } from 'electron';

import type { AuthAvatarAnswer } from '../shared/api.js';
import { imageDimensions } from './workflowThumbnail.js';

/** The edge of the square the renderer receives, in pixels. */
export const AVATAR_SIZE = 256;
/** A file larger than this is never read. */
export const AVATAR_MAX_BYTES = 1024 * 1024;
/** An image that claims more pixels than this is never decoded in the main process. */
export const AVATAR_MAX_PIXELS = 16_000_000;
/** The file's name inside its folder, as the CLI writes it (its content type is in its header). */
export const AVATAR_FILE_NAME = 'provider.img';

const PNG_PREFIX = 'data:image/png;base64,';
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/** The part of `Electron.NativeImage` the avatar uses. */
export interface AvatarImage {
  isEmpty(): boolean;
  getSize(): { readonly width: number; readonly height: number };
  crop(rect: { readonly x: number; readonly y: number; readonly width: number; readonly height: number }): AvatarImage;
  resize(options: { readonly width: number; readonly height: number; readonly quality?: 'good' | 'better' | 'best' }): AvatarImage;
  toPNG(): Buffer;
}

/** The part of a file handle the avatar reads through: the one opened, checked and read. */
export interface AvatarHandle {
  readonly stat: () => Promise<{ readonly isFile: () => boolean; readonly size: number }>;
  readonly read: (buffer: Buffer, offset: number, length: number, position: number) => Promise<{ readonly bytesRead: number }>;
  readonly close: () => Promise<void>;
}

export interface AvatarDeps {
  readonly lstat: (path: string) => Promise<{ readonly isSymbolicLink: () => boolean; readonly isFile: () => boolean }>;
  readonly realpath: (path: string) => Promise<string>;
  /** Opens `path` read-only and refuses to follow a link at its last component. */
  readonly open: (path: string) => Promise<AvatarHandle>;
  readonly decode: (bytes: Buffer) => AvatarImage;
}

/** Whether `child` is inside `root` (not `root` itself), once both are real paths. */
function isInside(root: string, child: string): boolean {
  const rel = relative(root, child);
  return rel !== '' && rel !== '..' && !rel.startsWith(`..${sep}`) && !isAbsolute(rel);
}

/** Exactly `<root>/<one UUID segment>/provider.img`, nothing deeper and nothing else. */
function hasCacheShape(root: string, path: string): boolean {
  const parts = relative(root, path).split(sep);
  return parts.length === 2 && UUID.test(parts[0] as string) && parts[1] === AVATAR_FILE_NAME;
}

/** The largest centred square of the image, resized to `size`, as PNG bytes; `null` when it cannot be. */
export function squarePng(image: AvatarImage, size: number): Buffer | null {
  if (image.isEmpty()) return null;
  const { width, height } = image.getSize();
  const side = Math.min(width, height);
  if (side <= 0) return null;
  const square = image.crop({ x: Math.floor((width - side) / 2), y: Math.floor((height - side) / 2), width: side, height: side });
  const png = square.resize({ width: size, height: size, quality: 'best' }).toPNG();
  return png.length === 0 ? null : png;
}

export function pngDataUrl(png: Buffer): string {
  return `${PNG_PREFIX}${png.toString('base64')}`;
}

function encode(image: AvatarImage): string | null {
  const png = squarePng(image, AVATAR_SIZE);
  return png === null ? null : pngDataUrl(png);
}

/** At most `AVATAR_MAX_BYTES + 1` bytes from the handle, so a file that grew is seen as too big. */
export async function readCapped(handle: AvatarHandle): Promise<Buffer | null> {
  const stat = await handle.stat();
  if (!stat.isFile() || stat.size > AVATAR_MAX_BYTES) return null;
  const buffer = Buffer.alloc(AVATAR_MAX_BYTES + 1);
  let total = 0;
  while (total < buffer.length) {
    const { bytesRead } = await handle.read(buffer, total, buffer.length - total, total);
    if (bytesRead === 0) break;
    total += bytesRead;
  }
  return total > AVATAR_MAX_BYTES ? null : buffer.subarray(0, total);
}

/** The `data:` URL for the CLI's answer, or `null` for any reason at all. Never throws. */
export async function loadAvatar(deps: AvatarDeps, answer: AuthAvatarAnswer): Promise<string | null> {
  if (answer.source === 'initials' || answer.path === null || answer.root === null) return null;
  if (!isAbsolute(answer.path) || !isAbsolute(answer.root)) return null;
  try {
    const root = resolve(answer.root);
    const path = resolve(answer.path);
    if (!hasCacheShape(root, path)) return null;
    // A regular file only: opening a FIFO or a device would block or read without end.
    const entry = await deps.lstat(path);
    if (entry.isSymbolicLink() || !entry.isFile()) return null;
    const real = await deps.realpath(path);
    if (!isInside(await deps.realpath(root), real)) return null;
    // One open, with no link followed, and every later check and read on that same handle.
    const handle = await deps.open(real);
    try {
      const bytes = await readCapped(handle);
      if (bytes === null) return null;
      // A small file can still claim a huge canvas; anything but a PNG or JPEG header is refused.
      const dimensions = imageDimensions(bytes);
      if (dimensions === null || dimensions.width * dimensions.height > AVATAR_MAX_PIXELS) return null;
      return encode(deps.decode(bytes));
    } finally {
      await handle.close().catch(() => undefined);
    }
  } catch {
    return null;
  }
}

/**
 * Opens without following a link where the platform can say so (`O_NOFOLLOW`). Windows has no
 * such flag: there the path is checked with `lstat` and `realpath` equality just before the open.
 */
async function openNoFollow(path: string): Promise<AvatarHandle> {
  const noFollow = constants.O_NOFOLLOW;
  // O_NONBLOCK: a file swapped for a FIFO after the check must not hang the open.
  const flags = constants.O_RDONLY | (constants.O_NONBLOCK ?? 0);
  if (noFollow === undefined) {
    if ((await lstat(path)).isSymbolicLink() || (await realpath(path)) !== path) throw new Error('not a plain file path');
    return open(path, flags);
  }
  return open(path, flags | noFollow);
}

export function createAvatarLoader(): (answer: AuthAvatarAnswer) => Promise<string | null> {
  const deps: AvatarDeps = {
    lstat: (path) => lstat(path),
    realpath: (path) => realpath(path),
    open: openNoFollow,
    decode: (bytes) => nativeImage.createFromBuffer(bytes),
  };
  return (answer) => loadAvatar(deps, answer);
}
