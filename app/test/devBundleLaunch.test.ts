import { createRequire } from 'node:module';
import { mkdtemp, readFile, rm, stat, symlink, utimes, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

import { afterEach, describe, expect, it, vi } from 'vitest';

const SCRIPTS = fileURLToPath(new URL('../scripts/', import.meta.url));
const LAUNCH = join(SCRIPTS, 'dev-bundle-launch.cjs');
const ENTRY = join(SCRIPTS, 'dev-bundle-entry.mjs');
const BRAND = join(SCRIPTS, 'brand-dev-electron.mjs');
const BRAND_PATH = BRAND;

// Plain files without type declarations: load them through a non-literal specifier so tsc leaves them alone.
const nodeRequire = createRequire(import.meta.url);
const launchModule = nodeRequire(LAUNCH) as {
  BUILT_MAIN: string;
  needsAppPath: (argv: string[]) => boolean;
  resolveLaunchArgv: (argv: string[], appDir: string) => string[];
  missingBuildMessage: (appDir: string) => string;
  showsErrorDialog: (stderrIsTTY: boolean | undefined) => boolean;
  launch: (appDir: string) => Promise<void>;
};
const entry = (await import(/* @vite-ignore */ pathToFileURL(ENTRY).href)) as {
  ENTRY_DIR: string;
  entryFiles: (appDir: string, launchModule?: string) => Record<string, string>;
  entryIsCurrent: (bundle: string, appDir: string, launchModule?: string) => boolean;
  installEntry: (bundle: string, appDir: string, launchModule?: string) => boolean;
};

const brand = (await import(/* @vite-ignore */ pathToFileURL(BRAND).href)) as {
  isMain: (metaUrl: string, argv1: string | undefined) => boolean;
};

const EXE = '/Applications/Dev Team Agents.app/Contents/MacOS/Electron';
const temps: string[] = [];
async function temp(): Promise<string> {
  const dir = await mkdtemp(join(tmpdir(), 'dev-bundle-'));
  temps.push(dir);
  return dir;
}
afterEach(async () => {
  vi.restoreAllMocks();
  await Promise.all(temps.splice(0).map((dir) => rm(dir, { recursive: true, force: true })));
});

describe('needsAppPath / resolveLaunchArgv', () => {
  const appDir = join(tmpdir(), 'checkout', 'app');

  it.each([
    [[EXE]],
    [[EXE, '--remote-debugging-port=9222']],
    [[EXE, '--hidden']],
    [[EXE, '--require', 'x.js']],
    [[EXE, '-r', 'x.js', '--hidden']],
  ])('treats %j as bare and appends the app path', (argv) => {
    expect(launchModule.needsAppPath(argv)).toBe(true);
    expect(launchModule.resolveLaunchArgv(argv, appDir)).toEqual([...argv, appDir]);
  });

  it.each([
    [[EXE, '.']],
    [[EXE, join(tmpdir(), 'some-app')]],
    [[EXE, '--hidden', '.']],
    [[EXE, '--app=/x/y']],
    [[EXE, '--version']],
    [[EXE, '-v']],
    [[EXE, '--abi']],
    [[EXE, '-i']],
    [[EXE, '--require', 'x.js', '.']],
  ])('leaves %j unchanged', (argv) => {
    expect(launchModule.needsAppPath(argv)).toBe(false);
    expect(launchModule.resolveLaunchArgv(argv, appDir)).toEqual(argv);
  });

  it('does not treat a trailing --require without operand as needing a path', () => {
    expect(launchModule.needsAppPath([EXE, '--require'])).toBe(false);
    expect(launchModule.needsAppPath([EXE, '-r'])).toBe(false);
  });

  it('never mutates the input array', () => {
    const argv = Object.freeze([EXE, '--hidden']) as unknown as string[];
    const result = launchModule.resolveLaunchArgv(argv, appDir);
    expect(result).not.toBe(argv);
    expect(argv).toEqual([EXE, '--hidden']);
    const same = launchModule.resolveLaunchArgv([EXE, '.'], appDir);
    expect(same).toEqual([EXE, '.']);
  });
});

describe('entryFiles', () => {
  it('writes a package.json whose main is one of the returned files', () => {
    const files = entry.entryFiles('/app', '/launch.cjs');
    const pkg = JSON.parse(files['package.json'] as string) as { main: string };
    expect(Object.keys(files)).toContain(pkg.main);
  });

  it.each([
    ['plain', join(tmpdir(), 'checkout', 'app')],
    ['spaces', join(tmpdir(), 'my checkout', 'app')],
    ['quotes', `${tmpdir()}/it's "quoted"/app`],
    ['backslashes', 'C:\\Users\\me\\checkout\\app'],
  ])('main file requires the launch module and passes appDir (%s)', async (_name, appDir) => {
    // Arrange
    const dir = await temp();
    const record = join(dir, 'record.json');
    const fakeLaunch = join(dir, 'fake launch.cjs');
    await writeFile(
      fakeLaunch,
      `const fs = require('node:fs');\nmodule.exports = { launch(arg) { fs.writeFileSync(${JSON.stringify(record)}, JSON.stringify(arg)); return Promise.resolve(); } };\n`,
    );
    const files = entry.entryFiles(appDir, fakeLaunch);
    const pkg = JSON.parse(files['package.json'] as string) as { main: string };
    await writeFile(join(dir, pkg.main), files[pkg.main] as string);

    // Act
    nodeRequire(join(dir, pkg.main));

    // Assert
    expect(JSON.parse(await readFile(record, 'utf8'))).toBe(appDir);
  });
});

describe('generated main.cjs failure handling', () => {
  async function run(launchBody: string): Promise<{ exit: ReturnType<typeof vi.spyOn>; error: ReturnType<typeof vi.spyOn> }> {
    const dir = await temp();
    const fakeLaunch = join(dir, 'fake-launch.cjs');
    await writeFile(fakeLaunch, `module.exports = { launch() { ${launchBody} } };\n`);
    const files = entry.entryFiles(join(dir, 'app'), fakeLaunch);
    const main = join(dir, 'main.cjs');
    await writeFile(main, files['main.cjs'] as string);
    const exit = vi.spyOn(process, 'exit').mockImplementation((() => undefined) as never);
    const error = vi.spyOn(console, 'error').mockImplementation(() => undefined);
    nodeRequire(main);
    await new Promise((resolve) => setImmediate(resolve));
    return { exit, error };
  }

  it('logs the error and exits 1 when launch rejects', async () => {
    const boom = new Error('boom');
    (globalThis as Record<string, unknown>)['__boom'] = boom;
    const { exit, error } = await run("return Promise.reject(globalThis['__boom']);");
    delete (globalThis as Record<string, unknown>)['__boom'];
    expect(error).toHaveBeenCalledWith(boom);
    expect(exit).toHaveBeenCalledWith(1);
  });

  it('does not exit when launch resolves', async () => {
    const { exit, error } = await run('return Promise.resolve();');
    expect(exit).not.toHaveBeenCalled();
    expect(error).not.toHaveBeenCalled();
  });
});

describe('installEntry / entryIsCurrent', () => {
  const appDir = join(tmpdir(), 'checkout', 'app');
  const fakeLaunch = join(tmpdir(), 'fake-launch.cjs');

  it('writes once, then is a no-op', async () => {
    // Arrange
    const bundle = await temp();
    const files = Object.keys(entry.entryFiles(appDir, fakeLaunch));

    // Act
    const first = entry.installEntry(bundle, appDir, fakeLaunch);
    const old = new Date(Date.now() - 60_000);
    for (const name of files) await utimes(join(bundle, entry.ENTRY_DIR, name), old, old);
    const second = entry.installEntry(bundle, appDir, fakeLaunch);

    // Assert
    expect(first).toBe(true);
    expect(second).toBe(false);
    expect(entry.entryIsCurrent(bundle, appDir, fakeLaunch)).toBe(true);
    for (const name of files) {
      expect((await stat(join(bundle, entry.ENTRY_DIR, name))).mtimeMs).toBe(old.getTime());
    }
  });

  it('repairs a tampered or missing file', async () => {
    const bundle = await temp();
    entry.installEntry(bundle, appDir, fakeLaunch);
    const main = join(bundle, entry.ENTRY_DIR, 'main.cjs');

    await writeFile(main, '// tampered\n');
    expect(entry.entryIsCurrent(bundle, appDir, fakeLaunch)).toBe(false);
    expect(entry.installEntry(bundle, appDir, fakeLaunch)).toBe(true);
    expect(await readFile(main, 'utf8')).toBe(entry.entryFiles(appDir, fakeLaunch)['main.cjs']);

    await rm(join(bundle, entry.ENTRY_DIR, 'package.json'));
    expect(entry.entryIsCurrent(bundle, appDir, fakeLaunch)).toBe(false);
    expect(entry.installEntry(bundle, appDir, fakeLaunch)).toBe(true);
    expect(entry.entryIsCurrent(bundle, appDir, fakeLaunch)).toBe(true);
  });

  it('is not current for a different appDir and rewrites it', async () => {
    const bundle = await temp();
    entry.installEntry(bundle, appDir, fakeLaunch);
    const other = join(tmpdir(), 'other', 'app');
    expect(entry.entryIsCurrent(bundle, other, fakeLaunch)).toBe(false);
    expect(entry.installEntry(bundle, other, fakeLaunch)).toBe(true);
    expect(entry.entryIsCurrent(bundle, appDir, fakeLaunch)).toBe(false);
  });
});

describe('missingBuildMessage', () => {
  it('names npm start and the missing built main', () => {
    const appDir = join(tmpdir(), 'checkout', 'app');
    const message = launchModule.missingBuildMessage(appDir);
    expect(message).toContain('npm start');
    expect(message).toContain(join(appDir, launchModule.BUILT_MAIN));
  });
});

describe('isMain', () => {
  const self = pathToFileURL(BRAND_PATH).href;

  it('is true for the script own path', () => {
    expect(brand.isMain(self, BRAND_PATH)).toBe(true);
  });

  it('is false for a different file', () => {
    expect(brand.isMain(self, LAUNCH)).toBe(false);
  });

  it.each([[undefined], ['']])('is false for %j', (argv1) => {
    expect(brand.isMain(self, argv1)).toBe(false);
  });

  it('is false for a nonexistent path', async () => {
    const dir = await temp();
    expect(brand.isMain(self, join(dir, 'missing.mjs'))).toBe(false);
  });

  it('is true for a symlink to the script', async (ctx) => {
    const dir = await temp();
    const link = join(dir, 'link.mjs');
    try {
      await symlink(BRAND_PATH, link);
    } catch {
      ctx.skip();
    }
    expect(brand.isMain(self, link)).toBe(true);
  });

  it('importing the module does not throw', () => {
    expect(typeof brand.isMain).toBe('function');
  });
});

describe('showsErrorDialog', () => {
  it.each([
    [true, false],
    [false, true],
    [undefined, true],
  ])('stderr TTY %j -> %j', (tty, expected) => {
    expect(launchModule.showsErrorDialog(tty)).toBe(expected);
  });
});

describe('launch with the build missing', () => {
  it.each([
    ['a TTY', true, 0],
    ['not a TTY', undefined, 1],
  ])('stderr is %s: logs, shows the dialog %i time(s), exits 1', async (_name, isTTY, dialogCalls) => {
    // Arrange
    const appDir = await temp();
    const showErrorBox = vi.fn();
    const electronPath = nodeRequire.resolve('electron');
    const previous = nodeRequire.cache[electronPath];
    nodeRequire.cache[electronPath] = {
      id: electronPath,
      filename: electronPath,
      loaded: true,
      exports: { dialog: { showErrorBox } },
    } as unknown as NodeJS.Module;
    const originalArgv = process.argv;
    const ttyDescriptor = Object.getOwnPropertyDescriptor(process.stderr, 'isTTY');
    process.argv = [EXE];
    Object.defineProperty(process.stderr, 'isTTY', { value: isTTY, configurable: true, writable: true });
    const stop = new Error('exit called');
    const exit = vi.spyOn(process, 'exit').mockImplementation(() => {
      throw stop;
    });
    const error = vi.spyOn(console, 'error').mockImplementation(() => undefined);

    try {
      // Act
      await expect(launchModule.launch(appDir)).rejects.toBe(stop);

      // Assert
      expect(error).toHaveBeenCalledWith(launchModule.missingBuildMessage(appDir));
      expect(showErrorBox).toHaveBeenCalledTimes(dialogCalls);
      if (dialogCalls > 0) expect(showErrorBox.mock.calls[0]?.[1]).toContain('npm start');
      expect(exit).toHaveBeenCalledWith(1);
      expect(process.argv).toEqual([EXE]);
    } finally {
      process.argv = originalArgv;
      if (ttyDescriptor === undefined) delete (process.stderr as { isTTY?: boolean }).isTTY;
      else Object.defineProperty(process.stderr, 'isTTY', ttyDescriptor);
      if (previous === undefined) delete nodeRequire.cache[electronPath];
      else nodeRequire.cache[electronPath] = previous;
    }
  });
});
