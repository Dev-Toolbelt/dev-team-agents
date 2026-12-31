/**
 * The text file **Download log** writes: one run, or one pre-run check, for a person to read and paste into a support
 * message. Labels are fixed English so any log reads the same. Built from what main holds and the CLI's record, never
 * from text the renderer sends; the home folder reads `~` and secret-shaped strings are redacted.
 */

import { win32 } from 'node:path';

import type { WorkflowSnapshot } from '../shared/api.js';
import { redact, stripInvisible } from './redact.js';

/** The most activity lines main keeps of one run or check; older ones are counted, not kept. */
export const JOURNAL_LINE_LIMIT = 5_000;
/** And the most text: main holds a few dozen journals at once. */
export const JOURNAL_CHAR_LIMIT = 1_000_000;
/** The CLI keeps at most this many events per step in a run record (`KEPT_EVENTS_PER_STEP`). */
const RECORD_EVENTS_PER_STEP = 300;

export interface LogLine {
  /** Epoch milliseconds when main read it, or `null` for a line that carries no time. */
  readonly at: number | null;
  readonly level: string;
  readonly step: string | null;
  readonly message: string;
  readonly detail?: string;
}

export interface LogExit {
  readonly code: number | null;
  readonly signal: string | null;
  readonly stderr: string;
}

/** What a run or a check was started with. */
export interface LogLaunch {
  readonly workflow: string;
  readonly provider: string | null;
  readonly inputs: readonly string[];
  readonly options: Readonly<Record<string, string>>;
}

export interface RunJournal {
  readonly startedAt: number;
  endedAt: number | null;
  readonly lines: LogLine[];
  dropped: number;
  /** The text `lines` hold, messages and details. */
  chars: number;
  exit: LogExit | null;
  launch: LogLaunch | null;
}

export interface CheckJournal extends RunJournal {
  readonly path: string | null;
  readonly answers: readonly { readonly question: string; readonly answer: string | null }[];
  status: string;
  message: string;
  explanation: string | null;
}

export const newJournal = (startedAt: number, launch: LogLaunch | null = null): RunJournal => ({ startedAt, endedAt: null, lines: [], dropped: 0, chars: 0, exit: null, launch });

const sizeOf = (line: LogLine): number => line.message.length + (line.detail?.length ?? 0);

export function journalLine(journal: RunJournal, line: LogLine): void {
  journal.lines.push(line);
  journal.chars += sizeOf(line);
  while (journal.lines.length > 1 && (journal.lines.length > JOURNAL_LINE_LIMIT || journal.chars > JOURNAL_CHAR_LIMIT)) {
    journal.chars -= sizeOf(journal.lines.shift() as LogLine);
    journal.dropped += 1;
  }
}

export interface LogEnvironment {
  readonly appVersion: string;
  readonly cliVersion: string | null;
  readonly coreVersion: string | null;
  readonly system: string;
  readonly home: string;
  /** The account's own name, hidden where a domain precedes it. */
  readonly user?: string;
  /** Other names of the home folder, such as the Windows 8.3 form. */
  readonly homeAliases?: readonly string[];
  /** Windows paths match whatever their case. */
  readonly caseInsensitivePaths: boolean;
}

type Raw = Readonly<Record<string, unknown>>;
const isRaw = (value: unknown): value is Raw => typeof value === 'object' && value !== null && !Array.isArray(value);
const rows = (value: unknown): readonly Raw[] => (Array.isArray(value) ? (value as unknown[]).filter(isRaw) : []);
const str = (value: unknown): string | null => (typeof value === 'string' && value !== '' ? value : null);
const num = (value: unknown): number | null => (typeof value === 'number' && Number.isFinite(value) ? value : null);
const texts = (value: unknown): readonly string[] => (Array.isArray(value) ? (value as unknown[]).filter((entry): entry is string => typeof entry === 'string') : []);

/** The unprinted fields whose value is shown; any other, from a newer CLI, is named without it (ADR-0015 § 7). */
const SHOWN = new Set(['exit_code']);

function extras(source: Raw, known: readonly string[]): string[] {
  return Object.entries(source)
    .filter(([key]) => !known.includes(key))
    .map(([key, value]) => (SHOWN.has(key) && (typeof value === 'number' || typeof value === 'string') ? `${key}: ${String(value)}` : `${key} (value not shown)`));
}

