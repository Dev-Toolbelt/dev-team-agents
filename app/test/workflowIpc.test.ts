/**
 * The workflow channels' logic (ADR-0073): what main refuses before it spawns anything, how a
 * client file is held and re-checked, and which artifact paths it will hand to the OS. The CLI is
 * `fixtures/fake-devteam-workflow.mjs`, spawned for real.
 */
import { EventEmitter } from 'node:events';
import { existsSync } from 'node:fs';
import { mkdir, mkdtemp, readdir, readFile, realpath, rm, symlink, unlink, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const { handled, removal } = vi.hoisted(() => ({ handled: new Map<string, (...args: never[]) => unknown>(), removal: { delayMs: 0 } }));
vi.mock('electron', () => ({
  ipcMain: { handle: (channel: string, listener: (...args: never[]) => unknown) => handled.set(channel, listener) },
}));
// Stands for a slow disk: the answers file's removal takes `removal.delayMs` longer than it does on a quiet machine.
vi.mock('../src/main/clarifyAnswers.js', async (importOriginal) => {
  const original = await importOriginal<Record<string, unknown> & { removeAnswersFile: (path: string) => Promise<void> }>();
  return {
    ...original,
    removeAnswersFile: async (path: string): Promise<void> => {
      if (removal.delayMs > 0) await new Promise((resolve) => setTimeout(resolve, removal.delayMs));
      await original.removeAnswersFile(path);
    },
  };
});

// Windows cannot spawn the fake CLI by its shebang: node runs it, so the resume-by-name tests run there too.
vi.mock('../src/cli/launch.js', async (importOriginal) => {
  const original = await importOriginal<typeof LaunchModule>();
  return {
    ...original,
    launchCommand: (...call: Parameters<typeof original.launchCommand>) =>
      process.platform === 'win32' && call[0].endsWith('.mjs') ? { command: process.execPath, args: [call[0], ...call[1]] } : original.launchCommand(...call),
  };
});

// Stands for a permission the account lacks: `realpath`, `stat` and `lstat` of a listed path fail with that code, on every OS.
// `passes` lets that many calls on a path through first, to reach a later check of the same path.
const { refused } = vi.hoisted(() => ({
  refused: { realpath: new Map<string, string>(), stat: new Map<string, string>(), lstat: new Map<string, string>(), passes: new Map<string, number>() },
}));
vi.mock('node:fs/promises', async (importOriginal) => {
  const original = await importOriginal<typeof FsModule>();
  const guard = <A extends unknown[], R>(codes: Map<string, string>, call: (...args: A) => Promise<R>) => (...args: A): Promise<R> => {
    const path = String(args[0]);
    const code = codes.get(path);
    const left = refused.passes.get(path) ?? 0;
    if (code === undefined) return call(...args);
    if (left > 0) {
      refused.passes.set(path, left - 1);
      return call(...args);
    }
    return Promise.reject(Object.assign(new Error(code), { code }));
  };
  return { ...original, realpath: guard(refused.realpath, original.realpath), stat: guard(refused.stat, original.stat), lstat: guard(refused.lstat, original.lstat) };
});

import type * as FsModule from 'node:fs/promises';
import type * as LaunchModule from '../src/cli/launch.js';
import type { CliContext } from '../src/cli/operations.js';
import { CHANNELS, WORKFLOW_INPUT_LIMITS, type ToolRequest, type WorkflowInputChoice, type WorkflowRequest } from '../src/shared/api.js';
import {
  artifactFileProblem,
  artifactPathProblem,
  createWorkflowHandlers,
  parseToolRequest,
  parseWorkflowRequest,
  registerWorkflowIpc,
  watchClarifyOwner,
  type OpenDialogOptions,
  type SaveDialogOptions,
  type WorkflowIpcDeps,
  WORKFLOW_PREVIEW_MAX_CHARS,
  WORKFLOW_LISTING_TTL_MS,
  WORKFLOW_PREVIEW_MAX_QUEUED,
  WORKFLOW_THUMBNAIL_CONCURRENCY,
} from '../src/main/workflowIpc.js';
import {
  PREVIEW_PROXY,
  PREVIEW_WEBRTC_POLICY,
  isPreviewRequestAllowed,
  preparePreview,
  type PreviewContents,
  type PreviewSession,
} from '../src/main/workflowPreview.js';
import { WORKFLOW_THUMBNAIL_SIZE } from '../src/main/workflowThumbnail.js';
import { WorkflowSupervisor } from '../src/main/workflowSupervisor.js';

const FAKE = fileURLToPath(new URL('./fixtures/fake-devteam-workflow.mjs', import.meta.url));
const skip = process.platform === 'win32';

let root: string;
let project: string;
let logFile: string;
const supervisors: WorkflowSupervisor[] = [];
beforeEach(async () => {
  root = await realpath(await mkdtemp(join(tmpdir(), 'devteam-app-workflow-ipc-')));
  project = join(root, 'site');
  logFile = join(root, 'argv.log');
  await mkdir(join(project, 'docs'), { recursive: true });
  await writeFile(join(project, 'docs', 'brief.md'), '# Brief\n');
  await writeFile(join(project, 'docs', 'logo.png'), 'png');
  await writeFile(join(project, 'docs', 'run.sh'), 'echo');
  await writeFile(join(project, 'docs', 'page.html'), '<p>hi</p>');
  await writeFile(join(root, 'outside.md'), 'secret');
  await mkdir(join(project, 'docs', 'kit'), { recursive: true });
  for (const name of ['logo.png', 'mark.svg', 'notes.md', 'tool.exe']) await writeFile(join(project, 'docs', 'kit', name), 'data');
  if (process.platform !== 'win32') await symlink(join(root, 'outside.md'), join(project, 'docs', 'kit', 'escape.png'));
});
afterEach(async () => {
  refused.realpath.clear();
  refused.stat.clear();
  refused.lstat.clear();
  refused.passes.clear();
  // A fake CLI a test left running writes into `root`; stop and drain every one before the tree goes.
  // anyRunning() turns false when the run's end event is applied, not when the child exits: safe today
  // because the fake CLI writes nothing after its end line.
  const all = supervisors.splice(0);
  try {
    for (const supervisor of all) supervisor.stopAll();
    for (const supervisor of all) await vi.waitFor(() => expect(supervisor.anyRunning()).toBe(false), { timeout: 5000 });
  } finally {
    // Windows keeps a child's working folder busy until the process is gone, which follows its end line.
    await rm(root, { recursive: true, force: true, maxRetries: 20, retryDelay: 100 });
  }
});

interface Calls {
  readonly dialogs: OpenDialogOptions[];
  readonly revealed: string[];
  readonly opened: { file: string; root: string }[];
  readonly previewed: { file: string; kind: string }[];
  readonly handedToSystem: string[];
  readonly clipboard: string[];
  readonly saves: SaveDialogOptions[];
}

const PNG = 'data:image/png;base64,iVBORw0KGgo=';

function harness(
  options: {
    mode?: string;
    record?: boolean;
    picks?: string[][];
    /** The folder dialog's answer; the empty string cancels it. */
    folder?: string;
    thumbnail?: (path: string, size: number) => Promise<string | null>;
    env?: Record<string, string>;
    /** What the save dialog answers; the default cancels. */
    saveTo?: string;
    now?: () => number;
    runFolderLimit?: number;
    /** What `shell.openPath` answers: an error text, empty on success. */
    systemAnswer?: string;
    /** Where main writes the pre-run answers files; absent, a run that carries answers cannot start. */
    answersDir?: string;
    /** Where a running check's activity line goes, with the id of the renderer that asked. */
    emitClarify?: WorkflowIpcDeps['emitClarify'];
  } = {},
) {
  const calls: Calls = { dialogs: [], revealed: [], opened: [], previewed: [], handedToSystem: [], clipboard: [], saves: [] };
  const picks = [...(options.picks ?? [])];
  const supervisor = new WorkflowSupervisor({
    emit: () => undefined,
    notify: () => undefined,
    showWindow: () => undefined,
  });
  supervisors.push(supervisor);
  const ctx: CliContext = {
    binary: FAKE,
    cwd: root,
    env: {
      FAKE_WORKFLOW_MODE: options.mode ?? 'wait',
      FAKE_WORKFLOW_LOG: logFile,
      FAKE_WORKFLOW_ROOT: project,
      ...(options.record === true ? { FAKE_WORKFLOW_RECORD: '1' } : {}),
      ...(options.env ?? {}),
    },
  };
  const gated = vi.fn<(command: string) => Promise<CliContext | null>>(() => Promise.resolve(ctx));
  const deps: WorkflowIpcDeps = {
    trustedRenderer: {
      indexUrl: 'file:///app/index.html',
      devServerOrigin: null,
    },
    context: () => Promise.resolve(ctx),
    gatedContext: gated,
    supervisor,
    showOpenDialog: (dialogOptions) => {
      calls.dialogs.push(dialogOptions);
      const next = dialogOptions.properties.includes('openDirectory') ? (options.folder === '' ? [] : [options.folder ?? project]) : (picks.shift() ?? []);
      return Promise.resolve({ canceled: next.length === 0, filePaths: next });
    },
    ...(options.answersDir !== undefined ? { answersDir: options.answersDir } : {}),
    ...(options.emitClarify !== undefined ? { emitClarify: options.emitClarify } : {}),
    ...(options.now !== undefined ? { now: options.now } : {}),
    ...(options.runFolderLimit !== undefined ? { runFolderLimit: options.runFolderLimit } : {}),
    showSaveDialog: (saveOptions) => {
      calls.saves.push(saveOptions);
      return Promise.resolve(options.saveTo === undefined ? { canceled: true } : { canceled: false, filePath: options.saveTo });
    },
    showItemInFolder: (path) => calls.revealed.push(path),
    thumbnail: (path, size) => (options.thumbnail ?? (() => Promise.resolve(PNG)))(path, size),
    openPreview: (file, projectRoot) => {
      calls.opened.push({ file, root: projectRoot });
    },
    openFilePreview: (file, kind) => {
      calls.previewed.push({ file, kind });
    },
    openInSystem: (path) => {
      calls.handedToSystem.push(path);
      return Promise.resolve(options.systemAnswer ?? '');
    },
    writeClipboard: (text) => {
      calls.clipboard.push(text);
      return Promise.resolve();
    },
  };
  const handlers = createWorkflowHandlers(deps);
  const argvs = async (): Promise<string[][]> =>
    existsSync(logFile)
      ? (await readFile(logFile, 'utf8'))
          .trim()
          .split('\n')
          .filter(Boolean)
          .map((line) => JSON.parse(line) as string[])
      : [];
  return { handlers, calls, supervisor, gated, argvs, ctx, deps };
}

const request = (overrides: Partial<WorkflowRequest> = {}): WorkflowRequest => ({
  workflow: 'static-site',
  path: project,
  provider: 'claude',
  repository: 'acme/site',
  visibility: 'private',
  mode: 'link',
  inputs: {},
  options: {},
  ...overrides,
});

async function chosen(choice: Promise<WorkflowInputChoice>) {
  const answer = await choice;
  if (!answer.chosen) throw new Error(`nothing chosen: ${answer.message ?? ''}`);
  return answer;
}

describe('the request shape', () => {
  it('accepts exactly the documented shape and rebuilds it', () => {
    expect(
      parseWorkflowRequest({
        ...request(),
        extra: 'dropped',
        inputs: { logo: ['a', 'a', 'b'] },
      }),
    ).toEqual(request({ inputs: { logo: ['a', 'b'] } }));
  });

  it('keeps the options as plain tokens and refuses anything else', () => {
    expect(parseWorkflowRequest(request({ options: { cms: 'nuvicms' } }))).toEqual(request({ options: { cms: 'nuvicms' } }));
    expect(parseWorkflowRequest({ ...request(), options: undefined })).toEqual(request());
    for (const options of [[], 'x', { cms: 5 }, { cms: '--x' }, { cms: 'a b' }, { 'C M S': 'none' }, { cms: '' }]) {
      expect(typeof parseWorkflowRequest({ ...request(), options }), JSON.stringify(options)).toBe('string');
    }
  });

  it('refuses everything else', () => {
    for (const bad of [
      null,
      'x',
      { ...request(), workflow: '--x' },
      { ...request(), path: 5 },
      { ...request(), provider: 'gpt' },
      { ...request(), repository: 'acme' },
      { ...request(), repository: 'acme/..' },
      { ...request(), visibility: 'secret' },
      { ...request(), mode: 'sideways' },
      { ...request(), mode: undefined },
      { ...request(), inputs: [] },
      { ...request(), inputs: { 'A B': [] } },
      { ...request(), inputs: { logo: 'a' } },
      { ...request(), inputs: { logo: [1] } },
      {
        ...request(),
        inputs: {
          logo: Array.from({ length: WORKFLOW_INPUT_LIMITS.maxFiles + 1 }, (_, index) => String(index)),
        },
      },
    ]) {
      expect(typeof parseWorkflowRequest(bad), JSON.stringify(bad)).toBe('string');
    }
  });
});

describe.skipIf(skip)('a folder main never handed out', () => {
  it('is refused by every channel, before any CLI is spawned', async () => {
    const { handlers, argvs, gated } = harness();
    const refusedResult = {
      ok: false,
      kind: 'refused',
      message: expect.stringContaining('never offered'),
    };
    expect(await handlers.workflowPreflight(request())).toMatchObject(refusedResult);
    expect(await handlers.workflowStart(request())).toMatchObject({
      started: false,
      message: expect.stringContaining('never offered'),
    });
    expect(await handlers.workflowResume(project)).toMatchObject({
      started: false,
    });
    expect(await handlers.workflowStop(project)).toMatchObject({ ok: false });
    expect(await handlers.workflowSnapshot(project)).toBeNull();
    expect(await handlers.workflowStatus(project)).toMatchObject(refusedResult);
    expect(await handlers.workflowArtifact(project, 'brief')).toMatchObject(refusedResult);
    for (const act of [handlers.revealWorkflowArtifact, handlers.openWorkflowArtifact, handlers.copyWorkflowArtifact]) {
      expect(await act(project, 'brief', 'brief')).toMatchObject({ ok: false });
    }
    expect(await handlers.workflowStatus(5)).toMatchObject({ ok: false });
    expect(await argvs()).toEqual([]);
    expect(gated).not.toHaveBeenCalled();
  });

  it('is accepted once the picker handed it back, however the renderer spells it', async () => {
    const { handlers } = harness();
    expect(await handlers.chooseWorkflowFolder()).toEqual({
      chosen: true,
      path: project,
    });
    expect(await handlers.workflowStatus(`${project}/`)).toMatchObject({
      ok: true,
      data: { run: null },
    });
    expect(await handlers.workflowStatus(join(root, 'other'))).toMatchObject({
      ok: false,
      kind: 'refused',
    });
  });

  it('accepts a bound project by its id, resolved from the CLI list, and refuses an unknown id', async () => {
    const { handlers } = harness();
    expect(await handlers.workflowDetect(project)).toMatchObject({ ok: false, kind: 'refused' });
    expect(await handlers.offerWorkflowProject('nope')).toMatchObject({ ok: false, kind: 'refused' });
    expect(await handlers.offerWorkflowProject(5)).toMatchObject({ ok: false, kind: 'refused' });
    expect(await handlers.offerWorkflowProject('bound-1')).toMatchObject({ ok: true, data: { path: project } });
    // Accepted now: the fake CLI has no `detect`, so it fails there rather than being refused by main.
    expect(await handlers.workflowDetect(project)).not.toMatchObject({ kind: 'refused' });
  });

  it('lets the folder picker create a folder', async () => {
    const { handlers, calls } = harness();
    await handlers.chooseWorkflowFolder();
    expect(calls.dialogs[0]?.properties).toEqual(['openDirectory', 'createDirectory']);
  });

  it('accepts a listed resumable run\'s folder for that run only, never to start a new one', async () => {
    const { handlers, calls } = harness({ record: true });
    const listed = await handlers.workflowRuns();
    expect(listed).toMatchObject({ ok: true, data: { runs: [{ project_id: 'p1', path: project, resumable: true }, { project_id: 'p2' }, { project_id: 'p3' }] } });
    expect(calls.dialogs).toEqual([]);
    expect(await handlers.workflowStatus(project)).toMatchObject({ ok: true, data: { run: { workflow: 'static-site', resumable: false } } });
    expect(await handlers.workflowSnapshot(project)).toBeNull();
    // A new run needs the folder dialog: the registry's list is not the person's choice.
    expect(await handlers.workflowDetect(project)).toMatchObject({ ok: false, kind: 'refused' });
    expect(await handlers.workflowPreflight(request({ path: project }))).toMatchObject({ ok: false, kind: 'refused' });
    expect(await handlers.workflowStart(request({ path: project }))).toMatchObject({ started: false });
    // Not absolute, or not resumable: never accepted.
    expect(await handlers.workflowStatus('relative/elsewhere')).toMatchObject({ ok: false, kind: 'refused' });
    expect(await handlers.workflowStatus(`${project}-done`)).toMatchObject({ ok: false, kind: 'refused' });
  });
});

describe.skipIf(skip)('client files', () => {
  async function files() {
    await writeFile(join(root, 'brief.pdf'), 'pdf');
    await writeFile(join(root, 'notes.md'), 'notes');
    await writeFile(join(root, 'logo.png'), 'png');
    await writeFile(join(root, 'malware.exe'), 'exe');
    await mkdir(join(root, 'folder.pdf'));
  }

  it('are chosen for one input, filtered to its extensions, and returned without their paths', async () => {
    await files();
    const { handlers, calls } = harness({
      picks: [
        [join(root, 'brief.pdf'), join(root, 'notes.md'), join(root, 'malware.exe'), join(root, 'folder.pdf'), join(root, 'missing.pdf')],
      ],
    });
    const answer = await chosen(handlers.chooseWorkflowInputs('static-site', 'briefing'));
    expect(calls.dialogs[0]).toMatchObject({
      properties: ['openFile', 'multiSelections'],
      filters: [{ extensions: ['pdf', 'docx', 'md'] }],
    });
    expect(answer.files.map((file) => file.name)).toEqual(['brief.pdf', 'notes.md']);
    expect(answer.files.map((file) => file.size)).toEqual([3, 5]);
    expect(answer.refused).toHaveLength(3);
    expect(JSON.stringify(answer)).not.toContain(root);
    for (const file of answer.files) expect(Object.keys(file).sort()).toEqual(['id', 'name', 'size']);
  });

  it('refuse a workflow or input the CLI does not list, and a dismissed dialog', async () => {
    const { handlers, calls } = harness({ picks: [[]] });
    expect(await handlers.chooseWorkflowInputs('nope', 'briefing')).toMatchObject({ chosen: false, message: expect.any(String) });
    expect(await handlers.chooseWorkflowInputs('static-site', 'nope')).toMatchObject({ chosen: false, message: expect.any(String) });
    expect(await handlers.chooseWorkflowInputs('--x', 'briefing')).toMatchObject({ chosen: false });
    expect(await handlers.chooseWorkflowInputs('static-site', 5)).toMatchObject({ chosen: false });
    expect(calls.dialogs).toHaveLength(0);
    expect(await handlers.chooseWorkflowInputs('static-site', 'briefing')).toEqual({ chosen: false });
  });

  it('are capped by count', async () => {
    const paths: string[] = [];
    for (let index = 0; index < WORKFLOW_INPUT_LIMITS.maxFiles + 2; index += 1) {
      const path = join(root, `f${String(index)}.md`);
      await writeFile(path, 'x');
      paths.push(path);
    }
    const { handlers } = harness({ picks: [paths] });
    const answer = await chosen(handlers.chooseWorkflowInputs('static-site', 'briefing'));
    expect(answer.files).toHaveLength(WORKFLOW_INPUT_LIMITS.maxFiles);
    expect(answer.refused).toHaveLength(2);
  });

  it('reach `workflow preflight` as repeatable `--input key=path` of the real file', async () => {
    await files();
    const { handlers, argvs } = harness({
      picks: [[join(root, 'brief.pdf'), join(root, 'notes.md')], [join(root, 'logo.png')]],
    });
    await handlers.chooseWorkflowFolder();
    const briefing = await chosen(handlers.chooseWorkflowInputs('static-site', 'briefing'));
    const logo = await chosen(handlers.chooseWorkflowInputs('static-site', 'logo'));
    const result = await handlers.workflowPreflight(
      request({
        inputs: {
          briefing: briefing.files.map((file) => file.id),
          logo: logo.files.map((file) => file.id),
        },
      }),
    );
    expect(result).toMatchObject({
      ok: true,
      data: {
        ready: false,
        checks: [{ id: 'github', fix: 'Connect it in Integrations' }, { id: 'git' }],
      },
    });
    const argv = (await argvs()).find((entry) => entry[1] === 'preflight');
    expect(argv).toEqual([
      'workflow',
      'preflight',
      'static-site',
      '--path',
      project,
      '--provider',
      'claude',
      '--repo',
      'acme/site',
      '--mode',
      'link',
      '--input',
      `briefing=${join(root, 'brief.pdf')}`,
      '--input',
      `briefing=${join(root, 'notes.md')}`,
      '--input',
      `logo=${join(root, 'logo.png')}`,
    ]);
  });

  it('are refused when the id is unknown, belongs to another input, or the file changed on disk', async () => {
    await files();
    const { handlers, argvs } = harness({ picks: [[join(root, 'brief.pdf')]] });
    await handlers.chooseWorkflowFolder();
    const briefing = await chosen(handlers.chooseWorkflowInputs('static-site', 'briefing'));
    const id = briefing.files[0]?.id ?? '';
    const refused = { ok: false, kind: 'refused' };
    expect(await handlers.workflowPreflight(request({ inputs: { briefing: ['made-up'] } }))).toMatchObject(refused);
    expect(await handlers.workflowPreflight(request({ inputs: { logo: [id] } }))).toMatchObject(refused);
    expect(await handlers.workflowPreflight(request({ inputs: { surprise: [id] } }))).toMatchObject(refused);
    await unlink(join(root, 'brief.pdf'));
    expect(await handlers.workflowPreflight(request({ inputs: { briefing: [id] } }))).toMatchObject({
      ...refused,
      message: expect.stringContaining('not a regular file'),
    });
    expect((await argvs()).some((entry) => entry[1] === 'preflight')).toBe(false);
  });
});

describe.skipIf(skip)('answering an approval (ADR-0086)', () => {
  it('runs `workflow answer` through the gated context, with the options after the two words', async () => {
    const { handlers, argvs, gated } = harness();
    await handlers.chooseWorkflowFolder();
    expect(await handlers.workflowAnswer(project, 'approval', 'b', 'keep it calm')).toEqual({ ok: true });
    expect(gated).toHaveBeenCalledWith('workflow answer');
    expect((await argvs()).find((entry) => entry[1] === 'answer')).toEqual([
      'workflow',
      'answer',
      'approval',
      '--choice',
      'b',
      '--notes',
      'keep it calm',
      '--path',
      project,
    ]);
  });

  it('sends no --notes for an empty note, and says what the CLI refused', async () => {
    const ok = harness();
    await ok.handlers.chooseWorkflowFolder();
    await ok.handlers.workflowAnswer(project, 'approval', 'b', '');
    expect((await ok.argvs()).find((entry) => entry[1] === 'answer')).not.toContain('--notes');

    const refused = harness({ env: { FAKE_WORKFLOW_ANSWER_FAIL: 'unknown choice `z`' } });
    await refused.handlers.chooseWorkflowFolder();
    expect(await refused.handlers.workflowAnswer(project, 'approval', 'z', '')).toMatchObject({
      ok: false,
      message: expect.stringContaining('unknown choice'),
    });
  });

  it('refuses a folder not offered, a malformed answer and a withheld declaration before spawning', async () => {
    const { handlers, argvs, gated } = harness();
    expect(await handlers.workflowAnswer(project, 'approval', 'b', '')).toMatchObject({ ok: false });
    await handlers.chooseWorkflowFolder();
    expect(await handlers.workflowAnswer(project, 'Bad Step', 'b', '')).toMatchObject({ ok: false });
    expect(await handlers.workflowAnswer(project, 'approval', '--force', '')).toMatchObject({ ok: false });
    expect(await handlers.workflowAnswer(project, 'approval', 'b', 'x'.repeat(2001))).toMatchObject({ ok: false });
    expect(await handlers.workflowAnswer(project, 5, 'b', '')).toMatchObject({ ok: false });
    gated.mockResolvedValueOnce(null);
    expect(await handlers.workflowAnswer(project, 'approval', 'b', '')).toMatchObject({
      ok: false,
      message: expect.stringContaining('withheld'),
    });
    expect((await argvs()).some((entry) => entry[1] === 'answer')).toBe(false);
  });

  it('is refused while a run is live in the folder', async () => {
    const { handlers, argvs, supervisor } = harness();
    await handlers.chooseWorkflowFolder();
    expect(await handlers.workflowStart(request())).toMatchObject({ started: true });
    expect(await handlers.workflowAnswer(project, 'approval', 'b', '')).toMatchObject({
      ok: false,
      message: expect.stringContaining('run in progress'),
    });
    await handlers.workflowStop(project);
    for (let waited = 0; supervisor.isRunning(project) && waited < 400; waited += 1)
      await new Promise((resolve) => setTimeout(resolve, 20));
    expect((await argvs()).some((entry) => entry[1] === 'answer')).toBe(false);
  });

  it('passes the chosen options to preflight and to the run', async () => {
    const { handlers, argvs, supervisor } = harness();
    await handlers.chooseWorkflowFolder();
    await handlers.workflowPreflight(request({ options: { cms: 'nuvicms' } }));
    expect(await handlers.workflowStart(request({ options: { cms: 'nuvicms' } }))).toMatchObject({ started: true });
    await handlers.workflowStop(project);
    for (let waited = 0; supervisor.isRunning(project) && waited < 400; waited += 1)
      await new Promise((resolve) => setTimeout(resolve, 20));
    const argv = await argvs();
    expect(argv.find((entry) => entry[1] === 'preflight')?.slice(-2)).toEqual(['--option', 'cms=nuvicms']);
    expect(argv.find((entry) => entry[1] === 'run')).toEqual(expect.arrayContaining(['--option', 'cms=nuvicms']));
  });
});

describe.skipIf(skip)('running', () => {
  it('starts one run per folder, builds the argv from ids, and stops it', async () => {
    await writeFile(join(root, 'brief.pdf'), 'pdf');
    const { handlers, argvs, gated, supervisor } = harness({
      picks: [[join(root, 'brief.pdf')]],
    });
    await handlers.chooseWorkflowFolder();
    const briefing = await chosen(handlers.chooseWorkflowInputs('static-site', 'briefing'));
    const input = request({
      inputs: { briefing: briefing.files.map((file) => file.id) },
    });
    const started = await handlers.workflowStart(input);
    expect(started).toMatchObject({
      started: true,
      snapshot: { projectPath: project, state: 'starting' },
    });
    expect(gated).toHaveBeenCalledWith('workflow run');
    expect(await handlers.workflowStart(input)).toMatchObject({
      started: false,
      message: expect.stringContaining('already has a run'),
    });
    expect(await handlers.workflowSnapshot(project)).toMatchObject({
      projectPath: project,
    });

    expect(await handlers.workflowStop(project)).toEqual({ ok: true });
    for (let waited = 0; supervisor.isRunning(project) && waited < 400; waited += 1)
      await new Promise((resolve) => setTimeout(resolve, 20));
    expect(await handlers.workflowSnapshot(project)).toMatchObject({
      state: 'ended',
      end: { reason: 'stdin-closed' },
    });
    // Nothing is running any more, so a second stop says so instead of "stopping".
    expect(await handlers.workflowStop(project)).toMatchObject({ ok: false, message: expect.stringContaining('No run') });
    const argv = (await argvs()).find((entry) => entry[1] === 'run');
    expect(argv).toEqual([
      'workflow',
      'run',
      'static-site',
      '--path',
      project,
      '--provider',
      'claude',
      '--repo',
      'acme/site',
      '--mode',
      'link',
      '--visibility',
      'private',
      '--input',
      `briefing=${join(root, 'brief.pdf')}`,
    ]);
  });

  it('is withheld when the schema declaration is, and refuses a malformed request', async () => {
    const { handlers, gated, argvs } = harness();
    await handlers.chooseWorkflowFolder();
    gated.mockResolvedValueOnce(null);
    expect(await handlers.workflowStart(request())).toMatchObject({
      started: false,
      message: expect.stringContaining('withheld'),
    });
    expect(await handlers.workflowStart({ nope: true })).toMatchObject({
      started: false,
    });
    expect(await argvs()).toEqual([]);
  });

  it('resumes from the stored record, with no inputs, and refuses when there is none', async () => {
    const none = harness();
    await none.handlers.chooseWorkflowFolder();
    expect(await none.handlers.workflowResume(project)).toMatchObject({
      started: false,
      message: expect.stringContaining('no earlier run'),
    });

    const { handlers, argvs, supervisor } = harness({ record: true });
    await handlers.chooseWorkflowFolder();
    expect(await handlers.workflowResume(project)).toMatchObject({
      started: true,
    });
    await handlers.workflowStop(project);
    for (let waited = 0; supervisor.isRunning(project) && waited < 400; waited += 1)
      await new Promise((resolve) => setTimeout(resolve, 20));
    const argv = (await argvs()).find((entry) => entry[1] === 'run');
    expect(argv).toEqual([
      'workflow',
      'run',
      'static-site',
      '--path',
      project,
      '--provider',
      'claude',
      '--repo',
      'acme/site',
      '--visibility',
      'private',
      '--resume',
    ]);
  });
});

describe.skipIf(skip)('artifacts', () => {
  it('reveal, open and copy a document inside the project, whether its path is absolute or relative', async () => {
    const { handlers, calls } = harness();
    await handlers.chooseWorkflowFolder();
    expect(await handlers.revealWorkflowArtifact(project, 'brief', 'brief')).toEqual({ ok: true });
    expect(await handlers.openWorkflowArtifact(project, 'brief', 'page')).toEqual({ ok: true });
    expect(await handlers.copyWorkflowArtifact(project, 'brief', 'brief')).toEqual({ ok: true });
    const real = join(project, 'docs', 'brief.md');
    expect(calls.revealed).toEqual([real]);
    expect(calls.opened).toEqual([{ file: join(project, 'docs', 'page.html'), root: project }]);
    expect(calls.clipboard).toEqual(['# Brief\n']);
  });

  it('refuse a path outside the project, a wrong extension, an unknown key and a bad step', async () => {
    const { handlers, calls } = harness();
    await handlers.chooseWorkflowFolder();
    expect(await handlers.openWorkflowArtifact(project, 'brief', 'outside')).toMatchObject({
      ok: false,
      message: expect.stringContaining('outside'),
    });
    expect(await handlers.revealWorkflowArtifact(project, 'brief', 'image')).toMatchObject({
      ok: false,
      message: expect.stringContaining('Markdown and HTML'),
    });
    expect(await handlers.openWorkflowArtifact(project, 'brief', 'brief')).toMatchObject({
      ok: false,
      message: expect.stringContaining('Only HTML'),
    });
    expect(await handlers.openWorkflowArtifact(project, 'brief', 'script')).toMatchObject({ ok: false });
    expect(await handlers.openWorkflowArtifact(project, 'brief', 'made-up')).toMatchObject({ ok: false });
    expect(await handlers.openWorkflowArtifact(project, '../x', 'brief')).toMatchObject({ ok: false });
    expect(await handlers.openWorkflowArtifact(project, 'brief', 5)).toMatchObject({ ok: false });
    expect(calls.opened).toEqual([]);
    expect(calls.revealed).toEqual([]);
  });

  it('refuse a copy when the CLI sent no content', async () => {
    const { handlers, calls } = harness();
    await handlers.chooseWorkflowFolder();
    expect(await handlers.copyWorkflowArtifact(project, 'brief', 'relative')).toMatchObject({
      ok: false,
      message: expect.stringContaining('too large'),
    });
    expect(calls.clipboard).toEqual([]);
  });

  it("lists a step's documents through the CLI", async () => {
    const { handlers } = harness();
    await handlers.chooseWorkflowFolder();
    const result = await handlers.workflowArtifact(project, 'brief');
    expect(result).toMatchObject({
      ok: true,
      data: {
        artifacts: expect.arrayContaining([expect.objectContaining({ key: 'brief', kind: 'markdown' })]),
      },
    });
    expect(await handlers.workflowArtifact(project, 'Not A Step')).toMatchObject({ ok: false, kind: 'refused' });
  });
});

describe.skipIf(skip)('kit images and saves', () => {
  const kit = (h: ReturnType<typeof harness>) => h.handlers.chooseWorkflowFolder();

  it('previews an image the CLI listed, through the same thumbnail dep, and nothing else', async () => {
    const thumbnail = vi.fn<(path: string, size: number) => Promise<string | null>>(() => Promise.resolve(PNG));
    const h = harness({ thumbnail });
    await kit(h);
    expect(await h.handlers.workflowArtifactPreview(project, 'logo', 'kit', 'logo.png')).toEqual({ ok: true, dataUrl: PNG });
    expect(await h.handlers.workflowArtifactPreview(project, 'logo', 'kit', 'mark.svg')).toEqual({ ok: true, dataUrl: PNG });
    expect(thumbnail).toHaveBeenCalledWith(join(project, 'docs', 'kit', 'logo.png'), WORKFLOW_THUMBNAIL_SIZE);
  });

  it('refuses an unknown key, an unknown file, a non-image kind, a bad extension and a symlink out of the project', async () => {
    const thumbnail = vi.fn<(path: string, size: number) => Promise<string | null>>(() => Promise.resolve(PNG));
    const h = harness({ thumbnail });
    await kit(h);
    const none = { ok: false };
    expect(await h.handlers.workflowArtifactPreview(project, 'logo', 'nope', 'logo.png')).toEqual(none);
    expect(await h.handlers.workflowArtifactPreview(project, 'logo', 'brief', 'logo.png')).toEqual(none);
    expect(await h.handlers.workflowArtifactPreview(project, 'logo', 'kit', 'missing.png')).toEqual(none);
    expect(await h.handlers.workflowArtifactPreview(project, 'logo', 'kit', '../logo.png')).toEqual(none);
    expect(await h.handlers.workflowArtifactPreview(project, 'logo', 'kit', 'notes.md')).toEqual(none);
    expect(await h.handlers.workflowArtifactPreview(project, 'logo', 'kit', 'tool.exe')).toEqual(none);
    expect(await h.handlers.workflowArtifactPreview(project, 'logo', 'kit', 'escape.png')).toEqual(none);
    expect(await h.handlers.workflowArtifactPreview(project, 'logo', 'kit', 5)).toEqual(none);
    expect(await h.handlers.workflowArtifactPreview(root, 'logo', 'kit', 'logo.png')).toEqual(none);
    expect(thumbnail).not.toHaveBeenCalled();
  });

  it('refuses a thumbnail that is not a bounded PNG data URL, or that throws', async () => {
    const h = harness({ thumbnail: () => Promise.resolve('data:text/html;base64,AAAA') });
    await kit(h);
    expect(await h.handlers.workflowArtifactPreview(project, 'logo', 'kit', 'logo.png')).toEqual({ ok: false });
    const boom = harness({ thumbnail: () => Promise.reject(new Error('decode')) });
    await kit(boom);
    expect(await boom.handlers.workflowArtifactPreview(project, 'logo', 'kit', 'logo.png')).toEqual({ ok: false });
  });

  it('renders at most four thumbnails at once and queues the rest', async () => {
    let inFlight = 0;
    let peak = 0;
    const releases: (() => void)[] = [];
    const h = harness({
      thumbnail: () => {
        inFlight += 1;
        peak = Math.max(peak, inFlight);
        return new Promise<string>((done) => {
          releases.push(() => {
            inFlight -= 1;
            done(PNG);
          });
        });
      },
    });
    await kit(h);
    const all = Array.from({ length: 6 }, () => h.handlers.workflowArtifactPreview(project, 'logo', 'kit', 'logo.png'));
    await vi.waitFor(() => expect(releases).toHaveLength(4));
    await new Promise((done) => setTimeout(done, 30));
    expect(releases).toHaveLength(4);
    releases.shift()?.();
    await vi.waitFor(() => expect(releases).toHaveLength(4));
    while (releases.length > 0) {
      releases.shift()?.();
      await new Promise((done) => setTimeout(done, 5));
    }
    const results = await Promise.all(all);
    expect(results.every((result) => result.ok)).toBe(true);
    expect(peak).toBe(4);
  });

  const listings = async (h: ReturnType<typeof harness>) => (await h.argvs()).filter((argv) => argv[1] === 'artifact').length;

  it('runs the CLI lookup once for a burst of previews of one step', async () => {
    const h = harness();
    await kit(h);
    const all = await Promise.all(Array.from({ length: 12 }, () => h.handlers.workflowArtifactPreview(project, 'logo', 'kit', 'logo.png')));
    expect(all.every((answer) => answer.ok)).toBe(true);
    expect(await listings(h)).toBe(1);
  });

  it('asks the CLI again once the cached listing is older than the TTL', async () => {
    let clock = 1_000;
    const h = harness({ now: () => clock });
    await kit(h);
    await h.handlers.workflowArtifactPreview(project, 'logo', 'kit', 'logo.png');
    clock += WORKFLOW_LISTING_TTL_MS - 1;
    await h.handlers.workflowArtifactPreview(project, 'logo', 'kit', 'mark.svg');
    expect(await listings(h)).toBe(1);
    clock += 2;
    await h.handlers.workflowArtifactPreview(project, 'logo', 'kit', 'logo.png');
    expect(await listings(h)).toBe(2);
  });

  it('never serves a save from the cache', async () => {
    const h = harness({ saveTo: join(root, 'x.png') });
    await kit(h);
    await h.handlers.workflowArtifactPreview(project, 'logo', 'kit', 'logo.png');
    expect(await listings(h)).toBe(1);
    expect(await h.handlers.saveWorkflowArtifactFile(project, 'logo', 'kit', 'logo.png')).toEqual({ saved: true });
    expect(await listings(h)).toBe(2);
  });

  it('refuses a new preview once the queue is full, and serves the queued ones when slots free', async () => {
    const releases: (() => void)[] = [];
    const h = harness({
      thumbnail: () => new Promise<string>((done) => releases.push(() => done(PNG))),
    });
    await kit(h);
    const total = WORKFLOW_THUMBNAIL_CONCURRENCY + WORKFLOW_PREVIEW_MAX_QUEUED;
    const accepted = Array.from({ length: total }, () => h.handlers.workflowArtifactPreview(project, 'logo', 'kit', 'logo.png'));
    expect(await h.handlers.workflowArtifactPreview(project, 'logo', 'kit', 'logo.png')).toEqual({ ok: false });
    await vi.waitFor(() => expect(releases).toHaveLength(WORKFLOW_THUMBNAIL_CONCURRENCY));
    while (releases.length > 0) {
      releases.shift()?.();
      await new Promise((done) => setTimeout(done, 3));
    }
    await vi.waitFor(async () => expect((await Promise.race([Promise.all(accepted), new Promise((r) => setTimeout(() => r(null), 5))])) !== null || releases.length > 0).toBe(true));
    while (releases.length > 0) releases.shift()?.();
    const results = await Promise.all(accepted);
    expect(results.every((answer) => answer.ok)).toBe(true);
  }, 20_000);

  it('hands its slot to the next request when a thumbnail job throws', async () => {
    let calls = 0;
    const h = harness({
      thumbnail: () => {
        calls += 1;
        return calls <= WORKFLOW_THUMBNAIL_CONCURRENCY ? Promise.reject(new Error('decode')) : Promise.resolve(PNG);
      },
    });
    await kit(h);
    const all = await Promise.all(Array.from({ length: 6 }, () => h.handlers.workflowArtifactPreview(project, 'logo', 'kit', 'logo.png')));
    expect(all.filter((answer) => answer.ok)).toHaveLength(2);
    expect(all.filter((answer) => !answer.ok)).toHaveLength(4);
  });

  it('answers cancelled when the save dialog is closed, and runs nothing', async () => {
    const h = harness();
    await kit(h);
    expect(await h.handlers.saveWorkflowArtifactFile(project, 'logo', 'kit', 'logo.png')).toEqual({ saved: false, cancelled: true });
    expect(await h.handlers.saveWorkflowArtifactZip(project, 'logo', 'kit')).toEqual({ saved: false, cancelled: true });
    expect((await h.argvs()).filter((argv) => argv[1] === 'export')).toEqual([]);
    expect(h.calls.saves.map((options) => options.defaultName)).toEqual(['logo.png', 'kit.zip']);
  });

  it('exports one file or the whole kit to the dialog path and never returns that path', async () => {
    const target = join(root, 'out', 'chosen.png');
    const h = harness({ saveTo: target });
    await kit(h);
    const file = await h.handlers.saveWorkflowArtifactFile(project, 'logo', 'kit', 'logo.png');
    const zip = await h.handlers.saveWorkflowArtifactZip(project, 'logo', 'kit');
    expect(file).toEqual({ saved: true });
    expect(zip).toEqual({ saved: true });
    expect(JSON.stringify([file, zip])).not.toContain('chosen');
    const exports = (await h.argvs()).filter((argv) => argv[1] === 'export');
    expect(exports).toEqual([
      ['workflow', 'export', 'logo', '--key', 'kit', '--file', 'logo.png', '--to', target, '--overwrite', '--path', project],
      ['workflow', 'export', 'logo', '--key', 'kit', '--to', target, '--overwrite', '--path', project],
    ]);
    expect(h.calls.saves[1]).toMatchObject({ defaultName: 'kit.zip', filters: [{ extensions: ['zip'] }] });
  });

  it('refuses to save a file the step did not list or one that leaves the project', async () => {
    const h = harness({ saveTo: join(root, 'x.png') });
    await kit(h);
    expect(await h.handlers.saveWorkflowArtifactFile(project, 'logo', 'kit', 'missing.png')).toMatchObject({ saved: false, cancelled: false });
    expect(await h.handlers.saveWorkflowArtifactFile(project, 'logo', 'kit', 'escape.png')).toMatchObject({ saved: false, cancelled: false });
    expect(await h.handlers.saveWorkflowArtifactFile(project, 'logo', 'brief', 'brief.md')).toMatchObject({ saved: false, cancelled: false });
    expect(await h.handlers.saveWorkflowArtifactZip(project, 'logo', 'brief')).toMatchObject({ saved: false, cancelled: false });
    expect(await h.handlers.saveWorkflowArtifactZip(root, 'logo', 'kit')).toMatchObject({ saved: false, cancelled: false });
    expect(h.calls.saves).toEqual([]);
  });

  it('maps a CLI failure to the answer with the CLI message', async () => {
    const h = harness({ saveTo: join(root, 'x.zip'), env: { FAKE_WORKFLOW_EXPORT_FAIL: 'disk is full' } });
    await kit(h);
    const answer = await h.handlers.saveWorkflowArtifactZip(project, 'logo', 'kit');
    expect(answer).toMatchObject({ saved: false, cancelled: false });
    expect(JSON.stringify(answer)).toContain('disk is full');
  });

  it('refuses a second save while one is running for the same project', async () => {
    const h = harness({ saveTo: join(root, 'x.zip'), env: { FAKE_WORKFLOW_EXPORT_DELAY_MS: '300' } });
    await kit(h);
    const first = h.handlers.saveWorkflowArtifactZip(project, 'logo', 'kit');
    const second = await h.handlers.saveWorkflowArtifactFile(project, 'logo', 'kit', 'logo.png');
    expect(second).toMatchObject({ saved: false, cancelled: false, message: expect.stringContaining('already in progress') });
    expect(await first).toEqual({ saved: true });
    expect(await h.handlers.saveWorkflowArtifactFile(project, 'logo', 'kit', 'logo.png')).toEqual({ saved: true });
  });
});

describe('a tool start on a project that is not ready (ADR-0092)', () => {
  const unbound = (ids: readonly string[]) =>
    JSON.stringify({
      ready: false,
      checks: [
        { id: 'folder', ok: false, reason: 'unbound', message: '/p/site is not a project bound on this machine', fix: 'Bind it first: `devteam bind /p/site`' },
        ...ids.map((id) => ({ id, ok: false, reason: 'no-git', message: '/p/site is not a git work tree.', fix: 'Run `git init` in the project folder.' })),
      ],
    });

  it.each([{}, { queueIfBusy: true }])('refuses with what to do, asks preflight once and starts no run (%j)', async (extra) => {
    const { handlers, argvs } = harness({ env: { FAKE_WORKFLOW_TOOL_PREFLIGHT: unbound(['git']) } });
    await handlers.chooseWorkflowFolder();

    const answer = await handlers.toolStart(toolRequest(extra));

    expect(answer).toMatchObject({ started: false, message: expect.stringContaining(`is not set up with devteam on this computer. The folder is not a git repository: run git init in it first.`) });
    expect(answer).toMatchObject({ message: expect.stringContaining(`devteam bind "${project}"`) });
    const calls = await argvs();
    expect(calls.filter((argv) => argv[1] === 'preflight')).toHaveLength(1);
    expect(calls.some((argv) => argv[1] === 'run')).toBe(false);
  });

  it('starts after one preflight when every check passes', async () => {
    const { handlers, argvs, supervisor } = harness({ mode: 'complete' });
    await handlers.chooseWorkflowFolder();
    expect(await handlers.toolStart(toolRequest())).toMatchObject({ started: true });
    await vi.waitFor(() => expect(supervisor.snapshot(project)?.state).toBe('ended'), { timeout: 5000 });
    expect((await argvs()).filter((argv) => argv[1] === 'preflight')).toHaveLength(1);
  });
});

describe('the downloadable log', () => {
  it('refuses a run it does not know, a folder it never offered and a check it did not run, asking nowhere', async () => {
    const { handlers, calls } = harness({ saveTo: join(root, 'log.txt') });
    expect(await handlers.saveRunLog(project)).toMatchObject({ saved: false, cancelled: false });
    await handlers.chooseWorkflowFolder();
    expect(await handlers.saveRunLog(project)).toEqual({ saved: false, cancelled: false, message: 'There is no log of that run to save.' });
    expect(await handlers.saveRunLog(project, 'logo-kit', 'fedcba9876543210')).toMatchObject({ saved: false, cancelled: false });
    expect(await handlers.saveRunLog(project, 'logo-kit', '../x')).toMatchObject({ saved: false, cancelled: false });
    expect(await handlers.saveCheckLog('nope')).toMatchObject({ saved: false, cancelled: false });
    expect(calls.saves).toHaveLength(0);
  });

  it('writes the run it supervised to the chosen file', async () => {
    const target = join(root, 'log.txt');
    const { handlers, calls, supervisor } = harness({ mode: 'complete', saveTo: target, env: { FAKE_WORKFLOW_TOOL_RUN_ID: '0123456789abcdef' } });
    await handlers.chooseWorkflowFolder();
    await handlers.toolStart(toolRequest());
    await vi.waitFor(() => expect(supervisor.snapshot(project)?.state).toBe('ended'));
    const runId = supervisor.snapshot(project)?.run_id ?? undefined;
    expect(await handlers.saveRunLog(project, 'logo-kit', runId)).toEqual({ saved: true });
    expect(calls.saves[0]?.defaultName).toMatch(/^devteam-log-logo-kit-\d{8}-\d{6}\.txt$/);
    const log = await readFile(target, 'utf8');
    expect(log).toContain('devteam run log');
    expect(log).toContain('Workflow: logo-kit');
  });

  it('writes a run it only knows from the stored record', async () => {
    const target = join(root, 'log.txt');
    const { handlers } = harness({ record: true, saveTo: target, env: { FAKE_WORKFLOW_RECORD_RUN_ID: '0123456789abcdef' } });
    await handlers.chooseWorkflowFolder();
    expect(await handlers.saveRunLog(project, 'static-site', '0123456789abcdef')).toEqual({ saved: true });
    expect(await readFile(target, 'utf8')).toContain('Run id: 0123456789abcdef');
  });
});

describe('a resumed tool run and a start that dies, checked in main', () => {
  const CURRENT = '0123456789abcdef';
  const failing = (...ids: readonly string[]) => JSON.stringify({ ready: false, checks: ids.map((id) => ({ id, ok: false, message: `${id} is not right`, fix: null })) });

  async function resume(preflight: string) {
    const h = harness({ record: true, mode: 'complete', env: { FAKE_WORKFLOW_RECORD_RUN_ID: CURRENT, FAKE_WORKFLOW_TOOL_PREFLIGHT: preflight } });
    await h.handlers.chooseWorkflowFolder();
    const answer = await h.handlers.workflowResume(project, 'logo-kit', CURRENT);
    return { ...h, answer };
  }

  it('refuses when the destination is not ready, leaving the snapshot as it was', async () => {
    const { answer, supervisor, argvs } = await resume(failing('input:logo-reference', 'provider-auth'));
    expect(answer).toEqual({ started: false, message: 'provider-auth is not right' });
    expect(supervisor.snapshot(project)).toBeNull();
    expect((await argvs()).some((argv) => argv[1] === 'run')).toBe(false);
  });

  it('does not ask again for the files the run already holds', async () => {
    const { answer, supervisor } = await resume(failing('input:logo-reference'));
    expect(answer).toMatchObject({ started: true });
    await vi.waitFor(() => expect(supervisor.snapshot(project)?.state).toBe('ended'));
  });

  it('refuses a standalone start on a failing check before spawning a run', async () => {
    const h = harness({ env: { FAKE_WORKFLOW_TOOL_PREFLIGHT: failing('provider-auth') } });
    expect(await h.handlers.toolStart(toolRequest({ destination: 'standalone' }))).toEqual({ started: false, message: 'provider-auth is not right' });
    expect((await h.argvs()).some((argv) => argv[1] === 'run')).toBe(false);
  });

  it('keeps the log of a standalone run that died before naming itself, with its exit code', async () => {
    const target = join(root, 'start.txt');
    const h = harness({ mode: 'refuse', saveTo: target });
    const answer = await h.handlers.toolStart(toolRequest({ destination: 'standalone' }), 1);
    const logId = !answer.started && answer.queued !== true ? answer.logId : undefined;
    expect(logId).toBeDefined();
    expect(await h.handlers.saveCheckLog(logId, 2)).toMatchObject({ saved: false });
    await vi.waitFor(async () => {
      expect(await h.handlers.saveCheckLog(logId, 1)).toEqual({ saved: true });
      expect(await readFile(target, 'utf8')).toContain('Exit code: 2');
    });
    expect(await readFile(target, 'utf8')).toContain('did not start');
  });

  it('opens one save dialog at a time', async () => {
    const h = harness({ mode: 'refuse' });
    const answer = await h.handlers.toolStart(toolRequest({ destination: 'standalone' }), 1);
    const logId = !answer.started && answer.queued !== true ? answer.logId : undefined;
    await Promise.all([h.handlers.saveCheckLog(logId, 1), h.handlers.saveCheckLog(logId, 1)]);
    expect(h.calls.saves).toHaveLength(1);
  });
});

describe('resume by workflow name', () => {
  const CURRENT = '0123456789abcdef';
  const OLDER = 'fedcba9876543210';

  async function resumed(name: string, runId?: unknown, env: Record<string, string> = {}) {
    const { handlers, argvs, supervisor, gated } = harness({ record: true, env: { FAKE_WORKFLOW_RECORD_RUN_ID: CURRENT, ...env } });
    await handlers.chooseWorkflowFolder();
    const answer = await handlers.workflowResume(project, name, runId);
    await handlers.workflowStop(project);
    await vi.waitFor(() => expect(supervisor.isRunning(project)).toBe(false), { timeout: 5000 });
    const calls = await argvs();
    return { answer, gated, status: calls.find((entry) => entry[1] === 'status'), run: calls.find((entry) => entry[1] === 'run') };
  }

  it.each(['static-site', 'logo-kit'])('resumes %s when the run asked for is the current one', async (name) => {
    const { answer, run } = await resumed(name, CURRENT);
    expect(answer).toMatchObject({ started: true });
    expect(run).toContain('--resume');
  });

  // Resume stays offered for it: a snapshot with no run id reads as a run that never started.
  it.each(['static-site', 'logo-kit'])('names the resumed run of %s on the snapshot before the CLI does', async (name) => {
    const { answer } = await resumed(name, CURRENT);
    expect(answer).toMatchObject({ started: true, snapshot: { run_id: CURRENT, workflow: name } });
  });

  it.each(['static-site', 'logo-kit'])('refuses an older run of %s that a newer one replaced, before starting anything', async (name) => {
    const { answer, gated, run } = await resumed(name, OLDER);
    expect(answer).toMatchObject({ started: false, message: expect.stringContaining('A newer run replaced this one') });
    expect(gated).not.toHaveBeenCalled();
    expect(run).toBeUndefined();
  });

  it.each(['static-site', 'logo-kit'])('refuses a run of %s that can no longer continue, before starting anything', async (name) => {
    const { answer, gated, run } = await resumed(name, CURRENT, { FAKE_WORKFLOW_RECORD_RESUMABLE: 'false' });
    expect(answer).toMatchObject({ started: false, message: expect.stringContaining('can no longer be resumed: it has finished') });
    expect(gated).not.toHaveBeenCalled();
    expect(run).toBeUndefined();
  });

  it.each([{ FAKE_WORKFLOW_RECORD_RESUMABLE: 'true' }, {}] as Record<string, string>[])('resumes a project run the record does not call finished (%j, none being an older CLI)', async (env) => {
    const { answer, run } = await resumed('static-site', CURRENT, env);
    expect(answer).toMatchObject({ started: true });
    expect(run).toContain('--resume');
  });

  it.each([undefined, CURRENT])('refuses a current record of another workflow (run id %s), before starting anything', async (runId) => {
    const { answer, gated, run } = await resumed('static-site', runId, { FAKE_WORKFLOW_RECORD_WORKFLOW: 'logo-kit' });
    expect(answer).toMatchObject({ started: false, message: expect.stringContaining('no earlier run') });
    expect(gated).not.toHaveBeenCalled();
    expect(run).toBeUndefined();
  });

  it.each(['', '--x', 5])('refuses %j as a run id before reading any record', async (runId) => {
    const { answer, status, run } = await resumed('static-site', runId);
    expect(answer).toMatchObject({ started: false, message: expect.stringContaining('not a run this app knows') });
    expect(status).toBeUndefined();
    expect(run).toBeUndefined();
  });

  it('resumes a project workflow from the project record, with its repository and visibility', async () => {
    const { answer, status, run } = await resumed('static-site');
    expect(answer).toMatchObject({ started: true });
    expect(status).not.toContain('--workflow');
    expect(run).toEqual(['workflow', 'run', 'static-site', '--path', project, '--provider', 'claude', '--repo', 'acme/site', '--visibility', 'private', '--resume']);
  });

  it('resumes a tool from its own record, with no repository', async () => {
    const { answer, status, run } = await resumed('logo-kit');
    expect(answer).toMatchObject({ started: true });
    expect(status).toContain('logo-kit');
    expect(run).toEqual(['workflow', 'run', 'logo-kit', '--path', project, '--provider', 'claude', '--resume']);
  });

  it('refuses a name no definition has, before reading any record', async () => {
    const { answer, status, run } = await resumed('unknown');
    expect(answer).toMatchObject({ started: false, message: expect.stringContaining('not one the CLI lists') });
    expect(status).toBeUndefined();
    expect(run).toBeUndefined();
  });
});

describe('artifactPathProblem', () => {
  it('judges a symlink by where it lands, and accepts only regular .md and .html files', async () => {
    await symlink(join(root, 'outside.md'), join(project, 'docs', 'link.md'));
    await writeFile(join(project, 'docs', 'upper.HTML'), '<p>');
    await mkdir(join(project, 'docs', 'dir.md'));
    expect(await artifactPathProblem(project, join(project, 'docs', 'link.md'))).toMatchObject({
      ok: false,
      message: expect.stringContaining('outside'),
    });
    expect(await artifactPathProblem(project, join(project, 'docs', 'upper.HTML'))).toEqual({
      ok: true,
      path: join(project, 'docs', 'upper.HTML'),
    });
    expect(await artifactPathProblem(project, join(project, 'docs', 'dir.md'))).toMatchObject({
      ok: false,
      message: expect.stringContaining('regular file'),
    });
    expect(await artifactPathProblem(project, join(project, 'docs', 'gone.md'))).toMatchObject({ ok: false });
    expect(await artifactPathProblem(project, project)).toMatchObject({
      ok: false,
    });
    expect(await artifactPathProblem(project, join(project, 'docs'), true)).toEqual({ ok: true, path: join(project, 'docs') });
    expect(await artifactPathProblem(project, project, true)).toMatchObject({
      ok: false,
    });
    expect(await artifactPathProblem(project, '..', true)).toMatchObject({
      ok: false,
      message: expect.stringContaining('outside'),
    });
    expect(await artifactPathProblem(project, '../outside.md')).toMatchObject({
      ok: false,
      message: expect.stringContaining('outside'),
    });
  });
});

describe('a path the account may not open', () => {
  it.each(['EPERM', 'EACCES'])('says access was denied, not that it is missing (%s)', async (code) => {
    const brief = join(project, 'docs', 'brief.md');
    const denied = { ok: false, message: expect.stringContaining('denied') };
    for (const codes of [refused.realpath, refused.stat]) {
      codes.set(brief, code);
      expect(await artifactPathProblem(project, brief)).toEqual(denied);
      expect(await artifactPathProblem(project, 'docs/brief.md')).toEqual(denied);
      expect(await artifactFileProblem(project, brief)).toEqual(denied);
      codes.clear();
    }
    refused.realpath.set(project, code);
    expect(await artifactPathProblem(project, brief)).toEqual(denied);
  });

  it('still says a missing document was not found', async () => {
    const gone = join(project, 'docs', 'gone.md');
    const notFound = { ok: false, message: expect.stringContaining('could not be found') };
    expect(await artifactPathProblem(project, gone)).toEqual(notFound);
    refused.realpath.set(gone, 'ENOENT');
    expect(await artifactPathProblem(project, gone)).toEqual(notFound);
  });

  it('says so for a listed output too, and reveals nothing', async () => {
    const item = { step: 'brief', key: 'brief', title: 'brief', path: 'docs/brief.md', type: 'file', kind: 'markdown', exists: true };
    const listing = JSON.stringify({ groups: [{ workflow: 'static-site', kind: 'project', title: 'Static site', run_id: 'r1', finished_at: 1, items: [item] }], count: 1 });
    const { handlers, calls } = harness({ env: { FAKE_WORKFLOW_FEATURES: 'outputs,history', FAKE_WORKFLOW_OUTPUTS: listing } });
    expect((await handlers.workflowOutputs(project)).ok).toBe(true);
    const denied = { ok: false, message: expect.stringContaining('denied') };
    for (const codes of [refused.realpath, refused.stat]) {
      codes.set(join(project, 'docs', 'brief.md'), 'EPERM');
      expect(await handlers.workflowOutputFile(project, 'docs/brief.md')).toEqual(denied);
      expect(await handlers.revealWorkflowOutput(project, 'docs/brief.md')).toEqual(denied);
      codes.clear();
    }
    expect(calls.revealed).toEqual([]);
  });

  it.skipIf(skip)('says nothing about a refusal behind a link that leads out', async () => {
    const link = join(project, 'docs', 'link.md');
    await symlink(join(root, 'outside.md'), link);
    refused.realpath.set(link, 'EACCES');
    expect(await artifactPathProblem(project, link)).toEqual({ ok: false, message: expect.stringContaining('could not be found') });
  });

  it('judges the very path that was refused when the project is opened through a link', async () => {
    await mkdir(join(root, 'links'));
    const linked = join(root, 'links', 'proj');
    await symlink(project, linked, 'junction');
    const target = '../site/docs/brief.md';
    refused.realpath.set(resolve(linked, target), 'EPERM');
    expect(await artifactPathProblem(linked, target)).toEqual({ ok: false, message: expect.stringContaining('could not be found') });
  });

  it('says nothing about a refusal behind a folder link that leads out, or under a parent it cannot read', async () => {
    const notFound = { ok: false, message: expect.stringContaining('could not be found') };
    await mkdir(join(root, 'elsewhere'));
    await symlink(join(root, 'elsewhere'), join(project, 'docs', 'out'), 'junction');
    const through = join(project, 'docs', 'out', 'x.md');
    refused.realpath.set(through, 'EACCES');
    expect(await artifactPathProblem(project, through)).toEqual(notFound);
    const brief = join(project, 'docs', 'brief.md');
    refused.realpath.set(brief, 'EACCES');
    refused.lstat.set(join(project, 'docs'), 'EACCES');
    expect(await artifactPathProblem(project, brief)).toEqual(notFound);
  });

  const denied = { ok: false, message: expect.stringContaining('denied') };

  it('says so for a chosen input file', async () => {
    const brief = join(root, 'chosen.md');
    await writeFile(brief, 'notes');
    const { handlers, calls } = harness({ picks: [[brief]] });
    const answer = await chosen(handlers.chooseWorkflowInputs('static-site', 'briefing'));
    for (const codes of [refused.realpath, refused.stat]) {
      codes.set(brief, 'EPERM');
      expect(await handlers.openWorkflowInput(answer.files[0]?.id, 'system')).toEqual(denied);
      codes.clear();
    }
    expect(calls.handedToSystem).toEqual([]);
  });

  it('says so when a registered output is opened', async () => {
    const item = { step: 'brief', key: 'logo', title: 'logo', path: 'docs/logo.png', type: 'file', kind: 'image', exists: true };
    const listing = JSON.stringify({ groups: [{ workflow: 'static-site', kind: 'project', title: 'Static site', run_id: 'r1', finished_at: 1, items: [item] }], count: 1 });
    const { handlers, calls } = harness({ env: { FAKE_WORKFLOW_FEATURES: 'outputs,history', FAKE_WORKFLOW_OUTPUTS: listing } });
    expect((await handlers.workflowOutputs(project)).ok).toBe(true);
    const file = await handlers.workflowOutputFile(project, 'docs/logo.png');
    if (!file.ok) throw new Error('not registered');
    refused.stat.set(join(project, 'docs', 'logo.png'), 'EPERM');
    expect(await handlers.openWorkflowOutput(file.id, 'preview')).toEqual(denied);
    expect(calls.previewed).toEqual([]);
  });

  it('says so for a tool run folder', async () => {
    const runFolder = join(root, 'tool-outputs', 'logo-kit', '20261205-100000-ab12');
    await mkdir(runFolder, { recursive: true });
    const { handlers, calls } = harness({ mode: 'complete', env: { FAKE_WORKFLOW_RUN_FOLDER: runFolder } });
    expect(await handlers.toolStart(toolRequest({ destination: 'standalone' }))).toMatchObject({ started: true });
    for (const codes of [refused.realpath, refused.stat]) {
      codes.set(runFolder, 'EACCES');
      expect(await handlers.revealToolFolder(runFolder)).toEqual(denied);
      codes.clear();
    }
    expect(calls.revealed).toEqual([]);
  });

  it('says so for an artifact preview, on the document and on its folder', async () => {
    const { handlers, calls } = harness();
    await handlers.chooseWorkflowFolder();
    refused.realpath.set(join(project, 'docs', 'page.html'), 'EPERM');
    expect(await handlers.openWorkflowArtifact(project, 'brief', 'page')).toEqual(denied);
    refused.realpath.clear();
    // The document check resolves the folder first; the refusal is for the resolve that follows it.
    refused.realpath.set(project, 'EPERM');
    refused.passes.set(project, 1);
    expect(await handlers.openWorkflowArtifact(project, 'brief', 'page')).toEqual({ ok: false, message: expect.stringContaining('Access to the project folder was denied') });
    expect(calls.opened).toEqual([]);
  });

  it('gives a path outside the project the same answer as a missing one', async () => {
    const outside = join(root, 'outside.md');
    refused.realpath.set(outside, 'EPERM');
    for (const target of [outside, '../outside.md']) {
      expect(await artifactPathProblem(project, target)).toEqual({ ok: false, message: expect.stringContaining('could not be found') });
    }
  });
});

describe.skipIf(skip)('the preview request filter', () => {
  it("allows the project's own files and a page's data: and blob: resources, and cancels everything else", async () => {
    await symlink(join(root, 'outside.md'), join(project, 'docs', 'escape.png'));
    const allowed = (url: string) => isPreviewRequestAllowed(url, project);
    const file = (path: string) => pathToFileURL(path).href;
    expect(await allowed(file(join(project, 'docs', 'page.html')))).toBe(true);
    expect(await allowed(file(join(project, 'docs', 'logo.png')))).toBe(true);
    expect(await allowed('data:image/png;base64,AAAA')).toBe(true);
    expect(await allowed('blob:file:///abc')).toBe(true);
    expect(await allowed('blob:null/abc')).toBe(true);

    expect(await allowed('https://example.com/a.png')).toBe(false);
    expect(await allowed('http://localhost:5173/')).toBe(false);
    expect(await allowed('blob:https://example.com/abc')).toBe(false);
    expect(await allowed(file(join(root, 'outside.md')))).toBe(false);
    expect(await allowed(`${file(join(project, 'docs'))}/../../outside.md`)).toBe(false);
    expect(await allowed(`${file(project)}/%2e%2e/outside.md`)).toBe(false);
    expect(await allowed(file(join(project, 'docs', 'escape.png')))).toBe(false);
    expect(await allowed(file(join(project, 'docs', 'missing.png')))).toBe(false);
    expect(await allowed(file(project))).toBe(false);
    expect(await allowed('file://server/share/x.png')).toBe(false);
    for (const url of [
      'ftp://example.com/x',
      'ws://example.com/',
      'wss://example.com/',
      'chrome://gpu',
      'javascript:alert(1)',
      'about:blank',
      'devtools://x',
      'not a url',
      '',
    ]) {
      expect(await allowed(url), url).toBe(false);
    }
  });
});

describe('the preview configuration', () => {
  function fakes() {
    const order: string[] = [];
    const preview = {
      setProxy: (config: unknown) => {
        order.push(`proxy:${JSON.stringify(config)}`);
        return new Promise<void>((resolve) => setTimeout(resolve, 20));
      },
      webRequest: { onBeforeRequest: () => order.push('filter') },
      setPermissionRequestHandler: () => order.push('permissions'),
      setPermissionCheckHandler: () => order.push('permission-check'),
      on: (event: string) => order.push(`session-on:${event}`),
    } as unknown as PreviewSession;
    const contents = {
      setWebRTCIPHandlingPolicy: (policy: string) => order.push(`webrtc:${policy}`),
      setWindowOpenHandler: () => order.push('window-open'),
      on: (event: string) => order.push(`contents-on:${event}`),
      loadURL: (url: string) => {
        order.push(`load:${url}`);
        return Promise.resolve();
      },
    } as unknown as PreviewContents;
    return { order, preview, contents };
  }

  it('sets the dead proxy and the WebRTC policy before anything loads, and loads only the file', async () => {
    const { order, preview, contents } = fakes();
    await preparePreview(preview, contents, join(project, 'docs', 'page.html'), project);
    const load = order.findIndex((entry) => entry.startsWith('load:'));
    expect(load).toBe(order.length - 1);
    expect(order[0]).toBe(`proxy:${JSON.stringify(PREVIEW_PROXY)}`);
    expect(order).toContain(`webrtc:${PREVIEW_WEBRTC_POLICY}`);
    expect(order.indexOf(`webrtc:${PREVIEW_WEBRTC_POLICY}`)).toBeLessThan(load);
    expect(order.indexOf('filter')).toBeLessThan(load);
    expect(order[load]).toBe(`load:${pathToFileURL(join(project, 'docs', 'page.html')).href}`);
    expect(PREVIEW_WEBRTC_POLICY).toBe('disable_non_proxied_udp');
    expect(PREVIEW_PROXY.proxyRules).toMatch(/127\.0\.0\.1/);
  });

  it('loads nothing when the proxy cannot be set', async () => {
    const { order, preview, contents } = fakes();
    (preview as unknown as { setProxy: () => Promise<void> }).setProxy = () => Promise.reject(new Error('no proxy'));
    await expect(preparePreview(preview, contents, join(project, 'docs', 'page.html'), project)).rejects.toThrow('no proxy');
    expect(order.some((entry) => entry.startsWith('load:'))).toBe(false);
  });
});

describe.skipIf(skip)('the tools of a workflow folder', () => {
  it('refuses a folder this flow never offered, and asks the CLI about one it did', async () => {
    const { handlers, argvs } = harness();
    expect(await handlers.workflowDetect(project)).toMatchObject({ ok: false, message: expect.stringContaining('never offered') });
    expect(await handlers.workflowDetect(5)).toMatchObject({ ok: false });
    expect(await argvs()).toEqual([]);
    await handlers.chooseWorkflowFolder();
    // The fake CLI has no `detect`: its failure reaches the caller as a failure, not as an empty success.
    expect(await handlers.workflowDetect(project)).toMatchObject({ ok: false });
    expect((await argvs()).find((entry) => entry[0] === 'detect')).toEqual(['detect', '--path', project]);
  });
});

describe.skipIf(skip)('a preflight asked before the form is complete', () => {
  it('leaves out the tool and the repository that are not chosen yet', async () => {
    const { handlers, argvs } = harness();
    await handlers.chooseWorkflowFolder();
    const answer = await handlers.workflowPreflight({ ...request(), provider: null, repository: '' });
    expect(answer.ok).toBe(true);
    const argv = (await argvs()).find((entry) => entry[1] === 'preflight');
    expect(argv).toEqual(['workflow', 'preflight', 'static-site', '--path', project, '--mode', 'link']);
  });

  it('is the only request that may: a start still needs both', async () => {
    const { handlers } = harness();
    await handlers.chooseWorkflowFolder();
    expect(await handlers.workflowStart({ ...request(), provider: null })).toMatchObject({ started: false });
    expect(await handlers.workflowStart({ ...request(), repository: '' })).toMatchObject({ started: false });
    expect(parseWorkflowRequest({ ...request(), provider: null })).toBeTypeOf('string');
    expect(parseWorkflowRequest({ ...request(), provider: null, repository: '' }, true)).toMatchObject({ provider: null, repository: '' });
    expect(parseWorkflowRequest({ ...request(), repository: 'not a repository' }, true)).toBeTypeOf('string');
  });
});

describe.skipIf(skip)('opening a chosen file', () => {
  async function chosenFiles() {
    await writeFile(join(root, 'brief.pdf'), 'pdf');
    await writeFile(join(root, 'notes.md'), 'notes');
    const h = harness({ picks: [[join(root, 'brief.pdf'), join(root, 'notes.md')]] });
    const answer = await chosen(h.handlers.chooseWorkflowInputs('static-site', 'briefing'));
    const id = (name: string) => answer.files.find((file) => file.name === name)?.id ?? '';
    return { ...h, pdf: id('brief.pdf'), markdown: id('notes.md') };
  }

  it('shows a PDF in the app and hands a Markdown file to the system, each by its real path', async () => {
    const { handlers, calls, pdf, markdown } = await chosenFiles();
    expect(await handlers.openWorkflowInput(pdf, 'preview')).toEqual({ ok: true });
    expect(calls.previewed).toEqual([{ file: await realpath(join(root, 'brief.pdf')), kind: 'pdf' }]);
    expect(await handlers.openWorkflowInput(markdown, 'system')).toEqual({ ok: true });
    expect(calls.handedToSystem).toEqual([await realpath(join(root, 'notes.md'))]);
    // What the app can show is never handed to another program, whoever asks.
    expect(await handlers.openWorkflowInput(pdf, 'system')).toMatchObject({ ok: false });
    expect(calls.handedToSystem).toHaveLength(1);
  });

  it('never previews a kind the app cannot show, and refuses an unknown id or mode', async () => {
    const { handlers, calls, pdf, markdown } = await chosenFiles();
    expect(await handlers.openWorkflowInput(markdown, 'preview')).toMatchObject({ ok: false });
    for (const [id, mode] of [['made-up', 'preview'], [pdf, 'execute'], [5, 'preview'], [pdf, undefined], [join(root, 'brief.pdf'), 'system']] as const) {
      expect(await handlers.openWorkflowInput(id, mode)).toMatchObject({ ok: false });
    }
    // Refused means nothing was opened, by either route.
    expect(calls.previewed).toEqual([]);
    expect(calls.handedToSystem).toEqual([]);
  });

  it('judges the file that would really be opened: a link named like a document to a script is refused', async () => {
    await writeFile(join(root, 'run.command'), '#!/bin/sh\n');
    await writeFile(join(root, 'real.md'), 'notes');
    await symlink(join(root, 'run.command'), join(root, 'brief.pdf'));
    await symlink(join(root, 'real.md'), join(root, 'notes.pdf'));
    const h = harness({ picks: [[join(root, 'brief.pdf'), join(root, 'notes.pdf')]] });
    const answer = await chosen(h.handlers.chooseWorkflowInputs('static-site', 'briefing'));
    const id = (name: string) => answer.files.find((file) => file.name === name)?.id ?? '';
    for (const mode of ['preview', 'system'] as const) {
      expect(await h.handlers.openWorkflowInput(id('brief.pdf'), mode)).toMatchObject({ ok: false });
    }
    // A link to an accepted document is shown as what it is, a Markdown file: never as the PDF it is named.
    expect(await h.handlers.openWorkflowInput(id('notes.pdf'), 'preview')).toMatchObject({ ok: false });
    expect(await h.handlers.openWorkflowInput(id('notes.pdf'), 'system')).toEqual({ ok: true });
    expect(h.calls.previewed).toEqual([]);
    expect(h.calls.handedToSystem).toEqual([await realpath(join(root, 'real.md'))]);
  });

  it('checks the file again when asked, and reports a failure of the system instead of success', async () => {
    const { handlers, calls, pdf } = await chosenFiles();
    await rm(join(root, 'brief.pdf'));
    expect(await handlers.openWorkflowInput(pdf, 'preview')).toMatchObject({ ok: false });
    expect(calls.previewed).toEqual([]);

    await writeFile(join(root, 'notes.md'), 'notes');
    const failing = harness({ picks: [[join(root, 'notes.md')]], systemAnswer: 'No application knows how to open it' });
    const answer = await chosen(failing.handlers.chooseWorkflowInputs('static-site', 'briefing'));
    expect(await failing.handlers.openWorkflowInput(answer.files[0]?.id, 'system')).toMatchObject({
      ok: false,
      message: expect.stringContaining('No application knows'),
    });
  });
});

describe.skipIf(skip)('input thumbnails', () => {
  async function chosenLogo(thumbnail: (path: string, size: number) => Promise<string | null>) {
    await writeFile(join(root, 'logo.png'), 'png');
    const h = harness({ picks: [[join(root, 'logo.png')]], thumbnail });
    const answer = await chosen(h.handlers.chooseWorkflowInputs('static-site', 'logo'));
    return { ...h, id: answer.files[0]?.id ?? '' };
  }

  it('gives a document no thumbnail: only an image has one', async () => {
    await writeFile(join(root, 'brief.pdf'), 'pdf');
    const thumbnail = vi.fn<(path: string, size: number) => Promise<string | null>>(() => Promise.resolve(PNG));
    const h = harness({ picks: [[join(root, 'brief.pdf')]], thumbnail });
    const answer = await chosen(h.handlers.chooseWorkflowInputs('static-site', 'briefing'));
    expect(await h.handlers.workflowInputPreview(answer.files[0]?.id)).toEqual({ ok: false });
    expect(thumbnail).not.toHaveBeenCalled();
  });

  it('refuses an id main never handed out, without calling the thumbnailer', async () => {
    const thumbnail = vi.fn<(path: string, size: number) => Promise<string | null>>(() => Promise.resolve(PNG));
    const { handlers } = harness({ thumbnail });
    for (const id of ['made-up', '', 5, null, undefined, join(root, 'logo.png')]) {
      expect(await handlers.workflowInputPreview(id)).toEqual({ ok: false });
    }
    expect(thumbnail).not.toHaveBeenCalled();
  });

  it('returns the data URL for a known id, asked at the fixed size, and nothing else', async () => {
    const thumbnail = vi.fn<(path: string, size: number) => Promise<string | null>>(() => Promise.resolve(PNG));
    const { handlers, id } = await chosenLogo(thumbnail);
    const answer = await handlers.workflowInputPreview(id);
    expect(answer).toEqual({ ok: true, dataUrl: PNG });
    expect(thumbnail).toHaveBeenCalledWith(join(root, 'logo.png'), WORKFLOW_THUMBNAIL_SIZE);
    expect(JSON.stringify(answer)).not.toContain(root);
  });

  it('is { ok: false } when the thumbnailer throws, returns null, or returns something that is not a PNG data URL', async () => {
    for (const result of [
      'https://example.com/x.png',
      'data:image/svg+xml;base64,AAAA',
      'data:image/png;base64,',
      'data:image/png;base64,AA AA',
      '<svg/>',
      null,
    ]) {
      const { handlers, id } = await chosenLogo(() => Promise.resolve(result));
      expect(await handlers.workflowInputPreview(id), String(result)).toEqual({
        ok: false,
      });
    }
    const { handlers, id } = await chosenLogo(() => Promise.reject(new Error('boom')));
    expect(await handlers.workflowInputPreview(id)).toEqual({ ok: false });
  });

  it('is { ok: false } above the size cap', async () => {
    const { handlers, id } = await chosenLogo(() => Promise.resolve(`data:image/png;base64,${'A'.repeat(WORKFLOW_PREVIEW_MAX_CHARS)}`));
    expect(await handlers.workflowInputPreview(id)).toEqual({ ok: false });
  });

  it('is { ok: false } once the file is gone or no longer has an accepted extension', async () => {
    const thumbnail = vi.fn<(path: string, size: number) => Promise<string | null>>(() => Promise.resolve(PNG));
    const gone = await chosenLogo(thumbnail);
    await unlink(join(root, 'logo.png'));
    expect(await gone.handlers.workflowInputPreview(gone.id)).toEqual({
      ok: false,
    });
    expect(thumbnail).not.toHaveBeenCalled();
    // A path that now holds a directory is no longer a regular file.
    await mkdir(join(root, 'logo.png'));
    expect(await gone.handlers.workflowInputPreview(gone.id)).toEqual({
      ok: false,
    });
  });
});

const toolRequest = (overrides: Partial<ToolRequest> = {}): ToolRequest => ({
  workflow: 'logo-kit',
  destination: 'project',
  path: project,
  provider: 'claude',
  inputs: {},
  options: {},
  ...overrides,
});

describe('the tool request shape (ADR-0092)', () => {
  it('carries no repository, visibility or mode, whatever the renderer sent', () => {
    expect(parseToolRequest({ ...toolRequest(), repository: 'acme/x', visibility: 'public', mode: 'link', inputs: { 'logo-reference': ['a', 'a'] } })).toEqual(
      toolRequest({ inputs: { 'logo-reference': ['a'] } }),
    );
  });

  it('leaves the provider out only on a preflight, and refuses the rest like a workflow request', () => {
    expect(parseToolRequest({ ...toolRequest(), provider: null }, true)).toEqual({ ...toolRequest(), provider: null });
    for (const bad of [null, 'x', { ...toolRequest(), workflow: '--x' }, { ...toolRequest(), path: 5 }, { ...toolRequest(), destination: 'elsewhere' }, { ...toolRequest(), destination: undefined }, { ...toolRequest(), provider: null }, { ...toolRequest(), inputs: [] }, { ...toolRequest(), options: { a: '--x' } }]) {
      expect(typeof parseToolRequest(bad), JSON.stringify(bad)).toBe('string');
    }
  });
});

describe('the standalone tool request', () => {
  it('reads no path for standalone, whatever the renderer sent', () => {
    const standalone = { ...toolRequest({ destination: 'standalone' }), path: '/etc' };
    const parsed = parseToolRequest(standalone);
    expect(parsed).toEqual({ workflow: 'logo-kit', destination: 'standalone', provider: 'claude', inputs: {}, options: {} });
    expect(parsed).not.toHaveProperty('path');
    expect(parseToolRequest({ ...standalone, path: undefined })).toMatchObject({ destination: 'standalone' });
  });
});

describe.skipIf(skip)('standalone tools (ADR-0092)', () => {
  it('lists the tools only for kind tool, and a plain list stays the project list', async () => {
    const { handlers, argvs } = harness();
    expect(await handlers.workflowList('tool')).toMatchObject({ ok: true, data: { workflows: [{ name: 'logo-kit', kind: 'tool' }] } });
    expect(await handlers.workflowList()).toMatchObject({ ok: true, data: { workflows: [{ name: 'static-site', kind: 'project' }] } });
    expect(await handlers.workflowList('project')).toMatchObject({ ok: true });
    expect(await handlers.workflowList('nope')).toMatchObject({ ok: false, kind: 'refused' });
    expect((await argvs()).map((argv) => argv.join(' '))).toEqual(['workflow list --kind tool', 'workflow list', 'workflow list']);
  });

  it('refuses a name that is not in the tool list, fetching the list once, and spawns no run', async () => {
    const { handlers, argvs, gated } = harness();
    await handlers.chooseWorkflowFolder();
    expect(await handlers.toolStart(toolRequest({ workflow: 'static-site' }))).toMatchObject({ started: false });
    expect(await handlers.toolPreflight(toolRequest({ workflow: 'static-site' }))).toMatchObject({ ok: false, kind: 'refused' });
    expect(await handlers.toolStart(toolRequest({ workflow: 'unknown-tool' }))).toMatchObject({ started: false });
    const all = await argvs();
    expect(all.filter((argv) => argv[1] === 'list')).toEqual([['workflow', 'list', '--kind', 'tool']]);
    expect(all.some((argv) => argv[1] === 'run' || argv[1] === 'preflight')).toBe(false);
    expect(gated).not.toHaveBeenCalled();
  });

  it('refuses a folder the picker never handed out', async () => {
    const { handlers, argvs } = harness();
    expect(await handlers.toolStart(toolRequest())).toMatchObject({ started: false, message: expect.stringContaining('never offered') });
    expect(await handlers.toolPreflight(toolRequest())).toMatchObject({ ok: false, message: expect.stringContaining('never offered') });
    expect(await argvs()).toEqual([]);
  });

  it('builds preflight and run argv without repo, visibility or mode, with the chosen file as an input', async () => {
    await writeFile(join(root, 'mark.png'), 'png');
    const { handlers, argvs, supervisor } = harness({ mode: 'complete', picks: [[join(root, 'mark.png')]] });
    await handlers.chooseWorkflowFolder();
    const picked = await chosen(handlers.chooseWorkflowInputs('logo-kit', 'logo-reference'));
    const input = toolRequest({ inputs: { 'logo-reference': picked.files.map((file) => file.id) }, options: { profile: 'max' } });
    expect(await handlers.toolPreflight(input)).toMatchObject({ ok: true });
    expect(await handlers.toolStart(input)).toMatchObject({ started: true });
    await vi.waitFor(async () => expect((await argvs()).some((argv) => argv[1] === 'run')).toBe(true));
    const all = await argvs();
    const preflight = all.find((argv) => argv[1] === 'preflight')!;
    const runArgv = all.find((argv) => argv[1] === 'run')!;
    const expected = ['logo-kit', '--path', project, '--provider', 'claude', '--input', `logo-reference=${join(root, 'mark.png')}`, '--option', 'profile=max'];
    expect(preflight).toEqual(['workflow', 'preflight', ...expected]);
    expect(runArgv).toEqual(['workflow', 'run', ...expected]);
    for (const argv of [preflight, runArgv]) for (const flag of ['--repo', '--visibility', '--mode']) expect(argv).not.toContain(flag);
    await vi.waitFor(() => expect(supervisor.snapshot(project)?.state).toBe('ended'));
  });

  it('puts the written paths of a tool run on the snapshot, and none on a project run', async () => {
    const { handlers, supervisor } = harness({ mode: 'complete' });
    await handlers.chooseWorkflowFolder();
    expect(await handlers.toolStart(toolRequest())).toMatchObject({ started: true });
    await vi.waitFor(() => expect(supervisor.snapshot(project)?.state).toBe('ended'));
    expect(await handlers.workflowSnapshot(project)).toMatchObject({
      workflow: 'logo-kit',
      end: { reason: 'completed', written: ['docs/brand/logo.svg', 'docs/brand/palette.md'] },
    });
    expect(await handlers.workflowStart(request())).toMatchObject({ started: true });
    await vi.waitFor(() => expect(supervisor.snapshot(project)?.workflow).toBe('static-site'));
    await vi.waitFor(() => expect(supervisor.snapshot(project)?.state).toBe('ended'));
    expect((await handlers.workflowSnapshot(project))?.end).not.toHaveProperty('written');
  });

  it('chooses and previews a tool input through the tool list', async () => {
    await writeFile(join(root, 'mark.png'), 'png');
    const { handlers } = harness({ picks: [[join(root, 'mark.png')]] });
    const picked = await chosen(handlers.chooseWorkflowInputs('logo-kit', 'logo-reference'));
    expect(picked.files).toHaveLength(1);
    expect(await handlers.workflowInputPreview(picked.files[0]!.id)).toMatchObject({ ok: true });
    expect(await handlers.chooseWorkflowInputs('logo-kit', 'briefing')).toMatchObject({ chosen: false });
  });

  it('forwards --workflow to status, artifact and export, and validates it before argv', async () => {
    const { handlers, argvs } = harness({ saveTo: join(root, 'out.png') });
    await handlers.chooseWorkflowFolder();
    expect(await handlers.workflowStatus(project, 'logo-kit')).toMatchObject({ ok: true });
    expect(await handlers.workflowArtifact(project, 'brief', 'logo-kit')).toMatchObject({ ok: true });
    expect(await handlers.saveWorkflowArtifactFile(project, 'brief', 'kit', 'logo.png', 'logo-kit')).toMatchObject({ saved: true });
    const all = await argvs();
    expect(all.find((argv) => argv[1] === 'status')).toEqual(['workflow', 'status', '--path', project, '--workflow', 'logo-kit']);
    expect(all.filter((argv) => argv[1] === 'artifact').every((argv) => argv.slice(-2).join(' ') === '--workflow logo-kit')).toBe(true);
    expect(all.find((argv) => argv[1] === 'export')!.slice(-2)).toEqual(['--workflow', 'logo-kit']);
    // Absent, the call is unchanged.
    await handlers.workflowStatus(project);
    expect((await argvs()).at(-1)).toEqual(['workflow', 'status', '--path', project]);
    const before = (await argvs()).length;
    for (const bad of ['--x', 'Logo Kit', 'a/b', 5, '']) {
      expect(await handlers.workflowStatus(project, bad)).toMatchObject({ ok: false, kind: 'refused' });
      expect(await handlers.workflowArtifact(project, 'brief', bad)).toMatchObject({ ok: false, kind: 'refused' });
      expect(await handlers.revealWorkflowArtifact(project, 'brief', 'brief', bad)).toMatchObject({ ok: false });
      expect(await handlers.copyWorkflowArtifact(project, 'brief', 'brief', bad)).toMatchObject({ ok: false });
      expect(await handlers.workflowArtifactPreview(project, 'brief', 'kit', 'logo.png', bad)).toMatchObject({ ok: false });
      expect(await handlers.saveWorkflowArtifactFile(project, 'brief', 'kit', 'logo.png', bad)).toMatchObject({ saved: false });
    }
    expect((await argvs()).length).toBe(before);
  });
});

describe.skipIf(skip)('a project offered to tools only (ADR-0092)', () => {
  it('opens the tool channels for the project and leaves every project-workflow channel closed', async () => {
    const { handlers, argvs } = harness({ mode: 'complete' });
    expect(await handlers.offerWorkflowProject('bound-1')).toMatchObject({ ok: true, data: { path: project } });
    expect(await handlers.workflowStart(request())).toMatchObject({ started: false, message: expect.stringContaining('never offered') });
    expect(await handlers.workflowPreflight(request())).toMatchObject({ ok: false, kind: 'refused' });
    expect(await handlers.workflowResume(project)).toMatchObject({ started: false });
    expect(await handlers.workflowStatus(project)).toMatchObject({ ok: false, kind: 'refused' });
    expect(await handlers.workflowArtifact(project, 'brief')).toMatchObject({ ok: false, kind: 'refused' });
    expect(await handlers.saveWorkflowArtifactZip(project, 'brief', 'kit')).toMatchObject({ saved: false });
    expect((await argvs()).some((argv) => ['run', 'status', 'artifact', 'export'].includes(argv[1] ?? ''))).toBe(false);
    expect(await handlers.toolPreflight(toolRequest())).toMatchObject({ ok: true });
    expect(await handlers.toolStart(toolRequest())).toMatchObject({ started: true });
    // Once a tool ran there, the calls on that run accept the folder.
    expect(await handlers.workflowStatus(project, 'logo-kit')).toMatchObject({ ok: true });
  });
});

describe.skipIf(skip)('standalone tool runs (ADR-0092)', () => {
  let runFolder: string;
  beforeEach(async () => {
    runFolder = join(root, 'tool-outputs', 'logo-kit', '20261205-100000-ab12');
    await mkdir(runFolder, { recursive: true });
  });
  const standalone = (overrides: Partial<ToolRequest> = {}): ToolRequest => toolRequest({ destination: 'standalone', ...overrides });
  const start = async (mode = 'complete', extra: Record<string, string> = {}) => {
    const h = harness({ mode, env: { FAKE_WORKFLOW_RUN_FOLDER: runFolder, ...extra }, saveTo: join(root, 'results.zip') });
    const answer = await h.handlers.toolStart(standalone());
    return { ...h, answer };
  };

  it('preflights and starts with --standalone and no path, and answers with the folder the run line named', async () => {
    const { handlers, argvs, supervisor } = harness({ mode: 'complete', env: { FAKE_WORKFLOW_RUN_FOLDER: runFolder } });
    expect(await handlers.toolPreflight(standalone({ path: '/never/read' }))).toMatchObject({ ok: true });
    const answer = await handlers.toolStart(standalone({ path: '/never/read' }));
    expect(answer).toMatchObject({ started: true, snapshot: { projectPath: runFolder, workflow: 'logo-kit', destination: 'standalone' } });
    const all = await argvs();
    expect(all.find((argv) => argv[1] === 'preflight')).toEqual(['workflow', 'preflight', 'logo-kit', '--standalone', '--provider', 'claude']);
    expect(all.find((argv) => argv[1] === 'run')).toEqual(['workflow', 'run', 'logo-kit', '--standalone', '--provider', 'claude']);
    expect(JSON.stringify(all)).not.toContain('/never/read');
    await vi.waitFor(() => expect(supervisor.snapshot(runFolder)?.state).toBe('ended'));
    expect(await handlers.workflowSnapshot(runFolder)).toMatchObject({ end: { reason: 'completed', written: ['docs/brand/logo.svg', 'docs/brand/palette.md'] } });
  });

  // [spec:app-tools#S22]
  it('S22 removes the answers file at the CLI first line and again at exit, and leaves none when the run does not start', async () => {
    // Arrange
    const answersDir = join(root, 'clarify-answers');
    const answersLog = join(root, 'answers.log');
    const answers = { round: 1, items: [{ id: 'logo-kit.q1', step: 'logo-kit', question: 'Which blue?', recommended: 'Navy', answer: 'Navy' }] };
    const env = { FAKE_WORKFLOW_RUN_FOLDER: runFolder, FAKE_WORKFLOW_FEATURES: 'clarify', FAKE_WORKFLOW_ANSWERS_LOG: answersLog };
    const handedFile = async (): Promise<string> => {
      const run = (await readFile(logFile, 'utf8')).trim().split('\n').map((line) => JSON.parse(line) as string[]).filter((argv) => argv[1] === 'run').at(-1) ?? [];
      return run[run.indexOf('--answers-file') + 1] ?? '';
    };
    const seenByCli = async () => (await readFile(answersLog, 'utf8')).trim().split('\n').map((line) => JSON.parse(line) as { existed: boolean; round: number });

    // Act
    const running = harness({ mode: 'die', answersDir, env });
    const started = await running.handlers.toolStart(standalone({ answers }));

    // Assert
    expect(started).toMatchObject({ started: true });
    const file = await handedFile();
    expect(file.startsWith(answersDir)).toBe(true);
    expect(await seenByCli()).toEqual([{ existed: true, round: 1 }]);
    await vi.waitFor(() => expect(existsSync(file)).toBe(false));
    expect(running.supervisor.isRunning(runFolder)).toBe(true);

    // Act: put a file back under the same name, so only the child's exit, which prints no more lines, can clear it
    await writeFile(file, '{}');
    running.supervisor.stopAll();
    await vi.waitFor(() => expect(running.supervisor.snapshot(runFolder)?.state).toBe('ended'));

    // Assert
    await vi.waitFor(() => expect(existsSync(file)).toBe(false));

    // Act: a run the CLI refuses before its first line
    const refused = harness({ mode: 'refuse', answersDir, env });
    const refusal = await refused.handlers.toolStart(standalone({ answers }));

    // Assert
    expect(refusal).toMatchObject({ started: false });
    const refusedFile = await handedFile();
    expect(refusedFile).not.toBe(file);
    expect(await seenByCli()).toEqual([{ existed: true, round: 1 }, { existed: true, round: 1 }]);
    expect(existsSync(refusedFile)).toBe(false);
    expect(await readdir(answersDir)).toEqual([]);
  });

  it('is a refusal with the CLI message when the CLI exits before its run line, and records no folder', async () => {
    const { handlers, answer } = await start('refuse');
    expect(answer).toMatchObject({ started: false, message: expect.stringContaining('no AI tool was chosen') });
    expect(await handlers.workflowSnapshot(runFolder)).toBeNull();
    expect(await handlers.revealToolFolder(runFolder)).toMatchObject({ ok: false });
  });

  it('gives two standalone runs two folders that proceed in parallel', async () => {
    const second = join(root, 'tool-outputs', 'logo-kit', '20261205-100001-cd34');
    await mkdir(second, { recursive: true });
    const first = harness({ mode: 'wait', env: { FAKE_WORKFLOW_RUN_FOLDER: runFolder } });
    expect(await first.handlers.toolStart(standalone())).toMatchObject({ started: true });
    const other = await first.handlers.toolStart(standalone());
    // The same fake names the same folder, which the supervisor holds once: the second is refused, not merged.
    expect(other).toMatchObject({ started: false });
    expect(first.supervisor.isRunning(runFolder)).toBe(true);
    first.supervisor.stopAll();
    await vi.waitFor(() => expect(first.supervisor.snapshot(runFolder)?.state).toBe('ended'));
    expect(second).not.toBe(runFolder);
  });

  it('refuses every call on a path it did not record, without spawning anything', async () => {
    const { handlers, argvs, calls } = await start();
    const before = (await argvs()).length;
    const unrecorded = join(root, 'tool-outputs', 'logo-kit', 'other');
    for (const path of [unrecorded, project, '', 5, runFolder + '/..']) {
      expect(await handlers.saveToolResults(path, 'logo-kit')).toMatchObject({ saved: false, cancelled: false });
      expect(await handlers.revealToolFolder(path)).toMatchObject({ ok: false });
      expect(await handlers.workflowArtifact(path, 'logo-kit')).toMatchObject({ ok: false, kind: 'refused' });
      expect(await handlers.workflowStatus(path, 'logo-kit')).toMatchObject({ ok: false, kind: 'refused' });
      expect(await handlers.revealWorkflowArtifact(path, 'logo-kit', 'kit', 'logo-kit')).toMatchObject({ ok: false });
      expect(await handlers.workflowResume(path)).toMatchObject({ started: false });
    }
    expect((await argvs()).length).toBe(before);
    expect(calls.saves).toEqual([]);
    expect(calls.revealed).toEqual([]);
  });

  it('accepts the recorded run folder for artifact reads, with --workflow', async () => {
    const { handlers, argvs } = await start();
    expect(await handlers.workflowArtifact(runFolder, 'logo-kit', 'logo-kit')).toMatchObject({ ok: true });
    expect((await argvs()).filter((argv) => argv[1] === 'artifact').at(-1)).toEqual(['workflow', 'artifact', 'logo-kit', '--path', runFolder, '--workflow', 'logo-kit']);
  });

  it('[spec:app-tools#S16] saves as a zip: the dialog starts from the Downloads name, and the CLI is handed the chosen file', async () => {
    const { handlers, argvs, calls } = await start();
    expect(await handlers.saveToolResults(runFolder, 'logo-kit')).toEqual({ saved: true });
    expect(calls.saves).toHaveLength(1);
    expect(calls.saves[0]).toMatchObject({ defaultName: 'logo-kit-20261205-100000-ab12.zip' });
    const exported = (await argvs()).find((argv) => argv[1] === 'export')!;
    expect(exported).toEqual(['workflow', 'export', '--written', '--to', join(root, 'results.zip'), '--overwrite', '--path', runFolder, '--workflow', 'logo-kit']);
  });

  it('reports a cancelled dialog as cancelled, runs no export, and refuses a wrong tool name', async () => {
    const h = harness({ mode: 'complete', env: { FAKE_WORKFLOW_RUN_FOLDER: runFolder } });
    expect(await h.handlers.toolStart(standalone())).toMatchObject({ started: true });
    expect(await h.handlers.saveToolResults(runFolder, 'logo-kit')).toEqual({ saved: false, cancelled: true });
    expect(await h.handlers.saveToolResults(runFolder, 'seo-guide')).toMatchObject({ saved: false, cancelled: false });
    expect((await h.argvs()).some((argv) => argv[1] === 'export')).toBe(false);
  });

  it('says so when the CLI refuses the export', async () => {
    const { handlers } = await start('complete', { FAKE_WORKFLOW_EXPORT_FAIL: 'a folder of that name exists' });
    expect(await handlers.saveToolResults(runFolder, 'logo-kit')).toMatchObject({ saved: false, cancelled: false, message: expect.stringContaining('exists') });
  });

  it('reveals the recorded run folder by its real path', async () => {
    const { handlers, calls } = await start();
    expect(await handlers.revealToolFolder(runFolder)).toEqual({ ok: true });
    expect(calls.revealed).toEqual([await realpath(runFolder)]);
  });

  it('[spec:app-tools#S20] never resumes a tool run from the app: a run folder is refused and no --resume is spawned', async () => {
    const { handlers, argvs, supervisor } = await start('complete', { FAKE_WORKFLOW_RECORD: '1' });
    await vi.waitFor(() => expect(supervisor.snapshot(runFolder)?.state).toBe('ended'));
    expect(await handlers.workflowResume(runFolder)).toMatchObject({ started: false });
    const all = await argvs();
    expect(all.filter((argv) => argv[1] === 'run')).toHaveLength(1);
    expect(all.some((argv) => argv.includes('--resume'))).toBe(false);
  });

  it('stops a run line that names another destination, and records and forwards nothing', async () => {
    const { handlers, supervisor } = await start('complete', { FAKE_WORKFLOW_RUN_DESTINATION: 'project' });
    const answer = await handlers.toolStart(standalone());
    expect(answer).toMatchObject({ started: false, message: expect.stringContaining('did not start as asked') });
    expect(supervisor.snapshot(runFolder)).toBeNull();
    expect(supervisor.anyRunning()).toBe(false);
    expect(await handlers.revealToolFolder(runFolder)).toMatchObject({ ok: false });
  });

  it('stops a run line whose folder is not under tool-outputs/<tool>/', async () => {
    for (const folder of [join(root, 'elsewhere', 'run'), join(root, 'tool-outputs', 'seo-guide', 'run'), join(root, 'tool-outputs', 'logo-kit')]) {
      const h = harness({ mode: 'complete', env: { FAKE_WORKFLOW_RUN_FOLDER: folder } });
      expect(await h.handlers.toolStart(standalone()), folder).toMatchObject({ started: false, message: expect.stringContaining('did not start as asked') });
      expect(h.supervisor.snapshot(folder)).toBeNull();
    }
  });

  it('refuses a second run whose line names a folder that is still running, and keeps the first', async () => {
    const h = harness({ mode: 'wait', env: { FAKE_WORKFLOW_RUN_FOLDER: runFolder } });
    expect(await h.handlers.toolStart(standalone())).toMatchObject({ started: true });
    expect(await h.handlers.toolStart(standalone())).toMatchObject({ started: false, message: expect.stringContaining('already has a run') });
    expect(h.supervisor.isRunning(runFolder)).toBe(true);
    h.supervisor.stopAll();
    await vi.waitFor(() => expect(h.supervisor.snapshot(runFolder)?.state).toBe('ended'));
  });

  it('forgets only ended run folders past the limit, never a running one', async () => {
    const folderOf = (name: string): string => join(root, 'tool-outputs', 'logo-kit', name);
    for (const name of ['a', 'b', 'c']) await mkdir(folderOf(name), { recursive: true });
    const h = harness({ mode: 'wait', runFolderLimit: 2, env: { FAKE_WORKFLOW_RUN_FOLDER: folderOf('a') } });
    expect(await h.handlers.toolStart(standalone())).toMatchObject({ started: true });
    const env = h.ctx.env as Record<string, string>;
    env.FAKE_WORKFLOW_MODE = 'complete';
    env.FAKE_WORKFLOW_RUN_FOLDER = folderOf('b');
    expect(await h.handlers.toolStart(standalone())).toMatchObject({ started: true });
    await vi.waitFor(() => expect(h.supervisor.snapshot(folderOf('b'))?.state).toBe('ended'));
    env.FAKE_WORKFLOW_RUN_FOLDER = folderOf('c');
    expect(await h.handlers.toolStart(standalone())).toMatchObject({ started: true });
    // `a` still runs and `c` is the newest: the ended `b` is the one forgotten.
    expect(await h.handlers.revealToolFolder(folderOf('a'))).toEqual({ ok: true });
    expect(await h.handlers.revealToolFolder(folderOf('c'))).toEqual({ ok: true });
    expect(await h.handlers.revealToolFolder(folderOf('b'))).toMatchObject({ ok: false });
    h.supervisor.stopAll();
  });

  it('marks a project tool run as destination project', async () => {
    const { handlers, supervisor } = harness({ mode: 'complete' });
    await handlers.chooseWorkflowFolder();
    expect(await handlers.toolStart(toolRequest())).toMatchObject({ started: true });
    await vi.waitFor(() => expect(supervisor.snapshot(project)?.destination).toBe('project'));
  });
});

describe.skipIf(skip)('the files a project lists as its outputs (ADR-0094 § 5)', () => {
  const item = (path: string) => ({ step: 'brief', key: path, title: path, path, type: 'file', kind: 'markdown', exists: true });
  const listing = (...paths: string[]) => JSON.stringify({ groups: [{ workflow: 'static-site', kind: 'project', title: 'Static site', run_id: 'r1', finished_at: 1, items: paths.map(item) }], count: paths.length });
  const outputs = (...paths: string[]) => harness({ env: { FAKE_WORKFLOW_FEATURES: 'outputs,history', FAKE_WORKFLOW_OUTPUTS: listing(...paths) } });

  it('accepts nothing before the project was listed, even a path that exists', async () => {
    const { handlers, calls } = outputs('docs/brief.md');
    expect(await handlers.workflowOutputFile(project, 'docs/brief.md')).toMatchObject({ ok: false });
    expect(await handlers.revealWorkflowOutput(project, 'docs/brief.md')).toMatchObject({ ok: false });
    expect(calls.revealed).toEqual([]);
  });

  it('serves a path workflowOutputs returned: registered for opening by id, shown in the preview window, revealed in the folder', async () => {
    const { handlers, calls } = outputs('docs/logo.png', 'docs/page.html');
    expect((await handlers.workflowOutputs(project)).ok).toBe(true);
    const file = await handlers.workflowOutputFile(project, 'docs/logo.png');
    expect(file).toMatchObject({ ok: true, name: 'logo.png' });
    if (!file.ok) throw new Error('not registered');
    expect(await handlers.openWorkflowOutput(file.id, 'preview')).toEqual({ ok: true });
    expect(calls.previewed.map((entry) => entry.file)).toEqual([join(project, 'docs', 'logo.png')]);
    expect(await handlers.revealWorkflowOutput(project, 'docs/page.html')).toEqual({ ok: true });
    expect(calls.revealed).toEqual([join(project, 'docs', 'page.html')]);
  });

  it('refuses a path that workflowOutputs did not return, however it is spelled, and never reveals or opens it', async () => {
    const { handlers, calls } = outputs('docs/brief.md');
    await handlers.workflowOutputs(project);
    for (const path of ['docs/run.sh', '../outside.md', join(root, 'outside.md'), 'docs/../docs/logo.png', 'docs/brief.md/../logo.png', '', 'docs/brief.md\0']) {
      expect(await handlers.workflowOutputFile(project, path), path).toMatchObject({ ok: false });
      expect(await handlers.revealWorkflowOutput(project, path), path).toMatchObject({ ok: false });
      expect(await handlers.workflowOutputPreview(project, path), path).toEqual({ ok: false });
    }
    expect(calls.revealed).toEqual([]);
  });

  it('refuses a listed path that resolves outside the project through a symlink, for every call', async () => {
    const { handlers, calls } = outputs('docs/brief.md', 'docs/kit/escape.png');
    await handlers.workflowOutputs(project);
    expect(await handlers.workflowOutputFile(project, 'docs/kit/escape.png')).toMatchObject({ ok: false });
    expect(await handlers.revealWorkflowOutput(project, 'docs/kit/escape.png')).toMatchObject({ ok: false });
    expect(await handlers.workflowOutputPreview(project, 'docs/kit/escape.png')).toEqual({ ok: false });
    expect(calls.revealed).toEqual([]);
  });

  it('judges a file again when it is opened: a symlink swapped in after the id was handed out is refused', async () => {
    const { handlers, calls } = outputs('docs/logo.png');
    await handlers.workflowOutputs(project);
    const file = await handlers.workflowOutputFile(project, 'docs/logo.png');
    if (!file.ok) throw new Error('not registered');
    await unlink(join(project, 'docs', 'logo.png'));
    await symlink(join(root, 'outside.md'), join(project, 'docs', 'logo.png'));
    expect(await handlers.openWorkflowOutput(file.id, 'preview')).toMatchObject({ ok: false });
    expect(calls.previewed).toEqual([]);
  });

  it('forgets a path the next listing no longer returns, and refuses a project it never listed', async () => {
    const first = outputs('docs/brief.md');
    await first.handlers.workflowOutputs(project);
    expect(await first.handlers.workflowOutputFile(join(root, 'other'), 'docs/brief.md')).toMatchObject({ ok: false });
    expect(await first.handlers.workflowOutputs(join(root, 'other'))).toMatchObject({ ok: false });
    expect(await first.handlers.workflowOutputs('relative/path')).toMatchObject({ ok: false });
  });

  it('refuses an unknown id or mode when opening', async () => {
    const { handlers } = outputs('docs/brief.md');
    await handlers.workflowOutputs(project);
    expect(await handlers.openWorkflowOutput('nope', 'preview')).toMatchObject({ ok: false });
    const file = await handlers.workflowOutputFile(project, 'docs/brief.md');
    if (!file.ok) throw new Error('not registered');
    expect(await handlers.openWorkflowOutput(file.id, 'exec')).toMatchObject({ ok: false });
  });
});

describe.skipIf(skip)('the intake files of a run offered again (ADR-0094 § 6)', () => {
  const runId = 'a'.repeat(16);
  const inputsDir = 'docs/product/client-inputs';
  const historyOf = () =>
    JSON.stringify({
      runs: [
        {
          run_id: runId, workflow: 'logo-kit', kind: 'tool', destination: 'project', path: project, project_id: 'bound-1', provider: 'claude', label: 'Logo',
          origin: 'app', started_at: 1, finished_at: 2, status: 'completed', failed_step: null, waiting_on: null, stop_cause: null, written_count: 0,
          resumable: false, folder_exists: true, workspace: false,
        },
      ],
      next_cursor: null,
      total: 1,
      facets: { projects: [{ project_id: 'bound-1', path: project }], standalone: false },
    });
  const recordOf = (inputs: string[], dir: string | null = inputsDir) =>
    JSON.stringify({
      workflow: 'logo-kit', run_id: runId, provider: 'claude', repository: null, visibility: null, options: {}, steps: [], resumable: false,
      inputs: { 'logo-reference': inputs },
      ...(dir === null ? {} : { inputs_dir: dir }),
    });
  const offered = async (inputs: string[], dir: string | null = inputsDir) => {
    const h = harness({
      env: { FAKE_WORKFLOW_FEATURES: 'history,run-ref,outputs', FAKE_WORKFLOW_HISTORY: historyOf(), FAKE_WORKFLOW_STATUS_RUN: recordOf(inputs, dir) },
    });
    await h.handlers.workflowHistory({});
    return h.handlers.workflowRunAgainInputs({ path: project, workflow: 'logo-kit', runId });
  };
  const missingAll = (answer: Awaited<ReturnType<typeof offered>>) => {
    if (!answer.ok) throw new Error(answer.message);
    expect(answer.files.length).toBeGreaterThan(0);
    for (const file of answer.files) expect(file).toMatchObject({ id: null, missing: true });
  };

  beforeEach(async () => {
    await mkdir(join(project, ...inputsDir.split('/')), { recursive: true });
    await writeFile(join(project, ...inputsDir.split('/'), 'logo.png'), 'png');
    await writeFile(join(root, 'outside.png'), 'x');
  });

  it('registers a copy under the directory the CLI names (the real docs layout), by its listed name', async () => {
    const answer = await offered([`${inputsDir}/logo.png`]);
    if (!answer.ok) throw new Error(answer.message);
    expect(answer).toMatchObject({ destination: 'project', projectId: 'bound-1', provider: 'claude' });
    expect(answer.files).toHaveLength(1);
    expect(answer.files[0]).toMatchObject({ key: 'logo-reference', name: 'logo.png', missing: false });
    expect(typeof answer.files[0]?.id).toBe('string');
  });

  it('offers no file when the CLI does not say where the copies are (an older CLI)', async () => {
    missingAll(await offered([`${inputsDir}/logo.png`], null));
  });

  it('offers no file when the directory is absolute or leaves the run folder', async () => {
    missingAll(await offered([`${inputsDir}/logo.png`], join(project, ...inputsDir.split('/'))));
    missingAll(await offered([`${inputsDir}/logo.png`], '../'));
  });

  it.skipIf(process.platform === 'win32')('refuses an intake directory that is a symlink, inside the folder or out of it', async () => {
    await symlink(join(project, ...inputsDir.split('/')), join(project, 'docs', 'inside-link'));
    missingAll(await offered(['docs/inside-link/logo.png'], 'docs/inside-link'));
    await mkdir(join(root, 'elsewhere'), { recursive: true });
    await writeFile(join(root, 'elsewhere', 'logo.png'), 'x');
    await symlink(join(root, 'elsewhere'), join(project, 'docs', 'out-link'));
    missingAll(await offered(['docs/out-link/logo.png'], 'docs/out-link'));
  });

  it('refuses an entry that climbs out of the directory with `..`, and an absolute one', async () => {
    const answer = await offered([`${inputsDir}/../../../../outside.png`, join(project, ...inputsDir.split('/'), 'logo.png')]);
    missingAll(answer);
    if (answer.ok) expect(answer.files).toHaveLength(2);
  });

  it.skipIf(process.platform === 'win32')('judges an entry by where it resolves: a link out of the directory is missing', async () => {
    await symlink(join(root, 'outside.png'), join(project, ...inputsDir.split('/'), 'sneaky.png'));
    const answer = await offered([`${inputsDir}/sneaky.png`, `${inputsDir}/logo.png`]);
    if (!answer.ok) throw new Error(answer.message);
    expect(answer.files.map((file) => file.missing)).toEqual([true, false]);
  });
});

describe.skipIf(skip)('what a request label and an output the CLI says is missing are held to', () => {
  it('refuses a label with a bidi or separator character, as the CLI does', () => {
    for (const bad of ['a\u202eb', 'a\u2066b', 'a\u200fb', 'a\u061cb', 'a\u2028b', 'a\u2029b', 'a\u0007b', 'a\u0085b']) {
      expect(typeof parseToolRequest({ ...toolRequest(), label: bad }), JSON.stringify(bad)).toBe('string');
    }
    expect(parseToolRequest({ ...toolRequest(), label: 'Logo \u00b7 acme.png' })).toMatchObject({ label: 'Logo \u00b7 acme.png' });
  });

  it('refuses a listed output whose `exists` is false, for every call, without touching the disk', async () => {
    const listing = JSON.stringify({
      groups: [{ workflow: 'static-site', kind: 'project', title: 'Static site', run_id: 'r1', finished_at: 1, items: [{ step: null, key: 'k', title: 'k', path: 'docs/brief.md', type: 'file', kind: 'text', exists: false }] }],
      count: 1,
    });
    const { handlers, calls } = harness({ env: { FAKE_WORKFLOW_FEATURES: 'outputs', FAKE_WORKFLOW_OUTPUTS: listing } });
    expect((await handlers.workflowOutputs(project)).ok).toBe(true);
    expect(await handlers.workflowOutputFile(project, 'docs/brief.md')).toMatchObject({ ok: false });
    expect(await handlers.revealWorkflowOutput(project, 'docs/brief.md')).toMatchObject({ ok: false });
    expect(await handlers.workflowOutputPreview(project, 'docs/brief.md')).toEqual({ ok: false });
    expect(calls.revealed).toEqual([]);
  });
});

describe.skipIf(skip)('the pre-run check handlers (ADR-0120)', () => {
  const FIRST = 'check-0000-0001';
  const SECOND = 'check-0000-0002';
  const asked = (checkId: string, extra: Record<string, unknown> = {}) => ({ ...toolRequest({ destination: 'standalone' }), checkId, ...extra });
  const checkEnv = (kind: string, features = 'clarify') => ({ FAKE_WORKFLOW_FEATURES: features, FAKE_WORKFLOW_CLARIFY: kind });
  const answers = (overrides: Record<string, unknown> = {}) => ({
    round: 1,
    items: [{ id: 'logo-kit.q1', step: 'logo-kit', question: 'Which blue?', recommended: 'Navy', answer: 'Navy', ...overrides }],
  });
  const spawnedChecks = async (argvs: () => Promise<string[][]>): Promise<number> => (await argvs()).filter((argv) => argv[1] === 'clarify').length;
  const running: Array<() => void> = [];
  afterEach(() => {
    removal.delayMs = 0;
    for (const stop of running.splice(0)) stop();
  });
  const arm = (handlers: { stopClarifyChecks: () => void }) => {
    running.push(() => handlers.stopClarifyChecks());
  };

  // [spec:app-tools#S22]
  it('S22 hands the CLI the answers file, removes it at the first line while the check runs, and leaves none after', async () => {
    // Arrange
    const answersDir = join(root, 'clarify-answers');
    const answersLog = join(root, 'answers.log');
    const { handlers, argvs } = harness({ answersDir, env: { ...checkEnv('wait'), FAKE_WORKFLOW_ANSWERS_LOG: answersLog } });
    arm(handlers);

    // Act
    const check = handlers.toolClarify(asked(FIRST, { answers: answers() }));
    await vi.waitFor(async () => expect(await spawnedChecks(argvs)).toBe(1));

    // Assert: the CLI saw the file, and main removed it once the CLI's first line arrived, with the check still running
    const argv = (await argvs()).find((entry) => entry[1] === 'clarify') ?? [];
    expect(argv[argv.indexOf('--answers-file') + 1]?.startsWith(answersDir)).toBe(true);
    await vi.waitFor(async () => expect(await readdir(answersDir)).toEqual([]));
    expect((await readFile(answersLog, 'utf8')).trim().split('\n').map((line) => JSON.parse(line) as { existed: boolean; round: number })).toEqual([{ existed: true, round: 1 }]);

    // Act
    await handlers.toolClarifyCancel(FIRST);

    // Assert
    expect(await check).toEqual({ status: 'cancelled' });
    expect(await readdir(answersDir)).toEqual([]);
  });

  // [spec:app-tools#S22]
  it('S22 answers with the questions the CLI asked, and the answers file is gone by then', async () => {
    // Arrange
    const answersDir = join(root, 'clarify-answers');
    const { handlers } = harness({ answersDir, env: checkEnv('questions') });

    // Act
    const outcome = await handlers.toolClarify(asked(FIRST, { answers: answers() }));

    // Assert
    expect(outcome).toMatchObject({ status: 'questions', round: 1, questions: [{ n: 1, id: 'logo-kit.q1', recommended: 'Blue' }] });
    expect(await readdir(answersDir)).toEqual([]);
  });

  // [spec:app-tools#S22]
  it('S22 the outcome does not resolve before the answers file is removed, however slow the disk is', async () => {
    // Arrange
    removal.delayMs = 100;
    const answersDir = join(root, 'clarify-answers');
    const { handlers } = harness({ answersDir, env: checkEnv('questions') });

    // Act
    const outcome = await handlers.toolClarify(asked(FIRST, { answers: answers() }));

    // Assert
    expect(outcome).toMatchObject({ status: 'questions' });
    expect(await readdir(answersDir)).toEqual([]);
  });

  it('keeps what a check said for its downloadable log, for the renderer that ran it', async () => {
    const target = join(root, 'check.txt');
    const { handlers } = harness({ answersDir: join(root, 'clarify-answers'), env: checkEnv('questions'), saveTo: target });
    await handlers.toolClarify(asked(FIRST, { answers: answers() }), 1);
    expect(await handlers.saveCheckLog(FIRST, 2)).toMatchObject({ saved: false, cancelled: false });
    expect(await handlers.saveCheckLog(FIRST, 1)).toEqual({ saved: true });
    const log = await readFile(target, 'utf8');
    expect(log).toContain('devteam pre-run check log');
    expect(log).toContain('Status: questions');
    expect(log).toContain('Q: Which blue?');
  });

  // [spec:app-tools#S22]
  it('S22 a check starts no run: no run folder is recorded and the supervisor holds nothing', async () => {
    // Arrange
    const { handlers, supervisor } = harness({ env: checkEnv('clear') });

    // Act
    const outcome = await handlers.toolClarify(asked(FIRST));

    // Assert
    expect(outcome).toEqual({ status: 'clear', round: 1 });
    expect(supervisor.anyRunning()).toBe(false);
  });

  // [spec:app-tools#S27]
  it('S27 a cancel that arrives before the CLI is spawned ends the check as cancelled and spawns nothing', async () => {
    // Arrange
    const { handlers, argvs } = harness({ env: checkEnv('wait') });

    // Act: the check has reserved its id before its first await, so the cancel reaches it while the CLI is still being found
    const check = handlers.toolClarify(asked(FIRST));
    await handlers.toolClarifyCancel(FIRST);

    // Assert
    expect(await check).toEqual({ status: 'cancelled' });
    expect(await spawnedChecks(argvs)).toBe(0);
  });

  // [spec:app-tools#S27]
  it('S27 a cancel stops a running check, and a name that is not running is ignored', async () => {
    // Arrange
    const { handlers, argvs } = harness({ env: checkEnv('wait') });
    arm(handlers);
    const check = handlers.toolClarify(asked(FIRST));
    await vi.waitFor(async () => expect(await spawnedChecks(argvs)).toBe(1));

    // Act
    await handlers.toolClarifyCancel('check-9999-9999');
    await handlers.toolClarifyCancel(42);
    await handlers.toolClarifyCancel(FIRST);

    // Assert
    expect(await check).toEqual({ status: 'cancelled' });
  });

  // [spec:app-tools#S22]
  it('S22 runs at most 4 checks at once, and a fifth is refused without spawning', async () => {
    // Arrange
    const { handlers, argvs } = harness({ env: checkEnv('wait') });
    arm(handlers);
    const ids = ['check-0000-000a', 'check-0000-000b', 'check-0000-000c', 'check-0000-000d'];
    const first = ids.map((id) => handlers.toolClarify(asked(id)));
    await vi.waitFor(async () => expect(await spawnedChecks(argvs)).toBe(4));

    // Act
    const fifth = await handlers.toolClarify(asked('check-0000-000e'));

    // Assert
    expect(fifth).toMatchObject({ status: 'failed', message: expect.stringContaining('Too many checks') });
    expect(await spawnedChecks(argvs)).toBe(4);

    // Act: one finishing frees a place
    await handlers.toolClarifyCancel('check-0000-000a');
    expect(await first[0]).toEqual({ status: 'cancelled' });
    const next = handlers.toolClarify(asked('check-0000-000f'));
    await vi.waitFor(async () => expect(await spawnedChecks(argvs)).toBe(5));
    handlers.stopClarifyChecks();
    expect(await next).toEqual({ status: 'cancelled' });
    await Promise.all(first);
  });

  // [spec:app-tools#S22]
  it('S22 refuses a check name that is already running, and one that is not a name, without spawning another', async () => {
    // Arrange
    const { handlers, argvs } = harness({ env: checkEnv('wait') });
    arm(handlers);
    const check = handlers.toolClarify(asked(FIRST));
    await vi.waitFor(async () => expect(await spawnedChecks(argvs)).toBe(1));

    // Act
    const duplicate = await handlers.toolClarify(asked(FIRST));
    const malformed = await handlers.toolClarify(asked('x'));
    const missing = await handlers.toolClarify(toolRequest({ destination: 'standalone' }));

    // Assert
    for (const outcome of [duplicate, malformed, missing]) expect(outcome).toMatchObject({ status: 'failed', message: expect.stringContaining('not valid') });
    expect(await spawnedChecks(argvs)).toBe(1);
    handlers.stopClarifyChecks();
    expect(await check).toEqual({ status: 'cancelled' });
  });

  // [spec:app-tools#S30]
  it('S30 an older CLI that does not list the check is refused with the update message, and nothing is spawned', async () => {
    // Arrange
    const { handlers, argvs } = harness({ env: checkEnv('questions', 'outputs') });

    // Act
    const outcome = await handlers.toolClarify(asked(FIRST));

    // Assert
    expect(outcome).toMatchObject({ status: 'failed', message: expect.stringContaining('cannot check a tool') });
    expect(await spawnedChecks(argvs)).toBe(0);
  });

  // [spec:app-tools#S26] [spec:app-tools#S30]
  it('S26 a check the compatibility gate withholds fails with a message that says to check again, and spawns nothing', async () => {
    // Arrange
    const answersDir = join(root, 'clarify-answers');
    const { handlers, argvs, gated } = harness({ answersDir, env: checkEnv('questions') });
    gated.mockResolvedValueOnce(null);

    // Act
    const outcome = await handlers.toolClarify(asked(FIRST, { answers: answers() }));

    // Assert
    expect(gated).toHaveBeenCalledWith('workflow clarify');
    expect(outcome).toMatchObject({ status: 'failed', signin: null, message: expect.stringMatching(/withheld.*check again/) });
    expect(await spawnedChecks(argvs)).toBe(0);
    expect(existsSync(answersDir) ? await readdir(answersDir) : []).toEqual([]);
  });

  // [spec:app-tools#S22]
  it('S22 answers whose step is not a step of the tool are refused before anything is written or spawned', async () => {
    // Arrange
    const answersDir = join(root, 'clarify-answers');
    const { handlers, argvs } = harness({ answersDir, env: checkEnv('questions') });

    // Act
    const outcome = await handlers.toolClarify(asked(FIRST, { answers: answers({ id: 'other-step.q1', step: 'other-step' }) }));

    // Assert
    expect(outcome).toMatchObject({ status: 'failed', message: expect.stringContaining('cannot be sent') });
    expect(await spawnedChecks(argvs)).toBe(0);
    expect(existsSync(answersDir) ? await readdir(answersDir) : []).toEqual([]);
  });

  // [spec:app-tools#S22]
  it('S22 answers that are not valid are refused by the request check', async () => {
    const { handlers, argvs } = harness({ env: checkEnv('questions') });
    expect(await handlers.toolClarify(asked(FIRST, { answers: answers({ question: 'bad\u0000' }) }))).toMatchObject({ status: 'failed' });
    expect(await handlers.toolClarify(asked(FIRST, { answers: answers({ answer: '<!-- x' }) }))).toMatchObject({ status: 'failed' });
    expect(await spawnedChecks(argvs)).toBe(0);
  });

  // [spec:app-tools#S27]
  it('S27 quitting the app stops every running check and leaves no answers file', async () => {
    // Arrange
    const answersDir = join(root, 'clarify-answers');
    const { handlers, argvs } = harness({ answersDir, env: checkEnv('wait') });
    arm(handlers);
    const checks = [FIRST, SECOND].map((id) => handlers.toolClarify(asked(id, { answers: answers() })));
    await vi.waitFor(async () => expect(await spawnedChecks(argvs)).toBe(2));

    // Act
    handlers.stopClarifyChecks();

    // Assert
    expect(await Promise.all(checks)).toEqual([{ status: 'cancelled' }, { status: 'cancelled' }]);
    expect(await readdir(answersDir)).toEqual([]);
  });

  // [spec:app-tools#S27]
  it('S27 ends only the checks of the renderer that went away, and a cancel from another renderer is not obeyed', async () => {
    // Arrange
    const { handlers, argvs } = harness({ env: checkEnv('wait') });
    arm(handlers);
    const mine = handlers.toolClarify(asked(FIRST), 1);
    const theirs = handlers.toolClarify(asked(SECOND), 2);
    await vi.waitFor(async () => expect(await spawnedChecks(argvs)).toBe(2));
    let mineSettled = false;
    let theirsSettled = false;
    void mine.then(() => {
      mineSettled = true;
    });
    void theirs.then(() => {
      theirsSettled = true;
    });
    const settle = () => new Promise((resolve) => setTimeout(resolve, 100));

    // Act: renderer 2 names renderer 1's check
    await handlers.toolClarifyCancel(FIRST, 2);
    await settle();

    // Assert
    expect([mineSettled, theirsSettled]).toEqual([false, false]);

    // Act: renderer 1 goes away
    handlers.cancelClarifyChecksOf(1);
    expect(await mine).toEqual({ status: 'cancelled' });
    await settle();

    // Assert
    expect(theirsSettled).toBe(false);
    await handlers.toolClarifyCancel(SECOND, 2);
    expect(await theirs).toEqual({ status: 'cancelled' });
  });

  // [spec:app-tools#S27]
  it('S27 registerWorkflowIpc hands the sender id to toolClarify as the owner and scopes the cancel to it', async () => {
    // Arrange
    handled.clear();
    const { deps, argvs } = harness({ env: checkEnv('wait') });
    registerWorkflowIpc(deps);
    const call = (channel: string, id: number, ...args: unknown[]) =>
      (handled.get(channel) as (event: unknown, ...rest: unknown[]) => Promise<unknown>)(
        { sender: Object.assign(new EventEmitter(), { id }), senderFrame: { parent: null, url: deps.trustedRenderer.indexUrl } },
        ...args,
      );
    const check = call(CHANNELS.toolClarify, 1, asked(FIRST));
    await vi.waitFor(async () => expect(await spawnedChecks(argvs)).toBe(1));
    let settled = false;
    void check.then(() => {
      settled = true;
    });

    // Act
    await call(CHANNELS.toolClarifyCancel, 2, FIRST);
    await new Promise((resolve) => setTimeout(resolve, 100));

    // Assert
    expect(settled).toBe(false);

    // Act
    await call(CHANNELS.toolClarifyCancel, 1, FIRST);

    // Assert
    expect(await check).toEqual({ status: 'cancelled' });
  });

  // [spec:app-tools#S22]
  it('S22 sends a check\'s activity line only to the renderer that asked', async () => {
    // Arrange
    const heard: { checkId: string; message: string; owner: number | undefined }[] = [];
    const { handlers } = harness({ env: checkEnv('questions'), emitClarify: (activity, owner) => heard.push({ ...activity, owner }) });

    // Act
    await handlers.toolClarify(asked(FIRST), 7);

    // Assert
    expect(heard).toEqual([{ checkId: FIRST, message: 'Reading the client files', owner: 7 }]);
  });

  // [spec:app-tools#S27]
  it('S27 watches a renderer once and cancels its checks when its page is reloaded or its window is closed', () => {
    // Arrange
    const sender = Object.assign(new EventEmitter(), { id: 5 });
    const cancelled: number[] = [];
    const watched = new WeakSet<object>();

    // Act
    watchClarifyOwner(sender, (owner) => cancelled.push(owner), watched);
    watchClarifyOwner(sender, (owner) => cancelled.push(owner), watched);
    sender.emit('did-navigate');
    sender.emit('did-navigate');
    sender.emit('destroyed');

    // Assert
    expect(sender.listenerCount('did-navigate')).toBe(1);
    expect(cancelled).toEqual([5, 5, 5]);
  });
});
