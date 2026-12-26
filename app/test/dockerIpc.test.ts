/**
 * The Docker channels' logic (ADR-0081): what main refuses before it spawns anything,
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
  DOCKER_UP_APPLY_TIMEOUT_MS,
  dockerCleanApply,
  dockerDown,
  dockerDownStream,
  dockerLogs,
  dockerStop,
  dockerUpApply,
  dockerUpApplyStream,
  dockerUpPreview,
  parseDockerClean,
  parseDockerDown,
  parseDockerLogs,
  parseDockerProject,
  parseDockerStatus,
  parseDockerStop,
  parseDockerUp,
  parseDockerUsage,
} from '../src/cli/dockerOperations.js';
import { argvProblem, type CliContext } from '../src/cli/operations.js';
import {
  checkoutServices,
  cleanDialog,
  cleanProjects,
  createDockerHandlers,
  dockerServiceName,
  downDialog,
  knownStack,
  logsProblem,
  openablePortUrl,
  riskLine,
  sinkFor,
  startStopProblem,
  stopDialog,
  stopPlan,
  upDialog,
  volumesDialog,
  type MessageBoxSpec,
} from '../src/main/dockerIpc.js';
import type { DockerCleanBody, DockerEngine, DockerStack, DockerStatus, DockerUpBody } from '../src/shared/api.js';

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
    config_files: ['/p/compose.yaml'],
    services: [
      {
        service: 'web',
        container: 'app-web-1',
        state: 'running',
        health: null,
        started_at: null,
        uptime_seconds: 5,
        ports: [
          { host_ip: '127.0.0.1', host_ips: ['127.0.0.1'], host_port: 8080, container_port: 80, protocol: 'tcp', all_interfaces: false, url: 'http://localhost:8080' },
          { host_ip: '127.0.0.1', host_ips: ['127.0.0.1'], host_port: 5353, container_port: 53, protocol: 'udp', all_interfaces: false, url: null },
          { host_ip: '127.0.0.1', host_ips: ['127.0.0.1'], host_port: 9999, container_port: 99, protocol: 'tcp', all_interfaces: false, url: 'http://evil.example:9999' },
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

const DIGEST = 'a'.repeat(64);

function upBody(overrides: Partial<DockerUpBody> = {}): DockerUpBody {
  return {
    engine: ENGINE,
    applied: false,
    project: 'app',
    new_stack: false,
    working_dir: '/p',
    worktree: null,
    config_files: ['/p/compose.yaml', '/p/compose.dev.yaml'],
    services: [
      { service: 'web', state: 'running' },
      { service: 'db', state: null },
    ],
    risks: [],
    config_digest: DIGEST,
    included_files: [],
    started: [],
    failed: [],
    ...overrides,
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
    appWindowFocused: () => true,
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
      const own = stack({ services: [{ ...base.services[0]!, ports: [{ host_ip: null, host_ips: [], host_port: 8080, container_port: 80, protocol: 'tcp', all_interfaces: false, url }] }] });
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
    expect(argvProblem(['docker', 'up', '--path', '/p'])).toBeNull();
    expect(argvProblem(['docker', 'up', '--apply', '--path', '/p', '--project', 'app'])).toBeNull();
    expect(argvProblem(['docker', 'down', '--path', '/p', '--project', 'app'])).toBeNull();
    expect(argvProblem(['docker', 'up', '--apply', '--path', '/p', '--all'])).not.toBeNull();
    expect(argvProblem(['docker', 'down', '--path', '/p', '--volumes'])).not.toBeNull();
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
    expect(parseDockerProject({ has_compose: false })).toEqual({ has_compose: false, files_source: null, mapped_files: [], mapping_error: null, candidates: [], files_in_use: [], root_file: null });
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
    expect(await joined()).toEqual(['docker status --path /work/proj one --orphans --json', 'docker project --path /work/proj one --json']);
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
    expect(answer.ok && answer.data.project).toEqual({ has_compose: false, files_source: null, mapped_files: [], mapping_error: null, candidates: [], files_in_use: [], root_file: null });
    expect(await joined()).toEqual(['docker status --path /work/proj one --orphans --json', 'docker project --path /work/proj one --json']);
  });

  it('[spec:docker-integration#S53] reads the project when an own stack has no compose files, so the mapping control can show', async () => {
    const running = rig({ FAKE_DOCKER_STATUS: status({ stacks: [stack({ config_files: [] })] }), FAKE_DOCKER_PROJECT: { has_compose: false, files_source: 'none', candidates: ['infra/compose.yml'] } });
    const answer = await running.handlers.status('proj-1');
    expect(answer.ok && answer.data.status.stacks).toHaveLength(1);
    expect(answer.ok && answer.data.project?.files_source).toBe('none');
    expect(await joined()).toEqual(['docker status --path /work/proj one --orphans --json', 'docker project --path /work/proj one --json']);
  });

  it('[spec:docker-integration#S96] reads the project once, reuses it on a poll, and reads it again only when the tab asks', async () => {
    const { handlers } = rig({ FAKE_DOCKER_STATUS: status(), FAKE_DOCKER_PROJECT: { has_compose: true, files_source: 'root', files_in_use: ['compose.yaml'], root_file: 'compose.yaml' } });
    const first = await handlers.status('proj-1');
    expect(first.ok && first.data.project).toMatchObject({ files_source: 'root', files_in_use: ['compose.yaml'], root_file: 'compose.yaml' });
    await handlers.status('proj-1');
    await handlers.status('proj-1', false);
    expect((await joined()).filter((line) => line.startsWith('docker project'))).toHaveLength(1);
    await handlers.status('proj-1', true);
    expect((await joined()).filter((line) => line.startsWith('docker project'))).toHaveLength(2);
  });

  it('[spec:docker-integration#S96] reads the project of a checkout whose stacks all carry compose files, and of one without a stack', async () => {
    const running = rig({ FAKE_DOCKER_STATUS: status(), FAKE_DOCKER_PROJECT: { has_compose: true, files_source: 'mapped', mapped_files: ['infra/compose.yml'], files_in_use: ['infra/compose.yml'] } });
    const answer = await running.handlers.status('proj-1');
    expect(answer.ok && answer.data.project?.files_in_use).toEqual(['infra/compose.yml']);
    const idle = rig({ FAKE_DOCKER_STATUS: status({ stacks: [] }) });
    expect((await idle.handlers.status('proj-1')).ok).toBe(true);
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

describe('the up and down documents', () => {
  it('[spec:docker-integration#S76] read the preview and the result, keeping only the fields the dialog needs', () => {
    const parsed = parseDockerUp({ ...upBody({ risks: [{ service: 'web', flag: 'privileged', detail: null }] }), env: { SECRET: 'x' } });
    expect(parsed).toMatchObject({ applied: false, project: 'app', config_files: ['/p/compose.yaml', '/p/compose.dev.yaml'], risks: [{ service: 'web', flag: 'privileged' }] });
    expect(parsed).not.toHaveProperty('env');
    expect(typeof parseDockerUp({ engine: ENGINE })).toBe('string');
    expect(parseDockerDown({ engine: ENGINE, project: 'app', stopped: ['web'], failed: [], volumes_kept: true })).toMatchObject({ project: 'app', stopped: ['web'] });
    expect(typeof parseDockerDown({ engine: ENGINE })).toBe('string');
  });

  it('[spec:docker-integration#S72] reads host_ips, falling back to the one host_ip', () => {
    const service = { service: 'web', ports: [{ host_ip: '0.0.0.0', host_ips: ['0.0.0.0', '::'], host_port: 80, container_port: 80, protocol: 'tcp', all_interfaces: true, url: 'http://localhost:80' }, { host_ip: '127.0.0.1', host_port: 81, container_port: 81, protocol: 'tcp' }] };
    const parsed = parseDockerStatus({ engine: ENGINE, stacks: [{ project: 'a', config_files: ['/p/compose.yaml'], services: [service] }] });
    expect(typeof parsed).not.toBe('string');
    if (typeof parsed === 'string') return;
    expect(parsed.stacks[0]!.config_files).toEqual(['/p/compose.yaml']);
    expect(parsed.stacks[0]!.services[0]!.ports.map((port) => port.host_ips)).toEqual([['0.0.0.0', '::'], ['127.0.0.1']]);
  });

  it('[spec:docker-integration#S73] keeps an unmeasured size as null and defaults the mode to fast', () => {
    const parsed = parseDockerUsage({ engine: ENGINE, mode: 'fast', projects: [{ containers_bytes: 5, images_bytes: 7, volumes_bytes: null, volumes_count: 2, reclaimable_bytes: null }], unattributed: {}, totals: {} });
    expect(parsed).toMatchObject({ mode: 'fast', projects: [{ containers_bytes: 5, volumes_bytes: null, volumes_count: 2 }], totals: { volumes_bytes: null, containers_bytes: null } });
    expect(parseDockerUsage({ engine: ENGINE, projects: [], unattributed: {}, totals: {} })).toMatchObject({ mode: 'fast' });
  });
});

describe('the up and down dialogs', () => {
  it('[spec:docker-integration#S76] lists the folder, compose files relative to it, services and the risks, and defaults to Cancel', () => {
    const risks = [
      { service: 'web', flag: 'privileged', detail: null },
      { service: 'web', flag: 'docker_socket_mount', detail: null },
      { service: 'db', flag: 'cap_add', detail: 'NET_ADMIN' },
      { service: 'db', flag: 'build', detail: './db' },
      { service: 'web', flag: 'all_interfaces_port', detail: '8080' },
    ];
    const risky = upDialog(upBody({ risks }), 'app');
    expect(risky.type).toBe('warning');
    expect(risky.message).toBe('Start app?');
    expect(risky.detail).toContain('Folder: /p');
    expect(risky.detail).toContain('compose.yaml\ncompose.dev.yaml');
    expect(risky.detail).not.toContain('/p/compose.yaml');
    expect(risky.detail).toContain('Services:\nweb\ndb');
    for (const line of ['web: runs privileged', "web: mounts the Docker socket", 'db: adds capabilities NET_ADMIN', 'db: builds an image from ./db (its Dockerfile steps run)', 'web: publishes port 8080 on every network interface']) {
      expect(risky.detail).toContain(line);
    }
    expect(risky.detail).toContain('Runs docker compose up -d. Missing images are pulled or built; volumes are kept.');
    expect([risky.defaultId, risky.cancelId, risky.buttons[1]]).toEqual([1, 1, 'Cancel']);
    const calm = upDialog(upBody(), 'app');
    expect(calm.type).toBe('question');
    expect(calm.detail).not.toContain('Check before starting');
    expect(riskLine({ service: 's', flag: 'host_root_mount', detail: null })).toBe("s: mounts the host's root folder");
  });

  it('[spec:docker-integration#S84] renders any risk flag generically, with or without a detail, and strips control characters', () => {
    const risks = [
      { service: 'web', flag: 'socket_mount', detail: '/run/x.sock' },
      { service: 'web', flag: 'userns_host', detail: null },
      { service: 'db', flag: 'security_opt_unconfined', detail: 'seccomp:unconfined' },
      { service: 'db', flag: 'sensitive_mount', detail: '/etc\u202e\n' },
    ];
    const spec = upDialog(upBody({ risks }), 'app');
    for (const line of ['web: socket_mount /run/x.sock', 'web: userns_host', 'db: security_opt_unconfined seccomp:unconfined', 'db: sensitive_mount /etc']) {
      expect(spec.detail).toContain(line);
    }
    expect(spec.detail).not.toContain('\u202e');
    expect(spec.type).toBe('warning');
  });

  it('[spec:docker-integration#S83] lists the included files and strips control characters from every path', () => {
    const spec = upDialog(upBody({ working_dir: '/p\u001b[2J', included_files: ['/p/base/compose.yaml', '/etc/extra\u202e.yaml'] }), 'app');
    expect(spec.detail).toContain('Also included:\n/p/base/compose.yaml\n/etc/extra.yaml');
    expect(upDialog(upBody({ included_files: ['/p/ba\u001bse/compose.yaml'] }), 'app').detail).toContain('Also included:\nbase/compose.yaml');
    expect(spec.detail).toContain('Folder: /p[2J');
    expect(spec.detail).not.toContain('\u001b');
    expect(spec.detail).not.toContain('\u202e');
    expect(upDialog(upBody(), 'app').detail).not.toContain('Also included');
  });

  it('[spec:docker-integration#S76] names the stack, its folder and what is kept in the Down dialog', () => {
    const spec = downDialog(stack({ config_files: ['/p/compose.yaml'] }));
    expect(spec.message).toBe('Bring app down?');
    expect(spec.detail).toContain('Folder: /p');
    expect(spec.detail).toContain('Volumes and images are kept.');
    expect([spec.defaultId, spec.cancelId, spec.buttons[0]]).toEqual([1, 1, 'Down']);
  });

  it('[spec:docker-integration#S78] knows a stack only by a compose-shaped name of the last status, and refuses an unusable engine', () => {
    expect(knownStack(status(), 'app')?.project).toBe('app');
    for (const name of ['other', '--all', '', 5, null, undefined]) expect(knownStack(status(), name)).toBeNull();
    expect(knownStack(undefined, 'app')).toBeNull();
    expect(startStopProblem('docker up', ENGINE)).toBeNull();
    expect(startStopProblem('docker up', { ...ENGINE, available: false, reason: 'daemon_down' })).not.toBeNull();
    expect(startStopProblem('docker up', { ...ENGINE, remote: true })).not.toBeNull();
    expect(startStopProblem('docker down', { ...ENGINE, compose_version: null })).not.toBeNull();
  });
});

describe.skipIf(skip)('the up and down argv', () => {
  it('[spec:docker-integration#S76] builds the preview, the canonical apply and down, with the contract deadlines', async () => {
    const ctx: CliContext = { binary: FAKE, cwd: root, env: { FAKE_DOCKER_LOG: logFile, FAKE_DOCKER_UP: JSON.stringify(upBody()), FAKE_DOCKER_UP_APPLY: JSON.stringify(upBody({ applied: true })), FAKE_DOCKER_DOWN: JSON.stringify({ engine: ENGINE, project: 'app', stopped: [], failed: [], volumes_kept: true }) } };
    await dockerUpPreview(ctx, '/r', null);
    await dockerUpPreview(ctx, '/r', 'app');
    await dockerUpApply(ctx, '/r', 'app', DIGEST);
    await dockerDown(ctx, '/r', 'app');
    expect(await argvLog()).toEqual([
      ['docker', 'up', '--path', '/r', '--json'],
      ['docker', 'up', '--path', '/r', '--project', 'app', '--json'],
      ['docker', 'up', '--apply', '--path', '/r', '--project', 'app', '--expect', DIGEST, '--json'],
      ['docker', 'down', '--path', '/r', '--project', 'app', '--json'],
    ]);
    expect(DOCKER_UP_APPLY_TIMEOUT_MS).toBe(16 * 60_000);
    expect(DOCKER_UP_APPLY_TIMEOUT_MS).toBeGreaterThan(900_000);
  });

  it('[spec:docker-integration#S76] refuses a malformed project name without spawning', async () => {
    const ctx: CliContext = { binary: FAKE, cwd: root, env: { FAKE_DOCKER_LOG: logFile } };
    for (const name of ['--all', 'Bad Name', '']) {
      expect((await dockerUpApply(ctx, '/r', name, DIGEST)).ok).toBe(false);
      expect((await dockerDown(ctx, '/r', name)).ok).toBe(false);
    }
    expect((await dockerUpApply(ctx, '/r', 'app', 'not-a-digest')).ok).toBe(false);
    expect((await dockerUpPreview(ctx, '/r', '--all')).ok).toBe(false);
    expect(await argvLog()).toEqual([]);
  });
});

describe.skipIf(skip)('up', () => {
  const started = upBody({ applied: true, started: ['web', 'db'] });

  it('[spec:docker-integration#S77] previews, asks once, and applies the previewed name for a checkout with no stack', async () => {
    const { handlers, boxes } = rig({ FAKE_DOCKER_UP: upBody({ project: 'fresh_app', new_stack: true }), FAKE_DOCKER_UP_APPLY: started }, [0]);
    const result = await handlers.up('proj-1', null);
    expect(result.ok && result.data.outcome).toBe('done');
    expect(boxes).toHaveLength(1);
    expect(boxes[0]!.message).toBe('Start fresh_app?');
    expect(await joined()).toEqual(['docker up --path /work/proj one --json', `docker up --apply --path /work/proj one --project fresh_app --expect ${DIGEST} --stream --json`]);
  });

  it('[spec:docker-integration#S76] applies the previewed project and digest for a known stack', async () => {
    const { handlers } = rig({ FAKE_DOCKER_STATUS: status(), FAKE_DOCKER_UP: upBody(), FAKE_DOCKER_UP_APPLY: started }, [0]);
    await handlers.status('proj-1');
    await handlers.up('proj-1', 'app');
    expect((await joined()).slice(-2)).toEqual(['docker up --path /work/proj one --project app --json', `docker up --apply --path /work/proj one --project app --expect ${DIGEST} --stream --json`]);
  });

  it('[spec:docker-integration#S80] refuses, in main, a stack whose last status says shared_name, before any spawn', async () => {
    const { handlers, boxes } = rig({ FAKE_DOCKER_STATUS: status({ stacks: [stack({ shared_name: true })] }), FAKE_DOCKER_UP: upBody() }, [0]);
    await handlers.status('proj-1');
    const refused = await handlers.up('proj-1', 'app');
    expect(!refused.ok && refused.reason).toBe('shared_project_name');
    expect(boxes).toEqual([]);
    expect((await joined()).some((line) => line.startsWith('docker up'))).toBe(false);
  });

  it('[spec:docker-integration#S80] refuses a preview that resolved another stack than the one named', async () => {
    const { handlers, boxes } = rig({ FAKE_DOCKER_STATUS: status(), FAKE_DOCKER_UP: upBody({ project: 'app_renamed' }), FAKE_DOCKER_UP_APPLY: started }, [0]);
    await handlers.status('proj-1');
    expect((await handlers.up('proj-1', 'app')).ok).toBe(false);
    expect(boxes).toEqual([]);
    expect((await joined()).some((line) => line.includes('--apply'))).toBe(false);
  });

  it('[spec:docker-integration#S81] [spec:docker-integration#S83] hands the CLI refusals, with their details, to the page', async () => {
    const cases: readonly { readonly reason: string; readonly details: Record<string, unknown> }[] = [
      { reason: 'shared_project_name', details: { reason: 'shared_project_name', cause: 'checkout' } },
      { reason: 'worktree_not_started', details: { reason: 'worktree_not_started', hint: '.dev-team-agents/skills/shared/worktree/references/docker-isolation.md' } },
      { reason: 'remote_include', details: { reason: 'remote_include', references: ['git+https://x/y'] } },
    ];
    for (const { reason, details } of cases) {
      const { handlers, boxes } = rig({ FAKE_DOCKER_UP_ERROR: { error: 'refused', exit_code: 3, details } }, [0]);
      const refused = await handlers.up('proj-1', null);
      expect(!refused.ok && refused.reason, reason).toBe(reason);
      const kept = Object.fromEntries(Object.entries(details).filter(([key]) => key !== 'reason'));
      expect(!refused.ok && refused.details, reason).toEqual(kept);
      expect(boxes).toEqual([]);
    }
  });

  it('[spec:docker-integration#S79] shows leftover volumes as a project-level risk at the top of the dialog and still starts on confirm', async () => {
    const risks = [
      { service: 'web', flag: 'privileged', detail: null },
      { service: null, flag: 'reuses_volumes', detail: 'app_data, app_net\u202e' },
    ];
    const { handlers, boxes } = rig({ FAKE_DOCKER_UP: upBody({ risks }), FAKE_DOCKER_UP_APPLY: started }, [0]);
    const result = await handlers.up('proj-1', null);
    expect(result.ok && result.data.outcome).toBe('done');
    expect(boxes[0]!.type).toBe('warning');
    expect(boxes[0]!.detail).toContain('Check before starting:\nReuses existing volumes or networks under this project name (app_data, app_net); they may hold another checkout\'s data\nweb: runs privileged');
    expect(parseDockerUp({ ...upBody(), risks })).toMatchObject({ risks: [{ service: 'web' }, { service: null, flag: 'reuses_volumes' }] });
  });

  it('[spec:docker-integration#S83] keeps only the docker refusal keys the page words, never other details', async () => {
    const { handlers } = rig({ FAKE_DOCKER_UP_ERROR: { error: 'refused', exit_code: 3, details: { reason: 'shared_project_name', cause: 'checkout', response: { secret: 'x' }, checkouts: ['/a'] } } }, [0]);
    const refused = await handlers.up('proj-1', null);
    expect(!refused.ok && refused.details).toEqual({ cause: 'checkout', checkouts: ['/a'] });
  });

  it('[spec:docker-integration#S82] reports config_changed (exit 4) from the apply after the dialog was confirmed', async () => {
    const { handlers, boxes } = rig({ FAKE_DOCKER_UP: upBody(), FAKE_DOCKER_UP_APPLY_ERROR: { error: 'changed', exit_code: 4, details: { reason: 'config_changed' } } }, [0]);
    const refused = await handlers.up('proj-1', null);
    expect(!refused.ok && refused.reason).toBe('config_changed');
    expect(boxes).toHaveLength(1);
  });

  it('[spec:docker-integration#S83] parses the digest and the included files of a preview, and drops a malformed digest', () => {
    expect(parseDockerUp({ ...upBody(), included_files: ['/p/a.yaml', 3] })).toMatchObject({ config_digest: DIGEST, included_files: ['/p/a.yaml'] });
    expect(parseDockerUp({ ...upBody(), config_digest: 'xyz' })).toMatchObject({ config_digest: null });
    expect(parseDockerUp({ ...upBody(), config_digest: undefined, included_files: undefined })).toMatchObject({ config_digest: null, included_files: [] });
  });

  it('[spec:docker-integration#S82] refuses to apply a preview that carries no digest', async () => {
    const { handlers, boxes } = rig({ FAKE_DOCKER_UP: upBody({ config_digest: null }), FAKE_DOCKER_UP_APPLY: started }, [0]);
    const refused = await handlers.up('proj-1', null);
    expect(!refused.ok && refused.reason).toBe('expect_required');
    expect(boxes).toEqual([]);
  });

  it('[spec:docker-integration#S76] starts nothing when the dialog is cancelled', async () => {
    const { handlers, boxes } = rig({ FAKE_DOCKER_UP: upBody(), FAKE_DOCKER_UP_APPLY: started }, [1]);
    const result = await handlers.up('proj-1', null);
    expect(result.ok && result.data).toEqual({ outcome: 'cancelled' });
    expect(boxes).toHaveLength(1);
    expect((await joined()).some((line) => line.includes('--apply'))).toBe(false);
  });

  it('[spec:docker-integration#S78] refuses a stack name that the last status does not list, before any spawn', async () => {
    const { handlers, boxes } = rig({ FAKE_DOCKER_STATUS: status(), FAKE_DOCKER_UP: upBody() }, [0]);
    expect((await handlers.up('proj-1', 'app')).ok).toBe(false);
    await handlers.status('proj-1');
    for (const name of ['other', '--all', 'Bad Name', 5, undefined]) expect((await handlers.up('proj-1', name)).ok, String(name)).toBe(false);
    expect((await handlers.up('nope', null)).ok).toBe(false);
    expect(boxes).toEqual([]);
    expect((await joined()).some((line) => line.startsWith('docker up'))).toBe(false);
  });

  it('[spec:docker-integration#S78] refuses an unavailable or remote engine and a missing Compose, with no dialog and no apply', async () => {
    for (const engine of [{ ...ENGINE, available: false, reason: 'daemon_down' as const }, { ...ENGINE, remote: true }, { ...ENGINE, compose_version: null }]) {
      const { handlers, boxes } = rig({ FAKE_DOCKER_UP: upBody({ engine }), FAKE_DOCKER_UP_APPLY: started }, [0]);
      expect((await handlers.up('proj-1', null)).ok).toBe(false);
      expect(boxes).toEqual([]);
    }
    expect((await joined()).some((line) => line.includes('--apply'))).toBe(false);
  });

  it('[spec:docker-integration#S76] refuses a preview with no project or a malformed one', async () => {
    for (const project of [null, '--all']) {
      const { handlers, boxes } = rig({ FAKE_DOCKER_UP: upBody({ project }), FAKE_DOCKER_UP_APPLY: started }, [0]);
      expect((await handlers.up('proj-1', null)).ok).toBe(false);
      expect(boxes).toEqual([]);
    }
  });

  it('[spec:docker-integration#S76] runs one write per project at a time', async () => {
    let release: (value: { response: number }) => void = () => undefined;
    let shown: () => void = () => undefined;
    const dialogShown = new Promise<void>((resolve) => {
      shown = resolve;
    });
    const ctx: CliContext = { binary: FAKE, cwd: root, env: { FAKE_DOCKER_LOG: logFile, FAKE_DOCKER_UP: JSON.stringify(upBody()), FAKE_DOCKER_UP_APPLY: JSON.stringify(started) } };
    const handlers = createDockerHandlers({
      context: () => Promise.resolve(ctx),
      resolveProject: () => Promise.resolve({ path: '/work/proj one' }),
      showMessageBox: () =>
        new Promise((resolve) => {
          release = resolve;
          shown();
        }),
      openExternal: () => Promise.resolve(),
      appWindowFocused: () => true,
    });
    const first = handlers.up('proj-1', null);
    await dialogShown;
    expect((await handlers.up('proj-1', null)).ok).toBe(false);
    expect((await handlers.stop('proj-1')).ok).toBe(false);
    release({ response: 1 });
    expect((await first).ok).toBe(true);
  });
});

describe.skipIf(skip)('down', () => {
  const downed = { engine: ENGINE, project: 'app', working_dir: '/p', worktree: null, config_files: ['/p/compose.yaml'], stopped: ['web'], failed: [], volumes_kept: true };

  it('[spec:docker-integration#S76] reads the status again, asks about that stack, and brings it down once confirmed', async () => {
    const { handlers, boxes } = rig({ FAKE_DOCKER_STATUS: status(), FAKE_DOCKER_DOWN: downed }, [0]);
    await handlers.status('proj-1');
    const result = await handlers.down('proj-1', 'app');
    expect(result.ok && result.data.outcome).toBe('done');
    expect(boxes).toHaveLength(1);
    expect(boxes[0]!.message).toBe('Bring app down?');
    expect((await joined()).slice(-2)).toEqual(['docker status --path /work/proj one --orphans --json', 'docker down --path /work/proj one --project app --stream --json']);
  });

  it('[spec:docker-integration#S76] brings down a worktree stack too', async () => {
    const wt = stack({ project: 'wt_stack', worktree: '/wt' });
    const { handlers } = rig({ FAKE_DOCKER_STATUS: status({ stacks: [stack(), wt] }), FAKE_DOCKER_DOWN: { ...downed, project: 'wt_stack' } }, [0]);
    await handlers.status('proj-1');
    expect((await handlers.down('proj-1', 'wt_stack')).ok).toBe(true);
    expect((await joined()).at(-1)).toBe('docker down --path /work/proj one --project wt_stack --stream --json');
  });

  it('[spec:docker-integration#S76] runs no write when the dialog is cancelled', async () => {
    const { handlers } = rig({ FAKE_DOCKER_STATUS: status(), FAKE_DOCKER_DOWN: downed }, [1]);
    await handlers.status('proj-1');
    const result = await handlers.down('proj-1', 'app');
    expect(result.ok && result.data).toEqual({ outcome: 'cancelled' });
    expect((await joined()).some((line) => line.startsWith('docker down'))).toBe(false);
  });

  it('[spec:docker-integration#S78] refuses a name the last status does not list, and shows no dialog', async () => {
    const { handlers, boxes } = rig({ FAKE_DOCKER_STATUS: status(), FAKE_DOCKER_DOWN: downed }, [0]);
    expect((await handlers.down('proj-1', 'app')).ok).toBe(false);
    await handlers.status('proj-1');
    for (const name of ['other', '--all', null, 5]) expect((await handlers.down('proj-1', name)).ok, String(name)).toBe(false);
    expect(boxes).toEqual([]);
    expect((await joined()).some((line) => line.startsWith('docker down'))).toBe(false);
  });

  it('[spec:docker-integration#S78] refuses when the stack vanished since the last status', async () => {
    let current: DockerStatus = status();
    const boxes: MessageBoxSpec[] = [];
    const handlers = createDockerHandlers({
      context: () => Promise.resolve({ binary: FAKE, cwd: root, env: { FAKE_DOCKER_LOG: logFile, FAKE_DOCKER_STATUS: JSON.stringify(current), FAKE_DOCKER_DOWN: JSON.stringify(downed) } }),
      resolveProject: () => Promise.resolve({ path: '/work/proj one' }),
      showMessageBox: (spec) => {
        boxes.push(spec);
        return Promise.resolve({ response: 0 });
      },
      openExternal: () => Promise.resolve(),
      appWindowFocused: () => true,
    });
    await handlers.status('proj-1');
    current = status({ stacks: [] });
    expect((await handlers.down('proj-1', 'app')).ok).toBe(false);
    expect(boxes).toEqual([]);
    expect((await joined()).some((line) => line.startsWith('docker down'))).toBe(false);
  });

  it('[spec:docker-integration#S78] refuses a shared name, a remote context and an unavailable engine, with no dialog', async () => {
    for (const current of [status({ stacks: [stack({ shared_name: true })] }), status({ engine: { ...ENGINE, remote: true } }), status({ engine: { ...ENGINE, available: false, reason: 'daemon_down' } })]) {
      const { handlers, boxes } = rig({ FAKE_DOCKER_STATUS: current, FAKE_DOCKER_DOWN: downed }, [0]);
      await handlers.status('proj-1');
      expect((await handlers.down('proj-1', 'app')).ok).toBe(false);
      expect(boxes).toEqual([]);
    }
    expect((await joined()).some((line) => line.startsWith('docker down'))).toBe(false);
  });
});

describe.skipIf(skip)('streamed up and down', () => {
  const started = upBody({ applied: true, started: ['web', 'db'] });
  const downed = { engine: ENGINE, project: 'app', working_dir: '/p', worktree: null, config_files: ['/p/compose.yaml'], stopped: ['web'], failed: [], volumes_kept: true };
  const OP = '3f2b8c1e-9a4d-4f6e-8b7a-1c2d3e4f5a6b';

  /** The messages the handlers push, in order, as the registration would send them to the invoking window. */
  const sink = () => {
    const sent: { projectId: string; operationId: string; line: string }[] = [];
    return { sent, push: (message: { projectId: string; operationId: string; line: string }) => void sent.push(message) };
  };

  it('[spec:docker-integration#S91] pushes each compose line of an Up, in order, under the operation id, and returns the result with its counts', async () => {
    const { handlers } = rig({ FAKE_DOCKER_UP: upBody(), FAKE_DOCKER_UP_APPLY: started, FAKE_DOCKER_STREAM_LINES: ['Pulling web', 'Container app-web-1  Started'], FAKE_DOCKER_STREAM_DROPPED: 3 }, [0]);
    const { sent, push } = sink();
    const result = await handlers.up('proj-1', null, OP, push);
    expect(sent).toEqual([
      { projectId: 'proj-1', operationId: OP, line: 'Pulling web' },
      { projectId: 'proj-1', operationId: OP, line: 'Container app-web-1  Started' },
    ]);
    expect(result.ok && result.data.outcome === 'done' && result.data.body).toMatchObject({ applied: true, started: ['web', 'db'], output_lines: 2, output_dropped: 3 });
  });

  it('[spec:docker-integration#S91] keeps the preview as it was: no --stream, and the apply pins the previewed name and digest', async () => {
    const { handlers } = rig({ FAKE_DOCKER_UP: upBody({ project: 'fresh_app' }), FAKE_DOCKER_UP_APPLY: started }, [0]);
    await handlers.up('proj-1', null, OP, sink().push);
    const lines = await joined();
    expect(lines[0]).toBe('docker up --path /work/proj one --json');
    expect(lines[1]).toBe(`docker up --apply --path /work/proj one --project fresh_app --expect ${DIGEST} --stream --json`);
  });

  it('[spec:docker-integration#S92] pushes each compose line of a Down and returns its result', async () => {
    const { handlers } = rig({ FAKE_DOCKER_STATUS: status(), FAKE_DOCKER_DOWN: downed, FAKE_DOCKER_STREAM_LINES: ['Container app-web-1  Removed', 'Network app_default  Removed'] }, [0]);
    await handlers.status('proj-1');
    const { sent, push } = sink();
    const result = await handlers.down('proj-1', 'app', OP, push);
    expect(sent.map((message) => message.line)).toEqual(['Container app-web-1  Removed', 'Network app_default  Removed']);
    expect(result.ok && result.data.outcome === 'done' && result.data.body).toMatchObject({ project: 'app', stopped: ['web'], output_lines: 2 });
  });

  it('[spec:docker-integration#S94] a refusal before compose starts is one error line: the same failure as before, and no output', async () => {
    const details = { reason: 'config_changed', unknown_key: 'dropped' };
    const { handlers } = rig({ FAKE_DOCKER_UP: upBody(), FAKE_DOCKER_UP_APPLY_ERROR: { error: 'The configuration changed', exit_code: 4, details } }, [0]);
    const { sent, push } = sink();
    const refused = await handlers.up('proj-1', null, OP, push);
    expect(sent).toEqual([]);
    expect(!refused.ok && [refused.kind, refused.reason, refused.message, refused.exitCode, refused.details]).toEqual(['conflict', 'config_changed', 'The configuration changed', 4, {}]);
  });

  it('[spec:docker-integration#S94] a Down refused before compose starts is the same single-line failure', async () => {
    const { handlers } = rig({ FAKE_DOCKER_STATUS: status(), FAKE_DOCKER_DOWN_ERROR: { error: 'refused', exit_code: 3, details: { reason: 'compose_missing' } } }, [0]);
    await handlers.status('proj-1');
    const refused = await handlers.down('proj-1', 'app', OP, sink().push);
    expect(!refused.ok && [refused.kind, refused.reason]).toEqual(['environment', 'compose_missing']);
  });

  it('[spec:docker-integration#S91] exit 1 with a result is a success that carries the failed services, as without --stream', async () => {
    const failed = [{ project: 'app', kind: 'service', name: 'db', reason: 'exited' }];
    const { handlers } = rig({ FAKE_DOCKER_UP: upBody(), FAKE_DOCKER_UP_APPLY: upBody({ applied: true, failed }), FAKE_DOCKER_STREAM_EXIT: 1 }, [0]);
    const result = await handlers.up('proj-1', null, OP, sink().push);
    expect(result.ok && result.outcome).toBe('findings');
    expect(result.ok && result.data.outcome === 'done' && result.data.body.failed).toHaveLength(1);
  });

  it('refuses an operation id that is not a UUID before it spawns anything, and runs without pushing when none is given', async () => {
    const { handlers, boxes } = rig({ FAKE_DOCKER_STATUS: status(), FAKE_DOCKER_UP: upBody(), FAKE_DOCKER_UP_APPLY: started, FAKE_DOCKER_DOWN: downed }, [0]);
    await handlers.status('proj-1');
    for (const bad of ['', 'not-a-uuid', '../../etc', 7, null, `${OP}\n`]) {
      expect((await handlers.up('proj-1', null, bad, sink().push)).ok, String(bad)).toBe(false);
      expect((await handlers.down('proj-1', 'app', bad, sink().push)).ok, String(bad)).toBe(false);
    }
    expect(boxes).toEqual([]);
    expect((await joined()).some((line) => line.startsWith('docker up') || line.startsWith('docker down'))).toBe(false);
    const quiet = sink();
    expect((await handlers.up('proj-1', null)).ok).toBe(true);
    expect(quiet.sent).toEqual([]);
  });

  it('[spec:docker-integration#S91] a `--stream` argv is allowed for up and down only, and `up --stream` still names the canonical flags', () => {
    expect(argvProblem(['docker', 'up', '--apply', '--path', '/p', '--project', 'app', '--expect', DIGEST, '--stream'])).toBeNull();
    expect(argvProblem(['docker', 'down', '--path', '/p', '--project', 'app', '--stream'])).toBeNull();
    expect(argvProblem(['docker', 'stop', '--path', '/p', '--stream'])).not.toBeNull();
    expect(argvProblem(['docker', 'down', '--path', '/p', '--stream=1'])).not.toBeNull();
  });

  it('refuses a malformed name or digest for the streamed forms without spawning', async () => {
    const ctx: CliContext = { binary: FAKE, cwd: root, env: { FAKE_DOCKER_LOG: logFile } };
    expect((await dockerUpApplyStream(ctx, '/r', '--all', DIGEST, () => undefined)).ok).toBe(false);
    expect((await dockerUpApplyStream(ctx, '/r', 'app', 'nope', () => undefined)).ok).toBe(false);
    expect((await dockerDownStream(ctx, '/r', 'Bad Name', () => undefined)).ok).toBe(false);
    expect(await argvLog()).toEqual([]);
  });

  it('stops a run that outlives its deadline and reports a timeout', async () => {
    const spawn = vi.fn((options: { onEnd: (end: unknown) => void }) => ({ pid: 1, stop: () => options.onEnd({ kind: 'exited', code: null, signal: 'SIGTERM', stderr: '' }) }));
    const result = await dockerDownStream({ binary: FAKE, cwd: root, timeoutMs: 20 }, '/r', 'app', () => undefined, spawn as never);
    expect(!result.ok && result.kind).toBe('timeout');
  });

  it('reports a child that could not be started, and a stream that ended without a result, as problems', async () => {
    const failing = (end: unknown) => vi.fn((options: { onEnd: (end: unknown) => void }) => {
      queueMicrotask(() => options.onEnd(end));
      return { pid: undefined, stop: () => undefined };
    });
    const ctx: CliContext = { binary: FAKE, cwd: root };
    const missing = await dockerDownStream(ctx, '/r', 'app', () => undefined, failing({ kind: 'spawn-failed', detail: 'ENOENT: no such file' }) as never);
    expect(!missing.ok && missing.kind).toBe('unavailable');
    const empty = await dockerDownStream(ctx, '/r', 'app', () => undefined, failing({ kind: 'exited', code: 0, signal: null, stderr: '' }) as never);
    expect(!empty.ok && empty.kind).toBe('contract-breach');
  });

  it('[spec:docker-integration#S96] reads the files in use and the root file from the project, and tolerates a CLI without them', () => {
    expect(parseDockerProject({ has_compose: true, files_source: 'mapped', mapped_files: ['infra/a.yml'], files_in_use: ['infra/a.yml', 'compose.override.yml', 7], root_file: 'compose.yaml', candidates: ['compose.yaml', 'infra/a.yml'] })).toMatchObject({
      files_in_use: ['infra/a.yml', 'compose.override.yml'],
      root_file: 'compose.yaml',
      candidates: ['compose.yaml', 'infra/a.yml'],
    });
    expect(parseDockerProject({ has_compose: true })).toMatchObject({ files_in_use: [], root_file: null });
  });

  it('[spec:docker-integration#S91] falls back to the plain call when an older CLI rejects --stream, with its refusal as an error line or on stderr', async () => {
    for (const mode of ['json', 'plain']) {
      await rm(logFile, { force: true });
      const { handlers } = rig({ FAKE_DOCKER_UP: upBody(), FAKE_DOCKER_UP_APPLY: started, FAKE_DOCKER_STATUS: status(), FAKE_DOCKER_DOWN: downed, FAKE_DOCKER_NO_STREAM: mode }, [0, 0]);
      const { sent, push } = sink();
      const up = await handlers.up('proj-1', null, OP, push);
      expect(up.ok && up.data.outcome === 'done' && up.data.body.started, mode).toEqual(['web', 'db']);
      await handlers.status('proj-1');
      expect((await handlers.down('proj-1', 'app', OP, push)).ok, mode).toBe(true);
      expect(sent, mode).toEqual([]);
      const lines = await joined();
      expect(lines.filter((line) => line.includes('--apply')), mode).toEqual([
        `docker up --apply --path /work/proj one --project app --expect ${DIGEST} --stream --json`,
        `docker up --apply --path /work/proj one --project app --expect ${DIGEST} --json`,
      ]);
      expect(lines.filter((line) => line.startsWith('docker down')), mode).toEqual([
        'docker down --path /work/proj one --project app --stream --json',
        'docker down --path /work/proj one --project app --json',
      ]);
    }
  });

  it('[spec:docker-integration#S93] forwards at most 5000 lines, strips format characters, and counts the rest as dropped', async () => {
    const lines = ['a\u202eb\u200bc', ...Array.from({ length: 5004 }, (_, index) => `l${index}`)];
    const { handlers } = rig({ FAKE_DOCKER_UP: upBody(), FAKE_DOCKER_UP_APPLY: started, FAKE_DOCKER_STREAM_LINES: lines, FAKE_DOCKER_STREAM_DROPPED: 2 }, [0]);
    const { sent, push } = sink();
    const result = await handlers.up('proj-1', null, OP, push);
    expect(sent).toHaveLength(5000);
    expect(sent[0]?.line).toBe('abc');
    expect(result.ok && result.data.outcome === 'done' && result.data.body).toMatchObject({ output_dropped: 2 + 5 });
  });

  it('[spec:docker-integration#S100] hands a files_changed refusal of Down to the page', async () => {
    const { handlers } = rig({ FAKE_DOCKER_STATUS: status(), FAKE_DOCKER_DOWN_ERROR: { error: 'files changed', exit_code: 4, details: { reason: 'files_changed', project: 'app', started_with: ['/p/a.yml'], current: ['/p/b.yml'] } } }, [0]);
    await handlers.status('proj-1');
    const refused = await handlers.down('proj-1', 'app', OP, sink().push);
    expect(!refused.ok && [refused.kind, refused.reason, refused.details]).toEqual(['conflict', 'files_changed', {}]);
  });

  it('[spec:docker-integration#S101] words the root_file_ignored risk and keeps an unknown detail readable', () => {
    expect(riskLine({ service: null, flag: 'root_file_ignored', detail: 'project.json maps infra/a.yml, infra/b.yml; compose.yaml at the root is not used' })).toBe(
      'project.json maps infra/a.yml, infra/b.yml; the root compose.yaml is not used',
    );
    expect(riskLine({ service: null, flag: 'root_file_ignored', detail: null })).toBe('The root compose file is not used because project.json maps other files');
  });

  it('[spec:docker-integration#S100] reads the stacks a stop skipped', () => {
    expect(parseDockerStop({ engine: ENGINE, stopped: [], skipped: [{ project: 'app', kind: 'stack', name: 'app', reason: 'files_changed', message: 'x' }, 5] })).toMatchObject({
      skipped: [{ project: 'app', reason: 'files_changed' }],
    });
  });
});

describe('sinkFor', () => {
  it('[spec:docker-integration#S91] sends only to the sender that invoked, and nothing to a destroyed one', () => {
    const mine = { send: vi.fn(), isDestroyed: () => false };
    const other = { send: vi.fn(), isDestroyed: () => false };
    const gone = { send: vi.fn(), isDestroyed: () => true };
    const message = { projectId: 'proj-1', operationId: '3f2b8c1e-9a4d-4f6e-8b7a-1c2d3e4f5a6b', line: 'x' };
    sinkFor({ sender: mine })(message);
    sinkFor({ sender: gone })(message);
    sinkFor({})(message);
    expect(mine.send).toHaveBeenCalledExactlyOnceWith('devteam:docker-output', message);
    expect(other.send).not.toHaveBeenCalled();
    expect(gone.send).not.toHaveBeenCalled();
  });
});
