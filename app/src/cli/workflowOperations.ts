/**
 * The project-workflow operations (ADR-0073): `devteam workflow list|preflight|status|artifact`
 * through `run()`, and `devteam workflow run` through the stream reader.
 *
 * Same discipline as `onboardingOperations.ts`: the argument vector is built here from validated
 * values as an array (never a shell string), `COMMAND_SHAPES` is consulted before anything is
 * spawned, and every document is checked for the keys a screen reads. A folder is always one the
 * main process handed back, and a client file is always a path main resolved from an id; this file
 * only refuses values that could be read as a flag.
 *
 * The stream's events are parsed here too. A reader ignores unknown keys and unknown event kinds,
 * which are additive by contract; a known kind with a malformed field is reported, not repaired.
 */

import { isAbsolute } from 'node:path';

import { isBindMode } from '../shared/api.js';
import type {
  BindMode,
  OperationResult,
  ToolClarifyQuestion,
  WorkflowArtifact,
  WorkflowApprovalChoice,
  WorkflowApprovalPreview,
  WorkflowArtifactFile,
  WorkflowArtifacts,
  WorkflowDefinition,
  WorkflowEvent,
  WorkflowFinding,
  WorkflowHistory,
  WorkflowHistoryEntry,
  WorkflowHistoryQuery,
  WorkflowHistoryStatus,
  WorkflowKind,
  WorkflowList,
  WorkflowOrigin,
  WorkflowOutputGroup,
  WorkflowOutputItem,
  WorkflowOutputs,
  WorkflowStopCause,
  WorkflowOptionDefinition,
  WorkflowPreflight,
  WorkflowRecordedAnswer,
  WorkflowRecordedClarification,
  WorkflowRecordStep,
  WorkflowRunRecord,
  WorkflowRunRow,
  WorkflowRunRows,
  WorkflowStatus,
  WorkflowStepStatus,
  WorkflowSubstepStatus,
  WorkflowVisibility,
} from '../shared/api.js';
import { repairKind, WORKFLOW_HISTORY_LIMITS, WORKFLOW_INPUT_LIMITS, WORKFLOW_NOTES_MAX, type RepairKind } from '../shared/api.js';
import { CLARIFY_ITEM_ID, CLARIFY_QUESTION_MAX, CLARIFY_RECOMMENDED_MAX, CLARIFY_ROUND_CAP, isPlainText } from '../shared/clarify.js';
import { PROVIDERS } from '../shared/providers.js';
import { folderProblem } from './onboardingOperations.js';
import { argvProblem, run, type CliContext } from './operations.js';
import { streamDevteam, type StreamEnd, type StreamHandle } from './stream.js';

/** A workflow's name, as `workflow list` reports it. */
export const WORKFLOW_NAME = /^[a-z][a-z0-9-]{0,63}$/;
/** A step id. */
export const WORKFLOW_STEP_ID = /^[a-z][a-z0-9_-]{0,63}$/;
/** An input key; it is also the left side of `--input key=path`, so it never holds `=`. */
export const WORKFLOW_INPUT_KEY = /^[a-z][a-z0-9_-]{0,63}$/;
/** An option key, and the left side of `--option key=value`, so it never holds `=`. */
export const WORKFLOW_OPTION_KEY = /^[a-z][a-z0-9_-]{0,63}$/;
/** An option value: what the CLI lists as a choice, so a short token that cannot be read as a flag. */
export const WORKFLOW_OPTION_VALUE = /^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$/;
/** A run id: what the CLI's `run` line carries and `--run` takes. */
export const WORKFLOW_RUN_ID = /^[0-9a-f]{16}$/;
/** A project id as a filter value: a short token that cannot be read as a flag. */
export const WORKFLOW_PROJECT_ID = /^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$/;
/** A history cursor: URL-safe base64, as the CLI hands it back. It may begin with `-`, so it travels as `--cursor=TOKEN`. */
const HISTORY_CURSOR = /^[A-Za-z0-9_-]{1,200}={0,2}$/;
const HISTORY_STATUSES: readonly WorkflowHistoryStatus[] = ['running', 'completed', 'failed', 'cancelled', 'interrupted', 'needs-input'];
/** The longest label, and what it may not hold: a control character of either range. */
export const WORKFLOW_LABEL_MAX = 80;
// Control characters of both ranges, and the format characters that reorder or hide text: the bidi marks (the Arabic letter mark included), embeddings and
// isolates, and the line and paragraph separators. The CLI refuses the same set.
// eslint-disable-next-line no-control-regex
const LABEL_CONTROL = /[\u0000-\u001f\u007f-\u009f\u061c\u200e\u200f\u2028\u2029\u202a-\u202e\u2066-\u2069]/;
/** Whether a label is acceptable to the CLI as it is: trimmed, 1 to 80 characters, no control character. */
export function isWorkflowLabel(value: unknown): value is string {
  return typeof value === 'string' && value === value.trim() && value.length >= 1 && [...value].length <= WORKFLOW_LABEL_MAX && !LABEL_CONTROL.test(value);
}
/** An approval choice id, the value of `--choice`. */
export const WORKFLOW_CHOICE_ID = /^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$/;
/** `owner/name` on GitHub: an owner of up to 39 letters, digits and inner hyphens, a name of up to 100. */
export const WORKFLOW_REPOSITORY = /^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})\/[A-Za-z0-9._-]{1,100}$/;

const STEP_STATUSES: readonly WorkflowStepStatus[] = ['pending', 'running', 'done', 'failed', 'needs-input', 'interrupted'];
const SUBSTEP_STATUSES: readonly WorkflowSubstepStatus[] = ['running', 'done', 'failed', 'skipped'];
const ACTIVITY_LEVELS = ['info', 'warn', 'error'] as const;
const END_REASONS = ['completed', 'failed', 'needs-input', 'stdin-closed'] as const;
const MAX_TEXT = 2_000;
const MAX_CHOICES = 12;
const MAX_ID = 128;
/** Most paths of an end line's written list that are kept, and the longest one. */
const MAX_WRITTEN = 500;
const MAX_WRITTEN_PATH = 1_024;

function isRecord(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value);
}

function text(value: unknown): string | null {
  return typeof value === 'string' ? value : null;
}

function id(value: unknown): string | null {
  return typeof value === 'string' && value !== '' && value.length <= MAX_ID ? value : null;
}

function strings(value: unknown): string[] {
  return Array.isArray(value) ? value.filter((entry): entry is string => typeof entry === 'string') : [];
}

const ORIGINS: readonly WorkflowOrigin[] = ['app', 'cli'];
const STOP_CAUSES: readonly WorkflowStopCause[] = ['cancel', 'app-quit'];

/** A stop cause: a known value, `null`, or `undefined` for an absent or unknown one (readers ignore what they do not know). */
function stopCause(value: unknown): WorkflowStopCause | null | undefined {
  if (value === null) return null;
  return oneOf(STOP_CAUSES, value) ?? undefined;
}

function oneOf<T extends string>(list: readonly T[], value: unknown): T | null {
  return typeof value === 'string' && (list as readonly string[]).includes(value) ? (value as T) : null;
}

/** An epoch-seconds field: a finite number, or absent / `null`. Anything else is malformed. */
function seconds(value: unknown): number | null | undefined {
  if (value === undefined || value === null) return null;
  return typeof value === 'number' && Number.isFinite(value) ? value : undefined;
}

function parseChoices(raw: unknown): readonly WorkflowApprovalChoice[] | string {
  if (!Array.isArray(raw)) return '`choices` is not an array';
  if (raw.length > MAX_CHOICES) return '`choices` lists too many entries';
  const choices: WorkflowApprovalChoice[] = [];
  for (const entry of raw as unknown[]) {
    if (!isRecord(entry)) return 'a choice is not an object';
    const choiceId = entry['id'];
    if (typeof choiceId !== 'string' || !WORKFLOW_CHOICE_ID.test(choiceId)) return 'a choice has no valid `id`';
    if (choices.some((known) => known.id === choiceId)) return `choice \`${choiceId}\` is listed twice`;
    if (typeof entry['label'] !== 'string' || typeof entry['thesis'] !== 'string') return `choice \`${choiceId}\` has no string \`label\` and \`thesis\``;
    // Plain text only: the screen draws these as text and never as markup.
    choices.push({ id: choiceId, label: entry['label'].slice(0, 120), thesis: entry['thesis'].slice(0, 400) });
  }
  return choices;
}

/** `undefined` when absent; a problem when it is there and not two ids. */
function parsePreview(raw: unknown): WorkflowApprovalPreview | undefined | string {
  if (raw === undefined || raw === null) return undefined;
  if (!isRecord(raw)) return '`preview` is not an object';
  const { step, key } = raw;
  if (typeof step !== 'string' || !WORKFLOW_STEP_ID.test(step)) return '`preview` has no valid `step`';
  if (typeof key !== 'string' || !WORKFLOW_INPUT_KEY.test(key)) return '`preview` has no valid `key`';
  return { step, key };
}

