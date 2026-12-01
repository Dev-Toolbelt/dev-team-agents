// @vitest-environment jsdom
/**
 * The cleanup dialog fed the CLI's real preview shapes: a `has_ignored_files` detail is one comma-separated
 * string, and a worktree that keeps its branch is opt-in and never called merged.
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
  skipped: [{ kind: 'worktree', name: 'wt-ignored', reason: 'has_ignored_files', detail: '.env.local, data/db.sqlite (+3 more)', detail_paths: ['.env.local', 'data/db.sqlite'], detail_note: '(+3 more)' }],
  unmerged_old: 0,
  docker: { checked: true, reason: null },
  idle_days: 14,
  old_days: 30,
  results: [],
  counts: { done: 0, skipped: 0, failed: 0 },
} as unknown as GitCleanup;

describe('CleanupDialog', () => {
  it('shows the reason, then the ignored paths as a list, then the remainder note', () => {
    render(<CleanupDialog open cleanup={PREVIEW} projectId="p" onApplied={() => undefined} onClose={() => undefined} />);
    const item = screen.getByText('wt-ignored').closest('li') as HTMLElement;
    expect(item).toHaveTextContent('its worktree holds ignored files');
    const paths = Array.from(item.querySelectorAll('ul li')).map((li) => li.textContent);
    expect(paths).toEqual(['.env.local', 'data/db.sqlite']);
    expect(item.textContent?.endsWith('(+3 more)')).toBe(true);
  });

  it('leaves a worktree that keeps its branch unchecked and does not call it merged', () => {
    render(<CleanupDialog open cleanup={PREVIEW} projectId="p" onApplied={() => undefined} onClose={() => undefined} />);
    expect(screen.getByLabelText(/\.worktrees\/kept/)).not.toBeChecked();
    expect(screen.getByLabelText(/\.worktrees\/merged/)).toBeChecked();
    expect(screen.getByText(/unmerged work and is kept/)).toBeInTheDocument();
    expect(screen.getAllByText(/clean, merged and idle/)).toHaveLength(1);
  });
});
