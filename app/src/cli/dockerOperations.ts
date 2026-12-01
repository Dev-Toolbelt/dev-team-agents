/**
 * The local-Docker operations (ADR-0081): `devteam docker project|status|usage|logs|stop|clean`
 * through `run()`.
 *
 * Same discipline as `workflowOperations.ts`: every argument vector is built here from validated
 * values as an array (never a shell string), `COMMAND_SHAPES` is consulted before anything is
 * spawned, and every document is checked for the keys a screen reads. `root` is always a folder
 * `main/dockerIpc.ts` resolved from a registered project id, never a renderer string. A reader
 * ignores unknown keys (additive by contract); a known key of the wrong type is reported.
 *
 * `stop` and `clean --apply` can outlast the default read deadline (a graceful `compose down`
 * waits on each container), so they run with the long write deadline.
 */

import type {
  DockerCleanBody,
  DockerEngine,
  DockerEngineReason,
  DockerFailure,
  DockerHealth,
  DockerLogs,
  DockerPort,
  DockerProject,
  DockerService,
  DockerStack,
  DockerStatus,
  DockerStopBody,
  DockerUsage,
  DockerUsageProject,
  OperationResult,
} from '../shared/api.js';
import { GATED_TIMEOUT_MS, run, type CliContext } from './operations.js';

/** A service name, as the CLI accepts one (`devteam docker logs`). */
export const DOCKER_SERVICE_NAME = /^[a-zA-Z0-9][a-zA-Z0-9._-]*$/;
/** A compose project name as a stack is attributed under; the CLI prints only these. */
export const DOCKER_PROJECT_NAME = /^[a-z0-9][a-z0-9_-]*$/;
export const DOCKER_TAIL_DEFAULT = 200;
export const DOCKER_TAIL_MAX = 2000;

const ENGINE_REASONS: readonly DockerEngineReason[] = ['not_installed', 'daemon_down', 'permission_denied', 'timeout'];
const HEALTH: readonly DockerHealth[] = ['healthy', 'unhealthy', 'starting'];
const MAX_STACKS = 200;
const MAX_SERVICES = 500;
const MAX_PORTS = 100;
const MAX_NAMES = 1_000;
const MAX_LINE = 2_000;
const MAX_TEXT = 2_000;

function isRecord(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value);
}

const text = (value: unknown): string | null => (typeof value === 'string' ? value.slice(0, MAX_TEXT) : null);
const count = (value: unknown): number | null => (typeof value === 'number' && Number.isFinite(value) && value >= 0 ? value : null);

function names(value: unknown): string[] {
  return Array.isArray(value)
    ? value.filter((entry): entry is string => typeof entry === 'string').slice(0, MAX_NAMES).map((entry) => entry.slice(0, MAX_TEXT))
    : [];
}

function refused<T>(command: string, message: string): Promise<OperationResult<T>> {
  return Promise.resolve({ ok: false, kind: 'refused', message, exitCode: null, command: `devteam ${command}`, durationMs: 0 });
}

// ── documents ─────────────────────────────────────────────────────────────────

export function parseEngine(raw: unknown): DockerEngine | string {
  if (!isRecord(raw)) return 'no `engine` object';
  if (typeof raw['available'] !== 'boolean') return '`engine` has no boolean `available`';
  const reason = raw['reason'];
  return {
    available: raw['available'],
    reason: typeof reason === 'string' && (ENGINE_REASONS as readonly string[]).includes(reason) ? (reason as DockerEngineReason) : null,
    product: text(raw['product']),
    context: text(raw['context']),
    endpoint: text(raw['endpoint']),
    // Anything that is not a plain `false` is treated as remote: the safe reading of a missing key.
    remote: raw['remote'] !== false,
    server_version: text(raw['server_version']),
    compose_version: text(raw['compose_version']),
  };
}

function parsePort(raw: unknown): DockerPort | string {
  if (!isRecord(raw)) return 'a port is not an object';
  const hostPort = count(raw['host_port']);
  if (hostPort === null || typeof raw['protocol'] !== 'string') return 'a port has no numeric `host_port` and string `protocol`';
  return {
    host_ip: text(raw['host_ip']),
    host_port: hostPort,
    container_port: count(raw['container_port']) ?? 0,
    protocol: raw['protocol'].slice(0, 16),
    all_interfaces: raw['all_interfaces'] === true,
    url: text(raw['url']),
  };
}

function parseService(raw: unknown): DockerService | string {
  if (!isRecord(raw)) return 'a service is not an object';
  if (typeof raw['service'] !== 'string' || raw['service'] === '') return 'a service has no string `service`';
  const ports: DockerPort[] = [];
  for (const entry of (Array.isArray(raw['ports']) ? raw['ports'] : []).slice(0, MAX_PORTS) as unknown[]) {
    const port = parsePort(entry);
    if (typeof port === 'string') return port;
    ports.push(port);
  }
  const health = raw['health'];
  return {
    service: raw['service'].slice(0, 200),
    container: text(raw['container']) ?? '',
    state: text(raw['state']) ?? 'unknown',
    health: typeof health === 'string' && (HEALTH as readonly string[]).includes(health) ? (health as DockerHealth) : null,
    ports,
    started_at: text(raw['started_at']),
    uptime_seconds: count(raw['uptime_seconds']),
  };
}