function parseOptions(name: string, raw: unknown): readonly WorkflowOptionDefinition[] | string {
  if (raw === undefined) return [];
  if (!Array.isArray(raw)) return `\`${name}\`: \`options\` is not an array`;
  const options: WorkflowOptionDefinition[] = [];
  for (const option of raw as unknown[]) {
    if (!isRecord(option)) return `an option of \`${name}\` is not an object`;
    const key = option['key'];
    if (typeof key !== 'string' || !WORKFLOW_OPTION_KEY.test(key)) return `an option of \`${name}\` has no valid \`key\``;
    if (typeof option['label'] !== 'string') return `option \`${key}\` has no string \`label\``;
    if (!Array.isArray(option['choices']) || option['choices'].length === 0 || option['choices'].length > MAX_CHOICES) {
      return `option \`${key}\` has no usable \`choices\``;
    }
    const choices: WorkflowOptionDefinition['choices'][number][] = [];
    for (const choice of option['choices'] as unknown[]) {
      if (!isRecord(choice) || typeof choice['value'] !== 'string' || !WORKFLOW_OPTION_VALUE.test(choice['value']) || typeof choice['label'] !== 'string') {
        return `option \`${key}\` has a choice without a valid \`value\` and string \`label\``;
      }
      choices.push({ value: choice['value'], label: choice['label'] });
    }
    const fallback = option['default'];
    if (typeof fallback !== 'string' || !choices.some((choice) => choice.value === fallback)) {
      return `option \`${key}\` has a \`default\` that is not one of its choices`;
    }
    options.push({ key, label: option['label'], default: fallback, choices });
  }
  return options;
}

function refused<T>(command: string, message: string): Promise<OperationResult<T>> {
  return Promise.resolve({
    ok: false,
    kind: 'refused',
    message,
    exitCode: null,
    command: `devteam ${command}`,
    durationMs: 0,
  });
}

// ── documents ─────────────────────────────────────────────────────────────────

function minutes(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) && value >= 0 ? value : null;
}

export function parseWorkflowList(body: Record<string, unknown>): WorkflowList | string {
  const raw = body['workflows'];
  if (!Array.isArray(raw)) return 'no `workflows` array';
  const workflows: WorkflowDefinition[] = [];
  for (const entry of raw as unknown[]) {
    if (!isRecord(entry)) return 'a workflow is not an object';
    const name = entry['name'];
    if (typeof name !== 'string' || !WORKFLOW_NAME.test(name)) return 'a workflow has no valid `name`';
    if (!Array.isArray(entry['steps']) || entry['steps'].length === 0) return `\`${name}\` has no \`steps\``;
    const steps: WorkflowDefinition['steps'][number][] = [];
    for (const step of entry['steps'] as unknown[]) {
      if (!isRecord(step)) return `a step of \`${name}\` is not an object`;
      const stepId = step['id'];
      if (typeof stepId !== 'string' || !WORKFLOW_STEP_ID.test(stepId)) return `a step of \`${name}\` has no valid \`id\``;
      if (typeof step['title'] !== 'string') return `step \`${stepId}\` has no string \`title\``;
      steps.push({
        id: stepId,
        title: step['title'],
        approx_minutes: minutes(step['approx_minutes']),
        kind: typeof step['kind'] === 'string' ? step['kind'] : 'command',
        ...(step['clarify'] === true ? { clarify: true } : {}),
      });
    }
    const rawInputs = entry['inputs'] === undefined ? [] : entry['inputs'];
    if (!Array.isArray(rawInputs)) return `\`${name}\`: \`inputs\` is not an array`;
    const inputs: WorkflowDefinition['inputs'][number][] = [];
    for (const input of rawInputs as unknown[]) {
      if (!isRecord(input)) return `an input of \`${name}\` is not an object`;
      const key = input['key'];
      if (typeof key !== 'string' || !WORKFLOW_INPUT_KEY.test(key)) return `an input of \`${name}\` has no valid \`key\``;
      if (typeof input['label'] !== 'string') return `input \`${key}\` has no string \`label\``;
      const min = input['min'] === undefined ? 0 : input['min'];
      if (typeof min !== 'number' || !Number.isInteger(min) || min < 0) return `input \`${key}\` has no non-negative integer \`min\``;
      inputs.push({
        key,
        label: input['label'],
        min,
        extensions: strings(input['extensions']).map((extension) => extension.replace(/^\./, '').toLowerCase()),
      });
    }
    const options = parseOptions(name, entry['options']);
    if (typeof options === 'string') return options;
    workflows.push({
      name,
      kind: entry['kind'] === 'tool' ? 'tool' : 'project',
      title: typeof entry['title'] === 'string' && entry['title'] !== '' ? entry['title'] : name,
      description: text(entry['description']),
      steps,
      inputs,
      options,
    });
  }
  const features = strings(body['features'])
    .filter((entry) => entry !== '' && entry.length <= 64)
    .slice(0, 64);
  return { workflows, features };
}

/** A command the app offers to copy: one line of printable characters, nothing that hides what is pasted. */
const COPYABLE_COMMAND = /^[\x20-\x7e]{1,200}$/;

export function parseWorkflowPreflight(body: Record<string, unknown>): WorkflowPreflight | string {
  if (typeof body['ready'] !== 'boolean') return 'no boolean `ready`';
  if (!Array.isArray(body['checks'])) return 'no `checks` array';
  const checks: WorkflowPreflight['checks'][number][] = [];
  for (const entry of body['checks'] as unknown[]) {
    if (!isRecord(entry)) return 'a check is not an object';
    if (typeof entry['id'] !== 'string' || typeof entry['ok'] !== 'boolean' || typeof entry['message'] !== 'string') {
      return 'a check has no string `id` and `message` and boolean `ok`';
    }
    checks.push({
      id: entry['id'],
      ok: entry['ok'],
      message: entry['message'],
      fix: text(entry['fix']),
      ...(typeof entry['command'] === 'string' && COPYABLE_COMMAND.test(entry['command']) ? { command: entry['command'] } : {}),
      ...(typeof entry['reason'] === 'string' ? { reason: entry['reason'] } : {}),
    });
  }
  return { ready: body['ready'], checks };
}

/** `repair` spread into a document: present only for the value this app knows. */
function repairField(raw: unknown): { readonly repair?: RepairKind } {
  const repair = repairKind(raw);
  return repair !== undefined ? { repair } : {};
}

function recordStep(raw: unknown): WorkflowRecordStep | string {
  if (!isRecord(raw)) return 'a step is not an object';
  const stepId = id(raw['id']);
  if (stepId === null) return 'a step has no `id`';
  const status = oneOf(STEP_STATUSES, raw['status']);
  if (status === null) return `step \`${stepId}\` has an unknown \`status\``;
  const started = seconds(raw['started_at']);
  const finished = seconds(raw['finished_at']);
  if (started === undefined || finished === undefined) return `step \`${stepId}\` has a non-numeric timestamp`;
  const choices = raw['choices'] === undefined ? undefined : parseChoices(raw['choices']);
  if (typeof choices === 'string') return `step \`${stepId}\`: ${choices}`;
  const preview = parsePreview(raw['preview']);
  if (typeof preview === 'string') return `step \`${stepId}\`: ${preview}`;
  return {
    id: stepId,
    status,
    started_at: started,
    finished_at: finished,
    message: text(raw['message']),
    ...repairField(raw['repair']),
    ...(choices !== undefined ? { choices } : {}),
    ...(preview !== undefined ? { preview } : {}),
    events: storedEvents(raw['events'], stepId),
  };
}

/** Event kinds a record stores so a reopened run shows what each step did. */
const STORED_EVENTS: ReadonlySet<string> = new Set(['activity', 'substep', 'finding']);

/**
 * The events a record kept, tagged with their step and parsed like the live stream's. One that does
 * not parse is left out: the record is shown, not repaired, and one bad line must not hide the run.
 */
function storedEvents(raw: unknown, step: string): readonly WorkflowEvent[] {
  if (!Array.isArray(raw)) return [];
  const out: WorkflowEvent[] = [];
  for (const entry of raw as unknown[]) {
    if (!isRecord(entry) || typeof entry['event'] !== 'string' || !STORED_EVENTS.has(entry['event'])) continue;
    const event = parseWorkflowEvent({ ...entry, step });
    if (event !== null && typeof event !== 'string') out.push(event);
  }
  return out;
}

function stringMap(raw: unknown): Readonly<Record<string, string>> {
  const out: Record<string, string> = {};
  if (!isRecord(raw)) return out;
  for (const [key, value] of Object.entries(raw)) if (typeof value === 'string') out[key] = value;
  return out;
}

