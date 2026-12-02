import type {
  GitBranches,
  GitCleanupWorktreeStatus,
  GitFileChange,
  GitOperation,
  GitPr,
  GitStatus,
  GitWorktree,
} from '../../shared/api.js';

/**
 * Pure presentation rules of the Git tab (docs/development/git-integration-app-tab.md), kept apart from the
 * components so they can be tested alone. Nothing here touches the bridge or the DOM.
 */

/** The U+2212 sign the mockup and every `+a −d` figure use, so a deletion count is not a hyphen. */
export const MINUS = '−';

/** Hash length shown and copied: the CLI's own `short`, never `%h`, which grows when ambiguous. */
export const SHORT_LENGTH = 7;

export function shortSha(sha: string | null): string {
  return sha === null ? '—' : sha.slice(0, SHORT_LENGTH);
}

/** Structural equality of two JSON bodies, to keep the old object (and every memo hanging on it) when a poll changed nothing. */
export function sameJson(a: unknown, b: unknown): boolean {
  if (a === b) return true;
  if (typeof a !== 'object' || typeof b !== 'object' || a === null || b === null) return false;
  if (Array.isArray(a) !== Array.isArray(b)) return false;
  const left = a as Record<string, unknown>;
  const right = b as Record<string, unknown>;
  const keys = Object.keys(left);
  if (keys.length !== Object.keys(right).length) return false;
  return keys.every((key) => Object.prototype.hasOwnProperty.call(right, key) && sameJson(left[key], right[key]));
}

// ── change letters ───────────────────────────────────────────────────────────────

const CHANGE_WORDS: Readonly<Record<string, string>> = {
  A: 'Added',
  M: 'Modified',
  D: 'Deleted',
  R: 'Renamed',
  C: 'Copied',
  T: 'Type changed',
  U: 'Conflicted',
  '?': 'Untracked',
};

export function changeWord(letter: string): string {
  return CHANGE_WORDS[letter] ?? 'Changed';
}

/** `+a` and `−d` for a file, or `null` when git gave no count (binary, untracked, conflicted). */
export function formatStat(file: Pick<GitFileChange, 'additions' | 'deletions'>): { add: string; del: string } | null {
  if (file.additions === null && file.deletions === null) return null;
  return { add: `+${file.additions ?? 0}`, del: `${MINUS}${file.deletions ?? 0}` };
}

/** `4 files · +113 −21` for a commit's file list; the counts skip files git gave none for. */
export function totalsLine(files: readonly GitFileChange[]): string {
  const additions = files.reduce((sum, file) => sum + (file.additions ?? 0), 0);
  const deletions = files.reduce((sum, file) => sum + (file.deletions ?? 0), 0);
  return `${files.length} file${files.length === 1 ? '' : 's'} · +${additions} ${MINUS}${deletions}`;
}

/** The directory part (with its trailing slash) and the file name, so the name can carry the weight. */
export function pathParts(path: string): { dir: string; base: string } {
  const cut = path.lastIndexOf('/');
  return cut < 0 ? { dir: '', base: path } : { dir: path.slice(0, cut + 1), base: path.slice(cut + 1) };
}

/** The accessible name of a file: `old → new` for a rename or copy. */
export function fileLabel(file: Pick<GitFileChange, 'path' | 'orig_path'>): string {
  return file.orig_path !== null ? `${file.orig_path} → ${file.path}` : file.path;
}

// ── time ─────────────────────────────────────────────────────────────────────────

const RELATIVE_UNITS: readonly (readonly [Intl.RelativeTimeFormatUnit, number])[] = [
  ['year', 31_536_000],
  ['month', 2_592_000],
  ['day', 86_400],
  ['hour', 3_600],
  ['minute', 60],
];

