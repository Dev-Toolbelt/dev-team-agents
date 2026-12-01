/**
 * The Docker Environment channels' logic (ADR-0081): what main refuses before it spawns anything,
 * the argv it builds, and the native confirmations that gate a write. The CLI is
 * `fixtures/fake-devteam-docker.mjs`, spawned for real, and its argv log is what is asserted.
 */
import { mkdtemp, readFile, realpath, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import {
  clampTail,
  dockerCleanApply,
  dockerLogs,
  dockerStop,
  parseDockerClean,
  parseDockerLogs,
  parseDockerProject,
  parseDockerStatus,
  parseDockerStop,
  parseDockerUsage,
} from '../src/cli/dockerOperations.js';
import { argvProblem, type CliContext } from '../src/cli/operations.js';
import {
  checkoutServices,
  cleanDialog,
  cleanProjects,
  createDockerHandlers,
  dockerServiceName,
  logsProblem,
  openablePortUrl,
  stopDialog,
  stopPlan,
  volumesDialog,
  type MessageBoxSpec,
} from '../src/main/dockerIpc.js';
import type { DockerCleanBody, DockerEngine, DockerStack, DockerStatus } from '../src/shared/api.js';

const FAKE = fileURLToPath(new URL('./fixtures/fake-devteam-docker.mjs', import.meta.url));
const skip = process.platform === 'win32';

const ENGINE: DockerEngine = {
  available: true,
  reason: null,
  product: 'docker-desktop',
  context: 'desktop-linux',
  endpoint: null,
  remote: false,
  server_version: '27.3',
  compose_version: '2.29',
};

function stack(overrides: Partial<DockerStack> = {}): DockerStack {
  return {
    project: 'app',
    working_dir: '/p',
    worktree: null,
    isolated: false,
    orphan: false,
    shared_name: false,
    services: [
      {
        service: 'web',
        container: 'app-web-1',
        state: 'running',
        health: null,
        started_at: null,
        uptime_seconds: 5,
        ports: [
          { host_ip: '127.0.0.1', host_port: 8080, container_port: 80, protocol: 'tcp', all_interfaces: false, url: 'http://localhost:8080' },
          { host_ip: '127.0.0.1', host_port: 5353, container_port: 53, protocol: 'udp', all_interfaces: false, url: null },
          { host_ip: '127.0.0.1', host_port: 9999, container_port: 99, protocol: 'tcp', all_interfaces: false, url: 'http://evil.example:9999' },
        ],
      },
    ],
    ...overrides,
  };
}

function status(overrides: Partial<DockerStatus> = {}): DockerStatus {
  return { engine: ENGINE, stacks: [stack()], orphans: [], warnings: [], ...overrides };
}

function cleanBody(projects: readonly string[], volumes: readonly string[] = ['data']): DockerCleanBody {
  return {
    engine: ENGINE,
    applied: false,
    volumes: false,
    orphans: projects.map((project) => ({ project, worktree: `/gone/${project}`, containers: ['c1'], networks: ['n1'], volumes: [...volumes] })),
    removed: [],
    skipped: [],
    failed: [],
  };
}

let root: string;
let logFile: string;
beforeEach(async () => {
  root = await realpath(await mkdtemp(join(tmpdir(), 'devteam-app-docker-ipc-')));
  logFile = join(root, 'argv.log');
});
afterEach(async () => {
  await rm(root, { recursive: true, force: true });
});

async function argvLog(): Promise<string[][]> {
  const text = await readFile(logFile, 'utf8').catch(() => '');
  return text.split('\n').filter(Boolean).map((line) => JSON.parse(line) as string[]);
}
const joined = async () => (await argvLog()).map((argv) => argv.join(' '));

interface Rig {
  readonly handlers: ReturnType<typeof createDockerHandlers>;
  readonly boxes: MessageBoxSpec[];
  readonly opened: string[];
  readonly resolve: ReturnType<typeof vi.fn>;
}

function rig(env: Record<string, unknown>, answers: readonly number[] = []): Rig {
  const ctx: CliContext = {
    binary: FAKE,
    cwd: root,
    env: { FAKE_DOCKER_LOG: logFile, ...Object.fromEntries(Object.entries(env).map(([key, value]) => [key, JSON.stringify(value)])) },
  };
  const boxes: MessageBoxSpec[] = [];
  const opened: string[] = [];
  const queue = [...answers];
  const resolve = vi.fn((id: string) => Promise.resolve(id === 'proj-1' ? { path: '/work/proj one' } : { ok: false as const, kind: 'refused' as const, message: 'unknown project', exitCode: null, command: 'devteam', durationMs: 0 }));
  const handlers = createDockerHandlers({
    context: () => Promise.resolve(ctx),
    resolveProject: resolve,
    showMessageBox: (spec) => {
      boxes.push(spec);
      return Promise.resolve({ response: queue.shift() ?? 1 });
    },
    openExternal: (url) => {
      opened.push(url);
      return Promise.resolve();
    },
  });
  return { handlers, boxes, opened, resolve };
}

describe('pure rules', () => {
  it('[spec:docker-integration#S55] accepts only a service name of the CLI pattern', () => {
    expect(dockerServiceName('web')).toBe('web');
    expect(dockerServiceName('my_svc-2.a')).toBe('my_svc-2.a');
    for (const bad of ['', '-x', '../x', 'a b', 'a;b', 'a'.repeat(201), 7, null, undefined, { a: 1 }]) expect(dockerServiceName(bad)).toBeNull();
  });

  it('[spec:docker-integration#S55] clamps the tail to 1-2000 and defaults it to 200', () => {
    expect(clampTail(0)).toBe(1);
    expect(clampTail(-5)).toBe(1);
    expect(clampTail(1)).toBe(1);
    expect(clampTail(2000)).toBe(2000);
    expect(clampTail(99_999)).toBe(2000);
    expect(clampTail(50.9)).toBe(50);
    for (const bad of ['10', NaN, Infinity, null, undefined]) expect(clampTail(bad)).toBe(200);
  });

  it('[spec:docker-integration#S55] allows logs only for services of this checkout in the last status', () => {
    const own = stack();
    const other = stack({ project: 'wt', worktree: '/wt', services: [{ ...own.services[0]!, service: 'worker' }] });
    const current = status({ stacks: [own, other] });
    expect(checkoutServices(current)).toEqual(['web']);
    expect(logsProblem(current, 'web')).toBeNull();
    expect(logsProblem(current, 'worker')).not.toBeNull();
    expect(logsProblem(current, 'db')).not.toBeNull();
    expect(logsProblem(undefined, 'web')).not.toBeNull();
  });

  it('[spec:docker-integration#S54] opens only a loopback TCP url the cached status gave', () => {
    const current = status();
    expect(openablePortUrl(current, 'web', 8080)).toBe('http://localhost:8080');
    expect(openablePortUrl(current, 'web', 5353)).toBeNull();
    expect(openablePortUrl(current, 'web', 9999)).toBeNull();
    expect(openablePortUrl(current, 'web', 1234)).toBeNull();
    expect(openablePortUrl(current, 'db', 8080)).toBeNull();
    expect(openablePortUrl(undefined, 'web', 8080)).toBeNull();
    for (const bad of ['8080', 0, 70_000, 80.5, NaN, null]) expect(openablePortUrl(current, 'web', bad)).toBeNull();
  });

  it('[spec:docker-integration#S54] refuses a port whose url is not exactly http://localhost:<port>', () => {
    for (const url of ['https://localhost:8080', 'http://localhost:8080/x', 'javascript:alert(1)', 'file:///etc/passwd', 'http://127.0.0.1:8080']) {
      const base = stack();
      const own = stack({ services: [{ ...base.services[0]!, ports: [{ host_ip: null, host_port: 8080, container_port: 80, protocol: 'tcp', all_interfaces: false, url }] }] });
      expect(openablePortUrl(status({ stacks: [own] }), 'web', 8080)).toBeNull();
    }
  });

  it('[spec:docker-integration#S56] plans a stop only for an available, local, unshared checkout', () => {
    expect(stopPlan(status())).toEqual({ stacks: [expect.objectContaining({ project: 'app' })] });
    expect(stopPlan(status({ engine: { ...ENGINE, available: false, reason: 'daemon_down' } }))).toHaveProperty('problem');
    expect(stopPlan(status({ engine: { ...ENGINE, remote: true } }))).toHaveProperty('problem');
    expect(stopPlan(status({ stacks: [stack({ shared_name: true })] }))).toHaveProperty('problem');
    const wtOnly = stopPlan(status({ stacks: [stack({ worktree: '/wt' })] }));
    expect(wtOnly).toEqual({ stacks: [] });
  });

  it('[spec:docker-integration#S57] lists only compose-shaped project names from the preview', () => {
    expect(cleanProjects(cleanBody(['ok_1', 'bad name', '--all', 'UPPER', 'a-b']))).toEqual(['ok_1', 'a-b']);
  });

  it('[spec:docker-integration#S56] [spec:docker-integration#S57] dialogs default to Cancel and name what they touch', () => {
    const dialogs = [stopDialog([stack()]), cleanDialog(cleanBody(['o1']), false), volumesDialog(['data', 'cache'])];
    for (const spec of dialogs) {
      expect(spec.defaultId).toBe(1);
      expect(spec.cancelId).toBe(1);
      expect(spec.buttons[1]).toBe('Cancel');
    }
    expect(dialogs[0]!.detail).toContain('app');
    expect(dialogs[0]!.detail).toContain('Volumes are kept');
    expect(dialogs[1]!.detail).toContain('o1');
    expect(dialogs[2]!.detail).toContain('cannot be undone');
    expect(dialogs[2]!.detail).toContain('cache');
  });
});

describe('the argv', () => {
  it('[spec:docker-integration#S60] admits the docker commands with their own flags and nothing else', () => {
    expect(argvProblem(['docker', 'status', '--path', '/p', '--orphans'])).toBeNull();
    expect(argvProblem(['docker', 'logs', 'web', '--path', '/p', '--tail', '5', '--errors'])).toBeNull();
    expect(argvProblem(['docker', 'stop', '--path', '/p'])).toBeNull();
    expect(argvProblem(['docker', 'clean', '--apply', '--orphans', '--path', '/p', '--project', 'a', '--project', 'b', '--volumes'])).toBeNull();
    expect(argvProblem(['docker', 'clean', '--all', '--path', '/p'])).not.toBeNull();
    expect(argvProblem(['docker', 'status', '--all'])).not.toBeNull();
    expect(argvProblem(['docker', 'start', '--path', '/p'])).not.toBeNull();
    expect(argvProblem(['docker', 'up', '--path', '/p'])).not.toBeNull();
  });

  it.skipIf(skip)('[spec:docker-integration#S56] builds `docker stop --path <root> --json`', async () => {
    const ctx: CliContext = { binary: FAKE, cwd: root, env: { FAKE_DOCKER_LOG: logFile, FAKE_DOCKER_STOP: JSON.stringify({ engine: ENGINE, stopped: [], failed: [] }) } };
    const result = await dockerStop(ctx, '/work/proj one');
    expect(result.ok).toBe(true);
    expect(await argvLog()).toEqual([['docker', 'stop', '--path', '/work/proj one', '--json']]);
  });

  it.skipIf(skip)('[spec:docker-integration#S57] builds `docker clean --apply --orphans --path <root> --project <each> [--volumes] --json`', async () => {
    const ctx: CliContext = { binary: FAKE, cwd: root, env: { FAKE_DOCKER_LOG: logFile, FAKE_DOCKER_APPLY: JSON.stringify(cleanBody(['a', 'b'])) } };
    await dockerCleanApply(ctx, '/r', ['a', 'b'], true);
    await dockerCleanApply(ctx, '/r', ['a'], false);
    expect(await argvLog()).toEqual([
      ['docker', 'clean', '--apply', '--orphans', '--path', '/r', '--project', 'a', '--project', 'b', '--volumes', '--json'],
      ['docker', 'clean', '--apply', '--orphans', '--path', '/r', '--project', 'a', '--json'],
    ]);
  });

  it.skipIf(skip)('[spec:docker-integration#S57] refuses an empty or malformed project list without spawning', async () => {
    const ctx: CliContext = { binary: FAKE, cwd: root, env: { FAKE_DOCKER_LOG: logFile } };
    expect((await dockerCleanApply(ctx, '/r', [], false)).ok).toBe(false);
    expect((await dockerCleanApply(ctx, '/r', ['--all'], false)).ok).toBe(false);
    expect((await dockerCleanApply(ctx, '/r', ['Bad Name'], false)).ok).toBe(false);
    expect(await argvLog()).toEqual([]);
  });

  it.skipIf(skip)('[spec:docker-integration#S55] refuses a bad service name and clamps the tail in the logs argv', async () => {
    const ctx: CliContext = { binary: FAKE, cwd: root, env: { FAKE_DOCKER_LOG: logFile, FAKE_DOCKER_LOGS: JSON.stringify({ engine: ENGINE, lines: [], tail: 2000 }) } };
    expect((await dockerLogs(ctx, '/r', '../x', 10, false)).ok).toBe(false);
    await dockerLogs(ctx, '/r', 'web', 99_999, true);
    expect(await argvLog()).toEqual([['docker', 'logs', 'web', '--path', '/r', '--tail', '2000', '--errors', '--json']]);
  });
});

describe('the parsers', () => {
  it('[spec:docker-integration#S53] read the documents the screen needs and report a missing key', () => {
    expect(parseDockerStatus({ engine: ENGINE, stacks: [stack()], orphans: [] })).toMatchObject({ stacks: [{ project: 'app' }], orphans: [], warnings: [] });
    expect(typeof parseDockerStatus({ stacks: [] })).toBe('string');
    expect(typeof parseDockerStatus({ engine: ENGINE })).toBe('string');
    expect(parseDockerProject({ has_compose: false })).toEqual({ has_compose: false });
    expect(typeof parseDockerProject({})).toBe('string');
    expect(parseDockerUsage({ engine: ENGINE, projects: [{ images_bytes: 1 }] })).toMatchObject({ projects: [{ images_bytes: 1, volumes_bytes: null }] });
    expect(typeof parseDockerLogs({ engine: ENGINE, lines: [] })).toBe('string');
    expect(typeof parseDockerStop({ engine: ENGINE })).toBe('string');
    expect(typeof parseDockerClean({ engine: ENGINE })).toBe('string');
  });

  it('[spec:docker-integration#S59] read an unreadable remote or shared flag as the cautious value', () => {
    const parsed = parseDockerStatus({ engine: { available: true }, stacks: [{ project: 'a', services: [] }] });
    expect(parsed).toMatchObject({ engine: { remote: true }, stacks: [{ shared_name: true }] });
  });
});

describe.skipIf(skip)('the status, usage and logs handlers', () => {
  it('[spec:docker-integration#S53] reads status with --orphans on the resolved folder and never on a renderer path', async () => {
    const { handlers, resolve } = rig({ FAKE_DOCKER_STATUS: status() });
    const result = await handlers.status('proj-1');
    expect(result.ok && result.data.status.stacks).toHaveLength(1);
    expect(resolve).toHaveBeenCalledWith('proj-1');
    expect(await joined()).toEqual(['docker status --path /work/proj one --orphans --json']);
  });

  it('[spec:docker-integration#S60] refuses an unknown project, a non-string id and a path-like id before spawning', async () => {
    const { handlers } = rig({ FAKE_DOCKER_STATUS: status() });
    expect((await handlers.status('nope')).ok).toBe(false);
    expect((await handlers.status({ path: '/etc' })).ok).toBe(false);
    expect((await handlers.status('')).ok).toBe(false);
    expect((await handlers.stop(undefined)).ok).toBe(false);
    expect((await handlers.cleanOrphans(7, false)).ok).toBe(false);
    expect(await argvLog()).toEqual([]);
  });

  it('[spec:docker-integration#S53] asks the project only when nothing runs, to tell "no compose file" apart', async () => {
    const empty = rig({ FAKE_DOCKER_STATUS: status({ stacks: [] }), FAKE_DOCKER_PROJECT: { has_compose: false } });
    const answer = await empty.handlers.status('proj-1');
    expect(answer.ok && answer.data.project).toEqual({ has_compose: false });
    expect(await joined()).toEqual(['docker status --path /work/proj one --orphans --json', 'docker project --path /work/proj one --json']);
  });

  it('[spec:docker-integration#S53] skips the project read when stacks exist', async () => {
    const running = rig({ FAKE_DOCKER_STATUS: status() });
    const answer = await running.handlers.status('proj-1');
    expect(answer.ok && answer.data.project).toBeNull();
    expect(await argvLog()).toHaveLength(1);
  });

  it('[spec:docker-integration#S53] reads usage through the CLI only', async () => {
    const { handlers } = rig({ FAKE_DOCKER_USAGE: { engine: ENGINE, projects: [], unattributed: {}, totals: {} } });
    const result = await handlers.usage('proj-1');
    expect(result.ok).toBe(true);
    expect(await joined()).toEqual(['docker usage --path /work/proj one --json']);
  });

  it('[spec:docker-integration#S55] refuses logs before a status was read, for an unknown or malformed service, and for a worktree stack', async () => {
    const wt = stack({ project: 'wt', worktree: '/wt', services: [{ ...stack().services[0]!, service: 'worker' }] });
    const { handlers } = rig({ FAKE_DOCKER_STATUS: status({ stacks: [stack(), wt] }), FAKE_DOCKER_LOGS: { engine: ENGINE, lines: ['x'], tail: 200 } });
    expect((await handlers.logs('proj-1', 'web', 200, false)).ok).toBe(false);
    await handlers.status('proj-1');
    for (const service of ['db', 'worker', '../web', 'web;ls', 5, null]) {
      expect((await handlers.logs('proj-1', service, 200, false)).ok, String(service)).toBe(false);
    }
    expect((await handlers.logs('proj-1', 'web', 99_999, true)).ok).toBe(true);
    expect((await handlers.logs('proj-1', 'web', 'many', 'yes')).ok).toBe(true);
    const logs = (await joined()).filter((line) => line.startsWith('docker logs'));
    expect(logs).toEqual([
      'docker logs web --path /work/proj one --tail 2000 --errors --json',
      'docker logs web --path /work/proj one --tail 200 --json',
    ]);
  });
});

describe.skipIf(skip)('openPort', () => {
  it('[spec:docker-integration#S54] opens a loopback TCP port of the cached status in the browser', async () => {
    const { handlers, opened } = rig({ FAKE_DOCKER_STATUS: status() });
    await handlers.status('proj-1');
    expect(await handlers.openPort('proj-1', 'web', 8080)).toEqual({ ok: true });
    expect(opened).toEqual(['http://localhost:8080']);
  });

  it('[spec:docker-integration#S54] refuses everything else and opens nothing', async () => {
    const { handlers, opened } = rig({ FAKE_DOCKER_STATUS: status() });
    expect((await handlers.openPort('proj-1', 'web', 8080)).ok).toBe(false);
    await handlers.status('proj-1');
    for (const [service, port] of [['web', 5353], ['web', 9999], ['web', 22], ['db', 8080], ['web', '8080'], ['../web', 8080], [null, 8080]] as const) {
      expect((await handlers.openPort('proj-1', service, port)).ok, `${String(service)}:${String(port)}`).toBe(false);
    }
    expect((await handlers.openPort('nope', 'web', 8080)).ok).toBe(false);
    expect(opened).toEqual([]);
  });
});

describe.skipIf(skip)('stop', () => {
  const stopped = { engine: ENGINE, stopped: [{ project: 'app', services: ['web'] }], failed: [], volumes_kept: true, nothing_running: false };

  it('[spec:docker-integration#S56] runs no write when the native dialog is cancelled', async () => {
    const { handlers, boxes } = rig({ FAKE_DOCKER_STATUS: status(), FAKE_DOCKER_STOP: stopped }, [1]);
    const result = await handlers.stop('proj-1');
    expect(result.ok && result.data).toEqual({ outcome: 'cancelled' });
    expect(boxes).toHaveLength(1);
    expect(await joined()).toEqual(['docker status --path /work/proj one --orphans --json']);
  });

  it('[spec:docker-integration#S56] stops with the canonical argv once confirmed', async () => {
    const { handlers, boxes } = rig({ FAKE_DOCKER_STATUS: status(), FAKE_DOCKER_STOP: stopped }, [0]);
    const result = await handlers.stop('proj-1');
    expect(result.ok && result.data.outcome).toBe('done');
    expect(boxes[0]!.detail).toContain('app');
    expect(await joined()).toEqual(['docker status --path /work/proj one --orphans --json', 'docker stop --path /work/proj one --json']);
  });

  it('[spec:docker-integration#S56] runs no write and shows no dialog when nothing of this checkout runs', async () => {
    const { handlers, boxes } = rig({ FAKE_DOCKER_STATUS: status({ stacks: [stack({ worktree: '/wt' })] }) }, [0]);
    const result = await handlers.stop('proj-1');
    expect(result.ok && result.data).toMatchObject({ outcome: 'done', body: { nothing_running: true, stopped: [] } });
    expect(boxes).toEqual([]);
    expect((await joined()).some((line) => line.startsWith('docker stop'))).toBe(false);
  });

  it('[spec:docker-integration#S59] refuses to stop for an unavailable engine, a remote context or a shared name', async () => {
    const cases = [
      status({ engine: { ...ENGINE, available: false, reason: 'daemon_down' }, stacks: [] }),
      status({ engine: { ...ENGINE, remote: true } }),
      status({ stacks: [stack({ shared_name: true })] }),
    ];
    for (const current of cases) {
      const { handlers, boxes } = rig({ FAKE_DOCKER_STATUS: current }, [0]);
      const result = await handlers.stop('proj-1');
      expect(result.ok).toBe(false);
      expect(boxes).toEqual([]);
    }
    expect((await joined()).some((line) => line.startsWith('docker stop'))).toBe(false);
  });
});

describe.skipIf(skip)('clean orphans', () => {
  const applied = { ...cleanBody(['o1', 'o2']), applied: true };

  it('[spec:docker-integration#S57] runs no write when the first dialog is cancelled', async () => {
    const { handlers, boxes } = rig({ FAKE_DOCKER_CLEAN: cleanBody(['o1']), FAKE_DOCKER_APPLY: applied }, [1]);
    const result = await handlers.cleanOrphans('proj-1', false);
    expect(result.ok && result.data).toEqual({ outcome: 'cancelled' });
    expect(boxes).toHaveLength(1);
    expect((await joined()).some((line) => line.includes('--apply'))).toBe(false);
  });

  it('[spec:docker-integration#S57] removes the confirmed orphans, keeping volumes, with one dialog', async () => {
    const { handlers, boxes } = rig({ FAKE_DOCKER_CLEAN: cleanBody(['o1', 'o2']), FAKE_DOCKER_APPLY: applied }, [0]);
    const result = await handlers.cleanOrphans('proj-1', false);
    expect(result.ok && result.data.outcome).toBe('done');
    expect(boxes).toHaveLength(1);
    expect(await joined()).toEqual([
      'docker clean --orphans --path /work/proj one --json',
      'docker clean --apply --orphans --path /work/proj one --project o1 --project o2 --json',
    ]);
  });

  it('[spec:docker-integration#S57] asks a second dialog for volumes and passes --volumes only when it is confirmed', async () => {
    const yes = rig({ FAKE_DOCKER_CLEAN: cleanBody(['o1']), FAKE_DOCKER_APPLY: applied }, [0, 0]);
    await yes.handlers.cleanOrphans('proj-1', true);
    expect(yes.boxes.map((box) => box.title)).toEqual(['Remove orphan stacks', 'Remove volumes']);
    expect((await joined()).at(-1)).toBe('docker clean --apply --orphans --path /work/proj one --project o1 --volumes --json');
  });

  it('[spec:docker-integration#S57] keeps the volumes when only the second dialog is dismissed', async () => {
    const { handlers, boxes } = rig({ FAKE_DOCKER_CLEAN: cleanBody(['o1']), FAKE_DOCKER_APPLY: applied }, [0, 1]);
    await handlers.cleanOrphans('proj-1', true);
    expect(boxes).toHaveLength(2);
    expect((await joined()).at(-1)).toBe('docker clean --apply --orphans --path /work/proj one --project o1 --json');
  });

  it('[spec:docker-integration#S57] shows no volumes dialog when the orphans have no volumes', async () => {
    const { handlers, boxes } = rig({ FAKE_DOCKER_CLEAN: cleanBody(['o1'], []), FAKE_DOCKER_APPLY: applied }, [0]);
    await handlers.cleanOrphans('proj-1', true);
    expect(boxes).toHaveLength(1);
    expect((await joined()).at(-1)).not.toContain('--volumes');
  });

  it('[spec:docker-integration#S57] passes only compose-shaped project names from the preview', async () => {
    const { handlers } = rig({ FAKE_DOCKER_CLEAN: cleanBody(['good', '--all', 'Bad Name']), FAKE_DOCKER_APPLY: applied }, [0]);
    await handlers.cleanOrphans('proj-1', false);
    expect((await joined()).at(-1)).toBe('docker clean --apply --orphans --path /work/proj one --project good --json');
  });

  it('[spec:docker-integration#S57] runs no write and shows no dialog when there are no orphans', async () => {
    const { handlers, boxes } = rig({ FAKE_DOCKER_CLEAN: cleanBody([]) }, [0]);
    const result = await handlers.cleanOrphans('proj-1', true);
    expect(result.ok && result.data.outcome).toBe('done');
    expect(boxes).toEqual([]);
    expect(await joined()).toEqual(['docker clean --orphans --path /work/proj one --json']);
  });

  it('[spec:docker-integration#S59] refuses for an unavailable or remote engine and for a non-boolean volumes flag', async () => {
    for (const engine of [{ ...ENGINE, available: false, reason: 'daemon_down' as const }, { ...ENGINE, remote: true }]) {
      const { handlers, boxes } = rig({ FAKE_DOCKER_CLEAN: { ...cleanBody(['o1']), engine }, FAKE_DOCKER_APPLY: applied }, [0]);
      expect((await handlers.cleanOrphans('proj-1', false)).ok).toBe(false);
      expect(boxes).toEqual([]);
    }
    const { handlers } = rig({ FAKE_DOCKER_CLEAN: cleanBody(['o1']) }, [0]);
    expect((await handlers.cleanOrphans('proj-1', 'yes')).ok).toBe(false);
    expect((await joined()).some((line) => line.includes('--apply'))).toBe(false);
  });
});