/** An answer with no usable `choice` is left out: the record is shown, not repaired. */
function recordedAnswers(raw: unknown): Readonly<Record<string, WorkflowRecordedAnswer>> {
  const out: Record<string, WorkflowRecordedAnswer> = {};
  if (!isRecord(raw)) return out;
  for (const [step, entry] of Object.entries(raw)) {
    if (!isRecord(entry) || typeof entry['choice'] !== 'string') continue;
    const answered = seconds(entry['answered_at']);
    out[step] = {
      choice: entry['choice'],
      label: text(entry['label']) ?? '',
      thesis: text(entry['thesis']) ?? '',
      notes: text(entry['notes']) ?? '',
      answered_at: answered === undefined ? null : answered,
    };
  }
  return out;
}

/** `status --run`'s `inputs`: key to the copies intake made. Only plain, bounded strings survive. */
function recordedInputs(raw: Record<string, unknown>): Record<string, string[]> {
  const out: Record<string, string[]> = {};
  for (const [key, value] of Object.entries(raw)) {
    if (!WORKFLOW_INPUT_KEY.test(key)) continue;
    out[key] = strings(value)
      .filter((entry) => entry !== '' && entry.length <= MAX_WRITTEN_PATH && !entry.includes('\0'))
      .slice(0, WORKFLOW_INPUT_LIMITS.maxFiles);
  }
  return out;
}

export function parseWorkflowStatus(body: Record<string, unknown>): WorkflowStatus | string {
  if (!('run' in body)) return 'no `run` key';
  const raw = body['run'];
  if (raw === null) return { run: null };
  if (!isRecord(raw)) return '`run` is neither null nor an object';
  const workflow = id(raw['workflow']);
  const runId = id(raw['run_id']);
  if (workflow === null || runId === null) return '`run` has no string `workflow` and `run_id`';
  if (!Array.isArray(raw['steps'])) return '`run` has no `steps` array';
  const steps: WorkflowRecordStep[] = [];
  for (const entry of raw['steps'] as unknown[]) {
    const step = recordStep(entry);
    if (typeof step === 'string') return step;
    steps.push(step);
  }
  const repository = raw['repository'] ?? raw['repo'];
  const visibility = raw['visibility'];
  const mode = raw['mode'];
  const record: WorkflowRunRecord = {
    workflow,
    run_id: runId,
    provider: text(raw['provider']),
    repository: text(repository),
    visibility: visibility === 'private' || visibility === 'public' ? visibility : null,
    mode: isBindMode(mode) ? mode : null,
    options: stringMap(raw['options']),
    answers: recordedAnswers(raw['answers']),
    steps,
    resumable: raw['resumable'] === true,
    ...(typeof raw['resumable'] === 'boolean' ? {} : { resumableUnreported: true as const }),
    ...(typeof raw['label'] === 'string' ? { label: raw['label'] } : raw['label'] === null ? { label: null } : {}),
    ...(oneOf(ORIGINS, raw['origin']) !== null ? { origin: oneOf(ORIGINS, raw['origin']) as WorkflowOrigin } : {}),
    ...(stopCause(raw['stop_cause']) !== undefined ? { stop_cause: stopCause(raw['stop_cause']) as WorkflowStopCause | null } : {}),
    ...(isRecord(raw['inputs']) ? { inputs: recordedInputs(raw['inputs']) } : {}),
    ...(typeof raw['inputs_dir'] === 'string' && raw['inputs_dir'] !== '' && raw['inputs_dir'].length <= MAX_WRITTEN_PATH && !raw['inputs_dir'].includes('\0')
      ? { inputs_dir: raw['inputs_dir'] }
      : {}),
    ...(Array.isArray(raw['written'])
      ? { written: strings(raw['written']).filter((entry) => entry !== '' && entry.length <= MAX_WRITTEN_PATH).slice(0, MAX_WRITTEN) }
      : {}),
    ...(raw['clarification'] === null ? { clarification: null } : isRecord(raw['clarification']) ? clarificationOf(raw['clarification']) : {}),
  };
  return { run: record };
}

const CLARIFICATION_OUTCOMES = ['clear', 'cap-reached', 'skipped'] as const;
const CLARIFICATION_SOURCES = ['answered', 'recommendation', 'none'] as const;

/** The `clarification` field of a record (ADR-0120): bounded plain text; an item that does not read is left out, the record is shown, not repaired. */
function clarificationOf(raw: Record<string, unknown>): { clarification: WorkflowRecordedClarification } | Record<string, never> {
  const outcome = oneOf(CLARIFICATION_OUTCOMES, raw['outcome']);
  const rounds = raw['rounds'];
  if (outcome === null || typeof rounds !== 'number' || !Number.isInteger(rounds) || rounds < 0 || rounds > CLARIFY_ROUND_CAP) return {};
  const items: WorkflowRecordedClarification['items'][number][] = [];
  for (const entry of Array.isArray(raw['items']) ? (raw['items'] as unknown[]).slice(0, 30) : []) {
    if (!isRecord(entry)) continue;
    const source = oneOf(CLARIFICATION_SOURCES, entry['source']);
    const answer = entry['answer'];
    const itemId = entry['id'];
    const question = entry['question'];
    if (typeof itemId !== 'string' || !CLARIFY_ITEM_ID.test(itemId) || source === null || !isPlainText(question, CLARIFY_QUESTION_MAX)) continue;
    if (answer !== null && typeof answer !== 'string') continue;
    const recommended = entry['recommended'];
    items.push({
      id: itemId,
      question,
      answer: answer === null || answer.length > 1_000 ? null : answer,
      source,
      ...(isPlainText(recommended, CLARIFY_RECOMMENDED_MAX) ? { recommended } : {}),
    });
  }
  return { clarification: { rounds, outcome, items } };
}

export function parseWorkflowArtifacts(body: Record<string, unknown>): WorkflowArtifacts | string {
  if (!Array.isArray(body['artifacts'])) return 'no `artifacts` array';
  const artifacts: WorkflowArtifact[] = [];
  for (const entry of body['artifacts'] as unknown[]) {
    if (!isRecord(entry)) return 'an artifact is not an object';
    if (typeof entry['key'] !== 'string' || entry['key'] === '' || typeof entry['path'] !== 'string' || entry['path'] === '') {
      return 'an artifact has no string `key` and `path`';
    }
    if (typeof entry['kind'] !== 'string') return `artifact \`${entry['key']}\` has no string \`kind\``;
    const listed = entry['files'] === undefined ? undefined : parseArtifactFiles(entry['key'], entry['files']);
    if (typeof listed === 'string') return listed;
    if (entry['truncated'] !== undefined && typeof entry['truncated'] !== 'boolean') {
      return `artifact \`${entry['key']}\` has a \`truncated\` that is not a boolean`;
    }
    artifacts.push({
      key: entry['key'],
      path: entry['path'],
      kind: entry['kind'],
      content: text(entry['content']),
      ...(listed !== undefined ? { files: listed } : {}),
      ...(entry['truncated'] === true ? { truncated: true } : {}),
    });
  }
  return { artifacts };
}

/** The most files of one directory artifact a document may list. */
const MAX_ARTIFACT_FILES = 500;
const MAX_FILE_FIELD = 1_024;

function parseArtifactFiles(key: string, raw: unknown): readonly WorkflowArtifactFile[] | string {
  if (!Array.isArray(raw)) return `artifact \`${key}\` has \`files\` that is not an array`;
  if (raw.length > MAX_ARTIFACT_FILES) return `artifact \`${key}\` lists too many files`;
  const files: WorkflowArtifactFile[] = [];
  for (const entry of raw as unknown[]) {
    if (!isRecord(entry)) return `a file of artifact \`${key}\` is not an object`;
    const { name, path, kind, size } = entry;
    const bounded = (value: unknown): value is string => typeof value === 'string' && value !== '' && value.length <= MAX_FILE_FIELD;
    if (typeof name !== 'string' || typeof path !== 'string' || !bounded(kind)) {
      return `a file of artifact \`${key}\` has no string \`name\`, \`path\` and \`kind\``;
    }
    // One unusable name (empty, too long, a separator) drops that file only: the rest of the kit still shows.
    if (!bounded(name) || !bounded(path) || !isNameWithoutSeparator(name)) continue;
    if (typeof size !== 'number' || !Number.isFinite(size) || size < 0) return `file \`${name}\` of artifact \`${key}\` has no non-negative \`size\``;
    files.push({ name, path, kind, size });
  }
  return files;
}

function isNameWithoutSeparator(name: string): boolean {
  return name !== '.' && name !== '..' && !/[\\/\0]/.test(name);
}

