/**
 * The thumbnail logic (ADR-0073) without Electron: the two image calls are injected.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { WORKFLOW_THUMBNAIL_FALLBACK_MAX_BYTES, WORKFLOW_THUMBNAIL_SIZE, WORKFLOW_THUMBNAIL_TIMEOUT_MS, WORKFLOW_THUMBNAIL_FALLBACK_MAX_PIXELS, imageDimensions, makeThumbnail, type ThumbnailDeps, type ThumbnailImage } from '../src/main/workflowThumbnail.js';

function image(width = 400, height = 200, empty = false): ThumbnailImage & { resized: { width: number; height: number }[] } {
  const resized: { width: number; height: number }[] = [];
  const self: ThumbnailImage & { resized: typeof resized } = {
    resized,
    isEmpty: () => empty,
    getSize: () => ({ width, height }),
    resize: (options) => {
      resized.push(options);
      return image(options.width, options.height);
    },
    toPNG: () => Buffer.from('png-bytes'),
  };
  return self;
}

function pngHeader(width: number, height: number): Buffer {
  const header = Buffer.alloc(33);
  Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]).copy(header);
  header.writeUInt32BE(13, 8);
  header.write('IHDR', 12, 'latin1');
  header.writeUInt32BE(width, 16);
  header.writeUInt32BE(height, 20);
  return header;
}

/** SOI, an APP0 segment, then a baseline start-of-frame with the size. */
function jpegHeader(width: number, height: number): Buffer {
  const app0 = Buffer.from([0xff, 0xe0, 0x00, 0x04, 0x4a, 0x46]);
  const frame = Buffer.alloc(19);
  frame.set([0xff, 0xc0, 0x00, 0x11, 0x08]);
  frame.writeUInt16BE(height, 5);
  frame.writeUInt16BE(width, 7);
  return Buffer.concat([Buffer.from([0xff, 0xd8]), app0, frame]);
}

const ENCODED = `data:image/png;base64,${Buffer.from('png-bytes').toString('base64')}`;

function deps(overrides: Partial<ThumbnailDeps> = {}) {
  const osThumbnail = vi.fn<ThumbnailDeps['osThumbnail']>(() => Promise.resolve(image()));
  const decode = vi.fn<ThumbnailDeps['decode']>(() => image());
  const fileSize = vi.fn<ThumbnailDeps['fileSize']>(() => Promise.resolve(1024));
  const readHeader = vi.fn<ThumbnailDeps['readHeader']>(() => Promise.resolve(pngHeader(400, 200)));
  return { osThumbnail, decode, fileSize, readHeader, all: { hasOsThumbnailer: true, osThumbnail, decode, fileSize, readHeader, ...overrides } satisfies ThumbnailDeps };
}

beforeEach(() => {
  vi.useFakeTimers();
});
afterEach(() => {
  vi.useRealTimers();
});

