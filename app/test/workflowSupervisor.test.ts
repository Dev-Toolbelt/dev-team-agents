/**
 * The workflow supervisor (ADR-0073) against a real child: `fixtures/fake-devteam-workflow.mjs`
 * speaks the stream over a real pipe, which is where stdin-close and a child that dies without
 * `end` exist.
 */
import { WORKFLOW_RUN_MESSAGE_LIMIT, reduceWorkflowEvent } from '../src/shared/workflowReducer.js';
import { readFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { mkdtemp, rm } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import type { CliContext } from '../src/cli/operations.js';
import { startWorkflowRun, type WorkflowInvocation } from '../src/cli/workflowOperations.js';
import type { WorkflowEventMessage } from '../src/shared/api.js';
import type { NativeNotice } from '../src/main/notifications.js';
import { WORKFLOW_ACTIVITY_LIMIT, WORKFLOW_SNAPSHOT_LIMIT, WorkflowSupervisor, applyWorkflowEvent } from '../src/main/workflowSupervisor.js';
import { WORKFLOW_FINDING_LIMIT } from '../src/shared/workflowReducer.js';

const FAKE = fileURLToPath(new URL('./fixtures/fake-devteam-workflow.mjs', import.meta.url));
const skip = process.platform === 'win32';

let dir: string;
let logFile: string;
beforeEach(async () => {
  dir = await mkdtemp(join(tmpdir(), 'devteam-app-workflow-'));
  logFile = join(dir, 'argv.log');
});
afterEach(async () => {
  await rm(dir, { recursive: true, force: true });
});

const invocation = (path: string, overrides: Partial<WorkflowInvocation> = {}): WorkflowInvocation => ({
  workflow: 'static-site',
  path,
  provider: 'claude',
  repository: 'acme/site',
  visibility: 'private',
  inputs: [{ key: 'logo', path: '/in/logo.png' }],
  ...overrides,
});

function harness(mode: string) {
  const messages: WorkflowEventMessage[] = [];
  const notices: NativeNotice[] = [];
  const shown = vi.fn();
  const supervisor = new WorkflowSupervisor({
    emit: (message) => messages.push(message),
    notify: (notice) => notices.push(notice),
    showWindow: shown,
  });
  const ctx: CliContext = { binary: FAKE, cwd: dir, env: { FAKE_WORKFLOW_MODE: mode, FAKE_WORKFLOW_LOG: logFile } };
  const start = (path: string, overrides: Partial<WorkflowInvocation> = {}) =>
    supervisor.start(path, (handlers) => Promise.resolve(startWorkflowRun(ctx, invocation(path, overrides), handlers)));
  return { supervisor, messages, notices, shown, start };
}

async function until(check: () => boolean, ms = 8000): Promise<void> {
  const deadline = Date.now() + ms;
  while (!check()) {
    if (Date.now() > deadline) throw new Error('timed out waiting');
    await new Promise((resolve) => setTimeout(resolve, 10));
  }
}

describe.skipIf(skip)('a run to completion', () => {
  it('starts the CLI with `workflow run` first, the form the CLI accepts, even with a schema declaration', async () => {
    const rawLog = join(dir, 'raw.log');
    const envLog = join(dir, 'env.log');
    const supervisor = new WorkflowSupervisor({ emit: () => undefined, notify: () => undefined, showWindow: () => undefined });
    // What the app really passes: a gated context always carries its declaration file.
    const ctx: CliContext = { binary: FAKE, cwd: dir, declarationFile: join(dir, 'client-schemas.json'), env: { FAKE_WORKFLOW_MODE: 'complete', FAKE_WORKFLOW_RAW_LOG: rawLog, FAKE_WORKFLOW_ENV_LOG: envLog } };
    const started = await supervisor.start('/work/site', (handlers) => Promise.resolve(startWorkflowRun(ctx, invocation('/work/site'), handlers)));
    expect(started.ok).toBe(true);
    await until(() => supervisor.snapshot('/work/site')?.state === 'ended');
    const argv = JSON.parse((await readFile(rawLog, 'utf8')).trim().split('\n')[0] ?? '[]') as string[];
    // A global option placed first is refused by `devteam workflow run` (ADR-0073 section 4).
    expect(argv.slice(0, 2)).toEqual(['workflow', 'run']);
    expect(argv).not.toContain('--client-schemas');
    expect((await readFile(envLog, 'utf8')).trim()).toBe(join(dir, 'client-schemas.json'));
  });

  it('forwards every event in order, keeps the snapshot and notifies once', async () => {
    const { supervisor, messages, notices, shown, start } = harness('complete');
    const started = await start('/work/site');
    expect(started.ok).toBe(true);
    await until(() => supervisor.snapshot('/work/site')?.state === 'ended');

    expect(messages.map((message) => message.event.event)).toEqual(['run', 'step', 'substep', 'substep', 'finding', 'activity', 'step', 'end']);
    expect(messages.every((message) => message.projectPath === '/work/site')).toBe(true);
    const activity = messages.find((message) => message.event.event === 'activity')?.event;
    expect(activity).toMatchObject({ seq: 1, message: 'Wrote project.json' });

    const snapshot = supervisor.snapshot('/work/site');
    expect(snapshot).toMatchObject({
      workflow: 'static-site',
      run_id: 'r1',
      state: 'ended',
      end: { reason: 'completed', failed_step: null },
      problem: null,
    });
    const project = snapshot?.steps.find((step) => step.id === 'project');
    expect(project).toMatchObject({ status: 'done', finished_at: 1790000010 });
    expect(project?.substeps).toEqual([{ id: 'bind', title: 'Bind the folder', status: 'done', message: null }]);
    expect(project?.findings).toEqual([{ level: 'warn', category: 'git', message: 'No remote', hint: 'Add one', fixed: true }]);
    expect(snapshot?.activity).toEqual([{ seq: 1, step: 'project', message: 'Wrote project.json', level: 'info' }]);
    expect(snapshot?.steps.find((step) => step.id === 'brief')?.status).toBe('pending');

    expect(notices).toHaveLength(1);
    expect(notices[0]).toMatchObject({ title: 'static-site', body: 'Your project is ready.', persistent: false });
    notices[0]?.onClick();
    expect(shown).toHaveBeenCalledOnce();

    const argv = (JSON.parse((await readFile(logFile, 'utf8')).trim()) as string[]);
    expect(argv).toEqual(['workflow', 'run', 'static-site', '--path', '/work/site', '--provider', 'claude', '--repo', 'acme/site', '--visibility', 'private', '--input', 'logo=/in/logo.png']);
  });

  it('hands out copies, so a caller cannot change the run', async () => {
    const { supervisor, start } = harness('complete');
    await start('/work/site');
    await until(() => supervisor.snapshot('/work/site')?.state === 'ended');
    const first = supervisor.snapshot('/work/site');
    (first?.steps as unknown[]).length = 0;
    expect(supervisor.snapshot('/work/site')?.steps.length).toBe(2);
    expect(supervisor.snapshot('/elsewhere')).toBeNull();
  });
});

describe.skipIf(skip)('stopping', () => {
  it('closes the child\'s stdin, so the CLI ends the run as stdin-closed, with no notification', async () => {
    const { supervisor, messages, notices, start } = harness('wait');
    await start('/work/site');
    await until(() => messages.some((message) => message.event.event === 'activity'));
    expect(supervisor.isRunning('/work/site')).toBe(true);
    expect(supervisor.stop('/work/site')).toBe(true);
    await until(() => supervisor.snapshot('/work/site')?.state === 'ended');
    expect(supervisor.snapshot('/work/site')).toMatchObject({ end: { reason: 'stdin-closed' }, problem: null });
    expect(supervisor.snapshot('/work/site')?.steps.find((step) => step.id === 'project')?.status).toBe('interrupted');
    expect(notices).toHaveLength(0);
    expect(supervisor.isRunning('/work/site')).toBe(false);
    expect(supervisor.stop('/work/site')).toBe(false);
  });

  it('stops every run when the app quits', async () => {
    const { supervisor, start } = harness('wait');
    expect(supervisor.anyRunning()).toBe(false);
    await start('/work/one');
    await start('/work/two');
    expect(supervisor.anyRunning()).toBe(true);
    supervisor.stopAll();
    await until(() => supervisor.snapshot('/work/one')?.state === 'ended' && supervisor.snapshot('/work/two')?.state === 'ended');
    expect(supervisor.snapshot('/work/one')?.end?.reason).toBe('stdin-closed');
    expect(supervisor.anyRunning()).toBe(false);
  });
});

describe.skipIf(skip)('one run per folder', () => {
  it('refuses a second start for the same folder, even spelled differently, and allows another folder', async () => {
    const { supervisor, start } = harness('wait');
    const first = await start('/work/site');
    expect(first.ok).toBe(true);
    expect(await start('/work/site')).toMatchObject({ ok: false, message: expect.stringContaining('already has a run') });
    expect(await start('/work/./site/')).toMatchObject({ ok: false });
    expect((await start('/work/other')).ok).toBe(true);
    supervisor.stopAll();
    await until(() => !supervisor.isRunning('/work/site') && !supervisor.isRunning('/work/other'));
    expect((await start('/work/site')).ok).toBe(true);
    supervisor.stopAll();
  });
});

describe.skipIf(skip)('end states', () => {
  it('reports needs-input from the CLI and notifies persistently', async () => {
    const { supervisor, notices, start } = harness('needs-input');
    await start('/work/site');
    await until(() => supervisor.snapshot('/work/site')?.state === 'ended');
    expect(supervisor.snapshot('/work/site')).toMatchObject({ end: { reason: 'needs-input', failed_step: 'brief' } });
    expect(supervisor.snapshot('/work/site')?.steps.find((step) => step.id === 'brief')).toMatchObject({ status: 'needs-input', message: 'Asks which logo to use' });
    expect(notices[0]).toMatchObject({ persistent: true, body: expect.stringContaining('needs your input') });
  });

  it('gives a child that dies without `end` one, naming the running step and the reason', async () => {
    const { supervisor, messages, notices, start } = harness('die');
    await start('/work/site');
    await until(() => supervisor.snapshot('/work/site')?.state === 'ended');
    const end = messages.at(-1)?.event;
    expect(end).toMatchObject({ event: 'end', reason: 'failed', failed_step: 'project' });
    expect(supervisor.snapshot('/work/site')?.problem).toContain('provider crashed');
    expect(notices[0]).toMatchObject({ body: expect.stringContaining('failed') });
  });

  it('names the CLI refusal, not only its exit code, when the run is refused before its first step', async () => {
    const { supervisor, start } = harness('refuse');
    await start('/work/site');
    await until(() => supervisor.snapshot('/work/site')?.state === 'ended');
    const problem = supervisor.snapshot('/work/site')?.problem ?? '';
    expect(problem).toContain('exited with code 2');
    expect(problem).toContain('no AI tool was chosen. Choose one and run it again.');
  });

  it('ignores an unknown event kind, unknown keys and a malformed line, and still finishes', async () => {
    const { supervisor, messages, start } = harness('unknown');
    await start('/work/site');
    await until(() => supervisor.snapshot('/work/site')?.state === 'ended');
    expect(messages.map((message) => message.event.event)).toEqual(['run', 'step', 'activity', 'end']);
    expect(supervisor.snapshot('/work/site')?.end?.reason).toBe('completed');
  });

  it('answers a start the launch refused, and holds no run for it', async () => {
    const supervisor = new WorkflowSupervisor({ emit: () => undefined, notify: () => undefined, showWindow: () => undefined });
    expect(await supervisor.start('/work/site', () => Promise.resolve('No CLI.'))).toEqual({ ok: false, message: 'No CLI.' });
    expect(supervisor.snapshot('/work/site')).toBeNull();
    expect(await supervisor.start('/work/site', () => Promise.reject(new Error('boom')))).toMatchObject({ ok: false });
    expect(supervisor.isRunning('/work/site')).toBe(false);
  });

  it('reports a spawn that fails as a failed run', async () => {
    const supervisor = new WorkflowSupervisor({ emit: () => undefined, notify: () => undefined, showWindow: () => undefined });
    const ctx: CliContext = { binary: join(dir, 'missing'), cwd: dir };
    await supervisor.start('/work/site', (handlers) => Promise.resolve(startWorkflowRun(ctx, invocation('/work/site'), handlers)));
    await until(() => supervisor.snapshot('/work/site')?.state === 'ended');
    expect(supervisor.snapshot('/work/site')).toMatchObject({ end: { reason: 'failed' }, problem: expect.stringContaining('could not be started') });
  });
});

type Building = Parameters<typeof applyWorkflowEvent>[0];
const blank = (): Building => ({ projectPath: '/p', workflow: null, run_id: null, state: 'running', steps: [], activity: [], end: null, problem: null });

describe('the snapshot', () => {
  it('caps the activity log and numbers every entry', () => {
    let snapshot = blank();
    let seq = 0;
    for (let index = 0; index < WORKFLOW_ACTIVITY_LIMIT + 5; index += 1) {
      const applied = applyWorkflowEvent(snapshot, { event: 'activity', step: 's', message: `m${String(index)}`, level: 'info' }, () => ++seq);
      expect(applied.forwarded).toMatchObject({ event: 'activity', seq });
      snapshot = applied.snapshot;
    }
    expect(snapshot.activity).toHaveLength(WORKFLOW_ACTIVITY_LIMIT);
    expect(snapshot.activity[0]?.seq).toBe(6);
    expect(snapshot.activity.at(-1)?.seq).toBe(WORKFLOW_ACTIVITY_LIMIT + 5);
  });

  it("keeps a line's detail in the snapshot, and no detail key for a line without one", () => {
    let seq = 0;
    const withDetail = applyWorkflowEvent(blank(), { event: 'activity', step: 's', message: 'Shell: list', level: 'info', detail: 'ls -la' }, () => ++seq);
    expect(withDetail.snapshot.activity).toEqual([{ seq: 1, step: 's', message: 'Shell: list', level: 'info', detail: 'ls -la' }]);
    const plain = applyWorkflowEvent(blank(), { event: 'activity', step: 's', message: 'Read a.md', level: 'info' }, () => ++seq);
    expect(plain.snapshot.activity[0]).not.toHaveProperty('detail');
  });

  it('adds a step the run line never listed rather than losing its event', () => {
    const before = blank();
    const { snapshot } = applyWorkflowEvent(before, { event: 'step', step: 'late', status: 'running', started_at: 1, finished_at: null, message: null }, () => 1);
    expect(snapshot.steps).toMatchObject([{ id: 'late', title: 'late', status: 'running', started_at: 1 }]);
    expect(before.steps).toEqual([]);
  });

  it('caps the findings of a step, and a new run line clears the end of the earlier one', () => {
    let snapshot: Building = { ...blank(), state: 'ended', end: { reason: 'failed', failed_step: 's' }, problem: 'broke' };
    snapshot = applyWorkflowEvent(snapshot, { event: 'run', workflow: 'static-site', run_id: 'r2', steps: [] }, () => 1).snapshot;
    expect(snapshot).toMatchObject({ state: 'running', end: null, problem: null });
    for (let index = 0; index < WORKFLOW_FINDING_LIMIT + 3; index += 1) {
      const finding = { level: 'warn', category: `c${String(index)}`, message: 'm', hint: null, fixed: false };
      snapshot = applyWorkflowEvent(snapshot, { event: 'finding', step: 's', finding }, () => 1).snapshot;
    }
    expect(snapshot.steps[0]?.findings).toHaveLength(WORKFLOW_FINDING_LIMIT);
  });

  it('keeps a bounded number of finished runs', async () => {
    const supervisor = new WorkflowSupervisor({ emit: () => undefined, notify: () => undefined, showWindow: () => undefined });
    const ctx: CliContext = { binary: FAKE, cwd: dir, env: { FAKE_WORKFLOW_MODE: 'complete' } };
    if (skip) return;
    for (let index = 0; index < WORKFLOW_SNAPSHOT_LIMIT + 3; index += 1) {
      const path = `/work/site-${String(index)}`;
      await supervisor.start(path, (handlers) => Promise.resolve(startWorkflowRun(ctx, invocation(path), handlers)));
      await until(() => supervisor.snapshot(path)?.state === 'ended');
    }
    expect(supervisor.snapshot('/work/site-0')).toBeNull();
    expect(supervisor.snapshot(`/work/site-${String(WORKFLOW_SNAPSHOT_LIMIT + 2)}`)).not.toBeNull();
  });
});

describe.skipIf(skip)('a standalone start (ADR-0092)', () => {
  const RUN = (): string => join(dir, 'tool-outputs', 'logo-kit', 'run-1');
  const standalone = (supervisor: WorkflowSupervisor, mode: string, env: Record<string, string> = {}) => {
    const ctx: CliContext = { binary: FAKE, cwd: dir, env: { FAKE_WORKFLOW_MODE: mode, FAKE_WORKFLOW_LOG: logFile, FAKE_WORKFLOW_RUN_FOLDER: RUN(), ...env } };
    return supervisor.startStandalone((handlers) =>
      Promise.resolve(startWorkflowRun(ctx, { workflow: 'logo-kit', standalone: true, provider: 'claude', inputs: [] }, handlers)),
      { workflow: 'logo-kit' },
    );
  };

  it('answers on the run line, holds the run under the folder it named, and forwards events under that folder', async () => {
    const messages: WorkflowEventMessage[] = [];
    const supervisor = new WorkflowSupervisor({ emit: (message) => messages.push(message), notify: () => undefined, showWindow: () => undefined });
    const started = await standalone(supervisor, 'wait');
    expect(started).toMatchObject({ ok: true, snapshot: { projectPath: RUN(), destination: 'standalone', state: 'running' } });
    expect(supervisor.isRunning(RUN())).toBe(true);
    expect(supervisor.anyRunning()).toBe(true);
    expect(supervisor.stop(RUN())).toBe(true);
    await until(() => supervisor.snapshot(RUN())?.state === 'ended');
    expect(messages.every((message) => message.projectPath === RUN())).toBe(true);
    expect(messages.map((message) => message.event.event)).toEqual(['run', 'end']);
  });

  it('answers a refusal with the CLI sentence when the child ends before the run line, and holds nothing', async () => {
    const supervisor = new WorkflowSupervisor({ emit: () => undefined, notify: () => undefined, showWindow: () => undefined });
    expect(await standalone(supervisor, 'refuse')).toMatchObject({ ok: false, message: expect.stringContaining('no AI tool was chosen') });
    expect(supervisor.anyRunning()).toBe(false);
  });

  it('stops a run line that is not a standalone run of that tool, before it names, holds or forwards anything', async () => {
    for (const env of [
      { FAKE_WORKFLOW_RUN_DESTINATION: 'project' },
      { FAKE_WORKFLOW_RUN_FOLDER: join(dir, 'elsewhere', 'run-1') },
      { FAKE_WORKFLOW_RUN_FOLDER: join(dir, 'tool-outputs', 'seo-guide', 'run-1') },
    ]) {
      const messages: WorkflowEventMessage[] = [];
      const supervisor = new WorkflowSupervisor({ emit: (message) => messages.push(message), notify: () => undefined, showWindow: () => undefined });
      expect(await standalone(supervisor, 'wait', env)).toMatchObject({ ok: false, message: expect.stringContaining('did not start as asked') });
      expect(messages).toEqual([]);
      expect(supervisor.anyRunning()).toBe(false);
    }
  });

  it('refuses a run line that names a folder with a live run, and leaves that run alone', async () => {
    const supervisor = new WorkflowSupervisor({ emit: () => undefined, notify: () => undefined, showWindow: () => undefined });
    expect(await standalone(supervisor, 'wait')).toMatchObject({ ok: true });
    expect(await standalone(supervisor, 'wait')).toMatchObject({ ok: false, message: expect.stringContaining('already has a run') });
    expect(supervisor.isRunning(RUN())).toBe(true);
    supervisor.stopAll();
    await until(() => supervisor.snapshot(RUN())?.state === 'ended');
  });

  it('stops a child that stays silent past the timeout', async () => {
    const supervisor = new WorkflowSupervisor({ emit: () => undefined, notify: () => undefined, showWindow: () => undefined, standaloneStartTimeoutMs: 50 });
    const stops: number[] = [];
    const answer = await supervisor.startStandalone(() => Promise.resolve({ stop: () => void stops.push(1) } as never), { workflow: 'logo-kit' });
    expect(answer).toMatchObject({ ok: false });
    expect(stops).toEqual([1]);
    expect(supervisor.anyRunning()).toBe(false);
  });

  it('stops a run that has no folder yet when the app quits', async () => {
    const supervisor = new WorkflowSupervisor({ emit: () => undefined, notify: () => undefined, showWindow: () => undefined });
    const stops: number[] = [];
    const pending = supervisor.startStandalone(() => Promise.resolve({ stop: () => void stops.push(1) } as never), { workflow: 'logo-kit' });
    await new Promise((resolve) => setTimeout(resolve, 10));
    expect(supervisor.anyRunning()).toBe(true);
    supervisor.stopAll();
    expect(stops).toEqual([1]);
    void pending;
  });
});

describe('run messages in the activity log', () => {
  it('keeps them apart from the step lines cap, in order and once each', () => {
    let snapshot: Building = blank();
    let seq = 0;
    const add = (step: string | null, message: string) => {
      snapshot = applyWorkflowEvent(snapshot, { event: 'activity', step, message, level: 'info' }, () => ++seq).snapshot;
    };
    add(null, 'Preparing');
    for (let index = 0; index < WORKFLOW_ACTIVITY_LIMIT + 5; index += 1) add('s', `m${String(index)}`);
    add(null, 'late');
    expect(snapshot.activity).toHaveLength(WORKFLOW_ACTIVITY_LIMIT + 2);
    expect(snapshot.activity.map((entry) => entry.seq)).toEqual([...snapshot.activity.map((entry) => entry.seq)].sort((a, b) => a - b));
    expect(snapshot.activity[0]).toMatchObject({ seq: 1, step: null, message: 'Preparing' });
    expect(snapshot.activity[1]?.message).toBe('m5');
    expect(reduceWorkflowEvent(snapshot, { event: 'activity', step: null, message: 'late', level: 'info', seq }, { activity: 5, findings: 5 })).toBe(snapshot);

    for (let index = 0; index < WORKFLOW_RUN_MESSAGE_LIMIT; index += 1) add(null, `r${String(index)}`);
    expect(snapshot.activity.filter((entry) => entry.step === null)).toHaveLength(WORKFLOW_RUN_MESSAGE_LIMIT);
    expect(snapshot.activity.filter((entry) => entry.step === 's')).toHaveLength(WORKFLOW_ACTIVITY_LIMIT);
  });
});
