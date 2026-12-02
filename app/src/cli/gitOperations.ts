/**
 * The read-only Git operations of the per-project Git tab: `devteam git worktrees|status|branches|log|commit|diff|prs`
 * through `run()`.
 *
 * Same discipline as `dockerOperations.ts`: every argument vector is built here from typed values as an
 * array (never a shell string), `COMMAND_SHAPES` is consulted by `run()` before anything is spawned, and
 * each document is checked for the keys a screen reads. `root` is a folder `main/gitIpc.ts` resolved from a
 * registered project id; `worktree`, `ref`, `sha`, `file` and `query` were re-validated there against the
 * bodies this layer returned earlier. A reader ignores unknown keys (additive by contract); a known key of the
 * wrong type is reported. Strings are bounded, and the renderer treats all of them as plain text.
 */

import type {
  GitBranches,
  GitCleanup,
  GitCleanupBranch,
  GitCleanupPreviewAnswer,
  GitCleanupRemoteBranch,
  GitCleanupResult,
  GitCleanupSelection,
  GitCleanupSkipped,
  GitCleanupWorktree,
  GitCleanupWorktreeStatus,
  GitCommitDetail,
  GitCommitSummary,
  GitDiff,
  GitDiffTarget,
  GitFileChange,
  GitLocalBranch,
  GitLogPage,
  GitLogRequest,
  GitOperation,
  GitPr,
  GitPrState,
  GitPrs,
  GitRemoteBranch,
  GitStatus,
  GitWorktree,
  GitWorktrees,
  OperationResult,
} from '../shared/api.js';
import { GATED_TIMEOUT_MS, run, type CliContext } from './operations.js';

/** `^[0-9a-f]{40}$` or `^[0-9a-f]{64}$`: a full object name, as the CLI accepts one. */
export const GIT_SHA = /^(?:[0-9a-f]{40}|[0-9a-f]{64})$/;
export const GIT_LOG_PAGE = 50;
export const GIT_QUERY_MAX = 200;
export const GIT_PR_STATES: readonly GitPrState[] = ['open', 'closed', 'merged', 'all'];

const OPERATIONS: readonly GitOperation[] = ['merge', 'rebase', 'cherry-pick', 'revert', 'bisect'];
const MAX_ROWS = 2_000;
const MAX_FILES = 1_000;
const MAX_WORKTREES = 100;
/**
 * Deadlines per command. Each is above the budget the CLI gives that command (`git_read.COMMAND_BUDGET`:
 * 100 s worktrees and prs, 40 s log, 16 s the rest), so a slow repository answers `available: false,
 * reason: timeout` itself before this app kills the process.
 */
export const GIT_WORKTREES_TIMEOUT_MS = 120_000;
export const GIT_PRS_TIMEOUT_MS = 120_000;
export const GIT_LOG_TIMEOUT_MS = 45_000;
export const GIT_CLEANUP_PREVIEW_TIMEOUT_MS = 120_000;
/** A 64-character lowercase hex digest, as the CLI prints one. */
export const GIT_CLEANUP_DIGEST = /^[0-9a-f]{64}$/;
const MAX_PR_BODY = 20_000;
const MAX_TEXT = 4_000;
const MAX_DIFF_TEXT = 600_000;

function isRecord(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value);
}

const text = (value: unknown, max = MAX_TEXT): string | null => (typeof value === 'string' ? value.slice(0, max) : null);
const str = (value: unknown, max = MAX_TEXT): string => text(value, max) ?? '';
const count = (value: unknown): number | null => (typeof value === 'number' && Number.isFinite(value) && value >= 0 ? value : null);

function rows<T>(raw: unknown, key: string, max: number, parse: (entry: unknown) => T | string): T[] | string {
  if (raw === undefined || raw === null) return [];
  if (!Array.isArray(raw)) return `\`${key}\` is not an array`;
  const out: T[] = [];
  for (const entry of raw.slice(0, max) as unknown[]) {
    const parsed = parse(entry);
    if (typeof parsed === 'string') return parsed;
    out.push(parsed);
  }
  return out;
}