/** A file name with no separator, no NUL, and nothing a flag parser could read as an option. */
export function isPlainFileName(name: string): boolean {
  return name !== '' && isNameWithoutSeparator(name) && !name.startsWith('-') && name.length <= MAX_FILE_FIELD;
}

export interface WorkflowExportAnswer {
  readonly step: string;
  readonly key: string;
  readonly to: string;
  readonly files: number;
  readonly bytes: number;
  readonly archive: boolean;
  /** Files the CLI left out of the export (an unusable name, a link out of the folder); absent from an older CLI. */
  readonly skipped?: number;
}

export function parseWorkflowExport(body: Record<string, unknown>): WorkflowExportAnswer | string {
  const { step, key, to, files, bytes, archive, skipped } = body;
  if (typeof step !== 'string' || typeof key !== 'string' || typeof to !== 'string') return 'no string `step`, `key` and `to`';
  if (typeof files !== 'number' || !Number.isFinite(files) || typeof bytes !== 'number' || !Number.isFinite(bytes)) {
    return 'no numeric `files` and `bytes`';
  }
  if (typeof archive !== 'boolean') return 'no boolean `archive`';
  if (skipped !== undefined && (typeof skipped !== 'number' || !Number.isFinite(skipped) || skipped < 0)) {
    return '`skipped` is not a non-negative number';
  }
  return { step, key, to, files, bytes, archive, ...(skipped !== undefined ? { skipped } : {}) };
}

// ── stream events ─────────────────────────────────────────────────────────────

function parseFinding(raw: unknown, fixed: unknown): WorkflowFinding | string {
  if (!isRecord(raw)) return '`finding` is not an object';
  if (typeof raw['message'] !== 'string') return '`finding` has no string `message`';
  return {
    level: typeof raw['level'] === 'string' ? raw['level'] : 'info',
    category: typeof raw['category'] === 'string' ? raw['category'] : '',
    message: raw['message'].slice(0, MAX_TEXT),
    hint: text(raw['hint']),
    fixed: fixed === true,
  };
}

/**
 * One line of the stream. Returns `null` for an `event` kind this build does not know (the
 * contract's additive rule), or a problem for a known kind with a malformed field.
 */
export function parseWorkflowEvent(raw: Record<string, unknown>): WorkflowEvent | null | string {
  const kind = raw['event'];
  if (typeof kind !== 'string') return null;
  const message = (value: unknown): string | null => (typeof value === 'string' ? value.slice(0, MAX_TEXT) : null);
  switch (kind) {
    case 'run': {
      const workflow = id(raw['workflow']);
      const runId = id(raw['run_id']);
      if (workflow === null || runId === null) return '`run` has no string `workflow` and `run_id`';
      if (!Array.isArray(raw['steps'])) return '`run` has no `steps` array';
      const steps: Extract<WorkflowEvent, { event: 'run' }>['steps'][number][] = [];
      for (const entry of raw['steps'] as unknown[]) {
        if (!isRecord(entry)) return 'a step of `run` is not an object';
        const stepId = id(entry['id']);
        const status = entry['status'] === undefined ? 'pending' : oneOf(STEP_STATUSES, entry['status']);
        if (stepId === null || typeof entry['title'] !== 'string' || status === null)
          return 'a step of `run` has no `id`, `title` and known `status`';
        steps.push({
          id: stepId,
          title: entry['title'],
          approx_minutes: minutes(entry['approx_minutes']),
          status,
        });
      }
      // A tool run names where it writes. The path is the run folder's, checked by main before it is used.
      const destination = raw['destination'] === 'project' || raw['destination'] === 'standalone' ? raw['destination'] : undefined;
      const folder = typeof raw['path'] === 'string' && raw['path'] !== '' && raw['path'].length <= MAX_WRITTEN_PATH && !raw['path'].includes('\0') ? raw['path'] : undefined;
      const label = isRecord(raw) && typeof raw['label'] === 'string' && raw['label'] !== '' ? [...raw['label']].slice(0, WORKFLOW_LABEL_MAX).join('') : undefined;
      const origin = oneOf(ORIGINS, raw['origin']) ?? undefined;
      return {
        event: 'run',
        workflow,
        run_id: runId,
        steps,
        ...(destination !== undefined ? { destination } : {}),
        ...(folder !== undefined ? { path: folder } : {}),
        ...(label !== undefined ? { label } : {}),
        ...(origin !== undefined ? { origin } : {}),
      };
    }
    case 'step': {
      const step = id(raw['step']);
      const status = oneOf(STEP_STATUSES, raw['status']);
      if (step === null || status === null) return '`step` has no `step` id and known `status`';
      const started = seconds(raw['started_at']);
      const finished = seconds(raw['finished_at']);
      if (started === undefined || finished === undefined) return '`step` has a non-numeric timestamp';
      return {
        event: 'step',
        step,
        status,
        started_at: started,
        finished_at: finished,
        message: message(raw['message']),
        ...repairField(raw['repair']),
      };
    }
    case 'substep': {
      const step = id(raw['step']);
      const subId = id(raw['id']);
      const status = oneOf(SUBSTEP_STATUSES, raw['status']);
      if (step === null || subId === null || status === null) return '`substep` has no `step`, `id` and known `status`';
      return {
        event: 'substep',
        step,
        id: subId,
        title: typeof raw['title'] === 'string' ? raw['title'] : subId,
        status,
        message: message(raw['message']),
      };
    }
    case 'finding': {
      const step = id(raw['step']);
      if (step === null) return '`finding` has no `step`';
      const finding = parseFinding(raw['finding'], raw['fixed']);
      if (typeof finding === 'string') return finding;
      return { event: 'finding', step, finding };
    }
    case 'approval': {
      const step = id(raw['step']);
      if (step === null) return '`approval` has no `step`';
      const choices = parseChoices(raw['choices']);
      if (typeof choices === 'string') return `\`approval\`: ${choices}`;
      const preview = parsePreview(raw['preview']);
      if (typeof preview === 'string') return `\`approval\`: ${preview}`;
      return { event: 'approval', step, choices, ...(preview !== undefined ? { preview } : {}) };
    }
    case 'activity': {
      // No step (absent or null) is a message about the run as a whole; a step that is there must be a good id.
      const runLevel = raw['step'] === undefined || raw['step'] === null;
      const step = runLevel ? null : id(raw['step']);
      const level = raw['level'] === undefined ? 'info' : oneOf(ACTIVITY_LEVELS, raw['level']);
      const line = message(raw['message']);
      if ((!runLevel && step === null) || level === null || line === null) return '`activity` has a malformed `step`, or no string `message` and known `level`';
      const detail = message(raw['detail']);
      return { event: 'activity', step, message: line, level, ...(detail !== null && detail !== '' ? { detail } : {}) };
    }
    case 'end': {
      const reason = oneOf(END_REASONS, raw['reason']);
      if (reason === null) return '`end` has an unknown `reason`';
      // A project run carries no written list; a tool run lists what it left uncommitted. Bounded plain text.
      const written = Array.isArray(raw['written'])
        ? strings(raw['written'])
            .filter((entry) => entry !== '' && entry.length <= MAX_WRITTEN_PATH)
            .slice(0, MAX_WRITTEN)
        : undefined;
      const cause = 'stop_cause' in raw ? stopCause(raw['stop_cause']) : undefined;
      return {
        event: 'end',
        reason,
        failed_step: id(raw['failed_step']),
        ...(written !== undefined ? { written } : {}),
        ...(cause !== undefined ? { stop_cause: cause } : {}),
        ...repairField(raw['repair']),
      };
    }
    default:
      return null;
  }
}

// ── argv ──────────────────────────────────────────────────────────────────────

/** One client file: the input key it belongs to and the absolute path main resolved. */
export interface WorkflowInputPath {
  readonly key: string;
  readonly path: string;
}

/** What `preflight` and `run` are called with. Every field is validated by `invocationProblem`. */
export interface WorkflowInvocation {
  readonly workflow: string;
  /** The folder the run is for. Absent for a `standalone` tool: the CLI makes the run folder and names it on the `run` line. */
  readonly path?: string;
  /** A tool's run folder made by the CLI (ADR-0092), sent as `--standalone` and never with a path. */
  readonly standalone?: boolean;
  readonly provider?: string;
  readonly repository?: string;
  readonly visibility?: WorkflowVisibility;
  /** Sent on a start and a preflight; a resume omits it, the CLI reads it from the stored record. */
  readonly mode?: BindMode;
  readonly inputs: readonly WorkflowInputPath[];
  /** Option key to value, sent as `--option key=value`. A resume omits it; the CLI keeps the stored ones. */
  readonly options?: Readonly<Record<string, string>>;
  readonly resume?: boolean;
  /** Sent to the child as `DEVTEAM_RUN_LABEL`; never on a resume, where the CLI keeps the stored label. */
  readonly label?: string;
  /** The absolute path of a pre-run answers file main wrote (ADR-0120), sent as `--answers-file`. Never from the renderer. */
  readonly answersFile?: string;
}

