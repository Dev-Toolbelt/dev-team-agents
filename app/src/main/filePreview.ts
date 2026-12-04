/**
 * The app's own preview window for one file: an image, an audio file or a PDF.
 *
 * The file is one the user chose, or one a workflow wrote, and it is shown by Chromium's own
 * viewers in a window this app owns: sandboxed, no preload, a throwaway in-memory session, a dead
 * proxy and a request filter that lets through that one file and nothing else on disk or on the
 * network. An SVG's own script may run there; there is nothing for it to reach. Any other kind of
 * file is not shown here at all: the caller hands it to the operating system instead
 * (`filePreviewKind` in `shared/fileKinds.ts` decides).
 *
 * The same shape as `workflowPreview.ts`, which shows a generated HTML page; this one is not tied
 * to a workflow, so any screen that holds a file in the main process can use it.
 * `isFilePreviewRequestAllowed` is pure, so every pitfall is a unit test.
 */

import { randomUUID } from 'node:crypto';
import { basename } from 'node:path';
import { pathToFileURL } from 'node:url';

import { BrowserWindow, session } from 'electron';

import type { FilePreviewKind } from '../shared/fileKinds.js';
import { currentMainTranslator } from './mainTranslator.js';
import { windowWebPreferences } from './security.js';
import { PREVIEW_PROXY, PREVIEW_WEBRTC_POLICY, type PreviewContents, type PreviewSession } from './workflowPreview.js';

/**
 * Chromium's built-in PDF viewer is an internal extension page that loads its own scripts and
 * styles from these two origins. Both are part of the browser, not of the file or the network.
 */
const PDF_VIEWER_ORIGINS = ['chrome-extension://mhjfbmdgcfjbbpaeojofohoefgiehjai/', 'chrome://resources/'] as const;

/**
 * Whether the preview of `file` (a real path) may load `url`: the file itself, a `data:` URL, a
 * `blob:` URL the viewer made for itself and, for a PDF only, the built-in viewer's own pages.
 * No other file and no network address.
 */
export function isFilePreviewRequestAllowed(url: string, file: string, kind: FilePreviewKind): boolean {
  let parsed: URL;
  try {
    parsed = new URL(url);
  } catch {
    return false;
  }
  if (parsed.protocol === 'data:') return true;
  if (parsed.protocol === 'blob:') return /^blob:(?:file:|null\/|chrome-extension:\/\/mhjfbmdgcfjbbpaeojofohoefgiehjai\/)/.test(url);
  if (kind === 'pdf' && PDF_VIEWER_ORIGINS.some((origin) => url.startsWith(origin))) return true;
  if (parsed.protocol !== 'file:') return false;
  parsed.hash = '';
  parsed.search = '';
  return parsed.href === pathToFileURL(file).href;
}

/**
 * Configures a preview's session and contents, then loads the file. The dead proxy is in place
 * (awaited) and the WebRTC policy set before the first byte is requested.
 */
export async function prepareFilePreview(preview: PreviewSession, contents: PreviewContents, file: string, kind: FilePreviewKind): Promise<void> {
  await preview.setProxy({ ...PREVIEW_PROXY });
  contents.setWebRTCIPHandlingPolicy(PREVIEW_WEBRTC_POLICY);
  preview.webRequest.onBeforeRequest((details, callback) => {
    callback({ cancel: !isFilePreviewRequestAllowed(details.url, file, kind) });
  });
  preview.setPermissionRequestHandler((_contents, _permission, callback) => callback(false));
  preview.setPermissionCheckHandler(() => false);
  preview.on('will-download', (event) => event.preventDefault());

  const target = pathToFileURL(file).href;
  contents.setWindowOpenHandler(() => ({ action: 'deny' }));
  contents.on('will-navigate', (event, url) => {
    if (url.split('#')[0] !== target) event.preventDefault();
  });
  contents.on('will-attach-webview', (event) => event.preventDefault());
  await contents.loadURL(target);
}

/**
 * The web preferences of a preview window: the same flags as every window of the app, and one
 * more for a PDF alone. Chromium's PDF viewer is a plugin, so `plugins` is on in a PDF preview and
 * in no other window; the request filter above is what bounds it there. Pure, so a test pins it.
 */
export function filePreviewWebPreferences(kind: FilePreviewKind, packaged: boolean): ReturnType<typeof windowWebPreferences> & { readonly plugins?: true } {
  return { ...windowWebPreferences(packaged), ...(kind === 'pdf' ? { plugins: true as const } : {}) };
}

/** Opens `file` (a real path the caller has already checked) in a preview window of its own. */
export function openFilePreview(file: string, kind: FilePreviewKind, packaged: boolean): void {
  // No `persist:` prefix: the partition lives in memory and is gone with the window.
  const preview = session.fromPartition(`file-preview-${randomUUID()}`);
  const window = new BrowserWindow({
    width: kind === 'audio' ? 520 : 1000,
    height: kind === 'audio' ? 220 : 760,
    title: currentMainTranslator()('dialog.preview.title', { name: basename(file) }),
    autoHideMenuBar: true,
    // The same flags as every window, no preload, and the throwaway session.
    webPreferences: { ...filePreviewWebPreferences(kind, packaged), session: preview },
  });
  window.removeMenu();
  // A window that could not be made safe is closed, not shown with a file in it.
  prepareFilePreview(preview, window.webContents, file, kind).catch(() => {
    if (!window.isDestroyed()) window.destroy();
  });
}
