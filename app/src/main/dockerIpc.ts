/**
 * The IPC channels for the per-project Docker "Environment" tab (ADR-0081).
 *
 * The renderer names a registered project id and nothing else about where to act: the folder is
 * resolved here from the registry (`resolveProject`), never taken from the renderer. A service name
 * must match the CLI's pattern *and* appear in this process's last `status` body for that project.
 * Stop and clean are confirmed in native dialogs built from a status or preview this process ran
 * itself, and the apply names exactly the projects the user confirmed. No channel starts a stack.
 *
 * `createDockerHandlers` holds the logic with every side effect injected, so the tests drive it
 * without Electron; `registerDockerIpc` only binds it to the channels.
 */

import { dialog, shell, type NativeImage } from 'electron';

import {
  clampTail,
  dockerCleanApply,
  dockerCleanPreview,
  dockerLogs,
  dockerProject,
  dockerStatus,
  dockerStop,
  dockerUsage,
  DOCKER_PROJECT_NAME,
  DOCKER_SERVICE_NAME,
} from '../cli/dockerOperations.js';
import type { CliContext } from '../cli/operations.js';
import {
  CHANNELS,
  type DockerActionAnswer,
  type DockerCleanBody,
  type DockerLogs,
  type DockerOpenPortAnswer,
  type DockerStack,
  type DockerStatus,
  type DockerStatusAnswer,
  type DockerStopBody,
  type DockerUsage,
  type OperationResult,
} from '../shared/api.js';

type Failure = Extract<OperationResult<never>, { ok: false }>;

const NO_CLI: Failure = {
  ok: false,
  kind: 'unavailable',
  message: 'No `devteam` CLI was found on this host.',
  hint: 'Install it with the devteam installer, or point the app at one with DEVTEAM_CLI_PATH.',
  exitCode: null,
  command: 'devteam',
  durationMs: 0,
};

function refusal(command: string, message: string, kind: Failure['kind'] = 'refused', reason?: string): Failure {
  return {
    ok: false,
    kind,
    message,
    ...(reason !== undefined ? { reason } : {}),
    exitCode: null,
    command: `devteam ${command}`,
    durationMs: 0,
  };
}

// ── pure rules ────────────────────────────────────────────────────────────────

/** The services of the stacks that belong to this checkout (`worktree === null`): the only ones `docker logs` resolves. */
export function checkoutServices(status: DockerStatus): readonly string[] {
  return status.stacks.filter((stack) => stack.worktree === null).flatMap((stack) => stack.services.map((service) => service.service));
}

/** A service name that matches the CLI's pattern, or `null`. */
export function dockerServiceName(raw: unknown): string | null {
  return typeof raw === 'string' && raw.length <= 200 && DOCKER_SERVICE_NAME.test(raw) ? raw : null;
}

/** Why `service` may not be read, against the project's last status; `null` when it may. */
export function logsProblem(status: DockerStatus | undefined, service: string): string | null {
  if (status === undefined) return 'Refresh the Environment tab first: no status of this project has been read yet.';
  if (!checkoutServices(status).includes(service)) return 'That is not a service of this checkout. Refresh the tab.';
  return null;
}

/**
 * The URL to open for a port of a service in the last status, or `null`: a valid host port, a TCP
 * port the CLI gave a `url` for, and that `url` exactly `http://localhost:<port>`.
 */
export function openablePortUrl(status: DockerStatus | undefined, service: string, hostPort: unknown): string | null {
  if (status === undefined || typeof hostPort !== 'number' || !Number.isInteger(hostPort) || hostPort < 1 || hostPort > 65_535) return null;
  const wanted = `http://localhost:${hostPort}`;
  for (const stack of [...status.stacks, ...status.orphans]) {
    for (const entry of stack.services) {
      if (entry.service !== service) continue;
      for (const port of entry.ports) {
        if (port.host_port === hostPort && port.protocol.toLowerCase() === 'tcp' && port.url === wanted) return wanted;
      }
    }
  }
  return null;
}

