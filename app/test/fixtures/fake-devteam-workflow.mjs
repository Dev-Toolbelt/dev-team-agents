#!/usr/bin/env node
/**
 * A fake `devteam` for the project-workflow tests (ADR-0073): `workflow list|preflight|status|
 * artifact` answer one document each, and `workflow run` streams JSON Lines the way the CLI does.
 *
 * Every call appends its argv, as one JSON line, to the file named by `FAKE_WORKFLOW_LOG`.
 * `FAKE_WORKFLOW_MODE` picks what `run` does:
 *   complete    — a full run, ending `completed`, exit 0.
 *   wait        — starts a step and waits for stdin to close, then ends `stdin-closed` like the CLI.
 *   die         — starts a step and exits 1 without an `end` line.
 *   needs-input — ends `needs-input` with a failed step named.
 *   unknown     — mixes an unknown event kind, unknown keys and a malformed `step` into a run.
 * A tool run in `die` mode names its folder and then exits 1, when stdin closes, without an `end` line.
 * `workflow export` answers like the CLI and fails (exit 1, the CLI's JSON error document) when
 * `FAKE_WORKFLOW_EXPORT_FAIL` is set; `FAKE_WORKFLOW_EXPORT_DELAY_MS` holds it for that long first.
 * `FAKE_WORKFLOW_ROOT` is the folder `workflow artifact` reports documents in.
 * With `FAKE_WORKFLOW_RECORD`, `workflow status` answers a record: `FAKE_WORKFLOW_RECORD_RUN_ID` and
 * `FAKE_WORKFLOW_RECORD_WORKFLOW` override its ids, `FAKE_WORKFLOW_RECORD_RESUMABLE` (`true`/`false`) its `resumable`.
 * Unset, the project's record carries no `resumable`, like an older CLI's.
 * A tool run (`run logo-kit`) names its folder on the `run` line like the CLI (ADR-0092): with
 * `--standalone` it is `FAKE_WORKFLOW_RUN_FOLDER` and `destination` is `standalone`; with `--path` it is that
 * path and `destination` is `project`. `--standalone` with `FAKE_WORKFLOW_MODE=wait` holds the run after the line.
 * `FAKE_WORKFLOW_ANSWERS_LOG` records, per call that carries `--answers-file`, whether that file existed at start.
 * `workflow clarify <tool>` is the pre-run check (ADR-0120); `FAKE_WORKFLOW_CLARIFY` picks how it ends (the default is `questions`):
 *   questions — one numbered question for the tool's step, `clarify-end` status `questions`, exit 0.
 *   clear     — `clarify-end` status `clear`, exit 0.
 *   failed    — `clarify-end` status `failed` with a message and a sign-in command, exit 0.
 *   wait      — starts and waits for stdin to close, then answers `clarify-end` status `stdin-closed` like the CLI.
 *   die       — the start line and an exit 1 with no `clarify-end`.
 * Every kind prints `clarify-start` and one `activity` line first.
 * `workflow export --written --to` answers the CLI's `{to, files, bytes, archive, skipped}`.
 */

import { appendFileSync, existsSync, readFileSync } from 'node:fs';
import { join } from 'node:path';

const args = process.argv.slice(2);
// The command line as it arrived, before the global flags are taken off below.
if (process.env.FAKE_WORKFLOW_RAW_LOG) appendFileSync(process.env.FAKE_WORKFLOW_RAW_LOG, `${JSON.stringify(args)}\n`);
if (process.env.FAKE_WORKFLOW_ENV_LOG) appendFileSync(process.env.FAKE_WORKFLOW_ENV_LOG, `${process.env.DEVTEAM_CLIENT_SCHEMAS ?? ''}\n`);
const schemas = args.indexOf('--client-schemas');
if (schemas !== -1) args.splice(schemas, 2);
const json = args.indexOf('--json');
if (json !== -1) args.splice(json, 1);

if (process.env.FAKE_WORKFLOW_LOG) appendFileSync(process.env.FAKE_WORKFLOW_LOG, `${JSON.stringify(args)}\n`);

// `FAKE_WORKFLOW_ANSWERS_LOG`: whether the `--answers-file` the CLI was handed existed when it started, and its round.
const answersAt = args.indexOf('--answers-file');
if (process.env.FAKE_WORKFLOW_ANSWERS_LOG && answersAt !== -1) {
  const file = args[answersAt + 1];
  const existed = existsSync(file);
  appendFileSync(process.env.FAKE_WORKFLOW_ANSWERS_LOG, `${JSON.stringify({ existed, round: existed ? JSON.parse(readFileSync(file, 'utf8')).round : null })}\n`);
}

