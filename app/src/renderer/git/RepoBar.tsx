import { Folder, GitBranch, RefreshCw } from 'lucide-react';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import type { GitStatus, GitWorktree } from '../../shared/api.js';
import { SELECT_CLASS } from '../formStyles.js';
import { useT } from '../i18n/LanguageProvider.js';
import { changedFileCount, counted, formatClock, shortSha, trackText, worktreeLabel } from './format.js';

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
  const t = useT();
  return (
    <div className="flex items-center gap-3">
      {updatedAt !== null ? <span className="text-xs tabular-nums text-muted-foreground">{t('git.updatedAt', { time: formatClock(updatedAt) })}</span> : null}
      <Button variant="outline" size="sm" aria-busy={busy} onClick={onRefresh}>
        <RefreshCw className={busy ? 'animate-spin' : undefined} aria-hidden="true" />
        {t('git.refresh')}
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
  const t = useT();
  const choices = worktrees.filter((worktree) => !worktree.prunable);
  return (
    <label className="inline-flex min-w-0 max-w-full items-center gap-2 text-muted-foreground">
      <Folder className="size-4 shrink-0" aria-hidden="true" />
      <span className="text-xs">{t('git.repo.worktree')}</span>
      <select
        className={`${SELECT_CLASS} h-8 w-auto min-w-0 max-w-full font-mono text-[13px]`}
        aria-label={t('git.repo.worktree')}
        value={viewedPath}
        disabled={choices.length <= 1}
        onChange={(event) => {
          const chosen = choices.find((worktree) => worktree.path === event.target.value);
          if (chosen !== undefined) onView(chosen);
        }}
      >
        {choices.map((worktree) => (
          <option key={worktree.path} value={worktree.path}>
            {worktreeLabel(worktree, projectName, t)}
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
  const t = useT();
  const upstream = status === null ? null : status.upstream;
  const track = upstream !== null ? trackText(upstream.ahead, upstream.behind) : null;
  const headText = status === null ? '' : status.head.detached || status.head.branch === null ? t('git.detachedAt', { sha: shortSha(status.head.sha) }) : status.head.branch;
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
            <Badge variant="default" className="min-w-0 max-w-full font-mono" title={headText}>
              <GitBranch aria-hidden="true" />
              <span className="truncate">{headText}</span>
            </Badge>
            {upstream !== null ? (
              <>
                {sep}
                <span className="text-xs tabular-nums">
                  {track} <span className="text-muted-foreground">{t('git.repo.vs')}</span> <span className="font-mono">{upstream.name}</span>
                </span>
              </>
            ) : null}
            {sep}
            <span>{changed === 0 ? t('git.repo.clean') : counted(t, 'git.repo.changedOne', 'git.repo.changedMany', changed ?? 0)}</span>
          </>
        ) : null}
      </div>
      {controls}
    </div>
  );
}
