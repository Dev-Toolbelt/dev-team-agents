/**
 * The local-Docker operations (ADR-0081): `devteam docker project|status|usage|logs|stop|clean|up|down`
 * through `run()`.
 *
 * Same discipline as `workflowOperations.ts`: every argument vector is built here from validated
 * values as an array (never a shell string), `COMMAND_SHAPES` is consulted before anything is
 * spawned, and every document is checked for the keys a screen reads. `root` is always a folder
 * `main/dockerIpc.ts` resolved from a registered project id, never a renderer string. A reader
 * ignores unknown keys (additive by contract); a known key of the wrong type is reported.
 *
 * `stop`, `down` and `clean --apply` can outlast the default read deadline (a graceful `compose down`
 * waits on each container), so they run with the long write deadline.
 */

import type {
  DockerCleanBody,
  DockerDownBody,
  DockerEngine,
  DockerEngineReason,
  DockerFailure,
  DockerHealth,
  DockerLogs,
  DockerMapBody,
  DockerMapRequest,
  DockerPort,
  DockerProject,
  DockerService,
  DockerStack,
  DockerStatus,
  DockerStopBody,
  DockerUpBody,
  DockerUsage,
  DockerUsageProject,
  OperationResult,
} from '../shared/api.js';
import { OUTCOME_BY_EXIT, type CliDocument, type CliResult } from './contract.js';
import { describe } from './invoke.js';
import { argvProblem, GATED_TIMEOUT_MS, run, toOperationResult, type CliContext } from './operations.js';
import { streamDevteam, type StreamEnd } from './stream.js';

/** A service name, as the CLI accepts one (`devteam docker logs`). */
export const DOCKER_SERVICE_NAME = /^[a-zA-Z0-9][a-zA-Z0-9._-]*$/;
/** A compose project name as a stack is attributed under; the CLI prints only these. */
export const DOCKER_PROJECT_NAME = /^[a-z0-9][a-z0-9_-]*$/;
/** The sha256 hex `docker up` previews and `--expect` takes back. */
export const CONFIG_DIGEST = /^[0-9a-f]{64}$/;
export const DOCKER_TAIL_DEFAULT = 200;
export const DOCKER_TAIL_MAX = 2000;
/**
 * The deadline of `docker up --apply`: above the CLI's own 900 s compose timeout, so the CLI reports
 * a timeout (`failed[].reason: "timeout"`) before the app kills the process. The `up` preview uses the read deadline.
 */