/** Strings of an array; anything else is dropped. */
function names(raw: unknown, max = 100): string[] {
  return Array.isArray(raw) ? raw.filter((entry): entry is string => typeof entry === 'string').slice(0, max).map((s) => s.slice(0, MAX_TEXT)) : [];
}

// ── documents ─────────────────────────────────────────────────────────────────

function availability(body: Record<string, unknown>): { available: boolean; reason: string | null } | string {
  if (typeof body['available'] !== 'boolean') return 'no boolean `available`';
  return { available: body['available'], reason: text(body['reason'], 200) };
}

function parseWorktree(raw: unknown): GitWorktree | string {
  if (!isRecord(raw)) return 'a worktree is not an object';
  if (typeof raw['path'] !== 'string' || raw['path'] === '') return 'a worktree has no string `path`';
  return {
    path: raw['path'],
    display_path: str(raw['display_path']) || raw['path'],
    main: raw['main'] === true,
    branch: text(raw['branch'], 500),
    head: text(raw['head'], 80),
    detached: raw['detached'] === true,
    locked: raw['locked'] === true,
    locked_reason: text(raw['locked_reason']),
    prunable: raw['prunable'] === true,
    prunable_reason: text(raw['prunable_reason']),
    devteam_task: raw['devteam_task'] === true,
    dirty_count: count(raw['dirty_count']),
    ahead: count(raw['ahead']),
    behind: count(raw['behind']),
    upstream: text(raw['upstream'], 500),
  };
}

export function parseGitWorktrees(body: Record<string, unknown>): GitWorktrees | string {
  const base = availability(body);
  if (typeof base === 'string') return base;
  const worktrees = rows(body['worktrees'], 'worktrees', MAX_WORKTREES, parseWorktree);
  if (typeof worktrees === 'string') return worktrees;
  if (base.available && !Array.isArray(body['worktrees'])) return 'no `worktrees` array';
  return {
    ...base,
    common_dir: str(body['common_dir']),
    worktree_root: str(body['worktree_root']),
    worktrees,
    truncated: body['truncated'] === true,
  };
}

function parseFileChange(raw: unknown): GitFileChange | string {
  if (!isRecord(raw)) return 'a file change is not an object';
  if (typeof raw['path'] !== 'string' || raw['path'] === '') return 'a file change has no string `path`';
  return {
    path: raw['path'],
    orig_path: text(raw['orig_path']),
    change: str(raw['change'], 4) || '?',
    additions: count(raw['additions']),
    deletions: count(raw['deletions']),
    binary: raw['binary'] === true,
  };
}

export function parseGitStatus(body: Record<string, unknown>): GitStatus | string {
  const base = availability(body);
  if (typeof base === 'string') return base;
  const lists: Record<'staged' | 'unstaged' | 'untracked' | 'conflicted', GitFileChange[]> = {
    staged: [],
    unstaged: [],
    untracked: [],
    conflicted: [],
  };
  for (const key of ['staged', 'unstaged', 'untracked', 'conflicted'] as const) {
    const parsed = rows(body[key], key, MAX_ROWS, parseFileChange);
    if (typeof parsed === 'string') return parsed;
    lists[key] = parsed;
  }
  const head = isRecord(body['head']) ? body['head'] : null;
  if (base.available && head === null) return 'no `head` object';
  const upstream = isRecord(body['upstream'])
    ? { name: str(body['upstream']['name'], 500), ahead: count(body['upstream']['ahead']), behind: count(body['upstream']['behind']) }
    : null;
  const operation = body['operation'];
  return {
    ...base,
    worktree: str(body['worktree']),
    head: { branch: text(head?.['branch'], 500), sha: text(head?.['sha'], 80), detached: head?.['detached'] === true },
    upstream,
    operation: typeof operation === 'string' && (OPERATIONS as readonly string[]).includes(operation) ? (operation as GitOperation) : null,
    ...lists,
    truncated: body['truncated'] === true,
  };
}

