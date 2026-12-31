import { withMutationReservation } from './mutationGate.js';
/**
 * The IPC channels for project workflows (ADR-0073).
 *
 * Same door as `ipc.ts`: every channel goes through `trustedHandler`, every argument from the
 * renderer is re-checked here (a type is a compile-time claim, and this is a process boundary),
 * and **the renderer never names a path**. A folder is one `chooseWorkflowFolder` handed back, or,
 * for the calls on an existing run only (status, snapshot, resume, answer, stop and the artifact
 * actions), a resumable run's folder `workflowRuns` listed from the CLI's registry (ADR-0086 § 4):
 * starting a new run (detect, preflight, start) still needs the dialog, the one choice a renderer
 * cannot make by itself. A
 * client file is an id `chooseWorkflowInputs` handed back, resolved to its path here and checked
 * again (a regular file, the input's extension, the size caps) at the moment it is used; an
 * artifact is opened only at a path the CLI itself returned for that project's step, proven to be
 * inside the project folder.
 *
 * `createWorkflowHandlers` holds the logic and imports nothing from `electron`, so the tests drive
 * it against a real fake CLI; `registerWorkflowIpc` only binds it to the channels.
 */

import { randomUUID } from 'node:crypto';
import { lstat, realpath, stat, writeFile } from 'node:fs/promises';
import { homedir, release as osRelease, tmpdir, type as osType, userInfo } from 'node:os';
import { basename, dirname, extname, isAbsolute, relative, resolve, sep } from 'node:path';

import { ipcMain, type IpcMainInvokeEvent } from 'electron';

import { settle } from './accessDenied.js';
import { currentMainTranslator } from './mainTranslator.js';
import type { Translate } from '../shared/i18n/index.js';

import {
  startWorkflowClarify,
  startWorkflowRun,
  workflowArtifacts,
  workflowExport,
  workflowExportWritten,
  workflowList,
  workflowAnswer,
  workflowHistory,
  workflowOutputs,
  workflowPreflight,
  workflowStatus,
  workflowStatusDocument,
  workflowRuns,
  isWorkflowLabel,
  WORKFLOW_INPUT_KEY,
  WORKFLOW_RUN_ID,
  WORKFLOW_NAME,
  WORKFLOW_OPTION_KEY,
  WORKFLOW_OPTION_VALUE,
  WORKFLOW_REPOSITORY,
  WORKFLOW_STEP_ID,
  isPlainFileName,
  type ClarifyEvent,
  type WorkflowInvocation,
  type WorkflowStreamHandlers,
} from '../cli/workflowOperations.js';
import type { StreamHandle } from '../cli/stream.js';
import { detect } from '../cli/onboardingOperations.js';
import { listProjects, type CliContext } from '../cli/operations.js';
import {
  CHANNELS,
  WORKFLOW_HISTORY_LIMITS,
  WORKFLOW_INPUT_LIMITS,
  isBindMode,
  type DetectReport,
  type DirectoryChoice,
  type OperationResult,
  type ToolClarifyActivity,
  type ToolClarifyAnswers,
  type ToolClarifyOutcome,
  type RepairKind,
  type ToolPreflightRequest,
  type ToolDestination,
  type ToolRequest,
  type WorkflowActionAnswer,
  type WorkflowArtifactFile,
  type WorkflowArtifacts,
  type WorkflowBusy,
  type WorkflowCheck,
  type WorkflowDefinition,
  type WorkflowHistory,
  type WorkflowHistoryQuery,
  type WorkflowHistoryStatus,
  type WorkflowOutputFileAnswer,
  type WorkflowOutputs,
  type WorkflowQueueEntry,
  type WorkflowRunAgainAnswer,
  type WorkflowRunAgainFile,
  type WorkflowInputChoice,
  type WorkflowInputFile,
  type WorkflowInputPreview,
  type WorkflowKind,
  type WorkflowList,
  type WorkflowPreflight,
  type WorkflowPreflightRequest,
  type WorkflowRequest,
  type WorkflowSaveAnswer,
  type WorkflowSnapshot,
  type WorkflowStartAnswer,
  type WorkflowStatus,
  type WorkflowRunRows,
} from '../shared/api.js';
import { CLARIFY_CHECK_ID } from '../shared/clarify.js';
import { localizeToolCheck } from '../shared/toolChecks.js';
import { filePreviewKind, kindOfName, wantsThumbnail, type FilePreviewKind } from '../shared/fileKinds.js';
import { PROVIDERS, type Provider } from '../shared/providers.js';
import { parseClarifyAnswers, removeAnswersFile, writeAnswersFile } from './clarifyAnswers.js';
import { trustedHandler, type RendererTarget } from './security.js';
import { WorkflowQueue, type QueueAttempt } from './workflowQueue.js';
import { buildCheckLog, buildRunLog, journalLine, logFileName, newJournal, type CheckJournal, type LogEnvironment, type LogLaunch } from './runLog.js';
import { keepExit, type WorkflowSupervisor } from './workflowSupervisor.js';
import { WORKFLOW_THUMBNAIL_SIZE } from './workflowThumbnail.js';

/** Extensions an artifact may be opened or revealed with: documents, never something executable. */
export const WORKFLOW_ARTIFACT_EXTENSIONS: readonly string[] = ['.md', '.html'];
/** File ids main remembers at once; the oldest are forgotten past it. */
export const WORKFLOW_INPUT_REGISTRY_LIMIT = 200;
/** The longest `data:` URL a thumbnail may be returned as; anything larger is refused. */
export const WORKFLOW_PREVIEW_MAX_CHARS = 400_000;
/** Extensions a kit image may be rendered with. */
export const WORKFLOW_IMAGE_EXTENSIONS: readonly string[] = ['.png', '.jpg', '.jpeg', '.webp', '.svg', '.gif'];
/** Thumbnail jobs main runs at once; a kit has a dozen images and each decodes in memory. */
export const WORKFLOW_THUMBNAIL_CONCURRENCY = 4;
/** Thumbnail requests that may wait for a slot; a gallery asks for a dozen, so beyond this the request is refused. */
export const WORKFLOW_PREVIEW_MAX_QUEUED = 32;
/** How long one step's artifact listing is reused by previews, so a gallery runs the CLI once. */
export const WORKFLOW_LISTING_TTL_MS = 5_000;
/** Run folders main remembers at once; the oldest are forgotten past it. */
export const WORKFLOW_RUN_FOLDER_LIMIT = 200;
/** Pre-run checks that may run at once (ADR-0120); one per intake open is the normal case. */
export const CLARIFY_CHECK_LIMIT = 4;
/** Checks main keeps the log of; the oldest are forgotten past it. */
export const CLARIFY_LOG_LIMIT = 10;
/** Folders main remembers from the history and the library; the oldest are forgotten past it. */
export const WORKFLOW_KNOWN_FOLDER_LIMIT = 2_000;
/** Entries of a history filter list (workflows, projects, statuses) that are read. */
const HISTORY_LIST_MAX = 50;
const HISTORY_STATUS_VALUES: readonly WorkflowHistoryStatus[] = ['running', 'completed', 'failed', 'cancelled', 'interrupted', 'needs-input'];
const PNG_DATA_URL = /^data:image\/png;base64,[A-Za-z0-9+/]+={0,2}$/;

export interface OpenDialogOptions {
  readonly title?: string;
  readonly properties: readonly ('openFile' | 'openDirectory' | 'multiSelections' | 'createDirectory')[];
  readonly filters?: readonly {
    readonly name: string;
    readonly extensions: readonly string[];
  }[];
}

export interface SaveDialogOptions {
  readonly title?: string;
  /** The suggested file name, never a path. */
  readonly defaultName: string;
  readonly filters: readonly { readonly name: string; readonly extensions: readonly string[] }[];
}

export interface WorkflowIpcDeps {
  /** Who may call these channels; see `trustedHandler` in `security.ts`. */
  readonly trustedRenderer: Pick<RendererTarget, 'indexUrl' | 'devServerOrigin'>;
  readonly enterMutation?: (continuation?: boolean) => (() => void) | null;
  readonly context: () => Promise<CliContext | null>;
  /** `context()` for a command in `compat.MUTATING`, or `null` when it must not run ungated. */
  readonly gatedContext: (command: string) => Promise<CliContext | null>;
  readonly supervisor: WorkflowSupervisor;
  /** The whole run queue, after every change (ADR-0094): main sends it on its own channel. */
  readonly emitQueue?: (entries: readonly WorkflowQueueEntry[]) => void;
  /** How often a queued run blocked by a run this app does not supervise asks again; default 15 s. */
  readonly queueRecheckMs?: number;
  readonly showOpenDialog: (options: OpenDialogOptions) => Promise<{
    readonly canceled: boolean;
    readonly filePaths: readonly string[];
  }>;
  /** The versions a downloaded log names; absent, they read as unknown. */
  readonly logVersions?: () => Promise<{ readonly app: string; readonly cli: string | null; readonly core: string | null }>;
  /** The system save dialog; a path comes back only here, in main, and never goes to the renderer. */
  readonly showSaveDialog: (options: SaveDialogOptions) => Promise<{ readonly canceled: boolean; readonly filePath?: string }>;
  /** `shell.showItemInFolder`. */
  readonly showItemInFolder: (path: string) => void;
  /** A `data:image/png;base64,` thumbnail of a file, or `null`. May throw; the handler treats that as `null`. */
  readonly thumbnail: (path: string, size: number) => Promise<string | null>;
  /** Opens an HTML document in the app's own sandboxed preview window (`workflowPreview.ts`). Both paths are real paths. */
  readonly openPreview: (file: string, projectRoot: string) => void;
  /** Opens an image, an audio file or a PDF in the app's own preview window (`filePreview.ts`). `file` is a real path. */
  readonly openFilePreview: (file: string, kind: FilePreviewKind) => void;
  /** `shell.openPath`: the operating system's default program for the file. Resolves to an error text, empty on success. */
  readonly openInSystem: (path: string) => Promise<string>;
  /** The plain clipboard; an artifact is a document, not a secret. */
  readonly writeClipboard: (text: string) => Promise<void>;
  readonly log?: (message: string) => void;
  /** The clock the listing cache reads, in milliseconds. */
  readonly now?: () => number;
  /** Run folders remembered at once; default `WORKFLOW_RUN_FOLDER_LIMIT`. */
  readonly runFolderLimit?: number;
  /**
   * The app's own folder for the pre-run answers files (ADR-0120), owner-only. Without it no answers can be handed to the CLI:
   * a start or a check that carries answers is refused.
   */
  readonly answersDir?: string;
  /** The latest activity line of a running pre-run check, for the one renderer that asked (`owner` is its web contents id). */
  readonly emitClarify?: (activity: ToolClarifyActivity, owner: number | undefined) => void;
}

/** The translator of the language resolved now: every message below is built when it is refused, never at load. */
const tx: Translate = (key, vars) => currentMainTranslator()(key, vars);

function noCli(): Extract<OperationResult<never>, { ok: false }> {
  return {
    ok: false,
    kind: 'unavailable',
    message: tx('dialog.cliMissing'),
    hint: tx('dialog.cliMissingHint'),
    exitCode: null,
    command: 'devteam',
    durationMs: 0,
  };
}

/** What the screen says when an export fails: a deadline is said in words, not as an argv and milliseconds. */
function exportFailure(failure: Extract<OperationResult<never>, { ok: false }>): string {
  return failure.kind === 'timeout' ? tx('dialog.workflow.saveTimedOut') : failure.message;
}

function refusedResult(command: string, message: string): Extract<OperationResult<never>, { ok: false }> {
  return {
    ok: false,
    kind: 'refused',
    message,
    exitCode: null,
    command: `devteam ${command}`,
    durationMs: 0,
  };
}

const refusedAction = (message: string): WorkflowActionAnswer => ({
  ok: false,
  message,
});

function isRecord(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value);
}

/** The optional label of a request: absent, a valid (trimmed) label, or `false` when it is neither. */
function labelOf(raw: unknown): string | undefined | false {
  if (raw === undefined || raw === null) return undefined;
  if (typeof raw !== 'string') return false;
  const trimmed = raw.trim();
  return isWorkflowLabel(trimmed) ? trimmed : false;
}

/** The optional run id of a read of a past run: absent, a valid id, or `false` when it is neither. */
function runIdOf(raw: unknown): string | undefined | false {
  if (raw === undefined || raw === null) return undefined;
  return typeof raw === 'string' && WORKFLOW_RUN_ID.test(raw) ? raw : false;
}

/**
 * The renderer's request, rebuilt from `unknown`, or the reason it was refused.
 *
 * A start needs every field. A preflight (`partial`) may leave the tool out (`null`) and the
 * repository empty: the checks then say so, each beside the part of the screen it belongs to,
 * which is how a section validates itself before the whole form is filled in.
 */
export function parseWorkflowRequest(raw: unknown): WorkflowRequest | string;
export function parseWorkflowRequest(raw: unknown, partial: true): WorkflowPreflightRequest | string;
export function parseWorkflowRequest(raw: unknown, partial = false): WorkflowPreflightRequest | string {
  if (!isRecord(raw)) return tx('dialog.workflow.request.object');
  const { workflow, path, provider, repository, visibility, mode, inputs, options } = raw;
  const label = labelOf(raw['label']);
  if (label === false) return tx('dialog.workflow.request.label');
  if (typeof workflow !== 'string' || !WORKFLOW_NAME.test(workflow)) return tx('dialog.workflow.request.name');
  if (typeof path !== 'string') return tx('dialog.workflow.request.path');
  const noProvider = partial && provider === null;
  if (!noProvider && !PROVIDERS.includes(provider as Provider)) return tx('dialog.workflow.request.provider');
  const noRepository = partial && repository === '';
  if (!noRepository && (typeof repository !== 'string' || !WORKFLOW_REPOSITORY.test(repository) || /^\.{1,2}$/.test(repository.split('/')[1] ?? ''))) {
    return tx('dialog.workflow.request.repository');
  }
  if (visibility !== 'private' && visibility !== 'public') return tx('dialog.workflow.request.visibility');
  if (!isBindMode(mode)) return tx('dialog.workflow.request.bindMode');
  const chosen = parseInputsAndOptions(inputs, options);
  if (typeof chosen === 'string') return chosen;
  return {
    workflow,
    path,
    provider: noProvider ? null : (provider as Provider),
    repository: noRepository ? '' : String(repository),
    visibility,
    mode,
    inputs: chosen.inputs,
    options: chosen.options,
    ...(label !== undefined ? { label } : {}),
  };
}

