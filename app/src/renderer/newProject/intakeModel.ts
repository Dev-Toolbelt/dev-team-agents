import {
  WORKFLOW_INPUT_LIMITS,
  type BindMode,
  type DetectedProvider,
  type DetectReport,
  type WorkflowDefinition,
  type WorkflowCheck,
  type WorkflowInputDefinition,
  type WorkflowInputFile,
  type WorkflowPreflightRequest,
  type WorkflowRequest,
  type WorkflowVisibility,
} from '../../shared/api.js';
import { PROVIDERS, type Provider } from '../../shared/providers.js';
import { RECOMMENDED_MODE } from '../bindModes.js';

/**
 * GitHub's own shape for `owner/name`: an owner of letters, digits and single hyphens that does
 * not start or end with one (39 at most), a repository of letters, digits, `.`, `_` and `-`.
 */
export const REPOSITORY_PATTERN = /^[A-Za-z0-9](?:[A-Za-z0-9]|-(?=[A-Za-z0-9])){0,38}\/[A-Za-z0-9._-]{1,100}$/;

/** `null` when the text is a usable repository, else why not. An empty field is `empty`, not an error to show. */
export function repositoryProblem(value: string): 'empty' | 'invalid' | null {
  const text = value.trim();
  if (text === '') return 'empty';
  if (!REPOSITORY_PATTERN.test(text)) return 'invalid';
  const name = text.slice(text.indexOf('/') + 1);
  return name === '.' || name === '..' || name.endsWith('.git') ? 'invalid' : null;
}

/** Everything the person has filled in so far. */
export interface IntakeDraft {
  readonly path: string | null;
  /** The project's name in this app (`renameProject`), saved once the run has bound the folder; blank means the folder's name. */
  readonly name: string;
  readonly provider: Provider | null;
  readonly repository: string;
  readonly visibility: WorkflowVisibility;
  /** How the framework is bound into the project; starts on the mode the bind dialog recommends. */
  readonly mode: BindMode;
  /** Input key to the files chosen for it, in the order they were added. */
  readonly inputs: Readonly<Record<string, readonly WorkflowInputFile[]>>;
  /** Option key to the value picked; a key not here takes the definition's default. */
  readonly options: Readonly<Record<string, string>>;
}

export const EMPTY_DRAFT: IntakeDraft = {
  path: null,
  name: '',
  provider: null,
  repository: '',
  visibility: 'private',
  mode: RECOMMENDED_MODE,
  inputs: {},
  options: {},
};

/** The value each option of the definition has: what the person picked, else the CLI's default. */
export function effectiveOptions(definition: WorkflowDefinition, draft: IntakeDraft): Readonly<Record<string, string>> {
  return Object.fromEntries(
    definition.options.map((option) => {
      const picked = draft.options[option.key];
      return [option.key, picked !== undefined && option.choices.some((choice) => choice.value === picked) ? picked : option.default];
    }),
  );
}

export function isProvider(name: string): name is Provider {
  return (PROVIDERS as readonly string[]).includes(name);
}

/** A tool that starts and can run unattended workflows here; a CLI that sends no `headless` means it can. */
export function canRunWorkflows(entry: DetectedProvider): boolean {
  return entry.usable && entry.headless !== false;
}

/** The command of a one-time setup note, or `null`: a note this app does not know, or one without a usable command, shows nothing. Information only, so it never affects whether the tool can be picked. */
export function setupNoteCommand(entry: DetectedProvider): string | null {
  if (!canRunWorkflows(entry) || entry.headless_note !== 'sandbox-setup') return null;
  const command = entry.headless_note_command;
  return typeof command === 'string' && command.trim() !== '' ? command : null;
}

/** The tools a workflow can run on, in the CLI's order. The one answer for the preselection, a kept choice and the radios. */
export function runnableProviders(detect: DetectReport): readonly Provider[] {
  return detect.providers.installed.filter(canRunWorkflows).map((entry) => entry.name).filter(isProvider);
}

/** The tool to preselect: the CLI's suggestion when it can run workflows, else the first that can, else none. */
export function preselectProvider(detect: DetectReport): Provider | null {
  const runnable = runnableProviders(detect);
  const { suggested } = detect.providers;
  if (suggested !== null && isProvider(suggested) && runnable.includes(suggested)) return suggested;
  return runnable[0] ?? null;
}

/** Files added to a key: a file already there (same id) is kept once. */
export function addFiles(existing: readonly WorkflowInputFile[], added: readonly WorkflowInputFile[]): readonly WorkflowInputFile[] {
  const known = new Set(existing.map((file) => file.id));
  return [...existing, ...added.filter((file) => !known.has(file.id))];
}

export function removeFile(existing: readonly WorkflowInputFile[], id: string): readonly WorkflowInputFile[] {
  return existing.filter((file) => file.id !== id);
}

export function allFiles(draft: IntakeDraft): readonly WorkflowInputFile[] {
  return Object.values(draft.inputs).flat();
}