function parseLocalBranch(raw: unknown): GitLocalBranch | string {
  if (!isRecord(raw)) return 'a branch is not an object';
  if (typeof raw['name'] !== 'string' || raw['name'] === '') return 'a branch has no string `name`';
  return {
    name: raw['name'].slice(0, 500),
    sha: str(raw['sha'], 80),
    subject: str(raw['subject'], 500),
    committed_at: text(raw['committed_at'], 80),
    upstream: text(raw['upstream'], 500),
    ahead: count(raw['ahead']),
    behind: count(raw['behind']),
    gone: raw['gone'] === true,
    worktree: text(raw['worktree']),
  };
}

function parseRemoteBranch(raw: unknown): GitRemoteBranch | string {
  if (!isRecord(raw)) return 'a remote branch is not an object';
  if (typeof raw['name'] !== 'string' || raw['name'] === '' || typeof raw['remote'] !== 'string') return 'a remote branch has no string `remote` and `name`';
  return {
    remote: raw['remote'].slice(0, 200),
    name: raw['name'].slice(0, 500),
    sha: str(raw['sha'], 80),
    subject: str(raw['subject'], 500),
    committed_at: text(raw['committed_at'], 80),
  };
}

export function parseGitBranches(body: Record<string, unknown>): GitBranches | string {
  const base = availability(body);
  if (typeof base === 'string') return base;
  const local = rows(body['local'], 'local', MAX_ROWS, parseLocalBranch);
  if (typeof local === 'string') return local;
  const remote = rows(body['remote'], 'remote', MAX_ROWS, parseRemoteBranch);
  if (typeof remote === 'string') return remote;
  if (base.available && !Array.isArray(body['local'])) return 'no `local` array';
  return {
    ...base,
    current: text(body['current'], 500),
    detached: body['detached'] === true,
    default_remote_head: text(body['default_remote_head'], 500),
    local,
    remote,
    fetched_at: text(body['fetched_at'], 80),
    truncated: body['truncated'] === true,
  };
}

function parseCommitSummary(raw: unknown): GitCommitSummary | string {
  if (!isRecord(raw)) return 'a commit is not an object';
  if (typeof raw['sha'] !== 'string' || !GIT_SHA.test(raw['sha'])) return 'a commit has no full `sha`';
  return {
    sha: raw['sha'],
    short: str(raw['short'], 16) || raw['sha'].slice(0, 7),
    parents: names(raw['parents'], 16),
    author_name: str(raw['author_name'], 500),
    authored_at: str(raw['authored_at'], 80),
    committed_at: str(raw['committed_at'], 80),
    subject: str(raw['subject'], 1_000),
  };
}

export function parseGitLog(body: Record<string, unknown>): GitLogPage | string {
  const base = availability(body);
  if (typeof base === 'string') return base;
  const commits = rows(body['commits'], 'commits', 500, parseCommitSummary);
  if (typeof commits === 'string') return commits;
  if (base.available && !Array.isArray(body['commits'])) return 'no `commits` array';
  const tip = body['tip'];
  if (typeof tip === 'string') {
    if (!GIT_SHA.test(tip)) return 'no full `tip` sha';
  } else if (tip !== null && tip !== undefined) {
    return '`tip` is neither a sha nor null';
  } else if (base.available && commits.length > 0) {
    return 'commits without a `tip`';
  }
  return {
    ...base,
    ref: text(body['ref'], 500),
    tip: typeof tip === 'string' ? tip : null,
    query: text(body['query'], 500),
    commits,
    next_skip: count(body['next_skip']),
    scanned: count(body['scanned']) ?? commits.length,
    has_more: body['has_more'] === true,
  };
}