const RECORD_KEYS = ['environment', 'workflow', 'run_id', 'provider', 'repository', 'repo', 'visibility', 'mode', 'options', 'answers', 'steps', 'resumable', 'label', 'origin', 'stop_cause', 'inputs', 'inputs_dir', 'written', 'clarification', 'status', 'started_at', 'finished_at', 'schema', 'ok'];
const STEP_KEYS = ['id', 'title', 'status', 'started_at', 'finished_at', 'message', 'events', 'approx_minutes', 'repair', 'choices', 'preview'];
const EVENT_KEYS = ['event', 'step', 'message', 'level', 'detail', 'id', 'title', 'status', 'finding', 'seq', 'at', 'time', 'ts'];

/** What the record says the run ran on: the versions of the machine that ran it, not of the one reading it. */
function ranOn(record: Raw | null): { readonly lines: readonly string[]; readonly environment: (base: LogEnvironment) => LogEnvironment } {
  const said = isRaw(record?.['environment']) ? record['environment'] : {};
  const tool = str(said['provider_version']);
  return {
    lines: tool === null ? [] : [`AI tool version: ${tool}`],
    environment: (base) => ({
      ...base,
      cliVersion: str(said['devteam_cli']) ?? base.cliVersion,
      coreVersion: str(said['devteam_core']) ?? base.coreVersion,
      system: str(said['os']) ?? base.system,
    }),
  };
}

/** Epoch seconds or milliseconds, as milliseconds. */
const millis = (value: number): number => (value > 1e11 ? value : value * 1000);

/** Epoch seconds or milliseconds as `2026-12-30 14:03:05Z`. */
function time(value: number | null | undefined): string | null {
  if (value === null || value === undefined) return null;
  const date = new Date(millis(value));
  return Number.isNaN(date.getTime()) ? null : date.toISOString().replace('T', ' ').replace(/\.\d+Z$/, 'Z');
}

function duration(from: number | null, to: number | null): string {
  if (from === null || to === null || to < from) return '';
  const seconds = Math.round(to - from);
  return seconds < 60 ? `${seconds}s` : `${Math.floor(seconds / 60)}m ${seconds % 60}s`;
}

const indent = (text: string): string => text.split(/\r?\n/).map((line) => `    ${line}`).join('\n');

/** The record's stored events as log lines; a time or any other new field on an event is kept. */
function recordLines(record: Raw | null): { readonly lines: LogLine[]; readonly capped: boolean } {
  let capped = false;
  const lines: LogLine[] = [];
  for (const step of rows(record?.['steps'])) {
    const events = rows(step['events']);
    if (events.length >= RECORD_EVENTS_PER_STEP) capped = true;
    for (const event of events) {
      if (event['event'] !== 'activity') continue;
      const at = num(event['at']) ?? num(event['time']) ?? num(event['ts']);
      const detail = [str(event['detail']), ...extras(event, EVENT_KEYS)].filter((part): part is string => part !== null).join('\n');
      lines.push({
        at: at === null ? null : millis(at),
        level: str(event['level']) ?? 'info',
        step: str(step['id']),
        message: str(event['message']) ?? '',
        ...(detail !== '' ? { detail } : {}),
      });
    }
  }
  return { lines, capped };
}

export interface RunLogSource {
  readonly path: string;
  readonly standalone: boolean;
  readonly snapshot: WorkflowSnapshot | null;
  readonly journal: RunJournal | null;
  /** The CLI's stored record of this very run, as it wrote it, or `null`. */
  readonly record: Raw | null;
}

function section(title: string, body: readonly string[]): string[] {
  return ['', `== ${title} ==`, ...(body.length > 0 ? body : ['(none)'])];
}

function activitySection(live: readonly LogLine[], dropped: number, record: Raw | null): string[] {
  const stored = recordLines(record);
  const useStored = stored.lines.length > live.length;
  // The record keeps lines per step only: what main heard about the run as a whole stays on top.
  const lines = useStored ? [...live.filter((line) => line.step === null), ...stored.lines] : live;
  const notes = [
    ...(useStored && stored.capped ? [`Note: the stored record keeps at most ${RECORD_EVENTS_PER_STEP} events per step; some lines were dropped.`] : []),
    ...(!useStored && dropped > 0 ? [`Note: ${dropped} earlier lines were dropped by the app's cap.`] : []),
  ];
  return section('Activity', [
    ...notes,
    ...lines.flatMap((line) => {
      const head = `[${time(line.at) ?? 'time unknown'}] ${line.level.toUpperCase()}${line.step === null ? '' : ` (${line.step})`} ${line.message}`;
      return line.detail === undefined ? [head] : [head, indent(line.detail)];
    }),
  ]);
}