/** Whether the files across every key are over the caps the start request enforces. */
export function overLimits(draft: IntakeDraft): boolean {
  const files = allFiles(draft);
  const bytes = files.reduce((sum, file) => sum + file.size, 0);
  return files.length > WORKFLOW_INPUT_LIMITS.maxFiles || bytes > WORKFLOW_INPUT_LIMITS.maxTotalBytes;
}

/** The keys of the inputs whose minimum is not met. */
export function missingInputs(definition: WorkflowDefinition, draft: IntakeDraft): readonly string[] {
  return definition.inputs.filter((input) => (draft.inputs[input.key]?.length ?? 0) < input.min).map((input) => input.key);
}

/** Whether the draft has everything preflight and Start need: folder, tool, a valid repository, every minimum, within limits. */
export function isComplete(definition: WorkflowDefinition, draft: IntakeDraft): boolean {
  return (
    draft.path !== null &&
    draft.provider !== null &&
    repositoryProblem(draft.repository) === null &&
    missingInputs(definition, draft).length === 0 &&
    !overLimits(draft)
  );
}

/** The request for preflight and start, or `null` while the draft is incomplete. */
export function toRequest(definition: WorkflowDefinition, draft: IntakeDraft): WorkflowRequest | null {
  if (!isComplete(definition, draft) || draft.path === null || draft.provider === null) return null;
  return {
    workflow: definition.name,
    path: draft.path,
    provider: draft.provider,
    repository: draft.repository.trim(),
    visibility: draft.visibility,
    mode: draft.mode,
    inputs: Object.fromEntries(definition.inputs.map((input) => [input.key, (draft.inputs[input.key] ?? []).map((file) => file.id)])),
    options: effectiveOptions(definition, draft),
  };
}

/**
 * The request for the checks, which may be asked long before Start: as soon as a folder is chosen.
 * What is not filled in yet is left out (`provider: null`, `repository: ''`), and the checks that
 * come back for it are simply not shown; each section draws only the checks of what it holds.
 */
export function toPreflightRequest(definition: WorkflowDefinition, draft: IntakeDraft): WorkflowPreflightRequest | null {
  if (draft.path === null || overLimits(draft)) return null;
  return {
    workflow: definition.name,
    path: draft.path,
    provider: draft.provider,
    repository: repositoryProblem(draft.repository) === null ? draft.repository.trim() : '',
    visibility: draft.visibility,
    mode: draft.mode,
    inputs: Object.fromEntries(definition.inputs.map((input) => [input.key, (draft.inputs[input.key] ?? []).map((file) => file.id)])),
    options: effectiveOptions(definition, draft),
  };
}

/**
 * Where a section stands: nothing to judge yet, being checked, fine, or with something to fix.
 * `optional` is a section that asks for nothing and has nothing in it: not pending, not ready.
 */
export type SectionState = 'empty' | 'optional' | 'checking' | 'ok' | 'problem';

export interface SectionView {
  readonly state: SectionState;
  /** The failed checks that belong to this section, to show inside it. */
  readonly problems: readonly WorkflowCheck[];
}

/**
 * The checks on screen. They may be the answer to an earlier request (`asked`) while a newer one
 * (`current`) is being checked: a section then keeps showing its part only when the fields it
 * owns are the same in both.
 */
export interface ChecksView {
  readonly checking: boolean;
  readonly checks: readonly WorkflowCheck[] | null;
  readonly asked: WorkflowPreflightRequest | null;
  readonly current: WorkflowPreflightRequest | null;
}

export type Slice = (request: WorkflowPreflightRequest) => unknown;

function answersFor(view: ChecksView, slice: Slice): boolean {
  return view.checks !== null && view.asked !== null && view.current !== null && JSON.stringify(slice(view.asked)) === JSON.stringify(slice(view.current));
}

export function judge(filled: boolean, ids: readonly string[], view: ChecksView, slice: Slice): SectionView {
  if (view.checks === null || !answersFor(view, slice)) return { state: view.checking ? 'checking' : 'empty', problems: [] };
  const problems = view.checks.filter((check) => !check.ok && ids.includes(check.id));
  return { state: problems.length > 0 ? 'problem' : filled ? 'ok' : 'empty', problems };
}

/**
 * Which check each section shows, in one place: the section functions read these, and so does
 * `unclaimedProblems`, so a check is never drawn twice or left out because two lists disagreed.
 */
const PROJECT_CHECKS = ['folder', 'git', 'git-identity', 'github'] as const;
const REPOSITORY_CHECKS = ['repository', 'visibility'] as const;
const TOOL_CHECKS = ['provider', 'provider-auth'] as const;
const OPTION_CHECKS = ['options'] as const;
const inputCheck = (key: string): string => `input:${key}`;

const projectSlice: Slice = (request) => [request.path, request.repository, request.visibility];
const toolSlice: Slice = (request) => [request.path, request.provider];

