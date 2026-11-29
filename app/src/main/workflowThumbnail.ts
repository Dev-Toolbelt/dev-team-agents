/**
 * The small preview of a client file the intake screen shows (ADR-0073).
 *
 * The renderer holds file ids only and its CSP is `img-src 'self' data:`, so main renders the
 * thumbnail and hands back a `data:` URL. The operating system's thumbnailer comes first (it also
 * covers SVG and PDF). A PNG or JPEG falls back to a plain decode, which is synchronous in the main
 * process, so it is skipped for a large file and for one the thumbnailer was too slow on. Any
 * failure is `null`, never an exception.
 *
 * `makeThumbnail` takes the two image calls as dependencies so it runs without Electron.
 */

import { open, stat } from 'node:fs/promises';
import { extname } from 'node:path';

import { nativeImage } from 'electron';

/** The longer side of a thumbnail, in pixels. The card shows it at about 150 px wide. */
export const WORKFLOW_THUMBNAIL_SIZE = 192;
/** How long the OS thumbnailer gets before the file is given up on. */
export const WORKFLOW_THUMBNAIL_TIMEOUT_MS = 5_000;
/** A file larger than this is never decoded in the main process. */
export const WORKFLOW_THUMBNAIL_FALLBACK_MAX_BYTES = 10 * 1024 * 1024;

/** A PNG or JPEG that claims more pixels than this is never decoded in the main process. */
export const WORKFLOW_THUMBNAIL_FALLBACK_MAX_PIXELS = 50_000_000;
/** How much of a file's start is read to find its dimensions. */
export const WORKFLOW_IMAGE_HEADER_BYTES = 65_536;

const PNG_PREFIX = 'data:image/png;base64,';
const FALLBACK_EXTENSIONS: readonly string[] = ['.png', '.jpg', '.jpeg'];
const TIMED_OUT = Symbol('timed out');

/** The part of `Electron.NativeImage` the thumbnail reads. */
export interface ThumbnailImage {
  isEmpty(): boolean;
  getSize(): { readonly width: number; readonly height: number };
  resize(options: { readonly width: number; readonly height: number }): ThumbnailImage;
  toPNG(): Buffer;
}

export interface ThumbnailDeps {
  /** Whether the OS thumbnailer exists on this platform. */
  readonly hasOsThumbnailer: boolean;
  readonly osThumbnail: (path: string, size: { readonly width: number; readonly height: number }) => Promise<ThumbnailImage>;
  /** A synchronous decode of the whole file. */
  readonly decode: (path: string) => ThumbnailImage;
  readonly fileSize: (path: string) => Promise<number>;
  /** At most `bytes` from the start of the file; the dimensions are read from this, never from a decode. */
  readonly readHeader: (path: string, bytes: number) => Promise<Buffer>;
  readonly timeoutMs?: number;
  readonly fallbackMaxBytes?: number;
  readonly fallbackMaxPixels?: number;
}

const PNG_SIGNATURE = Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]);

/**
 * The pixel size a PNG or JPEG header claims, or `null` when it is neither or the header is cut
 * short. PNG: the IHDR chunk right after the signature. JPEG: the first start-of-frame marker.
 */
export function imageDimensions(header: Buffer): { readonly width: number; readonly height: number } | null {
  if (header.length >= 24 && header.subarray(0, 8).equals(PNG_SIGNATURE)) {
    if (header.toString('latin1', 12, 16) !== 'IHDR') return null;
    return { width: header.readUInt32BE(16), height: header.readUInt32BE(20) };
  }
  if (header.length >= 4 && header[0] === 0xff && header[1] === 0xd8) {
    let at = 2;
    while (at + 4 <= header.length) {
      if (header[at] !== 0xff) return null;
      const marker = header[at + 1] as number;
      if (marker === 0xff) {
        at += 1; // fill byte
        continue;
      }
      if (marker === 0xd8 || marker === 0x01 || (marker >= 0xd0 && marker <= 0xd7)) {
        at += 2; // markers with no length
        continue;
      }
      const length = header.readUInt16BE(at + 2);
      const isFrame = marker >= 0xc0 && marker <= 0xcf && marker !== 0xc4 && marker !== 0xc8 && marker !== 0xcc;
      if (isFrame) {
        if (at + 9 > header.length) return null;
        return { width: header.readUInt16BE(at + 7), height: header.readUInt16BE(at + 5) };
      }
      if (length < 2) return null;
      at += 2 + length;
    }
  }
  return null;
}

function encode(image: ThumbnailImage, size: number): string | null {
  if (image.isEmpty()) return null;
  const { width, height } = image.getSize();
  const scale = Math.min(1, size / Math.max(width, height));
  const sized = scale < 1 ? image.resize({ width: Math.max(1, Math.round(width * scale)), height: Math.max(1, Math.round(height * scale)) }) : image;
  const png = sized.toPNG();
  return png.length === 0 ? null : `${PNG_PREFIX}${png.toString('base64')}`;
}

export async function makeThumbnail(deps: ThumbnailDeps, path: string, size: number): Promise<string | null> {
  let timedOut = false;
  if (deps.hasOsThumbnailer) {
    let timer: ReturnType<typeof setTimeout> | undefined;
    try {
      const answer = await Promise.race([
        deps.osThumbnail(path, { width: size, height: size }),
        new Promise<typeof TIMED_OUT>((resolve) => {
          timer = setTimeout(() => resolve(TIMED_OUT), deps.timeoutMs ?? WORKFLOW_THUMBNAIL_TIMEOUT_MS);
        }),
      ]);
      if (answer === TIMED_OUT) timedOut = true;
      else {
        const encoded = encode(answer, size);
        if (encoded !== null) return encoded;
      }
    } catch {
      // The plain decode below is still worth trying for a small PNG or JPEG.
    } finally {
      clearTimeout(timer);
    }
  }
  // A file the thumbnailer was slow on is not one to decode on the main thread.
  if (timedOut || !FALLBACK_EXTENSIONS.includes(extname(path).toLowerCase())) return null;
  try {
    if ((await deps.fileSize(path)) > (deps.fallbackMaxBytes ?? WORKFLOW_THUMBNAIL_FALLBACK_MAX_BYTES)) return null;
    const dimensions = imageDimensions(await deps.readHeader(path, WORKFLOW_IMAGE_HEADER_BYTES));
    // A small file can still claim a huge canvas; an unreadable header is refused too.
    if (dimensions === null || dimensions.width * dimensions.height > (deps.fallbackMaxPixels ?? WORKFLOW_THUMBNAIL_FALLBACK_MAX_PIXELS)) return null;
    return encode(deps.decode(path), size);
  } catch {
    return null;
  }
}

export function createWorkflowThumbnail(path: string, size: number): Promise<string | null> {
  return makeThumbnail(
    {
      hasOsThumbnailer: process.platform === 'darwin' || process.platform === 'win32',
      osThumbnail: (file, dimensions) => nativeImage.createThumbnailFromPath(file, dimensions),
      decode: (file) => nativeImage.createFromPath(file),
      fileSize: async (file) => (await stat(file)).size,
      readHeader: async (file, bytes) => {
        const handle = await open(file, 'r');
        try {
          const buffer = Buffer.alloc(bytes);
          const { bytesRead } = await handle.read(buffer, 0, bytes, 0);
          return buffer.subarray(0, bytesRead);
        } finally {
          await handle.close();
        }
      },
    },
    path,
    size,
  );
}