/** Why this invocation may not be built into an argv, or `null`. */
export function invocationProblem(invocation: WorkflowInvocation): string | null {
  if (!WORKFLOW_NAME.test(invocation.workflow)) return 'that is not a workflow name';
  if (invocation.standalone === true) {
    if (invocation.path !== undefined || invocation.resume === true) return 'a standalone run names no folder and is never resumed by flag';
  } else {
    const folder = folderProblem(invocation.path ?? '');
    if (folder !== null) return folder;
  }
  if (invocation.provider !== undefined && !PROVIDERS.includes(invocation.provider as (typeof PROVIDERS)[number])) {
    return `\`${invocation.provider}\` is not a provider this app knows`;
  }
  if (invocation.repository !== undefined) {
    if (!WORKFLOW_REPOSITORY.test(invocation.repository) || /^\.{1,2}$/.test(invocation.repository.split('/')[1] ?? '')) {
      return 'a repository is `owner/name`';
    }
  }
  if (invocation.visibility !== undefined && invocation.visibility !== 'private' && invocation.visibility !== 'public') {
    return 'visibility is private or public';
  }
  if (invocation.mode !== undefined && !isBindMode(invocation.mode)) return 'a bind mode is link, auto, copy or vendored';
  for (const input of invocation.inputs) {
    if (!WORKFLOW_INPUT_KEY.test(input.key)) return 'an input key is lowercase letters, digits, hyphens and underscores';
    const problem = folderProblem(input.path);
    if (problem !== null) return `an input file: ${problem}`;
  }
  if (invocation.label !== undefined && !isWorkflowLabel(invocation.label)) return 'a label is 1 to 80 characters without control characters';
  if (invocation.answersFile !== undefined) {
    if (!isAbsolute(invocation.answersFile) || invocation.answersFile.includes('\0')) return 'an answers file is an absolute path';
    if (invocation.resume === true) return 'a resume takes no answers file';
  }
  for (const [key, value] of Object.entries(invocation.options ?? {})) {
    if (!WORKFLOW_OPTION_KEY.test(key)) return 'an option key is lowercase letters, digits, hyphens and underscores';
    if (!WORKFLOW_OPTION_VALUE.test(value)) return `\`${key}\` has a value that is not a plain token`;
  }
  return null;
}

function commonFlags(invocation: WorkflowInvocation): string[] {
  const args = [invocation.workflow, ...(invocation.standalone === true ? ['--standalone'] : ['--path', invocation.path ?? ''])];
  if (invocation.provider !== undefined) args.push('--provider', invocation.provider);
  if (invocation.repository !== undefined) args.push('--repo', invocation.repository);
  if (invocation.mode !== undefined) args.push('--mode', invocation.mode);
  return args;
}

function inputFlags(invocation: WorkflowInvocation): string[] {
  return invocation.inputs.flatMap((input) => ['--input', `${input.key}=${input.path}`]);
}

function optionFlags(invocation: WorkflowInvocation): string[] {
  return Object.entries(invocation.options ?? {}).flatMap(([key, value]) => ['--option', `${key}=${value}`]);
}

export function preflightArgs(invocation: WorkflowInvocation): string[] {
  return ['workflow', 'preflight', ...commonFlags(invocation), ...inputFlags(invocation), ...optionFlags(invocation)];
}

export function runArgs(invocation: WorkflowInvocation): string[] {
  const args = ['workflow', 'run', ...commonFlags(invocation)];
  if (invocation.visibility !== undefined) args.push('--visibility', invocation.visibility);
  args.push(...inputFlags(invocation), ...optionFlags(invocation));
  if (invocation.answersFile !== undefined) args.push('--answers-file', invocation.answersFile);
  if (invocation.resume === true) args.push('--resume');
  return args;
}

/** `devteam workflow clarify`: the tool's pre-run check, with the earlier answers when there are any (ADR-0120). */
export function clarifyArgs(invocation: WorkflowInvocation): string[] {
  const args = ['workflow', 'clarify', ...commonFlags(invocation), ...inputFlags(invocation), ...optionFlags(invocation)];
  if (invocation.answersFile !== undefined) args.push('--answers-file', invocation.answersFile);
  return args;
}

// ── operations ────────────────────────────────────────────────────────────────

/** The project workflows, or with kind tool the standalone tools (ADR-0092). */
export function workflowList(context: CliContext, kind?: WorkflowKind): Promise<OperationResult<WorkflowList>> {
  return run(context, kind === 'tool' ? ['workflow', 'list', '--kind', 'tool'] : ['workflow', 'list'], parseWorkflowList);
}

export function workflowPreflight(context: CliContext, invocation: WorkflowInvocation): Promise<OperationResult<WorkflowPreflight>> {
  const problem = invocationProblem(invocation);
  if (problem !== null) return refused('workflow preflight', problem);
  return run(context, preflightArgs(invocation), parseWorkflowPreflight);
}

/** Why a workflow flag value may not reach an argv, or null when it is absent or a workflow name. */
function workflowFlagProblem(workflow: string | undefined): string | null {
  return workflow === undefined || WORKFLOW_NAME.test(workflow) ? null : 'that is not a workflow name';
}

/** The stored run record; with a workflow name it is that workflow's own record (a tool's), else the project's. */
export function workflowStatus(context: CliContext, path: string, workflow?: string, runId?: string): Promise<OperationResult<WorkflowStatus>> {
  const problem = folderProblem(path) ?? workflowFlagProblem(workflow) ?? runFlagProblem(runId);
  if (problem !== null) return refused('workflow status', problem);
  return run(
    context,
    ['workflow', 'status', '--path', path, ...(workflow !== undefined ? ['--workflow', workflow] : []), ...(runId !== undefined ? ['--run', runId] : [])],
    parseWorkflowStatus,
  );
}

/** `workflow status` as the CLI wrote it, unparsed: the run log shows fields a newer CLI adds. Never sent to the renderer. */
export function workflowStatusDocument(context: CliContext, path: string, workflow?: string, runId?: string): Promise<OperationResult<Record<string, unknown>>> {
  const problem = folderProblem(path) ?? workflowFlagProblem(workflow) ?? runFlagProblem(runId);
  if (problem !== null) return refused('workflow status', problem);
  return run(
    context,
    ['workflow', 'status', '--path', path, ...(workflow !== undefined ? ['--workflow', workflow] : []), ...(runId !== undefined ? ['--run', runId] : [])],
    (body) => body,
  );
}

/** Why a run id may not reach an argv, or null when it is absent or a run id. */
function runFlagProblem(runId: string | undefined): string | null {
  return runId === undefined || WORKFLOW_RUN_ID.test(runId) ? null : 'that is not a run id';
}

/** `workflow status --all`: every registered project that holds a run record. */
export function workflowRuns(context: CliContext): Promise<OperationResult<WorkflowRunRows>> {
  return run(context, ['workflow', 'status', '--all'], parseWorkflowRunRows);
}

export function parseWorkflowRunRows(body: Record<string, unknown>): WorkflowRunRows | string {
  if (!Array.isArray(body['runs'])) return 'no `runs` array';
  const runs: WorkflowRunRow[] = [];
  for (const entry of body['runs'] as unknown[]) {
    if (!isRecord(entry)) return 'a run row is not an object';
    const projectId = entry['project_id'];
    const path = entry['path'];
    if (typeof projectId !== 'string' || projectId === '' || typeof path !== 'string' || path === '') {
      return 'a run row has no string `project_id` and `path`';
    }
    const count = (value: unknown): number => (typeof value === 'number' && Number.isInteger(value) && value >= 0 ? value : 0);
    const started = seconds(entry['started_at']);
    const finished = seconds(entry['finished_at']);
    runs.push({
      project_id: projectId,
      path,
      workflow: id(entry['workflow']),
      run_id: id(entry['run_id']),
      status: text(entry['status']),
      resumable: entry['resumable'] === true,
      steps_done: count(entry['steps_done']),
      steps_total: count(entry['steps_total']),
      started_at: started ?? null,
      finished_at: finished ?? null,
    });
  }
  return { runs };
}

export function workflowArtifacts(
  context: CliContext,
  path: string,
  step: string,
  workflow?: string,
  runId?: string,
): Promise<OperationResult<WorkflowArtifacts>> {
  const problem = folderProblem(path) ?? workflowFlagProblem(workflow) ?? runFlagProblem(runId);
  if (problem !== null) return refused('workflow artifact', problem);
  if (!WORKFLOW_STEP_ID.test(step)) return refused('workflow artifact', 'that is not a step id');
  return run(
    context,
    ['workflow', 'artifact', step, '--path', path, ...(workflow !== undefined ? ['--workflow', workflow] : []), ...(runId !== undefined ? ['--run', runId] : [])],
    parseWorkflowArtifacts,
  );
}