/** What `docker:stop` may act on, from a fresh status: this checkout's stacks, or the reason it must not. */
export function stopPlan(status: DockerStatus): { readonly stacks: readonly DockerStack[] } | { readonly problem: Failure } {
  if (!status.engine.available) {
    return { problem: refusal('docker stop', 'Docker is not available, so there is nothing to stop.', 'environment', status.engine.reason ?? 'daemon_down') };
  }
  if (status.engine.remote) {
    return { problem: refusal('docker stop', 'This project uses a remote Docker context. devteam only reads from it.', 'environment', 'remote_context') };
  }
  const stacks = status.stacks.filter((stack) => stack.worktree === null);
  if (stacks.some((stack) => stack.shared_name)) {
    return {
      problem: refusal(
        'docker stop',
        'Another checkout uses this compose project name, so devteam refuses to stop it.',
        'conflict',
        'shared_project_name',
      ),
    };
  }
  return { stacks };
}

/** The compose projects a clean may name: the preview's own, in the shape the CLI prints. */
export function cleanProjects(preview: DockerCleanBody): readonly string[] {
  return preview.orphans.map((orphan) => orphan.project).filter((project) => DOCKER_PROJECT_NAME.test(project));
}

export interface MessageBoxSpec {
  readonly type: 'question' | 'warning';
  readonly title: string;
  readonly message: string;
  readonly detail: string;
  readonly buttons: readonly [string, string];
  readonly defaultId: 1;
  readonly cancelId: 1;
}

const MAX_LISTED = 5;
const MAX_NAME = 100;

function plural(count: number, one: string, many: string): string {
  return `${count} ${count === 1 ? one : many}`;
}

function listed(lines: readonly string[], max = MAX_LISTED): string {
  const shown = lines.slice(0, max).map((line) => (line.length > MAX_NAME ? `${line.slice(0, MAX_NAME)}…` : line));
  if (lines.length > max) shown.push(`and ${lines.length - max} more`);
  return shown.join('\n');
}

export function stopDialog(stacks: readonly DockerStack[]): MessageBoxSpec {
  return {
    type: 'question',
    title: 'Stop stacks',
    message: `Stop ${plural(stacks.length, 'stack', 'stacks')}?`,
    detail: `${listed(stacks.map((stack) => stack.project))}\n\nContainers and networks are stopped and removed. Volumes are kept.`,
    buttons: ['Stop', 'Cancel'],
    defaultId: 1,
    cancelId: 1,
  };
}

export function cleanDialog(preview: DockerCleanBody, wantVolumes: boolean): MessageBoxSpec {
  const lines = preview.orphans.map(
    (orphan) => `${orphan.project}: ${plural(orphan.containers.length, 'container', 'containers')}, ${plural(orphan.networks.length, 'network', 'networks')}`,
  );
  return {
    type: 'warning',
    title: 'Remove orphan stacks',
    message: `Remove ${plural(preview.orphans.length, 'orphan stack', 'orphan stacks')}?`,
    detail: `${listed(lines)}${wantVolumes ? '' : '\n\nVolumes are kept.'}`,
    buttons: ['Remove', 'Cancel'],
    defaultId: 1,
    cancelId: 1,
  };
}

export function volumesDialog(volumes: readonly string[]): MessageBoxSpec {
  return {
    type: 'warning',
    title: 'Remove volumes',
    message: `Also remove ${plural(volumes.length, 'volume', 'volumes')}?`,
    detail: `${listed(volumes, 10)}\n\nThis deletes their data and cannot be undone.`,
    buttons: ['Remove volumes', 'Cancel'],
    defaultId: 1,
    cancelId: 1,
  };
}

// ── handlers ──────────────────────────────────────────────────────────────────

export interface DockerIpcDeps {
  readonly context: () => Promise<CliContext | null>;
  /** The registry's folder for a project id, or the refusal; never a renderer-supplied path. */
  readonly resolveProject: (projectId: string) => Promise<{ readonly path: string } | OperationResult<never>>;
  /** A native message box; resolves to the index of the button pressed. */
  readonly showMessageBox: (spec: MessageBoxSpec) => Promise<{ readonly response: number }>;
  readonly openExternal: (url: string) => Promise<void>;
}

