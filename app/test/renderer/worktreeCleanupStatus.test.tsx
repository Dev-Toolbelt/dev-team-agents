// @vitest-environment jsdom
/** The Worktrees table's merged and cleanup badges, and the cleanup dialog's worktree-to-branch link. */
import './setup.js';
import '@testing-library/jest-dom/vitest';

import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';

import { CleanupDialog } from '../../src/renderer/git/CleanupDialog.js';
import { WorktreesPanel } from '../../src/renderer/git/WorktreesPanel.js';
import { worktreeStatusByPath } from '../../src/renderer/git/format.js';
import type { GitCleanup, GitCleanupWorktreeStatus, GitWorktree } from '../../src/shared/api.js';

afterEach(cleanup);

const wt = (path: string, extra: Partial<GitWorktree> = {}): GitWorktree =>
  ({ path, display_path: path, branch: 'b', head: 'a'.repeat(40), detached: false, main: false, locked: false, locked_reason: null, prunable: false, prunable_reason: null, devteam_task: false, dirty_count: 0, upstream: null, ahead: 0, behind: 0, ...extra });
const st = (path: string, extra: Partial<GitCleanupWorktreeStatus>): GitCleanupWorktreeStatus => ({ path, display_path: path, branch: 'b', merged: null, pr: null, eligible: false, reason: null, detail: null, ...extra });

describe('WorktreesPanel cleanup badges', () => {
  const worktrees = [wt('/r', { main: true }), wt('/r/a'), wt('/r/b'), wt('/r/c')];
  const statuses = worktreeStatusByPath([
    st('/r/a', { merged: 'pr_merged', pr: 123, eligible: true }),
    st('/r/b', { merged: 'merged', reason: 'dirty', detail: '3 files' }),
    st('/r/c', {}),
  ]);
  const draw = (map?: ReturnType<typeof worktreeStatusByPath>) => render(<WorktreesPanel worktrees={worktrees} viewedPath="/r" projectName="p" truncated={false} onView={() => undefined} cleanupStatus={map} idleDays={7} />);

  it('draws Merged with the PR number, the cleanup state and its reason', () => {
    draw(statuses);
    expect(screen.getByText('Merged · #123')).toBeInTheDocument();
    expect(screen.getByText('Ready for cleanup')).toBeInTheDocument();
    expect(screen.getByText('Merged')).toBeInTheDocument();
    expect(screen.getByText('Uncommitted changes').closest('[title]')).toHaveAttribute('title', '3 files (as of the last cleanup preview)');
    expect(screen.getByText('Not eligible')).toBeInTheDocument();
  });

  it('draws no badge without a preview (an older CLI) and none for the main checkout', () => {
    draw(undefined);
    expect(screen.queryByText(/Merged|Ready for cleanup|Not eligible/)).toBeNull();
  });
});

describe('CleanupDialog linked worktree and branch', () => {
  const PREVIEW = {
    available: true, reason: null, applied: false, default_branch: 'main', digest: 'd1',
    branches: [{ name: 'feat/x', sha: 's', committed_at: null, reason: 'merged', pr: null, worktree: '/w/x' }],
    worktrees: [{ path: '/w/x', display_path: '.worktrees/x', branch: 'feat/x', reason: 'stale', pr: null, keeps_branch: false, ignored_files: ['.env.local'], ignored_count: 4, ignored_truncated: false }],
    worktree_status: [], remote: { integration: false, reason: null, branches: [] }, skipped: [], unmerged_old: 0,
    docker: { checked: true, reason: null }, idle_days: 7, old_days: 30, results: [], counts: { done: 0, skipped: 0, failed: 0 },
  } as unknown as GitCleanup;

  it('starts both checked, says the branch goes with it and lists the ignored files', () => {
    render(<CleanupDialog open cleanup={PREVIEW} projectId="p" onApplied={() => undefined} onClose={() => undefined} />);
    expect(screen.getByLabelText(/\.worktrees\/x/)).toBeChecked();
    expect(screen.getByLabelText(/^feat\/x/)).toBeChecked();
    expect(screen.getByText(/its branch is deleted with it/)).toBeInTheDocument();
    expect(screen.getByText(/Ignored files that will be deleted/)).toHaveTextContent('.env.local (+3 more)');
  });

  it('unselecting the worktree unselects and locks the branch, selecting it brings the branch back', () => {
    render(<CleanupDialog open cleanup={PREVIEW} projectId="p" onApplied={() => undefined} onClose={() => undefined} />);
    fireEvent.click(screen.getByLabelText(/\.worktrees\/x/));
    expect(screen.getByLabelText(/^feat\/x/)).not.toBeChecked();
    expect(screen.getByLabelText(/^feat\/x/)).toBeDisabled();
    fireEvent.click(screen.getByLabelText(/\.worktrees\/x/));
    expect(screen.getByLabelText(/^feat\/x/)).toBeChecked();
    expect(screen.getByLabelText(/^feat\/x/)).toBeEnabled();
  });

  it('keeps a worktree that keeps its branch unchecked, with its branch unchecked too', () => {
    const kept = { ...PREVIEW, worktrees: [{ ...PREVIEW.worktrees[0], keeps_branch: true }] } as GitCleanup;
    render(<CleanupDialog open cleanup={kept} projectId="p" onApplied={() => undefined} onClose={() => undefined} />);
    expect(screen.getByLabelText(/\.worktrees\/x/)).not.toBeChecked();
    expect(screen.getByLabelText(/^feat\/x/)).not.toBeChecked();
  });
});