/** The `inputs` and `options` of a request, rebuilt from `unknown`, or the reason they were refused. */
function parseInputsAndOptions(
  inputs: unknown,
  options: unknown,
): { readonly inputs: Record<string, string[]>; readonly options: Record<string, string> } | string {
  if (!isRecord(inputs)) return tx('dialog.workflow.request.inputs');
  const rebuilt: Record<string, string[]> = {};
  for (const [key, ids] of Object.entries(inputs)) {
    if (!WORKFLOW_INPUT_KEY.test(key)) return tx('dialog.workflow.request.inputKey');
    if (
      !Array.isArray(ids) ||
      ids.length > WORKFLOW_INPUT_LIMITS.maxFiles ||
      !ids.every((entry): entry is string => typeof entry === 'string')
    ) {
      return tx('dialog.workflow.request.fileIds', { key });
    }
    rebuilt[key] = [...new Set(ids)];
  }
  if (options !== undefined && !isRecord(options)) return tx('dialog.workflow.request.options');
  const chosen: Record<string, string> = {};
  for (const [key, value] of Object.entries(options ?? {})) {
    if (!WORKFLOW_OPTION_KEY.test(key)) return tx('dialog.workflow.request.optionKey');
    if (typeof value !== 'string' || !WORKFLOW_OPTION_VALUE.test(value)) return tx('dialog.workflow.request.optionValue', { key });
    chosen[key] = value;
  }
  return { inputs: rebuilt, options: chosen };
}

/**
 * A tool's request (ADR-0092), rebuilt from `unknown`. A repository, visibility or bind
 * mode is never read: a tool has none, and the CLI refuses them for one. As for a workflow request,
 * only a preflight (`partial`) may leave the provider out (`null`).
 */
export function parseToolRequest(raw: unknown): ToolRequest | string;
export function parseToolRequest(raw: unknown, partial: true): ToolPreflightRequest | string;
export function parseToolRequest(raw: unknown, partial = false): ToolPreflightRequest | string {
  if (!isRecord(raw)) return tx('dialog.workflow.request.object');
  const { workflow, destination, path, provider, inputs, options } = raw;
  const label = labelOf(raw['label']);
  if (label === false) return tx('dialog.workflow.request.label');
  if (typeof workflow !== 'string' || !WORKFLOW_NAME.test(workflow)) return tx('dialog.workflow.request.name');
  if (destination !== 'project' && destination !== 'standalone') return tx('dialog.workflow.request.object');
  // The path is read for a project only: a standalone run's folder is the CLI's to make, so whatever arrives is dropped.
  if (destination === 'project' && typeof path !== 'string') return tx('dialog.workflow.request.path');
  const noProvider = partial && provider === null;
  if (!noProvider && !PROVIDERS.includes(provider as Provider)) return tx('dialog.workflow.request.provider');
  const chosen = parseInputsAndOptions(inputs, options);
  if (typeof chosen === 'string') return chosen;
  // The pre-run answers belong to a start only (ADR-0120); a preflight never reads them.
  const answers = partial ? undefined : parseClarifyAnswers(raw['answers']);
  if (answers === null) return tx('dialog.clarify.badAnswers');
  return {
    workflow,
    destination,
    ...(destination === 'project' ? { path: path as string } : {}),
    provider: noProvider ? null : (provider as Provider),
    inputs: chosen.inputs,
    options: chosen.options,
    ...(label !== undefined ? { label } : {}),
    ...(destination === 'project' && raw['queueIfBusy'] === true ? { queueIfBusy: true } : {}),
    ...(answers !== undefined ? { answers } : {}),
  };
}

/** A history query rebuilt from `unknown`; the CLI's limits are applied again by the operation. */
function parseHistoryQuery(raw: unknown): WorkflowHistoryQuery | string {
  const bad = tx('dialog.runs.badQuery');
  if (!isRecord(raw)) return bad;
  const listOf = (value: unknown): string[] | null => {
    if (value === undefined || value === null) return [];
    return Array.isArray(value) && value.length <= HISTORY_LIST_MAX && value.every((entry): entry is string => typeof entry === 'string') ? [...value] : null;
  };
  const workflows = listOf(raw['workflows']);
  const projectIds = listOf(raw['projectIds']);
  const statuses = listOf(raw['statuses']);
  if (workflows === null || projectIds === null || statuses === null) return bad;
  if (!statuses.every((status): status is WorkflowHistoryStatus => (HISTORY_STATUS_VALUES as readonly string[]).includes(status))) return bad;
  const kind = raw['kind'];
  if (kind !== undefined && kind !== null && kind !== 'project' && kind !== 'tool') return bad;
  const numberOf = (value: unknown): number | undefined | false =>
    value === undefined || value === null ? undefined : typeof value === 'number' && Number.isFinite(value) ? value : false;
  const since = numberOf(raw['since']);
  const until = numberOf(raw['until']);
  const limit = numberOf(raw['limit']);
  if (since === false || until === false || limit === false) return bad;
  const query = raw['query'];
  const cursor = raw['cursor'];
  if (query !== undefined && query !== null && typeof query !== 'string') return bad;
  if (cursor !== undefined && cursor !== null && typeof cursor !== 'string') return bad;
  if (typeof query === 'string' && query.length > WORKFLOW_HISTORY_LIMITS.queryMax * 4) return bad;
  return {
    ...(workflows.length > 0 ? { workflows } : {}),
    ...(kind === 'project' || kind === 'tool' ? { kind } : {}),
    ...(projectIds.length > 0 ? { projectIds } : {}),
    ...(raw['noProject'] === true ? { noProject: true } : {}),
    ...(statuses.length > 0 ? { statuses } : {}),
    ...(since !== undefined ? { since } : {}),
    ...(until !== undefined ? { until } : {}),
    ...(typeof query === 'string' ? { query } : {}),
    ...(limit !== undefined ? { limit } : {}),
    ...(typeof cursor === 'string' ? { cursor } : {}),
  };
}

/** The optional workflow name a read of a run record carries: absent, a valid name, or `false` when it is neither. */
function workflowFlagOf(value: unknown): string | undefined | false {
  if (value === undefined || value === null) return undefined;
  return typeof value === 'string' && WORKFLOW_NAME.test(value) ? value : false;
}

function insideFolder(root: string, target: string): boolean {
  const rel = relative(root, target);
  return rel !== '' && rel !== '..' && !rel.startsWith(`..${sep}`) && !isAbsolute(rel);
}

/**
 * Whether the CLI's artifact path is a document this app may hand to the OS: a regular file with
 * an allowed extension that lies inside the project folder once both sides are resolved through
 * `realpath`, so a symlink that leads out is judged by where it lands. A relative path is the
 * project's own. With `allowDirectory` a directory inside the project also passes: revealing a
 * folder of generated files (a logo kit) in the file manager opens nothing.
 */
export async function artifactPathProblem(
  projectPath: string,
  artifactPath: string,
  allowDirectory = false,
): Promise<PathAnswer> {
  return pathInsideProject(projectPath, artifactPath, {
    noun: 'document',
    allowDirectory,
    extensions: WORKFLOW_ARTIFACT_EXTENSIONS,
    wrongKind: tx('dialog.workflow.onlyDocs'),
  });
}

/**
 * Whether a file a directory artifact lists may be read by this app: a regular file that lies
 * inside the project folder once both sides are resolved through `realpath`, with one of the
 * allowed extensions when `extensions` is given. A relative path is the project's own.
 */
export async function artifactFileProblem(
  projectPath: string,
  filePath: string,
  extensions?: readonly string[],
): Promise<PathAnswer> {
  return pathInsideProject(projectPath, filePath, {
    noun: 'file',
    allowDirectory: false,
    ...(extensions !== undefined ? { extensions } : {}),
    wrongKind: tx('dialog.workflow.wrongKind'),
  });
}

/**
 * Whether a refusal on `target` may be said aloud: only when it is inside the project by name, with no link on the way, so
 * the answer tells nothing about what is outside. Anywhere else the caller answers as it does for a missing entry.
 */
async function mayReportDenied(project: string, root: string | null, target: string): Promise<boolean> {
  // The one path that was refused: resolving `target` against the real root could name a different one.
  const full = resolve(project, target);
  const base = [resolve(project), ...(root === null ? [] : [root])].find((candidate) => insideFolder(candidate, full));
  if (base === undefined) return false;
  for (let part = full; insideFolder(base, part); part = dirname(part)) {
    const info = await lstat(part).catch(() => null);
    // A parent that cannot be read may be a link that leads out; only the entry itself may be unreadable.
    if (info === null ? part !== full : info.isSymbolicLink()) return false;
  }
  return true;
}

type PathAnswer = { readonly ok: true; readonly path: string } | { readonly ok: false; readonly message: string };

/** The one check behind both functions above: resolve both sides, stay inside, then kind and type. */
async function pathInsideProject(
  projectPath: string,
  target: string,
  rule: {
    readonly noun: 'document' | 'file';
    readonly allowDirectory: boolean;
    readonly extensions?: readonly string[];
    readonly wrongKind: string;
  },
): Promise<PathAnswer> {
  const { value: root, denied: rootDenied } = await settle(realpath(projectPath));
  const { value: real, denied: realDenied } = await settle(realpath(resolve(projectPath, target)));
  const deniedMessage = (): string => tx(rule.noun === 'document' ? 'dialog.workflow.documentDenied' : 'dialog.workflow.fileDenied');
  if (root === null || real === null) {
    if ((rootDenied || realDenied) && (await mayReportDenied(projectPath, root, target))) return { ok: false, message: deniedMessage() };
    return { ok: false, message: tx(rule.noun === 'document' ? 'dialog.workflow.documentNotFound' : 'dialog.workflow.fileNotFound') };
  }
  if (!insideFolder(root, real)) {
    return { ok: false, message: tx(rule.noun === 'document' ? 'dialog.workflow.documentOutside' : 'dialog.workflow.fileOutside') };
  }
  const { value: info, denied: infoDenied } = await settle(stat(real));
  if (infoDenied) return { ok: false, message: deniedMessage() };
  if (rule.allowDirectory && info !== null && info.isDirectory()) return { ok: true, path: real };
  if (rule.extensions !== undefined && !rule.extensions.includes(extname(real).toLowerCase())) {
    return { ok: false, message: rule.wrongKind };
  }
  if (info === null || !info.isFile()) {
    return { ok: false, message: tx(rule.noun === 'document' ? 'dialog.workflow.documentNotRegular' : 'dialog.workflow.fileNotRegular') };
  }
  return { ok: true, path: real };
}

const QUEUE_FULL = Symbol('queue full');

/**
 * Runs jobs at most `max` at a time; the rest wait their turn in arrival order, up to `maxQueued`.
 * Past that a job is not run at all and the answer is `QUEUE_FULL`. A job that throws still hands
 * its slot on.
 */
function limiter(max: number, maxQueued: number): <T>(job: () => Promise<T>) => Promise<T | typeof QUEUE_FULL> {
  let active = 0;
  const waiting: (() => void)[] = [];
  return async <T>(job: () => Promise<T>): Promise<T | typeof QUEUE_FULL> => {
    if (active < max) active += 1;
    else if (waiting.length >= maxQueued) return QUEUE_FULL;
    else await new Promise<void>((resume) => waiting.push(resume)); // the finishing job hands its slot over
    try {
      return await job();
    } finally {
      const next = waiting.shift();
      if (next !== undefined) next();
      else active -= 1;
    }
  };
}

interface RememberedFile {
  readonly path: string;
  readonly name: string;
  readonly workflow: string;
  readonly key: string;
}

export interface WorkflowHandlers {
  readonly workflowList: (kind?: unknown) => Promise<OperationResult<WorkflowList>>;
  readonly chooseWorkflowFolder: () => Promise<DirectoryChoice>;
  readonly offerWorkflowProject: (projectId: unknown) => Promise<OperationResult<{ readonly path: string }>>;
  readonly chooseWorkflowInputs: (workflow: unknown, key: unknown) => Promise<WorkflowInputChoice>;
  readonly workflowInputPreview: (id: unknown) => Promise<WorkflowInputPreview>;
  readonly openWorkflowInput: (id: unknown, mode: unknown) => Promise<WorkflowActionAnswer>;
  readonly workflowDetect: (projectPath: unknown) => Promise<OperationResult<DetectReport>>;
  readonly workflowPreflight: (request: unknown) => Promise<OperationResult<WorkflowPreflight>>;
  readonly workflowStart: (request: unknown) => Promise<WorkflowStartAnswer>;
  readonly toolPreflight: (request: unknown) => Promise<OperationResult<WorkflowPreflight>>;
  readonly toolStart: (request: unknown, owner?: number) => Promise<WorkflowStartAnswer>;
  /** `owner` is the web contents id of the renderer that asked; its checks end with it (`cancelClarifyChecksOf`). */
  readonly toolClarify: (request: unknown, owner?: number) => Promise<ToolClarifyOutcome>;
  /** Cancels a check; one that another renderer started is not reached. */
  readonly toolClarifyCancel: (checkId: unknown, owner?: number) => Promise<void>;
  /** Cancels every check one renderer started: its window closed or its page was reloaded, which skip the screen's own cleanup. */
  readonly cancelClarifyChecksOf: (owner: number) => void;
  /** Stops every running check; the app is quitting. */
  readonly stopClarifyChecks: () => void;
  readonly saveToolResults: (projectPath: unknown, workflow: unknown) => Promise<WorkflowSaveAnswer>;
  readonly saveRunLog: (projectPath: unknown, workflow?: unknown, runId?: unknown) => Promise<WorkflowSaveAnswer>;
  readonly saveCheckLog: (checkId: unknown, owner?: number) => Promise<WorkflowSaveAnswer>;
  readonly revealToolFolder: (projectPath: unknown) => Promise<WorkflowActionAnswer>;
  readonly workflowResume: (projectPath: unknown, workflow?: unknown, runId?: unknown) => Promise<WorkflowStartAnswer>;
  readonly workflowStop: (projectPath: unknown) => Promise<WorkflowActionAnswer>;
  readonly workflowAnswer: (projectPath: unknown, step: unknown, choice: unknown, notes: unknown) => Promise<WorkflowActionAnswer>;
  readonly workflowSnapshot: (projectPath: unknown) => Promise<WorkflowSnapshot | null>;
  readonly workflowStatus: (projectPath: unknown, workflow?: unknown, runId?: unknown) => Promise<OperationResult<WorkflowStatus>>;
  readonly workflowRuns: () => Promise<OperationResult<WorkflowRunRows>>;
  readonly workflowHistory: (query: unknown) => Promise<OperationResult<WorkflowHistory>>;
  readonly workflowOutputs: (projectPath: unknown) => Promise<OperationResult<WorkflowOutputs>>;
  readonly workflowBusy: (projectPath: unknown) => Promise<WorkflowBusy>;
  readonly workflowOutputFile: (projectPath: unknown, path: unknown) => Promise<WorkflowOutputFileAnswer>;
  readonly openWorkflowOutput: (id: unknown, mode: unknown) => Promise<WorkflowActionAnswer>;
  readonly workflowOutputPreview: (projectPath: unknown, path: unknown) => Promise<WorkflowInputPreview>;
  readonly revealWorkflowOutput: (projectPath: unknown, path: unknown) => Promise<WorkflowActionAnswer>;
  readonly workflowRunAgainInputs: (ref: unknown) => Promise<WorkflowRunAgainAnswer>;
  readonly workflowQueueList: () => Promise<readonly WorkflowQueueEntry[]>;
  readonly workflowQueueRemove: (id: unknown) => Promise<WorkflowActionAnswer>;
  readonly workflowQueueRetry: (id: unknown) => Promise<WorkflowActionAnswer>;
  /** The queue itself, for the main process: the quit confirmation and the supervisor's end hook read it. */
  readonly queue: WorkflowQueue;
  readonly workflowArtifact: (projectPath: unknown, step: unknown, workflow?: unknown, runId?: unknown) => Promise<OperationResult<WorkflowArtifacts>>;
  readonly revealWorkflowArtifact: (projectPath: unknown, step: unknown, key: unknown, workflow?: unknown, runId?: unknown) => Promise<WorkflowActionAnswer>;
  readonly openWorkflowArtifact: (projectPath: unknown, step: unknown, key: unknown, workflow?: unknown, runId?: unknown) => Promise<WorkflowActionAnswer>;
  readonly copyWorkflowArtifact: (projectPath: unknown, step: unknown, key: unknown, workflow?: unknown) => Promise<WorkflowActionAnswer>;
  readonly workflowArtifactPreview: (projectPath: unknown, step: unknown, key: unknown, file: unknown, workflow?: unknown, runId?: unknown) => Promise<WorkflowInputPreview>;
  readonly saveWorkflowArtifactFile: (projectPath: unknown, step: unknown, key: unknown, file: unknown, workflow?: unknown) => Promise<WorkflowSaveAnswer>;
  readonly saveWorkflowArtifactZip: (projectPath: unknown, step: unknown, key: unknown, workflow?: unknown) => Promise<WorkflowSaveAnswer>;
}

