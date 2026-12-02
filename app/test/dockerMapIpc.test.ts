/**
 * `devteam:docker-map` (ADR-0085): the one Docker channel that edits a committed file, `.dev-team-agents/project.json`.
 * Main refuses a path that is not a plain relative POSIX path before it spawns anything; the CLI is the real
 * validator and its exit-2 refusals come back with their reason. The CLI is `fixtures/fake-devteam-docker.mjs`.
 */
import { mkdtemp, readFile, realpath, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { mappablePath, parseDockerMap } from '../src/cli/dockerOperations.js';
import type { CliContext } from '../src/cli/operations.js';
import { argvProblem } from '../src/cli/operations.js';
import { createDockerHandlers } from '../src/main/dockerIpc.js';

const FAKE = fileURLToPath(new URL('./fixtures/fake-devteam-docker.mjs', import.meta.url));

// This fixture is JavaScript, while the installed CLI is Python on Windows.
vi.mock(import('../src/cli/launch.js'), async (importOriginal) => {
  const actual = await importOriginal();
  return {
    ...actual,
    launchCommand: (...args: Parameters<typeof actual.launchCommand>) => args[0] === FAKE
      ? { command: process.execPath, args: [args[0], ...args[1]] }
      : actual.launchCommand(...args),
  };
});

let root: string;
let logFile: string;
beforeEach(async () => {
  root = await realpath(await mkdtemp(join(tmpdir(), 'devteam-app-docker-map-')));
  logFile = join(root, 'argv.log');
});
afterEach(async () => {
  await rm(root, { recursive: true, force: true });
});

async function argvLog(): Promise<string[][]> {
  const text = await readFile(logFile, 'utf8').catch(() => '');
  return text.split('\n').filter(Boolean).map((line) => JSON.parse(line) as string[]);
}

function rig(env: Record<string, unknown>, focused = true) {
  const ctx: CliContext = {
    binary: FAKE,
    cwd: root,
    env: { FAKE_DOCKER_LOG: logFile, ...Object.fromEntries(Object.entries(env).map(([key, value]) => [key, JSON.stringify(value)])) },
  };
  const boxes: unknown[] = [];
  const logged: string[] = [];
  return {
    boxes,
    handlers: createDockerHandlers({
      context: () => Promise.resolve(ctx),
      resolveProject: (id: string) => Promise.resolve(id === 'proj-1' ? { path: '/work/proj one' } : { ok: false as const, kind: 'refused' as const, message: 'unknown project', exitCode: null, command: 'devteam', durationMs: 0 }),
      showMessageBox: (spec) => {
        boxes.push(spec);
        return Promise.resolve({ response: 1 });
      },
      openExternal: vi.fn(() => Promise.resolve()),
      appWindowFocused: () => focused,
      log: (message) => logged.push(message),
    }),
    logged,
  };
}

const PARSED = { project_file: '.dev-team-agents/project.json', cleared: false, files_source: 'mapped', mapped_files: ['infra/compose.yml'], config_files: ['/work/proj one/infra/compose.yml'] };
const BODY = { project_file: '.dev-team-agents/project.json', applied: true, cleared: false, committed: false, files_source: 'mapped', mapped_files: ['infra/compose.yml'], config_files: ['/work/proj one/infra/compose.yml'] };

describe('mappablePath', () => {
  it('accepts a plain relative POSIX path', () => {
    expect(mappablePath('infra/compose.yml')).toBe('infra/compose.yml');
    expect(mappablePath('compose.dev.yaml')).toBe('compose.dev.yaml');
  });

  it.each([
    ['an absolute path', '/etc/compose.yml'],
    ['a drive path', 'C:/x/compose.yml'],
    ['a backslash', 'infra\\compose.yml'],
    ['a parent segment', '../compose.yml'],
    ['an inner parent segment', 'infra/../../compose.yml'],
    ['an empty segment', 'infra//compose.yml'],
    ['a trailing slash', 'infra/'],
    ['a leading dash', '-f.yml'],
    ['an empty string', ''],
    ['a NUL', 'a\0b.yml'],
    ['a very long path', `${'a'.repeat(501)}.yml`],
    ['a non-string', 7],
  ])('refuses %s', (_name, value) => {
    expect(mappablePath(value)).toBeNull();
  });
});

describe('devteam:docker-map', () => {
  it('refuses every unsafe path before it spawns anything, with a message and no CLI call', async () => {
    const { handlers } = rig({ FAKE_DOCKER_MAP: BODY });
    for (const bad of ['/etc/x.yml', 'a\\b.yml', '../x.yml', 'a/../x.yml', 'a//b.yml', '-x.yml', '']) {
      const refused = await handlers.map('proj-1', { files: [bad] });
      expect(refused.ok, bad).toBe(false);
      expect(!refused.ok && refused.kind).toBe('refused');
    }
    expect((await handlers.map('proj-1', { files: ['a.yml', 'a.yml'] })).ok).toBe(false);
    expect((await handlers.map('proj-1', { files: [] })).ok).toBe(false);
    expect((await handlers.map('proj-1', { files: ['a.yml'], clear: true })).ok).toBe(false);
    expect((await handlers.map('proj-1', null)).ok).toBe(false);
    expect((await handlers.map('proj-1', 'x')).ok).toBe(false);
    expect((await handlers.map('proj-9', { files: ['a.yml'] })).ok).toBe(false);
    expect(await argvLog()).toEqual([]);
  });

  it('refuses, and logs it, when no app window has focus', async () => {
    const { handlers, logged } = rig({ FAKE_DOCKER_MAP: BODY }, false);
    const refused = await handlers.map('proj-1', { files: ['infra/compose.yml'] });
    expect(refused.ok).toBe(false);
    expect(logged).toEqual(['docker map refused: app window not focused']);
    expect(await argvLog()).toEqual([]);
  });

  it('sends the files as --apply --path <root> --file …, and parses the success body', async () => {
    const { handlers } = rig({ FAKE_DOCKER_MAP: BODY });
    const answer = await handlers.map('proj-1', { files: ['infra/compose.yml', 'infra/db.yml'] });
    expect(answer.ok && answer.data).toEqual(PARSED);
    const [argv] = await argvLog();
    expect(argv?.slice(0, 3)).toEqual(['docker', 'map', '--apply']);
    expect(argv).toEqual(expect.arrayContaining(['--path', '/work/proj one', '--file', 'infra/compose.yml', '--file', 'infra/db.yml']));
    expect(argv).not.toContain('--clear');
    expect(argvProblem((argv ?? []).filter((word) => word !== '--json'))).toBeNull();
  });

  it('clears with --clear and no --file', async () => {
    const { handlers } = rig({ FAKE_DOCKER_MAP: { ...BODY, cleared: true, files_source: 'root', mapped_files: [] } });
    const answer = await handlers.map('proj-1', { clear: true });
    expect(answer.ok && answer.data.cleared).toBe(true);
    const [argv] = await argvLog();
    expect(argv).toContain('--clear');
    expect(argv).not.toContain('--file');
  });

  it('returns the exit-2 reasons of the CLI untouched', async () => {
    for (const reason of ['file_or_clear', 'apply_required', 'invalid_mapping']) {
      const { handlers } = rig({ FAKE_DOCKER_MAP_ERROR: { error: 'refused', exit_code: 2, details: { reason } } });
      const refused = await handlers.map('proj-1', { files: ['infra/compose.yml'] });
      expect(refused.ok, reason).toBe(false);
      expect(!refused.ok && refused.exitCode, reason).toBe(2);
      expect(!refused.ok && refused.reason, reason).toBe(reason);
    }
  });
});

describe('parseDockerMap', () => {
  it('reads the body, caps the lists and drops what is not a string', () => {
    expect(parseDockerMap({ ok: true, ...BODY })).toEqual(PARSED);
    const parsed = parseDockerMap({ ok: true, applied: true, files_source: 'weird', mapped_files: ['a.yml', 3, ''], config_files: 'x' });
    expect(parsed).toEqual({ project_file: '.dev-team-agents/project.json', cleared: false, files_source: null, mapped_files: ['a.yml'], config_files: [] });
  });

  it('reports a body that was not applied as a contract problem', () => {
    expect(typeof parseDockerMap({ ok: true, applied: false })).toBe('string');
    expect(typeof parseDockerMap({ ok: false, applied: true })).toBe('string');
  });
});