export interface DockerHandlers {
  readonly status: (projectId: unknown) => Promise<OperationResult<DockerStatusAnswer>>;
  readonly usage: (projectId: unknown) => Promise<OperationResult<DockerUsage>>;
  readonly logs: (projectId: unknown, service: unknown, tail: unknown, errorsOnly: unknown) => Promise<OperationResult<DockerLogs>>;
  readonly stop: (projectId: unknown) => Promise<OperationResult<DockerActionAnswer<DockerStopBody>>>;
  readonly cleanOrphans: (projectId: unknown, wantVolumes: unknown) => Promise<OperationResult<DockerActionAnswer<DockerCleanBody>>>;
  readonly openPort: (projectId: unknown, service: unknown, hostPort: unknown) => Promise<DockerOpenPortAnswer>;
}

export function createDockerHandlers(deps: DockerIpcDeps): DockerHandlers {
  /** The last `status` body per project: what service names and port links are checked against. */
  const lastStatus = new Map<string, DockerStatus>();
  /** Projects with a stop or clean in flight, so a second click cannot open a second dialog. */
  const busy = new Set<string>();

  async function target(projectId: unknown, command: string): Promise<{ id: string; ctx: CliContext; root: string } | Failure> {
    if (typeof projectId !== 'string' || projectId === '' || projectId.length > 128) {
      return refusal(command, `\`devteam ${command}\` was not given an argument this app recognises.`);
    }
    const resolved = await deps.resolveProject(projectId);
    if (!('path' in resolved)) return resolved.ok ? NO_CLI : resolved;
    const ctx = await deps.context();
    if (ctx === null) return NO_CLI;
    return { id: projectId, ctx, root: resolved.path };
  }

  async function exclusive<T>(
    id: string,
    command: string,
    body: () => Promise<OperationResult<T>>,
  ): Promise<OperationResult<T>> {
    if (busy.has(id)) return refusal(command, 'An action is already running for this project.');
    busy.add(id);
    try {
      return await body();
    } finally {
      busy.delete(id);
    }
  }

  const done = <T>(base: Extract<OperationResult<unknown>, { ok: true }>, body: T): OperationResult<DockerActionAnswer<T>> => ({
    ...base,
    data: { outcome: 'done', body },
  });
  const cancelled = (command: string): OperationResult<DockerActionAnswer<never>> => ({
    ok: true,
    outcome: 'success',
    data: { outcome: 'cancelled' },
    command: `devteam ${command}`,
    durationMs: 0,
  });

  return {
    async status(projectId) {
      const found = await target(projectId, 'docker status');
      if ('ok' in found) return found;
      const status = await dockerStatus(found.ctx, found.root);
      if (!status.ok) return status;
      lastStatus.set(found.id, status.data);
      let project: DockerStatusAnswer['project'] = null;
      if (status.data.stacks.length === 0 && status.data.engine.available) {
        // Only to tell "no compose file" from "nothing running"; a failure here leaves it unknown.
        const read = await dockerProject(found.ctx, found.root);
        if (read.ok) project = read.data;
      }
      return { ...status, data: { status: status.data, project } };
    },

    async usage(projectId) {
      const found = await target(projectId, 'docker usage');
      if ('ok' in found) return found;
      return dockerUsage(found.ctx, found.root);
    },

    async logs(projectId, service, tail, errorsOnly) {
      const found = await target(projectId, 'docker logs');
      if ('ok' in found) return found;
      const name = dockerServiceName(service);
      if (name === null) return refusal('docker logs', 'A service name is letters, digits, dots, underscores and hyphens.');
      const problem = logsProblem(lastStatus.get(found.id), name);
      if (problem !== null) return refusal('docker logs', problem, 'refused', 'unknown_service');
      return dockerLogs(found.ctx, found.root, name, clampTail(tail), errorsOnly === true);
    },

    async stop(projectId) {
      const found = await target(projectId, 'docker stop');
      if ('ok' in found) return found;
      return exclusive(found.id, 'docker stop', async () => {
        const status = await dockerStatus(found.ctx, found.root);
        if (!status.ok) return status;
        lastStatus.set(found.id, status.data);
        const plan = stopPlan(status.data);
        if ('problem' in plan) return plan.problem;
        if (plan.stacks.length === 0) {
          // Nothing was named in a dialog, so nothing is stopped: a stack that appeared since is not touched.
          return done(status, {
            engine: status.data.engine,
            stopped: [],
            failed: [],
            volumes_kept: true,
            nothing_running: true,
          });
        }
        const { response } = await deps.showMessageBox(stopDialog(plan.stacks));
        if (response !== 0) return cancelled('docker stop');
        const stopped = await dockerStop(found.ctx, found.root);
        return stopped.ok ? done(stopped, stopped.data) : stopped;
      });
    },

    async cleanOrphans(projectId, wantVolumes) {
      const found = await target(projectId, 'docker clean');
      if ('ok' in found) return found;
      if (typeof wantVolumes !== 'boolean') return refusal('docker clean', '`docker clean` was not given an argument this app recognises.');
      return exclusive(found.id, 'docker clean', async () => {
        const preview = await dockerCleanPreview(found.ctx, found.root);
        if (!preview.ok) return preview;
        if (!preview.data.engine.available || preview.data.engine.remote) {
          return refusal('docker clean', 'Docker is not available here, or this project uses a remote Docker context.', 'environment');
        }
        const projects = cleanProjects(preview.data);
        if (projects.length === 0) return done(preview, preview.data);
        const confirmedOrphans = preview.data.orphans.filter((orphan) => projects.includes(orphan.project));
        const listing = { ...preview.data, orphans: confirmedOrphans };
        if ((await deps.showMessageBox(cleanDialog(listing, wantVolumes))).response !== 0) return cancelled('docker clean');
        const volumes = confirmedOrphans.flatMap((orphan) => orphan.volumes);
        let removeVolumes = false;
        if (wantVolumes && volumes.length > 0) {
          // Dismissing this one still removes the stacks the first dialog confirmed, and keeps their volumes.
          removeVolumes = (await deps.showMessageBox(volumesDialog(volumes))).response === 0;
        }
        const applied = await dockerCleanApply(found.ctx, found.root, projects, removeVolumes);
        return applied.ok ? done(applied, applied.data) : applied;
      });
    },

    async openPort(projectId, service, hostPort) {
      const found = await target(projectId, 'docker status');
      if ('ok' in found) return { ok: false, message: found.message };
      const name = dockerServiceName(service);
      const url = name === null ? null : openablePortUrl(lastStatus.get(found.id), name, hostPort);
      if (url === null) return { ok: false, message: 'That port is not a web port of this project. Refresh the tab.' };
      try {
        await deps.openExternal(url);
        return { ok: true };
      } catch {
        return { ok: false, message: 'The browser could not be opened.' };
      }
    },
  };
}

