/**
 * The IPC channels for the per-project Docker tab (ADR-0081).
 *
 * The renderer names a registered project id and nothing else about where to act: the folder is
 * resolved here from the registry (`resolveProject`), never taken from the renderer. A service name
 * must match the CLI's pattern *and* appear in this process's last `status` body for that project.
 * Stop, clean, up and down are confirmed in native dialogs built from a status or preview this process
 * ran itself, and the apply names exactly what the user confirmed (for `up`, the previewed project
 * name). Only `docker:up`, after its dialog, starts a stack.
 *
 * `createDockerHandlers` holds the logic with every side effect injected, so the tests drive it
 * without Electron; `registerDockerIpc` only binds it to the channels.
 */

import { BrowserWindow, dialog, shell, type NativeImage, type WebContents } from 'electron';

import { englishTranslator, mainTranslator } from './mainTranslator.js';
import type { Translate } from '../shared/i18n/index.js';

import {
  clampTail,
  dockerCleanApply,
  dockerCleanPreview,
  dockerDownStream,
  dockerLogs,
  dockerMap,
  mappablePath,
  dockerProject,
  dockerStatus,
  dockerStop,
  dockerUpApplyStream,
  dockerUpPreview,
  dockerUsage,
  DOCKER_PROJECT_NAME,
  DOCKER_SERVICE_NAME,
} from '../cli/dockerOperations.js';
import type { CliContext } from '../cli/operations.js';
import {
  CHANNELS,
  DOCKER_OPERATION_ID,
  type DockerActionAnswer,
  type DockerCleanBody,
  type DockerDownBody,
  type DockerLogs,
  type DockerMapBody,
  type DockerOpenPortAnswer,
  type DockerOutputMessage,
  type DockerProject,
  type DockerStack,
  type DockerStatus,
  type DockerStatusAnswer,
  type DockerStopBody,
  type DockerUpBody,
  type DockerUsage,
  type OperationResult,
} from '../shared/api.js';

type Failure = Extract<OperationResult<never>, { ok: false }>;

