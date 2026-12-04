import type {
  DockerActionAnswer,
  DockerCleanBody,
  DockerDownBody,
  DockerEngine,
  DockerEngineReason,
  DockerStack,
  DockerStatus,
  DockerStopBody,
  DockerUpBody,
  OperationResult,
} from '../../shared/api.js';
import { formatNumber, regionalLocale } from '../i18n/format.js';

/** Pure presentation rules of the Docker tab (ADR-0081), kept apart from the components so they can be tested alone. */

const UNITS = ['B', 'KB', 'MB', 'GB', 'TB'] as const;

export const NOT_MEASURED = 'Not measured';

/** Base 1024, one decimal above 1 KB (`1.4 GB`), `0 B` for zero, `Not measured` for an absent value (S73): never `0 B`, never a dash. */
export function formatBytes(bytes: number | null | undefined): string {
  if (bytes === null || bytes === undefined || !Number.isFinite(bytes) || bytes < 0) return NOT_MEASURED;
  if (bytes === 0) return '0 B';
  let value = bytes;
  let unit = 0;
  while (value >= 1024 && unit < UNITS.length - 1) {
    value /= 1024;
    unit += 1;
  }
  return unit === 0 ? `${Math.round(value)} B` : `${formatNumber(value, regionalLocale(), { minimumFractionDigits: 1, maximumFractionDigits: 1, useGrouping: false })} ${UNITS[unit]}`;
}

/** Two units at most: `45s`, `12m`, `3h 20m`, `2d 4h`; `—` when the service is not running. */
export function formatUptime(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined || !Number.isFinite(seconds) || seconds < 0) return '—';
  const total = Math.floor(seconds);
  const days = Math.floor(total / 86_400);
  const hours = Math.floor((total % 86_400) / 3_600);
  const minutes = Math.floor((total % 3_600) / 60);
  if (days > 0) return `${days}d ${hours}h`;
  if (hours > 0) return `${hours}h ${minutes}m`;
  if (minutes > 0) return `${minutes}m`;
  return `${total % 60}s`;
}

const PRODUCTS: Readonly<Record<string, string>> = {
  'docker-desktop': 'Docker Desktop',
  orbstack: 'OrbStack',
  colima: 'Colima',
  'rancher-desktop': 'Rancher Desktop',
  native: 'Docker Engine',
  unknown: 'Docker',
};

export function productLabel(product: string | null): string {
  return (product !== null ? PRODUCTS[product] : undefined) ?? 'Docker';
}

/** The pieces of the engine line; a `null` field is left out with its separator. */
export function engineLine(engine: DockerEngine): string {
  const parts = [productLabel(engine.product)];
  if (engine.context !== null) parts.push(`context "${engine.context}"`);
  if (engine.server_version !== null) parts.push(`Docker ${engine.server_version}`);
  if (engine.compose_version !== null) parts.push(`Compose ${engine.compose_version}`);
  return parts.join(' · ');
}

export const ENGINE_ALERTS: Readonly<Record<DockerEngineReason, { readonly title: string; readonly body: string }>> = {
  not_installed: {
    title: 'Docker is not installed',
    body: 'devteam could not find the docker command. Install Docker Desktop, OrbStack or Colima, then press Refresh.',
  },
  daemon_down: {
    title: 'Docker is not running',
    body: 'Docker is installed but its engine did not answer. Start Docker, then press Refresh.',
  },
  permission_denied: {
    title: 'Docker refused access',
    body: "This user is not allowed to talk to the Docker engine. Add your user to the docker group (Linux) or check Docker Desktop's access settings, then press Refresh.",
  },
  timeout: {
    title: 'Docker did not answer in time',
    body: 'The engine took too long to respond. Check that it is healthy, then press Refresh.',
  },
};