export function parseGitCommit(body: Record<string, unknown>): GitCommitDetail | string {
  const base = availability(body);
  if (typeof base === 'string') return base;
  const sha = body['sha'];
  if (base.available && (typeof sha !== 'string' || !GIT_SHA.test(sha))) return 'no full `sha`';
  const files = rows(body['files'], 'files', MAX_FILES, parseFileChange);
  if (typeof files === 'string') return files;
  const comparedTo = body['compared_to'];
  const full = typeof sha === 'string' && GIT_SHA.test(sha) ? sha : '';
  return {
    ...base,
    sha: full,
    short: str(body['short'], 16) || full.slice(0, 7),
    parents: names(body['parents'], 16),
    author_name: str(body['author_name'], 500),
    authored_at: str(body['authored_at'], 80),
    committer_name: str(body['committer_name'], 500),
    committed_at: str(body['committed_at'], 80),
    message: str(body['message'], 50_000),
    compared_to: comparedTo === 'first_parent' || comparedTo === 'root' ? comparedTo : 'parent',
    files,
    truncated: body['truncated'] === true,
  };
}

export function parseGitDiff(body: Record<string, unknown>): GitDiff | string {
  const base = availability(body);
  if (typeof base === 'string') return base;
  if (base.available && typeof body['path'] !== 'string') return 'no string `path`';
  if (base.available && typeof body['text'] !== 'string') return 'no string `text`';
  return {
    ...base,
    path: str(body['path']),
    orig_path: text(body['orig_path']),
    binary: body['binary'] === true,
    untracked: body['untracked'] === true,
    text: str(body['text'], MAX_DIFF_TEXT),
    lines: count(body['lines']) ?? 0,
    truncated: body['truncated'] === true,
  };
}

function parsePr(raw: unknown): GitPr | string {
  if (!isRecord(raw)) return 'a pull request is not an object';
  const number = count(raw['number']);
  if (number === null || !Number.isInteger(number) || number < 1) return 'a pull request has no positive integer `number`';
  return {
    number,
    title: str(raw['title'], 1_000),
    author: text(raw['author'], 200),
    state: str(raw['state'], 40),
    draft: raw['draft'] === true,
    head: text(raw['head'], 500),
    base: text(raw['base'], 500),
    created_at: text(raw['created_at'], 80),
    updated_at: text(raw['updated_at'], 80),
    url: str(raw['url'], 2_000),
    body: str(raw['body'], MAX_PR_BODY),
  };
}

export function parseGitPrs(body: Record<string, unknown>): GitPrs | string {
  const base = availability(body);
  if (typeof base === 'string') return base;
  const prs = rows(body['prs'], 'prs', MAX_ROWS, parsePr);
  if (typeof prs === 'string') return prs;
  const source = body['source'];
  return {
    ...base,
    source: source === 'integration' || source === 'gh' ? source : null,
    repository: text(body['repository'], 500),
    host: text(body['host'], 253),
    prs,
    truncated: body['truncated'] === true,
  };
}

function isCleanupKind<T extends string>(value: unknown, allowed: readonly T[]): value is T {
  return typeof value === 'string' && (allowed as readonly string[]).includes(value);
}

function parseCleanupBranch(raw: unknown): GitCleanupBranch | string {
  if (!isRecord(raw) || typeof raw['name'] !== 'string' || raw['name'] === '') return 'a cleanup branch has no string `name`';
  if (!isCleanupKind(raw['reason'], ['merged', 'pr_merged'] as const)) return 'a cleanup branch has an unknown `reason`';
  return { name: raw['name'].slice(0, 500), sha: str(raw['sha'], 80), committed_at: text(raw['committed_at'], 80), reason: raw['reason'], pr: count(raw['pr']), worktree: text(raw['worktree'], 4096) };
}

