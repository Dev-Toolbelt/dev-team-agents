/**
 * Uploaded project images (ADR-0124): checked, re-encoded to a small square PNG and kept in
 * `<userData>/project-icons/<project_id>.png`. The renderer only ever gets a `data:` URL. The
 * color lives in `settings.json` (`settings.ts`), not here.
 *
 * The image decode is injected, so this runs without Electron.
 */

import { lstat, mkdir, readFile, rm } from 'node:fs/promises';
import { join } from 'node:path';

import { replaceFile } from '../cli/replaceFile.js';
import { PROJECT_ICON_MAX_BYTES } from '../shared/projectIcons.js';
import { AVATAR_MAX_PIXELS, pngDataUrl, squarePng, type AvatarImage } from './accountAvatar.js';
import { imageDimensions } from './workflowThumbnail.js';

export { PROJECT_ICON_MAX_BYTES };
export const PROJECT_ICON_SIZE = 128;
export const PROJECT_ICON_DIR = 'project-icons';

const PNG_SIGNATURE = Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]);
const JPEG_SIGNATURE = Buffer.from([0xff, 0xd8, 0xff]);
/** An id that is one plain file name: no separator and no dot, so it cannot leave the folder. */
const SAFE_ID = /^[A-Za-z0-9_-]{1,128}$/;

export type IconImageProblem = 'wrong-type' | 'too-large' | 'too-many-pixels' | 'unreadable';

export type EncodedIcon = { readonly ok: true; readonly png: Buffer } | { readonly ok: false; readonly problem: IconImageProblem };

/** Size, then type by content, then pixel count: nothing is decoded before all three pass. */
export function encodeProjectIcon(decode: (bytes: Buffer) => AvatarImage, bytes: Buffer): EncodedIcon {
  if (bytes.length > PROJECT_ICON_MAX_BYTES) return { ok: false, problem: 'too-large' };
  const isPng = bytes.subarray(0, PNG_SIGNATURE.length).equals(PNG_SIGNATURE);
  const isJpeg = bytes.subarray(0, JPEG_SIGNATURE.length).equals(JPEG_SIGNATURE);
  if (!isPng && !isJpeg) return { ok: false, problem: 'wrong-type' };
  const dimensions = imageDimensions(bytes);
  if (dimensions === null || dimensions.width === 0 || dimensions.height === 0) return { ok: false, problem: 'unreadable' };
  if (dimensions.width * dimensions.height > AVATAR_MAX_PIXELS) return { ok: false, problem: 'too-many-pixels' };
  try {
    const png = squarePng(decode(bytes), PROJECT_ICON_SIZE);
    return png === null ? { ok: false, problem: 'unreadable' } : { ok: true, png };
  } catch {
    return { ok: false, problem: 'unreadable' };
  }
}

function imagePath(userDataDir: string, projectId: string): string {
  if (!SAFE_ID.test(projectId)) throw new Error('not a project id that can name a file');
  return join(userDataDir, PROJECT_ICON_DIR, `${projectId}.png`);
}

export async function writeProjectImage(userDataDir: string, projectId: string, png: Buffer): Promise<void> {
  const path = imagePath(userDataDir, projectId);
  await mkdir(join(userDataDir, PROJECT_ICON_DIR), { recursive: true, mode: 0o700 });
  await replaceFile(path, png);
}

export async function removeProjectImage(userDataDir: string, projectId: string): Promise<void> {
  await rm(imagePath(userDataDir, projectId), { force: true });
}

/** The stored image as a `data:` URL, or `null` when there is none that can be used. Never rejects. */
export async function readProjectImage(userDataDir: string, projectId: string): Promise<string | null> {
  try {
    const path = imagePath(userDataDir, projectId);
    const entry = await lstat(path);
    if (!entry.isFile() || entry.size > PROJECT_ICON_MAX_BYTES) return null;
    const png = await readFile(path);
    return png.subarray(0, PNG_SIGNATURE.length).equals(PNG_SIGNATURE) ? pngDataUrl(png) : null;
  } catch {
    return null;
  }
}
