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
  WorkflowArtifact,
  WorkflowApprovalChoice,
  WorkflowApprovalPreview,
  WorkflowArtifactFile,
  WorkflowArtifacts,
  WorkflowDefinition,
  WorkflowEvent,
  WorkflowFinding,
  WorkflowKind,
  WorkflowList,
  WorkflowOptionDefinition,
  WorkflowPreflight,
  WorkflowRecordedAnswer,
  WorkflowRecordStep,
  WorkflowRunRecord,
  WorkflowRunRow,
  WorkflowRunRows,
  WorkflowStatus,
  WorkflowStepStatus,
  WorkflowSubstepStatus,
  WorkflowVisibility,
} from '../shared/api.js';
import { WORKFLOW_NOTES_MAX } from '../shared/api.js';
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
  return { workflows };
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
    });
  }
  return { ready: body['ready'], checks };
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
  };
  return { run: record };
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
      return {
        event: 'run',
        workflow,
        run_id: runId,
        steps,
        ...(destination !== undefined ? { destination } : {}),
        ...(folder !== undefined ? { path: folder } : {}),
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
      const step = id(raw['step']);
      const level = raw['level'] === undefined ? 'info' : oneOf(ACTIVITY_LEVELS, raw['level']);
      const line = message(raw['message']);
      if (step === null || level === null || line === null) return '`activity` has no `step`, string `message` and known `level`';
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
      return { event: 'end', reason, failed_step: id(raw['failed_step']), ...(written !== undefined ? { written } : {}) };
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
  if (invocation.resume === true) args.push('--resume');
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
export function workflowStatus(context: CliContext, path: string, workflow?: string): Promise<OperationResult<WorkflowStatus>> {
  const problem = folderProblem(path) ?? workflowFlagProblem(workflow);
  if (problem !== null) return refused('workflow status', problem);
  return run(context, ['workflow', 'status', '--path', path, ...(workflow !== undefined ? ['--workflow', workflow] : [])], parseWorkflowStatus);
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

export function workflowArtifacts(context: CliContext, path: string, step: string, workflow?: string): Promise<OperationResult<WorkflowArtifacts>> {
  const problem = folderProblem(path) ?? workflowFlagProblem(workflow);
  if (problem !== null) return refused('workflow artifact', problem);
  if (!WORKFLOW_STEP_ID.test(step)) return refused('workflow artifact', 'that is not a step id');
  return run(context, ['workflow', 'artifact', step, '--path', path, ...(workflow !== undefined ? ['--workflow', workflow] : [])], parseWorkflowArtifacts);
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
  return run(context, args, parseWorkflowExport);
}

export interface WorkflowWrittenExportRequest {
  /** The run folder, one main recorded from the CLI's `run` line. */
  readonly path: string;
  readonly workflow: string;
  /** Exactly one: the zip file the user chose in a save dialog, or an existing folder they chose. */
  readonly to?: string;
  readonly toDir?: string;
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
 * save dialog already asked) or as a new folder inside an existing one (`toDir`, never replaced).
 */
export function workflowExportWritten(context: CliContext, request: WorkflowWrittenExportRequest): Promise<OperationResult<WorkflowWrittenExportAnswer>> {
  const problem = folderProblem(request.path) ?? workflowFlagProblem(request.workflow);
  if (problem !== null) return refused('workflow export', problem);
  if ((request.to === undefined) === (request.toDir === undefined)) return refused('workflow export', 'name a zip file or a folder, not both');
  const destination = request.to ?? request.toDir ?? '';
  if (!isAbsolute(destination) || destination.includes('\0')) return refused('workflow export', 'the destination must be an absolute path');
  const args = ['workflow', 'export', '--written'];
  if (request.to !== undefined) args.push('--to', request.to, '--overwrite');
  else args.push('--to-dir', destination);
  args.push('--path', request.path, '--workflow', request.workflow);
  return run(context, args, parseWorkflowWrittenExport);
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
  return spawnStream({
    binary: context.binary,
    cwd: context.cwd,
    ...(context.env !== undefined ? { env: context.env } : {}),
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
    onEnd: (end) =>
      handlers.onEnd(streamError !== null && end.kind === 'exited' ? { ...end, stderr: [end.stderr.trimEnd(), streamError].filter((part) => part !== '').join('\n') } : end),
  });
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
