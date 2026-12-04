/**
 * The IPC channels for the per-project "Git" tab. Everything here is a read except `git:cleanupApply` (ADR-0084), which
 * deletes stale branches and worktrees and runs only from a focused window, with the digest, names and paths of the last
 * `git:cleanupPreview` body of that project, and only after the user answers a native dialog that main owns and
 * lists the selection in; every refusal is logged.
 *
 * The renderer names a registered project id and nothing else about where to act: the folder is resolved
 * here from the registry (`resolveProject`), never taken from the renderer. Every other value is checked
 * against what this process last received from the CLI for that project: a worktree path must be in the last
 * `worktrees` body (one reload on a miss, then a refusal), a ref in the last `branches`, a diff path in the
 * file list of that commit or of the last `status`, a pull request number in the last `prs`. A sha must be a
 * full hex object name and a search query 1-200 characters without control characters. The CLI repeats the
 * same checks; this is the first line, not the only one.
 *
 * `createGitHandlers` holds the logic with every side effect injected, so the tests drive it without
 * Electron; `registerGitIpc` only binds it to the channels.
 */

import { BrowserWindow, dialog, shell, type NativeImage } from 'electron';

import { englishTranslator, mainTranslator } from './mainTranslator.js';
import type { Translate } from '../shared/i18n/index.js';

import {
  GIT_PR_STATES,
  GIT_QUERY_MAX,
  GIT_SHA,
  gitBranches,
  gitCleanupApply,
  gitCleanupPreview,
  GIT_CLEANUP_DIGEST,
  gitCommit,
  gitDiff,
  gitLog,
  gitPrs,
  gitStatus,
  gitWorktrees,
} from '../cli/gitOperations.js';
import type { CliContext } from '../cli/operations.js';
import { listed, plain, type MessageBoxSpec } from './dockerIpc.js';
import { createLinkRateLimiter, validateTrackerLink } from './security.js';
import {
  CHANNELS,
  type GitBranches,
  type GitCleanup,
  type GitCleanupWorktree,
  type GitCleanupPreviewAnswer,
  type GitCleanupSelection,
  type GitCommitDetail,
  type GitDiff,
  type GitDiffTarget,
  type GitLogPage,
  type GitLogRequest,
  type GitOpenPrAnswer,
  type GitPrs,
  type GitStatus,
  type GitWorktrees,
  type OperationResult,
} from '../shared/api.js';

type Failure = Extract<OperationResult<never>, { ok: false }>;

function noCli(t: Translate): Failure {
  return {
    ok: false,
    kind: 'unavailable',
    message: t('dialog.cliMissing'),
    hint: t('dialog.cliMissingHint'),
    exitCode: null,
    command: 'devteam',
    durationMs: 0,
  };
}

function refusal(command: string, message: string, reason?: string): Failure {
  return {
    ok: false,
    kind: 'refused',
    message,
    ...(reason !== undefined ? { reason } : {}),
    exitCode: null,
    command: `devteam git ${command}`,
    durationMs: 0,
  };
}

const MAX_PATH = 4_096;
const MAX_REF = 500;
const MAX_SKIP = 10_000_000;
/** Commit file lists kept per project; the oldest are dropped first. */
const MAX_COMMITS_KEPT = 200;
/** Worktrees whose branches and status are kept per project. */
const MAX_WORKTREES_KEPT = 100;

// eslint-disable-next-line no-control-regex -- the point is to refuse control characters
const CONTROL = /[\u0000-\u001f\u007f-\u009f]/;

// ── pure rules ────────────────────────────────────────────────────────────────

/** A bounded string without NUL, or `null`. */
function plainString(raw: unknown, max: number): string | null {
  return typeof raw === 'string' && raw !== '' && raw.length <= max && !raw.includes('\0') ? raw : null;
}

/** The query as the CLI will see it (trimmed), or `null` when it is not 1-200 characters without control characters. */
export function normalizeQuery(raw: unknown): string | null {
  if (typeof raw !== 'string') return null;
  const trimmed = raw.trim();
  return trimmed.length >= 1 && trimmed.length <= GIT_QUERY_MAX && !CONTROL.test(trimmed) ? trimmed : null;
}

