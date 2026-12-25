// @vitest-environment jsdom
/**
 * The cleanup dialog fed the CLI's real preview shapes: a worktree that keeps its branch is opt-in and never called merged.
 */
import './setup.js';
import '@testing-library/jest-dom/vitest';

import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';

import { CleanupDialog } from '../../src/renderer/git/CleanupDialog.js';
import type { GitCleanup } from '../../src/shared/api.js';

afterEach(cleanup);

const PREVIEW: GitCleanup = {
  available: true,
  reason: null,
  applied: false,
  default_branch: 'main',
  digest: 'd1',
  branches: [],
  worktrees: [
    { path: '/w/kept', display_path: '.worktrees/kept', branch: 'feat/kept', reason: 'stale', pr: null, keeps_branch: true },
    { path: '/w/merged', display_path: '.worktrees/merged', branch: 'feat/merged', reason: 'stale', pr: null, keeps_branch: false },
  ],
  remote: { integration: false, reason: null, branches: [] },
  skipped: [],
  unmerged_old: 0,
  docker: { checked: true, reason: null },
  idle_days: 14,
  old_days: 30,
  results: [],
  counts: { done: 0, skipped: 0, failed: 0 },
} as unknown as GitCleanup;

describe('CleanupDialog', () => {
  const withIgnored = (extra: Record<string, unknown>) => ({ ...PREVIEW, worktrees: [{ ...PREVIEW.worktrees[1], ...extra }] }) as unknown as GitCleanup;
  const draw = (body: GitCleanup) => render(<CleanupDialog open cleanup={body} projectId="p" onApplied={() => undefined} onClose={() => undefined} />);

  it('says the ignored files could not be listed when the list is truncated and empty', () => {
    draw(withIgnored({ ignored_files: [], ignored_count: 0, ignored_truncated: true }));
    expect(screen.getByText('Ignored files could not be listed; any present will be deleted.')).toBeInTheDocument();
  });

  it('shows a count line when files are counted but not listed, and the nested repositories', () => {
    draw(withIgnored({ ignored_files: [], ignored_count: 5, ignored_nested_repos: ['vendor/lib'] }));
    expect(screen.getByText(/5 ignored files will be deleted/)).toBeInTheDocument();
    expect(screen.getByText(/Nested git repositories that will be deleted/)).toHaveTextContent('vendor/lib');
  });

  it('leaves a worktree that keeps its branch unchecked and does not call it merged', () => {
    render(<CleanupDialog open cleanup={PREVIEW} projectId="p" onApplied={() => undefined} onClose={() => undefined} />);
    expect(screen.getByLabelText(/\.worktrees\/kept/)).not.toBeChecked();
    expect(screen.getByLabelText(/\.worktrees\/merged/)).toBeChecked();
    expect(screen.getByText(/unmerged work and is kept/)).toBeInTheDocument();
    expect(screen.getAllByText(/clean, merged and idle/)).toHaveLength(1);
  });

  it('makes no idle claim for a worktree whose pull request is merged', () => {
    draw({ ...PREVIEW, worktrees: [{ ...PREVIEW.worktrees[0], pr: 7 }, { ...PREVIEW.worktrees[1], pr: 8 }] } as unknown as GitCleanup);
    expect(screen.getByText(/clean, pull request #7 merged · its branch is kept; removing the worktree also drops its own reflog/)).toBeInTheDocument();
    expect(screen.getByText(/clean, pull request #8 merged · its branch is deleted with it/)).toBeInTheDocument();
    expect(screen.queryByText(/idle for/)).not.toBeInTheDocument();
  });
});