/** `2 hr. ago`, `yesterday`, `just now`; `—` for a value that is not a date. */
export function relativeTime(iso: string | null | undefined, now: number = Date.now()): string {
  if (iso === null || iso === undefined) return '—';
  const at = Date.parse(iso);
  if (!Number.isFinite(at)) return '—';
  const seconds = Math.round((at - now) / 1000);
  const magnitude = Math.abs(seconds);
  if (magnitude < 60) return 'just now';
  const [unit, size] = RELATIVE_UNITS.find(([, span]) => magnitude >= span) ?? RELATIVE_UNITS[RELATIVE_UNITS.length - 1]!;
  return new Intl.RelativeTimeFormat(undefined, { numeric: 'auto', style: 'short' }).format(Math.round(seconds / size), unit);
}

const clockFormat = new Intl.DateTimeFormat(undefined, { hour: '2-digit', minute: '2-digit', second: '2-digit' });

/** `12:18:04`, the time of a last good read. */
export function formatClock(at: Date): string {
  return clockFormat.format(at);
}

/** `Nov 30, 2026, 12:18 PM`; `—` for a value that is not a date. */
export function formatDateTime(iso: string | null | undefined): string {
  if (iso === null || iso === undefined) return '—';
  const at = Date.parse(iso);
  if (!Number.isFinite(at)) return '—';
  return new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' }).format(at);
}

// ── worktrees ────────────────────────────────────────────────────────────────────

/** The project folder's name stands for `"."`; every other path is shown as the CLI abbreviated it. */
export function displayPath(path: string, projectName: string): string {
  return path === '.' ? projectName : path;
}

export function worktreeLabel(worktree: Pick<GitWorktree, 'display_path' | 'main'>, projectName: string): string {
  const name = displayPath(worktree.display_path, projectName);
  return worktree.main ? `${name} (main checkout)` : name;
}

/** What the live region says after the viewed worktree changes. */
export function viewingLabel(worktree: Pick<GitWorktree, 'display_path'>, projectName: string): string {
  return `Viewing ${displayPath(worktree.display_path, projectName)}`;
}

/** `↑2 ↓0`, or `null` when there is no upstream to compare with. */
export function trackText(ahead: number | null, behind: number | null): string | null {
  if (ahead === null || behind === null) return null;
  return `↑${ahead} ↓${behind}`;
}

/** What a worktree's working tree is: `null` when it was not checked (the CLI caps the status calls). */
export function workingTreeState(dirtyCount: number | null): 'unchecked' | 'clean' | 'changed' {
  if (dirtyCount === null) return 'unchecked';
  return dirtyCount === 0 ? 'clean' : 'changed';
}

// ── status ───────────────────────────────────────────────────────────────────────

export type ChangeSectionId = 'conflicted' | 'staged' | 'unstaged' | 'untracked';

export interface ChangeSection {
  readonly id: ChangeSectionId;
  readonly title: string;
  readonly note: string;
  readonly files: readonly GitFileChange[];
}

/** Conflicted first when present, then staged, unstaged and untracked; empty sections are left out. */
export function changeSections(status: Pick<GitStatus, 'conflicted' | 'staged' | 'unstaged' | 'untracked'>): readonly ChangeSection[] {
  const count = (n: number) => `${n} file${n === 1 ? '' : 's'}`;
  const all: readonly ChangeSection[] = [
    { id: 'conflicted', title: 'Conflicted', note: 'resolve these before the merge or rebase can continue', files: status.conflicted },
    { id: 'staged', title: 'Staged', note: 'in the index', files: status.staged },
    { id: 'unstaged', title: 'Unstaged', note: 'changed but not staged', files: status.unstaged },
    { id: 'untracked', title: 'Untracked', note: 'not known to git', files: status.untracked },
  ];
  return all.filter((section) => section.files.length > 0).map((section) => ({ ...section, note: `${count(section.files.length)}, ${section.note}` }));
}

/** Files with any change, counting a path once even when it is both staged and unstaged. */
export function changedFileCount(status: Pick<GitStatus, 'conflicted' | 'staged' | 'unstaged' | 'untracked'>): number {
  const paths = new Set<string>();
  for (const list of [status.conflicted, status.staged, status.unstaged, status.untracked]) for (const file of list) paths.add(file.path);
  return paths.size;
}