// ── history and outputs (ADR-0094) ────────────────────────────────────────────

/** An epoch-seconds filter: finite and not negative. */
function periodValue(value: number | undefined): string | null {
  if (value === undefined) return null;
  return Number.isFinite(value) && value >= 0 ? String(value) : 'bad';
}

/** Why a history query may not be built into an argv, or `null`. Every limit is the CLI's own. */
export function historyProblem(query: WorkflowHistoryQuery): string | null {
  for (const workflow of query.workflows ?? []) if (!WORKFLOW_NAME.test(workflow)) return 'that is not a workflow name';
  if (query.kind !== undefined && query.kind !== 'project' && query.kind !== 'tool') return 'a kind is project or tool';
  for (const project of query.projectIds ?? []) if (!WORKFLOW_PROJECT_ID.test(project)) return 'that is not a project id';
  for (const status of query.statuses ?? []) if (!HISTORY_STATUSES.includes(status)) return 'that is not a run status';
  if (periodValue(query.since) === 'bad' || periodValue(query.until) === 'bad') return 'a period bound is a number of seconds';
  if (query.since !== undefined && query.until !== undefined && query.until <= query.since) return 'the period ends before it starts';
  if (query.query !== undefined) {
    const length = [...query.query].length;
    if (length < 1 || length > WORKFLOW_HISTORY_LIMITS.queryMax || LABEL_CONTROL.test(query.query)) return 'a search is 1 to 80 characters';
  }
  if (query.limit !== undefined && (!Number.isInteger(query.limit) || query.limit < 1 || query.limit > WORKFLOW_HISTORY_LIMITS.limitMax)) {
    return 'a page is 1 to 200 runs';
  }
  if (query.cursor !== undefined && (query.cursor.length > WORKFLOW_HISTORY_LIMITS.cursorMax || !HISTORY_CURSOR.test(query.cursor))) return 'that is not a page cursor';
  return null;
}

export function historyArgs(query: WorkflowHistoryQuery): string[] {
  const args = ['workflow', 'history'];
  for (const workflow of query.workflows ?? []) args.push('--workflow', workflow);
  if (query.kind !== undefined) args.push('--kind', query.kind);
  for (const project of query.projectIds ?? []) args.push('--project', project);
  if (query.noProject === true) args.push('--no-project');
  for (const status of query.statuses ?? []) args.push('--status', status);
  if (query.since !== undefined) args.push('--since', String(query.since));
  if (query.until !== undefined) args.push('--until', String(query.until));
  if (query.query !== undefined) args.push(`--query=${query.query}`);
  if (query.limit !== undefined) args.push('--limit', String(query.limit));
  if (query.cursor !== undefined) args.push(`--cursor=${query.cursor}`);
  return args;
}

const FILE_KINDS = ['image', 'html', 'text', 'pdf', 'other'] as const;

export function parseWorkflowHistory(body: Record<string, unknown>): WorkflowHistory | string {
  if (!Array.isArray(body['runs'])) return 'no `runs` array';
  const runs: WorkflowHistoryEntry[] = [];
  for (const entry of body['runs'] as unknown[]) {
    if (!isRecord(entry)) return 'a run is not an object';
    const runId = entry['run_id'];
    const workflow = id(entry['workflow']);
    const path = entry['path'];
    const status = oneOf(HISTORY_STATUSES, entry['status']);
    const started = entry['started_at'];
    if (typeof runId !== 'string' || !WORKFLOW_RUN_ID.test(runId) || workflow === null) return 'a run has no valid `run_id` and `workflow`';
    if (typeof path !== 'string' || path === '' || path.length > MAX_WRITTEN_PATH || path.includes('\0')) return 'a run has no `path`';
    if (status === null || typeof started !== 'number' || !Number.isFinite(started)) return `run \`${runId}\` has no known \`status\` and numeric \`started_at\``;
    const finished = seconds(entry['finished_at']);
    if (finished === undefined) return `run \`${runId}\` has a non-numeric \`finished_at\``;
    const destination = entry['destination'] === 'project' || entry['destination'] === 'standalone' ? entry['destination'] : null;
    const label = typeof entry['label'] === 'string' && entry['label'] !== '' ? [...entry['label']].slice(0, WORKFLOW_LABEL_MAX).join('') : null;
    const waiting = entry['waiting_on'] === 'approval' || entry['waiting_on'] === 'decision' ? entry['waiting_on'] : null;
    const written = entry['written_count'];
    runs.push({
      run_id: runId,
      workflow,
      kind: entry['kind'] === 'tool' ? 'tool' : 'project',
      destination,
      path,
      project_id: id(entry['project_id']),
      provider: text(entry['provider']),
      label,
      origin: oneOf(ORIGINS, entry['origin']) ?? 'cli',
      started_at: started,
      finished_at: finished,
      status,
      failed_step: id(entry['failed_step']),
      waiting_on: waiting,
      stop_cause: stopCause(entry['stop_cause']) ?? null,
      written_count: typeof written === 'number' && Number.isInteger(written) && written >= 0 ? written : 0,
      resumable: entry['resumable'] === true,
      folder_exists: entry['folder_exists'] === true,
      workspace: entry['workspace'] === true,
    });
  }
  const total = body['total'];
  if (typeof total !== 'number' || !Number.isInteger(total) || total < 0) return 'no integer `total`';
  const cursor = body['next_cursor'];
  if (cursor !== null && cursor !== undefined && (typeof cursor !== 'string' || !HISTORY_CURSOR.test(cursor))) return '`next_cursor` is not a cursor';
  const facets = isRecord(body['facets']) ? body['facets'] : {};
  const projects: { project_id: string; path: string }[] = [];
  if (Array.isArray(facets['projects'])) {
    for (const project of facets['projects'] as unknown[]) {
      if (!isRecord(project)) continue;
      const projectId = id(project['project_id']);
      if (projectId !== null && typeof project['path'] === 'string' && project['path'] !== '') projects.push({ project_id: projectId, path: project['path'] });
    }
  }
  return { runs, next_cursor: typeof cursor === 'string' ? cursor : null, total, facets: { projects, standalone: facets['standalone'] === true } };
}

/** `workflow history`: the machine's runs behind the filters, one page. */
export function workflowHistory(context: CliContext, query: WorkflowHistoryQuery): Promise<OperationResult<WorkflowHistory>> {
  const problem = historyProblem(query);
  if (problem !== null) return refused('workflow history', problem);
  return run(context, historyArgs(query), parseWorkflowHistory);
}

export function parseWorkflowOutputs(body: Record<string, unknown>): WorkflowOutputs | string {
  if (!Array.isArray(body['groups'])) return 'no `groups` array';
  const groups: WorkflowOutputGroup[] = [];
  let counted = 0;
  for (const group of body['groups'] as unknown[]) {
    if (!isRecord(group)) return 'a group is not an object';
    const workflow = id(group['workflow']);
    if (workflow === null || !Array.isArray(group['items'])) return 'a group has no `workflow` and `items`';
    const finished = seconds(group['finished_at']);
    if (finished === undefined) return `group \`${workflow}\` has a non-numeric \`finished_at\``;
    const items: WorkflowOutputItem[] = [];
    for (const item of group['items'] as unknown[]) {
      if (!isRecord(item)) return 'an item is not an object';
      // A tool file no artifact names has no step: `null` is a valid answer, an invalid string is not.
      const step = item['step'] === null || item['step'] === undefined ? null : id(item['step']);
      const key = id(item['key']);
      const path = item['path'];
      if ((step === null && item['step'] !== null && item['step'] !== undefined) || key === null || typeof path !== 'string' || path === '' || path.length > MAX_WRITTEN_PATH || path.includes('\0')) {
        return `an item of \`${workflow}\` has no \`step\`, \`key\` and \`path\``;
      }
      items.push({
        step,
        key,
        title: typeof item['title'] === 'string' && item['title'] !== '' ? item['title'].slice(0, 200) : key,
        path,
        type: item['type'] === 'folder' ? 'folder' : 'file',
        kind: oneOf(FILE_KINDS, item['kind']) ?? 'other',
        exists: item['exists'] === true,
      });
    }
    counted += items.length;
    groups.push({
      workflow,
      kind: group['kind'] === 'tool' ? 'tool' : 'project',
      title: typeof group['title'] === 'string' && group['title'] !== '' ? group['title'] : workflow,
      run_id: id(group['run_id']),
      finished_at: finished,
      items,
    });
  }
  const count = body['count'];
  return { groups, count: typeof count === 'number' && Number.isInteger(count) && count >= 0 ? count : counted };
}

