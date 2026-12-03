// @vitest-environment jsdom
/** The default branch and the main checkout are pinned first, with the default-row tint. */
import './setup.js';
import '@testing-library/jest-dom/vitest';

import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';

import { BranchesPanel } from '../../src/renderer/git/BranchesPanel.js';
import { WorktreesPanel } from '../../src/renderer/git/WorktreesPanel.js';
import type { GitBranches, GitWorktree } from '../../src/shared/api.js';

afterEach(cleanup);

const local = (name: string) => ({ name, sha: 'a'.repeat(40), subject: `work on ${name}`, committed_at: '2026-11-30T12:00:00Z', upstream: null, ahead: null, behind: null, gone: false, worktree: null });
const remote = (name: string) => ({ remote: 'origin', name, sha: 'a'.repeat(40), subject: `remote ${name}`, committed_at: '2026-11-30T12:00:00Z' });
const BRANCHES = { available: true, reason: null, current: 'feat/a', detached: false, default_remote_head: 'origin/main', local: [local('feat/a'), local('main'), local('feat/b')], remote: [remote('feat/a'), remote('main'), remote('feat/b')], fetched_at: null, truncated: false } as GitBranches;

const wt = (path: string, extra: Partial<GitWorktree> = {}): GitWorktree =>
  ({ path, display_path: path, branch: 'b', head: 'a'.repeat(40), detached: false, main: false, locked: false, locked_reason: null, prunable: false, prunable_reason: null, devteam_task: false, dirty_count: 0, upstream: null, ahead: 0, behind: 0, ...extra });

const bodyRows = (name: string) => within(screen.getByRole('table', { name })).getAllByRole('row').slice(1);

describe('BranchesPanel default branch', () => {
  it('renders the default local and remote branch first, tinted, and keeps the order of the rest', () => {
    render(<BranchesPanel branches={BRANCHES} defaultBranch="main" onOpenRef={() => undefined} worktreeName={() => ''} />);
    const localRows = bodyRows('Local branches');
    expect(localRows.map((row) => within(row).getAllByRole('button')[0]?.textContent)).toEqual(['main', 'feat/a', 'feat/b']);
    expect(localRows[0]).toHaveClass('bg-default-row');
    expect(localRows[1]).not.toHaveClass('bg-default-row');
    const remoteRows = bodyRows('Remote branches');
    expect(remoteRows.map((row) => within(row).getAllByRole('button')[0]?.textContent)).toEqual(['origin/main', 'origin/feat/a', 'origin/feat/b']);
    expect(remoteRows[0]).toHaveClass('bg-default-row');
  });

  it('pins only the remote named by default_remote_head when several remotes share the name', () => {
    const multi = { ...BRANCHES, remote: [{ ...remote('main'), remote: 'upstream' }, remote('feat/a'), remote('main')] } as GitBranches;
    render(<BranchesPanel branches={multi} defaultBranch="main" onOpenRef={() => undefined} worktreeName={() => ''} />);
    const rows = bodyRows('Remote branches');
    expect(rows.map((row) => within(row).getAllByRole('button')[0]?.textContent)).toEqual(['origin/main', 'upstream/main', 'origin/feat/a']);
    expect(rows[0]).toHaveClass('bg-default-row');
    expect(within(rows[0] as HTMLElement).getByText('Default')).toBeInTheDocument();
    expect(rows[1]).not.toHaveClass('bg-default-row');
    expect(within(rows[1] as HTMLElement).queryByText('Default')).toBeNull();
  });

  it('keeps the default first while it matches the filter and drops it when filtered out', () => {
    render(<BranchesPanel branches={BRANCHES} defaultBranch="main" onOpenRef={() => undefined} worktreeName={() => ''} />);
    const input = screen.getByLabelText('Filter branches');
    fireEvent.change(input, { target: { value: 'ma' } });
    expect(within(bodyRows('Local branches')[0] as HTMLElement).getAllByRole('button')[0]).toHaveTextContent('main');
    fireEvent.change(input, { target: { value: 'feat' } });
    const names = bodyRows('Local branches').map((row) => within(row).getAllByRole('button')[0]?.textContent);
    expect(names).toEqual(['feat/a', 'feat/b']);
    expect(screen.queryByText('Default')).toBeNull();
  });

  it('keeps the input order and tints nothing without a default branch', () => {
    render(<BranchesPanel branches={BRANCHES} defaultBranch={null} onOpenRef={() => undefined} worktreeName={() => ''} />);
    expect(bodyRows('Local branches')[0]).not.toHaveClass('bg-default-row');
    expect(within(bodyRows('Local branches')[0] as HTMLElement).getAllByRole('button')[0]).toHaveTextContent('feat/a');
  });
});

describe('WorktreesPanel main checkout', () => {
  const worktrees = [wt('/r/a'), wt('/r', { main: true }), wt('/r/b')];
  const draw = (viewedPath: string) => render(<WorktreesPanel worktrees={worktrees} viewedPath={viewedPath} projectName="p" truncated={false} onView={() => undefined} />);

  it('lists the main checkout first with the default-row tint', () => {
    draw('/r/a');
    const rows = bodyRows('Worktrees of p');
    expect(rows[0]).toHaveTextContent('Main checkout');
    expect(rows[0]).toHaveClass('bg-default-row');
    expect(rows.slice(1).map((row) => row.textContent)).toEqual([expect.stringContaining('/r/a'), expect.stringContaining('/r/b')]);
  });

  it('shows the selected state, not the tint, when the main checkout is the viewed one', () => {
    draw('/r');
    const first = bodyRows('Worktrees of p')[0] as HTMLElement;
    expect(first).toHaveAttribute('data-state', 'selected');
    expect(first).not.toHaveClass('bg-default-row');
    expect(within(first).getByText('Viewing')).toBeInTheDocument();
  });
});