/** A full 40- or 64-character lowercase hex object name, or `null`. */
export function validSha(raw: unknown): string | null {
  return typeof raw === 'string' && GIT_SHA.test(raw) ? raw : null;
}

/** The names a `--ref` may be: local branches as listed, remote branches as `<remote>/<name>`. */
export function knownRefs(branches: GitBranches): ReadonlySet<string> {
  return new Set([...branches.local.map((branch) => branch.name), ...branches.remote.map((branch) => `${branch.remote}/${branch.name}`)]);
}

/**
 * The paths a staged or unstaged diff may name, from a status body: exactly the lists `devteam git diff`
 * searches. Staged is the staged list alone; unstaged is the unstaged, conflicted and untracked lists.
 */
export function diffablePaths(status: GitStatus, kind: 'staged' | 'unstaged'): ReadonlySet<string> {
  const lists = kind === 'staged' ? [status.staged] : [status.unstaged, status.untracked, status.conflicted];
  return new Set(lists.flatMap((list) => list.map((file) => file.path)));
}

/** The URL, number and host the last `prs` body offers for pull request `number`, or `null`. */
export function prLinkFor(prs: GitPrs | undefined, number: unknown): { url: string; number: number; host: string; repository: string } | null {
  if (prs === undefined || !prs.available || prs.repository === null || prs.host === null) return null;
  if (typeof number !== 'number' || !Number.isInteger(number) || number < 1) return null;
  const entry = prs.prs.find((pr) => pr.number === number);
  if (entry === undefined) return null;
  return { url: entry.url, number, host: prs.host, repository: prs.repository };
}

const MAX_SELECTED = 2_000;

/** A list of distinct bounded strings, or `null`. */
function stringList(raw: unknown): string[] | null {
  if (!Array.isArray(raw) || raw.length > MAX_SELECTED) return null;
  const out: string[] = [];
  for (const entry of raw as unknown[]) {
    const value = plainString(entry, MAX_PATH);
    if (value === null || out.includes(value)) return null;
    out.push(value);
  }
  return out;
}

/**
 * The selection `git:cleanupApply` may run, or the reason it may not: the digest is the last preview's, every name and
 * path is one that preview listed (a remote branch only when it was deletable), something is selected, and the
 * prunable worktrees are all in or all out because `git worktree prune` cannot take one of them alone.
 */
export function cleanupSelectionProblem(preview: GitCleanup | undefined, raw: unknown): { selection: GitCleanupSelection } | { problem: string } {
  if (preview === undefined || !preview.available) return { problem: 'no preview of this project' };
  if (raw === null || typeof raw !== 'object' || Array.isArray(raw)) return { problem: 'selection is not an object' };
  const given = raw as Partial<Record<keyof GitCleanupSelection, unknown>>;
  if (typeof given.digest !== 'string' || !GIT_CLEANUP_DIGEST.test(given.digest)) return { problem: 'digest is not a 64-character digest' };
  if (given.digest !== preview.digest) return { problem: 'digest is not the last preview\'s' };
  const branches = stringList(given.branches);
  const worktrees = stringList(given.worktrees);
  const remote = stringList(given.remote);
  if (branches === null || worktrees === null || remote === null) return { problem: 'a selection list is malformed' };
  if (branches.length + worktrees.length + remote.length === 0) return { problem: 'nothing selected' };
  const listedBranches = new Set(preview.branches.map((branch) => branch.name));
  if (!branches.every((name) => listedBranches.has(name))) return { problem: 'a branch is not in the last preview' };
  const listedWorktrees = new Set(preview.worktrees.map((worktree) => worktree.path));
  if (!worktrees.every((path) => listedWorktrees.has(path))) return { problem: 'a worktree is not in the last preview' };
  // A branch checked out in a linked worktree can only go with it.
  const unlinked = preview.branches.find((branch) => branches.includes(branch.name) && branch.worktree != null && !worktrees.includes(branch.worktree));
  if (unlinked !== undefined) return { problem: 'a branch is checked out in a worktree that is not selected' };
  const deletable = new Set(preview.remote.branches.filter((branch) => branch.deletable).map((branch) => branch.name));
  if (preview.remote.integration !== true && remote.length > 0) return { problem: 'remote branches are read-only for this project' };
  if (!remote.every((name) => deletable.has(name))) return { problem: 'a remote branch is not deletable in the last preview' };
  const prunable = preview.worktrees.filter((worktree) => worktree.reason === 'prunable').map((worktree) => worktree.path);
  const pickedPrunable = prunable.filter((path) => worktrees.includes(path));
  if (pickedPrunable.length > 0 && pickedPrunable.length !== prunable.length) return { problem: 'prunable worktrees are removed together' };
  return { selection: { digest: given.digest, branches, worktrees, remote } };
}

