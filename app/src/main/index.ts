/**
 * The main process. Creates one window, hardens it, and registers the IPC handlers.
 *
 * CommonJS. The deciding constraint is the preload: a sandboxed preload script is loaded
 * as CommonJS, which is the price of `sandbox: true` and worth paying. Compiling main and
 * preload to the same module system keeps a `require()`-of-ESM boundary out of the app for
 * the sake of one shared constants module; the renderer is bundled by Vite either way.
 */

import { existsSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { pathToFileURL } from 'node:url';

import { BrowserWindow, Menu, Notification, Tray, app, clipboard, dialog, ipcMain, nativeImage, powerSaveBlocker, screen, session, shell, webContents, type IpcMainInvokeEvent } from 'electron';
import { autoUpdater } from 'electron-updater';

import { APP_ID, DISPLAY_NAME, type AboutFacts } from './about.js';
import { AboutWindow } from './aboutWindow.js';
import { AppUpdateService } from './appUpdater.js';
import type { IntegratedUpdateCoordinator} from './integratedUpdateCoordinator.js';
import { type IntegratedUpdatePlan } from './integratedUpdateCoordinator.js';
import { createIntegratedUpdateRuntime, managedChannel, preflightRestriction, type IntegratedUpdateRuntime } from './integratedUpdateRuntime.js';
import { UPDATE_CHANNELS, type IntegratedUpdateSnapshot } from '../shared/update.js';
import { CLI_UPDATE_PUBLIC_KEY, WINDOWS_CLI_SIGNER_SUBJECT } from './updateTrustKey.js';
import { compareSemver } from './integratedUpdateSecurity.js';
import { installAfterSafeShutdown } from './updateInstall.js';
import { hasPendingWrites, settleInFlight, terminateInFlight } from '../cli/invoke.js';
import { GATED_COMMANDS, ackNotification, checkForUpdate, collectOldVersions, listProjects, listTasks, projectMetrics, taskGraph, watchNotifications, watchTasks } from '../cli/operations.js';
import { CliUpdateInstaller, installLocalCliArchive, runWindowsNsisInstaller, upgradeHomebrewCli, verifyWindowsAuthenticode } from './cliUpdateInstaller.js';
import { registerIpc } from './ipc.js';
import { createSecretClipboard, settleSecretClipboard } from './secretClipboard.js';
import { installCli, runBrewProcess, runInstallerProcess } from './cliInstaller.js';
import { parseProjectMetricsRequest } from './projectMetricsRequest.js';
import { launchInTerminal, startDetached } from './firstTaskLauncher.js';
import { runMachineFix } from './machineFix.js';
import { windowSize } from './windowSize.js';
import { hardenContents, hardenSession, isTrustedSender, mayOpenAboutLink, resolveDevServer, trustedHandler, windowWebPreferences, type RendererTarget } from './security.js';
import { createFileLog, describeError, type FileLog } from './logFile.js';
import { CODE_SIGNED } from './build-info.js';
import { NotificationCenter, type NativeNotice } from './notifications.js';
import { nativeNotificationOptions } from './nativeNotification.js';
import { registerAppLanguageIpc } from './appLanguageIpc.js';
import { registerNavigationIpc } from './navigationIpc.js';
import { registerNotificationIpc } from './notificationIpc.js';
import { registerProjectIconIpc } from './projectIconIpc.js';
import { KeepAwakeController, registerKeepAwakeIpc, releaseKeepAwakeOnAppQuit, releaseKeepAwakeOnSessionEnd } from './keepAwake.js';
import { TaskBoard, saveBoardSettings } from './taskBoard.js';
import { registerTaskBoardIpc } from './taskBoardIpc.js';
import { TaskGraphRunner } from './taskGraph.js';
import { registerTaskGraphIpc } from './taskGraphIpc.js';
import { CLARIFY_ANSWERS_DIR } from './clarifyAnswers.js';
import { registerWorkflowIpc } from './workflowIpc.js';
import { openFilePreview } from './filePreview.js';
import { openWorkflowPreview } from './workflowPreview.js';
import { createWorkflowThumbnail } from './workflowThumbnail.js';
import { quitDialogSpec, type WorkflowQueue } from './workflowQueue.js';
import { WorkflowSupervisor } from './workflowSupervisor.js';
import { StoreGcScheduler, readStoreGcLastRun, writeStoreGcLastRun } from './storeGc.js';
import { loginItemOptions, loginItemState, shouldHideOnClose, trayTitle, trayTooltip } from './background.js';
import { currentMainTranslator, mainTranslator } from './mainTranslator.js';
import { applicationMenuTemplate, trayMenuTemplate } from './menuTemplates.js';
import { holdQuitForWrites } from './quitWrites.js';
import { hasPendingSettingsWrites,readSettings, settleSettingsWrites, writeAutomaticUpdates, writeBoardSettings, writeOpenAtLogin } from './settings.js';
import { CHANNELS, CREDENTIALS_CLIPBOARD_CLEAR_SECONDS, type AppIntent, type BackgroundSettings, type CliResolution, type NotificationFeed, type ProjectId } from '../shared/api.js';
import { ABOUT_CHANNELS, type AboutFactsView, type AboutLinkKind } from '../shared/about.js';

/**
 * Set by `npm run dev:app` to the Vite dev server's origin. Absent — and ignored even when
 * set — in a packaged build, which is what puts the app on the production CSP and the
 * bundle-only request filter. See `resolveDevServer`.
 */
const DEV_SERVER = resolveDevServer(process.env['DEVTEAM_APP_DEV_SERVER'], app.isPackaged);

/** `dist/node/main/index.js` → `dist/renderer`. */
const RENDERER_INDEX = join(__dirname, '..', '..', 'renderer', 'index.html');

/** The one place the renderer may be, for navigation, requests and IPC senders alike. */
const RENDERER_TARGET: RendererTarget = {
  indexUrl: pathToFileURL(RENDERER_INDEX).toString(),
  bundleDir: dirname(RENDERER_INDEX),
  devServerOrigin: DEV_SERVER,
};
const ABOUT_INDEX = join(dirname(RENDERER_INDEX), 'about.html');
const ABOUT_TARGET: RendererTarget = {
  indexUrl: pathToFileURL(ABOUT_INDEX).toString(),
  bundleDir: dirname(RENDERER_INDEX),
  devServerOrigin: DEV_SERVER,
};
const ABOUT_PRELOAD = join(__dirname, '..', '..', 'preload', 'about.js');

// ── diagnostics ───────────────────────────────────────────────────────────────

let fileLog: FileLog | null = null;
/** Set once `app.setName` has run; `getPath('logs')` read before that names the wrong directory. */
let logDirectoryFinal = false;

/**
 * stderr, and the log file under `app.getPath('logs')`. The file is created on first use
 * rather than at module load because the `logs` directory is derived from the app name,
 * which is set further down. Never throws: it is called from crash handlers.
 */
function log(message: string): void {
  try {
    process.stderr.write(`dev-team-agents: ${message}\n`);
  } catch {
    // A closed stderr (a packaged GUI launch) is the normal case, not a failure.
  }
  try {
    if (!logDirectoryFinal) return;
    fileLog ??= createFileLog(app.getPath('logs'));
    fileLog.write(message);
  } catch {
    // `getPath` can throw before the app is ready on some platforms; the line is lost, not the app.
  }
}

// Registered at module scope so it also covers the window before `whenReady`. Not
// swallowed: each is written down. Electron's own default for an uncaught main-process
// exception is a dialog and a process that keeps running; a tray app that must outlive its
// window keeps that behaviour, so these handlers record and do not exit.
process.on('uncaughtException', (error) => log(`uncaught exception: ${describeError(error)}`));
process.on('unhandledRejection', (reason) => log(`unhandled rejection: ${describeError(reason)}`));
app.on('render-process-gone', (_event, _contents, details) => {
  log(`renderer process gone: ${details.reason} (exit ${details.exitCode})`);
});
app.on('child-process-gone', (_event, details) => {
  log(`${details.type} process gone: ${details.reason} (exit ${details.exitCode})`);
});
// `dist/node/main` -> `dist/preload/index.js`. Bundled, not tsc-compiled: see
// `vite.preload.config.mts` for why a sandboxed preload has to be one self-contained file.
const PRELOAD = join(__dirname, '..', '..', 'preload', 'index.js');

/**
 * The brand icon, for development only.
 *
 * A packaged build takes its icon from the bundle electron-builder assembles, so this is
 * `null` there and nothing below runs. Unpackaged, `electron .` launches the stock
 * Electron binary, which carries Electron's own icon — so the app showed the default
 * atom in the dock and in the task switcher for every contributor who ran it, while the
 * header two centimetres below showed the brand. Set here rather than left alone,
 * because "how the app looks when you run it" is the thing this build exists to try.
 *
 * `dist/node/main` → `app/build/icon.png`, which only resolves in a checkout. That is the
 * same condition as `!app.isPackaged`, but the `existsSync` is kept anyway: a missing
 * icon must never be the reason a window fails to open.
 */
function developmentIconPath(): string | null {
  if (app.isPackaged) return null;
  const file = join(__dirname, '..', '..', '..', 'build', 'icon.png');
  return existsSync(file) ? file : null;
}

function developmentIcon(): Electron.NativeImage | null {
  const file = developmentIconPath();
  if (file === null) return null;
  const image = nativeImage.createFromPath(file);
  return image.isEmpty() ? null : image;
}

/**
 * The application menu, built from the catalog (`menuTemplates.ts`) and rebuilt when the app
 * language changes. The OS-supplied items stay roles; see the template for what is added.
 */
function installMenu(): void {
  Menu.setApplicationMenu(
    Menu.buildFromTemplate(
      applicationMenuTemplate(currentMainTranslator(), {
        platform: process.platform,
        appName: DISPLAY_NAME,
        onAbout: () => aboutWindow?.open(),
      }),
    ),
  );
}

/** Rebuilds what the app language shows natively; a failure is logged and never reaches the language change. */
function rebuildNativeMenus(): void {
  try {
    installMenu();
    refreshTray(lastTrayFeed ?? center?.snapshot() ?? EMPTY_FEED);
  } catch (error) {
    process.stderr.write(`dev-team-agents: native menus were not rebuilt: ${String(error)}\n`);
  }
}

// ── background mode (phase 2) ─────────────────────────────────────────────────

/** Set once a real quit starts; until then, closing the window only hides it. */
let quitting = false;
const keepAwake = new KeepAwakeController(powerSaveBlocker);
releaseKeepAwakeOnAppQuit(app, keepAwake);
let mainWindow: BrowserWindow | null = null;
let tray: Tray | null = null;
let center: NotificationCenter | null = null;
let board: TaskBoard | null = null;
let graphs: TaskGraphRunner | null = null;
let workflows: WorkflowSupervisor | null = null;
/** The run queue (ADR-0094): dropped on quit, read by the quit confirmation. */
let workflowQueue: WorkflowQueue | null = null;
/** Stops the tools' pre-run checks that are still running (ADR-0120). */
let stopClarifyChecks: (() => void) | null = null;
/** Set once the user confirmed the quit that lists their runs; the next `before-quit` passes straight through. */
let quitConfirmed = false;
/** A quit confirmation is on screen: a second quit request does not stack another. */
let quitPrompting = false;
/** Removes unused core versions in the background (ADR-0076). */
let storeGc: StoreGcScheduler | null = null;
let aboutWindow: AboutWindow | null = null;
let appUpdater: AppUpdateService | null = null;
let integratedUpdater: IntegratedUpdateCoordinator | null = null;
let integratedRuntime: IntegratedUpdateRuntime | null = null;
let aboutResolution: CliResolution | null = null;
let updateInstallRequested = false;
let creatingAboutWindow = false;
/** The window is created hidden on a login launch: the user did not open the app. */
let startHidden = false;
/** A project a notification asked to show, delivered once the renderer can hear it. */
let pendingProject: ProjectId | null = null;
/**
 * Whether the renderer has subscribed to `openProject`. `did-finish-load` can fire before
 * React's effect subscribes, and a push sent then is lost — so until the renderer says it
 * listens (by taking the pending project), the project waits here instead of being sent.
 */
let rendererListening = false;
/** An action a notification click asked for (ADR-0078), held by the same handshake as `pendingProject`. */
let pendingIntent: AppIntent | null = null;
/** Whether the renderer has subscribed to `appIntent`, by taking the pending intent. */
let intentListening = false;
/**
 * Live notifications. Electron drops a notification's click handler when the object is
 * garbage-collected, so a click on a banner still on screen would do nothing; each is
 * held until it is closed.
 */
const liveNotices = new Set<Notification>();

/** The tray icon: shipped via `extraResources` when packaged, read from build/ in development. */
function trayIconPath(): string | null {
  const file = app.isPackaged
    ? join(process.resourcesPath, 'tray', 'tray.png')
    : join(__dirname, '..', '..', '..', 'build', 'tray', 'tray.png');
  return existsSync(file) ? file : null;
}

function showWindow(projectId?: ProjectId): void {
  if (mainWindow === null || mainWindow.isDestroyed()) mainWindow = createWindow();
  if (process.platform === 'darwin') void app.dock?.show();
  startHidden = false;
  mainWindow.show();
  mainWindow.focus();
  if (projectId !== undefined) {
    pendingProject = projectId;
    deliverPendingProject();
  }
}

function deliverPendingProject(): void {
  if (pendingProject === null || mainWindow === null || !rendererListening) return;
  mainWindow.webContents.send(CHANNELS.openProject, pendingProject);
  pendingProject = null;
}

/** Show the window and hand it a notification's action: the update banner, or a project's health check. */
function openIntent(intent: AppIntent): void {
  showWindow();
  pendingIntent = intent;
  deliverPendingIntent();
}

function deliverPendingIntent(): void {
  if (pendingIntent === null || mainWindow === null || !intentListening) return;
  mainWindow.webContents.send(CHANNELS.appIntent, pendingIntent);
  pendingIntent = null;
}

/** The intent half of the handshake: the renderer listens now, and takes what was waiting. */
function takePendingIntent(): AppIntent | null {
  intentListening = true;
  const intent = pendingIntent;
  pendingIntent = null;
  return intent;
}

/** The renderer's half of the handshake: it listens now, and takes what was waiting. */
function takePendingProject(): ProjectId | null {
  rendererListening = true;
  const projectId = pendingProject;
  pendingProject = null;
  return projectId;
}

/** How long quitting waits for in-flight CLI writes before giving up on them. */
const WRITE_SETTLE_MS = 5_000;
/** ADR-0046: where a copied credentials secret goes, cleared after a while and on quit. */
const secretClipboard = createSecretClipboard(clipboard, CREDENTIALS_CLIPBOARD_CLEAR_SECONDS * 1000);
/** How long quitting waits for that clipboard to be cleared. */
const CLIPBOARD_SETTLE_MS = 1_000;
let writesSettled = false;
let clipboardSettled = false;

function quitForReal(): void {
  quitting = true;
  app.quit();
}

/**
 * The quit confirmation (spec S26). Asked only when a run is running, waiting on an approval or queued; confirming stops
 * the running ones (the CLI is told `app-quit`) and drops the queue, and the other button keeps everything as it was.
 */
async function confirmQuit(): Promise<boolean> {
  const live = workflows?.liveRuns() ?? [];
  const queued = workflowQueue?.list() ?? [];
  const spec = quitDialogSpec(live, queued, await mainTranslator());
  const parent = BrowserWindow.getFocusedWindow() ?? mainWindow;
  const options = { ...spec, buttons: [...spec.buttons] };
  const { response } = parent !== null && !parent.isDestroyed() && parent.isVisible()
    ? await dialog.showMessageBox(parent, options)
    : await dialog.showMessageBox(options);
  return response === 0;
}

function hasRunsToLose(): boolean {
  return (workflows?.liveRuns().length ?? 0) > 0 || (workflowQueue?.size() ?? 0) > 0;
}

function disposeForQuit(): void {
  center?.dispose();
  board?.dispose();
  graphs?.dispose();
  storeGc?.stop();
}

function aboutLink(kind: AboutLinkKind): string | null {
  if (kind === 'acknowledgments') return 'https://github.com/Dev-Toolbelt/dev-team-agents/graphs/contributors';
  if (kind === 'privacy') return 'https://github.com/Dev-Toolbelt/dev-team-agents/blob/main/PRIVACY.md';
  if (kind !== 'release') return null;
  const url = appUpdater?.releaseLink() ?? 'https://github.com/Dev-Toolbelt/dev-team-agents/releases';
  const parsed = new URL(url);
  if (parsed.protocol !== 'https:' || parsed.hostname !== 'github.com' || parsed.username !== '' || parsed.password !== '' || parsed.port !== '' || parsed.search !== '' || parsed.hash !== '') return null;
  const base = '/Dev-Toolbelt/dev-team-agents/releases';
  return parsed.pathname === base || /^\/Dev-Toolbelt\/dev-team-agents\/releases\/tag\/app-v\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?$/.test(parsed.pathname) ? parsed.toString() : null;
}

const EMPTY_FEED: NotificationFeed = { status: 'starting', detail: null, items: [], unread: 0, paused: false };
/** The feed the tray last showed, so a language change can redraw it without waiting for a new one. */
let lastTrayFeed: NotificationFeed | null = null;

function refreshTray(feed: NotificationFeed): void {
  lastTrayFeed = feed;
  if (tray === null) return;
  const t = currentMainTranslator();
  tray.setToolTip(trayTooltip(DISPLAY_NAME, feed.unread, feed.paused, t));
  if (process.platform === 'darwin') tray.setTitle(trayTitle(feed.unread));
  tray.setContextMenu(
    Menu.buildFromTemplate(
      trayMenuTemplate(t, feed, {
        appName: DISPLAY_NAME,
        onOpen: () => showWindow(),
        onOpenProject: (projectId) => showWindow(projectId),
        onPause: (paused) => center?.setPaused(paused),
        onQuit: quitForReal,
      }),
    ),
  );
}

function createTray(): void {
  const path = trayIconPath();
  // No icon means no tray rather than an invisible one: an empty tray image is a click
  // target the user cannot see. Then macOS still hides on close (the Dock brings it
  // back), and elsewhere closing the window quits — see `shouldHideOnClose`.
  if (path === null) return;
  tray = new Tray(nativeImage.createFromPath(path));
  tray.on('click', () => {
    // macOS opens the menu on click by convention; Windows shows the app.
    if (process.platform !== 'darwin') showWindow();
  });
  refreshTray(center?.snapshot() ?? EMPTY_FEED);
}

function showNative(notice: NativeNotice): void {
  const notification = new Notification(nativeNotificationOptions({
    platform: process.platform,
    title: notice.title,
    body: notice.body,
    persistent: notice.persistent,
    dismissLabel: currentMainTranslator()('shell.dialog.close'),
  }));
  liveNotices.add(notification);
  notification.on('click', () => {
    liveNotices.delete(notification);
    notice.onClick();
  });
  notification.on('close', () => liveNotices.delete(notification));
  notification.show();
}

async function currentBackgroundSettings(): Promise<BackgroundSettings> {
  const chosen = (await readSettings(app.getPath('userData'))).openAtLogin;
  const os = app.getLoginItemSettings(loginItemOptions(process.platform));
  return loginItemState(chosen, os, process.platform, app.isPackaged, await mainTranslator());
}

async function setOpenAtLogin(enabled: boolean): Promise<BackgroundSettings> {
  await writeOpenAtLogin(app.getPath('userData'), enabled);
  if (app.isPackaged) {
    // The same options `currentBackgroundSettings` reads with — see `loginItemOptions`.
    app.setLoginItemSettings({ openAtLogin: enabled, ...loginItemOptions(process.platform) });
  }
  return currentBackgroundSettings();
}

function launchedAtLogin(): boolean {
  if (process.argv.includes('--hidden')) return true;
  if (process.platform === 'darwin' && app.isPackaged) {
    return app.getLoginItemSettings().wasOpenedAtLogin === true;
  }
  return false;
}

function createWindow(): BrowserWindow {
  const icon = developmentIcon();
  const window = new BrowserWindow({
    ...windowSize(screen.getPrimaryDisplay().workAreaSize),
    center: true,
    // macOS convention: the traffic lights sit over the app's own header row.
    titleBarStyle: process.platform === 'darwin' ? 'hiddenInset' : 'default',
    title: DISPLAY_NAME,
    backgroundColor: '#1c1c1e',
    // Windows and Linux read the window's own icon; macOS ignores it entirely and takes
    // the dock's, which is set once in the ready handler instead.
    ...(icon !== null && process.platform !== 'darwin' ? { icon } : {}),
    show: false,
    // The flags themselves live in `main/security.ts` as `WINDOW_WEB_PREFERENCES` (via `windowWebPreferences`), so a
    // test can assert the real object instead of this file's source text.
    webPreferences: { preload: PRELOAD, ...windowWebPreferences(app.isPackaged) },
  });

  hardenContents(window.webContents, RENDERER_TARGET);
  window.once('ready-to-show', () => {
    if (!startHidden) window.show();
  });
  // A (re)load drops the renderer's listeners; it says it listens again once React has
  // subscribed, by taking the pending project (and, for intents, the pending intent).
  window.webContents.on('did-start-loading', () => {
    rendererListening = false;
    intentListening = false;
  });
  window.webContents.on('did-finish-load', () => {
    if (center !== null) window.webContents.send(CHANNELS.notificationFeedChanged, center.snapshot());
    if (board !== null) window.webContents.send(CHANNELS.taskBoardChanged, board.snapshot());
  });
  // Windows logoff and shutdown do not always emit `before-quit`; without this the
  // `preventDefault` below would hold the session open for a hidden window.
  releaseKeepAwakeOnSessionEnd(window, keepAwake);
  window.on('session-end', () => {
    quitting = true;
  });
  // Closing hides: the notification stream lives in this process and must outlive the
  // window. Only a real quit (tray Quit, ⌘Q, logout) lets the window close — or having
  // no tray to come back through (see `shouldHideOnClose`).
  window.on('close', (event) => {
    if (!shouldHideOnClose(quitting, tray !== null, process.platform)) return;
    event.preventDefault();
    window.hide();
    // No window, no Dock icon: the menu bar is where the app lives while hidden.
    if (process.platform === 'darwin' && tray !== null) app.dock?.hide();
  });

  if (DEV_SERVER !== null) void window.loadURL(DEV_SERVER);
  else void window.loadURL(RENDERER_TARGET.indexUrl);

  return window;
}

// Electron's own hardening switch: process-level sandbox for every renderer, not only
// the ones whose `webPreferences` say so.
app.enableSandbox();

/**
 * The app's own directory, which must not be the CLI's store.
 *
 * Electron derives `userData` from the app's name, and an app named `dev-team-agents` —
 * the same string as `paths.py`'s `APP_NAME` — resolves the default `userData` to exactly
 * the store root: `~/Library/Application
 * Support/dev-team-agents` on macOS, holding the CLI's own `core/` and `data/`, and the
 * equivalent collision under `%APPDATA%` on Windows. Left alone, this app would write its
 * `settings.json` and its schema declaration *inside the user's store* — a second writer in
 * a tree ADR-0011 makes the single source of truth, and, since the same directory is now
 * every invocation's `cwd` and `--path`, one the CLI would also be asked about.
 *
 * Set before `whenReady`, because every later `getPath('userData')` reads the value cached
 * here. A literal, not derived from `app.getName()`: the display name is now `Dev Team
 * Agents`, and a derived path would have moved with it. `-app` is the same distinction
 * `packaging/` already draws between the formula and the cask.
 */
app.setPath('userData', join(app.getPath('appData'), 'dev-team-agents-app'));

// After `userData` is pinned, never before: the path above used to be derived from
// `app.getName()`, and renaming the app first would have moved every saved setting —
// the project names among them — to a directory nothing reads. The literal keeps the
// directory where it has always been; the name below is display only.
app.setName(DISPLAY_NAME);
// Windows only: the identity a toast is filed under (see `APP_ID`). Before any notification.
if (process.platform === 'win32') app.setAppUserModelId(APP_ID);
logDirectoryFinal = true;

// One instance: a second would run a second `watch` and show every notification twice.
// Launching again while it runs — from the Dock, the Start menu, a shortcut — shows the
// running one instead.
//
// `app.quit()` is asynchronous: the losing instance would otherwise still reach
// `whenReady` below, create a window and a tray, and start a second `watch` — so the
// ready handler is only ever registered by the instance that holds the lock.
const primaryInstance = app.requestSingleInstanceLock();
if (!primaryInstance) {
  app.quit();
} else {
  // Before `ready` there is nothing to show yet, and constructing a `BrowserWindow` then
  // throws; `onReady` creates the window itself and shows it.
  app.on('second-instance', () => {
    if (app.isReady()) showWindow();
  });
  app.on('before-quit', (event) => {
    // A quit that would end runs or drop the queue is asked about first. An update the user chose to install is not: it
    // is its own decision and stops the runs itself below. The prompt resolves into a second quit with the answer kept.
    if (!quitConfirmed && !updateInstallRequested && hasRunsToLose()) {
      event.preventDefault();
      if (quitPrompting) return;
      quitPrompting = true;
      void confirmQuit()
        .then((confirmed) => {
          if (confirmed) {
            quitConfirmed = true;
            quitForReal();
            return;
          }
          quitting = false;
          showWindow();
        })
        .catch(() => {
          quitting = false;
        })
        .finally(() => {
          quitPrompting = false;
        });
      return;
    }
    quitting = true;
    if (updateInstallRequested) {
      updateInstallRequested = false;
      event.preventDefault();
      void installAfterSafeShutdown({
        stopWorkflows: () => {
          workflows?.stopAll();
          stopClarifyChecks?.();
          workflowQueue?.dropAll();
        },
        terminateCancellable: terminateInFlight,
        hasPendingWrites,
        settleWrites: () => settleInFlight(WRITE_SETTLE_MS),
        hasPendingClipboard: () => secretClipboard.hasPending(),
        settleClipboard: () => settleSecretClipboard(secretClipboard, CLIPBOARD_SETTLE_MS),
        install: () => appUpdater?.install().kind === 'restarting',
        onHandoff: disposeForQuit,
        onRejected: () => { integratedUpdater?.releaseAfterRejectedHandoff(); quitting = false; },
      }).finally(() => {
        writesSettled = true;
        clipboardSettled = true;
      });
      return;
    }
    disposeForQuit();
    // Writes `app-quit` and closes each run's stdin; the CLI ends the provider child and the run as `stdin-closed`.
    workflows?.stopAll();
    stopClarifyChecks?.();
    // Nothing waiting survives the quit (ADR-0094 section 16): a restored run would start against a project that may have changed.
    workflowQueue?.dropAll();
    storeGc?.stop();
    // Only cancellable plugin runs are ended; a write (bind, upgrade, prefs, skills...) is
    // never killed mid-write. Quit is held for up to WRITE_SETTLE_MS while writes finish,
    // then resumed. `writesSettled` makes the second `before-quit` pass straight through.
    // A copied secret is cleared off the clipboard the same way (ADR-0046).
    terminateInFlight();
    const holdWrites = !writesSettled && hasPendingWrites();
    const holdClipboard = !clipboardSettled && secretClipboard.hasPending();
    if (!holdWrites && !holdClipboard) return;
    event.preventDefault();
    void Promise.all([
      holdWrites ? settleInFlight(WRITE_SETTLE_MS) : Promise.resolve(),
      holdClipboard ? settleSecretClipboard(secretClipboard, CLIPBOARD_SETTLE_MS) : Promise.resolve(),
    ]).finally(() => {
      if (holdWrites) writesSettled = true;
      clipboardSettled = true;
      app.quit();
    });
  });
  holdQuitForWrites(app, hasPendingSettingsWrites, () => settleSettingsWrites(WRITE_SETTLE_MS));
  void app.whenReady().then(onReady);
}

function onReady(): void {
  if (!CODE_SIGNED && app.isPackaged) {
    // Visible in the console of a packaged build as well as in the UI banner. A packaged
    // app that says nothing about being unsigned is the thing this repository must not
    // produce.
    log('this is an UNSIGNED, UNNOTARISED build. Do not distribute it.');
  }

  // macOS only, and only unpackaged: the dock icon belongs to the running binary, not to
  // the window, so it cannot be set in `createWindow` with the others.
  if (process.platform === 'darwin') {
    const icon = developmentIcon();
    if (icon !== null) app.dock?.setIcon(icon);
  }

  hardenSession(session.defaultSession, RENDERER_TARGET);
  const facts: AboutFacts = {
    appVersion: app.getVersion(),
    electronVersion: process.versions.electron,
    packaged: app.isPackaged,
    codeSigned: CODE_SIGNED,
    mutatingCommandsRun: GATED_COMMANDS.map((command) => command.join(' ')),
  };
  appUpdater = new AppUpdateService({
    isPackaged: app.isPackaged,
    codeSigned: CODE_SIGNED,
    platform: process.platform,
    currentVersion: facts.appVersion,
  }, autoUpdater);
  const aboutFacts = (): AboutFactsView => ({
    ...facts,
    cli: aboutResolution === null
      ? { state: 'unresolved', path: null, source: null, storeVersion: null, jsonContract: null }
      : aboutResolution.found
        ? { state: 'found', path: aboutResolution.cli.path, source: aboutResolution.cli.source, storeVersion: aboutResolution.cli.storeVersion, jsonContract: aboutResolution.cli.jsonContract }
        : { state: 'missing', path: null, source: null, storeVersion: null, jsonContract: null },
  });
  aboutWindow = new AboutWindow({
    createWindow: (options) => {
      creatingAboutWindow = true;
      try { return new BrowserWindow(options); } finally { creatingAboutWindow = false; }
    },
    harden: hardenContents,
    target: ABOUT_TARGET,
    preload: ABOUT_PRELOAD,
    indexUrl: DEV_SERVER === null ? ABOUT_TARGET.indexUrl : new URL('/about.html', DEV_SERVER).toString(),
    packaged: app.isPackaged,
    check: () => appUpdater!.check(),
    translate: currentMainTranslator,
  });
  appUpdater.subscribe((state) => {
    aboutWindow?.send(state);
  });
  installMenu();
  const aboutHandle = (channel: string, listener: Parameters<typeof trustedHandler>[1]): void =>
    ipcMain.handle(channel, trustedHandler(ABOUT_TARGET, listener));
  aboutHandle(ABOUT_CHANNELS.facts, () => aboutFacts());
  aboutHandle(ABOUT_CHANNELS.updateState, () => appUpdater!.snapshot());
  aboutHandle(ABOUT_CHANNELS.checkForUpdate, async () => {
    await integratedUpdater?.check();
    return appUpdater!.snapshot();
  });
  aboutHandle(ABOUT_CHANNELS.downloadUpdate, async () => {
    openIntent({ kind: 'update' });
    await integratedUpdater?.start();
    return appUpdater!.snapshot();
  });
  aboutHandle(ABOUT_CHANNELS.installUpdate, () => {
    openIntent({ kind: 'update' });
    void integratedUpdater?.start();
    return appUpdater!.snapshot();
  });
  ipcMain.handle(ABOUT_CHANNELS.openLink, (event, kind: AboutLinkKind) => {
    if (!mayOpenAboutLink(event, kind, ABOUT_TARGET, RENDERER_TARGET)) throw new Error('Untrusted IPC sender.');
    const url = aboutLink(kind);
    if (url === null) throw new Error('Unknown About link.');
    return shell.openExternal(url, { activate: true });
  });
  const ipc = registerIpc({
    userDataDir: app.getPath('userData'),
    appVersion: facts.appVersion,
    electronVersion: facts.electronVersion,
    packaged: facts.packaged,
    trustedRenderer: RENDERER_TARGET,
    // macOS draws a message box with the running bundle's icon, which in development is
    // Electron's; a packaged build has its own and needs nothing here.
    dialogIcon: developmentIcon(),
    installCli: () =>
      installCli({
        platform: process.platform,
        arch: process.arch,
        tempDir: app.getPath('temp'),
        fetch: globalThis.fetch,
        runInstaller: runInstallerProcess,
        runBrew: runBrewProcess,
      }),
    runFix: (fix, cliPath) => runMachineFix({ platform: process.platform, env: process.env, cliPath }, fix),
    secretClipboard,
    mutationBlocked: () => integratedRuntime?.mutationBlocked() ?? false,
    enterMutation: (continuation) => integratedRuntime === null ? () => undefined : integratedRuntime.tryEnterMutation(continuation),
    launchTerminal: (cwd, argv) =>
      launchInTerminal({ platform: process.platform, tempDir: app.getPath('temp'), start: startDetached }, cwd, argv),
    onResolved: (resolution) => {
      aboutResolution = resolution;
      // A different CLI may mean a different store: start the stream again against it.
      void center?.restart();
      void board?.restart();
    },
  });

  registerKeepAwakeIpc({
    ipcMain,
    rendererTarget: RENDERER_TARGET,
    controller: keepAwake,
  });

  registerNavigationIpc({ ipcMain, rendererTarget: RENDERER_TARGET, userDataDir: app.getPath('userData') });
  registerProjectIconIpc({
    ipcMain,
    rendererTarget: RENDERER_TARGET,
    userDataDir: app.getPath('userData'),
    listProjectIds: async () => {
      const context = await ipc.context();
      const listed = context === null ? null : await listProjects(context);
      return listed === null || !listed.ok ? null : new Set(listed.data.projects.map((project) => project.project_id));
    },
    showOpenDialog: (event: IpcMainInvokeEvent, options) => {
      const owner = BrowserWindow.fromWebContents(event.sender);
      return owner === null ? dialog.showOpenDialog(options) : dialog.showOpenDialog(owner, options);
    },
    decode: (bytes) => nativeImage.createFromBuffer(bytes),
  });

  let cliManifest: Awaited<ReturnType<CliUpdateInstaller['fetchManifest']>> | null = null;
  const cliInstaller = new CliUpdateInstaller({
    tempDir: app.getPath('temp'), platform: process.platform, arch: process.arch,
    publicKeyPem: CLI_UPDATE_PUBLIC_KEY, fetch: globalThis.fetch,
    channel: async () => {
      await ipc.refreshCli();
      const identity = await ipc.cliIdentity();
      return identity === null ? 'custom' : managedChannel(process.platform, identity.source);
    },
    runBrew: upgradeHomebrewCli,
    installLocalArchive: (archive, version) => installLocalCliArchive(archive, version, app.getPath('temp')),
    verifyWindowsSigner: async (installer) => WINDOWS_CLI_SIGNER_SUBJECT === undefined
      ? false
      : verifyWindowsAuthenticode(installer, WINDOWS_CLI_SIGNER_SUBJECT),
    runWindowsNsis: runWindowsNsisInstaller,
    stage: (stage) => integratedUpdater?.reportCliStage(stage),
    progress: (transferred, total, bytesPerSecond) => integratedUpdater?.reportCliProgress(transferred, total, bytesPerSecond),
  });
  const emptyUpdatePlan = (blockedReason?: string): IntegratedUpdatePlan => ({
    versions: { app: { installed: facts.appVersion, target: null }, cli: { installed: aboutResolution?.found ? aboutResolution.cli.cliVersion : null, target: null }, core: { installed: aboutResolution?.found ? aboutResolution.cli.storeVersion : null, target: null } },
    cliNeedsUpdate: false, coreNeedsUpdate: false, appNeedsUpdate: false, minAppVersion: null,
    ...(blockedReason === undefined ? {} : { blockedReason }),
  });
  integratedRuntime = createIntegratedUpdateRuntime({
    automaticUpdates: async () => (await readSettings(app.getPath('userData'))).automaticUpdates,
    discover: async () => {
      cliManifest = null;
      // App releases have their own signed channel. A missing or custom CLI must not
      // strand an otherwise eligible App update.
      const appState = await appUpdater!.check();
      const appTarget = appState.kind === 'available' || appState.kind === 'ready' ? appState.version : null;
      const appPlan = emptyUpdatePlan();
      const restricted = (reason: string): IntegratedUpdatePlan => ({
        ...appPlan, versions: { ...appPlan.versions, app: { installed: facts.appVersion, target: appTarget } },
        appNeedsUpdate: appTarget !== null && CODE_SIGNED && app.isPackaged,
        blockedReason: reason, blockedComponents: { cli: reason, core: reason },
      });
      const preflight = preflightRestriction(appState, { codeSigned: CODE_SIGNED, packaged: app.isPackaged, hasCliTrustKey: CLI_UPDATE_PUBLIC_KEY !== undefined });
      if (preflight !== null) return restricted(preflight);
      const context = await ipc.context();
      const identity = await ipc.cliIdentity();
      if (context === null || identity === null) return restricted('update_cli_unavailable');
      if (identity.source === 'configured' || identity.source === 'path') return restricted('update_cli_custom_path_blocked');
      const core = await checkForUpdate(context);
      if (!core.ok) return restricted('update_core_check_failed');
      const tag = `v${core.data.latest_version}`;
      try {
        cliManifest = await cliInstaller.fetchManifest(
          `https://github.com/Dev-Toolbelt/dev-team-agents/releases/download/${tag}/devteam-cli-update-v1.json`,
          `https://github.com/Dev-Toolbelt/dev-team-agents/releases/download/${tag}/devteam-cli-update-v1.json.sig`,
        );
      } catch { return restricted('update_manifest_unavailable'); }
      if (cliManifest.tag !== tag) return restricted('update_manifest_release_mismatch');
      if (identity.source !== 'homebrew' && cliManifest.assets[`${process.platform}-${process.arch}`] === undefined) return restricted('update_cli_asset_unavailable');
      if (appState.kind === 'error' || appState.kind === 'unsupported') return restricted('update_app_check_failed');
      const cliTarget = cliManifest.version;
      return {
        versions: { app: { installed: facts.appVersion, target: appTarget }, cli: { installed: identity.cliVersion, target: cliTarget }, core: { installed: core.data.current, target: core.data.latest_version } },
        appNeedsUpdate: appTarget !== null,
        cliNeedsUpdate: identity.cliVersion === null ? true : compareSemver(cliTarget, identity.cliVersion) > 0,
        coreNeedsUpdate: core.data.available,
        minAppVersion: cliManifest.minAppVersion,
      };
    },
    prepareApp: async () => { const state = await appUpdater!.download(); return state.kind === 'ready' ? state.version : null; },
    waitForIdle: async () => { while (hasRunsToLose() || hasPendingWrites() || secretClipboard.hasPending()) await new Promise<void>((resolve) => setTimeout(resolve, 250)); },
    isIdle: () => !hasRunsToLose() && !hasPendingWrites() && !secretClipboard.hasPending(),
    installCli: async () => { if (cliManifest === null) throw new Error('update_manifest_missing'); await cliInstaller.install(cliManifest); },
    rereadCliVersion: async () => { await ipc.refreshCli(); return (await ipc.cliIdentity())?.cliVersion ?? null; },
    updateCore: async () => { const result = await ipc.applyCoreUpdate(); if (!result.ok || result.data.version === '') throw new Error('update_core_failed'); return { version: result.data.version, hasProblems: result.data.problems.length > 0 }; },
    restartApp: () => {
      updateInstallRequested = true;
      quitForReal();
      return Promise.resolve();
    },
  });
  integratedUpdater = integratedRuntime.coordinator;
  integratedUpdater.subscribe((snapshot) => {
    for (const window of BrowserWindow.getAllWindows()) if (!window.isDestroyed()) window.webContents.send(UPDATE_CHANNELS.changed, snapshot);
  });
  const trustedUpdateSender = (event: Parameters<typeof isTrustedSender>[0]): boolean => isTrustedSender(event, RENDERER_TARGET) || isTrustedSender(event, ABOUT_TARGET);
  const updateHandle = (channel: string, action: () => Promise<IntegratedUpdateSnapshot>, revealMain = false): void => {
    ipcMain.handle(channel, (event) => {
      if (!trustedUpdateSender(event)) throw new Error('Untrusted IPC sender.');
      if (revealMain && isTrustedSender(event, ABOUT_TARGET)) openIntent({ kind: 'update' });
      return action();
    });
  };
  updateHandle(UPDATE_CHANNELS.snapshot, () => Promise.resolve(integratedUpdater!.current()));
  updateHandle(UPDATE_CHANNELS.check, async () => integratedUpdater!.check());
  updateHandle(UPDATE_CHANNELS.start, async () => integratedUpdater!.start(), true);
  updateHandle(UPDATE_CHANNELS.retry, async () => integratedUpdater!.start(), true);
  ipcMain.handle(UPDATE_CHANNELS.setAutomatic, async (event, enabled: unknown) => {
    if (!trustedUpdateSender(event)) throw new Error('Untrusted IPC sender.');
    if (typeof enabled !== 'boolean') throw new Error('update_automatic_invalid');
    await writeAutomaticUpdates(app.getPath('userData'), enabled);
    return integratedUpdater!.setAutomaticUpdates(enabled);
  });
  void integratedUpdater.automatic();

  center = new NotificationCenter({
    translate: currentMainTranslator,
    startStream: async (handlers) => {
      const ctx = await ipc.context();
      return ctx === null ? null : watchNotifications(ctx, handlers);
    },
    ack: async (id) => {
      // `notifications ack` is a write: without a declaration it would run ungated, so it
      // does not run. The record then stays unseen and is shown again next launch —
      // the lesser failure than an ungated write.
      const ctx = await ipc.gatedContext('notifications ack');
      if (ctx === null) throw new Error('withheld: no schema declaration');
      const result = await ackNotification(ctx, id);
      if (!result.ok) throw new Error(result.message);
    },
    projectName: (projectId) => ipc.projectName(projectId),
    nativeSupported: () => Notification.isSupported(),
    showNative,
    openProject: (projectId) => showWindow(projectId),
    openIntent,
    showApp: () => showWindow(),
    onFeedChange: (feed) => {
      for (const window of BrowserWindow.getAllWindows()) {
        if (!window.isDestroyed()) window.webContents.send(CHANNELS.notificationFeedChanged, feed);
      }
      refreshTray(feed);
    },
    log,
  });

  const userDataDir = app.getPath('userData');
  const staleAfterSeconds = async (): Promise<number> =>
    (await readSettings(userDataDir)).board.staleAfterMinutes * 60;

  board = new TaskBoard({
    startStream: async (handlers) => {
      const ctx = await ipc.context();
      return ctx === null ? null : watchTasks(ctx, { staleAfterSeconds: await staleAfterSeconds() }, handlers);
    },
    list: async () => {
      const ctx = await ipc.context();
      if (ctx === null) {
        return {
          ok: false,
          kind: 'unavailable',
          message: (await mainTranslator())('dialog.board.graphNoCli'),
          exitCode: null,
          command: 'devteam tasks list',
          durationMs: 0,
        };
      }
      return listTasks(ctx, { staleAfterSeconds: await staleAfterSeconds() });
    },
    onChange: (feed) => {
      for (const window of BrowserWindow.getAllWindows()) {
        if (!window.isDestroyed()) window.webContents.send(CHANNELS.taskBoardChanged, feed);
      }
      graphs?.boardChanged(feed);
    },
    log: (message) => process.stderr.write(`dev-team-agents: ${message}\n`),
  });

  graphs = new TaskGraphRunner({
    run: async (projectId) => {
      const ctx = await ipc.context();
      return ctx === null ? null : taskGraph(ctx, { projectId });
    },
    onChange: (update) => {
      for (const window of BrowserWindow.getAllWindows()) {
        if (!window.isDestroyed()) window.webContents.send(CHANNELS.taskGraphChanged, update);
      }
    },
    log: (message) => process.stderr.write(`dev-team-agents: ${message}\n`),
  });

  registerTaskGraphIpc({
    trustedRenderer: RENDERER_TARGET,
    get: (projectId) => graphs!.get(projectId),
    subscribe: (projectId) => graphs!.subscribe(projectId),
    unsubscribe: (projectId) => graphs!.unsubscribe(projectId),
  });

  ipcMain.handle(
    CHANNELS.projectMetrics,
    trustedHandler(RENDERER_TARGET, async (_event, raw: unknown) => {
      const request = parseProjectMetricsRequest(raw);
      if (request === 'project') {
        return { ok: false, kind: 'usage', message: (await mainTranslator())('dialog.board.projectIdInvalid'), exitCode: null, command: 'devteam insights report', durationMs: 0 };
      }
      if (request === 'range') return { ok: false, kind: 'usage', message: (await mainTranslator())('dialog.insights.rangeInvalid'), exitCode: null, command: 'devteam insights report', durationMs: 0 };
      const ctx = await ipc.context();
      return ctx === null
        ? { ok: false, kind: 'unavailable', message: (await mainTranslator())('dialog.board.graphNoCli'), exitCode: null, command: 'devteam insights report', durationMs: 0 }
        : projectMetrics(ctx, request.projectId, request.range);
    }),
  );

  registerTaskBoardIpc({
    trustedRenderer: RENDERER_TARGET,
    feed: () => board!.snapshot(),
    refresh: () => board!.refresh(),
    boardSettings: async () => (await readSettings(userDataDir)).board,
    linkFor: (request) => board!.linkFor(request),
    openExternal: (url) => shell.openExternal(url, { activate: true }),
    appWindowFocused: () => {
      const focused = BrowserWindow.getFocusedWindow();
      return focused !== null && !focused.isDestroyed() && BrowserWindow.getAllWindows().includes(focused);
    },
    log: (message) => process.stderr.write(`dev-team-agents: ${message}\n`),
    saveBoardSettings: (next) =>
      saveBoardSettings(
        {
          read: async () => (await readSettings(userDataDir)).board,
          write: (settings) => writeBoardSettings(userDataDir, settings),
          restartStream: () => void board?.restart(),
        },
        next,
      ),
  });

  const supervisor = new WorkflowSupervisor({
    emit: (message) => {
      for (const window of BrowserWindow.getAllWindows()) {
        if (!window.isDestroyed()) window.webContents.send(CHANNELS.workflowEvent, message);
      }
    },
    notify: showNative,
    showWindow: () => showWindow(),
    // The next queued run of that project starts from here (the queue is built just below, with the workflow IPC).
    onEnded: (projectPath) => workflowQueue?.kick(projectPath),
    log: (message) => process.stderr.write(`dev-team-agents: ${message}\n`),
  });
  workflows = supervisor;
  storeGc = new StoreGcScheduler({
    gatedContext: () => ipc.gatedContext('store gc'),
    collect: (context) => collectOldVersions(context),
    workflowRunning: () => supervisor.anyRunning(),
    readLastRun: () => readStoreGcLastRun(userDataDir),
    writeLastRun: (at) => writeStoreGcLastRun(userDataDir, at),
    log,
  });
  storeGc.start();
  const workflowHandlers = registerWorkflowIpc({
    enterMutation: (continuation) => integratedRuntime === null ? () => undefined : integratedRuntime.tryEnterMutation(continuation),
    trustedRenderer: RENDERER_TARGET,
    context: () => ipc.context(),
    gatedContext: (command) => ipc.gatedContext(command),
    supervisor,
    emitQueue: (entries) => {
      for (const window of BrowserWindow.getAllWindows()) {
        if (!window.isDestroyed()) window.webContents.send(CHANNELS.workflowQueue, entries);
      }
    },
    showOpenDialog: (options) => {
      const parent = BrowserWindow.getFocusedWindow();
      const request = {
        ...(options.title !== undefined ? { title: options.title } : {}),
        properties: [...options.properties],
        ...(options.filters !== undefined ? { filters: options.filters.map((filter) => ({ name: filter.name, extensions: [...filter.extensions] })) } : {}),
      };
      return parent !== null && !parent.isDestroyed() ? dialog.showOpenDialog(parent, request) : dialog.showOpenDialog(request);
    },
    logVersions: async () => {
      const identity = await ipc.cliIdentity();
      return { app: app.getVersion(), cli: identity?.cliVersion ?? null, core: identity?.storeVersion ?? null };
    },
    showSaveDialog: (options) => {
      const parent = BrowserWindow.getFocusedWindow();
      const request = {
        ...(options.title !== undefined ? { title: options.title } : {}),
        defaultPath: join(app.getPath('downloads'), options.defaultName),
        filters: options.filters.map((filter) => ({ name: filter.name, extensions: [...filter.extensions] })),
      };
      return parent !== null && !parent.isDestroyed() ? dialog.showSaveDialog(parent, request) : dialog.showSaveDialog(request);
    },
    showItemInFolder: (path) => shell.showItemInFolder(path),
    thumbnail: (path, size) => createWorkflowThumbnail(path, size),
    openPreview: (file, projectRoot) => openWorkflowPreview(file, projectRoot, app.isPackaged),
    openFilePreview: (file, kind) => openFilePreview(file, kind, app.isPackaged),
    openInSystem: (path) => shell.openPath(path),
    writeClipboard: (text) => clipboard.writeText(text),
    answersDir: join(app.getPath('userData'), CLARIFY_ANSWERS_DIR),
    // Only the renderer that started the check hears its activity.
    emitClarify: (activity, owner) => {
      const target = owner === undefined ? undefined : webContents.fromId(owner);
      if (target !== undefined && !target.isDestroyed()) target.send(CHANNELS.toolClarifyActivity, activity);
    },
    log: (message) => process.stderr.write(`dev-team-agents: ${message}\n`),
  });
  workflowQueue = workflowHandlers.queue;
  stopClarifyChecks = workflowHandlers.stopClarifyChecks;

  registerAppLanguageIpc({
    trustedRenderer: RENDERER_TARGET,
    trustedAboutRenderer: ABOUT_TARGET,
    userDataDir: app.getPath('userData'),
    onLanguageChanged: () => {
      center?.refreshLanguage();
      rebuildNativeMenus();
      aboutWindow?.retitle();
    },
  });
  // The menus above were built before the saved language was read; draw them again once it is known.
  mainTranslator()
    .then(rebuildNativeMenus)
    .catch((error: unknown) => {
      process.stderr.write(`dev-team-agents: the main-process language was not read at start: ${String(error)}\n`);
    });

  registerNotificationIpc({
    trustedRenderer: RENDERER_TARGET,
    feed: () => center!.snapshot(),
    markRead: () => center!.markRead(),
    setPaused: (paused) => center!.setPaused(paused),
    backgroundSettings: currentBackgroundSettings,
    setOpenAtLogin,
    takePendingProject,
    takePendingIntent,
  });

  // Tray first: whether a login launch may start hidden, and whether closing may hide,
  // both depend on there being one to come back through.
  createTray();
  startHidden = launchedAtLogin() && (tray !== null || process.platform === 'darwin');
  mainWindow = createWindow();
  if (startHidden && process.platform === 'darwin' && tray !== null) app.dock?.hide();
  void center.start();
  void board.start();

  app.on('activate', () => showWindow());
}

// Closing the last window normally hides it (see `createWindow`) and the process stays
// alive for the notification stream, so Electron's default — quit on the last window
// closing, outside macOS — must not apply. The exception is a window that really closed
// because there is no tray to reopen it from: then nothing could reach the app any more.
app.on('window-all-closed', () => {
  if (tray === null && process.platform !== 'darwin') quitForReal();
});

// Belt and braces for the "no remote content" rule: if any code path ever tries to
// create a window this file did not, it still cannot get node integration.
app.on('web-contents-created', (_event, contents) => {
  hardenContents(contents, creatingAboutWindow ? ABOUT_TARGET : RENDERER_TARGET);
});