/** The last non-empty line of a child's stderr, bounded: what it said before it went. */
function lastLine(text: string): string | null {
  const line = text
    .split(/\r?\n/)
    .map((entry) => entry.trim())
    .filter((entry) => entry !== '')
    .at(-1);
  return line === undefined ? null : line.replace(/[\p{Cc}\p{Cf}]/gu, '').slice(0, 300);
}

/**
 * How a check came out, from what its stream said and how the child ended. The CLI's `clarify-end` line is the answer;
 * without a valid one the check failed, whatever else the child did, unless the user stopped it.
 */
export function clarifyOutcome(
  ended: Extract<ClarifyEvent, { event: 'clarify-end' }> | null,
  unreadable: boolean,
  cancelled: boolean,
  end: { readonly kind: string; readonly stderr?: string; readonly detail?: string },
  refusal: string | null,
): ToolClarifyOutcome {
  const failed = (message: string, signin: string | null = null, answer?: string, repair?: RepairKind): ToolClarifyOutcome => ({
    status: 'failed',
    message,
    signin,
    ...(answer !== undefined ? { answer } : {}),
    ...(repair !== undefined ? { repair } : {}),
  });
  if (ended !== null) {
    switch (ended.status) {
      case 'clear':
        return { status: 'clear', round: ended.round };
      case 'questions':
      case 'cap-reached':
        // A round that "has questions" and lists none is not a result the intake can show.
        return ended.questions.length > 0 ? { status: ended.status, round: ended.round, questions: ended.questions } : failed(tx('dialog.clarify.unreadable'));
      case 'failed':
        return failed(ended.message ?? tx('dialog.clarify.failed'), ended.signin, ended.answer, ended.repair);
      case 'stdin-closed':
        return { status: 'cancelled' };
    }
  }
  if (cancelled) return { status: 'cancelled' };
  if (unreadable) return failed(tx('dialog.clarify.unreadable'));
  if (refusal !== null) return failed(refusal);
  const said = end.kind === 'exited' && typeof end.stderr === 'string' ? lastLine(end.stderr) : typeof end.detail === 'string' ? end.detail : null;
  return failed(said ?? tx('dialog.clarify.noResult'));
}

/** What `watchClarifyOwner` needs of a renderer's web contents. */
export interface ClarifySender {
  readonly id: number;
  once(event: 'destroyed', listener: () => void): unknown;
  on(event: 'did-navigate', listener: () => void): unknown;
}

/**
 * Ends a renderer's checks when it goes away without saying so: a closed window or a reload skips the screen's own cleanup,
 * and the CLI child would run to its end with nobody to answer. Watched once per renderer, however many checks it starts.
 */
export function watchClarifyOwner(sender: ClarifySender, cancelOwned: (owner: number) => void, watched: WeakSet<object>): void {
  if (watched.has(sender)) return;
  watched.add(sender);
  const { id } = sender;
  sender.once('destroyed', () => cancelOwned(id));
  sender.on('did-navigate', () => cancelOwned(id));
}