/** What deleting a worktree destroys beyond its tracked files, read from the preview main parsed itself. */
function worktreeImpact(worktree: GitCleanupWorktree | undefined, branches: readonly string[], t: Translate): string {
  if (worktree === undefined) return '';
  const notes: string[] = [];
  const files = worktree.ignored_files ?? [];
  const count = worktree.ignored_count ?? 0;
  if (files.length > 0) {
    notes.push(t('dialog.git.impact.ignoredExamples', { count: count > files.length ? count : files.length, examples: files.slice(0, 3).join(', ') }));
  } else if (worktree.ignored_truncated === true) notes.push(t('dialog.git.impact.ignoredUnlisted'));
  else if (count > 0) notes.push(t('dialog.git.impact.ignored', { count }));
  const nested = worktree.ignored_nested_repos ?? [];
  if (nested.length > 0) notes.push(t('dialog.git.impact.nested', { repos: nested.slice(0, 3).join(', ') }));
  if (branches.length > 0) notes.push(t('dialog.git.impact.branch', { branches: branches.join(', ') }));
  return notes.length === 0 ? '' : ` (${notes.join('; ')})`;
}

/** The cleanup dialog: exactly the local branches, remote branches and worktrees the confirmed selection will remove. */
export function cleanupDialog(selection: GitCleanupSelection, preview?: GitCleanup, t: Translate = englishTranslator): MessageBoxSpec {
  const total = selection.branches.length + selection.remote.length + selection.worktrees.length;
  const parts: string[] = [];
  if (selection.branches.length > 0) {
    parts.push(t('dialog.git.cleanup.local', { count: selection.branches.length, list: listed(selection.branches, 10, t) }));
  }
  if (selection.remote.length > 0) {
    parts.push(t('dialog.git.cleanup.remote', { count: selection.remote.length, list: listed(selection.remote, 10, t) }));
  }
  if (selection.worktrees.length > 0) {
    const lines = selection.worktrees.map((path) => {
      const entry = preview?.worktrees.find((worktree) => worktree.path === path);
      const linked = preview?.branches.filter((branch) => branch.worktree === path && selection.branches.includes(branch.name)).map((branch) => branch.name) ?? [];
      return `${plain(path)}${worktreeImpact(entry, linked, t)}`;
    });
    const generic = preview === undefined ? `\n\n${t('dialog.git.cleanup.ignoredWarning')}` : '';
    parts.push(t('dialog.git.cleanup.worktrees', { count: selection.worktrees.length, list: `${listed(lines, 10, t)}${generic}` }));
  }
  return {
    type: 'warning',
    title: t('dialog.git.cleanup.title'),
    message: t('dialog.git.cleanup.message', { count: total }),
    detail: `${parts.join('\n\n')}\n\n${t('dialog.git.cleanup.final')}`,
    buttons: [t('dialog.git.cleanup.confirm'), t('dialog.cancel')],
    defaultId: 1,
    cancelId: 1,
  };
}

// ── handlers ──────────────────────────────────────────────────────────────────

export interface GitIpcDeps {
  readonly context: () => Promise<CliContext | null>;
  /** The registry's folder for a project id, or the refusal; never a renderer-supplied path. */
  readonly resolveProject: (projectId: string) => Promise<{ readonly path: string } | OperationResult<never>>;
  readonly openExternal: (url: string) => Promise<void>;
  /** Whether one of this app's windows has focus: a link opens only on a user gesture in the app. */
  readonly appWindowFocused: () => boolean;
  /** A native message box; resolves to the index of the button pressed. */
  readonly showMessageBox: (spec: MessageBoxSpec) => Promise<{ readonly response: number }>;
  readonly now?: () => number;
  readonly log?: (message: string) => void;
}