function findingLines(snapshot: WorkflowSnapshot | null, record: Raw | null): string[] {
  const live = (snapshot?.steps ?? []).flatMap((step) => step.findings.map((finding) => ({ step: step.id, finding: { ...finding } })));
  const stored = rows(record?.['steps']).flatMap((step) =>
    rows(step['events']).flatMap((event) => (event['event'] === 'finding' && isRaw(event['finding']) ? [{ step: str(step['id']) ?? '?', finding: event['finding'] }] : [])),
  );
  return (stored.length > live.length ? stored : live).map(({ step, finding }) => {
    const hint = str(finding['hint']);
    return `- (${step}) ${str(finding['level']) ?? ''} ${str(finding['category']) ?? ''}: ${str(finding['message']) ?? ''}${hint === null ? '' : ` | hint: ${hint}`}${finding['fixed'] === true ? ' [fixed]' : ''}`;
  });
}

function questionLines(clarification: unknown): string[] {
  if (!isRaw(clarification)) return [];
  return [
    `Outcome: ${str(clarification['outcome']) ?? '?'}, rounds: ${String(num(clarification['rounds']) ?? '?')}`,
    ...rows(clarification['items']).flatMap((item) => {
      const recommended = str(item['recommended']);
      return [`Q: ${str(item['question']) ?? ''}`, `A: ${str(item['answer']) ?? (recommended === null ? '(none)' : `(recommendation) ${recommended}`)}`];
    }),
  ];
}

const inputNames = (inputs: unknown): string[] => (isRaw(inputs) ? Object.entries(inputs).flatMap(([key, files]) => texts(files).map((file) => `- ${key}: ${win32.basename(file)}`)) : []);

const exitLine = (journal: RunJournal | null): string[] =>
  journal?.exit == null ? [] : [`Exit code: ${journal.exit.code ?? 'none'}${journal.exit.signal !== null ? ` (signal ${journal.exit.signal})` : ''}`];

const stderrSection = (journal: RunJournal | null): string[] => {
  const stderr = journal?.exit?.stderr.trim() ?? '';
  return stderr === '' ? [] : section('Process output (stderr)', [indent(stderr)]);
};