function parseCleanupWorktree(raw: unknown): GitCleanupWorktree | string {
  if (!isRecord(raw) || typeof raw['path'] !== 'string' || raw['path'] === '') return 'a cleanup worktree has no string `path`';
  if (!isCleanupKind(raw['reason'], ['prunable', 'stale'] as const)) return 'a cleanup worktree has an unknown `reason`';
  const ignored = optionalStrings(raw['ignored_files'], 'ignored_files', 10);
  if (typeof ignored === 'string') return ignored;
  const nested = optionalStrings(raw['ignored_nested_repos'], 'ignored_nested_repos', 10);
  if (typeof nested === 'string') return nested;
  const ignoredCount = raw['ignored_count'];
  if (ignoredCount !== undefined && (typeof ignoredCount !== 'number' || !Number.isInteger(ignoredCount) || ignoredCount < 0)) return 'a cleanup worktree has a malformed `ignored_count`';
  const truncated = raw['ignored_truncated'];
  if (truncated !== undefined && typeof truncated !== 'boolean') return 'a cleanup worktree has a malformed `ignored_truncated`';
  return {
    path: raw['path'],
    display_path: str(raw['display_path']) || raw['path'],
    branch: text(raw['branch'], 500),
    reason: raw['reason'],
    pr: count(raw['pr']),
    keeps_branch: raw['keeps_branch'] === true,
    ...(ignored === undefined ? {} : { ignored_files: ignored }),
    ...(ignoredCount === undefined ? {} : { ignored_count: ignoredCount }),
    ...(truncated === undefined ? {} : { ignored_truncated: truncated }),
    ...(nested === undefined ? {} : { ignored_nested_repos: nested }),
  };
}

/** A list of strings that is absent (undefined) or well formed; anything else is a parse error naming the field. */
function optionalStrings(raw: unknown, key: string, max: number): string[] | string | undefined {
  if (raw === undefined) return undefined;
  if (!Array.isArray(raw) || !raw.every((entry) => typeof entry === 'string')) return `a cleanup worktree has a malformed \`${key}\``;
  return raw.filter((entry) => entry !== '').slice(0, max).map((entry) => entry.slice(0, 500));
}

function parseCleanupWorktreeStatus(raw: unknown): GitCleanupWorktreeStatus | string {
  if (!isRecord(raw) || typeof raw['path'] !== 'string' || raw['path'] === '') return 'a worktree status has no string `path`';
  const merged = isCleanupKind(raw['merged'], ['merged', 'pr_merged'] as const) ? raw['merged'] : null;
  return {
    path: raw['path'],
    display_path: str(raw['display_path']) || raw['path'],
    branch: text(raw['branch'], 500),
    merged,
    pr: count(raw['pr']),
    eligible: raw['eligible'] === true,
    reason: text(raw['reason'], 200),
    detail: text(raw['detail']),
  };
}

function parseCleanupRemoteBranch(raw: unknown): GitCleanupRemoteBranch | string {
  if (!isRecord(raw) || typeof raw['name'] !== 'string' || raw['name'] === '') return 'a remote cleanup branch has no string `name`';
  return { name: raw['name'].slice(0, 500), sha: str(raw['sha'], 80), pr: count(raw['pr']), deletable: raw['deletable'] === true, reason: text(raw['reason'], 200) };
}

function parseCleanupSkipped(raw: unknown): GitCleanupSkipped | string {
  if (!isRecord(raw) || typeof raw['name'] !== 'string') return 'a skipped item has no string `name`';
  if (!isCleanupKind(raw['kind'], ['branch', 'worktree'] as const)) return 'a skipped item has an unknown `kind`';
  const reason = str(raw['reason'], 200);
  const detail = text(raw['detail']);
  return { kind: raw['kind'], name: raw['name'].slice(0, 500), reason, detail };
}

function parseCleanupResult(raw: unknown): GitCleanupResult | string {
  if (!isRecord(raw) || typeof raw['name'] !== 'string') return 'a cleanup result has no string `name`';
  if (!isCleanupKind(raw['kind'], ['branch', 'worktree', 'remote'] as const)) return 'a cleanup result has an unknown `kind`';
  if (!isCleanupKind(raw['status'], ['done', 'skipped', 'failed'] as const)) return 'a cleanup result has an unknown `status`';
  return { kind: raw['kind'], name: raw['name'].slice(0, 500), status: raw['status'], reason: text(raw['reason'], 200), detail: text(raw['detail']) };
}