describe('makeThumbnail', () => {
  it('encodes the OS thumbnailer\'s answer as a PNG data URL, scaled to the one size, and clears its timer', async () => {
    const { all, osThumbnail, decode } = deps();
    expect(await makeThumbnail(all, '/in/logo.png', WORKFLOW_THUMBNAIL_SIZE)).toBe(ENCODED);
    expect(osThumbnail).toHaveBeenCalledWith('/in/logo.png', { width: WORKFLOW_THUMBNAIL_SIZE, height: WORKFLOW_THUMBNAIL_SIZE });
    expect(decode).not.toHaveBeenCalled();
    expect(vi.getTimerCount()).toBe(0);
  });

  it('resizes an oversized answer so the longer side is the size, and leaves a smaller one alone', async () => {
    const big = image(400, 200);
    await makeThumbnail(deps({ osThumbnail: () => Promise.resolve(big) }).all, '/in/a.png', 192);
    expect(big.resized).toEqual([{ width: 192, height: 96 }]);
    const small = image(100, 50);
    await makeThumbnail(deps({ osThumbnail: () => Promise.resolve(small) }).all, '/in/a.png', 192);
    expect(small.resized).toEqual([]);
  });

  it('answers null for an empty image from a platform with no fallback for the kind', async () => {
    const { all } = deps({ osThumbnail: () => Promise.resolve(image(1, 1, true)) });
    expect(await makeThumbnail(all, '/in/logo.svg', 192)).toBeNull();
  });

  it('falls back to a plain decode for a small png when the thumbnailer rejects, and for nothing else', async () => {
    const rejecting = deps({ osThumbnail: () => Promise.reject(new Error('no thumbnailer')) });
    expect(await makeThumbnail(rejecting.all, '/in/logo.png', 192)).toBe(ENCODED);
    expect(rejecting.decode).toHaveBeenCalledWith('/in/logo.png');
    expect(await makeThumbnail(rejecting.all, '/in/photo.JPG', 192)).toBe(ENCODED);
    expect(await makeThumbnail(rejecting.all, '/in/logo.svg', 192)).toBeNull();
    expect(await makeThumbnail(rejecting.all, '/in/brief.pdf', 192)).toBeNull();
    expect(rejecting.decode).toHaveBeenCalledTimes(2);
  });

  it('uses the plain decode where there is no OS thumbnailer', async () => {
    const { all, osThumbnail } = deps({ hasOsThumbnailer: false });
    expect(await makeThumbnail(all, '/in/logo.png', 192)).toBe(ENCODED);
    expect(osThumbnail).not.toHaveBeenCalled();
  });

  it('gives up on a thumbnailer that times out, and does not decode that file', async () => {
    const hanging = deps({ osThumbnail: () => new Promise(() => undefined) });
    const pending = makeThumbnail(hanging.all, '/in/huge.png', 192);
    await vi.advanceTimersByTimeAsync(WORKFLOW_THUMBNAIL_TIMEOUT_MS);
    expect(await pending).toBeNull();
    expect(hanging.decode).not.toHaveBeenCalled();
    expect(hanging.fileSize).not.toHaveBeenCalled();
    expect(vi.getTimerCount()).toBe(0);
  });

  it('does not decode a file over the limit, and does decode one at it', async () => {
    const rejecting = { osThumbnail: () => Promise.reject(new Error('no')) };
    const over = deps({ ...rejecting, fileSize: () => Promise.resolve(WORKFLOW_THUMBNAIL_FALLBACK_MAX_BYTES + 1) });
    expect(await makeThumbnail(over.all, '/in/photo.png', 192)).toBeNull();
    expect(over.decode).not.toHaveBeenCalled();
    const at = deps({ ...rejecting, fileSize: () => Promise.resolve(WORKFLOW_THUMBNAIL_FALLBACK_MAX_BYTES) });
    expect(await makeThumbnail(at.all, '/in/photo.png', 192)).toBe(ENCODED);
  });

  it('answers null when the size or the decode throws', async () => {
    const rejecting = { osThumbnail: () => Promise.reject(new Error('no')) };
    expect(await makeThumbnail(deps({ ...rejecting, fileSize: () => Promise.reject(new Error('gone')) }).all, '/in/a.png', 192)).toBeNull();
    expect(
      await makeThumbnail(
        deps({
          ...rejecting,
          decode: () => {
            throw new Error('corrupt');
          },
        }).all,
        '/in/a.png',
        192,
      ),
    ).toBeNull();
  });
});

describe('the decode bomb guard', () => {
  const rejecting = { osThumbnail: () => Promise.reject(new Error('no')) };

  it('reads the size of a PNG and of a JPEG from the header', () => {
    expect(imageDimensions(pngHeader(400, 200))).toEqual({ width: 400, height: 200 });
    expect(imageDimensions(jpegHeader(640, 480))).toEqual({ width: 640, height: 480 });
  });

  it('reads nothing from a truncated header or a file that is not an image', () => {
    expect(imageDimensions(pngHeader(1, 1).subarray(0, 20))).toBeNull();
    expect(imageDimensions(jpegHeader(1, 1).subarray(0, 12))).toBeNull();
    expect(imageDimensions(Buffer.from('<svg xmlns="http://www.w3.org/2000/svg"/>'))).toBeNull();
    expect(imageDimensions(Buffer.alloc(0))).toBeNull();
  });

  it('decodes a normal PNG and JPEG', async () => {
    const png = deps({ ...rejecting });
    expect(await makeThumbnail(png.all, '/in/a.png', 192)).toBe(ENCODED);
    const jpeg = deps({ ...rejecting, readHeader: () => Promise.resolve(jpegHeader(4000, 3000)) });
    expect(await makeThumbnail(jpeg.all, '/in/a.jpg', 192)).toBe(ENCODED);
  });

  it('refuses a PNG that claims 40000 x 40000 without decoding it, and the limit exactly', async () => {
    const bomb = deps({ ...rejecting, readHeader: () => Promise.resolve(pngHeader(40_000, 40_000)) });
    expect(await makeThumbnail(bomb.all, '/in/a.png', 192)).toBeNull();
    expect(bomb.decode).not.toHaveBeenCalled();
    const over = deps({ ...rejecting, readHeader: () => Promise.resolve(pngHeader(WORKFLOW_THUMBNAIL_FALLBACK_MAX_PIXELS + 1, 1)) });
    expect(await makeThumbnail(over.all, '/in/a.png', 192)).toBeNull();
    const at = deps({ ...rejecting, readHeader: () => Promise.resolve(pngHeader(WORKFLOW_THUMBNAIL_FALLBACK_MAX_PIXELS, 1)) });
    expect(await makeThumbnail(at.all, '/in/a.png', 192)).toBe(ENCODED);
  });

  it('refuses a JPEG bomb, a truncated header and a non-image named .png', async () => {
    for (const header of [jpegHeader(60_000, 60_000), pngHeader(1, 1).subarray(0, 10), Buffer.from('not an image at all, just text')]) {
      const one = deps({ ...rejecting, readHeader: () => Promise.resolve(header) });
      expect(await makeThumbnail(one.all, '/in/a.jpg', 192)).toBeNull();
      expect(one.decode).not.toHaveBeenCalled();
    }
  });
});
