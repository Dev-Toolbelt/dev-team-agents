/**
 * The Git tab's pure presentation rules (docs/development/git-integration-app-tab.md § 8-9): change letters, dates,
 * `+a −d`, diff line classes, `display_path`, notices and the ref and tip helpers.
 */
import { describe, expect, it } from 'vitest';

import {
  cleanupReasonText,
  branchMatches,
  changeSections,
  changeWord,
  changedFileCount,
  currentTip,
  diffLines,
  displayPath,
  fileLabel,
  formatDateTime,
  formatStat,
  MINUS,
  normalizeQuery,
  pathParts,
  prBadge,
  prNotice,
  refOptions,
  relativeTime,
  sameJson,
  shortSha,
  statusDiffKind,
  totalsLine,
  trackText,
  unavailableNotice,
  worktreeLabel,
  workingTreeState,
} from '../src/renderer/git/format.js';
import type { GitBranches, GitFileChange } from '../src/shared/api.js';

function file(path: string, overrides: Partial<GitFileChange> = {}): GitFileChange {
  return { path, orig_path: null, change: 'M', additions: 1, deletions: 2, binary: false, ...overrides };
}

function branches(overrides: Partial<GitBranches> = {}): GitBranches {
  return {
    available: true,
    reason: null,
    current: 'main',
    detached: false,
    default_remote_head: 'origin/main',
    local: [
      { name: 'main', sha: 'a'.repeat(40), subject: 's', committed_at: '', upstream: null, ahead: null, behind: null, gone: false, worktree: null },
      { name: 'feat/x', sha: 'b'.repeat(40), subject: 's', committed_at: '', upstream: null, ahead: null, behind: null, gone: false, worktree: null },
    ],
    remote: [{ remote: 'origin', name: 'main', sha: 'c'.repeat(40), subject: 's', committed_at: '' }],
    fetched_at: null,
    truncated: false,
    ...overrides,
  };
}

describe('change letters and stats', () => {
  it('maps each change letter to a word and any other letter to Changed', () => {
    // Arrange
    const letters = ['A', 'M', 'D', 'R', 'C', 'T', 'U', '?'];

    // Act
    const words = letters.map((letter) => changeWord(letter));

    // Assert
    expect(words).toEqual(['Added', 'Modified', 'Deleted', 'Renamed', 'Copied', 'Type changed', 'Conflicted', 'Untracked']);
    expect(changeWord('Z')).toBe('Changed');
  });

  it('writes +a and a real minus sign for -d, and nothing when git gave no count', () => {
    expect(formatStat({ additions: 3, deletions: 4 })).toEqual({ add: '+3', del: `${MINUS}4` });
    expect(MINUS).toBe('−');
    expect(formatStat({ additions: 3, deletions: null })).toEqual({ add: '+3', del: `${MINUS}0` });
    expect(formatStat({ additions: null, deletions: null })).toBeNull();
  });

  it('totals a commit file list, counting a file without numbers as zero, and pluralises', () => {
    expect(totalsLine([file('a', { additions: 100, deletions: 20 }), file('b', { additions: 13, deletions: 1 }), file('c', { additions: null, deletions: null })])).toBe(`3 files · +113 ${MINUS}21`);
    expect(totalsLine([file('a')])).toBe(`1 file · +1 ${MINUS}2`);
  });

  it('splits a path into directory and name, and labels a rename with both paths', () => {
    expect(pathParts('src/a/b.ts')).toEqual({ dir: 'src/a/', base: 'b.ts' });
    expect(pathParts('b.ts')).toEqual({ dir: '', base: 'b.ts' });
    expect(fileLabel({ path: 'new.ts', orig_path: 'old.ts' })).toBe('old.ts → new.ts');
    expect(fileLabel({ path: 'new.ts', orig_path: null })).toBe('new.ts');
  });

  it('shows 7 characters of a hash', () => {
    expect(shortSha('0123456789abcdef')).toBe('0123456');
    expect(shortSha(null)).toBe('—');
  });
});

describe('dates', () => {
  const now = Date.parse('2026-12-01T12:00:00Z');

  it('says just now under a minute and a relative unit above it', () => {
    expect(relativeTime('2026-12-01T11:59:40Z', now)).toBe('just now');
    expect(relativeTime('2026-12-01T10:00:00Z', now)).toMatch(/2/);
    expect(relativeTime('2026-11-30T12:00:00Z', now)).toMatch(/yesterday|1 day/);
  });

  it('shows a dash for a value that is not a date', () => {
    for (const bad of [null, undefined, '', 'not a date']) {
      expect(relativeTime(bad, now)).toBe('—');
      expect(formatDateTime(bad)).toBe('—');
    }
    expect(formatDateTime('2026-11-30T12:18:00Z')).not.toBe('—');
  });
});