export function buildRunLog(source: RunLogSource, environment: LogEnvironment): string {
  const { snapshot, journal, record } = source;
  const end = snapshot?.end ?? null;
  const stored = rows(record?.['steps']);
  const ids = [...new Set([...(snapshot?.steps.map((step) => step.id) ?? []), ...stored.map((step) => str(step['id']) ?? '?')])];
  const steps = ids.map((id) => {
    const live = snapshot?.steps.find((step) => step.id === id);
    const kept = stored.find((step) => step['id'] === id);
    return { id, live, kept, started: live?.started_at ?? num(kept?.['started_at']), finished: live?.finished_at ?? num(kept?.['finished_at']) };
  });
  const started = steps.find((step) => step.started !== null)?.started ?? (journal === null ? null : journal.startedAt);
  const finished = [...steps].reverse().find((step) => step.finished !== null)?.finished ?? journal?.endedAt ?? null;
  const running = snapshot !== null && end === null;
  const neverStarted = record === null && (snapshot === null || (snapshot.run_id === null && snapshot.steps.length === 0));
  const failed = end?.failed_step ?? str(stored.find((step) => step['status'] === 'failed')?.['id']);
  const status = running ? snapshot.state : neverStarted ? `did not start (${end?.reason ?? 'refused'})` : (end?.reason ?? str(record?.['status']) ?? (failed === null ? 'ended' : 'failed'));
  const failedStep = steps.find((step) => step.id === failed);
  const lastError = [...(journal?.lines ?? [])].reverse().find((line) => line.level === 'error');
  const final = [snapshot?.problem, failedStep?.live?.message, str(failedStep?.kept?.['message']), lastError?.message].filter(
    (entry): entry is string => typeof entry === 'string' && entry !== '',
  );
  const storedInputs = inputNames(record?.['inputs']);
  const ran = ranOn(record);
  const live: readonly LogLine[] =
    journal?.lines ?? (snapshot?.activity ?? []).map((entry) => ({ at: null, level: entry.level, step: entry.step, message: entry.message, ...(entry.detail !== undefined ? { detail: entry.detail } : {}) }));

  const lines = [
    ...header('devteam run log', ran.environment(environment)),
    `AI tool: ${str(record?.['provider']) ?? journal?.launch?.provider ?? 'unknown'}`,
    ...ran.lines,
    `Workflow: ${snapshot?.workflow ?? str(record?.['workflow']) ?? journal?.launch?.workflow ?? 'unknown'}`,
    `Run id: ${snapshot?.run_id ?? str(record?.['run_id']) ?? '(none: the run never started)'}`,
    `Label: ${snapshot?.label ?? str(record?.['label']) ?? '(none)'}`,
    `Destination: ${source.standalone ? 'standalone' : 'project'}${source.path === '' ? '' : ` ${source.path}`}`,
    `Started: ${time(started) ?? 'unknown'}`,
    `Ended: ${running ? 'still running' : (time(finished) ?? 'unknown')}`,
    `Status: ${status}`,
    `Failed step: ${failed ?? '(none)'}`,
    ...(end?.stop_cause != null ? [`Stop cause: ${end.stop_cause}`] : []),
    ...exitLine(journal),
    ...(record === null ? [] : extras(record, RECORD_KEYS)),
    'Final message:',
    indent(final.length > 0 ? [...new Set(final)].join('\n') : '(none)'),
    ...section(
      'Steps',
      steps.flatMap((step, index) => {
        const { id, live: now, kept } = step;
        const took = duration(step.started, step.finished);
        const message = now?.message ?? str(kept?.['message']);
        return [
          `${index + 1}. ${id}${now === undefined || now.title === id ? '' : ` (${now.title})`}: ${now?.status ?? str(kept?.['status']) ?? 'unknown'}${took === '' ? '' : `, ${took}`}`,
          ...(message === null ? [] : [indent(message)]),
          ...(kept === undefined ? [] : extras(kept, STEP_KEYS).map((entry) => `    ${entry}`)),
        ];
      }),
    ),
    ...activitySection(live, journal?.dropped ?? Math.max(0, (snapshot?.activity[0]?.seq ?? 1) - 1), record),
    ...section('Findings', findingLines(snapshot, record)),
    ...section('Questions before the run', questionLines(record?.['clarification'])),
    ...section('Inputs (file names)', storedInputs.length > 0 ? storedInputs : (journal?.launch?.inputs ?? []).map((name) => `- ${name}`)),
    ...section('Outputs', (end?.written ?? texts(record?.['written'])).map((file) => `- ${file}`)),
    ...stderrSection(journal),
  ];
  return compose(lines, environment);
}

export function buildCheckLog(check: CheckJournal, environment: LogEnvironment): string {
  const options = Object.entries(check.launch?.options ?? {}).map(([key, value]) => `${key}=${value}`);
  const lines = [
    ...header('devteam pre-run check log', environment),
    `AI tool: ${check.launch?.provider ?? 'unknown'}`,
    `Workflow: ${check.launch?.workflow ?? 'unknown'}`,
    `Destination: ${check.path === null ? 'standalone' : `project ${check.path}`}`,
    `Options: ${options.join(', ') || '(none)'}`,
    `Started: ${time(check.startedAt) ?? 'unknown'}`,
    `Ended: ${time(check.endedAt) ?? 'unknown'}`,
    `Status: ${check.status}`,
    ...exitLine(check),
    'Final message:',
    indent(check.message === '' ? '(none)' : check.message),
    ...(check.explanation === null ? [] : ['What the session said:', indent(check.explanation)]),
    ...activitySection(check.lines, check.dropped, null),
    ...section('Answers sent', check.answers.flatMap((item) => [`Q: ${item.question}`, `A: ${item.answer ?? '(none)'}`])),
    ...section('Inputs (file names)', (check.launch?.inputs ?? []).map((name) => `- ${name}`)),
    ...stderrSection(check),
  ];
  return compose(lines, environment);
}

function header(title: string, environment: LogEnvironment): string[] {
  return [
    title,
    'This log can contain client data. Review it before sharing.',
    '',
    `App version: ${environment.appVersion}`,
    `devteam CLI version: ${environment.cliVersion ?? 'unknown'}`,
    `devteam core version: ${environment.coreVersion ?? 'unknown'}`,
    `System: ${environment.system}`,
  ];
}

