/**
 * Start-up logic of the branded development bundle (`Dev Team Agents.app`, see
 * `brand-dev-electron.mjs`). The bundle's own entry (`Contents/Resources/app/main.cjs`) only
 * requires this file and calls `launch`, so editing the logic here needs no re-sign: it lives
 * in the checkout, outside the bundle's seal.
 *
 * A bundle without an `app` folder makes Electron run its default app, which shows "To run a
 * local app" unless argv names a path. Dock, Finder, `open`, a macOS relaunch and a click on a
 * notification all start the bundle bare. With the entry present Electron runs the entry instead
 * and never reaches the default app, so the entry hands over to it explicitly: with this
 * checkout's `app/` appended to argv when none was given, so a bare start behaves exactly like
 * `electron .` (same name, `userData`, single-instance lock). `electron .` and
 * `electron <path>` keep their path and are handed over unchanged.
 */
'use strict';

const { existsSync } = require('node:fs');
const { join } = require('node:path');
const { pathToFileURL } = require('node:url');

/** Relative to `app/`: what the `main` field of its package.json points at, built by `npm run build`. */
const BUILT_MAIN = join('dist', 'node', 'main', 'index.js');

/** Options default_app acts on without an app path (`--version`, `--abi`, the REPL). */
const MODE_FLAGS = new Set(['--version', '-v', '--abi', '-a', '--interactive', '-i', '-repl', '--test-type=webdriver']);

/**
 * Whether argv (with the executable first, like `process.argv`) leaves default_app without an
 * app to run, mirroring how it reads it: the first argument that is not an option is the path,
 * `--app=` names one, `--require` swallows the next argument, and flags such as
 * `--remote-debugging-port=…` or `--hidden` are not paths.
 */
function needsAppPath(argv) {
  let nextIsRequire = false;
  for (const arg of argv.slice(1)) {
    if (nextIsRequire) {
      nextIsRequire = false;
    } else if (MODE_FLAGS.has(arg) || arg.startsWith('--app=')) {
      return false;
    } else if (arg === '--require' || arg === '-r') {
      nextIsRequire = true;
    } else if (!arg.startsWith('-')) {
      return false;
    }
  }
  return !nextIsRequire;
}

/** argv as default_app should see it: this checkout's `app/` appended when none was given. */
function resolveLaunchArgv(argv, appDir) {
  return needsAppPath(argv) ? [...argv, appDir] : [...argv];
}

/** The message shown when the checkout has not been built yet. */
function missingBuildMessage(appDir) {
  return `This checkout has not been built: ${join(appDir, BUILT_MAIN)} does not exist.\n\nRun "npm start" in ${appDir} (it builds first), then start the app again.`;
}

/**
 * Whether the missing-build message also goes into a modal dialog. From a terminal the stderr
 * line is enough, and a modal would hold the process until someone clicked OK; a Dock or Finder
 * start has no terminal to read it.
 */
function showsErrorDialog(stderrIsTTY) {
  return stderrIsTTY !== true;
}

/** Runs inside Electron's main process, from the bundle's entry. */
async function launch(appDir) {
  const { dialog } = require('electron');
  const argv = resolveLaunchArgv(process.argv, appDir);
  if (argv.length !== process.argv.length && !existsSync(join(appDir, BUILT_MAIN))) {
    const message = missingBuildMessage(appDir);
    console.error(message);
    if (showsErrorDialog(process.stderr.isTTY)) dialog.showErrorBox('Dev Team Agents is not built', message);
    process.exit(1);
  }
  process.argv = argv;
  await import(pathToFileURL(join(process.resourcesPath, 'default_app.asar', 'main.js')).href);
}

module.exports = { BUILT_MAIN, needsAppPath, resolveLaunchArgv, missingBuildMessage, showsErrorDialog, launch };