export const COPY = {
  disabledRemote: 'Disabled: this project uses a remote Docker context.',
  disabledNoCompose: 'Disabled: Docker Compose v2 was not found.',
  disabledNothing: 'Nothing to stop: no stack of this checkout exists.',
  disabledShared: 'Disabled: another checkout uses this compose project name, so devteam refuses to stop it.',
  disabledCleanShared: 'Every orphan shares its project name with another checkout, so devteam will not clean it.',
  disabledNoComposeFile: "Disabled: no compose file was found in this stack's folder.",
  disabledCardShared: 'Disabled: another checkout uses this compose project name.',
  upAllRunning: 'All services are running.',
  usageFastNote:
    'Volume sizes and reclaimable space are not measured here. Ask your agent to run devteam docker usage --full.',
} as const;

function unavailableReason(engine: DockerEngine): string {
  return (engine.reason !== null ? ENGINE_ALERTS[engine.reason].title : 'Docker is not available') + '.';
}

/** The checkout's own stacks first, then worktree stacks sorted by worktree path. */
export function orderStacks(stacks: readonly DockerStack[]): readonly DockerStack[] {
  const own = stacks.filter((stack) => stack.worktree === null);
  const others = stacks.filter((stack) => stack.worktree !== null).sort((a, b) => (a.worktree ?? '').localeCompare(b.worktree ?? ''));
  return [...own, ...others];
}

/** Why Stop is disabled, in the order of the design's table; `null` when it may be used. */
export function stopDisabledReason(status: DockerStatus): string | null {
  if (!status.engine.available) return unavailableReason(status.engine);
  if (status.engine.remote) return COPY.disabledRemote;
  if (status.engine.compose_version === null) return COPY.disabledNoCompose;
  const own = status.stacks.filter((stack) => stack.worktree === null);
  if (own.length === 0) return COPY.disabledNothing;
  if (own.some((stack) => stack.shared_name)) return COPY.disabledShared;
  return null;
}

export function cleanDisabledReason(status: DockerStatus): string | null {
  if (!status.engine.available) return unavailableReason(status.engine);
  if (status.engine.remote) return COPY.disabledRemote;
  if (status.orphans.length > 0 && status.orphans.every((stack) => stack.shared_name)) return COPY.disabledCleanShared;
  return null;
}

/**
 * Why Up is disabled for one card (`stack`) or for the checkout's no-stack state (`null`), in the order of the
 * design's table (S78); `null` when it may be used. A running action is not a reason: the buttons show it themselves.
 */
export function upDisabledReason(status: DockerStatus, stack: DockerStack | null): string | null {
  if (!status.engine.available) return unavailableReason(status.engine);
  if (status.engine.remote) return COPY.disabledRemote;
  if (status.engine.compose_version === null) return COPY.disabledNoCompose;
  if (stack === null) return null;
  if (stack.shared_name) return COPY.disabledCardShared;
  if (stack.config_files.length === 0) return COPY.disabledNoComposeFile;
  if (stack.services.length > 0 && stack.services.every((service) => service.state === 'running')) return COPY.upAllRunning;
  return null;
}

/** Why Down is disabled for one card; `null` when it may be used. Down stays enabled when every service runs. */
export function downDisabledReason(status: DockerStatus, stack: DockerStack): string | null {
  if (!status.engine.available) return unavailableReason(status.engine);
  if (status.engine.remote) return COPY.disabledRemote;
  if (status.engine.compose_version === null) return COPY.disabledNoCompose;
  if (stack.shared_name) return COPY.disabledCardShared;
  if (stack.config_files.length === 0) return COPY.disabledNoComposeFile;
  return null;
}

/** The services Logs can target: this checkout's own. */
export function logServices(status: DockerStatus): readonly string[] {
  return status.stacks.filter((stack) => stack.worktree === null).flatMap((stack) => stack.services.map((service) => service.service));
}

export type Feedback =
  | { readonly kind: 'none' }
  | { readonly kind: 'info'; readonly message: string }
  | { readonly kind: 'success'; readonly message: string }
  | { readonly kind: 'partial'; readonly title: string; readonly notice: string }
  | { readonly kind: 'failure'; readonly result: Extract<OperationResult<unknown>, { ok: false }> };

const stacksWord = (count: number, noun: string): string => `${count} ${noun}${count === 1 ? '' : 's'}`;

