/** `scripts/dev-app.mjs` starts npm and Electron with this Node, never through a shell or a `.cmd` shim. */
import { spawnSync } from 'node:child_process';
import { copyFileSync, mkdirSync, mkdtempSync, realpathSync, rmSync, writeFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

import { afterAll, describe, expect, it } from 'vitest';

const scratch = mkdtempSync(join(tmpdir(), 'dev-app-'));
afterAll(() => rmSync(scratch, { recursive: true, force: true }));
// A copy in a temporary folder, so that no mistake here can build the real app and open it: there is
// no `package.json` to build, and the only `electron` it can reach is the fake one written beside it,
// which the Electron test checks before it starts anything.
const script = join(scratch, 'scripts', 'dev-app.mjs');
mkdirSync(join(scratch, 'scripts'));
copyFileSync(fileURLToPath(new URL('../scripts/dev-app.mjs', import.meta.url)), script);

function launch(npmCli: string) {
  // Windows matches env names by any case: an inherited `NPM_EXECPATH` would win over the one set here.
  const env = Object.fromEntries(Object.entries(process.env).filter(([key]) => key.toLowerCase() !== 'npm_execpath'));
  return spawnSync(process.execPath, [script], { cwd: scratch, encoding: 'utf8', timeout: 20_000, env: { ...env, npm_execpath: npmCli } });
}

describe('dev:app', () => {
  it('runs the build through npm_execpath and ends with its exit code', () => {
    const npmCli = join(scratch, 'npm-cli.js');
    writeFileSync(npmCli, "process.stdout.write(process.argv.slice(2).join(' ')); process.exit(3);");
    const result = launch(npmCli);
    expect(result.stdout).toContain('run build:node');
    expect(result.status).toBe(3);
  });

  it('says to use npm when there is no npm to run', () => {
    const result = launch('');
    expect(result.status).toBe(1);
    expect(result.stderr).toContain('npm run dev:app');
  });

  it('starts Electron through its `cli.js` once the build succeeds, and ends with its exit code', () => {
    const fake = join(scratch, 'node_modules', 'electron', 'cli.js');
    mkdirSync(join(scratch, 'node_modules', 'electron'), { recursive: true });
    writeFileSync(fake, "process.stdout.write(`fake electron ${process.argv.slice(2).join(' ')} ${process.env.DEVTEAM_APP_DEV_SERVER}`); process.exit(7);");
    writeFileSync(join(scratch, 'scripts', 'brand-dev-electron.mjs'), '');
    const npmCli = join(scratch, 'npm-ok.js');
    writeFileSync(npmCli, 'process.exit(0);');
    // The guarantee that the real app cannot start: what the script resolves is the fake, or nothing is launched.
    expect(realpathSync(createRequire(script).resolve('electron/cli.js'))).toBe(realpathSync(fake));

    const result = launch(npmCli);

    expect(result.stdout).toContain('fake electron . http://');
    expect(result.status).toBe(7);
  });

  it('finds the Electron entry point it spawns', () => {
    expect(createRequire(import.meta.url).resolve('electron/cli.js')).toMatch(/cli\.js$/);
  });
});
