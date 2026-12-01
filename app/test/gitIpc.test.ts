/**
 * The Git tab channels' logic (docs/development/git-integration-app-tab.md § 7): what main refuses before it spawns
 * anything and the argv it builds. The CLI is `fixtures/fake-devteam-git.mjs`, spawned for real, and its argv
 * log is what is asserted. No channel here can cause a git write.
 */
import { mkdtemp, readFile, realpath, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import {
  gitBranches,
  gitCommit,
  gitDiff,
  gitLog,
  gitPrs,
  gitStatus,
  gitWorktrees,
  parseGitBranches,
  parseGitCommit,
  parseGitDiff,
  parseGitLog,
  parseGitPrs,
  parseGitStatus,
  parseGitWorktrees,
} from '../src/cli/gitOperations.js';
import {
  GIT_LOG_TIMEOUT_MS,
  GIT_PRS_TIMEOUT_MS,
  GIT_WORKTREES_TIMEOUT_MS,
} from '../src/cli/gitOperations.js';
import { argvProblem, type CliContext } from '../src/cli/operations.js';
import { createGitHandlers, diffablePaths, knownRefs, normalizeQuery, prLinkFor, validSha } from '../src/main/gitIpc.js';
import type { GitBranches, GitPrs, GitStatus, GitWorktree, GitWorktrees } from '../src/shared/api.js';

const FAKE = fileURLToPath(new URL('./fixtures/fake-devteam-git.mjs', import.meta.url));
const skip = process.platform === 'win32';

const SHA = 'a'.repeat(40);
const SHA2 = 'b'.repeat(64);

function worktree(overrides: Partial<GitWorktree> = {}): GitWorktree {
  return {
    path: '/work/proj one',
    display_path: '.',
    main: true,
    branch: 'main',
    head: SHA,
    detached: false,
    locked: false,
    locked_reason: null,
    prunable: false,
    prunable_reason: null,
    devteam_task: false,
    dirty_count: 0,
    ahead: 0,
    behind: 0,
    upstream: null,
    ...overrides,
  };
}

const WT = worktree();
const WT2 = worktree({ path: '/work/proj one/.worktrees/feat', display_path: '.worktrees/feat', main: false, branch: 'feat' });
const GONE = worktree({ path: '/work/proj one/.worktrees/gone', display_path: '.worktrees/gone', main: false, prunable: true });

function worktrees(list: readonly GitWorktree[] = [WT, WT2, GONE]): GitWorktrees {
  return { available: true, reason: null, common_dir: '/work/proj one/.git', worktree_root: '/work/proj one/.worktrees', worktrees: list, truncated: false };
}

function status(overrides: Partial<GitStatus> = {}): GitStatus {
  return {
    available: true,
    reason: null,
    worktree: WT.path,
    head: { branch: 'main', sha: SHA, detached: false },
    upstream: null,
    operation: null,
    staged: [{ path: 'staged.ts', orig_path: null, change: 'M', additions: 1, deletions: 0, binary: false }],
    unstaged: [{ path: 'unstaged.ts', orig_path: null, change: 'M', additions: 1, deletions: 0, binary: false }],
    untracked: [{ path: 'new.ts', orig_path: null, change: '?', additions: null, deletions: null, binary: false }],
    conflicted: [{ path: 'both.ts', orig_path: null, change: 'U', additions: null, deletions: null, binary: false }],
    truncated: false,
    ...overrides,
  };
}

function branches(): GitBranches {
  return {
    available: true,
    reason: null,
    current: 'main',
    detached: false,
    default_remote_head: 'origin/main',
    local: [
      { name: 'main', sha: SHA, subject: 's', committed_at: '', upstream: null, ahead: null, behind: null, gone: false, worktree: null },
      { name: 'feat/x', sha: SHA2, subject: 's', committed_at: '', upstream: null, ahead: null, behind: null, gone: false, worktree: null },
    ],
    remote: [{ remote: 'origin', name: 'main', sha: SHA, subject: 's', committed_at: '' }],
    fetched_at: null,
    truncated: false,
  };
}

function pr(number: number, url: string) {
  return { number, title: 't', author: 'a', state: 'open', draft: false, head: 'h', base: 'b', created_at: '', updated_at: '', url, body: '' };
}

function prs(overrides: Partial<GitPrs> = {}): GitPrs {
  return {
    available: true,
    reason: null,
    source: 'gh',
    repository: 'acme/widgets',
    host: 'github.com',
    prs: [pr(7, 'https://github.com/acme/widgets/pull/7'), pr(8, 'https://github.com/acme/widgets/pull/8')],
    truncated: false,
    ...overrides,
  };
}

function commitBody(sha: string, paths: readonly string[]) {
  return {
    available: true,
    reason: null,
    sha,
    short: sha.slice(0, 7),
    parents: [],
    author_name: 'A',
    authored_at: '2026-01-01T00:00:00Z',
    committer_name: 'A',
    committed_at: '2026-01-01T00:00:00Z',
    message: 'm',
    compared_to: 'root',
    files: paths.map((path) => ({ path, orig_path: null, change: 'M', additions: 1, deletions: 0, binary: false })),
    truncated: false,
  };
}

const DIFF = { available: true, reason: null, path: 'x.ts', orig_path: null, binary: false, untracked: false, text: '@@ -1 +1 @@\n+a\n', lines: 2, truncated: false };
const LOG = { available: true, reason: null, ref: null, tip: SHA, query: null, commits: [], next_skip: null, scanned: 0, has_more: false };

let root: string;
let logFile: string;
beforeEach(async () => {
  root = await realpath(await mkdtemp(join(tmpdir(), 'devteam-app-git-ipc-')));
  logFile = join(root, 'argv.log');
});
afterEach(async () => {
  await rm(root, { recursive: true, force: true });
});

async function argvLog(): Promise<string[][]> {
  const text = await readFile(logFile, 'utf8').catch(() => '');
  return text.split('\n').filter(Boolean).map((line) => JSON.parse(line) as string[]);
}
const joined = async () => (await argvLog()).map((argv) => argv.join(' '));
const subcommands = async () => (await argvLog()).map((argv) => argv[1]);

function rig(env: Record<string, unknown>, options: { focused?: boolean; now?: () => number } = {}) {
  const ctx: CliContext = {
    binary: FAKE,
    cwd: root,
    env: { FAKE_GIT_LOG: logFile, ...Object.fromEntries(Object.entries(env).map(([key, value]) => [key, JSON.stringify(value)])) },
  };
  const opened: string[] = [];
  const openExternal = vi.fn((url: string) => {
    opened.push(url);
    return Promise.resolve();
  });
  const resolve = vi.fn((id: string) => Promise.resolve(id === 'proj-1' ? { path: '/work/proj one' } : { ok: false as const, kind: 'refused' as const, message: 'unknown project', exitCode: null, command: 'devteam', durationMs: 0 }));
  const logged: string[] = [];
  const handlers = createGitHandlers({
    context: () => Promise.resolve(ctx),
    resolveProject: resolve,
    openExternal,
    appWindowFocused: () => options.focused ?? true,
    showMessageBox: () => Promise.resolve({ response: 0 }),
    ...(options.now !== undefined ? { now: options.now } : {}),
    log: (message) => logged.push(message),
  });
  return { handlers, opened, openExternal, resolve, logged };
}

const DEFAULT_ENV = {
  FAKE_GIT_WORKTREES: worktrees(),
  FAKE_GIT_STATUS: status(),
  FAKE_GIT_BRANCHES: branches(),
  FAKE_GIT_LOG_PAGE: LOG,
  FAKE_GIT_COMMIT: commitBody(SHA, ['a.ts', 'dir/b.ts']),
  FAKE_GIT_DIFF: DIFF,
  FAKE_GIT_PRS: prs(),
};

describe('pure rules', () => {
  it('accepts a full 40- or 64-character lowercase hex sha and nothing else', () => {
    expect(validSha(SHA)).toBe(SHA);
    expect(validSha(SHA2)).toBe(SHA2);
    for (const bad of ['a'.repeat(7), 'a'.repeat(39), 'a'.repeat(41), 'A'.repeat(40), 'g'.repeat(40), '--all', `${SHA}\n`, '', 5, null, undefined]) {
      expect(validSha(bad), String(bad)).toBeNull();
    }
  });

  it('accepts a query of 1-200 characters, trimmed, without control characters', () => {
    expect(normalizeQuery('  fix parser ')).toBe('fix parser');
    expect(normalizeQuery('a'.repeat(200))).toBe('a'.repeat(200));
    for (const bad of ['', '   ', 'a'.repeat(201), 'a\u0000b', 'a\u001bb', 'a\nb', 'a\u007fb', 7, null, undefined]) {
      expect(normalizeQuery(bad), String(bad)).toBeNull();
    }
  });

  it('knows local names and remote branches as remote/name', () => {
    expect([...knownRefs(branches())].sort()).toEqual(['feat/x', 'main', 'origin/main']);
  });

  it('allows exactly the paths the CLI searches: staged is the staged list, unstaged adds untracked and conflicted', () => {
    const current = status();
    expect([...diffablePaths(current, 'staged')]).toEqual(['staged.ts']);
    expect([...diffablePaths(current, 'unstaged')].sort()).toEqual(['both.ts', 'new.ts', 'unstaged.ts']);
  });

  it('offers a pull request of the last body with its url, host and repository', () => {
    expect(prLinkFor(prs(), 7)).toEqual({ url: 'https://github.com/acme/widgets/pull/7', number: 7, host: 'github.com', repository: 'acme/widgets' });
  });

  it('offers nothing for a number that is not in the body, a bad number, or an unavailable or hostless body', () => {
    expect(prLinkFor(prs(), 99)).toBeNull();
    for (const bad of ['7', 0, -1, 7.5, NaN, null, undefined]) expect(prLinkFor(prs(), bad), String(bad)).toBeNull();
    expect(prLinkFor(undefined, 7)).toBeNull();
    expect(prLinkFor(prs({ available: false, reason: 'no_remote', repository: null }), 7)).toBeNull();
    expect(prLinkFor(prs({ repository: null }), 7)).toBeNull();
    expect(prLinkFor(prs({ host: null }), 7)).toBeNull();
  });
});

describe('the argv', () => {
  it('admits the seven git reads with their own flags and nothing else', () => {
    expect(argvProblem(['git', 'worktrees', '--path', '/p'])).toBeNull();
    expect(argvProblem(['git', 'status', '--path', '/p', '--worktree', '/w'])).toBeNull();
    expect(argvProblem(['git', 'branches', '--path', '/p', '--worktree', '/w'])).toBeNull();
    expect(argvProblem(['git', 'log', '--path', '/p', '--worktree', '/w', '--ref', 'main', '--tip', SHA, '--skip', '0', '--limit', '50', '--query=x'])).toBeNull();
    expect(argvProblem(['git', 'commit', '--path', '/p', '--sha', SHA])).toBeNull();
    expect(argvProblem(['git', 'diff', '--path', '/p', '--worktree', '/w', '--staged', '--file=a'])).toBeNull();
    expect(argvProblem(['git', 'prs', '--path', '/p', '--state', 'open'])).toBeNull();
  });

  it('refuses every verb that would write, and any flag a read does not have', () => {
    for (const verb of ['checkout', 'switch', 'add', 'reset', 'commit-all', 'push', 'pull', 'fetch', 'merge', 'rebase', 'branch', 'worktree', 'clean', 'stash', 'apply', 'restore']) {
      expect(argvProblem(['git', verb, '--path', '/p']), verb).not.toBeNull();
    }
    expect(argvProblem(['git', 'status', '--path', '/p', '--apply'])).not.toBeNull();
    expect(argvProblem(['git', 'worktrees', '--path', '/p', '--worktree', '/w'])).not.toBeNull();
    expect(argvProblem(['git', 'prs', '--path', '/p', '--state', 'open', 'extra'])).not.toBeNull();
  });

  it('refuses a flag value that starts with a dash, except an inline one', () => {
    expect(argvProblem(['git', 'log', '--path', '/p', '--worktree', '/w', '--ref', '--all'])).not.toBeNull();
    expect(argvProblem(['git', 'log', '--path', '/p', '--worktree', '/w', '--query', '-S'])).not.toBeNull();
    expect(argvProblem(['git', 'diff', '--path', '/p', '--worktree', '/w', '--unstaged', '--file', '-p'])).not.toBeNull();
    expect(argvProblem(['git', 'log', '--path', '/p', '--worktree', '/w', '--query=-fix'])).toBeNull();
    expect(argvProblem(['git', 'diff', '--path', '/p', '--worktree', '/w', '--unstaged', '--file=-p'])).toBeNull();
  });

  it('allows the `--flag=value` form only for an inline flag, and never an empty value', () => {
    expect(argvProblem(['git', 'log', '--path=/p', '--worktree', '/w'])).not.toBeNull();
    expect(argvProblem(['git', 'log', '--path', '/p', '--worktree', '/w', '--ref=main'])).not.toBeNull();
    expect(argvProblem(['git', 'log', '--path', '/p', '--worktree', '/w', '--query='])).not.toBeNull();
    expect(argvProblem(['git', 'log', '--path', '/p', '--worktree', '/w', '--limit=5'])).not.toBeNull();
    expect(argvProblem(['git', 'commit', '--path', '/p', '--sha', SHA, '--bogus=1'])).not.toBeNull();
    expect(argvProblem(['git', 'status', '--path', '/p', '--worktree', '/w', '--query=x'])).not.toBeNull();
  });

  it('gives the slow reads a deadline above the CLI budget and keeps the rest at the default', () => {
    expect(GIT_WORKTREES_TIMEOUT_MS).toBeGreaterThan(100_000);
    expect(GIT_PRS_TIMEOUT_MS).toBeGreaterThan(100_000);
    expect(GIT_LOG_TIMEOUT_MS).toBeGreaterThan(40_000);
  });

  it.skipIf(skip)('builds each canonical argv', async () => {
    const ctx: CliContext = { binary: FAKE, cwd: root, env: { FAKE_GIT_LOG: logFile, ...Object.fromEntries(Object.entries(DEFAULT_ENV).map(([k, v]) => [k, JSON.stringify(v)])) } };
    await gitWorktrees(ctx, '/r');
    await gitStatus(ctx, '/r', '/w');
    await gitBranches(ctx, '/r', '/w');
    await gitLog(ctx, '/r', '/w', { skip: 0 });
    await gitLog(ctx, '/r', '/w', { skip: 50, ref: 'feat/x', tip: SHA, query: 'fix' });
    await gitCommit(ctx, '/r', SHA);
    await gitDiff(ctx, '/r', '/w', { kind: 'commit', sha: SHA }, 'a.ts');
    await gitDiff(ctx, '/r', '/w', { kind: 'staged' }, 'a.ts');
    await gitDiff(ctx, '/r', '/w', { kind: 'unstaged' }, 'a.ts');
    await gitPrs(ctx, '/r', 'merged');
    expect(await joined()).toEqual([
      'git worktrees --path /r --json',
      'git status --path /r --worktree /w --json',
      'git branches --path /r --worktree /w --json',
      'git log --path /r --worktree /w --skip 0 --limit 50 --json',
      'git log --path /r --worktree /w --ref feat/x --tip ' + SHA + ' --skip 50 --limit 50 --query=fix --json',
      `git commit --path /r --sha ${SHA} --json`,
      `git diff --path /r --worktree /w --sha ${SHA} --file=a.ts --json`,
      'git diff --path /r --worktree /w --staged --file=a.ts --json',
      'git diff --path /r --worktree /w --unstaged --file=a.ts --json',
      'git prs --path /r --state merged --json',
    ]);
  });

  it.skipIf(skip)('refuses a bad log offset without spawning', async () => {
    const ctx: CliContext = { binary: FAKE, cwd: root, env: { FAKE_GIT_LOG: logFile } };
    for (const skipValue of [-1, 1.5, 10_000_001, NaN]) expect((await gitLog(ctx, '/r', '/w', { skip: skipValue })).ok).toBe(false);
    expect(await argvLog()).toEqual([]);
  });
});

describe('the parsers', () => {
  it('read each document and report a missing key', () => {
    expect(parseGitWorktrees({ available: true, worktrees: [{ path: '/p' }] })).toMatchObject({ worktrees: [{ path: '/p', display_path: '/p', dirty_count: null }] });
    expect(typeof parseGitWorktrees({ worktrees: [] })).toBe('string');
    expect(typeof parseGitWorktrees({ available: true })).toBe('string');
    expect(parseGitWorktrees({ available: false, reason: 'not_a_repository' })).toMatchObject({ available: false, reason: 'not_a_repository', worktrees: [] });
    expect(typeof parseGitStatus({ available: true })).toBe('string');
    expect(parseGitStatus({ available: true, head: { branch: 'm', sha: SHA } })).toMatchObject({ staged: [], head: { branch: 'm' }, operation: null });
    expect(typeof parseGitBranches({ available: true, local: 'x' })).toBe('string');
    expect(typeof parseGitBranches({})).toBe('string');
    expect(typeof parseGitBranches({ local: [] })).toBe('string');
    expect(parseGitBranches({ available: false, reason: 'timeout' })).toMatchObject({ available: false, reason: 'timeout', local: [], remote: [] });
    expect(typeof parseGitLog({ commits: [] })).toBe('string');
    expect(typeof parseGitLog({ tip: SHA })).toBe('string');
    expect(typeof parseGitLog({ tip: SHA, commits: [{ sha: 'short' }] })).toBe('string');
    expect(typeof parseGitCommit({ sha: 'x' })).toBe('string');
    expect(typeof parseGitDiff({ path: 'a' })).toBe('string');
    expect(typeof parseGitPrs({})).toBe('string');
    expect(typeof parseGitPrs({ available: true, prs: [{ number: 0 }] })).toBe('string');
  });

  it('ignore unknown keys and keep PR host', () => {
    expect(parseGitPrs({ available: false, reason: 'not_github', host: 'gitlab.com', surprise: 1 })).toMatchObject({ available: false, host: 'gitlab.com', prs: [] });
    expect(parseGitLog({ available: true, tip: SHA, commits: [], next_skip: 50, has_more: true, extra: 1 })).toMatchObject({ next_skip: 50, has_more: true });
  });
});

describe('the parsers on the CLI\'s other answers', () => {
  const UNBORN = { available: true, reason: null, ref: 'main', tip: null, query: null, commits: [], next_skip: null, scanned: 0, has_more: false };

  it('read an unborn log: a null tip with no commits', () => {
    expect(parseGitLog(UNBORN)).toMatchObject({ available: true, reason: null, tip: null, commits: [], has_more: false });
  });

  it('refuse commits without a tip, and a tip that is not a sha', () => {
    const commit = { sha: SHA, short: SHA.slice(0, 7), parents: [], author_name: 'A', authored_at: 'x', committed_at: 'x', subject: 's' };
    expect(typeof parseGitLog({ ...UNBORN, commits: [commit] })).toBe('string');
    expect(typeof parseGitLog({ ...UNBORN, tip: 'abc' })).toBe('string');
    expect(typeof parseGitLog({ ...UNBORN, tip: 7 })).toBe('string');
  });

  it('read an unavailable log, commit and diff with the reason instead of failing the contract', () => {
    expect(parseGitLog({ available: false, reason: 'timeout', ref: null, tip: null, query: null, commits: [], next_skip: null, scanned: 0, has_more: false })).toMatchObject({ available: false, reason: 'timeout', tip: null, commits: [] });
    expect(parseGitCommit({ available: false, reason: 'git_too_old', sha: null, short: null, parents: [], files: [], truncated: false })).toMatchObject({ available: false, reason: 'git_too_old', sha: '', files: [] });
    expect(parseGitDiff({ available: false, reason: 'timeout', path: null, orig_path: null, binary: false, untracked: false, text: '', lines: 0, truncated: false })).toMatchObject({ available: false, reason: 'timeout', path: '', text: '' });
  });

  it('still require the keys of an available commit and diff', () => {
    expect(typeof parseGitCommit({ available: true, reason: null, sha: null, files: [] })).toBe('string');
    expect(typeof parseGitDiff({ available: true, reason: null, path: null, text: '' })).toBe('string');
    expect(typeof parseGitCommit({ sha: SHA, files: [] })).toBe('string');
  });

  it('keep a field the CLI sends as null, null', () => {
    const status = parseGitStatus({ available: true, head: { branch: 'main', sha: null, detached: false }, upstream: { name: 'origin/main', ahead: null, behind: null } });
    expect(status).toMatchObject({ head: { sha: null }, upstream: { name: 'origin/main', ahead: null, behind: null } });
    const list = parseGitWorktrees({ available: true, worktrees: [{ path: '/p', head: null }] });
    expect(list).toMatchObject({ worktrees: [{ head: null }] });
    const open = parseGitPrs({ available: true, prs: [{ number: 1, title: 't', author: null, state: 'open', head: null, base: null, created_at: null, updated_at: null, url: 'u' }] });
    expect(open).toMatchObject({ prs: [{ author: null, head: null, base: null, created_at: null, updated_at: null }] });
    expect(parseGitBranches({ available: true, local: [{ name: 'a', committed_at: null }], remote: [{ remote: 'o', name: 'a', committed_at: null }] })).toMatchObject({ local: [{ committed_at: null }], remote: [{ committed_at: null }] });
  });
});

describe.skipIf(skip)('the handlers', () => {
  it('refuses an unknown project, a non-string id and a path-like value before spawning', async () => {
    const { handlers } = rig(DEFAULT_ENV);
    expect((await handlers.worktrees('nope')).ok).toBe(false);
    expect((await handlers.worktrees({ path: '/etc' })).ok).toBe(false);
    expect((await handlers.worktrees('')).ok).toBe(false);
    expect((await handlers.worktrees('x'.repeat(200))).ok).toBe(false);
    expect((await handlers.status(7, WT.path)).ok).toBe(false);
    expect((await handlers.commit(undefined, SHA)).ok).toBe(false);
    expect((await handlers.prs(null, 'open')).ok).toBe(false);
    expect(await argvLog()).toEqual([]);
  });

  it('reads worktrees of the resolved folder, never a renderer path', async () => {
    const { handlers, resolve } = rig(DEFAULT_ENV);
    const result = await handlers.worktrees('proj-1');
    expect(result.ok && result.data.worktrees).toHaveLength(3);
    expect(resolve).toHaveBeenCalledWith('proj-1');
    expect(await joined()).toEqual(['git worktrees --path /work/proj one --json']);
  });

  it('refuses a worktree that is not in the last body after one reload, and spawns no status', async () => {
    const { handlers } = rig(DEFAULT_ENV);
    const result = await handlers.status('proj-1', '/etc');
    expect(result.ok).toBe(false);
    expect(!result.ok && result.reason).toBe('unknown_worktree');
    expect(await subcommands()).toEqual(['worktrees']);
  });

  it('does not reload again for a worktree already in the last body', async () => {
    const { handlers } = rig(DEFAULT_ENV);
    await handlers.worktrees('proj-1');
    const result = await handlers.status('proj-1', WT2.path);
    expect(result.ok).toBe(true);
    expect(await subcommands()).toEqual(['worktrees', 'status']);
  });

  it('reloads once on a miss and then accepts a worktree the new body lists', async () => {
    const { handlers } = rig(DEFAULT_ENV);
    const result = await handlers.status('proj-1', WT2.path);
    expect(result.ok).toBe(true);
    expect(await joined()).toEqual(['git worktrees --path /work/proj one --json', `git status --path /work/proj one --worktree ${WT2.path} --json`]);
  });

  it('refuses a prunable worktree for status, branches, log and diff', async () => {
    const { handlers } = rig(DEFAULT_ENV);
    await handlers.worktrees('proj-1');
    expect((await handlers.status('proj-1', GONE.path)).ok).toBe(false);
    expect((await handlers.branches('proj-1', GONE.path)).ok).toBe(false);
    expect((await handlers.log('proj-1', GONE.path, { skip: 0 })).ok).toBe(false);
    expect((await handlers.diff('proj-1', GONE.path, { kind: 'staged' }, 'a')).ok).toBe(false);
    expect((await subcommands()).filter((name) => name !== 'worktrees')).toEqual([]);
  });

  it('refuses a malformed worktree value', async () => {
    const { handlers } = rig(DEFAULT_ENV);
    for (const bad of ['', 5, null, undefined, 'a\0b', 'x'.repeat(5000)]) expect((await handlers.status('proj-1', bad)).ok, String(bad)).toBe(false);
  });

  it('allows a log ref only from the last branches of that worktree', async () => {
    const { handlers } = rig(DEFAULT_ENV);
    await handlers.worktrees('proj-1');
    const before = await handlers.log('proj-1', WT.path, { skip: 0, ref: 'main' });
    expect(before.ok).toBe(false);
    await handlers.branches('proj-1', WT.path);
    for (const ref of ['nope', '--all', '', 5, 'a\0b']) expect((await handlers.log('proj-1', WT.path, { skip: 0, ref })).ok, String(ref)).toBe(false);
    expect((await handlers.log('proj-1', WT.path, { skip: 0, ref: 'feat/x' })).ok).toBe(true);
    expect((await handlers.log('proj-1', WT.path, { skip: 0, ref: 'origin/main' })).ok).toBe(true);
    const logs = (await joined()).filter((line) => line.startsWith('git log'));
    expect(logs).toEqual([
      `git log --path /work/proj one --worktree ${WT.path} --ref feat/x --skip 0 --limit 50 --json`,
      `git log --path /work/proj one --worktree ${WT.path} --ref origin/main --skip 0 --limit 50 --json`,
    ]);
  });

  it('refuses a ref of another worktree, whose branches were never read', async () => {
    const { handlers } = rig(DEFAULT_ENV);
    await handlers.worktrees('proj-1');
    await handlers.branches('proj-1', WT.path);
    expect((await handlers.log('proj-1', WT2.path, { skip: 0, ref: 'main' })).ok).toBe(false);
  });

  it('validates the log skip, tip and query', async () => {
    const { handlers } = rig(DEFAULT_ENV);
    await handlers.worktrees('proj-1');
    for (const request of [null, [], 'x', {}, { skip: -1 }, { skip: 1.5 }, { skip: '0' }, { skip: 10_000_001 }, { skip: 0, tip: 'abc' }, { skip: 0, tip: '--all' }, { skip: 0, query: '' }, { skip: 0, query: 'a\u001bb' }, { skip: 0, query: 'a'.repeat(201) }]) {
      expect((await handlers.log('proj-1', WT.path, request)).ok, JSON.stringify(request)).toBe(false);
    }
    expect((await handlers.log('proj-1', WT.path, { skip: 50, tip: SHA, query: '  fix  ' })).ok).toBe(true);
    const logs = (await joined()).filter((line) => line.startsWith('git log'));
    expect(logs).toEqual([`git log --path /work/proj one --worktree ${WT.path} --tip ${SHA} --skip 50 --limit 50 --query=fix --json`]);
  });

  it('passes a search text or file that starts with a dash as one inline token', async () => {
    const { handlers } = rig(DEFAULT_ENV);
    await handlers.worktrees('proj-1');
    await handlers.commit('proj-1', SHA);
    expect((await handlers.log('proj-1', WT.path, { skip: 0, query: '-fix' })).ok).toBe(true);
    expect((await handlers.diff('proj-1', WT.path, { kind: 'commit', sha: SHA }, 'dir/b.ts')).ok).toBe(true);
    const lines = await joined();
    expect(lines.filter((line) => line.startsWith('git log'))).toEqual([`git log --path /work/proj one --worktree ${WT.path} --skip 0 --limit 50 --query=-fix --json`]);
  });

  it('accepts a commit by a 40- or 64-character sha only', async () => {
    const { handlers } = rig(DEFAULT_ENV);
    for (const bad of ['abc1234', '--all', 'A'.repeat(40), 5, null]) expect((await handlers.commit('proj-1', bad)).ok, String(bad)).toBe(false);
    expect(await argvLog()).toEqual([]);
    expect((await handlers.commit('proj-1', SHA)).ok).toBe(true);
    expect(await joined()).toEqual([`git commit --path /work/proj one --sha ${SHA} --json`]);
  });

  it('allows a commit diff only for a path in the file list read for that sha', async () => {
    const { handlers } = rig(DEFAULT_ENV);
    await handlers.worktrees('proj-1');
    const target = { kind: 'commit', sha: SHA };
    expect((await handlers.diff('proj-1', WT.path, target, 'a.ts')).ok).toBe(false);
    await handlers.commit('proj-1', SHA);
    for (const path of ['other.ts', '../a.ts', '--', '', 5, 'a\0b']) expect((await handlers.diff('proj-1', WT.path, target, path)).ok, String(path)).toBe(false);
    expect((await handlers.diff('proj-1', WT.path, { kind: 'commit', sha: SHA2 }, 'a.ts')).ok).toBe(false);
    expect((await handlers.diff('proj-1', WT.path, { kind: 'commit', sha: 'abc' }, 'a.ts')).ok).toBe(false);
    expect((await handlers.diff('proj-1', WT.path, target, 'dir/b.ts')).ok).toBe(true);
    const diffs = (await joined()).filter((line) => line.startsWith('git diff'));
    expect(diffs).toEqual([`git diff --path /work/proj one --worktree ${WT.path} --sha ${SHA} --file=dir/b.ts --json`]);
  });

  it('allows a staged or unstaged diff only for a path in the last status of that worktree', async () => {
    const { handlers } = rig(DEFAULT_ENV);
    await handlers.worktrees('proj-1');
    expect((await handlers.diff('proj-1', WT.path, { kind: 'staged' }, 'staged.ts')).ok).toBe(false);
    await handlers.status('proj-1', WT.path);
    expect((await handlers.diff('proj-1', WT.path, { kind: 'staged' }, 'unstaged.ts')).ok).toBe(false);
    expect((await handlers.diff('proj-1', WT.path, { kind: 'unstaged' }, 'staged.ts')).ok).toBe(false);
    expect((await handlers.diff('proj-1', WT.path, { kind: 'staged' }, '/etc/passwd')).ok).toBe(false);
    expect((await handlers.diff('proj-1', WT.path, { kind: 'staged' }, 'both.ts')).ok).toBe(false);
    expect((await handlers.diff('proj-1', WT2.path, { kind: 'staged' }, 'staged.ts')).ok).toBe(false);
    expect((await handlers.diff('proj-1', WT.path, { kind: 'staged' }, 'staged.ts')).ok).toBe(true);
    expect((await handlers.diff('proj-1', WT.path, { kind: 'unstaged' }, 'new.ts')).ok).toBe(true);
    expect((await handlers.diff('proj-1', WT.path, { kind: 'unstaged' }, 'both.ts')).ok).toBe(true);
    const diffs = (await joined()).filter((line) => line.startsWith('git diff'));
    expect(diffs).toEqual([
      `git diff --path /work/proj one --worktree ${WT.path} --staged --file=staged.ts --json`,
      `git diff --path /work/proj one --worktree ${WT.path} --unstaged --file=new.ts --json`,
      `git diff --path /work/proj one --worktree ${WT.path} --unstaged --file=both.ts --json`,
    ]);
  });

  it('refuses a diff target of an unknown kind or shape', async () => {
    const { handlers } = rig(DEFAULT_ENV);
    await handlers.worktrees('proj-1');
    for (const target of [null, [], 'staged', {}, { kind: 'head' }, { kind: 'all' }]) {
      expect((await handlers.diff('proj-1', WT.path, target, 'a.ts')).ok, JSON.stringify(target)).toBe(false);
    }
  });

  it('accepts a pull request state of open, closed, merged or all', async () => {
    const { handlers } = rig(DEFAULT_ENV);
    for (const bad of ['', 'draft', '--json', 5, null]) expect((await handlers.prs('proj-1', bad)).ok, String(bad)).toBe(false);
    expect(await argvLog()).toEqual([]);
    for (const state of ['open', 'closed', 'merged', 'all']) expect((await handlers.prs('proj-1', state)).ok).toBe(true);
    expect(await joined()).toEqual(['open', 'closed', 'merged', 'all'].map((state) => `git prs --path /work/proj one --state ${state} --json`));
  });
});

describe.skipIf(skip)('openPr', () => {
  it('refuses before prs were read, and opens nothing', async () => {
    const { handlers, opened } = rig(DEFAULT_ENV);
    expect((await handlers.openPr('proj-1', 7)).ok).toBe(false);
    expect(opened).toEqual([]);
  });

  it('opens a pull request listed in the last prs body, from its canonical url, and logs it', async () => {
    const { handlers, opened, logged } = rig(DEFAULT_ENV);
    await handlers.prs('proj-1', 'open');
    expect(await handlers.openPr('proj-1', 7)).toEqual({ ok: true });
    expect(opened).toEqual(['https://github.com/acme/widgets/pull/7']);
    expect(logged).toEqual(['git pr link opened: github_pr on github.com']);
  });

  it('refuses when no app window has focus, before looking at anything, and logs the refusal', async () => {
    const { handlers, opened, logged } = rig(DEFAULT_ENV, { focused: false });
    await handlers.prs('proj-1', 'open');
    expect(await handlers.openPr('proj-1', 7)).toEqual({ ok: false, message: 'That link could not be opened.' });
    expect(opened).toEqual([]);
    expect(logged).toEqual(['git pr link refused: app window not focused']);
  });

  it('refuses a number that was not listed or is not a number, opening nothing', async () => {
    const { handlers, opened, logged } = rig(DEFAULT_ENV);
    await handlers.prs('proj-1', 'open');
    for (const number of [99, '7', 0, -1, 7.5, null, undefined]) expect((await handlers.openPr('proj-1', number)).ok, String(number)).toBe(false);
    expect(opened).toEqual([]);
    expect(logged.every((line) => line.startsWith('git pr link refused: '))).toBe(true);
  });

  it('refuses a url that is not a canonical https pull request link of the repository', async () => {
    for (const url of [
      'http://github.com/acme/widgets/pull/7',
      'https://github.com/acme/widgets/pull/7?x=1',
      'https://github.com/acme/widgets/pull/7#frag',
      'https://user:pw@github.com/acme/widgets/pull/7',
      'https://github.com:8443/acme/widgets/pull/7',
      'https://GitHub.com/acme/widgets/pull/7',
      'https://github.com/acme/widgets/pull/9',
      'https://github.com/acme/widgets/issues/7',
      'https://github.com/acme/widgets/pull/7/files',
      'https://github.com/other/repo/pull/7',
      'https://evil.example/acme/widgets/pull/7',
      'javascript:alert(1)',
    ]) {
      const { handlers, opened } = rig({ ...DEFAULT_ENV, FAKE_GIT_PRS: prs({ prs: [pr(7, url)] }) });
      await handlers.prs('proj-1', 'open');
      expect((await handlers.openPr('proj-1', 7)).ok, url).toBe(false);
      expect(opened, url).toEqual([]);
    }
  });

  it('opens at most one link per rate-limit gap, saying so instead of opening', async () => {
    let clock = 1_000_000;
    const { handlers, opened, logged } = rig(DEFAULT_ENV, { now: () => clock });
    await handlers.prs('proj-1', 'open');
    expect((await handlers.openPr('proj-1', 7)).ok).toBe(true);
    clock += 100;
    expect(await handlers.openPr('proj-1', 8)).toMatchObject({ ok: false, message: expect.stringContaining('too fast') });
    expect(logged).toContain('git pr link refused: rate limited');
    clock += 5_000;
    expect((await handlers.openPr('proj-1', 8)).ok).toBe(true);
    expect(opened).toEqual(['https://github.com/acme/widgets/pull/7', 'https://github.com/acme/widgets/pull/8']);
  });

  it('refuses for an unknown project and reports a browser that would not open', async () => {
    const { handlers, openExternal } = rig(DEFAULT_ENV);
    expect((await handlers.openPr('nope', 7)).ok).toBe(false);
    await handlers.prs('proj-1', 'open');
    openExternal.mockRejectedValueOnce(new Error('no browser'));
    expect(await handlers.openPr('proj-1', 7)).toMatchObject({ ok: false, message: 'The browser could not be opened.' });
  });

  it('forgets an unavailable body: nothing opens after prs became unavailable', async () => {
    const { handlers, opened } = rig({ ...DEFAULT_ENV, FAKE_GIT_PRS: prs({ available: false, reason: 'no_remote', repository: null, prs: [] }) });
    await handlers.prs('proj-1', 'open');
    expect((await handlers.openPr('proj-1', 7)).ok).toBe(false);
    expect(opened).toEqual([]);
  });
});
