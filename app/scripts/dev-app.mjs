/**
 * Launch the app against the Vite dev server, with no extra dependency.
 *
 * Run `npm run dev:renderer` in one terminal and this in another. Deliberately not a
 * single script with a process manager: that would mean adding `concurrently` to a
 * repository that is otherwise python and bash, for a convenience two terminals provide.
 */
import { spawn, spawnSync } from 'node:child_process';
import { createRequire } from 'node:module';

const origin = process.env.DEVTEAM_APP_DEV_SERVER ?? 'http://localhost:5173';

// No shell, and no `.cmd` shim: Windows cannot spawn `npm` without one and Node refuses `npx.cmd`
// with `shell: false`. Both tools are JavaScript, so this Node runs their entry points.
const npmCli = process.env.npm_execpath;
if (npmCli === undefined || npmCli === '') {
  console.error('Run this through npm: npm run dev:app');
  process.exit(1);
}

/** Spawns this Node on `args`; a child that cannot start ends the script with the reason. */
function start(args, options = {}) {
  const child = spawn(process.execPath, args, { stdio: 'inherit', shell: false, ...options });
  child.on('error', (error) => {
    console.error(`Could not start ${args[0]}: ${error.message}`);
    process.exit(1);
  });
  return child;
}

start([npmCli, 'run', 'build:node']).on('close', (code) => {
  if (code !== 0) process.exit(code ?? 1);
  // Never fails the launch: see the script's header.
  spawnSync(process.execPath, ['scripts/brand-dev-electron.mjs'], { stdio: 'inherit' });
  // Resolved after branding, which may rename the bundle that `cli.js` looks up.
  const electronCli = createRequire(import.meta.url).resolve('electron/cli.js');
  const electron = start([electronCli, '.'], { env: { ...process.env, DEVTEAM_APP_DEV_SERVER: origin } });
  electron.on('close', (electronCode) => process.exit(electronCode ?? 0));
});