export function parseGitCleanup(body: Record<string, unknown>): GitCleanup | string {
  const base = availability(body);
  if (typeof base === 'string') return base;
  const branches = rows(body['branches'], 'branches', MAX_ROWS, parseCleanupBranch);
  if (typeof branches === 'string') return branches;
  const worktrees = rows(body['worktrees'], 'worktrees', MAX_WORKTREES, parseCleanupWorktree);
  if (typeof worktrees === 'string') return worktrees;
  // Advisory: a malformed row is dropped, a malformed field is ignored, and neither fails the preview.
  const worktreeStatus = Array.isArray(body['worktree_status'])
    ? (body['worktree_status'] as unknown[]).slice(0, MAX_WORKTREES).map(parseCleanupWorktreeStatus).filter((row): row is GitCleanupWorktreeStatus => typeof row !== 'string')
    : [];
  const skipped = rows(body['skipped'], 'skipped', MAX_ROWS, parseCleanupSkipped);
  if (typeof skipped === 'string') return skipped;
  const results = rows(body['results'], 'results', MAX_ROWS, parseCleanupResult);
  if (typeof results === 'string') return results;
  const remoteRaw = isRecord(body['remote']) ? body['remote'] : {};
  const remoteBranches = rows(remoteRaw['branches'], 'remote.branches', MAX_ROWS, parseCleanupRemoteBranch);
  if (typeof remoteBranches === 'string') return remoteBranches;
  const digest = body['digest'];
  if (base.available && (typeof digest !== 'string' || !GIT_CLEANUP_DIGEST.test(digest))) return 'no 64-character `digest`';
  const docker = isRecord(body['docker']) ? body['docker'] : {};
  const counts = isRecord(body['counts']) ? body['counts'] : {};
  return {
    ...base,
    applied: body['applied'] === true,
    default_branch: text(body['default_branch'], 500),
    digest: typeof digest === 'string' ? digest : '',
    branches,
    worktrees,
    worktree_status: worktreeStatus,
    remote: {
      integration: remoteRaw['integration'] === true,
      reason: text(remoteRaw['reason'], 200),
      repository: text(remoteRaw['repository'], 500),
      branches: remoteBranches,
    },
    skipped,
    unmerged_old: count(body['unmerged_old']) ?? 0,
    docker: { checked: docker['checked'] === true, reason: text(docker['reason'], 200) },
    idle_days: count(body['idle_days']) ?? 7,
    old_days: count(body['old_days']) ?? 90,
    results,
    counts: { done: count(counts['done']) ?? 0, skipped: count(counts['skipped']) ?? 0, failed: count(counts['failed']) ?? 0 },
  };
}

/**
 * Whether `result` is an older CLI answering "no such `git` subcommand" (argparse `invalid choice`, exit 2, no
 * `reason`): the capability test for the cleanup controls. Any other failure is a real failure, not a missing feature.
 */
export function isUnknownSubcommand(result: OperationResult<unknown>): boolean {
  return !result.ok && result.kind === 'usage' && result.reason === undefined && /invalid choice/i.test(result.message);
}

// ── operations ────────────────────────────────────────────────────────────────

function refused<T>(command: string, message: string): Promise<OperationResult<T>> {
  return Promise.resolve({ ok: false, kind: 'refused', message, exitCode: null, command: `devteam git ${command}`, durationMs: 0 });
}

/** `devteam git worktrees --path <root>`. */
export function gitWorktrees(context: CliContext, root: string): Promise<OperationResult<GitWorktrees>> {
  return run({ ...context, timeoutMs: GIT_WORKTREES_TIMEOUT_MS }, ['git', 'worktrees', '--path', root], parseGitWorktrees);
}

/** `devteam git status --path <root> --worktree <worktree>`. */
export function gitStatus(context: CliContext, root: string, worktree: string): Promise<OperationResult<GitStatus>> {
  return run(context, ['git', 'status', '--path', root, '--worktree', worktree], parseGitStatus);
}

/** `devteam git branches --path <root> --worktree <worktree>`. */
export function gitBranches(context: CliContext, root: string, worktree: string): Promise<OperationResult<GitBranches>> {
  return run(context, ['git', 'branches', '--path', root, '--worktree', worktree], parseGitBranches);
}