describe('worktrees', () => {
  it('shows the project name for "." and the CLI path otherwise', () => {
    expect(displayPath('.', 'proj')).toBe('proj');
    expect(displayPath('.worktrees/feat/x', 'proj')).toBe('.worktrees/feat/x');
  });

  it('marks the main checkout in the label', () => {
    expect(worktreeLabel({ display_path: '.', main: true }, 'proj')).toBe('proj (main checkout)');
    expect(worktreeLabel({ display_path: '.worktrees/x', main: false }, 'proj')).toBe('.worktrees/x');
  });

  it('writes the upstream track only when both numbers are known', () => {
    expect(trackText(2, 0)).toBe('↑2 ↓0');
    expect(trackText(null, 0)).toBeNull();
    expect(trackText(1, null)).toBeNull();
  });

  it('tells an unchecked working tree from a clean and a changed one', () => {
    expect(workingTreeState(null)).toBe('unchecked');
    expect(workingTreeState(0)).toBe('clean');
    expect(workingTreeState(3)).toBe('changed');
  });
});

describe('status sections', () => {
  it('orders conflicted, staged, untracked, unstaged and leaves empty sections out', () => {
    // Arrange
    const status = { conflicted: [file('c')], staged: [file('s1'), file('s2')], unstaged: [], untracked: [file('u')] };

    // Act
    const sections = changeSections(status);

    // Assert
    expect(sections.map((section) => section.id)).toEqual(['conflicted', 'staged', 'untracked']);
    expect(sections[1]!.note).toMatch(/^2 files,/);
    expect(sections[0]!.note).toMatch(/^1 file,/);
  });

  it('puts untracked above unstaged when both are present', () => {
    // Arrange
    const status = { conflicted: [], staged: [file('s')], unstaged: [file('m')], untracked: [file('u')] };

    // Act
    const sections = changeSections(status);

    // Assert
    expect(sections.map((section) => section.id)).toEqual(['staged', 'untracked', 'unstaged']);
  });

  it('counts a path once when it is both staged and unstaged', () => {
    expect(changedFileCount({ conflicted: [], staged: [file('a')], unstaged: [file('a'), file('b')], untracked: [file('c')] })).toBe(3);
  });

  it('diffs a conflicted or untracked row against the working tree', () => {
    expect(statusDiffKind('staged')).toBe('staged');
    for (const id of ['unstaged', 'untracked', 'conflicted'] as const) expect(statusDiffKind(id)).toBe('unstaged');
  });
});

describe('notices', () => {
  it('has a title and body for each unavailable reason and a fallback for an unknown one', () => {
    for (const reason of ['git_missing', 'git_too_old', 'timeout', 'git_failed']) {
      const notice = unavailableNotice(reason);
      expect(notice.title).not.toBe('');
      expect(notice.body).not.toBe('');
    }
    expect(unavailableNotice('git_missing').title).toBe('Git is not installed');
    expect(unavailableNotice('something_new').title).toBe('Git is not available');
    expect(unavailableNotice(null).title).toBe('Git is not available');
  });

  it('names the host when the remote is not GitHub, and gives a retry only for a GitHub that did not answer', () => {
    expect(prNotice('not_github', 'gitlab.com')).toEqual({ text: expect.stringContaining('points at gitlab.com'), retry: false });
    expect(prNotice('not_github', null).text).toContain('does not point at GitHub');
    expect(prNotice('unreachable').retry).toBe(true);
    expect(prNotice('rate_limited').retry).toBe(true);
    expect(prNotice('timeout').retry).toBe(true);
    expect(prNotice('no_remote')).toMatchObject({ retry: false, text: expect.stringContaining('no origin remote') });
    expect(prNotice('no_source').text).toContain('GitHub integration');
    expect(prNotice('gh_unauthenticated').text).toContain('gh auth login');
    expect(prNotice('weird').text).toBe('Pull requests could not be read for this repository.');
  });

  it('badges a draft only while open, lets merged and closed win, and an unknown state as open', () => {
    expect(prBadge({ state: 'OPEN', draft: true })).toBe('draft');
    expect(prBadge({ state: 'MERGED', draft: false })).toBe('merged');
    expect(prBadge({ state: 'MERGED', draft: true })).toBe('merged');
    expect(prBadge({ state: 'CLOSED', draft: true })).toBe('closed');
    expect(prBadge({ state: 'closed', draft: false })).toBe('closed');
    expect(prBadge({ state: 'open', draft: false })).toBe('open');
  });
});