export interface GitHandlers {
  readonly worktrees: (projectId: unknown) => Promise<OperationResult<GitWorktrees>>;
  readonly status: (projectId: unknown, worktree: unknown) => Promise<OperationResult<GitStatus>>;
  readonly branches: (projectId: unknown, worktree: unknown) => Promise<OperationResult<GitBranches>>;
  readonly log: (projectId: unknown, worktree: unknown, request: unknown) => Promise<OperationResult<GitLogPage>>;
  readonly commit: (projectId: unknown, sha: unknown) => Promise<OperationResult<GitCommitDetail>>;
  readonly diff: (projectId: unknown, worktree: unknown, target: unknown, path: unknown) => Promise<OperationResult<GitDiff>>;
  readonly prs: (projectId: unknown, state: unknown) => Promise<OperationResult<GitPrs>>;
  readonly openPr: (projectId: unknown, number: unknown) => Promise<GitOpenPrAnswer>;
  readonly cleanupPreview: (projectId: unknown) => Promise<OperationResult<GitCleanupPreviewAnswer>>;
  readonly cleanupApply: (projectId: unknown, selection: unknown) => Promise<OperationResult<GitCleanup>>;
}

interface ProjectMemory {
  worktrees?: GitWorktrees;
  /** Keyed by worktree path. */
  readonly branches: Map<string, GitBranches>;
  /** Keyed by worktree path. */
  readonly status: Map<string, GitStatus>;
  /** Keyed by sha: the paths of that commit's last file list. Insertion order is the eviction order. */
  readonly commits: Map<string, ReadonlySet<string>>;
  prs?: GitPrs;
  /** The last cleanup preview body: what `git:cleanupApply` is checked against. Cleared by an apply. */
  cleanup?: GitCleanup | undefined;
  /** The last parsed previews by digest (newest last), so a dialog is worded from what main parsed, never from the renderer. */
  previews?: Map<string, GitCleanup>;
}

function remember<K, V>(map: Map<K, V>, key: K, value: V, max: number): void {
  map.delete(key);
  map.set(key, value);
  while (map.size > max) {
    const oldest = map.keys().next();
    if (oldest.done === true) break;
    map.delete(oldest.value);
  }
}

