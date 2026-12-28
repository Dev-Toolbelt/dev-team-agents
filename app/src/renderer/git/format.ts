import type {
  GitBranches,
  GitCleanupWorktreeStatus,
  GitFileChange,
  GitOperation,
  GitPr,
  GitStatus,
  GitWorktree,
} from '../../shared/api.js';
import { formatMoment, regionalLocale } from '../i18n/format.js';
import { getAppLanguageState } from '../i18n/languageStore.js';
import { createTranslator, type MessageKey, type Translate, type UiLanguage } from '../../shared/i18n/index.js';

/**
 * A helper that words something takes the translator as its last argument. The default is English, so a caller
 * that has none (a model test) still gets text; every production caller passes the translator it got from `useT()`.
 */
const ENGLISH: Translate = createTranslator('en');

/** `1 file` or `3 files`: a count and its noun live in one pair of keys, never in a pluralised English word. */
export function counted(t: Translate, one: MessageKey, many: MessageKey, count: number, vars: Readonly<Record<string, string | number>> = {}): string {
  return t(count === 1 ? one : many, { count, ...vars });
}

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

const CHANGE_WORDS: Readonly<Record<string, MessageKey>> = {
  A: 'git.change.A',
  M: 'git.change.M',
  D: 'git.change.D',
  R: 'git.change.R',
  C: 'git.change.C',
  T: 'git.change.T',
  U: 'git.change.U',
  '?': 'git.change.untracked',
};

export function changeWord(letter: string, t: Translate = ENGLISH): string {
  return t(CHANGE_WORDS[letter] ?? 'git.change.other');
}

/** `+a` and `−d` for a file, or `null` when git gave no count (binary, untracked, conflicted). */
export function formatStat(file: Pick<GitFileChange, 'additions' | 'deletions'>): { add: string; del: string } | null {
  if (file.additions === null && file.deletions === null) return null;
  return { add: `+${file.additions ?? 0}`, del: `${MINUS}${file.deletions ?? 0}` };
}