/** Everything a viewer may draw as a new line. */
const BREAKS = /\r\n|[\n\r\v\f\u0085\u2028\u2029]/;

/** An entry's continuation lines are indented, so no message can pass for a line of the log. */
const contain = (entry: string): string => entry.split(BREAKS).map((line, index) => (index === 0 || line.startsWith('    ') ? line : `    ${line}`)).join('\n');

/** Entry by entry, so a key marker that is never closed, or never opened, costs its own entry and no other. */
const compose = (lines: readonly string[], environment: LogEnvironment): string => lines.map((entry) => scrub(contain(entry), environment)).join('\n') + '\n';

const escaped = (text: string): string => text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

/**
 * The home folder as it is written natively, with either slash, in JSON, from Git Bash, WSL and Cygwin, and
 * URL-encoded. Longest first.
 */
function spellingsOf(home: string): readonly string[] {
  const forward = home.replaceAll('\\', '/');
  const drive = /^([a-z]):\/(.+)$/i.exec(forward);
  const unix = drive === null ? [] : ['', '/mnt', '/cygdrive'].map((root) => `${root}/${drive[1]}/${drive[2]}`);
  const encoded = [home, forward].flatMap((spelling) => [encodeURIComponent(spelling), encodeURI(spelling)]);
  return [home, forward, home.replaceAll('\\', '\\\\'), ...unix, ...encoded];
}

/** `C:\Users\<name>`, `/home/<name>` and their like: the folder of any other account. A name with spaces needs a separator after it. */
const OTHER_ACCOUNT =
  /(\\+[Uu][Ss][Ee][Rr][Ss]\\+|[A-Za-z]:\/+[Uu][Ss][Ee][Rr][Ss]\/+|(?<![\w.-])(?:(?:\/mnt|\/cygdrive)?\/[A-Za-z])?\/(?:Users|home)\/)(?!(?:Public|Default|Shared|All Users)(?![\w.-]))(?:[^\\/\s"':<>|*?]+(?: [^\\/\s"':<>|*?]+){0,2}(?=[\\/])|[^\\/\s"',;:<>|*?()[\]]+)/g;

/** The same account in a dashed folder name (`C--Users-<name>-…`): the segment after `Users`, up to the next dash. */
const DASHED_ACCOUNT = /(--[Uu][Ss][Ee][Rr][Ss]-)(?!(?:Public|Default|Shared)(?![A-Za-z0-9_]))[^-\\/\s"'<>:]+/g;

/** The home folder as `~`, account names as `<user>`, then the secrets. */
function scrub(text: string, environment: LogEnvironment): string {
  let out = stripInvisible(text);
  const flags = environment.caseInsensitivePaths ? 'gi' : 'g';
  if (environment.home.length > 1) {
    const homes = [environment.home, ...(environment.homeAliases ?? [])];
    const spellings = [...new Set(homes.flatMap(spellingsOf))].sort((a, b) => b.length - a.length);
    for (const home of spellings) out = out.replace(new RegExp(`${escaped(home)}(?![\\w-])`, flags), '~');
    // Tools name a folder's cache after its path with every separator a dash (`C--Users-<name>-…`).
    for (const home of homes) {
      const dashed = home.replace(/[^A-Za-z0-9]/g, '-');
      const parent = dashed.slice(0, home.split(/[\\/]/).slice(0, -1).join('-').length + 1);
      out = out.replace(new RegExp(`${escaped(dashed)}(?![A-Za-z0-9_])`, flags), `${parent}<user>`);
    }
  }
  const user = environment.user ?? '';
  if (user.length > 1) out = out.replace(new RegExp(`(?<=[A-Za-z0-9]\\\\{1,2})${escaped(user)}(?![\\w.-])`, flags), '<user>');
  return redact(out.replace(OTHER_ACCOUNT, '$1<user>').replace(DASHED_ACCOUNT, '$1<user>'));
}

export function logFileName(workflow: string, at: Date): string {
  const two = (value: number): string => String(value).padStart(2, '0');
  const stamp = `${at.getFullYear()}${two(at.getMonth() + 1)}${two(at.getDate())}-${two(at.getHours())}${two(at.getMinutes())}${two(at.getSeconds())}`;
  const name = workflow.toLowerCase().replace(/[^a-z0-9-]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 60);
  return `devteam-log-${name || 'run'}-${stamp}.txt`;
}