// ── registration ──────────────────────────────────────────────────────────────

export interface DockerRegistration {
  /** The one door to `ipcMain.handle` (`trustedHandler` applied), as `ipc.ts` builds it. */
  readonly handle: (channel: string, listener: (event: never, ...args: unknown[]) => unknown) => void;
  readonly context: () => Promise<CliContext | null>;
  readonly resolveProject: DockerIpcDeps['resolveProject'];
  readonly dialogIcon?: NativeImage | null | undefined;
}

export function registerDockerIpc(deps: DockerRegistration): DockerHandlers {
  const handlers = createDockerHandlers({
    context: deps.context,
    resolveProject: deps.resolveProject,
    showMessageBox: (spec) =>
      dialog.showMessageBox({
        ...(deps.dialogIcon != null ? { icon: deps.dialogIcon } : {}),
        type: spec.type,
        title: spec.title,
        message: spec.message,
        detail: spec.detail,
        buttons: [...spec.buttons],
        defaultId: spec.defaultId,
        cancelId: spec.cancelId,
        noLink: true,
      }),
    openExternal: (url) => shell.openExternal(url, { activate: true }),
  });
  deps.handle(CHANNELS.dockerStatus, (_event, projectId) => handlers.status(projectId));
  deps.handle(CHANNELS.dockerUsage, (_event, projectId) => handlers.usage(projectId));
  deps.handle(CHANNELS.dockerLogs, (_event, projectId, service, tail, errorsOnly) => handlers.logs(projectId, service, tail, errorsOnly));
  deps.handle(CHANNELS.dockerStop, (_event, projectId) => handlers.stop(projectId));
  deps.handle(CHANNELS.dockerCleanOrphans, (_event, projectId, wantVolumes) => handlers.cleanOrphans(projectId, wantVolumes));
  deps.handle(CHANNELS.dockerOpenPort, (_event, projectId, service, hostPort) => handlers.openPort(projectId, service, hostPort));
  return handlers;
}