function parseStack(raw: unknown): DockerStack | string {
  if (!isRecord(raw)) return 'a stack is not an object';
  if (typeof raw['project'] !== 'string' || raw['project'] === '') return 'a stack has no string `project`';
  const services: DockerService[] = [];
  for (const entry of (Array.isArray(raw['services']) ? raw['services'] : []).slice(0, MAX_SERVICES) as unknown[]) {
    const service = parseService(entry);
    if (typeof service === 'string') return service;
    services.push(service);
  }
  return {
    project: raw['project'].slice(0, 200),
    working_dir: text(raw['working_dir']) ?? '',
    worktree: text(raw['worktree']),
    isolated: raw['isolated'] === true,
    orphan: raw['orphan'] === true,
    // A key this build cannot read is treated as shared: the cautious reading disables Stop.
    shared_name: raw['shared_name'] !== false,
    services,
  };
}

function parseStacks(raw: unknown, key: string): DockerStack[] | string {
  if (raw === undefined || raw === null) return [];
  if (!Array.isArray(raw)) return `\`${key}\` is not an array`;
  const stacks: DockerStack[] = [];
  for (const entry of raw.slice(0, MAX_STACKS) as unknown[]) {
    const stack = parseStack(entry);
    if (typeof stack === 'string') return stack;
    stacks.push(stack);
  }
  return stacks;
}

export function parseDockerStatus(body: Record<string, unknown>): DockerStatus | string {
  const engine = parseEngine(body['engine']);
  if (typeof engine === 'string') return engine;
  if (!Array.isArray(body['stacks'])) return 'no `stacks` array';
  const stacks = parseStacks(body['stacks'], 'stacks');
  if (typeof stacks === 'string') return stacks;
  const orphans = parseStacks(body['orphans'], 'orphans');
  if (typeof orphans === 'string') return orphans;
  return { engine, stacks, orphans, warnings: names(body['warnings']) };
}

export function parseDockerProject(body: Record<string, unknown>): DockerProject | string {
  if (typeof body['has_compose'] !== 'boolean') return 'no boolean `has_compose`';
  return { has_compose: body['has_compose'] };
}

function usageProject(raw: unknown): DockerUsageProject {
  const entry = isRecord(raw) ? raw : {};
  return { images_bytes: count(entry['images_bytes']), volumes_bytes: count(entry['volumes_bytes']), reclaimable_bytes: count(entry['reclaimable_bytes']) };
}

export function parseDockerUsage(body: Record<string, unknown>): DockerUsage | string {
  const engine = parseEngine(body['engine']);
  if (typeof engine === 'string') return engine;
  const unattributed = isRecord(body['unattributed']) ? body['unattributed'] : {};
  const totals = isRecord(body['totals']) ? body['totals'] : {};
  return {
    engine,
    projects: (Array.isArray(body['projects']) ? body['projects'] : []).slice(0, MAX_STACKS).map(usageProject),
    unattributed: {
      images_bytes: count(unattributed['images_bytes']),
      volumes_bytes: count(unattributed['volumes_bytes']),
      build_cache_bytes: count(unattributed['build_cache_bytes']),
    },
    totals: {
      images_bytes: count(totals['images_bytes']),
      volumes_bytes: count(totals['volumes_bytes']),
      build_cache_bytes: count(totals['build_cache_bytes']),
      reclaimable_bytes: count(totals['reclaimable_bytes']),
    },
  };
}

export function parseDockerLogs(body: Record<string, unknown>): DockerLogs | string {
  const engine = parseEngine(body['engine']);
  if (typeof engine === 'string') return engine;
  if (!Array.isArray(body['lines'])) return 'no `lines` array';
  if (typeof body['service'] !== 'string') return 'no string `service`';
  return {
    engine,
    project: text(body['project']),
    service: body['service'].slice(0, 200),
    tail: count(body['tail']) ?? 0,
    tail_capped: body['tail_capped'] === true,
    errors_only: body['errors_only'] === true,
    lines: body['lines']
      .filter((line): line is string => typeof line === 'string')
      .slice(0, DOCKER_TAIL_MAX)
      .map((line) => line.slice(0, MAX_LINE)),
    truncated: body['truncated'] === true,
    redactions: count(body['redactions']) ?? 0,
  };
}

function parseFailures(raw: unknown): DockerFailure[] {
  if (!Array.isArray(raw)) return [];
  return (raw as unknown[]).slice(0, MAX_STACKS).filter(isRecord).map((entry) => ({
    project: text(entry['project']) ?? '',
    kind: text(entry['kind']) ?? '',
    name: text(entry['name']) ?? '',
    reason: text(entry['reason']) ?? '',
  }));
}