export function createGitHandlers(deps: GitIpcDeps): GitHandlers {
  const memory = new Map<string, ProjectMemory>();
  const mayOpen = createLinkRateLimiter(deps.now ?? Date.now);
  /** Projects with a cleanup apply in flight. */
  const cleaning = new Set<string>();

  function of(id: string): ProjectMemory {
    let found = memory.get(id);
    if (found === undefined) {
      found = { branches: new Map(), status: new Map(), commits: new Map() };
      memory.set(id, found);
    }
    return found;
  }

  async function target(projectId: unknown, command: string): Promise<{ id: string; ctx: CliContext; root: string } | Failure> {
    if (typeof projectId !== 'string' || projectId === '' || projectId.length > 128) {
      return refusal(command, (await mainTranslator())('dialog.argumentRefused', { command: `devteam git ${command}` }));
    }
    const resolved = await deps.resolveProject(projectId);
    if (!('path' in resolved)) return resolved.ok ? noCli(await mainTranslator()) : resolved;
    const ctx = await deps.context();
    if (ctx === null) return noCli(await mainTranslator());
    return { id: projectId, ctx, root: resolved.path };
  }

  type Found = { id: string; ctx: CliContext; root: string };

  async function loadWorktrees(found: Found): Promise<OperationResult<GitWorktrees>> {
    const result = await gitWorktrees(found.ctx, found.root);
    if (result.ok && result.data.available) of(found.id).worktrees = result.data;
    return result;
  }

  /** The listed, non-prunable worktree path for `raw`; one reload on a miss. */
  async function worktreePath(found: Found, raw: unknown, command: string): Promise<string | Failure> {
    const wanted = plainString(raw, MAX_PATH);
    if (wanted === null) return refusal(command, (await mainTranslator())('dialog.git.worktreeArgument', { command: `devteam git ${command}` }));
    const listed = (): boolean =>
      of(found.id).worktrees?.worktrees.some((entry) => entry.path === wanted && !entry.prunable) === true;
    if (listed()) return wanted;
    const reloaded = await loadWorktrees(found);
    if (!reloaded.ok) return reloaded;
    if (listed()) return wanted;
    return refusal(command, (await mainTranslator())('dialog.git.notWorktree'), 'unknown_worktree');
  }

  return {
    async worktrees(projectId) {
      const found = await target(projectId, 'worktrees');
      if ('ok' in found) return found;
      return loadWorktrees(found);
    },

    async status(projectId, worktree) {
      const found = await target(projectId, 'status');
      if ('ok' in found) return found;
      const path = await worktreePath(found, worktree, 'status');
      if (typeof path !== 'string') return path;
      const result = await gitStatus(found.ctx, found.root, path);
      if (result.ok && result.data.available) remember(of(found.id).status, path, result.data, MAX_WORKTREES_KEPT);
      return result;
    },

    async branches(projectId, worktree) {
      const found = await target(projectId, 'branches');
      if ('ok' in found) return found;
      const path = await worktreePath(found, worktree, 'branches');
      if (typeof path !== 'string') return path;
      const result = await gitBranches(found.ctx, found.root, path);
      if (result.ok) remember(of(found.id).branches, path, result.data, MAX_WORKTREES_KEPT);
      return result;
    },

    async log(projectId, worktree, request) {
      const found = await target(projectId, 'log');
      if ('ok' in found) return found;
      const path = await worktreePath(found, worktree, 'log');
      if (typeof path !== 'string') return path;
      const t = await mainTranslator();
      if (request === null || typeof request !== 'object' || Array.isArray(request)) {
        return refusal('log', t('dialog.argumentRefused', { command: 'devteam git log' }));
      }
      const raw = request as Partial<Record<keyof GitLogRequest, unknown>>;
      const skip = raw.skip;
      if (typeof skip !== 'number' || !Number.isInteger(skip) || skip < 0 || skip > MAX_SKIP) {
        return refusal('log', t('dialog.git.logOffset'));
      }
      const checked: { ref?: string; tip?: string; skip: number; query?: string } = { skip };
      if (raw.ref !== undefined) {
        const ref = plainString(raw.ref, MAX_REF);
        const branches = of(found.id).branches.get(path);
        if (ref === null) return refusal('log', t('dialog.git.notBranchName'));
        if (branches === undefined) return refusal('log', t('dialog.git.branchesNotRead'), 'unknown_ref');
        if (!knownRefs(branches).has(ref)) return refusal('log', t('dialog.git.notBranch'), 'unknown_ref');
        checked.ref = ref;
      }
      if (raw.tip !== undefined) {
        const tip = validSha(raw.tip);
        if (tip === null) return refusal('log', t('dialog.git.tipHash'));
        checked.tip = tip;
      }
      if (raw.query !== undefined) {
        const query = normalizeQuery(raw.query);
        if (query === null) return refusal('log', t('dialog.git.search', { max: GIT_QUERY_MAX }));
        checked.query = query;
      }
      return gitLog(found.ctx, found.root, path, checked);
    },

    async commit(projectId, sha) {
      const found = await target(projectId, 'commit');
      if ('ok' in found) return found;
      const checked = validSha(sha);
      if (checked === null) return refusal('commit', (await mainTranslator())('dialog.git.commitHash'));
      const result = await gitCommit(found.ctx, found.root, checked);
      if (result.ok) {
        remember(of(found.id).commits, checked, new Set(result.data.files.map((file) => file.path)), MAX_COMMITS_KEPT);
      }
      return result;
    },

    async diff(projectId, worktree, targetRaw, path) {
      const found = await target(projectId, 'diff');
      if ('ok' in found) return found;
      const t = await mainTranslator();
      const file = plainString(path, MAX_PATH);
      if (file === null) return refusal('diff', t('dialog.git.notFilePath'));
      if (targetRaw === null || typeof targetRaw !== 'object' || Array.isArray(targetRaw)) {
        return refusal('diff', t('dialog.argumentRefused', { command: 'devteam git diff' }));
      }
      const raw = targetRaw as { kind?: unknown; sha?: unknown };
      const worktreeOrFailure = await worktreePath(found, worktree, 'diff');
      if (typeof worktreeOrFailure !== 'string') return worktreeOrFailure;
      let diffTarget: GitDiffTarget;
      if (raw.kind === 'commit') {
        const sha = validSha(raw.sha);
        if (sha === null) return refusal('diff', t('dialog.git.commitHash'));
        const files = of(found.id).commits.get(sha);
        if (files === undefined) return refusal('diff', t('dialog.git.openCommitFirst'), 'unknown_file');
        if (!files.has(file)) return refusal('diff', t('dialog.git.notInCommit'), 'unknown_file');
        diffTarget = { kind: 'commit', sha };
      } else if (raw.kind === 'staged' || raw.kind === 'unstaged') {
        const status = of(found.id).status.get(worktreeOrFailure);
        if (status === undefined) return refusal('diff', t('dialog.git.changesNotRead'), 'unknown_file');
        if (!diffablePaths(status, raw.kind).has(file)) return refusal('diff', t('dialog.git.notInChanges'), 'unknown_file');
        diffTarget = { kind: raw.kind };
      } else {
        return refusal('diff', t('dialog.argumentRefused', { command: 'devteam git diff' }));
      }
      return gitDiff(found.ctx, found.root, worktreeOrFailure, diffTarget, file);
    },

    async prs(projectId, state) {
      const found = await target(projectId, 'prs');
      if ('ok' in found) return found;
      if (typeof state !== 'string' || !(GIT_PR_STATES as readonly string[]).includes(state)) {
        return refusal('prs', (await mainTranslator())('dialog.git.prState'));
      }
      const result = await gitPrs(found.ctx, found.root, state as (typeof GIT_PR_STATES)[number]);
      if (result.ok) of(found.id).prs = result.data;
      return result;
    },

    async cleanupPreview(projectId) {
      const found = await target(projectId, 'cleanup');
      if ('ok' in found) return found;
      const result = await gitCleanupPreview(found.ctx, found.root);
      if (result.ok && result.data.supported && result.data.cleanup.available) {
        const memo = of(found.id);
        memo.cleanup = result.data.cleanup;
        memo.previews ??= new Map();
        remember(memo.previews, result.data.cleanup.digest, result.data.cleanup, 3);
      }
      else if (result.ok) of(found.id).cleanup = undefined;
      return result;
    },

    async cleanupApply(projectId, selection) {
      const t = await mainTranslator();
      const refuse = (why: string): Failure => {
        deps.log?.(`git cleanup refused: ${why}`);
        return refusal('cleanup', t('dialog.git.cleanupNotRun'), 'cleanup_refused');
      };
      if (!deps.appWindowFocused()) return refuse('app window not focused');
      const found = await target(projectId, 'cleanup');
      if ('ok' in found) return refuse('unknown project');
      const checked = cleanupSelectionProblem(memory.get(found.id)?.cleanup, selection);
      if ('problem' in checked) return refuse(checked.problem);
      if (cleaning.has(found.id)) return refuse('a cleanup is already running');
      cleaning.add(found.id);
      try {
        // Main owns the question: only the affirmative button of this dialog runs the cleanup.
        if ((await deps.showMessageBox(cleanupDialog(checked.selection, of(found.id).previews?.get(checked.selection.digest), t))).response !== 0) return refuse('declined in the confirmation dialog');
        const result = await gitCleanupApply(found.ctx, found.root, checked.selection);
        // The digest names a preview that no longer holds, whatever the answer was.
        of(found.id).cleanup = undefined;
        of(found.id).previews?.delete(checked.selection.digest);
        deps.log?.(`git cleanup applied: ${result.ok ? `${result.data.counts.done} done, ${result.data.counts.failed} failed` : 'refused by the CLI'}`);
        return result;
      } finally {
        cleaning.delete(found.id);
      }
    },

    async openPr(projectId, number) {
      const t = await mainTranslator();
      const refuse = (why: string): GitOpenPrAnswer => {
        deps.log?.(`git pr link refused: ${why}`);
        return { ok: false, message: t('dialog.linkRefused') };
      };
      if (!deps.appWindowFocused()) return refuse('app window not focused');
      const found = await target(projectId, 'prs');
      if ('ok' in found) return refuse('unknown project');
      const offered = prLinkFor(memory.get(found.id)?.prs, number);
      if (offered === null) return refuse('no such pull request in the last list');
      const verdict = validateTrackerLink({
        url: offered.url,
        kind: 'github_pr',
        identity: String(offered.number),
        linkHosts: [{ host: offered.host, kinds: ['github_pr'] }],
      });
      if (!verdict.ok) return refuse(`github_pr: ${verdict.reason}`);
      if (verdict.path.toLowerCase() !== `/${offered.repository}/pull/${offered.number}`.toLowerCase()) {
        return refuse('github_pr: path is not this repository');
      }
      if (!mayOpen()) {
        deps.log?.('git pr link refused: rate limited');
        return { ok: false, message: t('dialog.linkRateLimited') };
      }
      try {
        await deps.openExternal(verdict.canonical);
        deps.log?.(`git pr link opened: github_pr on ${verdict.host}`);
        return { ok: true };
      } catch {
        return { ok: false, message: t('dialog.browserFailed') };
      }
    },
  };
}