describe('refs and tips', () => {
  it('lists local names, the current one marked, then remote branches as remote/name', () => {
    expect(refOptions(branches())).toEqual([
      { value: 'main', label: 'main (current)', group: 'local' },
      { value: 'feat/x', label: 'feat/x', group: 'local' },
      { value: 'origin/main', label: 'origin/main', group: 'remote' },
    ]);
  });

  it('finds the sha a ref points at now, the HEAD for no ref, and null when unknown', () => {
    const list = branches();
    expect(currentTip(null, list, 'h'.repeat(40))).toBe('h'.repeat(40));
    expect(currentTip('feat/x', list, null)).toBe('b'.repeat(40));
    expect(currentTip('origin/main', list, null)).toBe('c'.repeat(40));
    expect(currentTip('gone', list, null)).toBeNull();
    expect(currentTip('main', null, null)).toBeNull();
  });

  it('filters a branch by name or subject, ignoring case and blanks', () => {
    expect(branchMatches('feat/Login', 'x', 'login')).toBe(true);
    expect(branchMatches('main', 'Fix the Parser', ' parser ')).toBe(true);
    expect(branchMatches('main', 'x', 'zzz')).toBe(false);
    expect(branchMatches('main', 'x', '   ')).toBe(true);
  });

  it('trims a search and sends nothing for a blank one', () => {
    expect(normalizeQuery('  abc ')).toBe('abc');
    expect(normalizeQuery('   ')).toBeNull();
  });
});

describe('diffLines', () => {
  it('treats every line before the first hunk as metadata, so --- and +++ are not a deletion and an addition', () => {
    // Arrange
    const text = ['diff --git a/x b/x', 'index 1..2 100644', '--- a/x', '+++ b/x', '@@ -1,2 +1,2 @@', ' keep', '-old', '+new', ''].join('\n');

    // Act
    const lines = diffLines(text);

    // Assert
    expect(lines.map((line) => line.kind)).toEqual(['meta', 'meta', 'meta', 'meta', 'hunk', 'context', 'del', 'add']);
    expect(lines[6]).toEqual({ kind: 'del', gutter: MINUS, text: 'old' });
    expect(lines[7]).toEqual({ kind: 'add', gutter: '+', text: 'new' });
    expect(lines[5]!.text).toBe('keep');
  });

  it('reads a line inside a hunk that starts with --- as a deletion', () => {
    const lines = diffLines('@@ -1 +1 @@\n--- not a header\n+++ nor this\n');
    expect(lines.map((line) => line.kind)).toEqual(['hunk', 'del', 'add']);
  });

  it('keeps "\\ No newline" as metadata and resets at the next file', () => {
    const lines = diffLines('@@ -1 +1 @@\n-a\n\\ No newline at end of file\ndiff --git a/y b/y\n--- a/y\n');
    expect(lines.map((line) => line.kind)).toEqual(['hunk', 'del', 'meta', 'meta', 'meta']);
  });

  it('returns nothing for an empty diff and leaves markup and escape codes in the text untouched', () => {
    expect(diffLines('')).toEqual([]);
    const lines = diffLines('@@ -1 +1 @@\n+<script>alert(1)</script>\n+\u001b[31mred\n');
    expect(lines[1]!.text).toBe('<script>alert(1)</script>');
    expect(lines[2]!.text).toBe('\u001b[31mred');
  });
});

describe('sameJson', () => {
  it('compares bodies structurally, key by key and element by element', () => {
    expect(sameJson({ a: [1, { b: null }] }, { a: [1, { b: null }] })).toBe(true);
    expect(sameJson({ a: [1, 2] }, { a: [1, 3] })).toBe(false);
    expect(sameJson({ a: 1 }, { a: 1, b: undefined })).toBe(false);
    expect(sameJson([], {})).toBe(false);
    expect(sameJson(null, {})).toBe(false);
  });
});

