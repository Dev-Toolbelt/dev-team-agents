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
import { lstat, realpath, stat } from 'node:fs/promises';
import { basename, extname, isAbsolute, relative, resolve, sep } from 'node:path';

import { ipcMain } from 'electron';

import { currentMainTranslator } from './mainTranslator.js';
import type { Translate } from '../shared/i18n/index.js';

import {
  startWorkflowRun,
  workflowArtifacts,
  workflowExport,
  workflowExportWritten,
  workflowList,
  workflowAnswer,
  workflowPreflight,
  workflowStatus,
  workflowRuns,
  WORKFLOW_INPUT_KEY,
  WORKFLOW_NAME,
  WORKFLOW_OPTION_KEY,
  WORKFLOW_OPTION_VALUE,
  WORKFLOW_REPOSITORY,
  WORKFLOW_STEP_ID,
  isPlainFileName,
  type WorkflowInvocation,
} from '../cli/workflowOperations.js';
import { detect } from '../cli/onboardingOperations.js';
import { listProjects, type CliContext } from '../cli/operations.js';
import {
  CHANNELS,
  WORKFLOW_INPUT_LIMITS,
  isBindMode,
  type DetectReport,
  type DirectoryChoice,
  type OperationResult,
  type ToolPreflightRequest,
  type ToolDestination,
  type ToolRequest,
  type WorkflowActionAnswer,
  type WorkflowArtifactFile,
  type WorkflowArtifacts,
  type WorkflowDefinition,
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
import { filePreviewKind, kindOfName, wantsThumbnail, type FilePreviewKind } from '../shared/fileKinds.js';
import { PROVIDERS, type Provider } from '../shared/providers.js';
import { trustedHandler, type RendererTarget } from './security.js';
import type { WorkflowSupervisor } from './workflowSupervisor.js';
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
  readonly context: () => Promise<CliContext | null>;
  /** `context()` for a command in `compat.MUTATING`, or `null` when it must not run ungated. */
  readonly gatedContext: (command: string) => Promise<CliContext | null>;
  readonly supervisor: WorkflowSupervisor;
  readonly showOpenDialog: (options: OpenDialogOptions) => Promise<{
    readonly canceled: boolean;
    readonly filePaths: readonly string[];
  }>;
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
  if (typeof workflow !== 'string' || !WORKFLOW_NAME.test(workflow)) return tx('dialog.workflow.request.name');
  if (destination !== 'project' && destination !== 'standalone') return tx('dialog.workflow.request.object');
  // The path is read for a project only: a standalone run's folder is the CLI's to make, so whatever arrives is dropped.
  if (destination === 'project' && typeof path !== 'string') return tx('dialog.workflow.request.path');
  const noProvider = partial && provider === null;
  if (!noProvider && !PROVIDERS.includes(provider as Provider)) return tx('dialog.workflow.request.provider');
  const chosen = parseInputsAndOptions(inputs, options);
  if (typeof chosen === 'string') return chosen;
  return {
    workflow,
    destination,
    ...(destination === 'project' ? { path: path as string } : {}),
    provider: noProvider ? null : (provider as Provider),
    inputs: chosen.inputs,
    options: chosen.options,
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
  const root = await realpath(projectPath).catch(() => null);
  const real = await realpath(resolve(projectPath, target)).catch(() => null);
  if (root === null || real === null) {
    return { ok: false, message: tx(rule.noun === 'document' ? 'dialog.workflow.documentNotFound' : 'dialog.workflow.fileNotFound') };
  }
  if (!insideFolder(root, real)) {
    return { ok: false, message: tx(rule.noun === 'document' ? 'dialog.workflow.documentOutside' : 'dialog.workflow.fileOutside') };
  }
  const info = await stat(real).catch(() => null);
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
  readonly toolStart: (request: unknown) => Promise<WorkflowStartAnswer>;
  readonly saveToolResults: (projectPath: unknown, workflow: unknown, as: unknown) => Promise<WorkflowSaveAnswer>;
  readonly revealToolFolder: (projectPath: unknown) => Promise<WorkflowActionAnswer>;
  readonly workflowResume: (projectPath: unknown) => Promise<WorkflowStartAnswer>;
  readonly workflowStop: (projectPath: unknown) => Promise<WorkflowActionAnswer>;
  readonly workflowAnswer: (projectPath: unknown, step: unknown, choice: unknown, notes: unknown) => Promise<WorkflowActionAnswer>;
  readonly workflowSnapshot: (projectPath: unknown) => Promise<WorkflowSnapshot | null>;
  readonly workflowStatus: (projectPath: unknown, workflow?: unknown) => Promise<OperationResult<WorkflowStatus>>;
  readonly workflowRuns: () => Promise<OperationResult<WorkflowRunRows>>;
  readonly workflowArtifact: (projectPath: unknown, step: unknown, workflow?: unknown) => Promise<OperationResult<WorkflowArtifacts>>;
  readonly revealWorkflowArtifact: (projectPath: unknown, step: unknown, key: unknown, workflow?: unknown) => Promise<WorkflowActionAnswer>;
  readonly openWorkflowArtifact: (projectPath: unknown, step: unknown, key: unknown, workflow?: unknown) => Promise<WorkflowActionAnswer>;
  readonly copyWorkflowArtifact: (projectPath: unknown, step: unknown, key: unknown, workflow?: unknown) => Promise<WorkflowActionAnswer>;
  readonly workflowArtifactPreview: (projectPath: unknown, step: unknown, key: unknown, file: unknown, workflow?: unknown) => Promise<WorkflowInputPreview>;
  readonly saveWorkflowArtifactFile: (projectPath: unknown, step: unknown, key: unknown, file: unknown, workflow?: unknown) => Promise<WorkflowSaveAnswer>;
  readonly saveWorkflowArtifactZip: (projectPath: unknown, step: unknown, key: unknown, workflow?: unknown) => Promise<WorkflowSaveAnswer>;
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
  const files = new Map<string, RememberedFile>();
  let definitions: readonly WorkflowDefinition[] | null = null;
  /** The last `workflow list --kind tool` answer: the only names `toolStart` and `toolPreflight` accept. */
  let toolDefinitions: readonly WorkflowDefinition[] | null = null;
  const thumbnailSlot = limiter(WORKFLOW_THUMBNAIL_CONCURRENCY, WORKFLOW_PREVIEW_MAX_QUEUED);
  const now = deps.now ?? Date.now;
  /** A step's artifact listing, shared by the previews of one gallery for a few seconds. Saves never read it. */
  const listings = new Map<string, { readonly at: number; readonly answer: ReturnType<typeof workflowArtifacts> }>();
  /** Folders with a save in progress: one dialog and one export at a time per project. */
  const saving = new Set<string>();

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
    typeof path === 'string' && path !== '' && (offered.has(resolve(path)) || listed.has(resolve(path)) || runFolders.has(resolve(path))) ? resolve(path) : null;
  /** A run folder main recorded from the CLI, with the tool that ran in it; nothing else passes. */
  const runFolderOf = (path: unknown): { readonly folder: string; readonly tool: string } | null => {
    if (typeof path !== 'string' || path === '') return null;
    const known = runFolders.get(resolve(path));
    return known === undefined || known.destination !== 'standalone' ? null : { folder: resolve(path), tool: known.tool };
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
    return definitions;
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
    const info = await stat(path).catch(() => null);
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
    };
  }

  /** The name of a tool in the last tool list, fetched when absent; otherwise why it is refused. */
  async function toolListed(ctx: CliContext, name: string): Promise<string | null> {
    const tools = await toolDefinitionsFor(ctx);
    if (typeof tools === 'string') return tools;
    return tools.some((entry) => entry.name === name) ? null : tx('dialog.workflow.notListed');
  }

  /** One listing per (folder, workflow, step) within the TTL; a failed answer is not kept. */
  function cachedListing(ctx: CliContext, folder: string, step: string, workflow?: string): ReturnType<typeof workflowArtifacts> {
    const id = `${folder}\0${workflow ?? ''}\0${step}`;
    const kept = listings.get(id);
    if (kept !== undefined && now() - kept.at < WORKFLOW_LISTING_TTL_MS) return kept.answer;
    const answer = workflowArtifacts(ctx, folder, step, workflow);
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
    if (typeof step !== 'string' || !WORKFLOW_STEP_ID.test(step)) return tx('dialog.workflow.notStep');
    if (typeof key !== 'string' || key === '' || key.length > 256) return tx('dialog.workflow.notDocument');
    const ctx = await deps.context();
    if (ctx === null) return noCli().message;
    // Asked again rather than remembered: the path acted on is the CLI's current answer.
    const listed = await (cached ? cachedListing(ctx, folder, step, workflow) : workflowArtifacts(ctx, folder, step, workflow));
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
  ): Promise<
    | {
        readonly folder: string;
        readonly artifact: WorkflowArtifacts['artifacts'][number];
        readonly entry: WorkflowArtifactFile | null;
      }
    | string
  > {
    const found = await artifactOf(projectPath, step, key, workflow, cached);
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
      return exported.ok ? { saved: true } : refuse(exported.message);
    } catch {
      return refuse(tx('dialog.workflow.notSaved'));
    } finally {
      saving.delete(folder);
    }
  }

  async function startRun(folder: string, invocation: WorkflowInvocation, ctx: CliContext): Promise<WorkflowStartAnswer> {
    const started = await deps.supervisor.start(folder, (handlers) => Promise.resolve(startWorkflowRun(ctx, invocation, handlers)));
    return started.ok ? { started: true, snapshot: started.snapshot } : { started: false, message: started.message };
  }

  /** A standalone run: answered when the CLI names its folder, which main then records as one it may act on. */
  async function startStandaloneRun(invocation: WorkflowInvocation, ctx: CliContext): Promise<WorkflowStartAnswer> {
    // The supervisor judges the `run` line before it names or forwards anything: a line for another tool, another
    // destination or a folder outside `tool-outputs/<tool>/` is stopped and never recorded.
    const started = await deps.supervisor.startStandalone(
      (handlers) => Promise.resolve(startWorkflowRun(ctx, invocation, handlers)),
      { workflow: invocation.workflow },
    );
    if (!started.ok) return { started: false, message: started.message };
    recordRunFolder(resolve(started.snapshot.projectPath), invocation.workflow, 'standalone');
    return { started: true, snapshot: started.snapshot };
  }

  return {
    workflowList: async (kind) => {
      if (kind !== undefined && kind !== null && kind !== 'project' && kind !== 'tool') return refusedResult('workflow list', tx('dialog.workflow.notWorkflow'));
      const ctx = await deps.context();
      if (ctx === null) return noCli();
      const wanted: WorkflowKind = kind === 'tool' ? 'tool' : 'project';
      const result = await workflowList(ctx, wanted);
      if (result.ok) {
        if (wanted === 'tool') toolDefinitions = result.data.workflows;
        else definitions = result.data.workflows;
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
        const real = await realpath(remembered.path).catch(() => null);
        if (real === null) return refusedAction(tx('dialog.workflow.open.notFound', { name: remembered.name }));
        // Everything below is judged on the file that will actually be opened, not on the name
        // that was picked: `brief.pdf` may be a link to a script, and the operating system runs
        // a file by what it is. So the real name must be accepted by the input too, and must be a
        // kind this app knows; an input that accepts anything does not get to open anything.
        const realName = basename(real);
        const realCheck = await checkFile(real, input.extensions);
        if (typeof realCheck === 'string' || kindOfName(realName) === 'file') {
          return refusedAction(tx('dialog.workflow.open.notOpened', { name: remembered.name }));
        }
        if (mode === 'preview') {
          const kind = filePreviewKind(realName);
          if (kind === null) return refusedAction(tx('dialog.workflow.open.notShown', { name: remembered.name }));
          deps.openFilePreview(real, kind);
          return { ok: true };
        }
        // What the app can show, it shows: a PDF or an SVG handed to a browser or a reader would
        // run its scripts there, outside the preview window's bounds. The screen never asks for
        // this; the refusal is for a renderer that would.
        if (filePreviewKind(realName) !== null) return refusedAction(tx('dialog.workflow.open.ownPreview', { name: remembered.name }));
        // A swap between the checks above and this call is still possible; it is bounded by the
        // user having chosen this file a moment ago, in their own session. A link put at the real
        // path in that gap is refused here, which narrows it further.
        const last = await lstat(real).catch(() => null);
        if (last === null || !last.isFile()) return refusedAction(tx('dialog.workflow.open.notOpened', { name: remembered.name }));
        const failure = await deps.openInSystem(real);
        return failure === '' ? { ok: true } : refusedAction(tx('dialog.workflow.open.failed', { name: remembered.name, reason: failure }));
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

    toolStart: async (raw): Promise<WorkflowStartAnswer> => {
      const request = parseToolRequest(raw);
      if (typeof request === 'string') return { started: false, message: request };
      const folder = request.destination === 'project' ? toolFolderOf(request.path) : null;
      if (request.destination === 'project') {
        if (folder === null) return { started: false, message: tx('dialog.workflow.notOffered') };
        if (deps.supervisor.isRunning(folder)) return { started: false, message: tx('dialog.workflow.runInProgress') };
      }
      const read = await deps.context();
      if (read === null) return { started: false, message: noCli().message };
      const unlisted = await toolListed(read, request.workflow);
      if (unlisted !== null) return { started: false, message: unlisted };
      const ctx = await deps.gatedContext('workflow run');
      if (ctx === null) return { started: false, message: tx('dialog.workflow.runWithheld') };
      const invocation = await toolInvocationFor(ctx, request, folder);
      if (typeof invocation === 'string') return { started: false, message: invocation };
      if (folder === null) return startStandaloneRun(invocation, ctx);
      const started = await startRun(folder, invocation, ctx);
      if (started.started) recordRunFolder(folder, request.workflow, 'project');
      return started;
    },

    // The results of a finished standalone run, written where the user chooses. Main hands the CLI
    // the dialog's answer and touches no file itself (ADR-0092).
    saveToolResults: async (projectPath, workflowName, as): Promise<WorkflowSaveAnswer> => {
      const refuse = (message: string): WorkflowSaveAnswer => ({ saved: false, cancelled: false, message });
      const run = runFolderOf(projectPath);
      if (run === null) return refuse(tx('dialog.workflow.notOffered'));
      if (workflowName !== run.tool) return refuse(tx('dialog.workflow.notWorkflow'));
      if (as !== 'zip' && as !== 'folder') return refuse(tx('dialog.workflow.notOpenMode'));
      const written = deps.supervisor.snapshot(run.folder)?.end?.written;
      if (written !== undefined && written.length === 0) return refuse(tx('dialog.workflow.noResults'));
      if (saving.has(run.folder)) return refuse(tx('dialog.workflow.saveBusy'));
      saving.add(run.folder);
      try {
        let destination: { readonly to: string } | { readonly toDir: string };
        if (as === 'zip') {
          const chosen = await deps.showSaveDialog({
            title: tx('dialog.workflow.saveResultsZip'),
            defaultName: `${run.tool}-${basename(run.folder)}.zip`,
            filters: [{ name: tx('dialog.workflow.zipArchive'), extensions: ['zip'] }],
          });
          if (chosen.canceled || chosen.filePath === undefined || chosen.filePath === '') return { saved: false, cancelled: true };
          destination = { to: chosen.filePath };
        } else {
          const chosen = await deps.showOpenDialog({ title: tx('dialog.workflow.saveResultsFolder'), properties: ['openDirectory', 'createDirectory'] });
          const dir = chosen.filePaths[0];
          if (chosen.canceled || dir === undefined) return { saved: false, cancelled: true };
          destination = { toDir: dir };
        }
        const ctx = await deps.context();
        if (ctx === null) return refuse(noCli().message);
        const exported = await workflowExportWritten(ctx, { path: run.folder, workflow: run.tool, ...destination });
        return exported.ok ? { saved: true } : refuse(exported.message);
      } catch {
        return refuse(tx('dialog.workflow.notSaved'));
      } finally {
        saving.delete(run.folder);
      }
    },

    revealToolFolder: async (projectPath): Promise<WorkflowActionAnswer> => {
      const run = runFolderOf(projectPath);
      if (run === null) return refusedAction(tx('dialog.workflow.notOffered'));
      const real = await realpath(run.folder).catch(() => null);
      if (real === null || !(await stat(real).catch(() => null))?.isDirectory()) return refusedAction(tx('dialog.folderNotOnDisk'));
      deps.showItemInFolder(real);
      return { ok: true };
    },

    workflowResume: async (projectPath): Promise<WorkflowStartAnswer> => {
      const folder = folderOf(projectPath);
      if (folder === null) return { started: false, message: tx('dialog.workflow.notOffered') };
      if (deps.supervisor.isRunning(folder))
        return {
          started: false,
          message: tx('dialog.workflow.runInProgress'),
        };
      // A tool run is never resumed from the app: it is run again, in a new folder (spec S20).
      if (runFolders.get(folder)?.destination === 'standalone') return { started: false, message: tx('dialog.workflow.noEarlierRun') };
      const read = await deps.context();
      if (read === null) return { started: false, message: noCli().message };
      const status = await workflowStatus(read, folder);
      if (!status.ok) return { started: false, message: status.message };
      const record = status.data.run;
      if (record === null)
        return {
          started: false,
          message: tx('dialog.workflow.noEarlierRun'),
        };
      if (record.provider === null || record.repository === null)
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
      return startRun(
        folder,
        {
          workflow: record.workflow,
          path: folder,
          provider: record.provider,
          repository: record.repository,
          ...(record.visibility !== null ? { visibility: record.visibility } : {}),
          inputs: [],
          resume: true,
        },
        ctx,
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

    workflowStatus: async (projectPath, workflowName) => {
      const folder = folderOf(projectPath);
      if (folder === null) return refusedResult('workflow status', tx('dialog.workflow.notOffered'));
      const workflow = workflowFlagOf(workflowName);
      if (workflow === false) return refusedResult('workflow status', tx('dialog.workflow.notWorkflow'));
      const ctx = await deps.context();
      return ctx === null ? noCli() : workflowStatus(ctx, folder, workflow);
    },

    workflowArtifact: async (projectPath, step, workflowName) => {
      const folder = folderOf(projectPath);
      if (folder === null) return refusedResult('workflow artifact', tx('dialog.workflow.notOffered'));
      if (typeof step !== 'string' || !WORKFLOW_STEP_ID.test(step)) return refusedResult('workflow artifact', tx('dialog.workflow.notStep'));
      const workflow = workflowFlagOf(workflowName);
      if (workflow === false) return refusedResult('workflow artifact', tx('dialog.workflow.notWorkflow'));
      const ctx = await deps.context();
      return ctx === null ? noCli() : workflowArtifacts(ctx, folder, step, workflow);
    },

    revealWorkflowArtifact: async (projectPath, step, key, workflow) => {
      const found = await artifactOf(projectPath, step, key, workflow);
      if (typeof found === 'string') return refusedAction(found);
      const checked = await artifactPathProblem(found.folder, found.artifact.path, true);
      if (!checked.ok) return refusedAction(checked.message);
      deps.showItemInFolder(checked.path);
      return { ok: true };
    },

    openWorkflowArtifact: async (projectPath, step, key, workflow) => {
      const found = await artifactOf(projectPath, step, key, workflow);
      if (typeof found === 'string') return refusedAction(found);
      const checked = await artifactPathProblem(found.folder, found.artifact.path);
      if (!checked.ok) return refusedAction(checked.message);
      // A page an unattended session wrote never goes to the user's browser; only HTML is previewed.
      if (extname(checked.path).toLowerCase() !== '.html')
        return refusedAction(tx('dialog.workflow.htmlOnly'));
      const root = await realpath(found.folder).catch(() => null);
      if (root === null) return refusedAction(tx('dialog.folderNotOnDisk'));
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

    workflowArtifactPreview: async (projectPath, step, key, file, workflow): Promise<WorkflowInputPreview> => {
      const none: WorkflowInputPreview = { ok: false };
      try {
        // The listing, the checks and the render all happen in one slot, so a burst cannot start a flood of processes.
        const answer = await thumbnailSlot(async (): Promise<WorkflowInputPreview> => {
          const found = await kitOf(projectPath, step, key, file ?? null, workflow, true);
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
    ipcMain.handle(channel, trustedHandler(deps.trustedRenderer, listener));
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
  handle(CHANNELS.toolStart, (_event, request: unknown) => handlers.toolStart(request));
  handle(CHANNELS.saveToolResults, (_event, path: unknown, workflow: unknown, as: unknown) => handlers.saveToolResults(path, workflow, as));
  handle(CHANNELS.revealToolFolder, (_event, path: unknown) => handlers.revealToolFolder(path));
  handle(CHANNELS.workflowResume, (_event, path: unknown) => handlers.workflowResume(path));
  handle(CHANNELS.workflowStop, (_event, path: unknown) => handlers.workflowStop(path));
  handle(CHANNELS.workflowAnswer, (_event, path: unknown, step: unknown, choice: unknown, notes: unknown) =>
    handlers.workflowAnswer(path, step, choice, notes),
  );
  handle(CHANNELS.workflowSnapshot, (_event, path: unknown) => handlers.workflowSnapshot(path));
  handle(CHANNELS.workflowStatus, (_event, path: unknown, workflow: unknown) => handlers.workflowStatus(path, workflow));
  handle(CHANNELS.workflowRuns, () => handlers.workflowRuns());
  handle(CHANNELS.workflowArtifact, (_event, path: unknown, step: unknown, workflow: unknown) =>
    handlers.workflowArtifact(path, step, workflow),
  );
  handle(CHANNELS.revealWorkflowArtifact, (_event, path: unknown, step: unknown, key: unknown, workflow: unknown) =>
    handlers.revealWorkflowArtifact(path, step, key, workflow),
  );
  handle(CHANNELS.openWorkflowArtifact, (_event, path: unknown, step: unknown, key: unknown, workflow: unknown) =>
    handlers.openWorkflowArtifact(path, step, key, workflow),
  );
  handle(CHANNELS.copyWorkflowArtifact, (_event, path: unknown, step: unknown, key: unknown, workflow: unknown) =>
    handlers.copyWorkflowArtifact(path, step, key, workflow),
  );
  handle(CHANNELS.workflowArtifactPreview, (_event, path: unknown, step: unknown, key: unknown, file: unknown, workflow: unknown) =>
    handlers.workflowArtifactPreview(path, step, key, file, workflow),
  );
  handle(CHANNELS.saveWorkflowArtifactFile, (_event, path: unknown, step: unknown, key: unknown, file: unknown, workflow: unknown) =>
    handlers.saveWorkflowArtifactFile(path, step, key, file, workflow),
  );
  handle(CHANNELS.saveWorkflowArtifactZip, (_event, path: unknown, step: unknown, key: unknown, workflow: unknown) =>
    handlers.saveWorkflowArtifactZip(path, step, key, workflow),
  );
  return handlers;
}