export function createWorkflowHandlers(deps: WorkflowIpcDeps): WorkflowHandlers {
  /** Folders `chooseWorkflowFolder` has handed back this session, by resolved path. */
  const offered = new Set<string>();
  /** Folders of resumable runs `workflowRuns` listed this session: accepted for an existing run only. */
  const listed = new Set<string>();
  /**
   * Project folders `offerWorkflowProject` resolved from the CLI's registry: a tool may start in one,
   * and nothing else may. Apart from `offered` so a project workflow still needs the dialog (ADR-0092).
   */
  const toolOffered = new Set<string>();
  /**
   * Folders a tool ran in this session, by resolved path: a run folder the CLI named on a standalone `run`
   * line, or a project folder a tool started in. Existing-run calls accept them; only a standalone one is saved or revealed.
   */
  const runFolders = new Map<string, { readonly tool: string; readonly destination: ToolDestination }>();
  /**
   * Folders the history and the library named, by resolved path: a past run's folder, or a project folder `workflowOutputs`
   * read. The calls on an existing run accept them; nothing else is allowed through them (ADR-0094 section 6).
   */
  const known = new Set<string>();
  /** Standalone run folders of the history that still exist as workspaces: revealed and exported like a run of this session. */
  const historyFolders = new Map<string, { readonly tool: string; readonly destination: ToolDestination }>();
  /** What the history said of each run it listed: enough to run one again without asking the CLI where it wrote. */
  const historyRuns = new Map<string, { readonly destination: ToolDestination | null; readonly projectId: string | null }>();
  const files = new Map<string, RememberedFile>();
  /** The `path` of every item the last `workflowOutputs` of each project listed: the only paths the output calls accept. */
  const outputPaths = new Map<string, ReadonlyMap<string, boolean>>();
  /** Output files registered for opening, by id: the project they belong to, the path that was listed and its name. */
  const outputFiles = new Map<string, { readonly project: string; readonly path: string; readonly name: string }>();
  /** `features` of the last `workflow list`; `null` until one was read. */
  let features: readonly string[] | null = null;
  let definitions: readonly WorkflowDefinition[] | null = null;
  /** The last `workflow list --kind tool` answer: the only names `toolStart` and `toolPreflight` accept. */
  let toolDefinitions: readonly WorkflowDefinition[] | null = null;
  /** Pre-run checks in flight, by the renderer's name for them: what a cancel and a quit reach. */
  const checks = new Map<string, { handle: StreamHandle | null; cancelled: boolean; readonly owner: number | undefined }>();
  const thumbnailSlot = limiter(WORKFLOW_THUMBNAIL_CONCURRENCY, WORKFLOW_PREVIEW_MAX_QUEUED);
  const now = deps.now ?? Date.now;
  /** A step's artifact listing, shared by the previews of one gallery for a few seconds. Saves never read it. */
  const listings = new Map<string, { readonly at: number; readonly answer: ReturnType<typeof workflowArtifacts> }>();
  /** Folders with a save in progress: one dialog and one export at a time per project. */
  const saving = new Set<string>();
  /** The logs of the last checks and of starts that never named a run: the newest few, each for the renderer that asked. */
  interface KeptLog {
    readonly owner: number | undefined;
    readonly workflow: string;
    readonly compose: (environment: LogEnvironment) => string;
  }
  const keptLogs = new Map<string, KeptLog>();
  function keepLog(id: string, log: KeptLog): void {
    keptLogs.set(id, log);
    for (const key of keptLogs.keys()) {
      if (keptLogs.size <= CLARIFY_LOG_LIMIT) break;
      keptLogs.delete(key);
    }
  }
  let logDialogOpen = false;

  const launchOf = (invocation: WorkflowInvocation): LogLaunch => ({
    workflow: invocation.workflow,
    provider: invocation.provider ?? null,
    inputs: (invocation.inputs ?? []).map((input) => `${input.key}: ${basename(input.path)}`),
    options: invocation.options ?? {},
  });

  async function logEnvironment(): Promise<LogEnvironment> {
    const versions = await deps.logVersions?.().catch(() => undefined);
    // Windows names a long user folder by its 8.3 form in TEMP, and tools print it that way.
    const shortHome = process.platform === 'win32' ? /^[a-z]:\\users\\[^\\]*~\d+(?=\\|$)/i.exec(tmpdir())?.[0] : undefined;
    let user = basename(homedir());
    try {
      user = userInfo().username;
    } catch {
      // No account entry for this process: the home folder's name stands in.
    }
    return {
      user,
      ...(shortHome !== undefined ? { homeAliases: [shortHome] } : {}),
      appVersion: versions?.app ?? 'unknown',
      cliVersion: versions?.cli ?? null,
      coreVersion: versions?.core ?? null,
      system: `${osType()} ${osRelease()} (${process.arch})`,
      home: homedir(),
      caseInsensitivePaths: process.platform === 'win32',
    };
  }

  /** Asks where, then writes the text. Main composed every byte of it. */
  async function writeLog(workflow: string, text: string): Promise<WorkflowSaveAnswer> {
    if (logDialogOpen) return { saved: false, cancelled: true };
    logDialogOpen = true;
    try {
      return await askAndWrite(workflow, text);
    } finally {
      logDialogOpen = false;
    }
  }

  async function askAndWrite(workflow: string, text: string): Promise<WorkflowSaveAnswer> {
    const chosen = await deps.showSaveDialog({
      title: tx('dialog.workflow.saveLog'),
      defaultName: logFileName(workflow, new Date(now())),
      filters: [{ name: 'TXT', extensions: ['txt'] }],
    });
    if (chosen.canceled || chosen.filePath === undefined || chosen.filePath === '') return { saved: false, cancelled: true };
    try {
      await writeFile(chosen.filePath, text, 'utf8');
    } catch {
      return { saved: false, cancelled: false, message: tx('dialog.workflow.notSaved') };
    }
    return { saved: true };
  }

  /** The thumbnail of a file already validated, or `null`. */
  const encodeThumbnail = async (path: string): Promise<string | null> => {
    const dataUrl = await deps.thumbnail(path, WORKFLOW_THUMBNAIL_SIZE);
    return dataUrl === null || dataUrl.length > WORKFLOW_PREVIEW_MAX_CHARS || !PNG_DATA_URL.test(dataUrl) ? null : dataUrl;
  };
  /** `encodeThumbnail` in a slot: a few at once, a bounded line behind them, `null` when the line is full. */
  const render = async (path: string): Promise<string | null> => {
    const dataUrl = await thumbnailSlot(() => encodeThumbnail(path));
    return dataUrl === QUEUE_FULL ? null : dataUrl;
  };

  /** A folder for the calls on an existing run: one the dialog handed back, or a listed resumable run's. */
  const folderOf = (path: unknown): string | null =>
    typeof path === 'string' &&
    path !== '' &&
    (offered.has(resolve(path)) || listed.has(resolve(path)) || runFolders.has(resolve(path)) || known.has(resolve(path)))
      ? resolve(path)
      : null;
  /** A run folder main recorded from the CLI or read in the history, with the tool that ran in it; nothing else passes. */
  const runFolderOf = (path: unknown): { readonly folder: string; readonly tool: string } | null => {
    if (typeof path !== 'string' || path === '') return null;
    const entry = runFolders.get(resolve(path)) ?? historyFolders.get(resolve(path));
    return entry === undefined || entry.destination !== 'standalone' ? null : { folder: resolve(path), tool: entry.tool };
  };
  /** Keeps a bounded memory: the oldest entries of a set or a map go first. */
  const trim = (memory: Set<string> | Map<string, unknown>): void => {
    for (const key of memory.keys()) {
      if (memory.size <= WORKFLOW_KNOWN_FOLDER_LIMIT) break;
      memory.delete(key);
    }
  };
  /** A folder a new run may start in: only one the dialog handed back. */
  const pickedFolderOf = (path: unknown): string | null =>
    typeof path === 'string' && path !== '' && offered.has(resolve(path)) ? resolve(path) : null;
  /** A folder a tool may start in or detect for: the dialog's, or a registry project the renderer named by id. */
  const toolFolderOf = (path: unknown): string | null =>
    typeof path === 'string' && path !== '' && (offered.has(resolve(path)) || toolOffered.has(resolve(path))) ? resolve(path) : null;
  /** Remember a tool's folder; past the limit the oldest folders whose run has ended are forgotten, never a running one. */
  function recordRunFolder(folder: string, tool: string, destination: ToolDestination): void {
    runFolders.delete(folder);
    runFolders.set(folder, { tool, destination });
    for (const key of runFolders.keys()) {
      if (runFolders.size <= (deps.runFolderLimit ?? WORKFLOW_RUN_FOLDER_LIMIT)) break;
      if (key !== folder && !deps.supervisor.isRunning(key)) runFolders.delete(key);
    }
  }

  function remember(entry: RememberedFile): string {
    const id = randomUUID();
    files.set(id, entry);
    while (files.size > WORKFLOW_INPUT_REGISTRY_LIMIT) {
      const oldest = files.keys().next();
      if (oldest.done === true) break;
      files.delete(oldest.value);
    }
    return id;
  }

  async function definitionsFor(ctx: CliContext): Promise<readonly WorkflowDefinition[] | string> {
    if (definitions !== null) return definitions;
    const listed = await workflowList(ctx);
    if (!listed.ok) return listed.message;
    definitions = listed.data.workflows;
    features = listed.data.features ?? [];
    return definitions;
  }

  /**
   * Whether the CLI is known to lack a capability (`features` of `workflow list`). An unreadable list does not say so:
   * the call goes on and the CLI answers for itself.
   */
  async function lacks(ctx: CliContext, feature: string): Promise<boolean> {
    if (features === null) await definitionsFor(ctx);
    return features !== null && !features.includes(feature);
  }

  /** A project this app lists in its registry, by folder: the only kind the library, the busy check and a re-run may name. */
  async function listedProjectOf(ctx: CliContext, path: unknown): Promise<{ readonly path: string; readonly projectId: string } | null> {
    if (typeof path !== 'string' || path === '' || !isAbsolute(path)) return null;
    const listing = await listProjects(ctx);
    if (!listing.ok) return null;
    const key = resolve(path);
    const found = listing.data.projects.find((entry) => isAbsolute(entry.path) && resolve(entry.path) === key);
    return found === undefined ? null : { path: key, projectId: found.project_id };
  }

  async function toolDefinitionsFor(ctx: CliContext): Promise<readonly WorkflowDefinition[] | string> {
    if (toolDefinitions !== null) return toolDefinitions;
    const listed = await workflowList(ctx, 'tool');
    if (!listed.ok) return listed.message;
    toolDefinitions = listed.data.workflows;
    return toolDefinitions;
  }

  /** A definition by name, from the project workflows and then the tools; `null` when neither lists it. */
  async function definitionOf(ctx: CliContext, name: string): Promise<WorkflowDefinition | string | null> {
    const defined = await definitionsFor(ctx);
    if (typeof defined === 'string') return defined;
    const project = defined.find((entry) => entry.name === name);
    if (project !== undefined) return project;
    const tools = await toolDefinitionsFor(ctx);
    if (typeof tools === 'string') return tools;
    return tools.find((entry) => entry.name === name) ?? null;
  }

  /** A file's size when it is a regular file with one of the extensions, else why not. */
  async function checkFile(path: string, extensions: readonly string[]): Promise<number | string> {
    const name = basename(path);
    const extension = extname(name).slice(1).toLowerCase();
    if (extensions.length > 0 && !extensions.includes(extension)) return tx('dialog.workflow.file.notAccepted', { name });
    const { value: info, denied } = await settle(stat(path));
    if (denied) return tx('dialog.workflow.open.denied', { name });
    if (info === null || !info.isFile()) return tx('dialog.workflow.file.notRegular', { name });
    return info.size;
  }

  /** The request's file ids as `key=path` pairs, each checked again now. */
  async function resolveInputs(
    ctx: CliContext,
    request: Pick<WorkflowPreflightRequest, 'workflow' | 'inputs'>,
  ): Promise<WorkflowInvocation['inputs'] | string> {
    const definition = await definitionOf(ctx, request.workflow);
    if (typeof definition === 'string') return definition;
    if (definition === null) return tx('dialog.workflow.notListed');
    const resolved: { key: string; path: string }[] = [];
    let total = 0;
    for (const [key, ids] of Object.entries(request.inputs)) {
      const input = definition.inputs.find((entry) => entry.key === key);
      if (input === undefined) return tx('dialog.workflow.file.notAnInput', { key });
      for (const id of ids) {
        const remembered = files.get(id);
        if (remembered === undefined || remembered.workflow !== request.workflow || remembered.key !== key) {
          return tx('dialog.workflow.file.gone');
        }
        const size = await checkFile(remembered.path, input.extensions);
        if (typeof size === 'string') return size;
        total += size;
        resolved.push({ key, path: remembered.path });
      }
    }
    if (resolved.length > WORKFLOW_INPUT_LIMITS.maxFiles) return tx('dialog.workflow.file.atMost', { max: String(WORKFLOW_INPUT_LIMITS.maxFiles) });
    if (total > WORKFLOW_INPUT_LIMITS.maxTotalBytes) return tx('dialog.workflow.tooLarge');
    return resolved;
  }

  async function invocationFor(ctx: CliContext, request: WorkflowPreflightRequest, path: string): Promise<WorkflowInvocation | string> {
    const inputs = await resolveInputs(ctx, request);
    if (typeof inputs === 'string') return inputs;
    return {
      workflow: request.workflow,
      path,
      // A preflight may come before the tool or the repository is chosen; the CLI reports each as its own check.
      ...(request.provider !== null ? { provider: request.provider } : {}),
      ...(request.repository !== '' ? { repository: request.repository } : {}),
      visibility: request.visibility,
      mode: request.mode,
      inputs,
      options: request.options,
      ...(request.label !== undefined ? { label: request.label } : {}),
    };
  }

  /** A tool's invocation: no repository, visibility or mode, so the CLI is never handed one. */
  async function toolInvocationFor(ctx: CliContext, request: ToolPreflightRequest, path: string | null): Promise<WorkflowInvocation | string> {
    const inputs = await resolveInputs(ctx, request);
    if (typeof inputs === 'string') return inputs;
    return {
      workflow: request.workflow,
      ...(path === null ? { standalone: true } : { path }),
      ...(request.provider !== null ? { provider: request.provider } : {}),
      inputs,
      options: request.options,
      ...(request.label !== undefined ? { label: request.label } : {}),
    };
  }

  /** The name of a tool in the last tool list, fetched when absent; otherwise why it is refused. */
  async function toolListed(ctx: CliContext, name: string): Promise<string | null> {
    const tools = await toolDefinitionsFor(ctx);
    if (typeof tools === 'string') return tools;
    return tools.some((entry) => entry.name === name) ? null : tx('dialog.workflow.notListed');
  }

  /** One listing per (folder, workflow, step) within the TTL; a failed answer is not kept. */
  function cachedListing(ctx: CliContext, folder: string, step: string, workflow?: string, runId?: string): ReturnType<typeof workflowArtifacts> {
    const id = `${folder}\0${workflow ?? ''}\0${runId ?? ''}\0${step}`;
    const kept = listings.get(id);
    if (kept !== undefined && now() - kept.at < WORKFLOW_LISTING_TTL_MS) return kept.answer;
    const answer = workflowArtifacts(ctx, folder, step, workflow, runId);
    // Entries past their TTL are never read again; without this the map grows with every folder and step.
    for (const [key, entry] of listings) if (now() - entry.at >= WORKFLOW_LISTING_TTL_MS) listings.delete(key);
    listings.set(id, { at: now(), answer });
    void answer.then((result) => {
      if (!result.ok && listings.get(id)?.answer === answer) listings.delete(id);
    });
    return answer;
  }

  async function artifactOf(
    projectPath: unknown,
    step: unknown,
    key: unknown,
    workflowName: unknown,
    cached = false,
    runIdRaw?: unknown,
  ): Promise<
    | {
        readonly folder: string;
        readonly artifact: WorkflowArtifacts['artifacts'][number];
      }
    | string
  > {
    const folder = folderOf(projectPath);
    if (folder === null) return tx('dialog.workflow.notOffered');
    const workflow = workflowFlagOf(workflowName);
    if (workflow === false) return tx('dialog.workflow.notWorkflow');
    const runId = runIdOf(runIdRaw);
    if (runId === false) return tx('dialog.runs.badRun');
    if (typeof step !== 'string' || !WORKFLOW_STEP_ID.test(step)) return tx('dialog.workflow.notStep');
    if (typeof key !== 'string' || key === '' || key.length > 256) return tx('dialog.workflow.notDocument');
    const ctx = await deps.context();
    if (ctx === null) return noCli().message;
    if (runId !== undefined && (await lacks(ctx, 'run-ref'))) return tx('dialog.runs.needsUpdate');
    // Asked again rather than remembered: the path acted on is the CLI's current answer.
    const listed = await (cached ? cachedListing(ctx, folder, step, workflow, runId) : workflowArtifacts(ctx, folder, step, workflow, runId));
    if (!listed.ok) return listed.message;
    const artifact = listed.data.artifacts.find((entry) => entry.key === key);
    if (artifact === undefined) return tx('dialog.workflow.notProducedDocument');
    return { folder, artifact };
  }

  /** A directory artifact, and with `file` the entry of it that name, both from the CLI's current answer. */
  async function kitOf(
    projectPath: unknown,
    step: unknown,
    key: unknown,
    file: unknown,
    workflow: unknown,
    cached = false,
    runId?: unknown,
  ): Promise<
    | {
        readonly folder: string;
        readonly artifact: WorkflowArtifacts['artifacts'][number];
        readonly entry: WorkflowArtifactFile | null;
      }
    | string
  > {
    const found = await artifactOf(projectPath, step, key, workflow, cached, runId);
    if (typeof found === 'string') return found;
    if (found.artifact.files === undefined && found.artifact.kind !== 'directory') return tx('dialog.workflow.notFolderOfFiles');
    if (file === undefined) return { ...found, entry: null };
    if (typeof file !== 'string' || !isPlainFileName(file)) return tx('dialog.workflow.notFileOfFolder');
    const entry = found.artifact.files?.find((candidate) => candidate.name === file);
    if (entry === undefined) return tx('dialog.workflow.notProducedFile');
    return { ...found, entry };
  }

  async function save(
    projectPath: unknown,
    step: unknown,
    key: unknown,
    file: unknown,
    whole: boolean,
    workflowName: unknown,
  ): Promise<WorkflowSaveAnswer> {
    const refuse = (message: string): WorkflowSaveAnswer => ({ saved: false, cancelled: false, message });
    const folder = folderOf(projectPath);
    if (folder === null) return refuse(tx('dialog.workflow.notOffered'));
    const workflow = workflowFlagOf(workflowName);
    if (workflow === false) return refuse(tx('dialog.workflow.notWorkflow'));
    if (saving.has(folder)) return refuse(tx('dialog.workflow.saveBusy'));
    saving.add(folder);
    try {
      const found = await kitOf(projectPath, step, key, whole ? undefined : file, workflow);
      if (typeof found === 'string') return refuse(found);
      const checked = found.entry === null
        ? await artifactPathProblem(found.folder, found.artifact.path, true)
        : await artifactFileProblem(found.folder, found.entry.path);
      if (!checked.ok) return refuse(checked.message);
      if (found.entry === null && !(await stat(checked.path).catch(() => null))?.isDirectory()) return refuse(tx('dialog.workflow.notFolderOfFiles'));
      const defaultName = found.entry !== null ? found.entry.name : `${basename(checked.path)}.zip`;
      const extension = extname(defaultName).slice(1).toLowerCase();
      const chosen = await deps.showSaveDialog({
        title: found.entry !== null ? tx('dialog.workflow.saveFile') : tx('dialog.workflow.saveZip'),
        defaultName,
        filters: extension === '' ? [] : [{ name: found.entry !== null ? extension.toUpperCase() : tx('dialog.workflow.zipArchive'), extensions: [extension] }],
      });
      if (chosen.canceled || chosen.filePath === undefined || chosen.filePath === '') return { saved: false, cancelled: true };
      const ctx = await deps.context();
      if (ctx === null) return refuse(noCli().message);
      // The dialog already asked about replacing an existing file, so the CLI is told to.
      const exported = await workflowExport(ctx, {
        path: found.folder,
        step: step as string,
        key: found.artifact.key,
        ...(found.entry !== null ? { file: found.entry.name } : {}),
        ...(workflow !== undefined ? { workflow } : {}),
        to: chosen.filePath,
      });
      return exported.ok ? { saved: true } : refuse(exportFailure(exported));
    } catch {
      return refuse(tx('dialog.workflow.notSaved'));
    } finally {
      saving.delete(folder);
    }
  }

  /** What the supervisor shows of a run before the CLI's `run` line names it: the label the app chose. */
  const metaOf = (label: string | undefined): { readonly label?: string } => (label !== undefined ? { label } : {});

  /**
   * The pre-run answers as a file only this user can read (ADR-0120), or `null` when the run has none to hand over. A
   * check that cleared with nothing to ask still hands over its round, which is what marks the run as checked.
   */
  async function answersFileOf(answers: ToolClarifyAnswers | undefined): Promise<string | null> {
    if (answers === undefined || (answers.round === 0 && answers.items.length === 0)) return null;
    if (deps.answersDir === undefined) throw new Error('no answers directory');
    return writeAnswersFile(deps.answersDir, answers, now);
  }

  /** The stream handlers with the answers file removed at the CLI's first line, and again when the child ends. */
  function removingAnswers(handlers: WorkflowStreamHandlers, file: string | null): WorkflowStreamHandlers {
    if (file === null) return handlers;
    return {
      onEvent: (event) => {
        void removeAnswersFile(file);
        handlers.onEvent(event);
      },
      onInvalid: handlers.onInvalid,
      onEnd: (end) => {
        void removeAnswersFile(file);
        handlers.onEnd(end);
      },
    };
  }

  async function startRun(
    folder: string,
    invocation: WorkflowInvocation,
    ctx: CliContext,
    labelHint?: string,
    answers?: ToolClarifyAnswers,
    resumed?: { readonly runId: string; readonly workflow: string },
  ): Promise<WorkflowStartAnswer> {
    let file: string | null;
    try {
      file = await answersFileOf(answers);
    } catch {
      return { started: false, message: tx('dialog.clarify.answersFile') };
    }
    const handed = file === null ? invocation : { ...invocation, answersFile: file };
    try {
      const started = await deps.supervisor.start(
        folder,
        (handlers) => Promise.resolve(startWorkflowRun(ctx, handed, removingAnswers(handlers, file))),
        { ...metaOf(invocation.label ?? labelHint), ...resumed, launch: launchOf(invocation) },
      );
      if (!started.ok && file !== null) await removeAnswersFile(file);
      return started.ok ? { started: true, snapshot: started.snapshot } : { started: false, message: started.message };
    } catch (error) {
      if (file !== null) await removeAnswersFile(file);
      throw error;
    }
  }

  /** A standalone run: answered when the CLI names its folder, which main then records as one it may act on. */
  async function startStandaloneRun(invocation: WorkflowInvocation, ctx: CliContext, answers?: ToolClarifyAnswers, owner?: number): Promise<WorkflowStartAnswer> {
    let file: string | null;
    try {
      file = await answersFileOf(answers);
    } catch {
      return { started: false, message: tx('dialog.clarify.answersFile') };
    }
    const handed = file === null ? invocation : { ...invocation, answersFile: file };
    try {
      // The supervisor judges the `run` line before it names or forwards anything: a line for another tool, another
      // destination or a folder outside `tool-outputs/<tool>/` is stopped and never recorded.
      const started = await deps.supervisor.startStandalone(
        (handlers) => Promise.resolve(startWorkflowRun(ctx, handed, removingAnswers(handlers, file))),
        { workflow: invocation.workflow },
        { ...metaOf(invocation.label), launch: launchOf(invocation) },
      );
      if (!started.ok) {
        if (file !== null) await removeAnswersFile(file);
        const logId = randomUUID();
        const { journal } = started;
        keepLog(logId, { owner, workflow: invocation.workflow, compose: (environment) => buildRunLog({ path: '', standalone: true, snapshot: null, journal, record: null }, environment) });
        return { started: false, message: started.message, logId };
      }
      recordRunFolder(resolve(started.snapshot.projectPath), invocation.workflow, 'standalone');
      return { started: true, snapshot: started.snapshot };
    } catch (error) {
      if (file !== null) await removeAnswersFile(file);
      throw error;
    }
  }

  /** Why these answers cannot go to this tool, or `null`: the CLI must offer the check and every question must belong to a step of the tool. */
  async function answersProblem(ctx: CliContext, workflow: string, answers: ToolClarifyAnswers | undefined): Promise<string | null> {
    if (answers === undefined) return null;
    if (await lacks(ctx, 'clarify')) return tx('dialog.clarify.unsupported');
    const definition = await definitionOf(ctx, workflow);
    if (typeof definition === 'string') return definition;
    if (definition === null) return tx('dialog.workflow.notListed');
    return answers.items.every((item) => definition.steps.some((step) => step.id === item.step)) ? null : tx('dialog.clarify.badAnswers');
  }

  /** A failed check as a refusal: what is wrong, then what to do, with the command when the text does not already hold it. */
  function refusalText(check: WorkflowCheck, checks: readonly WorkflowCheck[], folder: string, provider: string | null): string {
    const { message, fix, command } = localizeToolCheck(check, checks, { folder, provider }, tx);
    const parts = [message, fix, typeof command === 'string' && !(fix ?? '').includes(command) ? command : null];
    return parts.filter((part): part is string => part !== null && part !== '').join(' ');
  }

  /**
   * A destination that cannot take the run now, asked right before the start (`folder` is empty for a standalone run): the CLI would refuse it only after the
   * child is spawned, which reads as a run that failed. Without the queue, a busy project is such a destination too.
   */
  async function notReady(ctx: CliContext, invocation: WorkflowInvocation, folder: string, ignored: (check: WorkflowCheck) => boolean = () => false): Promise<WorkflowStartAnswer | null> {
    const checked = await workflowPreflight(ctx, invocation);
    if (!checked.ok) return { started: false, message: checked.message };
    const failed = checked.data.checks.find((check) => !check.ok && !ignored(check));
    return failed === undefined ? null : { started: false, message: refusalText(failed, checked.data.checks, folder, invocation.provider ?? null) };
  }

  /** The first failing check that is not the project's lock, when there is one. */
  const failingBesides = (checks: readonly WorkflowCheck[]): WorkflowCheck | undefined =>
    checks.find((check) => !check.ok && check.id !== 'idle');

  const queueProblem = (check: string, message: string): QueueAttempt => ({ kind: 'problem', check, message });

  /**
   * One try at a queued run: every start check again, then the start. `busy` is the answer when the project's lock is the
   * only check that fails; any other failing check, or a refused start, is a problem the entry then shows.
   */
  async function attemptQueued(request: ToolRequest, label: string): Promise<QueueAttempt> {
    const folder = request.destination === 'project' ? toolFolderOf(request.path) : null;
    if (folder === null) return queueProblem('path', tx('dialog.workflow.notOffered'));
    const read = await deps.context();
    if (read === null) return queueProblem('cli', noCli().message);
    const unlisted = await toolListed(read, request.workflow);
    if (unlisted !== null) return queueProblem('workflow', unlisted);
    const ctx = await deps.gatedContext('workflow run');
    if (ctx === null) return queueProblem('gate', tx('dialog.workflow.runWithheld'));
    const invocation = await toolInvocationFor(ctx, { ...request, label }, folder);
    if (typeof invocation === 'string') return queueProblem('inputs', invocation);
    const checked = await workflowPreflight(ctx, invocation);
    if (!checked.ok) return queueProblem('preflight', checked.message);
    const other = failingBesides(checked.data.checks);
    if (other !== undefined) return queueProblem(other.id, refusalText(other, checked.data.checks, folder, invocation.provider ?? null));
    if (checked.data.checks.some((check) => !check.ok)) return { kind: 'busy' };
    // The app is quitting: `stopAll()` has run and this start would outlive it as an orphan.
    if (queue.isClosed) return queueProblem('closed', tx('dialog.runs.queueAttemptFailed'));
    const started = await startRun(folder, invocation, ctx, undefined, request.answers);
    if (started.started) {
      recordRunFolder(folder, request.workflow, 'project');
      return { kind: 'started' };
    }
    return queueProblem('start', 'message' in started ? started.message : tx('dialog.runs.queueAttemptFailed'));
  }

  const queue = new WorkflowQueue({
    emit: (entries) => deps.emitQueue?.(entries),
    supervisorBlocker: (projectPath) => deps.supervisor.busyWith(projectPath),
    attempt: attemptQueued,
    ...(deps.queueRecheckMs !== undefined ? { recheckMs: deps.queueRecheckMs } : {}),
    ...(deps.log !== undefined ? { log: deps.log } : {}),
  });

  /**
   * A tool run that asked to wait when its project is busy (ADR-0094 section 13). `null` means the project is free and
   * the run starts now. Anything else the checks find refuses the start with that check's message, as without a queue.
   */
  async function queueWhenBusy(ctx: CliContext, request: ToolRequest, invocation: WorkflowInvocation, folder: string): Promise<WorkflowStartAnswer | null> {
    const held = deps.supervisor.busyWith(folder);
    const checked = await workflowPreflight(ctx, invocation);
    if (!checked.ok) return { started: false, message: checked.message };
    const other = failingBesides(checked.data.checks);
    if (other !== undefined) return { started: false, message: refusalText(other, checked.data.checks, folder, invocation.provider ?? null) };
    const lockHeld = checked.data.checks.some((check) => !check.ok);
    if (held === null && !lockHeld && !queue.hasEntries(folder)) return null;
    const project = await listedProjectOf(ctx, folder);
    if (project === null) return { started: false, message: tx('dialog.runs.notListedProject') };
    const release = ctx.enterMutation?.();
    if (ctx.enterMutation !== undefined && release === null) return { started: false, message: tx('dialog.workflow.runWithheld') };
    try {
    const entry = queue.enqueue({
      request,
      projectPath: folder,
      projectId: project.projectId,
      provider: request.provider,
      label: request.label ?? request.workflow,
      external: held === null && lockHeld,
    });
    return { started: false, queued: true, entry };
    } finally { release?.(); }
  }

  /** Remembers the folders a page of the history named, and what is needed to run one of its runs again. */
  function rememberHistory(page: WorkflowHistory): void {
    for (const run of page.runs) {
      if (!isAbsolute(run.path)) continue;
      const folder = resolve(run.path);
      known.add(folder);
      if (run.destination === 'standalone' && run.workspace) historyFolders.set(folder, { tool: run.workflow, destination: 'standalone' });
      historyRuns.set(run.run_id, { destination: run.destination, projectId: run.project_id });
    }
    trim(known);
    trim(historyFolders);
    trim(historyRuns);
  }

  /**
   * The directory the CLI keeps a run's intake copies in (`inputs_dir`, relative to the run folder), as a real path, or `null`
   * when there is none to trust: a CLI that does not say, an absolute name, a directory that is a link, or one whose real path
   * leaves the run folder.
   */
  async function intakeRootOf(folder: string, inputsDir: string | undefined): Promise<string | null> {
    if (inputsDir === undefined || isAbsolute(inputsDir)) return null;
    const lexical = resolve(folder, inputsDir);
    const [realFolder, info] = await Promise.all([realpath(folder).catch(() => null), lstat(lexical).catch(() => null)]);
    if (realFolder === null || info === null || info.isSymbolicLink() || !info.isDirectory()) return null;
    const real = await realpath(lexical).catch(() => null);
    return real !== null && insideFolder(realFolder, real) ? real : null;
  }

  /**
   * A listed output of a project, judged on the file it resolves to: the project must be one `workflowOutputs` answered for,
   * the path one of its items, and the real path (symlinks followed) must lie inside the project's real folder.
   */
  async function outputOf(projectPath: unknown, path: unknown): Promise<{ readonly real: string; readonly root: string; readonly project: string } | string> {
    if (typeof projectPath !== 'string' || projectPath === '' || typeof path !== 'string' || path === '' || path.length > 1_024) return tx('dialog.runs.outputNotListed');
    const project = resolve(projectPath);
    const exists = outputPaths.get(project)?.get(path);
    if (exists === undefined) return tx('dialog.runs.outputNotListed');
    // The CLI said it is not there (missing, or a link it refused): judged the same way here, without touching the disk.
    if (!exists) return tx('dialog.workflow.fileNotFound');
    const { value: root, denied: rootDenied } = await settle(realpath(project));
    const { value: real, denied: realDenied } = await settle(realpath(resolve(project, path)));
    if (root === null || real === null) {
      const denied = (rootDenied || realDenied) && (await mayReportDenied(project, root, path));
      return tx(denied ? 'dialog.workflow.fileDenied' : 'dialog.workflow.fileNotFound');
    }
    if (!insideFolder(root, real)) return tx('dialog.workflow.fileOutside');
    return { real, root, project };
  }

  /**
   * Opens a file already resolved and judged: the kind is read from the real name, an image, audio file or PDF goes to the
   * app's own preview, and only a kind the preview cannot show may go to the operating system (`app_file_open`).
   */
  async function openResolved(real: string, name: string, mode: 'preview' | 'system'): Promise<WorkflowActionAnswer> {
    const realName = basename(real);
    if (kindOfName(realName) === 'file') return refusedAction(tx('dialog.workflow.open.notOpened', { name }));
    if (mode === 'preview') {
      const kind = filePreviewKind(realName);
      if (kind === null) return refusedAction(tx('dialog.workflow.open.notShown', { name }));
      deps.openFilePreview(real, kind);
      return { ok: true };
    }
    // What the app can show, it shows: a PDF or an SVG handed to a browser or a reader would run its scripts outside the preview window's bounds.
    if (filePreviewKind(realName) !== null) return refusedAction(tx('dialog.workflow.open.ownPreview', { name }));
    const last = await lstat(real).catch(() => null);
    if (last === null || !last.isFile()) return refusedAction(tx('dialog.workflow.open.notOpened', { name }));
    const failure = await deps.openInSystem(real);
    return failure === '' ? { ok: true } : refusedAction(tx('dialog.workflow.open.failed', { name, reason: failure }));
  }

  return {
    queue,
    workflowOutputFile: async (projectPath, path): Promise<WorkflowOutputFileAnswer> => {
      const found = await outputOf(projectPath, path);
      if (typeof found === 'string') return { ok: false, message: found };
      const { value: info, denied } = await settle(stat(found.real));
      if (!info?.isFile()) return { ok: false, message: tx(denied ? 'dialog.workflow.fileDenied' : 'dialog.workflow.fileNotRegular') };
      const name = basename(path as string);
      const id = randomUUID();
      outputFiles.set(id, { project: found.project, path: path as string, name });
      while (outputFiles.size > WORKFLOW_INPUT_REGISTRY_LIMIT) {
        const oldest = outputFiles.keys().next();
        if (oldest.done === true) break;
        outputFiles.delete(oldest.value);
      }
      return { ok: true, id, name };
    },

    openWorkflowOutput: async (id, mode): Promise<WorkflowActionAnswer> => {
      if (mode !== 'preview' && mode !== 'system') return refusedAction(tx('dialog.workflow.notOpenMode'));
      const remembered = typeof id === 'string' ? outputFiles.get(id) : undefined;
      if (remembered === undefined) return refusedAction(tx('dialog.workflow.fileGone'));
      try {
        // Judged again now: the file may have been replaced, or the list may have changed, since the id was handed out.
        const found = await outputOf(remembered.project, remembered.path);
        if (typeof found === 'string') return refusedAction(found);
        const { value: info, denied } = await settle(stat(found.real));
        if (!info?.isFile()) return refusedAction(tx(denied ? 'dialog.workflow.fileDenied' : 'dialog.workflow.fileNotRegular'));
        return await openResolved(found.real, remembered.name, mode);
      } catch (error) {
        return refusedAction(error instanceof Error ? error.message : String(error));
      }
    },

    workflowOutputPreview: async (projectPath, path): Promise<WorkflowInputPreview> => {
      const none: WorkflowInputPreview = { ok: false };
      try {
        const answer = await thumbnailSlot(async (): Promise<WorkflowInputPreview> => {
          const found = await outputOf(projectPath, path);
          if (typeof found === 'string') return none;
          // Only an image has a thumbnail, by what the file really is.
          if (!wantsThumbnail(basename(found.real)) || !WORKFLOW_IMAGE_EXTENSIONS.includes(extname(found.real).toLowerCase())) return none;
          if (!(await stat(found.real).catch(() => null))?.isFile()) return none;
          const dataUrl = await encodeThumbnail(found.real);
          return dataUrl === null ? none : { ok: true, dataUrl };
        });
        return answer === QUEUE_FULL ? none : answer;
      } catch {
        return none;
      }
    },

    revealWorkflowOutput: async (projectPath, path): Promise<WorkflowActionAnswer> => {
      const found = await outputOf(projectPath, path);
      if (typeof found === 'string') return refusedAction(found);
      const { value: info, denied } = await settle(stat(found.real));
      if (info === null || !(info.isFile() || info.isDirectory())) return refusedAction(tx(denied ? 'dialog.workflow.fileDenied' : 'dialog.workflow.fileNotRegular'));
      deps.showItemInFolder(found.real);
      return { ok: true };
    },

    workflowList: async (kind) => {
      if (kind !== undefined && kind !== null && kind !== 'project' && kind !== 'tool') return refusedResult('workflow list', tx('dialog.workflow.notWorkflow'));
      const ctx = await deps.context();
      if (ctx === null) return noCli();
      const wanted: WorkflowKind = kind === 'tool' ? 'tool' : 'project';
      const result = await workflowList(ctx, wanted);
      if (result.ok) {
        if (wanted === 'tool') toolDefinitions = result.data.workflows;
        else definitions = result.data.workflows;
        features = result.data.features ?? [];
      }
      return result;
    },

    chooseWorkflowFolder: async () => {
      const result = await deps.showOpenDialog({
        title: tx('dialog.workflow.chooseFolder'),
        properties: ['openDirectory', 'createDirectory'],
      });
      const path = result.filePaths[0];
      if (result.canceled || path === undefined) return { chosen: false };
      offered.add(resolve(path));
      return { chosen: true, path };
    },

    // A project the CLI's own registry lists as bound: the renderer names its id, main finds the folder.
    // Only a tool may use the folder: a project workflow still needs the dialog (ADR-0092).
    offerWorkflowProject: async (projectId) => {
      if (typeof projectId !== 'string' || projectId === '' || projectId.length > 128) return refusedResult('list', tx('dialog.workflow.notOffered'));
      const ctx = await deps.context();
      if (ctx === null) return noCli();
      const listing = await listProjects(ctx);
      if (!listing.ok) return listing;
      const project = listing.data.projects.find((entry) => entry.project_id === projectId);
      if (project === undefined || !isAbsolute(project.path)) return refusedResult('list', tx('dialog.workflow.notOffered'));
      toolOffered.add(resolve(project.path));
      return { ok: true, outcome: 'success', data: { path: project.path }, command: 'devteam list', durationMs: 0 };
    },

    chooseWorkflowInputs: async (workflow, key): Promise<WorkflowInputChoice> => {
      if (typeof workflow !== 'string' || !WORKFLOW_NAME.test(workflow)) return { chosen: false, message: tx('dialog.workflow.notWorkflow') };
      if (typeof key !== 'string' || !WORKFLOW_INPUT_KEY.test(key)) return { chosen: false, message: tx('dialog.workflow.notInput') };
      const ctx = await deps.context();
      if (ctx === null) return { chosen: false, message: noCli().message };
      const definition = await definitionOf(ctx, workflow);
      if (typeof definition === 'string') return { chosen: false, message: definition };
      const input = definition?.inputs.find((entry) => entry.key === key);
      if (input === undefined)
        return {
          chosen: false,
          message: tx('dialog.workflow.noSuchInput'),
        };
      const picked = await deps.showOpenDialog({
        title: input.label,
        properties: ['openFile', 'multiSelections'],
        ...(input.extensions.length > 0 ? { filters: [{ name: input.label, extensions: input.extensions }] } : {}),
      });
      if (picked.canceled || picked.filePaths.length === 0) return { chosen: false };
      const accepted: WorkflowInputFile[] = [];
      const refused: string[] = [];
      let total = 0;
      for (const path of picked.filePaths) {
        const name = basename(path);
        if (accepted.length >= WORKFLOW_INPUT_LIMITS.maxFiles) {
          refused.push(tx('dialog.workflow.file.atATime', { name, max: String(WORKFLOW_INPUT_LIMITS.maxFiles) }));
          continue;
        }
        const size = await checkFile(path, input.extensions);
        if (typeof size === 'string') {
          refused.push(size);
          continue;
        }
        if (total + size > WORKFLOW_INPUT_LIMITS.maxTotalBytes) {
          refused.push(tx('dialog.workflow.file.tooLargeWithOthers', { name }));
          continue;
        }
        total += size;
        accepted.push({
          id: remember({ path, name, workflow, key }),
          name,
          size,
        });
      }
      return { chosen: true, files: accepted, refused };
    },

    workflowInputPreview: async (id): Promise<WorkflowInputPreview> => {
      const none: WorkflowInputPreview = { ok: false };
      try {
        const remembered = typeof id === 'string' ? files.get(id) : undefined;
        // Only an image has a thumbnail; a document's card shows the icon of its kind.
        if (remembered === undefined || !wantsThumbnail(remembered.name)) return none;
        const ctx = await deps.context();
        if (ctx === null) return none;
        const definition = await definitionOf(ctx, remembered.workflow);
        if (typeof definition === 'string') return none;
        const input = definition?.inputs.find((entry) => entry.key === remembered.key);
        if (input === undefined) return none;
        if (typeof (await checkFile(remembered.path, input.extensions)) === 'string') return none;
        const dataUrl = await render(remembered.path);
        return dataUrl === null ? none : { ok: true, dataUrl };
      } catch {
        return none;
      }
    },

    openWorkflowInput: async (id, mode): Promise<WorkflowActionAnswer> => {
      if (mode !== 'preview' && mode !== 'system') return refusedAction(tx('dialog.workflow.notOpenMode'));
      const remembered = typeof id === 'string' ? files.get(id) : undefined;
      if (remembered === undefined) return refusedAction(tx('dialog.workflow.fileGone'));
      try {
        const ctx = await deps.context();
        if (ctx === null) return refusedAction(noCli().message);
        const definition = await definitionOf(ctx, remembered.workflow);
        if (typeof definition === 'string') return refusedAction(definition);
        const input = definition?.inputs.find((entry) => entry.key === remembered.key);
        if (input === undefined) return refusedAction(tx('dialog.workflow.fileNotInput'));
        // Checked again now: the file may have been replaced since it was chosen.
        const size = await checkFile(remembered.path, input.extensions);
        if (typeof size === 'string') return refusedAction(size);
        const { value: real, denied } = await settle(realpath(remembered.path));
        if (real === null) return refusedAction(tx(denied ? 'dialog.workflow.open.denied' : 'dialog.workflow.open.notFound', { name: remembered.name }));
        // Everything below is judged on the file that will actually be opened, not on the name
        // that was picked: `brief.pdf` may be a link to a script, and the operating system runs
        // a file by what it is. So the real name must be accepted by the input too, and must be a
        // kind this app knows (`openResolved`); an input that accepts anything does not get to open anything.
        const realCheck = await checkFile(real, input.extensions);
        if (typeof realCheck === 'string') return refusedAction(tx('dialog.workflow.open.notOpened', { name: remembered.name }));
        return await openResolved(real, remembered.name, mode);
      } catch (error) {
        return refusedAction(error instanceof Error ? error.message : String(error));
      }
    },

    // The tools on this machine, for a folder this flow's own picker handed back. `detectProject`
    // answers the same question for the bind flow and checks that flow's folders, not these.
    workflowDetect: async (projectPath) => {
      // No folder asks for the machine's AI tools alone: a standalone tool run has none to name (ADR-0092).
      const folder = projectPath === null ? undefined : toolFolderOf(projectPath);
      if (folder === null) return refusedResult('detect', tx('dialog.workflow.notOffered'));
      const ctx = await deps.context();
      if (ctx === null) return noCli();
      return detect(ctx, folder ?? ctx.cwd);
    },

    workflowPreflight: async (raw) => {
      const request = parseWorkflowRequest(raw, true);
      if (typeof request === 'string') return refusedResult('workflow preflight', request);
      const folder = pickedFolderOf(request.path);
      if (folder === null) return refusedResult('workflow preflight', tx('dialog.workflow.notOffered'));
      const ctx = await deps.context();
      if (ctx === null) return noCli();
      const invocation = await invocationFor(ctx, request, folder);
      if (typeof invocation === 'string') return refusedResult('workflow preflight', invocation);
      return workflowPreflight(ctx, invocation);
    },

    workflowStart: async (raw): Promise<WorkflowStartAnswer> => {
      const request = parseWorkflowRequest(raw);
      if (typeof request === 'string') return { started: false, message: request };
      const folder = pickedFolderOf(request.path);
      if (folder === null) return { started: false, message: tx('dialog.workflow.notOffered') };
      if (deps.supervisor.isRunning(folder))
        return {
          started: false,
          message: tx('dialog.workflow.runInProgress'),
        };
      const ctx = await deps.gatedContext('workflow run');
      if (ctx === null)
        return {
          started: false,
          message: tx('dialog.workflow.runWithheld'),
        };
      const invocation = await invocationFor(ctx, request, folder);
      if (typeof invocation === 'string') return { started: false, message: invocation };
      return startRun(folder, invocation, ctx);
    },

    toolPreflight: async (raw) => {
      const request = parseToolRequest(raw, true);
      if (typeof request === 'string') return refusedResult('workflow preflight', request);
      const folder = request.destination === 'project' ? toolFolderOf(request.path) : null;
      if (request.destination === 'project' && folder === null) return refusedResult('workflow preflight', tx('dialog.workflow.notOffered'));
      const ctx = await deps.context();
      if (ctx === null) return noCli();
      const unlisted = await toolListed(ctx, request.workflow);
      if (unlisted !== null) return refusedResult('workflow preflight', unlisted);
      const invocation = await toolInvocationFor(ctx, request, folder);
      if (typeof invocation === 'string') return refusedResult('workflow preflight', invocation);
      return workflowPreflight(ctx, invocation);
    },

    toolStart: async (raw, owner): Promise<WorkflowStartAnswer> => {
      const request = parseToolRequest(raw);
      if (typeof request === 'string') return { started: false, message: request };
      const folder = request.destination === 'project' ? toolFolderOf(request.path) : null;
      if (request.destination === 'project') {
        if (folder === null) return { started: false, message: tx('dialog.workflow.notOffered') };
        // Busy without `queueIfBusy` is a refusal; with it, the project's busy state is what queues the run below.
        if (request.queueIfBusy !== true && deps.supervisor.isRunning(folder)) return { started: false, message: tx('dialog.workflow.runInProgress') };
      }
      const read = await deps.context();
      if (read === null) return { started: false, message: noCli().message };
      const unlisted = await toolListed(read, request.workflow);
      if (unlisted !== null) return { started: false, message: unlisted };
      const ctx = await deps.gatedContext('workflow run');
      if (ctx === null) return { started: false, message: tx('dialog.workflow.runWithheld') };
      const invocation = await toolInvocationFor(ctx, request, folder);
      if (typeof invocation === 'string') return { started: false, message: invocation };
      const unusable = await answersProblem(ctx, request.workflow, request.answers);
      if (unusable !== null) return { started: false, message: unusable };
      if (folder === null) return (await notReady(ctx, invocation, '')) ?? startStandaloneRun(invocation, ctx, request.answers, owner);
      // The queue path asks its own preflight, so it is asked once on either path.
      const answered = request.queueIfBusy === true ? await queueWhenBusy(ctx, request, invocation, folder) : await notReady(ctx, invocation, folder);
      if (answered !== null) return answered;
      const started = await startRun(folder, invocation, ctx, undefined, request.answers);
      if (started.started) recordRunFolder(folder, request.workflow, 'project');
      return started;
    },

    // The tool's pre-run check (ADR-0120): one read-only `workflow clarify` child, answered when its `clarify-end` line arrives.
    toolClarify: async (raw, owner): Promise<ToolClarifyOutcome> => {
      // Refusals before the check is taken on keep no log.
      const refuse = (message: string): ToolClarifyOutcome => ({ status: 'failed', message, signin: null });
      const checkId = isRecord(raw) ? raw['checkId'] : undefined;
      if (typeof checkId !== 'string' || !CLARIFY_CHECK_ID.test(checkId) || checks.has(checkId)) return refuse(tx('dialog.clarify.badRequest'));
      if (checks.size >= CLARIFY_CHECK_LIMIT) return refuse(tx('dialog.clarify.tooMany'));
      const request = parseToolRequest(raw);
      if (typeof request === 'string') return refuse(request);
      const folder = request.destination === 'project' ? toolFolderOf(request.path) : null;
      if (request.destination === 'project' && folder === null) return refuse(tx('dialog.workflow.notOffered'));
      // Reserved before the first await: a cancel that arrives while the CLI is being found still reaches this check.
      const entry: { handle: StreamHandle | null; cancelled: boolean; readonly owner: number | undefined } = { handle: null, cancelled: false, owner };
      checks.set(checkId, entry);
      const journal: CheckJournal = {
        ...newJournal(now(), { workflow: request.workflow, provider: request.provider, inputs: [], options: request.options }),
        path: folder,
        answers: (request.answers?.items ?? []).map((item) => ({ question: item.question, answer: item.answer })),
        status: 'failed',
        message: '',
        explanation: null,
      };
      keepLog(checkId, { owner, workflow: request.workflow, compose: (environment) => buildCheckLog(journal, environment) });
      const answered = (outcome: ToolClarifyOutcome): ToolClarifyOutcome => {
        journal.endedAt = now();
        journal.status = outcome.status;
        if (outcome.status === 'failed') {
          journal.message = outcome.message;
          journal.explanation = outcome.answer ?? null;
          return { ...outcome, logId: checkId };
        }
        return outcome;
      };
      const fail = (message: string): ToolClarifyOutcome => answered({ status: 'failed', message, signin: null });
      let file: string | null = null;
      try {
        const read = await deps.context();
        if (read === null) return fail(noCli().message);
        if (await lacks(read, 'clarify')) return fail(tx('dialog.clarify.unsupported'));
        const unlisted = await toolListed(read, request.workflow);
        if (unlisted !== null) return fail(unlisted);
        // `compat.MUTATING` (ADR-0120 § 11): the check binds a throwaway workspace, so a client the gate withheld degrades
        // to a refused check instead of triggering those writes.
        const ctx = await deps.gatedContext('workflow clarify');
        if (ctx === null) return fail(tx('dialog.clarify.withheld'));
        const invocation = await toolInvocationFor(ctx, request, folder);
        if (typeof invocation === 'string') return fail(invocation);
        journal.launch = launchOf(invocation);
        const unusable = await answersProblem(ctx, request.workflow, request.answers);
        if (unusable !== null) return fail(unusable);
        try {
          file = await answersFileOf(request.answers);
        } catch {
          return fail(tx('dialog.clarify.answersFile'));
        }
        if (entry.cancelled) return answered({ status: 'cancelled' });
        const handed = file === null ? invocation : { ...invocation, answersFile: file };
        return await new Promise<ToolClarifyOutcome>((done) => {
          let ended: Extract<ClarifyEvent, { event: 'clarify-end' }> | null = null;
          let unreadable = false;
          const spawned = startWorkflowClarify(ctx, handed, {
            onEvent: (event) => {
              if (file !== null) void removeAnswersFile(file);
              if (event.event === 'activity') {
                journalLine(journal, { at: now(), level: event.level ?? 'info', step: null, message: event.message, ...(event.detail !== undefined ? { detail: event.detail } : {}) });
                deps.emitClarify?.({ checkId, message: event.message }, owner);
              } else if (event.event === 'clarify-end') ended = event;
            },
            onInvalid: () => {
              unreadable = true;
            },
            onEnd: (end, refusal) => {
              if (file !== null) void removeAnswersFile(file);
              keepExit(journal, end);
              done(answered(clarifyOutcome(ended, unreadable, entry.cancelled, end, refusal)));
            },
          });
          if (typeof spawned === 'string') {
            done(fail(spawned));
            return;
          }
          entry.handle = spawned;
          if (entry.cancelled) spawned.stop('cancel');
        });
      } catch (error) {
        return fail(String(error));
      } finally {
        checks.delete(checkId);
        // Awaited, so the outcome never resolves while the answers file is still on disk (ADR-0120: gone by then).
        if (file !== null) await removeAnswersFile(file);
      }
    },

    toolClarifyCancel: (checkId, owner): Promise<void> => {
      const entry = typeof checkId === 'string' ? checks.get(checkId) : undefined;
      if (entry !== undefined && entry.owner === owner) {
        entry.cancelled = true;
        entry.handle?.stop('cancel');
      }
      return Promise.resolve();
    },

    cancelClarifyChecksOf: (owner): void => {
      for (const entry of checks.values()) {
        if (entry.owner !== owner) continue;
        entry.cancelled = true;
        entry.handle?.stop('cancel');
      }
    },

    stopClarifyChecks: (): void => {
      for (const entry of checks.values()) {
        entry.cancelled = true;
        entry.handle?.stop('app-quit');
      }
    },

    // The results of a finished standalone run, written where the user chooses. Main hands the CLI
    // the dialog's answer and touches no file itself (ADR-0092).
    saveToolResults: async (projectPath, workflowName): Promise<WorkflowSaveAnswer> => {
      const refuse = (message: string): WorkflowSaveAnswer => ({ saved: false, cancelled: false, message });
      const run = runFolderOf(projectPath);
      if (run === null) return refuse(tx('dialog.workflow.notOffered'));
      if (workflowName !== run.tool) return refuse(tx('dialog.workflow.notWorkflow'));
      const written = deps.supervisor.snapshot(run.folder)?.end?.written;
      if (written !== undefined && written.length === 0) return refuse(tx('dialog.workflow.noResults'));
      if (saving.has(run.folder)) return refuse(tx('dialog.workflow.saveBusy'));
      saving.add(run.folder);
      try {
        const chosen = await deps.showSaveDialog({
          title: tx('dialog.workflow.saveResultsZip'),
          defaultName: `${run.tool}-${basename(run.folder)}.zip`,
          filters: [{ name: tx('dialog.workflow.zipArchive'), extensions: ['zip'] }],
        });
        if (chosen.canceled || chosen.filePath === undefined || chosen.filePath === '') return { saved: false, cancelled: true };
        const ctx = await deps.context();
        if (ctx === null) return refuse(noCli().message);
        const exported = await workflowExportWritten(ctx, { path: run.folder, workflow: run.tool, to: chosen.filePath });
        return exported.ok ? { saved: true } : refuse(exportFailure(exported));
      } catch {
        return refuse(tx('dialog.workflow.notSaved'));
      } finally {
        saving.delete(run.folder);
      }
    },

    saveRunLog: async (projectPath, workflowName, runIdRaw): Promise<WorkflowSaveAnswer> => {
      const refuse = (message: string): WorkflowSaveAnswer => ({ saved: false, cancelled: false, message });
      const folder = folderOf(projectPath);
      if (folder === null) return refuse(tx('dialog.workflow.notOffered'));
      const name = workflowFlagOf(workflowName);
      if (name === false) return refuse(tx('dialog.workflow.notWorkflow'));
      const runId = runIdOf(runIdRaw);
      if (runId === false) return refuse(tx('dialog.runs.badRun'));
      const held = deps.supervisor.snapshot(folder);
      const snapshot = held !== null && (runId === undefined ? held.run_id === null : held.run_id === runId) ? held : null;
      let record: Record<string, unknown> | null = null;
      // A run with no id never started: any record the folder keeps is an earlier run's.
      const ctx = runId === undefined ? null : await deps.context();
      if (ctx !== null && runId !== undefined) {
        const definition = name === undefined ? null : await definitionOf(ctx, name);
        const tool = runFolderOf(folder)?.tool ?? (typeof definition === 'object' && definition?.kind === 'tool' ? name : undefined);
        const byRef = !(await lacks(ctx, 'run-ref'));
        const status = await workflowStatusDocument(ctx, folder, tool, byRef ? runId : undefined);
        const stored = status.ok ? status.data['run'] : null;
        if (isRecord(stored) && stored['run_id'] === runId) record = stored;
      }
      if (snapshot === null && record === null) return refuse(tx('dialog.workflow.noLog'));
      const journal = snapshot === null ? null : deps.supervisor.journal(folder);
      const source = { path: folder, standalone: snapshot?.destination === 'standalone' || runFolderOf(folder) !== null, snapshot, journal, record };
      return writeLog(snapshot?.workflow ?? name ?? journal?.launch?.workflow ?? 'run', buildRunLog(source, await logEnvironment()));
    },

    saveCheckLog: async (checkId, owner): Promise<WorkflowSaveAnswer> => {
      const kept = typeof checkId === 'string' ? keptLogs.get(checkId) : undefined;
      if (kept === undefined || kept.owner !== owner) return { saved: false, cancelled: false, message: tx('dialog.workflow.noLog') };
      return writeLog(kept.workflow, kept.compose(await logEnvironment()));
    },

    revealToolFolder: async (projectPath): Promise<WorkflowActionAnswer> => {
      const run = runFolderOf(projectPath);
      if (run === null) return refusedAction(tx('dialog.workflow.notOffered'));
      const { value: real, denied } = await settle(realpath(run.folder));
      if (real === null) return refusedAction(tx(denied ? 'dialog.folderDenied' : 'dialog.folderNotOnDisk'));
      const { value: info, denied: infoDenied } = await settle(stat(real));
      if (!info?.isDirectory()) return refusedAction(tx(infoDenied ? 'dialog.folderDenied' : 'dialog.folderNotOnDisk'));
      deps.showItemInFolder(real);
      return { ok: true };
    },

    workflowResume: async (projectPath, workflowName, runIdRaw): Promise<WorkflowStartAnswer> => {
      const folder = folderOf(projectPath);
      if (folder === null) return { started: false, message: tx('dialog.workflow.notOffered') };
      const name = workflowFlagOf(workflowName);
      if (name === false) return { started: false, message: tx('dialog.workflow.notWorkflow') };
      const runId = runIdOf(runIdRaw);
      if (runId === false) return { started: false, message: tx('dialog.runs.badRun') };
      if (deps.supervisor.isRunning(folder))
        return {
          started: false,
          message: tx('dialog.workflow.runInProgress'),
        };
      // A standalone tool run is never resumed from the app: it is run again, in a new folder (spec S20).
      if ((runFolders.get(folder) ?? historyFolders.get(folder))?.destination === 'standalone') return { started: false, message: tx('dialog.workflow.noEarlierRun') };
      const read = await deps.context();
      if (read === null) return { started: false, message: noCli().message };
      // The run list and detail name project workflows as well as tools, so the CLI's definitions say which this is.
      // A tool that ran in a project keeps its own record; otherwise the project's own record is read.
      let tool: string | undefined;
      if (name !== undefined) {
        const definition = await definitionOf(read, name);
        if (typeof definition === 'string') return { started: false, message: definition };
        if (definition === null) return { started: false, message: tx('dialog.workflow.notListed') };
        if (definition.kind === 'tool') tool = name;
      }
      const status = await workflowStatus(read, folder, tool);
      if (!status.ok) return { started: false, message: status.message };
      const record = status.data.run;
      if (record === null)
        return {
          started: false,
          message: tx('dialog.workflow.noEarlierRun'),
        };
      // One current record per project and per tool, while the history lists past runs too: an older row must not continue a newer run.
      if (runId !== undefined && record.run_id !== runId) return { started: false, message: tx('dialog.workflow.runReplaced') };
      // The project keeps one record: one of another workflow is not the run that was asked for.
      if (name !== undefined && record.workflow !== name)
        return {
          started: false,
          message: tx('dialog.workflow.noEarlierRun'),
        };
      // For a completed run `--resume` starts a new one instead of refusing, so a stale row stops here.
      if (runId !== undefined && !record.resumable && record.resumableUnreported !== true) return { started: false, message: tx('dialog.workflow.notResumable') };
      if (record.provider === null || (tool === undefined && record.repository === null))
        return {
          started: false,
          message: tx('dialog.workflow.noProvider'),
        };
      const ctx = await deps.gatedContext('workflow run');
      if (ctx === null)
        return {
          started: false,
          message: tx('dialog.workflow.runWithheld'),
        };
      if (tool !== undefined) {
        const resume: WorkflowInvocation = { workflow: record.workflow, path: folder, provider: record.provider, inputs: [], resume: true };
        // The resumed run keeps its recorded files (`skip_inputs`); preflight has no such switch and would ask for them again.
        const refused = await notReady(ctx, resume, folder, (check) => check.id.startsWith('input:'));
        if (refused !== null) return refused;
        return startRun(folder, resume, ctx, record.label ?? undefined, undefined, { runId: record.run_id, workflow: record.workflow });
      }
      return startRun(
        folder,
        {
          workflow: record.workflow,
          path: folder,
          provider: record.provider,
          repository: record.repository as string,
          ...(record.visibility !== null ? { visibility: record.visibility } : {}),
          inputs: [],
          resume: true,
        },
        ctx,
        record.label ?? undefined,
        undefined,
        { runId: record.run_id, workflow: record.workflow },
      );
    },

    workflowStop: (projectPath) => {
      const folder = folderOf(projectPath);
      if (folder === null) return Promise.resolve(refusedAction(tx('dialog.workflow.notOffered')));
      // Saying "stopping" when nothing runs would leave the user waiting for an end that never comes.
      if (!deps.supervisor.stop(folder)) return Promise.resolve(refusedAction(tx('dialog.workflow.noRunToStop')));
      return Promise.resolve({ ok: true });
    },

    workflowAnswer: async (projectPath, step, choice, notes): Promise<WorkflowActionAnswer> => {
      const folder = folderOf(projectPath);
      if (folder === null) return refusedAction(tx('dialog.workflow.notOffered'));
      if (typeof step !== 'string' || typeof choice !== 'string' || typeof notes !== 'string') return refusedAction(tx('dialog.workflow.notAnswer'));
      // The CLI refuses an answer while a run is live; saying so here spares a spawn and words it for the screen.
      if (deps.supervisor.isRunning(folder)) return refusedAction(tx('dialog.workflow.stopFirst'));
      const ctx = await deps.gatedContext('workflow answer');
      if (ctx === null) return refusedAction(tx('dialog.workflow.answerWithheld'));
      const answered = await workflowAnswer(ctx, { path: folder, step, choice, notes });
      return answered.ok ? { ok: true } : refusedAction(answered.message);
    },

    workflowSnapshot: (projectPath) => {
      const folder = folderOf(projectPath);
      return Promise.resolve(folder === null ? null : deps.supervisor.snapshot(folder));
    },

    workflowRuns: async () => {
      const ctx = await deps.context();
      if (ctx === null) return noCli();
      const result = await workflowRuns(ctx);
      // The CLI's own registry named these folders. A resumable run's becomes one the calls on an
      // existing run accept; a new run still needs the dialog. The renderer never names a path itself.
      if (result.ok) for (const row of result.data.runs) if (row.resumable && isAbsolute(row.path)) listed.add(resolve(row.path));
      return result;
    },

    workflowStatus: async (projectPath, workflowName, runIdRaw) => {
      const folder = folderOf(projectPath);
      if (folder === null) return refusedResult('workflow status', tx('dialog.workflow.notOffered'));
      const workflow = workflowFlagOf(workflowName);
      if (workflow === false) return refusedResult('workflow status', tx('dialog.workflow.notWorkflow'));
      const runId = runIdOf(runIdRaw);
      if (runId === false) return refusedResult('workflow status', tx('dialog.runs.badRun'));
      const ctx = await deps.context();
      if (ctx === null) return noCli();
      if (runId !== undefined && (await lacks(ctx, 'run-ref'))) return refusedResult('workflow status', tx('dialog.runs.needsUpdate'));
      return workflowStatus(ctx, folder, workflow, runId);
    },

    workflowHistory: async (raw) => {
      const query = parseHistoryQuery(raw);
      if (typeof query === 'string') return refusedResult('workflow history', query);
      const ctx = await deps.context();
      if (ctx === null) return noCli();
      if (await lacks(ctx, 'history')) return refusedResult('workflow history', tx('dialog.runs.needsUpdate'));
      const result = await workflowHistory(ctx, query);
      if (result.ok) rememberHistory(result.data);
      return result;
    },

    workflowOutputs: async (projectPath) => {
      const ctx = await deps.context();
      if (ctx === null) return noCli();
      const project = await listedProjectOf(ctx, projectPath);
      if (project === null) return refusedResult('workflow outputs', tx('dialog.runs.notListedProject'));
      if (await lacks(ctx, 'outputs')) return refusedResult('workflow outputs', tx('dialog.runs.needsUpdate'));
      const result = await workflowOutputs(ctx, project.path);
      // The library then opens and reveals this project's documents through the calls on an existing run.
      if (result.ok) {
        known.add(project.path);
        trim(known);
        outputPaths.set(project.path, new Map(result.data.groups.flatMap((group) => group.items.map((item) => [item.path, item.exists] as const))));
        trim(outputPaths);
      }
      return result;
    },

    // What holds a listed project, for the intake's destination line. A project this app does not list, or no CLI, is not busy:
    // the start itself checks again and says why it refuses.
    workflowBusy: async (projectPath): Promise<WorkflowBusy> => {
      const ctx = await deps.context();
      if (ctx === null) return { busy: false };
      const project = await listedProjectOf(ctx, projectPath);
      if (project === null) return { busy: false };
      const held = deps.supervisor.busyWith(project.path);
      if (held !== null) return { busy: true, label: held.label, external: false };
      const tools = await toolDefinitionsFor(ctx);
      const probe = typeof tools === 'string' ? undefined : tools[0];
      if (probe === undefined) return { busy: false };
      // The lock is one check among the tool's own; any tool answers it the same way.
      const checked = await workflowPreflight(ctx, { workflow: probe.name, path: project.path, inputs: [], options: {} });
      const lockHeld = checked.ok && checked.data.checks.some((check) => check.id === 'idle' && !check.ok);
      return lockHeld ? { busy: true, label: null, external: true } : { busy: false };
    },

    workflowQueueList: () => Promise.resolve(queue.list()),

    workflowQueueRemove: (id) =>
      Promise.resolve(typeof id === 'string' && id !== '' && id.length <= 128 ? queue.remove(id) : refusedAction(tx('dialog.runs.queueUnknown'))),

    workflowQueueRetry: (id) =>
      typeof id === 'string' && id !== '' && id.length <= 128 ? queue.retry(id) : Promise.resolve(refusedAction(tx('dialog.runs.queueUnknown'))),

    workflowRunAgainInputs: async (raw): Promise<WorkflowRunAgainAnswer> => {
      const fail = (message: string): WorkflowRunAgainAnswer => ({ ok: false, message });
      if (!isRecord(raw)) return fail(tx('dialog.runs.badRun'));
      const folder = folderOf(raw['path']);
      if (folder === null) return fail(tx('dialog.workflow.notOffered'));
      const workflow = raw['workflow'];
      const runId = raw['runId'];
      if (typeof workflow !== 'string' || !WORKFLOW_NAME.test(workflow)) return fail(tx('dialog.workflow.notWorkflow'));
      if (typeof runId !== 'string' || !WORKFLOW_RUN_ID.test(runId)) return fail(tx('dialog.runs.badRun'));
      const ctx = await deps.context();
      if (ctx === null) return fail(noCli().message);
      // A Static site run is resumed, never run again: only a listed tool is offered here.
      if ((await toolListed(ctx, workflow)) !== null) return fail(tx('dialog.runs.runAgainProject'));
      if (await lacks(ctx, 'run-ref')) return fail(tx('dialog.runs.needsUpdate'));
      const status = await workflowStatus(ctx, folder, workflow, runId);
      if (!status.ok) return fail(status.message);
      const record = status.data.run;
      if (record === null) return fail(tx('dialog.workflow.noEarlierRun'));
      const remembered = historyRuns.get(runId);
      const destination = remembered?.destination ?? (runFolders.get(folder) ?? historyFolders.get(folder))?.destination ?? null;
      if (destination === null) return fail(tx('dialog.runs.runAgainUnknown'));
      let projectId: string | null = null;
      if (destination === 'project') {
        projectId = remembered?.projectId ?? (await listedProjectOf(ctx, folder))?.projectId ?? null;
        if (projectId === null) return fail(tx('dialog.runs.notListedProject'));
      }
      const definition = await definitionOf(ctx, workflow);
      if (typeof definition === 'string') return fail(definition);
      if (definition === null) return fail(tx('dialog.workflow.notListed'));
      const intakeRoot = await intakeRootOf(folder, record.inputs_dir);
      const rerun: WorkflowRunAgainFile[] = [];
      let count = 0;
      let total = 0;
      for (const [key, relatives] of Object.entries(record.inputs ?? {})) {
        const input = definition.inputs.find((entry) => entry.key === key);
        for (const relativePath of relatives) {
          const name = basename(relativePath);
          const gone: WorkflowRunAgainFile = { key, name, id: null, missing: true };
          // Only a copy under the intake directory the CLI named is registered: whatever the record says that resolves
          // elsewhere, or does not resolve, is a file that is gone.
          const real = intakeRoot === null || input === undefined || isAbsolute(relativePath) ? null : await realpath(resolve(folder, relativePath)).catch(() => null);
          if (real === null || intakeRoot === null || input === undefined || !insideFolder(intakeRoot, real)) {
            rerun.push(gone);
            continue;
          }
          const size = await checkFile(real, input.extensions);
          if (typeof size === 'string' || count >= WORKFLOW_INPUT_LIMITS.maxFiles || total + size > WORKFLOW_INPUT_LIMITS.maxTotalBytes) {
            rerun.push(gone);
            continue;
          }
          count += 1;
          total += size;
          rerun.push({ key, name, id: remember({ path: real, name, workflow, key }), missing: false });
        }
      }
      const options: Record<string, string> = {};
      for (const [key, value] of Object.entries(record.options)) if (WORKFLOW_OPTION_KEY.test(key) && WORKFLOW_OPTION_VALUE.test(value)) options[key] = value;
      const provider = PROVIDERS.includes(record.provider as Provider) ? (record.provider as Provider) : null;
      // The earlier run's questions, for the intake to show again (ADR-0120); the CLI bounded each one and the step is the id's prefix.
      const clarification = (record.clarification?.items ?? []).map((item) => ({
        id: item.id,
        step: item.id.slice(0, item.id.indexOf('.')),
        question: item.question,
        recommended: item.recommended ?? null,
        answer: item.source === 'answered' && item.answer !== null ? item.answer : '',
      }));
      return { ok: true, workflow, destination, projectId, provider, options, files: rerun, ...(clarification.length > 0 ? { clarification } : {}) };
    },

    workflowArtifact: async (projectPath, step, workflowName, runIdRaw) => {
      const folder = folderOf(projectPath);
      if (folder === null) return refusedResult('workflow artifact', tx('dialog.workflow.notOffered'));
      if (typeof step !== 'string' || !WORKFLOW_STEP_ID.test(step)) return refusedResult('workflow artifact', tx('dialog.workflow.notStep'));
      const workflow = workflowFlagOf(workflowName);
      if (workflow === false) return refusedResult('workflow artifact', tx('dialog.workflow.notWorkflow'));
      const runId = runIdOf(runIdRaw);
      if (runId === false) return refusedResult('workflow artifact', tx('dialog.runs.badRun'));
      const ctx = await deps.context();
      if (ctx === null) return noCli();
      if (runId !== undefined && (await lacks(ctx, 'run-ref'))) return refusedResult('workflow artifact', tx('dialog.runs.needsUpdate'));
      return workflowArtifacts(ctx, folder, step, workflow, runId);
    },

    revealWorkflowArtifact: async (projectPath, step, key, workflow, runId) => {
      const found = await artifactOf(projectPath, step, key, workflow, false, runId);
      if (typeof found === 'string') return refusedAction(found);
      const checked = await artifactPathProblem(found.folder, found.artifact.path, true);
      if (!checked.ok) return refusedAction(checked.message);
      deps.showItemInFolder(checked.path);
      return { ok: true };
    },

    openWorkflowArtifact: async (projectPath, step, key, workflow, runId) => {
      const found = await artifactOf(projectPath, step, key, workflow, false, runId);
      if (typeof found === 'string') return refusedAction(found);
      const checked = await artifactPathProblem(found.folder, found.artifact.path);
      if (!checked.ok) return refusedAction(checked.message);
      // A page an unattended session wrote never goes to the user's browser; only HTML is previewed.
      if (extname(checked.path).toLowerCase() !== '.html')
        return refusedAction(tx('dialog.workflow.htmlOnly'));
      const { value: root, denied } = await settle(realpath(found.folder));
      if (root === null) return refusedAction(tx(denied ? 'dialog.folderDenied' : 'dialog.folderNotOnDisk'));
      deps.openPreview(checked.path, root);
      return { ok: true };
    },

    copyWorkflowArtifact: async (projectPath, step, key, workflow) => {
      const found = await artifactOf(projectPath, step, key, workflow);
      if (typeof found === 'string') return refusedAction(found);
      if (found.artifact.content === null) return refusedAction(tx('dialog.workflow.documentTooLarge'));
      await deps.writeClipboard(found.artifact.content);
      return { ok: true };
    },

    workflowArtifactPreview: async (projectPath, step, key, file, workflow, runId): Promise<WorkflowInputPreview> => {
      const none: WorkflowInputPreview = { ok: false };
      try {
        // The listing, the checks and the render all happen in one slot, so a burst cannot start a flood of processes.
        const answer = await thumbnailSlot(async (): Promise<WorkflowInputPreview> => {
          const found = await kitOf(projectPath, step, key, file ?? null, workflow, true, runId);
          if (typeof found === 'string' || found.entry === null || found.entry.kind !== 'image') return none;
          const checked = await artifactFileProblem(found.folder, found.entry.path, WORKFLOW_IMAGE_EXTENSIONS);
          if (!checked.ok) return none;
          const dataUrl = await encodeThumbnail(checked.path);
          return dataUrl === null ? none : { ok: true, dataUrl };
        });
        return answer === QUEUE_FULL ? none : answer;
      } catch {
        return none;
      }
    },

    saveWorkflowArtifactFile: (projectPath, step, key, file, workflow) => save(projectPath, step, key, file ?? null, false, workflow),

    saveWorkflowArtifactZip: (projectPath, step, key, workflow) => save(projectPath, step, key, undefined, true, workflow),
  };
}