/** `devteam git log --path <root> --worktree <w> [--ref r] [--tip t] --skip n --limit 50 [--query=q]`. */
export function gitLog(context: CliContext, root: string, worktree: string, request: GitLogRequest): Promise<OperationResult<GitLogPage>> {
  if (!Number.isInteger(request.skip) || request.skip < 0 || request.skip > 10_000_000) return refused('log', 'A log offset is a non-negative whole number.');
  const args = ['git', 'log', '--path', root, '--worktree', worktree];
  if (request.ref !== undefined) args.push('--ref', request.ref);
  if (request.tip !== undefined) args.push('--tip', request.tip);
  args.push('--skip', String(request.skip), '--limit', String(GIT_LOG_PAGE));
  if (request.query !== undefined) args.push(`--query=${request.query}`);
  return run({ ...context, timeoutMs: GIT_LOG_TIMEOUT_MS }, args, parseGitLog);
}

/** `devteam git commit --path <root> --sha <sha>`. */
export function gitCommit(context: CliContext, root: string, sha: string): Promise<OperationResult<GitCommitDetail>> {
  return run(context, ['git', 'commit', '--path', root, '--sha', sha], parseGitCommit);
}

/** `devteam git diff --path <root> --worktree <w> (--sha <sha> | --staged | --unstaged) --file=<file>`. */
export function gitDiff(
  context: CliContext,
  root: string,
  worktree: string,
  target: GitDiffTarget,
  file: string,
): Promise<OperationResult<GitDiff>> {
  const mode = target.kind === 'commit' ? ['--sha', target.sha] : [target.kind === 'staged' ? '--staged' : '--unstaged'];
  return run(context, ['git', 'diff', '--path', root, '--worktree', worktree, ...mode, `--file=${file}`], parseGitDiff);
}

/** `devteam git prs --path <root> --state <state>`. */
export function gitPrs(context: CliContext, root: string, state: GitPrState): Promise<OperationResult<GitPrs>> {
  return run({ ...context, timeoutMs: GIT_PRS_TIMEOUT_MS }, ['git', 'prs', '--path', root, '--state', state], parseGitPrs);
}

/** `devteam git cleanup --path <root>`: the preview. Deletes nothing; `supported: false` is a CLI without the leaf. */
export async function gitCleanupPreview(context: CliContext, root: string): Promise<OperationResult<GitCleanupPreviewAnswer>> {
  const result = await run({ ...context, timeoutMs: GIT_CLEANUP_PREVIEW_TIMEOUT_MS }, ['git', 'cleanup', '--path', root], parseGitCleanup);
  if (result.ok) return { ...result, data: { supported: true, cleanup: result.data } };
  if (isUnknownSubcommand(result)) {
    return { ok: true, outcome: 'success', data: { supported: false }, command: result.command, durationMs: result.durationMs };
  }
  return result;
}

/**
 * `devteam git cleanup --apply --path <root> --digest <d> [--branch b]… [--worktree w]… [--remote r]…`. `--apply` is the
 * third word, as the CLI's literal-line check requires. The values were checked against the last preview in `main/gitIpc.ts`.
 */
export function gitCleanupApply(context: CliContext, root: string, selection: GitCleanupSelection): Promise<OperationResult<GitCleanup>> {
  if (!GIT_CLEANUP_DIGEST.test(selection.digest)) return refused('cleanup', 'a cleanup is applied with the digest of its preview');
  if (selection.branches.length + selection.worktrees.length + selection.remote.length === 0) return refused('cleanup', 'nothing is selected');
  return run(
    { ...context, timeoutMs: GATED_TIMEOUT_MS },
    [
      'git',
      'cleanup',
      '--apply',
      '--path',
      root,
      '--digest',
      selection.digest,
      ...selection.branches.flatMap((name) => ['--branch', name]),
      ...selection.worktrees.flatMap((path) => ['--worktree', path]),
      ...selection.remote.flatMap((name) => ['--remote', name]),
    ],
    parseGitCleanup,
  );
}
