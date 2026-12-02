/**
 * `git:cleanupPreview` and `git:cleanupApply` (ADR-0084 rule 9): the one git channel that writes. Main refuses an
 * apply before it spawns anything unless the window is focused and the selection is, entry for entry, a subset of
 * the last preview of that project. The CLI is `fixtures/fake-devteam-git.mjs`, spawned for real; its argv log is
 * what is asserted.
 */
import { mkdtemp, readFile, realpath, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import type { CliContext } from '../src/cli/operations.js';
import { argvProblem } from '../src/cli/operations.js';
import type { MessageBoxSpec } from '../src/main/dockerIpc.js';
import { cleanupDialog, createGitHandlers } from '../src/main/gitIpc.js';
import type { GitCleanup } from '../src/shared/api.js';

const FAKE = fileURLToPath(new URL('./fixtures/fake-devteam-git.mjs', import.meta.url));

// This fixture is JavaScript, while the installed CLI is Python on Windows.
vi.mock(import('../src/cli/launch.js'), async (importOriginal) => {
  const actual = await importOriginal();
  return {
    ...actual,
    launchCommand: (...args: Parameters<typeof actual.launchCommand>) => args[0] === FAKE
      ? { command: process.execPath, args: [args[0], ...args[1]] }
      : actual.launchCommand(...args),
  };
});
const DIGEST = 'a'.repeat(64);
const OTHER_DIGEST = 'b'.repeat(64);
const WT_PATH = '/work/proj one/.worktrees/stale';
const PRUNE_A = '/work/proj one/.worktrees/gone-a';
const PRUNE_B = '/work/proj one/.worktrees/gone-b';

function preview(overrides: Partial<GitCleanup> = {}): GitCleanup {
  return {
    available: true,
    reason: null,
    applied: false,
    default_branch: 'main',
    digest: DIGEST,
    branches: [
      { name: 'feat/done', sha: 'c'.repeat(40), committed_at: '2026-10-01T00:00:00Z', reason: 'merged', pr: null },
      { name: 'feat/pr', sha: 'd'.repeat(40), committed_at: '2026-10-02T00:00:00Z', reason: 'pr_merged', pr: 12 },
    ],
    worktrees: [
      { path: WT_PATH, display_path: '.worktrees/stale', branch: 'feat/done', reason: 'stale', pr: null },
      { path: PRUNE_A, display_path: '.worktrees/gone-a', branch: null, reason: 'prunable', pr: null },
      { path: PRUNE_B, display_path: '.worktrees/gone-b', branch: null, reason: 'prunable', pr: null },
    ],
    remote: {
      integration: true,
      reason: null,
      repository: 'acme/widgets',
      branches: [
        { name: 'feat/done', sha: 'c'.repeat(40), pr: 3, deletable: true, reason: null },
        { name: 'feat/locked', sha: 'e'.repeat(40), pr: null, deletable: false, reason: 'protected' },
      ],
    },
    skipped: [],
    unmerged_old: 0,
    docker: { checked: true, reason: null },
    idle_days: 7,
    old_days: 90,
    results: [],
    counts: { done: 0, skipped: 0, failed: 0 },
    ...overrides,
  } as unknown as GitCleanup; // the CLI's wire body: older fields are absent on purpose
}

const APPLIED: GitCleanup = preview({ applied: true, results: [{ kind: 'branch', name: 'feat/done', status: 'done', reason: null, detail: null }], counts: { done: 1, skipped: 0, failed: 0 } });

let root: string;
let logFile: string;
beforeEach(async () => {
  root = await realpath(await mkdtemp(join(tmpdir(), 'devteam-app-git-cleanup-')));
  logFile = join(root, 'argv.log');
});
afterEach(async () => {
  await rm(root, { recursive: true, force: true });
});

async function argvLog(): Promise<string[][]> {
  const text = await readFile(logFile, 'utf8').catch(() => '');
  return text.split('\n').filter(Boolean).map((line) => JSON.parse(line) as string[]);
}
const applies = async () => (await argvLog()).filter((argv) => argv.includes('--apply'));

function rig(env: Record<string, unknown>, options: { focused?: () => boolean; answer?: number } = {}) {
  const ctx: CliContext = {
    binary: FAKE,
    cwd: root,
    env: { FAKE_GIT_LOG: logFile, ...Object.fromEntries(Object.entries(env).map(([key, value]) => [key, JSON.stringify(value)])) },
  };
  const logged: string[] = [];
  const boxes: MessageBoxSpec[] = [];
  const handlers = createGitHandlers({
    context: () => Promise.resolve(ctx),
    resolveProject: (id: string) => Promise.resolve(id === 'proj-1' ? { path: '/work/proj one' } : { ok: false as const, kind: 'refused' as const, message: 'unknown project', exitCode: null, command: 'devteam', durationMs: 0 }),
    openExternal: () => Promise.resolve(),
    appWindowFocused: options.focused ?? (() => true),
    showMessageBox: (spec) => {
      boxes.push(spec);
      return Promise.resolve({ response: options.answer ?? 0 });
    },
    log: (message) => logged.push(message),
  });
  return { handlers, logged, boxes };
}

describe('additive preview fields', () => {
  it('reads keeps_branch, and tolerates it being absent', async () => {
    const withFields = preview({
      worktrees: [{ path: WT_PATH, display_path: '.worktrees/stale', branch: 'feat/done', reason: 'stale', pr: null, keeps_branch: true }],
    } as unknown as Partial<GitCleanup>);
    const first = await rig({ FAKE_GIT_CLEANUP: withFields }).handlers.cleanupPreview('proj-1');
    if (!first.ok || !first.data.supported) throw new Error('expected a preview');
    expect(first.data.cleanup.worktrees[0]?.keeps_branch).toBe(true);
    const second = await rig({ FAKE_GIT_CLEANUP: preview() }).handlers.cleanupPreview('proj-1');
    if (!second.ok || !second.data.supported) throw new Error('expected a preview');
    expect(second.data.cleanup.worktrees[0]?.keeps_branch).toBe(false);
  });
});

describe('strict ignored-file fields and advisory worktree_status', () => {
  const wtWith = (extra: Record<string, unknown>) => preview({ worktrees: [{ path: WT_PATH, display_path: '.worktrees/stale', branch: 'feat/done', reason: 'stale', pr: null, keeps_branch: false, ...extra }] } as unknown as Partial<GitCleanup>);

  it.each([
    ['ignored_files', { ignored_files: 'not-a-list' }],
    ['ignored_files', { ignored_files: ['ok', 3] }],
    ['ignored_count', { ignored_count: '4' }],
    ['ignored_count', { ignored_count: -1 }],
    ['ignored_truncated', { ignored_truncated: 'yes' }],
    ['ignored_nested_repos', { ignored_nested_repos: { a: 1 } }],
  ])('rejects a present %s of the wrong type', async (field, extra) => {
    const answer = await rig({ FAKE_GIT_CLEANUP: wtWith(extra) }).handlers.cleanupPreview('proj-1');
    expect(answer.ok).toBe(false);
    expect(JSON.stringify(answer)).toContain(field);
  });

  it('reads well formed ignored fields including nested repositories', async () => {
    const answer = await rig({ FAKE_GIT_CLEANUP: wtWith({ ignored_files: ['.env'], ignored_count: 1, ignored_truncated: false, ignored_nested_repos: ['vendor/lib'] }) }).handlers.cleanupPreview('proj-1');
    if (!answer.ok || !answer.data.supported) throw new Error('expected a preview');
    expect(answer.data.cleanup.worktrees[0]).toMatchObject({ ignored_files: ['.env'], ignored_nested_repos: ['vendor/lib'] });
  });

  it('drops malformed worktree_status rows, and a malformed field, without failing the preview', async () => {
    const rows = preview({ worktree_status: [{ path: WT_PATH, eligible: true }, { nope: 1 }, 'x', { path: '' }] } as unknown as Partial<GitCleanup>);
    const first = await rig({ FAKE_GIT_CLEANUP: rows }).handlers.cleanupPreview('proj-1');
    if (!first.ok || !first.data.supported) throw new Error('expected a preview');
    expect(first.data.cleanup.worktree_status?.map((row) => row.path)).toEqual([WT_PATH]);
    const field = preview({ worktree_status: 'garbage' } as unknown as Partial<GitCleanup>);
    const second = await rig({ FAKE_GIT_CLEANUP: field }).handlers.cleanupPreview('proj-1');
    if (!second.ok || !second.data.supported) throw new Error('expected a preview');
    expect(second.data.cleanup.worktree_status).toEqual([]);
  });
});

describe('worktree status and linked branches', () => {
  it('reads worktree_status, ignored files and the branch worktree link', async () => {
    const body = preview({
      branches: [{ name: 'feat/done', sha: 'c'.repeat(40), committed_at: null, reason: 'merged', pr: null, worktree: WT_PATH }],
      worktrees: [{ path: WT_PATH, display_path: '.worktrees/stale', branch: 'feat/done', reason: 'stale', pr: null, keeps_branch: false, ignored_files: ['.env.local', ''], ignored_count: 14, ignored_truncated: true }],
      worktree_status: [
        { path: WT_PATH, display_path: '.worktrees/stale', branch: 'feat/done', merged: 'pr_merged', pr: 12, eligible: true, reason: null, detail: null },
        { path: '/work/other', display_path: '.worktrees/other', branch: null, merged: 'bogus', pr: null, eligible: false, reason: 'dirty', detail: '2 changed files' },
      ],
    } as unknown as Partial<GitCleanup>);
    const answer = await rig({ FAKE_GIT_CLEANUP: body }).handlers.cleanupPreview('proj-1');
    if (!answer.ok || !answer.data.supported) throw new Error('expected a preview');
    const { cleanup } = answer.data;
    expect(cleanup.branches[0]?.worktree).toBe(WT_PATH);
    expect(cleanup.worktrees[0]).toMatchObject({ ignored_files: ['.env.local'], ignored_count: 14, ignored_truncated: true });
    expect((cleanup.worktree_status ?? []).map((status) => [status.merged, status.pr, status.eligible, status.reason])).toEqual([['pr_merged', 12, true, null], [null, null, false, 'dirty']]);
  });

  it('tolerates an older body without any of those fields', async () => {
    const answer = await rig({ FAKE_GIT_CLEANUP: preview() }).handlers.cleanupPreview('proj-1');
    if (!answer.ok || !answer.data.supported) throw new Error('expected a preview');
    const { cleanup } = answer.data;
    expect(cleanup.worktree_status).toEqual([]);
    expect(cleanup.branches[0]?.worktree).toBeNull();
    expect(cleanup.worktrees[0]?.ignored_files).toBeUndefined();
    expect(cleanup.worktrees[0]?.ignored_count).toBeUndefined();
  });
});

const ENV = { FAKE_GIT_CLEANUP: preview(), FAKE_GIT_CLEANUP_APPLY: APPLIED };
const selection = (overrides: Record<string, unknown> = {}) => ({ digest: DIGEST, branches: ['feat/done'], worktrees: [], remote: [], ...overrides });

async function previewed(env: Record<string, unknown> = ENV, options: { focused?: () => boolean; answer?: number } = {}) {
  const made = rig(env, options);
  const answer = await made.handlers.cleanupPreview('proj-1');
  expect(answer.ok && answer.data.supported).toBe(true);
  return made;
}

describe('git:cleanupApply refuses before it spawns anything', () => {
  it('without a preview of the project', async () => {
    const { handlers, logged } = rig(ENV);
    const refused = await handlers.cleanupApply('proj-1', selection());
    expect(refused.ok).toBe(false);
    expect(await applies()).toEqual([]);
    expect(logged).toEqual(['git cleanup refused: no preview of this project']);
  });

  it('without a focused window, even with a valid selection', async () => {
    let focused = true;
    const { handlers, logged } = await previewed(ENV, { focused: () => focused });
    focused = false;
    const refused = await handlers.cleanupApply('proj-1', selection());
    expect(!refused.ok && refused.reason).toBe('cleanup_refused');
    expect(await applies()).toEqual([]);
    expect(logged).toEqual(['git cleanup refused: app window not focused']);
  });

  it('with a digest that is not the last preview\'s', async () => {
    const { handlers, logged } = await previewed();
    const refused = await handlers.cleanupApply('proj-1', selection({ digest: OTHER_DIGEST }));
    expect(refused.ok).toBe(false);
    expect(await applies()).toEqual([]);
    expect(logged.at(-1)).toContain("digest is not the last preview's");
  });

  it.each([
    ['a branch', { branches: ['feat/ghost'] }, 'a branch is not in the last preview'],
    ['a worktree path', { branches: [], worktrees: ['/work/proj one/.worktrees/ghost'] }, 'a worktree is not in the last preview'],
    ['a remote branch', { branches: [], remote: ['feat/ghost'] }, 'a remote branch is not deletable in the last preview'],
  ])('with %s that the last preview did not list', async (_name, patch, why) => {
    const { handlers, logged } = await previewed();
    const refused = await handlers.cleanupApply('proj-1', selection(patch));
    expect(refused.ok).toBe(false);
    expect(await applies()).toEqual([]);
    expect(logged.at(-1)).toBe(`git cleanup refused: ${why}`);
  });

  it('with a branch checked out in a worktree that is not in the selection, and accepts it with the worktree', async () => {
    const body = preview({ branches: [{ name: 'feat/done', sha: 'c'.repeat(40), committed_at: null, reason: 'merged', pr: null, worktree: WT_PATH }] } as unknown as Partial<GitCleanup>);
    const { handlers, logged } = await previewed({ ...ENV, FAKE_GIT_CLEANUP: body });
    const refused = await handlers.cleanupApply('proj-1', selection({ branches: ['feat/done'], worktrees: [] }));
    expect(refused.ok).toBe(false);
    expect(logged.at(-1)).toBe('git cleanup refused: a branch is checked out in a worktree that is not selected');
    const accepted = await handlers.cleanupApply('proj-1', selection({ branches: ['feat/done'], worktrees: [WT_PATH] }));
    expect(accepted.ok).toBe(true);
  });

  it('with a remote branch the preview listed as not deletable', async () => {
    const { handlers, logged } = await previewed();
    const refused = await handlers.cleanupApply('proj-1', selection({ branches: [], remote: ['feat/locked'] }));
    expect(refused.ok).toBe(false);
    expect(await applies()).toEqual([]);
    expect(logged.at(-1)).toBe('git cleanup refused: a remote branch is not deletable in the last preview');
  });

  it('with any remote branch when the remote section is read-only', async () => {
    const readonly = preview({ remote: { integration: false, reason: 'no_integration', repository: null, branches: [{ name: 'feat/done', sha: 'c'.repeat(40), pr: null, deletable: true, reason: null }] } });
    const { handlers, logged } = await previewed({ ...ENV, FAKE_GIT_CLEANUP: readonly });
    const refused = await handlers.cleanupApply('proj-1', selection({ branches: [], remote: ['feat/done'] }));
    expect(refused.ok).toBe(false);
    expect(logged.at(-1)).toBe('git cleanup refused: remote branches are read-only for this project');
  });

  it('with only some of the prunable worktrees, and accepts all of them', async () => {
    const { handlers, logged } = await previewed();
    const partial = await handlers.cleanupApply('proj-1', selection({ branches: [], worktrees: [PRUNE_A] }));
    expect(partial.ok).toBe(false);
    expect(await applies()).toEqual([]);
    expect(logged.at(-1)).toBe('git cleanup refused: prunable worktrees are removed together');
    const whole = await handlers.cleanupApply('proj-1', selection({ branches: [], worktrees: [PRUNE_A, PRUNE_B] }));
    expect(whole.ok).toBe(true);
  });

  it('with nothing selected, a malformed digest or a malformed list', async () => {
    const { handlers, logged } = await previewed();
    for (const bad of [selection({ branches: [] }), selection({ digest: 'xyz' }), selection({ branches: 'feat/done' }), selection({ branches: ['feat/done', 'feat/done'] }), null, 'x']) {
      expect((await handlers.cleanupApply('proj-1', bad)).ok).toBe(false);
    }
    expect(await applies()).toEqual([]);
    expect(logged).toHaveLength(6);
    expect(logged.every((line) => line.startsWith('git cleanup refused: '))).toBe(true);
  });

  it('for a project the app does not know', async () => {
    const { handlers, logged } = await previewed();
    expect((await handlers.cleanupApply('proj-9', selection())).ok).toBe(false);
    expect(logged.at(-1)).toBe('git cleanup refused: unknown project');
  });

  it('does not take a preview of another project, and a refresh that finds nothing drops the stored one', async () => {
    const { handlers } = await previewed();
    expect((await handlers.cleanupApply('proj-9', selection())).ok).toBe(false);
    const empty = rig({ ...ENV, FAKE_GIT_CLEANUP: preview({ available: false, reason: 'not_a_repository' }) });
    await empty.handlers.cleanupPreview('proj-1');
    expect((await empty.handlers.cleanupApply('proj-1', selection())).ok).toBe(false);
  });
});

describe('git:cleanupApply when it is allowed', () => {
  it('puts --apply third, sends only the selection and the digest, and answers with the results', async () => {
    const { handlers, logged } = await previewed();
    const answer = await handlers.cleanupApply('proj-1', selection({ branches: ['feat/done', 'feat/pr'], worktrees: [WT_PATH], remote: ['feat/done'] }));
    expect(answer.ok && answer.data.results).toEqual(APPLIED.results);
    const [argv] = await applies();
    expect(argv?.slice(0, 3)).toEqual(['git', 'cleanup', '--apply']);
    expect(argv).toEqual(expect.arrayContaining(['--path', '/work/proj one', '--digest', DIGEST, '--branch', 'feat/done', '--branch', 'feat/pr', '--worktree', WT_PATH, '--remote', 'feat/done']));
    expect(argv?.filter((word) => word === '--branch')).toHaveLength(2);
    expect(argvProblem((argv ?? []).filter((word) => word !== '--json'))).toBeNull();
    expect(logged.at(-1)).toBe('git cleanup applied: 1 done, 0 failed');
  });

  it('clears the stored preview after an apply, so the same digest cannot be used twice', async () => {
    const { handlers, logged } = await previewed();
    expect((await handlers.cleanupApply('proj-1', selection())).ok).toBe(true);
    const again = await handlers.cleanupApply('proj-1', selection());
    expect(again.ok).toBe(false);
    expect(await applies()).toHaveLength(1);
    expect(logged.at(-1)).toBe('git cleanup refused: no preview of this project');
  });

  it('allows one apply at a time per project', async () => {
    const { handlers, logged } = await previewed();
    const [first, second] = await Promise.all([handlers.cleanupApply('proj-1', selection()), handlers.cleanupApply('proj-1', selection())]);
    expect([first.ok, second.ok].filter(Boolean)).toHaveLength(1);
    expect(await applies()).toHaveLength(1);
    expect(logged.some((line) => line === 'git cleanup refused: a cleanup is already running')).toBe(true);
  });
});

describe('the confirmation names what a worktree destroys, from main\'s own preview', () => {
  const linked = (extra: Record<string, unknown>, branchWorktree: string | null = WT_PATH) =>
    preview({
      branches: [{ name: 'feat/done', sha: 'c'.repeat(40), committed_at: null, reason: 'merged', pr: null, worktree: branchWorktree }],
      worktrees: [{ path: WT_PATH, display_path: '.worktrees/stale', branch: 'feat/done', reason: 'stale', pr: null, keeps_branch: false, ...extra }],
    } as unknown as Partial<GitCleanup>);
  const confirm = async (body: GitCleanup) => {
    const { handlers, boxes } = await previewed({ ...ENV, FAKE_GIT_CLEANUP: body });
    await handlers.cleanupApply('proj-1', selection({ branches: ['feat/done'], worktrees: [WT_PATH] }));
    return boxes[0]?.detail ?? '';
  };

  it('lists the ignored files, the nested repositories and the branch that goes with it', async () => {
    const detail = await confirm(linked({ ignored_files: ['.env', 'key.pem'], ignored_count: 12, ignored_nested_repos: ['vendor/lib'] }));
    expect(detail).toContain('includes 12 ignored files (e.g. .env, key.pem)');
    expect(detail).toContain('nested git repositories (vendor/lib)');
    expect(detail).toContain('its branch feat/done is deleted with it');
  });

  it('says the files could not be listed when the list is truncated and empty', async () => {
    expect(await confirm(linked({ ignored_files: [], ignored_count: 0, ignored_truncated: true }))).toContain('ignored files could not be listed; any present will be deleted');
  });

  it('uses the generic line when no cached preview matches the digest', () => {
    const detail = cleanupDialog({ digest: DIGEST, branches: [], worktrees: [WT_PATH], remote: [] }).detail;
    expect(detail).toContain('Ignored files inside these worktrees are deleted with them');
  });
});

describe('git:cleanupApply asks in a native dialog owned by main', () => {
  it('lists the selected local branches, remote branches and worktrees and runs only on the affirmative button', async () => {
    const { handlers, boxes } = await previewed();
    const answer = await handlers.cleanupApply('proj-1', selection({ branches: ['feat/done', 'feat/pr'], worktrees: [WT_PATH], remote: ['feat/done'] }));
    expect(answer.ok).toBe(true);
    expect(boxes).toHaveLength(1);
    expect(boxes[0]?.buttons[0]).toBe('Delete');
    expect(boxes[0]?.detail).toContain('Local branches (2)');
    expect(boxes[0]?.detail).toContain('feat/pr');
    expect(boxes[0]?.detail).toContain('Remote branches (1)');
    expect(boxes[0]?.detail).toContain(WT_PATH);
    expect(await applies()).toHaveLength(1);
  });

  it('runs nothing and logs a refusal when the dialog is cancelled', async () => {
    const { handlers, logged, boxes } = await previewed(ENV, { answer: 1 });
    const refused = await handlers.cleanupApply('proj-1', selection());
    expect(refused.ok).toBe(false);
    expect(boxes).toHaveLength(1);
    expect(await applies()).toEqual([]);
    expect(logged.at(-1)).toBe('git cleanup refused: declined in the confirmation dialog');
    // The preview still stands, so the user can confirm after thinking again.
    expect((await handlers.cleanupApply('proj-1', selection())).ok).toBe(false);
  });

  it('opens no dialog for a selection the preview does not hold', async () => {
    const { handlers, boxes } = await previewed();
    expect((await handlers.cleanupApply('proj-1', selection({ branches: ['nope'] }))).ok).toBe(false);
    expect(boxes).toEqual([]);
  });
});

describe('the cleanup argv shapes', () => {
  it('admits the preview and the apply forms and refuses the unknown flags', () => {
    expect(argvProblem(['git', 'cleanup', '--path', '/p'])).toBeNull();
    expect(argvProblem(['git', 'cleanup', '--apply', '--path', '/p', '--digest', DIGEST, '--branch', 'a', '--worktree', '/w', '--remote', 'r'])).toBeNull();
    expect(argvProblem(['git', 'cleanup', '--path', '/p', '--force'])).not.toBeNull();
    expect(argvProblem(['git', 'cleanup', '--path', '/p', 'extra'])).not.toBeNull();
  });
});
