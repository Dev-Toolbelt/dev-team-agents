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
import { createTranslator, type MessageKey, type Translate } from '../../shared/i18n/index.js';

/** The default of every helper that words something: English. Production callers pass the translator from `useT()`. */
const ENGLISH: Translate = createTranslator('en');

/** `1 service` or `3 services`: a count and its noun live in one pair of keys. */
function counted(t: Translate, one: MessageKey, many: MessageKey, count: number): string {
  return t(count === 1 ? one : many, { count });
}

/** Pure presentation rules of the Docker tab (ADR-0081), kept apart from the components so they can be tested alone. */

const UNITS = ['B', 'KB', 'MB', 'GB', 'TB'] as const;

export const NOT_MEASURED = ENGLISH('git.docker.notMeasured');

/** Base 1024, one decimal above 1 KB (`1.4 GB`), `0 B` for zero, `Not measured` for an absent value (S73): never `0 B`, never a dash. */
export function formatBytes(bytes: number | null | undefined, t: Translate = ENGLISH): string {
  if (bytes === null || bytes === undefined || !Number.isFinite(bytes) || bytes < 0) return t('git.docker.notMeasured');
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
export function engineLine(engine: DockerEngine, t: Translate = ENGLISH): string {
  const parts = [productLabel(engine.product)];
  if (engine.context !== null) parts.push(t('git.docker.engineContext', { context: engine.context }));
  if (engine.server_version !== null) parts.push(`Docker ${engine.server_version}`);
  if (engine.compose_version !== null) parts.push(`Compose ${engine.compose_version}`);
  return parts.join(' · ');
}

/** The title and body of an engine that is not available; no reason (or one the app has no words for) gets the generic pair. */
export function engineAlert(reason: DockerEngineReason | null, t: Translate = ENGLISH): { readonly title: string; readonly body: string } {
  if (reason === null) return { title: t('git.docker.engine.fallbackTitle'), body: t('git.docker.engine.fallbackBody') };
  return { title: t(`git.docker.engine.${reason}.title` as MessageKey), body: t(`git.docker.engine.${reason}.body` as MessageKey) };
}

/** The reasons Up, Down, Stop and Clean give for being off, in the words of `t`. */
export function copyFor(t: Translate) {
  return {
    disabledRemote: t('git.docker.disabledRemote'),
    disabledNoCompose: t('git.docker.disabledNoCompose'),
    disabledNothing: t('git.docker.disabledNothing'),
    disabledShared: t('git.docker.disabledShared'),
    disabledCleanShared: t('git.docker.disabledCleanShared'),
    disabledNoComposeFile: t('git.docker.disabledNoComposeFile'),
    disabledCardShared: t('git.docker.disabledCardShared'),
    upAllRunning: t('git.docker.upAllRunning'),
    usageFastNote: t('git.docker.usageFastNote'),
  } as const;
}

/** The same reasons in English, for a caller with no translator (a model test). */
export const COPY = copyFor(ENGLISH);

function unavailableReason(engine: DockerEngine, t: Translate): string {
  return engineAlert(engine.reason, t).title + '.';
}

/** The checkout's own stacks first, then worktree stacks sorted by worktree path. */
export function orderStacks(stacks: readonly DockerStack[]): readonly DockerStack[] {
  const own = stacks.filter((stack) => stack.worktree === null);
  const others = stacks.filter((stack) => stack.worktree !== null).sort((a, b) => (a.worktree ?? '').localeCompare(b.worktree ?? ''));
  return [...own, ...others];
}

/** Why Stop is disabled, in the order of the design's table; `null` when it may be used. */
export function stopDisabledReason(status: DockerStatus, t: Translate = ENGLISH): string | null {
  const COPY = copyFor(t);
  if (!status.engine.available) return unavailableReason(status.engine, t);
  if (status.engine.remote) return COPY.disabledRemote;
  if (status.engine.compose_version === null) return COPY.disabledNoCompose;
  const own = status.stacks.filter((stack) => stack.worktree === null);
  if (own.length === 0) return COPY.disabledNothing;
  if (own.some((stack) => stack.shared_name)) return COPY.disabledShared;
  return null;
}

export function cleanDisabledReason(status: DockerStatus, t: Translate = ENGLISH): string | null {
  const COPY = copyFor(t);
  if (!status.engine.available) return unavailableReason(status.engine, t);
  if (status.engine.remote) return COPY.disabledRemote;
  if (status.orphans.length > 0 && status.orphans.every((stack) => stack.shared_name)) return COPY.disabledCleanShared;
  return null;
}

/**
 * Why Up is disabled for one card (`stack`) or for the checkout's no-stack state (`null`), in the order of the
 * design's table (S78); `null` when it may be used. A running action is not a reason: the buttons show it themselves.
 */
export function upDisabledReason(status: DockerStatus, stack: DockerStack | null, t: Translate = ENGLISH): string | null {
  const COPY = copyFor(t);
  if (!status.engine.available) return unavailableReason(status.engine, t);
  if (status.engine.remote) return COPY.disabledRemote;
  if (status.engine.compose_version === null) return COPY.disabledNoCompose;
  if (stack === null) return null;
  if (stack.shared_name) return COPY.disabledCardShared;
  if (stack.config_files.length === 0) return COPY.disabledNoComposeFile;
  if (stack.services.length > 0 && stack.services.every((service) => service.state === 'running')) return COPY.upAllRunning;
  return null;
}

/** Why Down is disabled for one card; `null` when it may be used. Down stays enabled when every service runs. */
export function downDisabledReason(status: DockerStatus, stack: DockerStack, t: Translate = ENGLISH): string | null {
  const COPY = copyFor(t);
  if (!status.engine.available) return unavailableReason(status.engine, t);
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

/** Why the CLI left a stack alone, in words; an unknown reason is shown as the CLI wrote it. */
export function skippedReason(reason: string, t: Translate = ENGLISH): string {
  return reason === 'files_changed' ? t('git.docker.filesChanged') : reason;
}

/** What the page tells the user once a Stop settles. A dismissed dialog says nothing. */
export function stopFeedback(result: OperationResult<DockerActionAnswer<DockerStopBody>>, t: Translate = ENGLISH): Feedback {
  if (!result.ok) return { kind: 'failure', result };
  if (result.data.outcome === 'cancelled') return { kind: 'none' };
  const body = result.data.body;
  if (body.failed.length > 0) {
    return {
      kind: 'partial',
      title: counted(t, 'git.docker.stopFailedOne', 'git.docker.stopFailedMany', body.failed.length),
      notice: body.failed.map((entry) => `${entry.project || entry.name}: ${entry.reason}`).join('\n'),
    };
  }
  const skipped = body.skipped ?? [];
  if (skipped.length > 0) {
    return {
      kind: 'partial',
      title: counted(t, 'git.docker.stopSkippedOne', 'git.docker.stopSkippedMany', skipped.length),
      notice: skipped.map((entry) => `${entry.project}: ${skippedReason(entry.reason, t)}`).join('\n'),
    };
  }
  if (body.nothing_running) return { kind: 'info', message: t('git.docker.nothingRunning') };
  return { kind: 'success', message: counted(t, 'git.docker.stoppedOne', 'git.docker.stoppedMany', body.stopped.length) };
}

export function cleanFeedback(result: OperationResult<DockerActionAnswer<DockerCleanBody>>, t: Translate = ENGLISH): Feedback {
  if (!result.ok) return { kind: 'failure', result };
  if (result.data.outcome === 'cancelled') return { kind: 'none' };
  const body = result.data.body;
  if (body.failed.length > 0) {
    return {
      kind: 'partial',
      title: counted(t, 'git.docker.cleanFailedOne', 'git.docker.cleanFailedMany', body.failed.length),
      notice: body.failed.map((entry) => `${entry.project || entry.name}: ${entry.reason}`).join('\n'),
    };
  }
  if (!body.applied) return { kind: 'info', message: t('git.docker.cleanNone') };
  const volumes = body.removed.reduce((sum, entry) => sum + entry.volumes.length, 0);
  const sentence =
    counted(t, 'git.docker.cleanRemovedOne', 'git.docker.cleanRemovedMany', body.removed.length) +
    (body.volumes ? ` ${t('git.docker.cleanVolumes', { count: volumes })}` : '') +
    (body.skipped.length > 0 ? ` ${counted(t, 'git.docker.cleanSkippedOne', 'git.docker.cleanSkippedMany', body.skipped.length)}` : '');
  if (body.skipped.length > 0) {
    return { kind: 'partial', title: sentence, notice: body.skipped.map((entry) => `${entry.project}: ${skippedReason(entry.reason, t)}`).join('\n') };
  }
  return { kind: 'success', message: sentence };
}

function failedLines(failed: readonly { readonly project: string; readonly name: string; readonly reason: string }[]): string {
  return failed.map((entry) => `${entry.project || entry.name}: ${entry.reason}`).join('\n');
}

/** The words for the refusals `docker up` can answer with; any other failure keeps the CLI's own message. */
export function upRefusalMessage(reason: string | undefined, details: Readonly<Record<string, unknown>> | undefined, fallback: string, t: Translate = ENGLISH): string {
  switch (reason) {
    case 'shared_project_name': {
      const cause = details?.['cause'];
      if (cause === 'checkout') return t('git.docker.refusal.sharedCheckout');
      if (cause === 'containers') return t('git.docker.refusal.sharedContainers');
      return fallback;
    }
    case 'worktree_not_started':
      return t('git.docker.refusal.worktreeNotStarted');
    case 'remote_include':
      return t('git.docker.refusal.remoteInclude');
    case 'config_changed':
      return t('git.docker.refusal.configChanged');
    case 'expect_required':
      return t('git.docker.refusal.expectRequired');
    default:
      return fallback;
  }
}

/** What the page tells the user once an Up settles; `name` is the card's stack, `null` for the no-stack Up. */
export function upFeedback(result: OperationResult<DockerActionAnswer<DockerUpBody>>, name: string | null, t: Translate = ENGLISH): Feedback {
  if (!result.ok) return { kind: 'failure', result: { ...result, message: upRefusalMessage(result.reason, result.details, result.message, t) } };
  if (result.data.outcome === 'cancelled') return { kind: 'none' };
  const body = result.data.body;
  const project = body.project ?? name ?? t('git.docker.theStack');
  if (body.failed.length > 0) return { kind: 'partial', title: t('git.docker.upFailed', { project }), notice: failedLines(body.failed) };
  return { kind: 'success', message: t('git.docker.upStarted', { project, services: counted(t, 'git.docker.serviceOne', 'git.docker.serviceMany', body.started.length) }) };
}

/** The words for the refusal `docker down` can answer with; any other failure keeps the CLI's own message. */
export function downRefusalMessage(reason: string | undefined, fallback: string, t: Translate = ENGLISH): string {
  return reason === 'files_changed' ? t('git.docker.downRefusal') : fallback;
}

export function downFeedback(result: OperationResult<DockerActionAnswer<DockerDownBody>>, name: string, t: Translate = ENGLISH): Feedback {
  if (!result.ok) return { kind: 'failure', result: { ...result, message: downRefusalMessage(result.reason, result.message, t) } };
  if (result.data.outcome === 'cancelled') return { kind: 'none' };
  const body = result.data.body;
  const project = body.project || name;
  if (body.failed.length > 0) return { kind: 'partial', title: t('git.docker.downFailed', { project }), notice: failedLines(body.failed) };
  return { kind: 'success', message: t('git.docker.downDone', { project }) };
}

/** The text a Logs failure shows, replacing the CLI's message for the two causes the page can explain. */
export function logsFailureMessage(reason: string | undefined, fallback: string, t: Translate = ENGLISH): string {
  if (reason === 'no_stack') return t('git.docker.logsNoStack');
  if (reason === 'unknown_service') return t('git.docker.logsUnknownService');
  return fallback;
}

/** Why `raw` cannot be a mapped compose file, or `null`. The CLI is the real validator; this keeps an obvious mistake from a round trip. */
export function composePathProblem(raw: string, t: Translate = ENGLISH): string | null {
  const path = raw.trim();
  if (path === '') return t('git.docker.path.empty');
  if (path.startsWith('/') || path.startsWith('\\') || /^[a-zA-Z]:/.test(path)) return t('git.docker.path.absolute');
  if (path.includes('\\')) return t('git.docker.path.backslash');
  if (path.split('/').some((part) => part === '..' || part === '')) return t('git.docker.path.parts');
  if (path.startsWith('-')) return t('git.docker.path.dash');
  if (!/\.ya?ml$/i.test(path)) return t('git.docker.path.extension');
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

export function composeSourceLabel(source: 'root' | 'mapped', t: Translate = ENGLISH): string {
  return t(source === 'root' ? 'git.docker.source.root' : 'git.docker.source.mapped');
}

export const MAP_STACK_RUNNING = ENGLISH('git.docker.mapStackRunning');