/** `workflow outputs`: what a bound project's runs left. The folder is one main verified as a listed project. */
export function workflowOutputs(context: CliContext, path: string): Promise<OperationResult<WorkflowOutputs>> {
  const problem = folderProblem(path);
  if (problem !== null) return refused('workflow outputs', problem);
  return run(context, ['workflow', 'outputs', '--path', path], parseWorkflowOutputs);
}

export interface WorkflowAnswerRequest {
  readonly path: string;
  readonly step: string;
  readonly choice: string;
  readonly notes: string;
}

export interface WorkflowAnswerDocument {
  readonly step: string;
  readonly choice: string;
  readonly label: string;
}

export function parseWorkflowAnswer(body: Record<string, unknown>): WorkflowAnswerDocument | string {
  const { step, choice, label } = body;
  if (typeof step !== 'string' || typeof choice !== 'string') return 'no string `step` and `choice`';
  return { step, choice, label: typeof label === 'string' ? label : '' };
}

/** The argv of `workflow answer`: the subcommand first, every option after it, the folder last. */
export function answerArgs(request: WorkflowAnswerRequest): string[] {
  const args = ['workflow', 'answer', request.step, '--choice', request.choice];
  // A value that starts with a hyphen would be read as another flag; one leading space keeps it a value, and the CLI trims notes.
  if (request.notes !== '') args.push('--notes', request.notes.startsWith('-') ? ` ${request.notes}` : request.notes);
  args.push('--path', request.path);
  return args;
}

/** Why this answer may not be built into an argv, or `null`. */
export function answerProblem(request: WorkflowAnswerRequest): string | null {
  const folder = folderProblem(request.path);
  if (folder !== null) return folder;
  if (!WORKFLOW_STEP_ID.test(request.step)) return 'that is not a step id';
  if (!WORKFLOW_CHOICE_ID.test(request.choice)) return 'that is not a choice';
  if (request.notes.length + (request.notes.startsWith('-') ? 1 : 0) > WORKFLOW_NOTES_MAX) return `notes are at most ${String(WORKFLOW_NOTES_MAX)} characters`;
  if (request.notes.includes('\0')) return 'notes cannot hold a NUL character';
  return null;
}

/** `devteam workflow answer`, as an array; the caller resumes the run afterwards. */
export function workflowAnswer(context: CliContext, request: WorkflowAnswerRequest): Promise<OperationResult<WorkflowAnswerDocument>> {
  const problem = answerProblem(request);
  if (problem !== null) return refused('workflow answer', problem);
  return run(context, answerArgs(request), parseWorkflowAnswer);
}

export interface WorkflowExportRequest {
  readonly path: string;
  readonly step: string;
  readonly key: string;
  /** One file of the directory artifact; absent exports the whole directory as a zip. */
  readonly file?: string;
  /** The absolute destination the user chose in a save dialog. */
  readonly to: string;
  /** Reads this workflow's own record (a tool's); absent reads the project's. */
  readonly workflow?: string;
}

/**
 * Deadline for `workflow export`. It copies or zips a whole artifact folder, which took minutes on
 * Windows for a logo kit: `DEFAULT_TIMEOUT_MS` is sized for a read and killed it.
 */
export const WORKFLOW_EXPORT_TIMEOUT_MS = 5 * 60_000;

const exportContext = (context: CliContext): CliContext => ({ ...context, timeoutMs: context.timeoutMs ?? WORKFLOW_EXPORT_TIMEOUT_MS });

/** `devteam workflow export`, as an array: the destination is the user's own save-dialog choice, replaced without asking again. */
export function workflowExport(context: CliContext, request: WorkflowExportRequest): Promise<OperationResult<WorkflowExportAnswer>> {
  const problem = folderProblem(request.path) ?? workflowFlagProblem(request.workflow);
  if (problem !== null) return refused('workflow export', problem);
  if (!WORKFLOW_STEP_ID.test(request.step)) return refused('workflow export', 'that is not a step id');
  if (request.key === '' || request.key.startsWith('-')) return refused('workflow export', 'that is not an artifact key');
  if (request.file !== undefined && !isPlainFileName(request.file)) return refused('workflow export', 'that is not a plain file name');
  if (!isAbsolute(request.to) || request.to.includes('\0')) return refused('workflow export', 'the destination must be an absolute path');
  const args = ['workflow', 'export', request.step, '--key', request.key];
  if (request.file !== undefined) args.push('--file', request.file);
  args.push('--to', request.to, '--overwrite', '--path', request.path);
  if (request.workflow !== undefined) args.push('--workflow', request.workflow);
  return run(exportContext(context), args, parseWorkflowExport);
}

export interface WorkflowWrittenExportRequest {
  /** The run folder, one main recorded from the CLI's `run` line. */
  readonly path: string;
  readonly workflow: string;
  /** The zip file the user chose in a save dialog. */
  readonly to: string;
}

export interface WorkflowWrittenExportAnswer {
  readonly to: string;
  readonly files: number;
  readonly bytes: number;
  readonly archive: boolean;
  readonly skipped: number;
}

export function parseWorkflowWrittenExport(body: Record<string, unknown>): WorkflowWrittenExportAnswer | string {
  const { to, files, bytes, archive, skipped } = body;
  if (typeof to !== 'string') return 'no string `to`';
  if (typeof files !== 'number' || !Number.isFinite(files) || typeof bytes !== 'number' || !Number.isFinite(bytes)) return 'no numeric `files` and `bytes`';
  if (typeof archive !== 'boolean') return 'no boolean `archive`';
  return { to, files, bytes, archive, skipped: typeof skipped === 'number' && Number.isFinite(skipped) && skipped >= 0 ? skipped : 0 };
}

/**
 * `devteam workflow export --written`: a tool run's results as one zip (`to`, replaced because the
 * save dialog already asked). The CLI's `--to-dir` form is for CLI users; the app never calls it.
 */
export function workflowExportWritten(context: CliContext, request: WorkflowWrittenExportRequest): Promise<OperationResult<WorkflowWrittenExportAnswer>> {
  const problem = folderProblem(request.path) ?? workflowFlagProblem(request.workflow);
  if (problem !== null) return refused('workflow export', problem);
  if (!isAbsolute(request.to) || request.to.includes('\0')) return refused('workflow export', 'the destination must be an absolute path');
  const args = ['workflow', 'export', '--written', '--to', request.to, '--overwrite', '--path', request.path, '--workflow', request.workflow];
  return run(exportContext(context), args, parseWorkflowWrittenExport);
}

export interface WorkflowStreamHandlers {
  readonly onEvent: (event: WorkflowEvent) => void;
  /** A known event kind with a malformed field. The stream continues. */
  readonly onInvalid: (detail: string) => void;
  readonly onEnd: (end: StreamEnd) => void;
}

/**
 * Start `devteam workflow run`, through the same allow-list `run()` enforces. Returns the
 * handle, or the reason it was refused before anything was spawned.
 */
export function startWorkflowRun(
  context: CliContext,
  invocation: WorkflowInvocation,
  handlers: WorkflowStreamHandlers,
  spawnStream: typeof streamDevteam = streamDevteam,
): StreamHandle | string {
  const problem = invocationProblem(invocation);
  if (problem !== null) return problem;
  const args = runArgs(invocation);
  const refusal = argvProblem(args);
  if (refusal !== null) return refusal;
  // A refusal before the first step (a resume the CLI will not continue, a failed preflight) ends
  // the stream with `{"event": "error", "error", "hint"}` and exit 2, with nothing on stderr. Its
  // sentence is what the person needs, so it stands in for the stderr tail the end is told by.
  let streamError: string | null = null;
  // The label and the origin travel in the environment: a `--label` flag would be refused by a CLI that predates it,
  // and an environment variable it does not know is ignored (ADR-0094). A resume keeps the stored label.
  const env: Record<string, string> = {
    ...(context.env ?? {}),
    DEVTEAM_RUN_ORIGIN: 'app',
    ...(invocation.label !== undefined && invocation.resume !== true ? { DEVTEAM_RUN_LABEL: invocation.label } : {}),
  };
  const release = context.enterMutation?.();
  if (context.enterMutation !== undefined && release === null) return 'An integrated update is applying.';
  try {
  return spawnStream({
    binary: context.binary,
    cwd: context.cwd,
    env,
    ...(context.declarationFile !== undefined ? { declarationFile: context.declarationFile } : {}),
    args,
    onEvent: (raw) => {
      if (raw['event'] === 'error') {
        streamError = streamRefusal(raw);
        return;
      }
      const event = parseWorkflowEvent(raw);
      if (event === null) return;
      if (typeof event === 'string') handlers.onInvalid(event);
      else handlers.onEvent(event);
    },
    // Appended, not swapped in: the end is told by the last stderr line, and a real stderr stays above it.
    onEnd: (end) => {
      try {
        handlers.onEnd(streamError !== null && end.kind === 'exited' ? { ...end, stderr: [end.stderr.trimEnd(), streamError].filter((part) => part !== '').join('\n') } : end);
      } finally { release?.(); }
    },
  });
  } catch (error) { release?.(); throw error; }
}