export const DOCKER_UP_APPLY_TIMEOUT_MS = 16 * 60_000;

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
  const hostIp = text(raw['host_ip']);
  const hostIps = names(raw['host_ips']);
  return {
    host_ip: hostIp,
    // An older CLI that sends no `host_ips` still has the one `host_ip`.
    host_ips: hostIps.length > 0 ? hostIps : hostIp !== null ? [hostIp] : [],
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
    config_files: names(raw['config_files']),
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

function relativeFiles(raw: unknown): string[] {
  return Array.isArray(raw) ? raw.filter((entry): entry is string => typeof entry === 'string' && entry !== '').slice(0, 100).map((entry) => entry.slice(0, 500)) : [];
}

export function parseDockerMap(body: Record<string, unknown>): DockerMapBody | string {
  if (body['ok'] !== true || body['applied'] !== true) return 'the mapping was not applied';
  const source = body['files_source'];
  return {
    project_file: typeof body['project_file'] === 'string' ? body['project_file'].slice(0, 500) : '.dev-team-agents/project.json',
    cleared: body['cleared'] === true,
    files_source: source === 'root' || source === 'mapped' || source === 'invalid' || source === 'none' ? source : null,
    mapped_files: relativeFiles(body['mapped_files']),
    config_files: relativeFiles(body['config_files']),
  };
}

export function parseDockerProject(body: Record<string, unknown>): DockerProject | string {
  if (typeof body['has_compose'] !== 'boolean') return 'no boolean `has_compose`';
  const source = body['files_source'];
  return {
    has_compose: body['has_compose'],
    files_source: source === 'root' || source === 'mapped' || source === 'invalid' || source === 'none' ? source : null,
    mapped_files: relativeFiles(body['mapped_files']),
    mapping_error: typeof body['mapping_error'] === 'string' ? body['mapping_error'].slice(0, 500) : null,
    candidates: relativeFiles(body['candidates']),
    // A CLI that predates these keys reports none: the strip is then drawn from `files_source` alone.
    files_in_use: relativeFiles(body['files_in_use']),
    root_file: typeof body['root_file'] === 'string' && body['root_file'] !== '' ? body['root_file'].slice(0, 500) : null,
  };
}

function usageProject(raw: unknown): DockerUsageProject {
  const entry = isRecord(raw) ? raw : {};
  return {
    containers_bytes: count(entry['containers_bytes']),
    images_bytes: count(entry['images_bytes']),
    volumes_bytes: count(entry['volumes_bytes']),
    volumes_count: count(entry['volumes_count']),
    reclaimable_bytes: count(entry['reclaimable_bytes']),
  };
}

export function parseDockerUsage(body: Record<string, unknown>): DockerUsage | string {
  const engine = parseEngine(body['engine']);
  if (typeof engine === 'string') return engine;
  const unattributed = isRecord(body['unattributed']) ? body['unattributed'] : {};
  const totals = isRecord(body['totals']) ? body['totals'] : {};
  return {
    engine,
    mode: body['mode'] === 'full' ? 'full' : 'fast',
    projects: (Array.isArray(body['projects']) ? body['projects'] : []).slice(0, MAX_STACKS).map(usageProject),
    unattributed: {
      containers_bytes: count(unattributed['containers_bytes']),
      images_bytes: count(unattributed['images_bytes']),
      volumes_bytes: count(unattributed['volumes_bytes']),
      build_cache_bytes: count(unattributed['build_cache_bytes']),
    },
    totals: {
      containers_bytes: count(totals['containers_bytes']),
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
    skipped: (Array.isArray(body['skipped']) ? (body['skipped'] as unknown[]) : []).slice(0, MAX_STACKS).filter(isRecord).map((entry) => ({
      project: text(entry['project']) ?? text(entry['name']) ?? '',
      reason: text(entry['reason']) ?? '',
    })),
    volumes_kept: body['volumes_kept'] !== false,
    nothing_running: body['nothing_running'] === true,
  };
}

/** The line counts a streamed run's `result` event carries; absent keys stay absent. */
function outputCounts(body: Record<string, unknown>): { output_lines?: number; output_dropped?: number } {
  const lines = count(body['output_lines']);
  const dropped = count(body['output_dropped']);
  return { ...(lines !== null ? { output_lines: lines } : {}), ...(dropped !== null ? { output_dropped: dropped } : {}) };
}

export function parseDockerUp(body: Record<string, unknown>): DockerUpBody | string {
  const engine = parseEngine(body['engine']);
  if (typeof engine === 'string') return engine;
  if (typeof body['applied'] !== 'boolean') return 'no boolean `applied`';
  const entries = (raw: unknown): Record<string, unknown>[] => (Array.isArray(raw) ? (raw as unknown[]).slice(0, MAX_SERVICES).filter(isRecord) : []);
  return {
    engine,
    applied: body['applied'],
    project: text(body['project']),
    new_stack: body['new_stack'] === true,
    working_dir: text(body['working_dir']),
    worktree: text(body['worktree']),
    config_files: names(body['config_files']),
    services: entries(body['services']).flatMap((entry) =>
      typeof entry['service'] === 'string' && entry['service'] !== '' ? [{ service: entry['service'].slice(0, 200), state: text(entry['state']) }] : [],
    ),
    config_digest: typeof body['config_digest'] === 'string' && CONFIG_DIGEST.test(body['config_digest']) ? body['config_digest'] : null,
    included_files: names(body['included_files']),
    risks: entries(body['risks']).flatMap((entry) =>
      typeof entry['flag'] === 'string' && (typeof entry['service'] === 'string' || entry['service'] === null || entry['service'] === undefined)
        ? [{ service: typeof entry['service'] === 'string' ? entry['service'].slice(0, 200) : null, flag: entry['flag'].slice(0, 100), detail: text(entry['detail']) }]
        : [],
    ),
    started: names(body['started']),
    failed: parseFailures(body['failed']),
    ...outputCounts(body),
  };
}

export function parseDockerDown(body: Record<string, unknown>): DockerDownBody | string {
  const engine = parseEngine(body['engine']);
  if (typeof engine === 'string') return engine;
  if (typeof body['project'] !== 'string') return 'no string `project`';
  return {
    engine,
    project: body['project'].slice(0, 200),
    working_dir: text(body['working_dir']),
    worktree: text(body['worktree']),
    config_files: names(body['config_files']),
    stopped: names(body['stopped']),
    failed: parseFailures(body['failed']),
    volumes_kept: body['volumes_kept'] !== false,
    ...outputCounts(body),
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

/** A path `docker map` may be given: relative, POSIX, no `..`, no NUL, not empty. The CLI is the real validator. */
export function mappablePath(raw: unknown): string | null {
  if (typeof raw !== 'string' || raw === '' || raw.length > 500 || raw.includes('\0') || raw.includes('\\')) return null;
  if (raw.startsWith('/') || raw.startsWith('-') || /^[a-zA-Z]:/.test(raw)) return null;
  if (raw.split('/').some((part) => part === '..' || part === '')) return null;
  return raw;
}

/** `devteam docker map --apply --path <root> (--file <f>… | --clear)`. */
export function dockerMap(context: CliContext, root: string, request: DockerMapRequest): Promise<OperationResult<DockerMapBody>> {
  const tail = 'clear' in request ? ['--clear'] : request.files.flatMap((file) => ['--file', file]);
  if (!('clear' in request) && (request.files.length === 0 || !request.files.every((file) => mappablePath(file) !== null))) {
    return refused('docker map', 'a compose file is a relative path inside the project, without ..');
  }
  return run({ ...context, timeoutMs: GATED_TIMEOUT_MS }, ['docker', 'map', '--apply', '--path', root, ...tail], parseDockerMap);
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

/**
 * `devteam docker up --path <root> [--project <name>]`: the preview, which starts nothing. It
 * reads with the default deadline.
 */
export function dockerUpPreview(context: CliContext, root: string, project: string | null): Promise<OperationResult<DockerUpBody>> {
  if (project !== null && !DOCKER_PROJECT_NAME.test(project)) {
    return refused('docker up', 'a project name is lowercase letters, digits, underscores and hyphens');
  }
  return run(context, ['docker', 'up', '--path', root, ...(project !== null ? ['--project', project] : [])], parseDockerUp);
}

/**
 * `devteam docker up --apply --path <root> --project <name> --expect <digest>`: the canonical form, `--apply`
 * first. The name and the digest are the ones the preview returned and the user confirmed, so an apply never
 * starts a stack, or a configuration, the dialog did not show.
 */
export function dockerUpApply(context: CliContext, root: string, project: string, digest: string): Promise<OperationResult<DockerUpBody>> {
  if (!DOCKER_PROJECT_NAME.test(project)) return refused('docker up', 'a project name is lowercase letters, digits, underscores and hyphens');
  if (!CONFIG_DIGEST.test(digest)) return refused('docker up', 'the configuration digest is 64 hex characters');
  return run(
    { ...context, timeoutMs: DOCKER_UP_APPLY_TIMEOUT_MS },
    ['docker', 'up', '--apply', '--path', root, '--project', project, '--expect', digest],
    parseDockerUp,
  );
}

/** `devteam docker down --path <root> --project <name>`: one stack, with the write deadline, like `stop`. */
export function dockerDown(context: CliContext, root: string, project: string): Promise<OperationResult<DockerDownBody>> {
  if (!DOCKER_PROJECT_NAME.test(project)) return refused('docker down', 'a project name is lowercase letters, digits, underscores and hyphens');
  return run({ ...context, timeoutMs: GATED_TIMEOUT_MS }, ['docker', 'down', '--path', root, '--project', project], parseDockerDown);
}

// ── streamed up and down ─────────────────────────────────────────────────────

/** The longest line a streamed run hands on; the CLI caps at 500 too, and this is the app's own bound. */
export const DOCKER_OUTPUT_LINE_MAX = 500;
/** The most `output` events forwarded to the window; the CLI caps at the same number, and this holds if it does not. */
export const DOCKER_OUTPUT_EVENTS_MAX = 5000;
/** What an older CLI answers a flag it does not know with. */
const STREAM_REJECTED = /unrecognized arguments:.*--stream/;

/**
 * Runs `args` (an Up apply or a Down with `--stream`) and hands every `output` event's line to `onLine`, in order.
 * The `result` event, or the one error line a refusal prints, is read as the document the non-stream run printed, and the
 * end is translated by `toOperationResult` exactly as `run()` does, so a refusal, a timeout and a contract breach read the same.
 * The deadline is the app's: the child is asked to stop when it passes.
 */
function runStreamed<T>(
  context: CliContext,
  args: readonly string[],
  validate: (body: Record<string, unknown>) => T | string,
  timeoutMs: number,
  onLine: (line: string) => void,
  spawnStream: typeof streamDevteam,
): Promise<OperationResult<T>> {
  const problem = argvProblem(args);
  if (problem !== null) {
    return Promise.resolve({
      ok: false,
      kind: 'refused',
      message: `this app refused to run it: ${problem}`,
      hint: 'Add the command to `COMMAND_SHAPES` deliberately, or fix the caller.',
      exitCode: null,
      command: `devteam ${args.join(' ')}`,
      durationMs: 0,
    });
  }
  const command = describe(context.binary, [...args, '--json']);
  const started = Date.now();
  let document: { readonly event: Record<string, unknown>; readonly error: boolean } | null = null;
  let timedOut = false;
  let emitted = 0;
  let overflow = 0;

  return new Promise((resolve) => {
    const settle = (end: StreamEnd): void => {
      clearTimeout(timer);
      const result = toOperationResult(cliResult(end), validate);
      // Lines past the app's own cap were not forwarded: they are counted with the ones the CLI dropped.
      if (result.ok && overflow > 0 && typeof result.data === 'object' && result.data !== null) {
        const body = result.data as { output_dropped?: number };
        resolve({ ...result, data: { ...result.data, output_dropped: (body.output_dropped ?? 0) + overflow } });
        return;
      }
      // A failed run carries no body to count them in, so the log itself says how many were not shown.
      if (!result.ok && overflow > 0) onLine(`… ${overflow} more line${overflow === 1 ? '' : 's'} not shown`);
      resolve(result);
    };
    const cliResult = (end: StreamEnd): CliResult => {
      const durationMs = Date.now() - started;
      const stderr = end.kind === 'exited' ? end.stderr : '';
      if (timedOut) return { outcome: 'timeout', timeoutMs, signal: 'SIGTERM', stdout: '', stderr, command, durationMs };
      if (end.kind === 'spawn-failed') {
        return { outcome: 'unavailable', reason: end.detail.startsWith('ENOENT') ? 'not-found' : 'spawn-failed', detail: end.detail, command, durationMs };
      }
      const breach = (reason: 'not-json' | 'empty-stdout' | 'undocumented-exit-code', detail: string, exitCode: number | null): CliResult => ({
        outcome: 'contract-breach',
        reason,
        detail,
        exitCode,
        stdout: '',
        stderr,
        command,
        durationMs,
      });
      if (end.kind === 'protocol') return breach('not-json', end.detail, null);
      const code = end.code;
      if (code === null || !(code in OUTCOME_BY_EXIT)) return breach('undocumented-exit-code', `the process ended with ${code ?? end.signal ?? 'no exit code'}`, code);
      // An older CLI rejects the flag with an argparse message on stderr: the same refusal an error line would carry.
      if (document === null && code === 2 && STREAM_REJECTED.test(stderr)) {
        document = { event: { ok: false, error: stderr.trim().split('\n').pop() ?? stderr, exit_code: 2 }, error: true };
      }
      if (document === null) return breach('empty-stdout', 'the stream ended without a result', code);
      const exitCode = code as keyof typeof OUTCOME_BY_EXIT;
      const body = document.event;
      const doc: CliDocument = document.error
        ? {
            kind: 'error',
            ok: false,
            error: String(body['error']),
            exitCode: typeof body['exit_code'] === 'number' ? body['exit_code'] : exitCode,
            ...(typeof body['hint'] === 'string' ? { hint: body['hint'] } : {}),
            ...(typeof body['details'] === 'object' && body['details'] !== null && !Array.isArray(body['details'])
              ? { details: body['details'] as Record<string, unknown> }
              : {}),
            body,
          }
        : { kind: 'payload', ok: true, body };
      return { outcome: OUTCOME_BY_EXIT[exitCode], exitCode, document: doc, stderr, command, durationMs };
    };

    const handle = spawnStream({
      binary: context.binary,
      cwd: context.cwd,
      ...(context.env !== undefined ? { env: context.env } : {}),
      ...(context.declarationFile !== undefined ? { declarationFile: context.declarationFile } : {}),
      args,
      onEvent: (event) => {
        if (event['event'] === 'output') {
          if (typeof event['line'] !== 'string') return;
          if (emitted >= DOCKER_OUTPUT_EVENTS_MAX) {
            overflow += 1;
            return;
          }
          emitted += 1;
          // Format characters (bidi overrides, zero-width joiners) are never meaningful in a build log and can reorder text.
          onLine(event['line'].replace(/\p{Cf}/gu, '').slice(0, DOCKER_OUTPUT_LINE_MAX));
        } else if (event['event'] === 'result') {
          document = { event, error: false };
        } else if ((event['event'] === undefined || event['event'] === 'error') && event['ok'] === false && typeof event['error'] === 'string') {
          document = { event, error: true };
        }
      },
      onEnd: settle,
    });
    const timer = setTimeout(() => {
      timedOut = true;
      handle.stop();
    }, timeoutMs);
  });
}

/** A CLI that predates `--stream` answers exit 2 naming the flag: the plain call still works, without live output. */
function streamRejected(result: OperationResult<unknown>): boolean {
  return !result.ok && result.kind === 'usage' && STREAM_REJECTED.test(result.message);
}

/**
 * `devteam docker up --apply --path <root> --project <name> --expect <digest> --stream`: the canonical form with the compose
 * output streamed to `onLine`. Same checks as `dockerUpApply`.
 */
export async function dockerUpApplyStream(
  context: CliContext,
  root: string,
  project: string,
  digest: string,
  onLine: (line: string) => void,
  spawnStream: typeof streamDevteam = streamDevteam,
): Promise<OperationResult<DockerUpBody>> {
  if (!DOCKER_PROJECT_NAME.test(project)) return refused('docker up', 'a project name is lowercase letters, digits, underscores and hyphens');
  if (!CONFIG_DIGEST.test(digest)) return refused('docker up', 'the configuration digest is 64 hex characters');
  const streamed = await runStreamed(
    context,
    ['docker', 'up', '--apply', '--path', root, '--project', project, '--expect', digest, '--stream'],
    parseDockerUp,
    context.timeoutMs ?? DOCKER_UP_APPLY_TIMEOUT_MS,
    onLine,
    spawnStream,
  );
  return streamRejected(streamed) ? dockerUpApply(context, root, project, digest) : streamed;
}

/** `devteam docker down --path <root> --project <name> --stream`: one stack, the compose output streamed to `onLine`. */
export async function dockerDownStream(
  context: CliContext,
  root: string,
  project: string,
  onLine: (line: string) => void,
  spawnStream: typeof streamDevteam = streamDevteam,
): Promise<OperationResult<DockerDownBody>> {
  if (!DOCKER_PROJECT_NAME.test(project)) return refused('docker down', 'a project name is lowercase letters, digits, underscores and hyphens');
  const streamed = await runStreamed(
    context,
    ['docker', 'down', '--path', root, '--project', project, '--stream'],
    parseDockerDown,
    context.timeoutMs ?? GATED_TIMEOUT_MS,
    onLine,
    spawnStream,
  );
  return streamRejected(streamed) ? dockerDown(context, root, project) : streamed;
}