/** The diff target a status row asks for; conflicted paths are diffed against the working tree. */
export function statusDiffKind(section: ChangeSectionId): 'staged' | 'unstaged' {
  return section === 'staged' ? 'staged' : 'unstaged';
}

export function operationText(operation: GitOperation): string {
  return `A ${operation} is in progress in this worktree`;
}

// ── notices ──────────────────────────────────────────────────────────────────────

export interface Notice {
  readonly title: string;
  readonly body: string;
}

const UNAVAILABLE: Readonly<Record<string, Notice>> = {
  git_missing: { title: 'Git is not installed', body: 'devteam could not find git on this computer. Install git 2.24 or newer, then press Refresh.' },
  git_too_old: { title: 'Git is too old', body: 'devteam needs git 2.24 or newer to read this repository. Update git, then press Refresh.' },
  timeout: { title: 'Git did not answer in time', body: 'The repository took too long to read. Press Refresh to try again.' },
  git_failed: { title: 'Git could not read this repository', body: 'git reported an error reading this repository. Press Refresh to try again.' },
};

const UNAVAILABLE_FALLBACK: Notice = { title: 'Git is not available', body: 'devteam could not read this repository. Press Refresh to try again.' };

/** The Alert for an `available: false` body that is not "not a repository" (that one is an empty state). */
export function unavailableNotice(reason: string | null): Notice {
  return (reason !== null ? UNAVAILABLE[reason] : undefined) ?? UNAVAILABLE_FALLBACK;
}

export const NOT_A_REPOSITORY = 'not_a_repository';

const PR_NOTICES: Readonly<Record<string, string>> = {
  no_remote: 'This repository has no origin remote.',
  no_source: 'Connect the GitHub integration in Integrations, or install and sign in to the GitHub CLI (gh auth login), then press Refresh.',
  gh_unauthenticated: 'The GitHub CLI is not signed in. Run gh auth login, then press Refresh.',
};

/** Reasons that mean GitHub itself did not answer; they carry Try again rather than a setup instruction. */
const PR_RETRY_REASONS: ReadonlySet<string> = new Set(['unreachable', 'rate_limited', 'timeout']);

export function prNotice(reason: string | null, host: string | null = null): { text: string; retry: boolean } {
  if (reason === 'not_github') {
    return { text: `Pull requests are shown for GitHub remotes. origin ${host !== null && host !== '' ? `points at ${host}` : 'does not point at GitHub'}.`, retry: false };
  }
  if (reason !== null && PR_RETRY_REASONS.has(reason)) return { text: `GitHub did not answer (${reason.replace('_', ' ')}). Try again later.`, retry: true };
  return { text: (reason !== null ? PR_NOTICES[reason] : undefined) ?? 'Pull requests could not be read for this repository.', retry: false };
}

export function prSourceLine(source: 'integration' | 'gh' | null, repository: string | null): string {
  const via = source === 'integration' ? 'via the GitHub integration' : source === 'gh' ? 'via the GitHub CLI' : '';
  return [repository !== null ? `${repository} on GitHub` : 'GitHub', via].filter((part) => part !== '').join(', ');
}

export type PrBadge = 'open' | 'draft' | 'merged' | 'closed';

export function prBadge(pr: Pick<GitPr, 'state' | 'draft'>): PrBadge {
  const state = pr.state.toLowerCase();
  if (state === 'merged' || state === 'closed') return state;
  return pr.draft ? 'draft' : 'open';
}

// ── refs and commits ─────────────────────────────────────────────────────────────

export interface RefOption {
  readonly value: string;
  readonly label: string;
  readonly group: 'Local' | 'Remote';
}

/** Every ref a log may start from: local names as listed, remote branches as `<remote>/<name>`. */
export function refOptions(branches: Pick<GitBranches, 'local' | 'remote' | 'current'>): readonly RefOption[] {
  return [
    ...branches.local.map((branch): RefOption => ({ value: branch.name, label: branch.name === branches.current ? `${branch.name} (current)` : branch.name, group: 'Local' })),
    ...branches.remote.map((branch): RefOption => ({ value: `${branch.remote}/${branch.name}`, label: `${branch.remote}/${branch.name}`, group: 'Remote' })),
  ];
}

