import { CircleCheck, Eye, Folder, GitMerge, Info, TriangleAlert } from 'lucide-react';

import { cn } from '@/lib/utils';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { Table, TableBody, TableCaption, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import type { GitCleanupWorktreeStatus, GitWorktree } from '../../shared/api.js';
import { useT } from '../i18n/LanguageProvider.js';
import { CleanupBanner, type CleanupOffer } from './CleanupBanner.js';
import { displayPath, mergedLabel, normalizeWorktreePath, shortSha, trackText, workingTreeState, worktreeCleanupBadge } from './format.js';
import { DockerIcon } from '../brandIcons.js';

function WorkingTree({ worktree }: { worktree: GitWorktree }) {
  const t = useT();
  if (worktree.prunable) return <span className="text-sm text-muted-foreground">{t('git.worktrees.dirMissing')}</span>;
  const state = workingTreeState(worktree.dirty_count);
  if (state === 'unchecked') return <span className="text-sm text-muted-foreground">{t('git.worktrees.notChecked')}</span>;
  if (state === 'clean') {
    return (
      <Badge variant="outline">
        <CircleCheck className="text-success" aria-hidden="true" />
        {t('git.worktrees.clean')}
      </Badge>
    );
  }
  return (
    <Badge variant="outline">
      <Info className="text-info" aria-hidden="true" />
      {t('git.worktrees.changed', { count: worktree.dirty_count ?? 0 })}
    </Badge>
  );
}

/** The merged and cleanup badges of a linked worktree; nothing for the main checkout or a worktree the preview did not list. */
function CleanupStatus({ status, idleDays }: { status: GitCleanupWorktreeStatus; idleDays: number }) {
  const t = useT();
  const merged = mergedLabel(status, t);
  const cleanup = worktreeCleanupBadge(status, idleDays, t);
  return (
    <>
      {merged !== null ? (
        <Badge variant="outline" className="border-merged text-merged" title={t(status.merged === 'pr_merged' ? 'git.worktrees.mergedViaPr' : 'git.worktrees.mergedDefault')}>
          <GitMerge aria-hidden="true" />
          {merged}
        </Badge>
      ) : null}
      {cleanup !== null ? (
        <Badge variant="outline" className="text-muted-foreground" title={cleanup.tooltip !== null ? t('git.worktrees.previewTip', { detail: cleanup.tooltip }) : t('git.worktrees.previewOnly')}>
          {cleanup.label}
          {cleanup.tooltip !== null ? <span className="sr-only">: {cleanup.tooltip}</span> : null}
        </Badge>
      ) : null}
    </>
  );
}

/** The main checkout first; the others keep their order. */
function mainFirst(worktrees: readonly GitWorktree[]): GitWorktree[] {
  return [...worktrees.filter((worktree) => worktree.main), ...worktrees.filter((worktree) => !worktree.main)];
}

/**
 * Every worktree git lists. Choosing one changes only what this tab views; a prunable entry (its directory is
 * gone) cannot be chosen. Nothing here adds, removes, prunes or locks a worktree.
 */
export function WorktreesPanel({
  worktrees,
  viewedPath,
  projectName,
  truncated,
  onView,
  cleanup,
  dockerPaths,
  onOpenDocker,
  cleanupStatus,
  idleDays = 7,
}: {
  worktrees: readonly GitWorktree[];
  viewedPath: string;
  projectName: string;
  truncated: boolean;
  onView: (worktree: GitWorktree) => void;
  /** The cleanup offer; absent when the CLI has no cleanup or nothing can be cleaned up. */
  cleanup?: CleanupOffer | undefined;
  /** Normalized paths of the worktrees with a Docker stack. */
  dockerPaths?: ReadonlySet<string>;
  onOpenDocker?: ((path: string) => void) | undefined;
  /** The cleanup preview's per-worktree standing by normalized path; absent until the preview has been read. */
  cleanupStatus?: ReadonlyMap<string, GitCleanupWorktreeStatus> | undefined;
  idleDays?: number | undefined;
}) {
  const t = useT();
  return (
    <div className="space-y-3">
      {cleanup !== undefined ? <CleanupBanner offer={cleanup} /> : null}
      <Card className="gap-0 py-0">
        <div className="overflow-x-auto">
          <Table className="min-w-[44rem]">
            <TableCaption className="sr-only">{t('git.worktrees.caption', { name: projectName })}</TableCaption>
            <TableHeader>
              <TableRow>
                <TableHead scope="col">{t('git.worktrees.col.worktree')}</TableHead>
                <TableHead scope="col">{t('git.worktrees.col.branch')}</TableHead>
                <TableHead scope="col">{t('git.worktrees.col.workingTree')}</TableHead>
                <TableHead scope="col">{t('git.worktrees.col.upstream')}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {mainFirst(worktrees).map((worktree) => {
                const name = displayPath(worktree.display_path, projectName);
                const viewing = worktree.path === viewedPath;
                const track = trackText(worktree.ahead, worktree.behind);
                return (
                  <TableRow key={worktree.path} data-state={viewing ? 'selected' : undefined} className={cn(worktree.main && !viewing && 'bg-default-row hover:bg-default-row', worktree.prunable && 'text-muted-foreground')}>
                    <TableCell className="max-w-[24rem]">
                      <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                        {worktree.prunable ? (
                          <span className="truncate font-mono text-sm" title={worktree.path}>
                            {name}
                          </span>
                        ) : (
                          <Button
                            variant="link"
                            size="sm"
                            className="h-auto min-w-0 p-0 font-mono"
                            title={worktree.path}
                            aria-label={t('git.worktrees.view', { name })}
                            aria-current={viewing ? 'true' : undefined}
                            onClick={() => onView(worktree)}
                          >
                            <span className="truncate">{name}</span>
                          </Button>
                        )}
                        {worktree.main ? (
                          <Badge variant="outline">
                            <Folder aria-hidden="true" />
                            {t('git.worktrees.main')}
                          </Badge>
                        ) : null}
                        {viewing ? (
                          <Badge variant="default">
                            <Eye aria-hidden="true" />
                            {t('git.worktrees.viewing')}
                          </Badge>
                        ) : null}
                        {worktree.devteam_task ? <Badge variant="outline">{t('git.worktrees.task')}</Badge> : null}
                        {onOpenDocker !== undefined && dockerPaths?.has(normalizeWorktreePath(worktree.path)) === true ? (
                          <Button
                            variant="ghost"
                            size="icon"
                            className="size-6"
                            title={t('git.worktrees.dockerTip')}
                            aria-label={t('git.worktrees.dockerLabel', { name })}
                            onClick={() => onOpenDocker(worktree.path)}
                          >
                            <DockerIcon className="size-4 text-info" />
                          </Button>
                        ) : null}
                        {worktree.locked ? (
                          <Badge variant="outline" className="border-warning text-foreground" title={worktree.locked_reason ?? t('git.worktrees.locked')}>
                            <TriangleAlert aria-hidden="true" />
                            {t('git.worktrees.locked')}
                            {worktree.locked_reason !== null && worktree.locked_reason !== '' ? <span className="sr-only">: {worktree.locked_reason}</span> : null}
                          </Badge>
                        ) : null}
                        {!worktree.main && cleanupStatus?.get(normalizeWorktreePath(worktree.path)) !== undefined ? (
                          <CleanupStatus status={cleanupStatus.get(normalizeWorktreePath(worktree.path)) as GitCleanupWorktreeStatus} idleDays={idleDays} />
                        ) : null}
                        {worktree.prunable ? (
                          <Badge variant="outline" className="border-warning text-foreground" title={worktree.prunable_reason ?? t('git.worktrees.noDirectory')}>
                            <TriangleAlert aria-hidden="true" />
                            {t('git.worktrees.prunable')}
                          </Badge>
                        ) : null}
                      </div>
                    </TableCell>
                    <TableCell className="font-mono text-sm">{worktree.detached ? t('git.detachedAt', { sha: shortSha(worktree.head) }) : (worktree.branch ?? '—')}</TableCell>
                    <TableCell>
                      <WorkingTree worktree={worktree} />
                    </TableCell>
                    <TableCell>
                      {worktree.upstream !== null ? (
                        <span className="inline-flex flex-wrap items-center gap-x-2">
                          {track !== null ? <span className="text-xs tabular-nums">{track}</span> : null}
                          <span className="font-mono text-xs text-muted-foreground">{worktree.upstream}</span>
                        </span>
                      ) : (
                        <span className="text-xs text-muted-foreground">—</span>
                      )}
                    </TableCell>
                  </TableRow>
                );
              })}
            </TableBody>
          </Table>
        </div>
      </Card>
      {truncated ? <p className="text-xs text-muted-foreground">{t('git.worktrees.cut')}</p> : null}
    </div>
  );
}
