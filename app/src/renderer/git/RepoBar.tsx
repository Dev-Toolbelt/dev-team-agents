import { Folder, GitBranch, RefreshCw } from 'lucide-react';

import { Button } from '@/components/ui/button';
import type { GitStatus, GitWorktree } from '../../shared/api.js';
import { SELECT_CLASS } from '../formStyles.js';
import { changedFileCount, formatClock, shortSha, trackText, worktreeLabel } from './format.js';

/** Refresh, the time of the last good read, and the announcement a manual refresh makes. */
export function RefreshControls({
  updatedAt,
  busy,
  announce,
  onRefresh,
}: {
  updatedAt: Date | null;
  busy: boolean;
  announce: string;
  onRefresh: () => void;
}) {
  return (
    <div className="flex items-center gap-3">
      {updatedAt !== null ? <span className="text-xs tabular-nums text-muted-foreground">Updated {formatClock(updatedAt)}</span> : null}
      <Button variant="outline" size="sm" aria-busy={busy} onClick={onRefresh}>
        <RefreshCw className={busy ? 'animate-spin' : undefined} aria-hidden="true" />
        Refresh
      </Button>
      <span role="status" className="sr-only">
        {announce}
      </span>
    </div>
  );
}

/**
 * The worktree picker. It is a native select: choosing an entry changes only which checkout the tab views.
 * Prunable worktrees (their directory is gone) are left out; with one entry it is shown but disabled.
 */
export function WorktreePicker({
  worktrees,
  viewedPath,
  projectName,
  onView,
}: {
  worktrees: readonly GitWorktree[];
  viewedPath: string;
  projectName: string;
  onView: (worktree: GitWorktree) => void;
}) {
  const choices = worktrees.filter((worktree) => !worktree.prunable);
  return (
    <label className="inline-flex min-w-0 max-w-full items-center gap-2 text-muted-foreground">
      <Folder className="size-4 shrink-0" aria-hidden="true" />
      <span className="text-xs">Worktree to view</span>
      <select
        className={`${SELECT_CLASS} h-8 w-auto min-w-0 max-w-full font-mono text-[13px]`}
        aria-label="Worktree to view"
        value={viewedPath}
        disabled={choices.length <= 1}
        onChange={(event) => {
          const chosen = choices.find((worktree) => worktree.path === event.target.value);
          if (chosen !== undefined) onView(chosen);
        }}
      >
        {choices.map((worktree) => (
          <option key={worktree.path} value={worktree.path}>
            {worktreeLabel(worktree, projectName)}
          </option>
        ))}
      </select>
    </label>
  );
}

/** The line above the sub-tabs: which worktree, its branch, how it tracks its upstream, and how many files changed. */
export function RepoBar({
  worktrees,
  viewedPath,
  projectName,
  status,
  onView,
  controls,
}: {
  worktrees: readonly GitWorktree[];
  viewedPath: string;
  projectName: string;
  status: GitStatus | null;
  onView: (worktree: GitWorktree) => void;
  controls: React.ReactNode;
}) {
  const upstream = status === null ? null : status.upstream;
  const track = upstream !== null ? trackText(upstream.ahead, upstream.behind) : null;
  const changed = status !== null ? changedFileCount(status) : null;
  const sep = (
    <span aria-hidden="true" className="text-muted-foreground">
      ·
    </span>
  );
  return (
    <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 rounded-lg border bg-card px-3 py-2">
      <div className="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-2 text-sm">
        <WorktreePicker worktrees={worktrees} viewedPath={viewedPath} projectName={projectName} onView={onView} />
        {status !== null ? (
          <>
            {sep}
            <span className="inline-flex items-center gap-1.5 font-mono">
              <GitBranch className="size-4 text-muted-foreground" aria-hidden="true" />
              {status.head.detached || status.head.branch === null ? `detached at ${shortSha(status.head.sha)}` : status.head.branch}
            </span>
            {upstream !== null ? (
              <>
                {sep}
                <span className="text-xs tabular-nums">
                  {track} <span className="text-muted-foreground">vs</span> <span className="font-mono">{upstream.name}</span>
                </span>
              </>
            ) : null}
            {sep}
            <span>{changed === 0 ? 'Working tree clean' : `${changed} changed file${changed === 1 ? '' : 's'}`}</span>
          </>
        ) : null}
      </div>
      {controls}
    </div>
  );
}