function noCli(t: Translate): Failure {
  return {
    ok: false,
    kind: 'unavailable',
    message: t('dialog.cliMissing'),
    hint: t('dialog.cliMissingHint'),
    exitCode: null,
    command: 'devteam',
    durationMs: 0,
  };
}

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
export function logsProblem(status: DockerStatus | undefined, service: string, t: Translate = englishTranslator): string | null {
  if (status === undefined) return t('dialog.docker.refreshNoStatus');
  if (!checkoutServices(status).includes(service)) return t('dialog.docker.notService');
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
export function stopPlan(status: DockerStatus, t: Translate = englishTranslator): { readonly stacks: readonly DockerStack[] } | { readonly problem: Failure } {
  if (!status.engine.available) {
    return { problem: refusal('docker stop', t('dialog.docker.nothingToStop'), 'environment', status.engine.reason ?? 'daemon_down') };
  }
  if (status.engine.remote) {
    return { problem: refusal('docker stop', t('dialog.docker.remoteContext'), 'environment', 'remote_context') };
  }
  const stacks = status.stacks.filter((stack) => stack.worktree === null);
  if (stacks.some((stack) => stack.shared_name)) {
    return {
      problem: refusal(
        'docker stop',
        t('dialog.docker.sharedNameStop'),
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

/** The name `docker:up` / `docker:down` may name: a stack of the project's last status. */
export function knownStack(status: DockerStatus | undefined, name: unknown): DockerStack | null {
  if (status === undefined || typeof name !== 'string' || !DOCKER_PROJECT_NAME.test(name)) return null;
  return status.stacks.find((stack) => stack.project === name) ?? null;
}

/** Why `docker:up` or `docker:down` may not run against this engine, or `null`. */
export function startStopProblem(command: string, engine: DockerStatus['engine'], t: Translate = englishTranslator): Failure | null {
  if (!engine.available) {
    return refusal(command, t('dialog.docker.unavailableHere'), 'environment', engine.reason ?? 'daemon_down');
  }
  if (engine.remote) {
    return refusal(command, t('dialog.docker.remoteContext'), 'environment', 'remote_context');
  }
  if (engine.compose_version === null) {
    return refusal(command, t('dialog.docker.composeMissing'), 'environment', 'compose_missing');
  }
  return null;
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
const MAX_NAME = 200;

/** Control and bidirectional-override characters, which a path or name from a compose file must not carry into a dialog. */
// eslint-disable-next-line no-control-regex
const CONTROL_CHARS = /[\u0000-\u001f\u007f-\u009f\u200e\u200f\u202a-\u202e\u2066-\u2069]/g;

export function plain(text: string): string {
  return text.replace(CONTROL_CHARS, '');
}

export function listed(lines: readonly string[], max = MAX_LISTED, t: Translate = englishTranslator): string {
  const shown = lines.slice(0, max).map((raw) => {
    const line = plain(raw);
    return line.length > MAX_NAME ? `${line.slice(0, MAX_NAME)}…` : line;
  });
  if (lines.length > max) shown.push(t('dialog.moreItems', { count: lines.length - max }));
  return shown.join('\n');
}

export function stopDialog(stacks: readonly DockerStack[], t: Translate = englishTranslator): MessageBoxSpec {
  return {
    type: 'question',
    title: t('dialog.docker.stop.title'),
    message: t('dialog.docker.stop.message', { count: stacks.length }),
    detail: t('dialog.docker.stop.detail', { list: listed(stacks.map((stack) => stack.project), MAX_LISTED, t) }),
    buttons: [t('dialog.docker.stop.confirm'), t('dialog.cancel')],
    defaultId: 1,
    cancelId: 1,
  };
}

export function cleanDialog(preview: DockerCleanBody, wantVolumes: boolean, t: Translate = englishTranslator): MessageBoxSpec {
  const lines = preview.orphans.map((orphan) =>
    t('dialog.docker.clean.line', {
      project: orphan.project,
      containers: t('dialog.docker.containers', { count: orphan.containers.length }),
      networks: t('dialog.docker.networks', { count: orphan.networks.length }),
    }),
  );
  return {
    type: 'warning',
    title: t('dialog.docker.clean.title'),
    message: t('dialog.docker.clean.message', { count: preview.orphans.length }),
    detail: `${listed(lines, MAX_LISTED, t)}${wantVolumes ? '' : `\n\n${t('dialog.docker.volumesKept')}`}`,
    buttons: [t('dialog.docker.clean.confirm'), t('dialog.cancel')],
    defaultId: 1,
    cancelId: 1,
  };
}

export function volumesDialog(volumes: readonly string[], t: Translate = englishTranslator): MessageBoxSpec {
  return {
    type: 'warning',
    title: t('dialog.docker.volumes.title'),
    message: t('dialog.docker.volumes.message', { count: volumes.length }),
    detail: `${listed(volumes, 10, t)}\n\n${t('dialog.docker.volumes.warning')}`,
    buttons: [t('dialog.docker.volumes.confirm'), t('dialog.cancel')],
    defaultId: 1,
    cancelId: 1,
  };
}

const MAX_FILES = 10;
const MAX_SERVICES = 10;

/** Compose files shown relative to the stack's folder when they sit under it. */
function relativeTo(folder: string | null, file: string): string {
  if (folder === null || folder === '') return file;
  const base = folder.endsWith('/') ? folder : `${folder}/`;
  return file.startsWith(base) ? file.slice(base.length) : file;
}

function stackFacts(
  rawFolder: string | null,
  files: readonly string[],
  services: readonly string[],
  included: readonly string[] = [],
  t: Translate = englishTranslator,
): string {
  const folder = rawFolder === null ? null : plain(rawFolder);
  return [
    t('dialog.docker.facts.folder', { folder: folder ?? t('dialog.docker.facts.folderUnknown') }),
    files.length > 0
      ? t('dialog.docker.facts.files', { list: listed(files.map((file) => relativeTo(folder, file)), MAX_FILES, t) })
      : t('dialog.docker.facts.noFiles'),
    included.length > 0
      ? t('dialog.docker.facts.included', { list: listed(included.map((file) => relativeTo(folder, file)), MAX_FILES, t) })
      : '',
    services.length > 0
      ? t('dialog.docker.facts.services', { list: listed(services, MAX_SERVICES, t) })
      : t('dialog.docker.facts.noServices'),
  ]
    .filter((part) => part !== '')
    .join('\n\n');
}

/** One line of the "Check before starting" list, in the words of the design (§ 6). */
export function riskLine(risk: DockerUpBody['risks'][number], t: Translate = englishTranslator): string {
  const detail = risk.detail ?? '';
  if (risk.service === null) {
    if (risk.flag === 'root_file_ignored') {
      const parts = /^project\.json maps (.+); (.+) at the root is not used$/.exec(detail);
      if (parts !== null) return t('dialog.docker.risk.rootIgnored', { mapped: plain(parts[1] ?? ''), root: plain(parts[2] ?? '') });
      return detail !== ''
        ? t('dialog.docker.risk.rootIgnoredOtherDetail', { detail: plain(detail) })
        : t('dialog.docker.risk.rootIgnoredOther');
    }
    return risk.flag === 'reuses_volumes'
      ? t('dialog.docker.risk.reusesVolumes', { detail: plain(detail) })
      : `${plain(risk.flag)}${detail !== '' ? `: ${plain(detail)}` : ''}`;
  }
  const service = plain(risk.service);
  switch (risk.flag) {
    case 'privileged':
      return t('dialog.docker.risk.privileged', { service });
    case 'docker_socket_mount':
      return t('dialog.docker.risk.socket', { service });
    case 'host_root_mount':
      return t('dialog.docker.risk.hostRoot', { service });
    case 'network_mode_host':
      return t('dialog.docker.risk.hostNetwork', { service });
    case 'pid_host':
      return t('dialog.docker.risk.hostPid', { service });
    case 'cap_add':
      return t('dialog.docker.risk.capAdd', { service, detail: plain(detail) }).trimEnd();
    case 'build':
      return t('dialog.docker.risk.build', { service, context: plain(detail) || t('dialog.docker.risk.buildContext') });
    case 'all_interfaces_port':
      return t('dialog.docker.risk.allInterfaces', { service, detail: plain(detail) });
    default:
      return `${service}: ${plain(risk.flag)}${detail !== '' ? ` ${plain(detail)}` : ''}`;
  }
}

/** The Up dialog: what the preview says will start, and every risky setting it found. */
export function upDialog(preview: DockerUpBody, project: string, t: Translate = englishTranslator): MessageBoxSpec {
  const risky = preview.risks.length > 0;
  const projectRisks = preview.risks.filter((risk) => risk.service === null);
  const risks = [...projectRisks, ...preview.risks.filter((risk) => risk.service !== null)];
  const parts = [stackFacts(preview.working_dir, preview.config_files, preview.services.map((service) => service.service), preview.included_files, t)];
  if (risky) parts.push(t('dialog.docker.up.check', { list: listed(risks.map((risk) => riskLine(risk, t)), 50, t) }));
  parts.push(t('dialog.docker.up.runs'));
  return {
    type: risky ? 'warning' : 'question',
    title: t('dialog.docker.up.title'),
    message: t('dialog.docker.up.message', { project }),
    detail: parts.join('\n\n'),
    buttons: [t('dialog.docker.up.confirm'), t('dialog.cancel')],
    defaultId: 1,
    cancelId: 1,
  };
}

/** The Down dialog, built from the fresh status entry of the stack. */
export function downDialog(stack: DockerStack, t: Translate = englishTranslator): MessageBoxSpec {
  return {
    type: 'question',
    title: t('dialog.docker.down.title'),
    message: t('dialog.docker.down.message', { project: stack.project }),
    detail: t('dialog.docker.down.detail', {
      facts: stackFacts(stack.working_dir, stack.config_files, stack.services.map((service) => service.service), [], t),
    }),
    buttons: [t('dialog.docker.down.confirm'), t('dialog.cancel')],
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
  /** Whether one of this app's windows has focus: `devteam:docker-map` edits a committed file only on a user gesture in the app. */
  readonly appWindowFocused: () => boolean;
  readonly log?: (message: string) => void;
}

/** Where the output lines of one run go: the window that started it. Absent, the lines are not pushed anywhere. */
export type OutputSink = (message: DockerOutputMessage) => void;

export interface DockerHandlers {
  readonly status: (projectId: unknown, refreshProject?: unknown) => Promise<OperationResult<DockerStatusAnswer>>;
  readonly usage: (projectId: unknown) => Promise<OperationResult<DockerUsage>>;
  readonly logs: (projectId: unknown, service: unknown, tail: unknown, errorsOnly: unknown) => Promise<OperationResult<DockerLogs>>;
  readonly stop: (projectId: unknown) => Promise<OperationResult<DockerActionAnswer<DockerStopBody>>>;
  readonly cleanOrphans: (projectId: unknown, wantVolumes: unknown) => Promise<OperationResult<DockerActionAnswer<DockerCleanBody>>>;
  readonly up: (projectId: unknown, stackProject: unknown, operationId?: unknown, sink?: OutputSink) => Promise<OperationResult<DockerActionAnswer<DockerUpBody>>>;
  readonly down: (projectId: unknown, stackProject: unknown, operationId?: unknown, sink?: OutputSink) => Promise<OperationResult<DockerActionAnswer<DockerDownBody>>>;
  readonly openPort: (projectId: unknown, service: unknown, hostPort: unknown) => Promise<DockerOpenPortAnswer>;
  readonly map: (projectId: unknown, request: unknown) => Promise<OperationResult<DockerMapBody>>;
}

export function createDockerHandlers(deps: DockerIpcDeps): DockerHandlers {
  /** The last `status` body per project: what service names and port links are checked against. */
  const lastStatus = new Map<string, DockerStatus>();
  /** The last `docker project` read per project (`null` when it failed): read when the tab asks, never on a poll. */
  const lastProject = new Map<string, DockerProject | null>();
  /** Projects with a stop, clean, up or down in flight, so a second click cannot open a second dialog. */
  const busy = new Set<string>();

  /** The line sink of one streamed run, or the refusal when the renderer sent an id that is not a UUID. */
  function outputFor(
    command: string,
    projectId: string,
    operationId: unknown,
    sink: OutputSink | undefined,
    t: Translate,
  ): ((line: string) => void) | Failure {
    if (operationId === undefined) return () => undefined;
    if (typeof operationId !== 'string' || !DOCKER_OPERATION_ID.test(operationId)) {
      return refusal(command, t('dialog.argumentRefused', { command: `devteam ${command}` }));
    }
    return (line) => sink?.({ projectId, operationId, line });
  }

  async function target(projectId: unknown, command: string): Promise<{ id: string; ctx: CliContext; root: string } | Failure> {
    if (typeof projectId !== 'string' || projectId === '' || projectId.length > 128) {
      return refusal(command, (await mainTranslator())('dialog.argumentRefused', { command: `devteam ${command}` }));
    }
    const resolved = await deps.resolveProject(projectId);
    if (!('path' in resolved)) return resolved.ok ? noCli(await mainTranslator()) : resolved;
    const ctx = await deps.context();
    if (ctx === null) return noCli(await mainTranslator());
    return { id: projectId, ctx, root: resolved.path };
  }

  async function exclusive<T>(
    id: string,
    command: string,
    body: () => Promise<OperationResult<T>>,
  ): Promise<OperationResult<T>> {
    if (busy.has(id)) return refusal(command, (await mainTranslator())('dialog.docker.busy'));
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
    async status(projectId, refreshProject) {
      const found = await target(projectId, 'docker status');
      if ('ok' in found) return found;
      const status = await dockerStatus(found.ctx, found.root);
      if (!status.ok) return status;
      lastStatus.set(found.id, status.data);
      // The compose files in use change only when the tab opens, a mapping is saved, or an Up or Down ends: the renderer
      // says so with `refreshProject`, and a poll reuses the last read. A failed read is remembered as unknown until then.
      if (refreshProject === true || !lastProject.has(found.id)) {
        const read = await dockerProject(found.ctx, found.root);
        lastProject.set(found.id, read.ok ? read.data : null);
      }
      return { ...status, data: { status: status.data, project: lastProject.get(found.id) ?? null } };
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
      const t = await mainTranslator();
      if (name === null) return refusal('docker logs', t('dialog.docker.serviceName'));
      const problem = logsProblem(lastStatus.get(found.id), name, t);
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
        const t = await mainTranslator();
        const plan = stopPlan(status.data, t);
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
        const { response } = await deps.showMessageBox(stopDialog(plan.stacks, t));
        if (response !== 0) return cancelled('docker stop');
        const stopped = await dockerStop(found.ctx, found.root);
        return stopped.ok ? done(stopped, stopped.data) : stopped;
      });
    },

    async cleanOrphans(projectId, wantVolumes) {
      const found = await target(projectId, 'docker clean');
      if ('ok' in found) return found;
      if (typeof wantVolumes !== 'boolean') {
        return refusal('docker clean', (await mainTranslator())('dialog.argumentRefused', { command: 'docker clean' }));
      }
      return exclusive(found.id, 'docker clean', async () => {
        const preview = await dockerCleanPreview(found.ctx, found.root);
        if (!preview.ok) return preview;
        const t = await mainTranslator();
        if (!preview.data.engine.available || preview.data.engine.remote) {
          return refusal('docker clean', t('dialog.docker.cleanUnavailable'), 'environment');
        }
        const projects = cleanProjects(preview.data);
        if (projects.length === 0) return done(preview, preview.data);
        const confirmedOrphans = preview.data.orphans.filter((orphan) => projects.includes(orphan.project));
        const listing = { ...preview.data, orphans: confirmedOrphans };
        if ((await deps.showMessageBox(cleanDialog(listing, wantVolumes, t))).response !== 0) return cancelled('docker clean');
        const volumes = confirmedOrphans.flatMap((orphan) => orphan.volumes);
        let removeVolumes = false;
        if (wantVolumes && volumes.length > 0) {
          // Dismissing this one still removes the stacks the first dialog confirmed, and keeps their volumes.
          removeVolumes = (await deps.showMessageBox(volumesDialog(volumes, t))).response === 0;
        }
        const applied = await dockerCleanApply(found.ctx, found.root, projects, removeVolumes);
        return applied.ok ? done(applied, applied.data) : applied;
      });
    },

    async up(projectId, stackProject, operationId, sink) {
      const found = await target(projectId, 'docker up');
      if ('ok' in found) return found;
      const t = await mainTranslator();
      const onLine = outputFor('docker up', found.id, operationId, sink, t);
      if (typeof onLine !== 'function') return onLine;
      if (stackProject !== null && knownStack(lastStatus.get(found.id), stackProject) === null) {
        return refusal('docker up', t('dialog.docker.unknownStack'), 'refused', 'unknown_project');
      }
      const named = stackProject as string | null;
      const known = named === null ? null : knownStack(lastStatus.get(found.id), named);
      if (known?.shared_name === true) {
        return refusal('docker up', t('dialog.docker.sharedNameStart'), 'conflict', 'shared_project_name');
      }
      return exclusive(found.id, 'docker up', async () => {
        const preview = await dockerUpPreview(found.ctx, found.root, named);
        if (!preview.ok) return preview;
        const problem = startStopProblem('docker up', preview.data.engine, t);
        if (problem !== null) return problem;
        // Everything after this point names the project the preview resolved, never the renderer's value.
        const previewed = preview.data.project;
        if (previewed === null || !DOCKER_PROJECT_NAME.test(previewed)) {
          return refusal('docker up', t('dialog.docker.noStackToStart'), 'refused', 'no_compose');
        }
        if (named !== null && previewed !== named) {
          return refusal('docker up', t('dialog.docker.differentStack'), 'refused', 'unknown_project');
        }
        const digest = preview.data.config_digest;
        if (digest === null) {
          return refusal('docker up', t('dialog.docker.noDigest'), 'refused', 'expect_required');
        }
        if ((await deps.showMessageBox(upDialog(preview.data, previewed, t))).response !== 0) return cancelled('docker up');
        const started = await dockerUpApplyStream(found.ctx, found.root, previewed, digest, onLine);
        return started.ok ? done(started, started.data) : started;
      });
    },

    async down(projectId, stackProject, operationId, sink) {
      const found = await target(projectId, 'docker down');
      if ('ok' in found) return found;
      const t = await mainTranslator();
      const onLine = outputFor('docker down', found.id, operationId, sink, t);
      if (typeof onLine !== 'function') return onLine;
      if (knownStack(lastStatus.get(found.id), stackProject) === null) {
        return refusal('docker down', t('dialog.docker.unknownStack'), 'refused', 'unknown_project');
      }
      const name = stackProject as string;
      return exclusive(found.id, 'docker down', async () => {
        const status = await dockerStatus(found.ctx, found.root);
        if (!status.ok) return status;
        lastStatus.set(found.id, status.data);
        const problem = startStopProblem('docker down', status.data.engine, t);
        if (problem !== null) return problem;
        const stack = knownStack(status.data, name);
        if (stack === null) return refusal('docker down', t('dialog.docker.stackGone'), 'refused', 'unknown_project');
        if (stack.shared_name) {
          return refusal('docker down', t('dialog.docker.sharedNameDown'), 'conflict', 'shared_project_name');
        }
        if ((await deps.showMessageBox(downDialog(stack, t))).response !== 0) return cancelled('docker down');
        const stopped = await dockerDownStream(found.ctx, found.root, stack.project, onLine);
        return stopped.ok ? done(stopped, stopped.data) : stopped;
      });
    },

    async map(projectId, request) {
      if (!deps.appWindowFocused()) {
        deps.log?.('docker map refused: app window not focused');
        return refusal('docker map', (await mainTranslator())('dialog.docker.mapNotSaved'));
      }
      const found = await target(projectId, 'docker map');
      if ('ok' in found) return found;
      if (request === null || typeof request !== 'object' || Array.isArray(request)) {
        return refusal('docker map', (await mainTranslator())('dialog.argumentRefused', { command: 'devteam docker map' }));
      }
      const raw = request as { files?: unknown; clear?: unknown };
      if (raw.clear === true && raw.files === undefined) {
        return exclusive(found.id, 'docker map', () => dockerMap(found.ctx, found.root, { clear: true }));
      }
      const files = raw.files;
      if (raw.clear !== undefined || !Array.isArray(files) || files.length === 0 || files.length > 50) {
        return refusal('docker map', (await mainTranslator())('dialog.docker.mapChoose'));
      }
      // The CLI is the validator; an absolute path or `..` is refused here so it never reaches it.
      const relative = files.map(mappablePath);
      if (!relative.every((file): file is string => file !== null) || new Set(relative).size !== relative.length) {
        return refusal('docker map', (await mainTranslator())('dialog.docker.mapRelative'));
      }
      return exclusive(found.id, 'docker map', () => dockerMap(found.ctx, found.root, { files: relative }));
    },

    async openPort(projectId, service, hostPort) {
      const found = await target(projectId, 'docker status');
      if ('ok' in found) return { ok: false, message: found.message };
      const name = dockerServiceName(service);
      const url = name === null ? null : openablePortUrl(lastStatus.get(found.id), name, hostPort);
      if (url === null) return { ok: false, message: (await mainTranslator())('dialog.docker.portNotWeb') };
      try {
        await deps.openExternal(url);
        return { ok: true };
      } catch {
        return { ok: false, message: (await mainTranslator())('dialog.browserFailed') };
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
  /** Test seams; the defaults are the real Electron window check and stderr. */
  readonly appWindowFocused?: DockerIpcDeps['appWindowFocused'];
  readonly log?: DockerIpcDeps['log'];
}

/** Output goes only to the webContents that invoked the Up or Down, and only while it is alive. */
export function sinkFor(event: unknown): OutputSink {
  const sender = (event as { sender?: WebContents } | null)?.sender;
  return (message) => {
    if (sender !== undefined && !sender.isDestroyed()) sender.send(CHANNELS.dockerOutput, message);
  };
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
    appWindowFocused:
      deps.appWindowFocused ??
      (() => {
        const focused = BrowserWindow.getFocusedWindow();
        return focused !== null && !focused.isDestroyed() && BrowserWindow.getAllWindows().includes(focused);
      }),
    log: deps.log ?? ((message) => process.stderr.write(`dev-team-agents: ${message}\n`)),
  });
  deps.handle(CHANNELS.dockerStatus, (_event, projectId, refreshProject) => handlers.status(projectId, refreshProject));
  deps.handle(CHANNELS.dockerUsage, (_event, projectId) => handlers.usage(projectId));
  deps.handle(CHANNELS.dockerLogs, (_event, projectId, service, tail, errorsOnly) => handlers.logs(projectId, service, tail, errorsOnly));
  deps.handle(CHANNELS.dockerStop, (_event, projectId) => handlers.stop(projectId));
  deps.handle(CHANNELS.dockerCleanOrphans, (_event, projectId, wantVolumes) => handlers.cleanOrphans(projectId, wantVolumes));
  deps.handle(CHANNELS.dockerUp, (event, projectId, stackProject, operationId) =>
    handlers.up(projectId, stackProject, operationId, sinkFor(event)),
  );
  deps.handle(CHANNELS.dockerDown, (event, projectId, stackProject, operationId) =>
    handlers.down(projectId, stackProject, operationId, sinkFor(event)),
  );
  deps.handle(CHANNELS.dockerOpenPort, (_event, projectId, service, hostPort) => handlers.openPort(projectId, service, hostPort));
  deps.handle(CHANNELS.dockerMap, (_event, projectId, request) => handlers.map(projectId, request));
  return handlers;
}
