/**
 * The preview of an HTML document a workflow wrote (ADR-0073).
 *
 * That page was written by an unattended AI session reading untrusted client files, so it never
 * goes to the user's browser, where it would run with JavaScript and the network. It opens in a
 * window this app owns: sandboxed, no preload, a throwaway in-memory session, and a request
 * filter that cancels everything except the project's own files. The file's own scripts may
 * run; there is nothing for them to reach.
 *
 * `isPreviewRequestAllowed` is pure, so every pitfall is a unit test; `openWorkflowPreview` is
 * the Electron half and is injected into `workflowIpc.ts`, which keeps that file testable.
 */

import { randomUUID } from 'node:crypto';
import { realpath } from 'node:fs/promises';
import { basename, isAbsolute, relative, sep } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

import { BrowserWindow, session, type Session, type WebContents } from 'electron';

import { currentMainTranslator } from './mainTranslator.js';
import { windowWebPreferences } from './security.js';

/**
 * Whether the preview may load `url`: a `data:` URL, a `blob:` URL the page made for itself, or
 * a `file:` URL that lands strictly inside `projectRoot` once resolved through `realpath` (so
 * `..` and a symlink that leads out are judged by where they end). Anything else, `http:` and
 * `https:` included, is cancelled. `projectRoot` is a real path.
 */
export async function isPreviewRequestAllowed(url: string, projectRoot: string): Promise<boolean> {
  let parsed: URL;
  try {
    parsed = new URL(url);
  } catch {
    return false;
  }
  if (parsed.protocol === 'data:') return true;
  // A page's own blob has an opaque or file origin; `blob:https://…` would be a remote one.
  if (parsed.protocol === 'blob:') return /^blob:(?:file:|null\/)/.test(url);
  if (parsed.protocol !== 'file:') return false;
  let path: string;
  try {
    path = fileURLToPath(parsed);
  } catch {
    return false;
  }
  const real = await realpath(path).catch(() => null);
  if (real === null) return false;
  const rel = relative(projectRoot, real);
  return rel !== '' && rel !== '..' && !rel.startsWith(`..${sep}`) && !isAbsolute(rel);
}

/**
 * A proxy nothing listens on (the discard port on loopback). Every request the page makes
 * outside `file:` and `data:` has to go through it, so the ones `onBeforeRequest` never sees
 * (DNS prefetch, preconnect, WebRTC's STUN and TURN) have nowhere to go and fail. Electron has no
 * session switch for DNS prefetch; with a proxy set, Chromium does not resolve host names itself.
 */
export const PREVIEW_PROXY = Object.freeze({
  proxyRules: 'http://127.0.0.1:9',
  // `<-loopback>` removes Chromium's implicit bypass for localhost, so no address skips the proxy.
  proxyBypassRules: '<-loopback>',
});

/** Sends no UDP except through the proxy, which is dead. */
export const PREVIEW_WEBRTC_POLICY = 'disable_non_proxied_udp';

export type PreviewSession = Pick<Session, 'setProxy' | 'setPermissionRequestHandler' | 'setPermissionCheckHandler' | 'on'> & {
  readonly webRequest: Pick<Session['webRequest'], 'onBeforeRequest'>;
};
export type PreviewContents = Pick<WebContents, 'setWebRTCIPHandlingPolicy' | 'setWindowOpenHandler' | 'on' | 'loadURL'>;

/**
 * Configures a preview's session and contents, then loads the file. The order is the point: the
 * dead proxy is in place (awaited) and the WebRTC policy set before the first byte of the page
 * is requested, so nothing the page does can run ahead of them. JavaScript stays on: the pages
 * this shows are interactive, and with the network closed there is nothing for a script to reach.
 */
export async function preparePreview(preview: PreviewSession, contents: PreviewContents, file: string, projectRoot: string): Promise<void> {
  await preview.setProxy({ ...PREVIEW_PROXY });
  contents.setWebRTCIPHandlingPolicy(PREVIEW_WEBRTC_POLICY);
  preview.webRequest.onBeforeRequest((details, callback) => {
    void isPreviewRequestAllowed(details.url, projectRoot).then((allowed) => callback({ cancel: !allowed }));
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

/** Opens `file` (a real path inside `projectRoot`) in a preview window. Returns nothing: the window is the user's. */
export function openWorkflowPreview(file: string, projectRoot: string, packaged: boolean): void {
  // No `persist:` prefix: the partition lives in memory and is gone with the window.
  const preview = session.fromPartition(`workflow-preview-${randomUUID()}`);
  const window = new BrowserWindow({
    width: 1100,
    height: 800,
    title: currentMainTranslator()('dialog.preview.title', { name: basename(file) }),
    autoHideMenuBar: true,
    // The same flags as every window, no preload, and the throwaway session.
    webPreferences: { ...windowWebPreferences(packaged), session: preview },
  });
  window.removeMenu();
  // A window that could not be made safe is closed, not shown with a page in it.
  preparePreview(preview, window.webContents, file, projectRoot).catch(() => {
    if (!window.isDestroyed()) window.destroy();
  });
}