/** The sha a ref points at now, to compare with the `tip` a loaded page was anchored to. `null` when unknown. */
export function currentTip(ref: string | null, branches: GitBranches | null, headSha: string | null): string | null {
  if (ref === null) return headSha;
  if (branches === null) return null;
  const local = branches.local.find((branch) => branch.name === ref);
  if (local !== undefined) return local.sha;
  const remote = branches.remote.find((branch) => `${branch.remote}/${branch.name}` === ref);
  return remote?.sha ?? null;
}

/** A branch row matches when the filter is part of its name or its last commit subject. */
export function branchMatches(name: string, subject: string, query: string): boolean {
  const needle = query.trim().toLowerCase();
  if (needle === '') return true;
  return name.toLowerCase().includes(needle) || subject.toLowerCase().includes(needle);
}

/** The longest search main accepts; a search starting with `-` or holding control characters is refused there and shown as a Problem. */
export const QUERY_MAX = 200;

export function normalizeQuery(raw: string): string | null {
  const trimmed = raw.trim();
  return trimmed === '' ? null : trimmed;
}

// ── diff ─────────────────────────────────────────────────────────────────────────

export type DiffLineKind = 'add' | 'del' | 'hunk' | 'meta' | 'context';

export interface DiffLine {
  readonly kind: DiffLineKind;
  /** The gutter character beside the text, so a change is not told by colour alone. */
  readonly gutter: string;
  readonly text: string;
}

/**
 * Splits a unified diff into display lines. Before the first hunk header every line is file metadata
 * (`--- a/x` is not a deletion); inside a hunk `+` and `-` lead additions and deletions whatever follows.
 * The text is data: it is only ever rendered as a text node.
 */
export function diffLines(text: string): readonly DiffLine[] {
  if (text === '') return [];
  const raw = text.endsWith('\n') ? text.slice(0, -1).split('\n') : text.split('\n');
  const lines: DiffLine[] = [];
  let inHunk = false;
  for (const line of raw) {
    if (line.startsWith('diff --git ')) {
      inHunk = false;
      lines.push({ kind: 'meta', gutter: ' ', text: line });
    } else if (line.startsWith('@@')) {
      inHunk = true;
      lines.push({ kind: 'hunk', gutter: ' ', text: line });
    } else if (!inHunk || line.startsWith('\\')) {
      lines.push({ kind: 'meta', gutter: ' ', text: line });
    } else if (line.startsWith('+')) {
      lines.push({ kind: 'add', gutter: '+', text: line.slice(1) });
    } else if (line.startsWith('-')) {
      lines.push({ kind: 'del', gutter: MINUS, text: line.slice(1) });
    } else {
      lines.push({ kind: 'context', gutter: ' ', text: line.startsWith(' ') ? line.slice(1) : line });
    }
  }
  return lines;
}

// ── pull request search, worktree matching and cleanup wording ────────────────────

/** Case-insensitive literal match of `query` in a pull request's title and body; an empty query matches all. */
export function prMatches(pr: Pick<GitPr, 'title' | 'body'>, query: string): boolean {
  const needle = query.trim().toLowerCase();
  return needle === '' || pr.title.toLowerCase().includes(needle) || pr.body.toLowerCase().includes(needle);
}

/** A path in the form both sides of a comparison use: forward slashes, no trailing slash, case kept (paths may be case-sensitive). */
export function normalizeWorktreePath(path: string): string {
  const slashed = path.replace(/\\/g, '/');
  return slashed.length > 1 ? slashed.replace(/\/+$/, '') : slashed;
}

export function plural(count: number, one: string, many: string): string {
  return `${count} ${count === 1 ? one : many}`;
}