export function registerWorkflowIpc(deps: WorkflowIpcDeps): WorkflowHandlers {
  const handlers = createWorkflowHandlers(deps);
  const handle = (channel: string, listener: Parameters<typeof trustedHandler>[1]): void =>
    ipcMain.handle(channel, trustedHandler(deps.trustedRenderer, (...args) => withMutationReservation(deps.enterMutation, () => listener(...args), channel === CHANNELS.workflowAnswer || channel === CHANNELS.workflowStop)));
  handle(CHANNELS.workflowList, (_event, kind: unknown) => handlers.workflowList(kind));
  handle(CHANNELS.chooseWorkflowFolder, () => handlers.chooseWorkflowFolder());
  handle(CHANNELS.offerWorkflowProject, (_event, projectId: unknown) => handlers.offerWorkflowProject(projectId));
  handle(CHANNELS.chooseWorkflowInputs, (_event, workflow: unknown, key: unknown) => handlers.chooseWorkflowInputs(workflow, key));
  handle(CHANNELS.workflowInputPreview, (_event, id: unknown) => handlers.workflowInputPreview(id));
  handle(CHANNELS.openWorkflowInput, (_event, id: unknown, mode: unknown) => handlers.openWorkflowInput(id, mode));
  handle(CHANNELS.workflowDetect, (_event, path: unknown) => handlers.workflowDetect(path));
  handle(CHANNELS.workflowPreflight, (_event, request: unknown) => handlers.workflowPreflight(request));
  handle(CHANNELS.workflowStart, (_event, request: unknown) => handlers.workflowStart(request));
  handle(CHANNELS.toolPreflight, (_event, request: unknown) => handlers.toolPreflight(request));
  handle(CHANNELS.toolStart, (event: IpcMainInvokeEvent, request: unknown) => handlers.toolStart(request, event.sender.id));
  const watched = new WeakSet<object>();
  handle(CHANNELS.toolClarify, (event: IpcMainInvokeEvent, request: unknown) => {
    watchClarifyOwner(event.sender, handlers.cancelClarifyChecksOf, watched);
    return handlers.toolClarify(request, event.sender.id);
  });
  handle(CHANNELS.toolClarifyCancel, (event: IpcMainInvokeEvent, checkId: unknown) => handlers.toolClarifyCancel(checkId, event.sender.id));
  handle(CHANNELS.saveRunLog, (_event, path: unknown, workflow: unknown, runId: unknown) => handlers.saveRunLog(path, workflow, runId));
  handle(CHANNELS.saveCheckLog, (event: IpcMainInvokeEvent, checkId: unknown) => handlers.saveCheckLog(checkId, event.sender.id));
  handle(CHANNELS.saveToolResults, (_event, path: unknown, workflow: unknown) => handlers.saveToolResults(path, workflow));
  handle(CHANNELS.revealToolFolder, (_event, path: unknown) => handlers.revealToolFolder(path));
  handle(CHANNELS.workflowResume, (_event, path: unknown, workflow: unknown, runId: unknown) => handlers.workflowResume(path, workflow, runId));
  handle(CHANNELS.workflowStop, (_event, path: unknown) => handlers.workflowStop(path));
  handle(CHANNELS.workflowAnswer, (_event, path: unknown, step: unknown, choice: unknown, notes: unknown) =>
    handlers.workflowAnswer(path, step, choice, notes),
  );
  handle(CHANNELS.workflowSnapshot, (_event, path: unknown) => handlers.workflowSnapshot(path));
  handle(CHANNELS.workflowStatus, (_event, path: unknown, workflow: unknown, runId: unknown) => handlers.workflowStatus(path, workflow, runId));
  handle(CHANNELS.workflowRuns, () => handlers.workflowRuns());
  handle(CHANNELS.workflowHistory, (_event, query: unknown) => handlers.workflowHistory(query));
  handle(CHANNELS.workflowOutputs, (_event, path: unknown) => handlers.workflowOutputs(path));
  handle(CHANNELS.workflowBusy, (_event, path: unknown) => handlers.workflowBusy(path));
  handle(CHANNELS.workflowOutputFile, (_event, path: unknown, file: unknown) => handlers.workflowOutputFile(path, file));
  handle(CHANNELS.openWorkflowOutput, (_event, id: unknown, mode: unknown) => handlers.openWorkflowOutput(id, mode));
  handle(CHANNELS.workflowOutputPreview, (_event, path: unknown, file: unknown) => handlers.workflowOutputPreview(path, file));
  handle(CHANNELS.revealWorkflowOutput, (_event, path: unknown, file: unknown) => handlers.revealWorkflowOutput(path, file));
  handle(CHANNELS.workflowRunAgainInputs, (_event, ref: unknown) => handlers.workflowRunAgainInputs(ref));
  handle(CHANNELS.workflowQueueList, () => handlers.workflowQueueList());
  handle(CHANNELS.workflowQueueRemove, (_event, id: unknown) => handlers.workflowQueueRemove(id));
  handle(CHANNELS.workflowQueueRetry, (_event, id: unknown) => handlers.workflowQueueRetry(id));
  handle(CHANNELS.workflowArtifact, (_event, path: unknown, step: unknown, workflow: unknown, runId: unknown) =>
    handlers.workflowArtifact(path, step, workflow, runId),
  );
  handle(CHANNELS.revealWorkflowArtifact, (_event, path: unknown, step: unknown, key: unknown, workflow: unknown, runId: unknown) =>
    handlers.revealWorkflowArtifact(path, step, key, workflow, runId),
  );
  handle(CHANNELS.openWorkflowArtifact, (_event, path: unknown, step: unknown, key: unknown, workflow: unknown, runId: unknown) =>
    handlers.openWorkflowArtifact(path, step, key, workflow, runId),
  );
  handle(CHANNELS.copyWorkflowArtifact, (_event, path: unknown, step: unknown, key: unknown, workflow: unknown) =>
    handlers.copyWorkflowArtifact(path, step, key, workflow),
  );
  handle(CHANNELS.workflowArtifactPreview, (_event, path: unknown, step: unknown, key: unknown, file: unknown, workflow: unknown, runId: unknown) =>
    handlers.workflowArtifactPreview(path, step, key, file, workflow, runId),
  );
  handle(CHANNELS.saveWorkflowArtifactFile, (_event, path: unknown, step: unknown, key: unknown, file: unknown, workflow: unknown) =>
    handlers.saveWorkflowArtifactFile(path, step, key, file, workflow),
  );
  handle(CHANNELS.saveWorkflowArtifactZip, (_event, path: unknown, step: unknown, key: unknown, workflow: unknown) =>
    handlers.saveWorkflowArtifactZip(path, step, key, workflow),
  );
  return handlers;
}