const out = (value) => process.stdout.write(`${JSON.stringify(value)}\n`);
const mode = process.env.FAKE_WORKFLOW_MODE ?? 'complete';
const root = process.env.FAKE_WORKFLOW_ROOT ?? '/nowhere';

const FEATURES = process.env.FAKE_WORKFLOW_FEATURES ? { features: process.env.FAKE_WORKFLOW_FEATURES.split(',') } : {};

// What a test changes in the record that the status call answers.
const override = {
  ...(process.env.FAKE_WORKFLOW_RECORD_WORKFLOW ? { workflow: process.env.FAKE_WORKFLOW_RECORD_WORKFLOW } : {}),
  ...(process.env.FAKE_WORKFLOW_RECORD_RESUMABLE ? { resumable: process.env.FAKE_WORKFLOW_RECORD_RESUMABLE === 'true' } : {}),
};

const STEPS = [
  { id: 'project', title: 'Project setup', approx_minutes: 2, kind: 'builtin' },
  { id: 'brief', title: 'Client briefing', approx_minutes: 5, kind: 'command' },
];

if (args[0] === 'list') {
  // The registry of bound projects: one project, whose folder is the workflow root.
  out({ ok: true, current: null, projects: [{ project_id: 'bound-1', path: root }] });
  process.exit(0);
}
if (args[0] !== 'workflow') {
  process.stderr.write('devteam: error: not a workflow command\n');
  process.exit(2);
}