/**
 * The Project section: the folder and the machine's git and GitHub checks as soon as a folder is
 * chosen, and the repository's own check once a usable name is typed. An empty name is not a
 * problem to show; it only keeps the section from being ready.
 */
export function projectSection(draft: IntakeDraft, view: ChecksView): SectionView {
  if (draft.path === null) return { state: 'empty', problems: [] };
  const named = repositoryProblem(draft.repository) === null;
  return judge(named, [...PROJECT_CHECKS, ...(named ? REPOSITORY_CHECKS : [])], view, projectSlice);
}

/** The Options section: ready as soon as the CLI accepts the values; it always has a value, so it is never empty. */
export function optionsSection(draft: IntakeDraft, view: ChecksView): SectionView {
  if (draft.path === null) return { state: 'empty', problems: [] };
  return judge(true, OPTION_CHECKS, view, (request) => [request.path, request.options]);
}

export function toolSection(draft: IntakeDraft, view: ChecksView): SectionView {
  if (draft.path === null || draft.provider === null) return { state: 'empty', problems: [] };
  return judge(true, TOOL_CHECKS, view, toolSlice);
}

/**
 * A file section: nothing to judge until its minimum is met, and a section that asks for no file
 * is `optional` while it is empty. Before a folder is chosen nothing has run the checks yet, and
 * the picker already refused what the input does not accept, so the files count as fine.
 */
export function inputSection(input: WorkflowInputDefinition, files: readonly WorkflowInputFile[], view: ChecksView, hasFolder: boolean): SectionView {
  if (files.length === 0 && input.min === 0) return { state: 'optional', problems: [] };
  if (files.length === 0 || files.length < input.min) return { state: 'empty', problems: [] };
  if (!hasFolder) return { state: 'ok', problems: [] };
  return judge(true, [inputCheck(input.key)], view, (request) => [request.path, request.inputs[input.key] ?? []]);
}

/**
 * The failed checks no section shows: an id this screen does not know, from a step added to a
 * workflow later. They are listed once above Start, so a disabled Start always has its reason on
 * screen, and a new workflow needs no change here to say what it is waiting for.
 */
export function unclaimedProblems(definition: WorkflowDefinition, checks: readonly WorkflowCheck[]): readonly WorkflowCheck[] {
  const claimed = new Set<string>([...PROJECT_CHECKS, ...REPOSITORY_CHECKS, ...TOOL_CHECKS, ...(definition.options.length > 0 ? OPTION_CHECKS : []), ...definition.inputs.map((input) => inputCheck(input.key))]);
  return checks.filter((check) => !check.ok && !claimed.has(check.id));
}

/** How many sections still keep Start from being enabled; an optional one that is empty does not. */
export function sectionsWaiting(views: readonly SectionView[]): number {
  return views.filter((view) => view.state !== 'ok' && view.state !== 'optional').length;
}

/** The repository check that passed, for the line under the field that says what will happen to it. */
export function repositoryNote(draft: IntakeDraft, view: ChecksView): string | null {
  if (draft.path === null || repositoryProblem(draft.repository) !== null || !answersFor(view, projectSlice)) return null;
  const check = (view.checks ?? []).find((entry) => entry.id === 'repository');
  return check !== undefined && check.ok ? check.message : null;
}

/** The parts of `owner/name`; an owner or a name alone leaves the other empty. */
export function splitRepository(value: string): { readonly owner: string; readonly name: string } {
  const text = value.trim();
  const slash = text.indexOf('/');
  return slash === -1 ? { owner: '', name: text } : { owner: text.slice(0, slash), name: text.slice(slash + 1) };
}

const REPOSITORY_NAME = /^[A-Za-z0-9._-]{1,100}$/;

/** Why a repository name (without its owner) cannot be used, or `null`. An empty name is `empty`. */
export function repositoryNameProblem(name: string): 'empty' | 'invalid' | null {
  const text = name.trim();
  if (text === '') return 'empty';
  return !REPOSITORY_NAME.test(text) || text === '.' || text === '..' || text.endsWith('.git') ? 'invalid' : null;
}

/** A stable text for a request, so a re-run is decided by what changed and not by object identity. */
export function requestSignature(request: WorkflowPreflightRequest | null): string {
  if (request === null) return '';
  const inputs = Object.keys(request.inputs)
    .sort()
    .map((key) => [key, [...(request.inputs[key] ?? [])].sort()]);
  const options = Object.keys(request.options)
    .sort()
    .map((key) => [key, request.options[key]]);
  return JSON.stringify([request.workflow, request.path, request.provider, request.repository, request.visibility, request.mode, inputs, options]);
}

/** ".pdf, .docx" for the accepted extensions. */
export function acceptedList(extensions: readonly string[]): string {
  return extensions.map((extension) => `.${extension}`).join(', ');
}

export const LIMIT_MEGABYTES = WORKFLOW_INPUT_LIMITS.maxTotalBytes / (1024 * 1024);