describe('cleanupReasonText', () => {
  it('words the known skip reasons and shows a new code readably', () => {
    expect(cleanupReasonText('open_pr_base')).toBe('an open pull request targets it');
    expect(cleanupReasonText('recent_activity')).toBe('it has recent activity');
    expect(cleanupReasonText('activity_unknown')).toBe('its recent activity could not be read');
    expect(cleanupReasonText('open_prs_unavailable')).toBe('open pull requests could not be read, so it is kept');
    expect(cleanupReasonText('not_absolute')).toBe('the worktree path is not absolute');
    expect(cleanupReasonText('git_failed')).toBe('git could not complete the check');
    expect(cleanupReasonText('timeout')).toBe('the check timed out');
    expect(cleanupReasonText('some_new_code')).toBe('some new code');
    expect(cleanupReasonText(null)).toBe('');
  });

  it('words the protected-branch and in-use reasons', () => {
    expect(cleanupReasonText('protected')).toBe('it is a protected or long-lived branch');
    expect(cleanupReasonText('protection_unknown')).toBe('the protected branches could not be read, so it is kept');
    expect(cleanupReasonText('autopilot_run_active')).toBe('an autopilot run is working there');
    expect(cleanupReasonText('sprint_run_active')).toBe('a sprint run is working there');
    expect(cleanupReasonText('session_active')).toBe('an agent session or editor is using it');
    expect(cleanupReasonText('use_unknown')).toBe('whether it is in use could not be read, so it is kept');
    expect(cleanupReasonText('unsafe_name')).toBe('name has characters that are not safe in a command; kept');
  });
});

describe('worktree cleanup badges', () => {
  const status = (eligible: boolean, reason: string | null, detail: string | null = null) => ({ eligible, reason, detail });

  it('maps every blocking reason to a short label with the detail as tooltip', async () => {
    const { worktreeCleanupBadge } = await import('../src/renderer/git/format.js');
    expect(worktreeCleanupBadge(status(true, null), 7)).toBeNull();
    const label = (reason: string) => worktreeCleanupBadge(status(false, reason, 'why'), 14);
    expect(label('dirty')).toEqual({ label: 'Uncommitted changes', tooltip: 'why' });
    expect(label('recent_activity')?.label).toBe('Active in the last 14 days');
    expect(label('docker_stack_running')?.label).toBe('Docker stack running');
    expect(label('docker_unchecked')?.label).toBe('Docker not checked');
    expect(label('locked')?.label).toBe('Locked');
    expect(label('no_branch')?.label).toBe('Detached');
    expect(label('autopilot_run_active')?.label).toBe('Autopilot run active');
    expect(label('sprint_run_active')?.label).toBe('Sprint run active');
    expect(label('session_active')?.label).toBe('In use');
    expect(label('use_unknown')?.label).toBe('Use not checked');
    expect(label('protected')?.label).toBe('Protected branch');
    expect(label('protection_unknown')?.label).toBe('Protection not checked');
    expect(label('unsafe_name')?.label).toBe('Unsafe name');
  });

  it('words the three Windows probe reasons and the partial removal', async () => {
    const { cleanupReasonText } = await import('../src/renderer/git/format.js');
    expect(cleanupReasonText('in_use')).toBe('a program is using its folder; close it and try again');
    expect(cleanupReasonText('restore_failed')).toBe('the in-use check could not give the folder its name back:');
    expect(cleanupReasonText('partially_removed')).toBe('the removal failed part-way; this folder was left behind:');
  });

  it('shows nothing for the viewed worktree and a generic label with the raw reason otherwise', async () => {
    const { worktreeCleanupBadge } = await import('../src/renderer/git/format.js');
    expect(worktreeCleanupBadge(status(false, 'current'), 7)).toBeNull();
    expect(worktreeCleanupBadge(status(false, 'activity_unknown', 'git log failed'), 7)).toEqual({ label: 'Not eligible', tooltip: 'activity unknown: git log failed' });
    expect(worktreeCleanupBadge(status(false, 'foreign'), 7)).toEqual({ label: 'Not eligible', tooltip: 'foreign' });
  });

  it('labels merged and pr_merged, with the pull request number only for the latter', async () => {
    const { mergedLabel } = await import('../src/renderer/git/format.js');
    expect(mergedLabel({ merged: null, pr: 4 })).toBeNull();
    expect(mergedLabel({ merged: 'merged', pr: 4 })).toBe('Merged');
    expect(mergedLabel({ merged: 'pr_merged', pr: 123 })).toBe('Merged · #123');
    expect(mergedLabel({ merged: 'pr_merged', pr: null })).toBe('Merged');
  });
});
