/**
 * Give the development Electron bundle the app's name and icon. macOS only.
 *
 * `npm start` and `npm run dev:app` run the stock `Electron.app` from `node_modules`, and
 * macOS reads the app's name and icon from that bundle — `app.setName` and `dock.setIcon`
 * cannot reach them. Two different things carry the name:
 *
 * - the bundle's `Info.plist` (`CFBundleName` / `CFBundleDisplayName`): the menu-bar title and
 *   a notification's sender;
 * - the bundle's **folder name**: the Dock label and the ⌘-Tab name. macOS shows a bundle
 *   under its file name whenever that differs from `CFBundleName`, so a bundle still called
 *   `Electron.app` says "Electron" there whatever its plist holds.
 *
 * A third thing routes a click on one of its notifications: the bundle identifier. macOS hands
 * the click to the app registered under the identifier that posted it, and every stock copy
 * says `com.github.Electron`. With two checkouts on one Mac (a worktree runs its own copy), the
 * click could go to the other checkout's bundle, which macOS then started bare, with no app
 * path: Electron's own "To run a local app" window. So each copy gets an identifier of its own,
 * derived from its checkout's path (`BUNDLE_ID`). macOS asks for notification permission once
 * per identifier, so once per checkout.
 *
 * The same bare start is what a Dock, Finder or `open` launch does. A bundle with no `app`
 * folder runs Electron's default app, which wants a path argument, so it would show that window
 * there too. So the bundle also gets a small entry (`Contents/Resources/app/`, see
 * `dev-bundle-entry.mjs`) that appends this checkout's `app/` to argv when none was given and
 * hands over to the default app: a bare start then behaves exactly like `electron .`. It says
 * "run `npm start`" when `dist/` has not been built. `electron .` and `electron <path>` are
 * untouched.
 *
 * So the copy in `node_modules` is rewritten in place — the three plist keys, the icon from
 * `build/icon.icns`, the entry, then an ad-hoc re-sign, because the edit breaks the bundle's
 * seal and Apple Silicon refuses to launch an invalid one — and then renamed to `<NAME>.app`, with the
 * `electron` package's `path.txt` pointed at it (that file is how `electron .` finds its
 * binary). The executable inside keeps its name, and so do the helper apps: Electron looks for
 * `Electron Helper` first, so nothing else has to move. A rename does not touch the seal.
 * A packaged build never runs this: electron-builder brands its own bundle.
 *
 * Idempotent and silent on success. Every failure is a warning, never an exit code: an
 * unbranded development app is what ran before this script existed. A fresh `npm ci`, or the
 * package re-downloading its binary, puts a stock `Electron.app` back; the next start brands
 * that one and drops the older branded copy.
 */