switch (args[1]) {
  case 'list':
    if (args.includes('--kind') && args[args.indexOf('--kind') + 1] === 'tool') {
      out({
        ok: true,
        ...FEATURES,
        workflows: [
          {
            name: 'logo-kit',
            kind: 'tool',
            title: 'Logo kit',
            steps: [{ id: 'logo-kit', title: 'Logo kit', approx_minutes: 3, kind: 'command' }],
            inputs: [{ key: 'logo-reference', label: 'Logo reference', min: 1, extensions: ['png', 'svg'] }],
          },
        ],
      });
      break;
    }
    out({
      ok: true,
      ...FEATURES,
      workflows: [
        {
          name: 'static-site',
          title: 'Static site',
          steps: STEPS,
          inputs: [
            { key: 'briefing', label: 'Client briefing', min: 1, extensions: ['pdf', 'docx', 'md'] },
            { key: 'logo', label: 'Logo references', min: 0, extensions: ['png', 'svg'] },
          ],
        },
      ],
    });
    break;
  case 'history':
    out({ ok: true, ...JSON.parse(process.env.FAKE_WORKFLOW_HISTORY ?? '{"runs":[],"next_cursor":null,"total":0,"facets":{"projects":[],"standalone":false}}') });
    break;
  case 'outputs':
    out({ ok: true, ...JSON.parse(process.env.FAKE_WORKFLOW_OUTPUTS ?? '{"groups":[],"count":0}') });
    break;
  case 'preflight':
    // A tool's preflight passes unless a test says otherwise; the project workflow's keeps its failing GitHub check.
    if (args[2] === 'logo-kit') {
      out({ ok: true, ...JSON.parse(process.env.FAKE_WORKFLOW_TOOL_PREFLIGHT ?? '{"ready":true,"checks":[]}') });
      break;
    }
    out({ ok: true, ready: false, checks: [{ id: 'github', ok: false, message: 'GitHub is not connected', fix: 'Connect it in Integrations' }, { id: 'git', ok: true, message: 'git is ready', fix: null }] });
    break;
  case 'status':
    if (args.includes('--all')) {
      out({
        ok: true,
        runs: [
          { project_id: 'p1', path: root, workflow: 'static-site', run_id: 'r1', status: 'completed', resumable: true, steps_done: 1, steps_total: 1, started_at: 1790000000, finished_at: 1790000100 },
          { project_id: 'p2', path: 'relative/elsewhere', workflow: 'static-site', run_id: 'r2', status: 'failed', resumable: true, steps_done: 0, steps_total: 2, started_at: null, finished_at: null },
          { project_id: 'p3', path: `${root}-done`, workflow: 'static-site', run_id: 'r3', status: 'completed', resumable: false, steps_done: 2, steps_total: 2, started_at: 1, finished_at: 2 },
        ],
      });
      break;
    }
    if (args.includes('--run') && process.env.FAKE_WORKFLOW_STATUS_RUN) {
      out({ ok: true, run: JSON.parse(process.env.FAKE_WORKFLOW_STATUS_RUN) });
      break;
    }
    out(
      process.env.FAKE_WORKFLOW_RECORD
        ? {
            ok: true,
            run: args.includes('--workflow') ? {
              workflow: args[args.indexOf('--workflow') + 1],
              run_id: process.env.FAKE_WORKFLOW_RECORD_RUN_ID ?? 't1',
              provider: 'claude',
              repository: null,
              visibility: null,
              steps: [{ id: 'logo-kit', status: 'interrupted', started_at: 1790000000, finished_at: null, message: null }],
              resumable: true,
              ...override,
            } : {
              workflow: 'static-site',
              run_id: process.env.FAKE_WORKFLOW_RECORD_RUN_ID ?? 'r1',
              provider: 'claude',
              repository: 'acme/site',
              visibility: 'private',
              steps: [
                { id: 'project', status: 'done', started_at: 1790000000, finished_at: 1790000100, message: null },
                { id: 'brief', status: 'interrupted', started_at: 1790000100, finished_at: null, message: null },
              ],
              ...override,
            },
          }
        : { ok: true, run: null },
    );
    break;
  case 'artifact':
    out({
      ok: true,
      artifacts: [
        { key: 'brief', path: join(root, 'docs', 'brief.md'), kind: 'markdown', content: '# Brief\n' },
        { key: 'page', path: join(root, 'docs', 'page.html'), kind: 'html', content: null },
        { key: 'relative', path: 'docs/brief.md', kind: 'markdown', content: null },
        { key: 'outside', path: join(root, '..', 'outside.md'), kind: 'markdown', content: 'x' },
        { key: 'image', path: join(root, 'docs', 'logo.png'), kind: 'image' },
        {
          key: 'kit',
          path: join(root, 'docs', 'kit'),
          kind: 'directory',
          files: [
            { name: 'logo.png', path: 'docs/kit/logo.png', kind: 'image', size: 3 },
            { name: 'mark.svg', path: 'docs/kit/mark.svg', kind: 'image', size: 5 },
            { name: 'notes.md', path: 'docs/kit/notes.md', kind: 'markdown', size: 4 },
            { name: 'escape.png', path: 'docs/kit/escape.png', kind: 'image', size: 6 },
            { name: 'tool.exe', path: 'docs/kit/tool.exe', kind: 'image', size: 6 },
          ],
          truncated: true,
        },
        { key: 'script', path: join(root, 'docs', 'run.sh'), kind: 'text', content: 'echo' },
      ],
    });
    break;
  case 'answer': {
    // `workflow answer <step> --choice <id> [--notes <text>] [--path <dir>]`, answered like the CLI (ADR-0086).
    if (process.env.FAKE_WORKFLOW_ANSWER_FAIL) {
      out({ ok: false, error: process.env.FAKE_WORKFLOW_ANSWER_FAIL, exit_code: 1 });
      process.exit(1);
    }
    const at = args.indexOf('--choice');
    out({ ok: true, step: args[2], choice: at === -1 ? '' : args[at + 1], label: 'Bold' });
    break;
  }
  case 'export': {
    const flag = (name) => {
      const at = args.indexOf(name);
      return at === -1 ? null : args[at + 1];
    };
    const respond = () => {
      if (process.env.FAKE_WORKFLOW_EXPORT_FAIL) {
        out({ ok: false, error: process.env.FAKE_WORKFLOW_EXPORT_FAIL, exit_code: 1 });
        process.exit(1);
      }
      if (args.includes('--written')) {
        out({ ok: true, to: flag('--to'), files: 2, bytes: 24, archive: true, skipped: 0 });
        return;
      }
      out({ ok: true, step: args[2], key: flag('--key') ?? '', to: flag('--to'), files: flag('--file') ? 1 : 3, bytes: 12, archive: !flag('--file') });
    };
    const delay = Number(process.env.FAKE_WORKFLOW_EXPORT_DELAY_MS ?? 0);
    if (delay > 0) setTimeout(respond, delay);
    else respond();
    break;
  }
  case 'clarify': {
    const kind = process.env.FAKE_WORKFLOW_CLARIFY ?? 'questions';
    const ended = (fields) => out({ event: 'clarify-end', questions: [], message: null, signin: null, ...fields });
    out({ event: 'clarify-start', tool: args[2], round: 1, cap: 3 });
    out({ event: 'activity', message: 'Reading the client files' });
    if (kind === 'wait') {
      process.stdin.resume();
      process.stdin.on('end', () => {
        ended({ status: 'stdin-closed', round: 0 });
        process.exit(0);
      });
      break;
    }
    if (kind === 'die') process.exit(1);
    if (kind === 'clear') ended({ status: 'clear', round: 1 });
    // A check that failed for something the app can repair.
    else if (kind === 'harness') ended({ status: 'failed', round: 0, message: 'Codex cannot read devteam folders', repair: 'store-access' });
    else if (kind === 'failed') ended({ status: 'failed', round: 0, message: 'Not signed in', signin: 'claude login' });
    else ended({ status: 'questions', round: 1, questions: [{ n: 1, id: 'logo-kit.q1', step: 'logo-kit', text: 'Which colors?', recommended: 'Blue' }] });
    process.exit(0);
    break;
  }
  case 'run': {
    if (mode === 'refuse') {
      // A refusal before the first step: the stream's terminal `error` event, exit 2, nothing on stderr.
      out({ event: 'error', ok: false, error: 'the workflow cannot start: no AI tool was chosen', hint: 'Choose one and run it again.', exit_code: 2 });
      process.exit(2);
    }
    if (args[2] === 'logo-kit') {
      // A tool run: no project step, and the end line names what it left uncommitted.
      const standalone = args.includes('--standalone');
      const folder = standalone ? process.env.FAKE_WORKFLOW_RUN_FOLDER : args[args.indexOf('--path') + 1];
      out({ event: 'run', kind: 'tool', destination: process.env.FAKE_WORKFLOW_RUN_DESTINATION ?? (standalone ? 'standalone' : 'project'), path: folder, workflow: 'logo-kit', run_id: process.env.FAKE_WORKFLOW_TOOL_RUN_ID ?? 't1', steps: [{ id: 'logo-kit', title: 'Logo kit', approx_minutes: 3, status: 'pending' }] });
      if (mode === 'wait') {
        process.stdin.resume();
        process.stdin.on('end', () => {
          out({ event: 'end', reason: 'stdin-closed', failed_step: null });
          process.exit(0);
        });
        break;
      }
      if (mode === 'die') {
        // The run line and nothing else: stdin closing ends the child with no `end` line, so only its exit is left to observe.
        process.stdin.resume();
        process.stdin.on('end', () => process.exit(1));
        break;
      }
      out({ event: 'step', step: 'logo-kit', status: 'done', started_at: 1790000000, finished_at: 1790000010, message: null });
      out({ event: 'end', reason: 'completed', failed_step: null, written: ['docs/brand/logo.svg', 'docs/brand/palette.md'] });
      process.exit(0);
    }
    const base = { workflow: 'static-site', run_id: 'r1', steps: STEPS.map((step) => ({ ...step, status: 'pending' })) };
    out({ event: 'run', ...base });
    out({ event: 'step', step: 'project', status: 'running', started_at: 1790000000, finished_at: null, message: null });
    if (mode === 'complete') {
      out({ event: 'substep', step: 'project', id: 'bind', title: 'Bind the folder', status: 'running', message: null });
      out({ event: 'substep', step: 'project', id: 'bind', title: 'Bind the folder', status: 'done', message: null });
      out({ event: 'finding', step: 'project', finding: { level: 'warn', category: 'git', message: 'No remote', hint: 'Add one' }, fixed: true });
      out({ event: 'activity', step: 'project', message: 'Wrote project.json', level: 'info' });
      out({ event: 'step', step: 'project', status: 'done', started_at: 1790000000, finished_at: 1790000010, message: null });
      out({ event: 'end', reason: 'completed', failed_step: null });
      process.exit(0);
    }
    if (mode === 'unknown') {
      out({ event: 'surprise', anything: 1 });
      out({ event: 'activity', step: 'project', message: 'kept', level: 'info', extra: { ignored: true } });
      out({ event: 'step', step: 'project' });
      out({ event: 'end', reason: 'completed', failed_step: null, note: 'ignored' });
      process.exit(0);
    }
    if (mode === 'needs-input') {
      out({ event: 'step', step: 'brief', status: 'needs-input', started_at: 1790000100, finished_at: null, message: 'Asks which logo to use' });
      out({ event: 'end', reason: 'needs-input', failed_step: 'brief' });
      process.exit(0);
    }
    if (mode === 'die') {
      process.stderr.write('devteam: error: provider crashed\n');
      process.exit(1);
    }
    out({ event: 'activity', step: 'project', message: 'Working', level: 'info' });
    process.stdin.resume();
    process.stdin.on('end', () => {
      out({ event: 'step', step: 'project', status: 'interrupted', started_at: 1790000000, finished_at: null, message: null });
      out({ event: 'end', reason: 'stdin-closed', failed_step: null });
      process.exit(0);
    });
    break;
  }
  default:
    process.stderr.write('devteam: error: unknown workflow command\n');
    process.exit(2);
}