const FILES_CHANGED = 'the compose files changed since this stack started; restore them or stop it from its own folder';

/** Why the CLI left a stack alone, in words; an unknown reason is shown as the CLI wrote it. */
export function skippedReason(reason: string): string {
  return reason === 'files_changed' ? FILES_CHANGED : reason;
}

/** What the page tells the user once a Stop settles. A dismissed dialog says nothing. */
export function stopFeedback(result: OperationResult<DockerActionAnswer<DockerStopBody>>): Feedback {
  if (!result.ok) return { kind: 'failure', result };
  if (result.data.outcome === 'cancelled') return { kind: 'none' };
  const body = result.data.body;
  if (body.failed.length > 0) {
    return {
      kind: 'partial',
      title: `${stacksWord(body.failed.length, 'stack')} could not be stopped`,
      notice: body.failed.map((entry) => `${entry.project || entry.name}: ${entry.reason}`).join('\n'),
    };
  }
  const skipped = body.skipped ?? [];
  if (skipped.length > 0) {
    return {
      kind: 'partial',
      title: `${stacksWord(skipped.length, 'stack')} not stopped`,
      notice: skipped.map((entry) => `${entry.project}: ${skippedReason(entry.reason)}`).join('\n'),
    };
  }
  if (body.nothing_running) return { kind: 'info', message: 'Nothing was running.' };
  return { kind: 'success', message: `Stopped ${stacksWord(body.stopped.length, 'stack')}. Volumes were kept.` };
}

export function cleanFeedback(result: OperationResult<DockerActionAnswer<DockerCleanBody>>): Feedback {
  if (!result.ok) return { kind: 'failure', result };
  if (result.data.outcome === 'cancelled') return { kind: 'none' };
  const body = result.data.body;
  if (body.failed.length > 0) {
    return {
      kind: 'partial',
      title: `${stacksWord(body.failed.length, 'orphan stack')} could not be removed`,
      notice: body.failed.map((entry) => `${entry.project || entry.name}: ${entry.reason}`).join('\n'),
    };
  }
  if (!body.applied) return { kind: 'info', message: 'No orphan stacks to remove.' };
  const volumes = body.removed.reduce((sum, entry) => sum + entry.volumes.length, 0);
  const sentence =
    `Removed ${stacksWord(body.removed.length, 'orphan stack')}.` +
    (body.volumes ? ` Volumes removed: ${volumes}.` : '') +
    (body.skipped.length > 0 ? ` ${body.skipped.length} skipped.` : '');
  if (body.skipped.length > 0) {
    return { kind: 'partial', title: sentence, notice: body.skipped.map((entry) => `${entry.project}: ${skippedReason(entry.reason)}`).join('\n') };
  }
  return { kind: 'success', message: sentence };
}

function failedLines(failed: readonly { readonly project: string; readonly name: string; readonly reason: string }[]): string {
  return failed.map((entry) => `${entry.project || entry.name}: ${entry.reason}`).join('\n');
}

/** The words for the refusals `docker up` can answer with; any other failure keeps the CLI's own message. */
export function upRefusalMessage(reason: string | undefined, details: Readonly<Record<string, unknown>> | undefined, fallback: string): string {
  switch (reason) {
    case 'shared_project_name': {
      const cause = details?.['cause'];
      if (cause === 'checkout') return 'Another checkout resolves to the same compose project name, so devteam will not start it.';
      if (cause === 'containers') return 'Another checkout has containers under this compose project name, so devteam will not start it.';
      return fallback;
    }
    case 'worktree_not_started':
      return 'This worktree has no stack yet, and devteam does not start one from here. Start it in its isolated environment.';
    case 'remote_include':
      return 'The compose files include a remote file (git, oci or http), so devteam will not start the stack.';
    case 'config_changed':
      return 'The configuration changed after the preview, so nothing was started. Try again.';
    case 'expect_required':
      return 'devteam needs the previewed configuration to start a stack. Update devteam, then try again.';
    default:
      return fallback;
  }
}