export function parseDockerStop(body: Record<string, unknown>): DockerStopBody | string {
  const engine = parseEngine(body['engine']);
  if (typeof engine === 'string') return engine;
  if (!Array.isArray(body['stopped'])) return 'no `stopped` array';
  return {
    engine,
    stopped: (body['stopped'] as unknown[]).slice(0, MAX_STACKS).filter(isRecord).map((entry) => ({
      project: text(entry['project']) ?? '',
      // The CLI lists the services; a count is accepted too.
      services: Array.isArray(entry['services']) ? entry['services'].length : (count(entry['services']) ?? 0),
    })),
    failed: parseFailures(body['failed']),
    volumes_kept: body['volumes_kept'] !== false,
    nothing_running: body['nothing_running'] === true,
  };
}

export function parseDockerClean(body: Record<string, unknown>): DockerCleanBody | string {
  const engine = parseEngine(body['engine']);
  if (typeof engine === 'string') return engine;
  if (!Array.isArray(body['orphans'])) return 'no `orphans` array';
  const entries = (raw: unknown): Record<string, unknown>[] => (Array.isArray(raw) ? (raw as unknown[]).slice(0, MAX_STACKS).filter(isRecord) : []);
  return {
    engine,
    applied: body['applied'] === true,
    volumes: body['volumes'] === true,
    orphans: entries(body['orphans']).map((entry) => ({
      project: text(entry['project']) ?? '',
      worktree: text(entry['worktree']),
      containers: names(entry['containers']),
      networks: names(entry['networks']),
      volumes: names(entry['volumes']),
    })),
    removed: entries(body['removed']).map((entry) => ({
      project: text(entry['project']) ?? '',
      containers: names(entry['containers']),
      networks: names(entry['networks']),
      volumes: names(entry['volumes']),
    })),
    skipped: entries(body['skipped']).map((entry) => ({ project: text(entry['project']) ?? '', reason: text(entry['reason']) ?? '' })),
    failed: parseFailures(body['failed']),
  };
}

// ── operations ────────────────────────────────────────────────────────────────

/** `devteam docker status --path <root> --orphans`. */
export function dockerStatus(context: CliContext, root: string): Promise<OperationResult<DockerStatus>> {
  return run(context, ['docker', 'status', '--path', root, '--orphans'], parseDockerStatus);
}

/** `devteam docker project --path <root>`. */
export function dockerProject(context: CliContext, root: string): Promise<OperationResult<DockerProject>> {
  return run(context, ['docker', 'project', '--path', root], parseDockerProject);
}

/** `devteam docker usage --path <root>`. */
export function dockerUsage(context: CliContext, root: string): Promise<OperationResult<DockerUsage>> {
  return run(context, ['docker', 'usage', '--path', root], parseDockerUsage);
}

/** A tail the CLI accepts: an integer from 1 to 2000, 200 when the value is not a number. */
export function clampTail(raw: unknown): number {
  if (typeof raw !== 'number' || !Number.isFinite(raw)) return DOCKER_TAIL_DEFAULT;
  return Math.min(DOCKER_TAIL_MAX, Math.max(1, Math.floor(raw)));
}

/** `devteam docker logs <service> --path <root> --tail <n> [--errors]`. */
export function dockerLogs(
  context: CliContext,
  root: string,
  service: string,
  tail: number,
  errorsOnly: boolean,
): Promise<OperationResult<DockerLogs>> {
  if (!DOCKER_SERVICE_NAME.test(service)) return refused('docker logs', 'a service name is letters, digits, dots, underscores and hyphens');
  return run(
    context,
    ['docker', 'logs', service, '--path', root, '--tail', String(clampTail(tail)), ...(errorsOnly ? ['--errors'] : [])],
    parseDockerLogs,
  );
}

/** `devteam docker stop --path <root>`: the canonical form, with the write deadline. */
export function dockerStop(context: CliContext, root: string): Promise<OperationResult<DockerStopBody>> {
  return run({ ...context, timeoutMs: GATED_TIMEOUT_MS }, ['docker', 'stop', '--path', root], parseDockerStop);
}

/** `devteam docker clean --orphans --path <root>`: the preview, which removes nothing. */
export function dockerCleanPreview(context: CliContext, root: string): Promise<OperationResult<DockerCleanBody>> {
  return run(context, ['docker', 'clean', '--orphans', '--path', root], parseDockerClean);
}

/**
 * `devteam docker clean --apply --orphans --path <root> --project <name>… [--volumes]`: the canonical
 * form, with `--apply` as the third word. Every project is one the preview listed and the user
 * confirmed; a name that is not a compose project name is refused rather than passed on.
 */
export function dockerCleanApply(
  context: CliContext,
  root: string,
  projects: readonly string[],
  volumes: boolean,
): Promise<OperationResult<DockerCleanBody>> {
  if (projects.length === 0) return refused('docker clean', 'there is no confirmed orphan stack to remove');
  if (!projects.every((project) => DOCKER_PROJECT_NAME.test(project))) {
    return refused('docker clean', 'a project name is lowercase letters, digits, underscores and hyphens');
  }
  return run(
    { ...context, timeoutMs: GATED_TIMEOUT_MS },
    [
      'docker',
      'clean',
      '--apply',
      '--orphans',
      '--path',
      root,
      ...projects.flatMap((project) => ['--project', project]),
      ...(volumes ? ['--volumes'] : []),
    ],
    parseDockerClean,
  );
}