const CLEANUP_REASONS: Readonly<Record<string, string>> = {
  merged: 'merged into the default branch',
  pr_merged: 'its pull request was merged',
  prunable: 'its folder is gone',
  stale: 'merged and idle',
  no_integration: 'connect GitHub in Integrations to delete remote branches',
  prs_unavailable: 'pull requests could not be read, so remote branches are not offered',
  integration_unavailable: 'the GitHub connection could not be used',
  pr_list_truncated: 'there are too many pull requests to check every remote branch',
  open_pr_base: 'an open pull request targets it',
  has_ignored_files: 'its worktree holds ignored files',
  recent_activity: 'it has recent activity',
  filters_present: 'its worktree has a partial-clone or sparse-checkout filter',
  unsafe_name: 'its name is not safe to delete from here',
  activity_unknown: 'its recent activity could not be read',
  open_prs_unavailable: 'open pull requests could not be read, so it is kept',
  not_absolute: 'the worktree path is not absolute',
  git_failed: 'git could not complete the check',
  timeout: 'the check timed out',
};

/** The reason the CLI gave, in words; an unknown code is shown as it came. */
export function cleanupReasonText(reason: string | null): string {
  return reason === null ? '' : (CLEANUP_REASONS[reason] ?? reason.replace(/_/g, ' '));
}

/** `3 branches can be cleaned up`, or `null` when there is nothing to offer. */
export function cleanupBannerText(kind: 'branches' | 'worktrees', count: number): string | null {
  if (count === 0) return null;
  const noun = kind === 'branches' ? plural(count, 'branch', 'branches') : plural(count, 'worktree', 'worktrees');
  return `${noun} can be cleaned up`;
}

/** What the Worktrees table draws for one linked worktree's cleanup standing; `tooltip` is the CLI's detail or the raw reason. */
export interface WorktreeCleanupBadge {
  readonly tone: 'ready' | 'blocked';
  readonly label: string;
  readonly tooltip: string | null;
}

const BLOCKED_LABELS: Readonly<Record<string, string>> = {
  dirty: 'Uncommitted changes',
  docker_stack_running: 'Docker stack running',
  docker_unchecked: 'Docker not checked',
  locked: 'Locked',
  no_branch: 'Detached',
};

/**
 * The cleanup badge of a worktree, or `null` for the one that is being viewed (`current`, already badged) and for a
 * worktree the preview said nothing about.
 */
export function worktreeCleanupBadge(status: Pick<GitCleanupWorktreeStatus, 'eligible' | 'reason' | 'detail'>, idleDays: number): WorktreeCleanupBadge | null {
  if (status.eligible) return { tone: 'ready', label: 'Ready for cleanup', tooltip: status.detail };
  const reason = status.reason;
  if (reason === 'current') return null;
  if (reason === 'recent_activity') return { tone: 'blocked', label: `Active in the last ${plural(idleDays, 'day', 'days')}`, tooltip: status.detail };
  const known = reason === null ? undefined : BLOCKED_LABELS[reason];
  if (known !== undefined) return { tone: 'blocked', label: known, tooltip: status.detail };
  const raw = reason === null ? null : reason.replace(/_/g, ' ');
  return { tone: 'blocked', label: 'Not eligible', tooltip: status.detail !== null && raw !== null ? `${raw}: ${status.detail}` : (status.detail ?? raw) };
}

/** `Merged`, or `Merged · #123` when the pull request that merged it is known. */
export function mergedLabel(status: Pick<GitCleanupWorktreeStatus, 'merged' | 'pr'>): string | null {
  if (status.merged === null) return null;
  return status.merged === 'pr_merged' && status.pr !== null ? `Merged · #${status.pr}` : 'Merged';
}

/** The cleanup status of each worktree by normalized path; empty for an older CLI. */
export function worktreeStatusByPath(statuses: readonly GitCleanupWorktreeStatus[] | undefined): ReadonlyMap<string, GitCleanupWorktreeStatus> {
  return new Map((statuses ?? []).map((status) => [normalizeWorktreePath(status.path), status]));
}