/** What the page tells the user once an Up settles; `name` is the card's stack, `null` for the no-stack Up. */
export function upFeedback(result: OperationResult<DockerActionAnswer<DockerUpBody>>, name: string | null): Feedback {
  if (!result.ok) return { kind: 'failure', result: { ...result, message: upRefusalMessage(result.reason, result.details, result.message) } };
  if (result.data.outcome === 'cancelled') return { kind: 'none' };
  const body = result.data.body;
  const project = body.project ?? name ?? 'the stack';
  if (body.failed.length > 0) return { kind: 'partial', title: `${project} did not start`, notice: failedLines(body.failed) };
  return { kind: 'success', message: `Started ${project}: ${stacksWord(body.started.length, 'service')} running.` };
}

/** The words for the refusal `docker down` can answer with; any other failure keeps the CLI's own message. */
export function downRefusalMessage(reason: string | undefined, fallback: string): string {
  return reason === 'files_changed'
    ? 'The compose files changed since this stack started, so devteam will not bring it down from them. Restore the files (or undo the mapping in project.json), then try again.'
    : fallback;
}

export function downFeedback(result: OperationResult<DockerActionAnswer<DockerDownBody>>, name: string): Feedback {
  if (!result.ok) return { kind: 'failure', result: { ...result, message: downRefusalMessage(result.reason, result.message) } };
  if (result.data.outcome === 'cancelled') return { kind: 'none' };
  const body = result.data.body;
  const project = body.project || name;
  if (body.failed.length > 0) return { kind: 'partial', title: `${project} could not be brought down`, notice: failedLines(body.failed) };
  return { kind: 'success', message: `Brought ${project} down. Volumes were kept.` };
}

/** The text a Logs failure shows, replacing the CLI's message for the two causes the page can explain. */
export function logsFailureMessage(reason: string | undefined, fallback: string): string {
  if (reason === 'no_stack') return 'This service no longer has a running stack. Refresh the tab.';
  if (reason === 'unknown_service') return 'This service is no longer in the stack. Refresh the tab.';
  return fallback;
}

/** Why `raw` cannot be a mapped compose file, or `null`. The CLI is the real validator; this keeps an obvious mistake from a round trip. */
export function composePathProblem(raw: string): string | null {
  const path = raw.trim();
  if (path === '') return 'Enter a path.';
  if (path.startsWith('/') || path.startsWith('\\') || /^[a-zA-Z]:/.test(path)) return 'Use a path relative to the project folder.';
  if (path.includes('\\')) return 'Use / between folders.';
  if (path.split('/').some((part) => part === '..' || part === '')) return 'A path cannot contain .. or empty folders.';
  if (path.startsWith('-')) return 'A path cannot start with a dash.';
  if (!/\.ya?ml$/i.test(path)) return 'A compose file ends in .yml or .yaml.';
  return null;
}

/** The one-line result a finished run shows under its output. */
export interface RunSummary {
  readonly tone: 'success' | 'failure' | 'info';
  readonly text: string;
}

/** The words of a settled Up or Down for the log panel, from the same `Feedback` the toast uses; `null` for a dismissed dialog. */
export function feedbackSummary(feedback: Feedback): RunSummary | null {
  switch (feedback.kind) {
    case 'none':
      return null;
    case 'info':
      return { tone: 'info', text: feedback.message };
    case 'success':
      return { tone: 'success', text: feedback.message };
    case 'partial':
      return { tone: 'failure', text: `${feedback.title}. ${feedback.notice}`.replace(/\n/g, ' ') };
    case 'failure':
      return { tone: 'failure', text: feedback.result.message };
  }
}

/** The files a mapping dialog starts with checked: the mapped ones, or the root file when that is what is in use. */
export function filesChecked(compose: { readonly files_source: string | null; readonly mapped_files: readonly string[]; readonly root_file: string | null }): readonly string[] {
  if (compose.files_source === 'root' && compose.root_file !== null) return [compose.root_file];
  return compose.mapped_files;
}

export const COMPOSE_SOURCE_LABELS = { root: 'Project root', mapped: 'Mapped in project.json' } as const;
export const MAP_STACK_RUNNING = "Take this checkout's stack down before changing its compose files";