// ── registration ──────────────────────────────────────────────────────────────

export interface GitRegistration {
  /** The one door to `ipcMain.handle` (`trustedHandler` applied), as `ipc.ts` builds it. */
  readonly handle: (channel: string, listener: (event: never, ...args: unknown[]) => unknown) => void;
  readonly context: () => Promise<CliContext | null>;
  readonly resolveProject: GitIpcDeps['resolveProject'];
  /** Test seams; the defaults are the real Electron window check and stderr. */
  readonly appWindowFocused?: GitIpcDeps['appWindowFocused'];
  readonly dialogIcon?: NativeImage | null | undefined;
  readonly log?: GitIpcDeps['log'];
}

export function registerGitIpc(deps: GitRegistration): GitHandlers {
  const handlers = createGitHandlers({
    context: deps.context,
    resolveProject: deps.resolveProject,
    openExternal: (url) => shell.openExternal(url, { activate: true }),
    showMessageBox: (spec) =>
      dialog.showMessageBox({
        ...(deps.dialogIcon != null ? { icon: deps.dialogIcon } : {}),
        type: spec.type,
        title: spec.title,
        message: spec.message,
        detail: spec.detail,
        buttons: [...spec.buttons],
        defaultId: spec.defaultId,
        cancelId: spec.cancelId,
        noLink: true,
      }),
    appWindowFocused:
      deps.appWindowFocused ??
      (() => {
        const focused = BrowserWindow.getFocusedWindow();
        return focused !== null && !focused.isDestroyed() && BrowserWindow.getAllWindows().includes(focused);
      }),
    log: deps.log ?? ((message) => process.stderr.write(`dev-team-agents: ${message}\n`)),
  });
  deps.handle(CHANNELS.gitWorktrees, (_event, projectId) => handlers.worktrees(projectId));
  deps.handle(CHANNELS.gitStatus, (_event, projectId, worktree) => handlers.status(projectId, worktree));
  deps.handle(CHANNELS.gitBranches, (_event, projectId, worktree) => handlers.branches(projectId, worktree));
  deps.handle(CHANNELS.gitLog, (_event, projectId, worktree, request) => handlers.log(projectId, worktree, request));
  deps.handle(CHANNELS.gitCommit, (_event, projectId, sha) => handlers.commit(projectId, sha));
  deps.handle(CHANNELS.gitDiff, (_event, projectId, worktree, diffTarget, path) => handlers.diff(projectId, worktree, diffTarget, path));
  deps.handle(CHANNELS.gitPrs, (_event, projectId, state) => handlers.prs(projectId, state));
  deps.handle(CHANNELS.gitOpenPr, (_event, projectId, number) => handlers.openPr(projectId, number));
  deps.handle(CHANNELS.gitCleanupPreview, (_event, projectId) => handlers.cleanupPreview(projectId));
  deps.handle(CHANNELS.gitCleanupApply, (_event, projectId, selection) => handlers.cleanupApply(projectId, selection));
  return handlers;
}