import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { copyFileSync, existsSync, readFileSync, realpathSync, renameSync, rmSync, utimesSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { entryIsCurrent, installEntry } from './dev-bundle-entry.mjs';

const NAME = 'Dev Team Agents';
const APP_DIR = join(dirname(fileURLToPath(import.meta.url)), '..');
const ELECTRON_DIR = join(APP_DIR, 'node_modules', 'electron');
const DIST = join(ELECTRON_DIR, 'dist');
/** What the package extracts, and what a re-download puts back. */
const STOCK = join(DIST, 'Electron.app');
/** The same bundle under the name the Dock shows. */
const BRANDED = join(DIST, `${NAME}.app`);
/** Read by the `electron` package to find its binary, relative to `dist/`. */
const PATH_FILE = join(ELECTRON_DIR, 'path.txt');
const BRANDED_BINARY = `${NAME}.app/Contents/MacOS/Electron`;
const BRAND_ICON = join(APP_DIR, 'build', 'icon.icns');
/**
 * One per checkout, stable across starts: the packaged app's identifier (`APP_ID` in
 * `src/main/about.ts`) plus `.dev.` and a hash of this `app/` directory's path. Hex digits only,
 * which a bundle identifier allows.
 */
const BUNDLE_ID = `com.devtoolbelt.dev-team-agents-app.dev.${createHash('sha256').update(APP_DIR).digest('hex').slice(0, 12)}`;

const warn = (message) => console.warn(`brand-dev-electron: ${message} The app still starts, with Electron's name and icon.`);
const run = (file, args) => execFileSync(file, args, { stdio: ['ignore', 'pipe', 'pipe'] }).toString().trim();

function plistValue(bundle, key) {
  try {
    return run('/usr/libexec/PlistBuddy', ['-c', `Print :${key}`, join(bundle, 'Contents', 'Info.plist')]);
  } catch {
    return null;
  }
}

/** The plist keys, the icon and the app entry, then the re-sign the edit makes necessary. Nothing when already done. */
function brandContents(bundle) {
  const plist = join(bundle, 'Contents', 'Info.plist');
  const icon = join(bundle, 'Contents', 'Resources', 'electron.icns');
  const iconCurrent = existsSync(icon) && readFileSync(icon).equals(readFileSync(BRAND_ICON));
  const wanted = { CFBundleName: NAME, CFBundleDisplayName: NAME, CFBundleIdentifier: BUNDLE_ID };
  const current = Object.entries(wanted).every(([key, value]) => plistValue(bundle, key) === value);
  if (current && iconCurrent && entryIsCurrent(bundle, APP_DIR)) return false;
  for (const [key, value] of Object.entries(wanted)) run('/usr/bin/plutil', ['-replace', key, '-string', value, plist]);
  copyFileSync(BRAND_ICON, icon);
  installEntry(bundle, APP_DIR);
  run('/usr/bin/codesign', ['--force', '--deep', '--sign', '-', bundle]);
  return true;
}

/**
 * Whether a process is running out of this bundle. Renaming or re-signing it then would pull the
 * files out from under that app: it could no longer start a helper process, and Apple Silicon
 * kills a process whose signature changed under it.
 */
function inUse(bundle) {
  const pattern = `${bundle}/Contents/`.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  try {
    return run('/usr/bin/pgrep', ['-f', pattern]) !== '';
  } catch (error) {
    // Exit 1 is pgrep's "nothing matches". Anything else means it could not tell, and a bundle
    // that may be running is treated as running.
    return !(error !== null && typeof error === 'object' && error.status === 1);
  }
}

function brand() {
  if (process.platform !== 'darwin') return;
  // Electron fetches its binary on first use, not at install time (see README § Install);
  // fetching it here is what `electron .` would otherwise do a moment later. Only when neither
  // bundle is there: with the branded one in place the package's own check would see a
  // `path.txt` it does not expect and download the binary again on every start.
  if (!existsSync(STOCK) && !existsSync(BRANDED)) execFileSync(process.execPath, [join(ELECTRON_DIR, 'install.js')], { stdio: 'inherit' });

  let changed = false;
  const running = (bundle) => existsSync(bundle) && inUse(bundle);
  if (existsSync(STOCK) && (running(STOCK) || running(BRANDED))) {
    console.warn(`brand-dev-electron: the app is already running from the bundle this would rename or replace, so nothing was changed. Quit it and start it again to see "${NAME}" in the Dock.`);
    return;
  }
  if (existsSync(STOCK)) {
    // A stock bundle is the newer one: a fresh install or a re-download put it there. Brand it
    // while it still has the name `path.txt` points at, so a failure before the rename leaves
    // a development app that starts.
    brandContents(STOCK);
    // The older branded copy steps aside first and is removed last, so a rename that fails
    // never leaves the folder without a bundle under one of the two names.
    const previous = existsSync(BRANDED) ? `${BRANDED}.previous` : null;
    if (previous !== null) {
      rmSync(previous, { recursive: true, force: true });
      renameSync(BRANDED, previous);
    }
    try {
      renameSync(STOCK, BRANDED);
    } catch (error) {
      if (previous !== null) renameSync(previous, BRANDED);
      throw error;
    }
    if (previous !== null) rmSync(previous, { recursive: true, force: true });
    changed = true;
  } else if (existsSync(BRANDED)) {
    if (!running(BRANDED)) changed = brandContents(BRANDED);
  } else {
    return warn('no Electron.app was found under node_modules.');
  }

  if (!existsSync(PATH_FILE) || readFileSync(PATH_FILE, 'utf8') !== BRANDED_BINARY) {
    writeFileSync(PATH_FILE, BRANDED_BINARY);
    changed = true;
  }
  if (changed) {
    // A new mtime is what makes LaunchServices and the Dock read the bundle again.
    const now = new Date();
    utimesSync(BRANDED, now, now);
  }
}

/**
 * Whether this module is the script node was started with. Real paths on both sides: the ESM
 * loader resolves symlinks in `import.meta.url`, `process.argv[1]` is as typed.
 */
export function isMain(metaUrl, argv1) {
  if (argv1 === undefined || argv1 === '') return false;
  try {
    return realpathSync(argv1) === realpathSync(fileURLToPath(metaUrl));
  } catch {
    return false;
  }
}

if (isMain(import.meta.url, process.argv[1])) {
  try {
    brand();
  } catch (error) {
    warn(`branding failed (${error instanceof Error ? error.message.split('\n')[0] : String(error)}).`);
  }
}