/** One line of `workflow clarify`'s stream (ADR-0120), after the app has bounded it. */
export type ClarifyEvent =
  | { readonly event: 'clarify-start'; readonly tool: string; readonly round: number; readonly cap: number }
  /** `level` and `detail` are kept for the check's downloadable log; the screen shows the message. */
  | { readonly event: 'activity'; readonly message: string; readonly level?: (typeof ACTIVITY_LEVELS)[number]; readonly detail?: string }
  | {
      readonly event: 'clarify-end';
      readonly status: 'clear' | 'questions' | 'cap-reached' | 'failed' | 'stdin-closed';
      readonly round: number;
      readonly questions: readonly ToolClarifyQuestion[];
      readonly message: string | null;
      readonly signin: string | null;
      /** The session's own explanation of a failure. Absent when the CLI sent none. */
      readonly answer?: string;
      readonly repair?: RepairKind;
    };

const CLARIFY_STATUSES = ['clear', 'questions', 'cap-reached', 'failed', 'stdin-closed'] as const;
const MAX_CLARIFY_QUESTIONS = 30;
/** A sign-in command is shown to be copied: one line of printable characters. */
const SIGNIN_COMMAND = /^[\x20-\x7e]{1,200}$/;
/** The CLI bounds `answer` too; the app does not rely on it. Counted in code points, as the CLI counts. */
const MAX_CLARIFY_EXPLANATION = 1000;

/** `answer` as one bounded line of plain text, or nothing. Never a reason to refuse the event it came in. */
function clarifyExplanation(raw: unknown): string | undefined {
  if (typeof raw !== 'string') return undefined;
  // Twice the cap in UTF-16 units covers the cap in code points without walking an unbounded string.
  const points = Array.from(raw.slice(0, 2 * MAX_CLARIFY_EXPLANATION + 2).replace(/[\p{Cc}\p{Cf}\p{Zl}\p{Zp}]/gu, ' ').trim());
  if (points.length === 0) return undefined;
  return points.length <= MAX_CLARIFY_EXPLANATION ? points.join('') : points.slice(0, MAX_CLARIFY_EXPLANATION - 1).join('') + '…';
}

/**
 * One line of the check's stream. `null` for an `event` kind this build does not know, or a problem for a known kind with a
 * malformed field. A question that is not plain bounded text makes the whole `clarify-end` malformed: nothing unvalidated is shown.
 */
export function parseClarifyEvent(raw: Record<string, unknown>): ClarifyEvent | null | string {
  switch (raw['event']) {
    case 'clarify-start': {
      const tool = id(raw['tool']);
      const round = raw['round'];
      const cap = raw['cap'];
      if (tool === null || typeof round !== 'number' || !Number.isInteger(round) || typeof cap !== 'number' || !Number.isInteger(cap)) {
        return '`clarify-start` has no string `tool` and integer `round` and `cap`';
      }
      return { event: 'clarify-start', tool, round, cap };
    }
    case 'activity': {
      const message = raw['message'];
      if (typeof message !== 'string') return '`activity` has no string `message`';
      const level = oneOf(ACTIVITY_LEVELS, raw['level']);
      const detail = typeof raw['detail'] === 'string' ? raw['detail'].slice(0, 2000) : '';
      return {
        event: 'activity',
        message: message.replace(/[\p{Cc}\p{Cf}]/gu, ' ').trim().slice(0, 300),
        ...(level !== null ? { level } : {}),
        ...(detail !== '' ? { detail } : {}),
      };
    }
    case 'clarify-end': {
      const status = oneOf(CLARIFY_STATUSES, raw['status']);
      const round = raw['round'];
      if (status === null) return '`clarify-end` has an unknown `status`';
      if (typeof round !== 'number' || !Number.isInteger(round) || round < 0 || round > CLARIFY_ROUND_CAP) return '`clarify-end` has no `round` between 0 and the cap';
      const rawQuestions = raw['questions'] === undefined ? [] : raw['questions'];
      if (!Array.isArray(rawQuestions) || rawQuestions.length > MAX_CLARIFY_QUESTIONS) return '`clarify-end` has a `questions` that is not a short array';
      const questions: ToolClarifyQuestion[] = [];
      const seen = new Set<string>();
      for (const entry of rawQuestions as unknown[]) {
        if (!isRecord(entry)) return 'a question is not an object';
        const { n, id: questionId, step, text: questionText, recommended } = entry;
        if (typeof n !== 'number' || !Number.isInteger(n) || n < 1 || n > MAX_CLARIFY_QUESTIONS) return 'a question has no `n`';
        if (typeof questionId !== 'string' || !CLARIFY_ITEM_ID.test(questionId) || seen.has(questionId)) return 'a question has no unique, valid `id`';
        if (typeof step !== 'string' || !WORKFLOW_STEP_ID.test(step) || !questionId.startsWith(step + '.')) return 'a question has no `step` its `id` belongs to';
        if (!isPlainText(questionText, CLARIFY_QUESTION_MAX)) return 'a question has no plain `text` within its limit';
        if (recommended !== null && recommended !== undefined && !isPlainText(recommended, CLARIFY_RECOMMENDED_MAX)) return 'a question has a `recommended` that is not plain text within its limit';
        seen.add(questionId);
        questions.push({ n, id: questionId, step, text: questionText, recommended: typeof recommended === 'string' ? recommended : null });
      }
      const signin = typeof raw['signin'] === 'string' && SIGNIN_COMMAND.test(raw['signin']) ? raw['signin'] : null;
      const answer = clarifyExplanation(raw['answer']);
      return { event: 'clarify-end', status, round, questions, message: streamRefusal({ error: raw['message'] }), signin, ...(answer !== undefined ? { answer } : {}), ...repairField(raw['repair']) };
    }
    default:
      return null;
  }
}

export interface ClarifyStreamHandlers {
  readonly onEvent: (event: ClarifyEvent) => void;
  /** A known event kind with a malformed field. The stream continues. */
  readonly onInvalid: (detail: string) => void;
  readonly onEnd: (end: StreamEnd, refusal: string | null) => void;
}

/**
 * Start `devteam workflow clarify` (ADR-0120) through the same allow-list `run()` enforces. Stopping it is
 * `handle.stop('cancel')`: the line, then closing stdin. Returns the handle, or why nothing was spawned.
 */
export function startWorkflowClarify(
  context: CliContext,
  invocation: WorkflowInvocation,
  handlers: ClarifyStreamHandlers,
  spawnStream: typeof streamDevteam = streamDevteam,
): StreamHandle | string {
  const problem = invocationProblem(invocation);
  if (problem !== null) return problem;
  if (invocation.resume === true || invocation.label !== undefined) return 'a check takes no resume and no label';
  const args = clarifyArgs(invocation);
  const refusal = argvProblem(args);
  if (refusal !== null) return refusal;
  let streamError: string | null = null;
  const release = context.enterMutation?.();
  if (context.enterMutation !== undefined && release === null) return 'An integrated update is applying.';
  try {
    return spawnStream({
      binary: context.binary,
      cwd: context.cwd,
      env: { ...(context.env ?? {}), DEVTEAM_RUN_ORIGIN: 'app' },
      ...(context.declarationFile !== undefined ? { declarationFile: context.declarationFile } : {}),
      args,
      onEvent: (raw) => {
        if (raw['event'] === 'error') {
          streamError = streamRefusal(raw);
          return;
        }
        const event = parseClarifyEvent(raw);
        if (event === null) return;
        if (typeof event === 'string') handlers.onInvalid(event);
        else handlers.onEvent(event);
      },
      onEnd: (end) => {
        try {
          handlers.onEnd(end, streamError);
        } finally {
          release?.();
        }
      },
    });
  } catch (error) {
    release?.();
    throw error;
  }
}

/** The one-line sentence of the stream's terminal `error` event: its error, then its hint. */
export function streamRefusal(raw: Record<string, unknown>): string | null {
  // Whitespace collapses to one space; any other control or format character (bidi included) goes.
  const plain = (value: unknown): string | null => {
    if (typeof value !== 'string') return null;
    const line = value.replace(/\s+/g, ' ').replace(/[\p{Cc}\p{Cf}]/gu, '').trim();
    return line === '' ? null : line.slice(0, MAX_TEXT);
  };
  const error = plain(raw['error']);
  if (error === null) return null;
  const hint = plain(raw['hint']);
  return hint === null ? error : `${error}. ${hint}`;
}