/** `4 files · +113 −21` for a commit's file list; the counts skip files git gave none for. */
export function totalsLine(files: readonly GitFileChange[], t: Translate = ENGLISH): string {
  const additions = files.reduce((sum, file) => sum + (file.additions ?? 0), 0);
  const deletions = files.reduce((sum, file) => sum + (file.deletions ?? 0), 0);
  return counted(t, 'git.totalsOne', 'git.totalsMany', files.length, { additions, deletions });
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

/** The interface language for a caller that is not a component; a component passes the language it renders in. */
function storeLanguage(): UiLanguage {
  return getAppLanguageState()?.resolved ?? 'en';
}

const RELATIVE_UNITS: readonly (readonly [Intl.RelativeTimeFormatUnit, number])[] = [
  ['year', 31_536_000],
  ['month', 2_592_000],
  ['day', 86_400],
  ['hour', 3_600],
  ['minute', 60],
];

/** `2 hr. ago`, `yesterday`, `just now`; `—` for a value that is not a date. */
export function relativeTime(iso: string | null | undefined, now: number = Date.now(), language: UiLanguage = storeLanguage()): string {
  if (iso === null || iso === undefined) return '—';
  const at = Date.parse(iso);
  if (!Number.isFinite(at)) return '—';
  const seconds = Math.round((at - now) / 1000);
  const magnitude = Math.abs(seconds);
  if (magnitude < 60) return createTranslator(language)('git.time.now');
  const [unit, size] = RELATIVE_UNITS.find(([, span]) => magnitude >= span) ?? RELATIVE_UNITS[RELATIVE_UNITS.length - 1]!;
  // Relative time is language, not region: it follows the interface language, not the regional format.
  return new Intl.RelativeTimeFormat(language, { numeric: 'auto', style: 'short' }).format(Math.round(seconds / size), unit);
}

/** `12:18:04`, the time of a last good read. */
export function formatClock(at: Date): string {
  return formatMoment(at, regionalLocale(), { hour: '2-digit', minute: '2-digit', second: '2-digit' });
}

/** `Nov 30, 2026, 12:18 PM`; `—` for a value that is not a date. */
export function formatDateTime(iso: string | null | undefined): string {
  if (iso === null || iso === undefined) return '—';
  const at = Date.parse(iso);
  if (!Number.isFinite(at)) return '—';
  return formatMoment(at, regionalLocale(), { dateStyle: 'medium', timeStyle: 'short' });
}

// ── worktrees ────────────────────────────────────────────────────────────────────

/** The project folder's name stands for `"."`; every other path is shown as the CLI abbreviated it. */
export function displayPath(path: string, projectName: string): string {
  return path === '.' ? projectName : path;
}

export function worktreeLabel(worktree: Pick<GitWorktree, 'display_path' | 'main'>, projectName: string, t: Translate = ENGLISH): string {
  const name = displayPath(worktree.display_path, projectName);
  return worktree.main ? t('git.worktreeMainLabel', { name }) : name;
}

/** What the live region says after the viewed worktree changes. */
export function viewingLabel(worktree: Pick<GitWorktree, 'display_path'>, projectName: string, t: Translate = ENGLISH): string {
  return t('git.viewing', { name: displayPath(worktree.display_path, projectName) });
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

/** Conflicted first when present, then staged, untracked and unstaged; empty sections are left out. */
export function changeSections(status: Pick<GitStatus, 'conflicted' | 'staged' | 'unstaged' | 'untracked'>, t: Translate = ENGLISH): readonly ChangeSection[] {
  const count = (n: number) => counted(t, 'git.fileCountOne', 'git.fileCountMany', n);
  const all: readonly ChangeSection[] = [
    { id: 'conflicted', title: t('git.section.conflicted'), note: t('git.section.conflictedNote'), files: status.conflicted },
    { id: 'staged', title: t('git.section.staged'), note: t('git.section.stagedNote'), files: status.staged },
    { id: 'untracked', title: t('git.section.untracked'), note: t('git.section.untrackedNote'), files: status.untracked },
    { id: 'unstaged', title: t('git.section.unstaged'), note: t('git.section.unstagedNote'), files: status.unstaged },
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

export function operationText(operation: GitOperation, t: Translate = ENGLISH): string {
  return t('git.operationInProgress', { operation });
}

// ── notices ──────────────────────────────────────────────────────────────────────

export interface Notice {
  readonly title: string;
  readonly body: string;
}

const UNAVAILABLE_REASONS: ReadonlySet<string> = new Set(['git_missing', 'git_too_old', 'timeout', 'git_failed']);

/** The Alert for an `available: false` body that is not "not a repository" (that one is an empty state). */
export function unavailableNotice(reason: string | null, t: Translate = ENGLISH): Notice {
  const known = reason !== null && UNAVAILABLE_REASONS.has(reason) ? reason : 'fallback';
  return { title: t(`git.notice.${known}.title` as MessageKey), body: t(`git.notice.${known}.body` as MessageKey) };
}

export const NOT_A_REPOSITORY = 'not_a_repository';

const PR_NOTICES: Readonly<Record<string, MessageKey>> = {
  no_remote: 'git.prNotice.no_remote',
  no_source: 'git.prNotice.no_source',
  gh_unauthenticated: 'git.prNotice.gh_unauthenticated',
};

/** Reasons that mean GitHub itself did not answer; they carry Try again rather than a setup instruction. */
const PR_RETRY_REASONS: ReadonlySet<string> = new Set(['unreachable', 'rate_limited', 'timeout']);

export function prNotice(reason: string | null, host: string | null = null, t: Translate = ENGLISH): { text: string; retry: boolean } {
  if (reason === 'not_github') {
    return { text: host !== null && host !== '' ? t('git.prNotice.notGithubHost', { host }) : t('git.prNotice.notGithub'), retry: false };
  }
  // The reason code is the CLI's: it is shown as received, with its underscore read as a space.
  if (reason !== null && PR_RETRY_REASONS.has(reason)) return { text: t('git.prNotice.retry', { reason: reason.replace('_', ' ') }), retry: true };
  return { text: t((reason !== null ? PR_NOTICES[reason] : undefined) ?? 'git.prNotice.fallback'), retry: false };
}

export function prSourceLine(source: 'integration' | 'gh' | null, repository: string | null, t: Translate = ENGLISH): string {
  const via = source === 'integration' ? t('git.pr.viaIntegration') : source === 'gh' ? t('git.pr.viaCli') : '';
  return [repository !== null ? t('git.pr.sourceRepo', { repository }) : t('git.pr.sourceGeneric'), via].filter((part) => part !== '').join(', ');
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
  readonly group: 'local' | 'remote';
}

/** Every ref a log may start from: local names as listed, remote branches as `<remote>/<name>`. */
export function refOptions(branches: Pick<GitBranches, 'local' | 'remote' | 'current'>, t: Translate = ENGLISH): readonly RefOption[] {
  return [
    ...branches.local.map((branch): RefOption => ({ value: branch.name, label: branch.name === branches.current ? t('git.refCurrent', { name: branch.name }) : branch.name, group: 'local' })),
    ...branches.remote.map((branch): RefOption => ({ value: `${branch.remote}/${branch.name}`, label: `${branch.remote}/${branch.name}`, group: 'remote' })),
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

const CLEANUP_REASONS: ReadonlySet<string> = new Set([
  'merged', 'pr_merged', 'prunable', 'stale', 'no_integration', 'prs_unavailable', 'integration_unavailable', 'pr_list_truncated',
  'open_pr_base', 'recent_activity', 'filters_present', 'unsafe_name', 'activity_unknown', 'open_prs_unavailable', 'not_absolute',
  'git_failed', 'timeout', 'protected', 'protection_unknown', 'autopilot_run_active', 'sprint_run_active', 'session_active',
  'use_unknown', 'in_use', 'partially_removed', 'restore_failed',
]);

/** The reason the CLI gave, in words; a code the app has no words for is shown as the CLI sent it. */
export function cleanupReasonText(reason: string | null, t: Translate = ENGLISH): string {
  if (reason === null) return '';
  return CLEANUP_REASONS.has(reason) ? t(`git.cleanup.reason.${reason}` as MessageKey) : reason.replace(/_/g, ' ');
}

/** `3 branches can be cleaned up`, or `null` when there is nothing to offer. */
export function cleanupBannerText(kind: 'branches' | 'worktrees', count: number, t: Translate = ENGLISH): string | null {
  if (count === 0) return null;
  return kind === 'branches' ? counted(t, 'git.cleanup.bannerBranchOne', 'git.cleanup.bannerBranchMany', count) : counted(t, 'git.cleanup.bannerWorktreeOne', 'git.cleanup.bannerWorktreeMany', count);
}

/** What the Worktrees table draws for one linked worktree that cannot be cleaned up; `tooltip` is the CLI's detail or the raw reason. */
export interface WorktreeCleanupBadge {
  readonly label: string;
  readonly tooltip: string | null;
}

const BLOCKED_LABELS: Readonly<Record<string, MessageKey>> = {
  dirty: 'git.cleanup.blocked.dirty',
  docker_stack_running: 'git.cleanup.blocked.docker_stack_running',
  docker_unchecked: 'git.cleanup.blocked.docker_unchecked',
  locked: 'git.cleanup.blocked.locked',
  no_branch: 'git.cleanup.blocked.no_branch',
  protected: 'git.cleanup.blocked.protected',
  protection_unknown: 'git.cleanup.blocked.protection_unknown',
  unsafe_name: 'git.cleanup.blocked.unsafe_name',
  autopilot_run_active: 'git.cleanup.blocked.autopilot_run_active',
  sprint_run_active: 'git.cleanup.blocked.sprint_run_active',
  session_active: 'git.cleanup.blocked.session_active',
  use_unknown: 'git.cleanup.blocked.use_unknown',
};

/**
 * The badge naming why a worktree is kept, or `null` when nothing blocks it (eligible) and for the worktree the
 * CLI runs from (`current`, which is never removed).
 */
export function worktreeCleanupBadge(status: Pick<GitCleanupWorktreeStatus, 'eligible' | 'reason' | 'detail'>, idleDays: number, t: Translate = ENGLISH): WorktreeCleanupBadge | null {
  if (status.eligible) return null;
  const reason = status.reason;
  if (reason === 'current') return null;
  if (reason === 'recent_activity') return { label: counted(t, 'git.cleanup.activeOne', 'git.cleanup.activeMany', idleDays), tooltip: status.detail };
  const known = reason === null ? undefined : BLOCKED_LABELS[reason];
  if (known !== undefined) return { label: t(known), tooltip: status.detail };
  const raw = reason === null ? null : reason.replace(/_/g, ' ');
  return { label: t('git.cleanup.notEligible'), tooltip: status.detail !== null && raw !== null ? `${raw}: ${status.detail}` : (status.detail ?? raw) };
}

/** `Merged`, or `Merged · #123` when the pull request that merged it is known. */
export function mergedLabel(status: Pick<GitCleanupWorktreeStatus, 'merged' | 'pr'>, t: Translate = ENGLISH): string | null {
  if (status.merged === null) return null;
  return status.merged === 'pr_merged' && status.pr !== null ? t('git.cleanup.mergedWithPr', { pr: status.pr }) : t('git.cleanup.merged');
}

/** The cleanup status of each worktree by normalized path; empty for an older CLI. */
export function worktreeStatusByPath(statuses: readonly GitCleanupWorktreeStatus[] | undefined): ReadonlyMap<string, GitCleanupWorktreeStatus> {
  return new Map((statuses ?? []).map((status) => [normalizeWorktreePath(status.path), status]));
}
