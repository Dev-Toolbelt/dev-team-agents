/**
 * The entry `brand-dev-electron.mjs` puts into the branded development bundle, so a bare start
 * (no app path) runs this checkout's app instead of Electron's "To run a local app" window.
 * What the entry does at run time is in `dev-bundle-launch.cjs`.
 *
 * The entry names this checkout's absolute `app/` path, like the per-checkout bundle identifier.
 * Pure helpers, no side effect on import: `entryFiles` builds the contents, `entryIsCurrent`
 * and `installEntry` compare and write them into a given bundle directory.
 */
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const SCRIPTS_DIR = dirname(fileURLToPath(import.meta.url));

/** Where Electron looks for the app inside a bundle, before `app.asar` and `default_app.asar`. */
export const ENTRY_DIR = join('Contents', 'Resources', 'app');

/** File name to contents of the entry for the checkout whose `app/` is `appDir`. */
export function entryFiles(appDir, launchModule = join(SCRIPTS_DIR, 'dev-bundle-launch.cjs')) {
  const packageJson = { name: 'dev-team-agents-dev-entry', productName: 'Dev Team Agents', main: 'main.cjs' };
  const main = [
    "'use strict';",
    `require(${JSON.stringify(launchModule)})`,
    `  .launch(${JSON.stringify(appDir)})`,
    '  .catch((error) => {',
    '    console.error(error);',
    '    process.exit(1);',
    '  });',
    '',
  ].join('\n');
  return { 'package.json': `${JSON.stringify(packageJson, null, 2)}\n`, 'main.cjs': main };
}

/** Whether every entry file is already in the bundle with exactly these contents. */
export function entryIsCurrent(bundle, appDir, launchModule) {
  return Object.entries(entryFiles(appDir, launchModule)).every(([name, content]) => {
    const file = join(bundle, ENTRY_DIR, name);
    return existsSync(file) && readFileSync(file, 'utf8') === content;
  });
}

/** Writes the entry into the bundle. Returns whether anything was written. */
export function installEntry(bundle, appDir, launchModule) {
  if (entryIsCurrent(bundle, appDir, launchModule)) return false;
  mkdirSync(join(bundle, ENTRY_DIR), { recursive: true });
  for (const [name, content] of Object.entries(entryFiles(appDir, launchModule))) {
    writeFileSync(join(bundle, ENTRY_DIR, name), content);
  }
  return true;
}
