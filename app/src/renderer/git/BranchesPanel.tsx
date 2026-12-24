import { Check, Cloud, Folder, GitBranch, Laptop, TriangleAlert } from 'lucide-react';
import { useState } from 'react';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Table, TableBody, TableCaption, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import type { GitBranches } from '../../shared/api.js';
import { useAppLanguage, useT } from '../i18n/LanguageProvider.js';
import { useScopedId } from '../navigation/tabScope.js';
import { CleanupBanner, type CleanupOffer } from './CleanupBanner.js';
import { branchMatches, formatDateTime, relativeTime, shortSha, trackText } from './format.js';

function Track({ ahead, behind, upstream }: { ahead: number | null; behind: number | null; upstream: string | null }) {
  const t = useT();
  if (upstream === null) return <span className="text-xs text-muted-foreground">{t('git.branches.noUpstream')}</span>;
  const track = trackText(ahead, behind);
  return (
    <span className="inline-flex flex-wrap items-center gap-x-2">
      <span className="font-mono text-xs">{upstream}</span>
      {track !== null ? <span className="text-xs tabular-nums">{track}</span> : null}
    </span>
  );
}

/** The default branch's row first; the others keep their order. */
function defaultFirst<T>(rows: T[], isDefault: (row: T) => boolean): T[] {
  return [...rows.filter(isDefault), ...rows.filter((row) => !isDefault(row))];
}

const DEFAULT_ROW = 'bg-default-row hover:bg-default-row';

/**
 * Local and remote branches. A row opens that ref in Commits; it never checks anything out. "Current" is the
 * viewed worktree's HEAD; "In worktree" names the checkout that holds a branch.
 */
export function BranchesPanel({
  branches,
  defaultBranch,
  onOpenRef,
  worktreeName,
  cleanup,
}: {
  branches: GitBranches;
  /** The default branch's name, from `default_remote_head`. */
  defaultBranch: string | null;
  onOpenRef: (ref: string) => void;
  /** The label of the worktree a path belongs to, for the "In worktree" tooltip. */
  worktreeName: (path: string) => string;
  /** The cleanup offer; absent when the CLI has no cleanup or nothing can be cleaned up. */
  cleanup?: CleanupOffer | undefined;
}) {
  const t = useT();
  const scoped = useScopedId();
  const language = useAppLanguage().resolved;
  const [filter, setFilter] = useState('');
  const isDefaultLocal = (branch: { name: string }) => defaultBranch !== null && branch.name === defaultBranch;
  const isDefaultRemote = (branch: { remote: string; name: string }) => branches.default_remote_head !== null && `${branch.remote}/${branch.name}` === branches.default_remote_head;
  const local = defaultFirst(branches.local.filter((branch) => branchMatches(branch.name, branch.subject, filter)), isDefaultLocal);
  const remote = defaultFirst(branches.remote.filter((branch) => branchMatches(`${branch.remote}/${branch.name}`, branch.subject, filter)), isDefaultRemote);
  const fetched = branches.fetched_at !== null ? t('git.branches.fetchedAgo', { when: relativeTime(branches.fetched_at, Date.now(), language) }) : t('git.branches.fetchedNever');

  return (
    <div className="space-y-5">
      {cleanup !== undefined ? <CleanupBanner offer={cleanup} /> : null}
      <Input
        type="search"
        value={filter}
        placeholder={t('git.branches.filter')}
        aria-label={t('git.branches.filter')}
        className="w-72 max-w-full"
        onChange={(event) => setFilter(event.target.value)}
      />

      {branches.detached ? (
        <p className="text-sm text-muted-foreground">{t('git.branches.detachedNote')}</p>
      ) : null}

      <section aria-labelledby={scoped('git-local-heading')} className="space-y-2">
        <div className="flex items-baseline justify-between gap-3">
          <h3 id={scoped('git-local-heading')} className="flex items-center gap-1.5 text-sm font-semibold">
            <Laptop className="size-4" aria-hidden="true" />
            {t('git.branches.local')}
          </h3>
          <span className="text-xs text-muted-foreground">{local.length}</span>
        </div>
        {local.length === 0 ? (
          <p className="rounded-xl border border-dashed py-6 text-center text-sm text-muted-foreground">
            {branches.local.length === 0 ? t('git.branches.noneLocal') : t('git.branches.noMatchLocal')}
          </p>
        ) : (
          <Card className="gap-0 py-0">
            <div className="overflow-x-auto">
              <Table className="min-w-[44rem]">
                <TableCaption className="sr-only">{t('git.branches.local')}</TableCaption>
                <TableHeader>
                  <TableRow>
                    <TableHead scope="col">{t('git.branches.col.branch')}</TableHead>
                    <TableHead scope="col">{t('git.branches.col.upstream')}</TableHead>
                    <TableHead scope="col">{t('git.branches.col.lastCommit')}</TableHead>
                    <TableHead scope="col">{t('git.branches.col.updated')}</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {local.map((branch) => (
                    <TableRow key={branch.name} className={isDefaultLocal(branch) ? DEFAULT_ROW : undefined}>
                      <TableCell className="max-w-[20rem]">
                        <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                          <Button
                            variant="link"
                            size="sm"
                            className="h-auto min-w-0 p-0 font-mono"
                            aria-label={t('git.branches.showCommits', { name: branch.name })}
                            onClick={() => onOpenRef(branch.name)}
                          >
                            <span className="truncate">{branch.name}</span>
                          </Button>
                          {branch.name === branches.current ? (
                            <Badge variant="default">
                              <Check aria-hidden="true" />
                              {t('git.branches.current')}
                            </Badge>
                          ) : null}
                          {branch.name === defaultBranch ? <Badge variant="outline">{t('git.branches.default')}</Badge> : null}
                          {branch.worktree !== null ? (
                            <Badge variant="outline" title={branch.worktree}>
                              <Folder aria-hidden="true" />
                              {t('git.branches.inWorktree')}
                              <span className="sr-only">: {worktreeName(branch.worktree)}</span>
                            </Badge>
                          ) : null}
                          {branch.gone ? (
                            <Badge variant="outline" className="border-warning text-foreground">
                              <TriangleAlert aria-hidden="true" />
                              {t('git.branches.upstreamGone')}
                            </Badge>
                          ) : null}
                        </div>
                      </TableCell>
                      <TableCell>
                        <Track ahead={branch.ahead} behind={branch.behind} upstream={branch.upstream} />
                      </TableCell>
                      <TableCell className="max-w-[22rem]">
                        <div className="flex items-center gap-2">
                          <code className="rounded bg-muted px-1 py-0.5 font-mono text-xs">{shortSha(branch.sha)}</code>
                          <span className="truncate text-sm" title={branch.subject}>
                            {branch.subject}
                          </span>
                        </div>
                      </TableCell>
                      <TableCell className="whitespace-nowrap text-sm tabular-nums text-muted-foreground" title={formatDateTime(branch.committed_at)}>
                        {relativeTime(branch.committed_at, Date.now(), language)}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          </Card>
        )}
      </section>

      <section aria-labelledby={scoped('git-remote-heading')} className="space-y-2">
        <div className="flex flex-wrap items-baseline justify-between gap-x-3">
          <h3 id={scoped('git-remote-heading')} className="flex items-center gap-1.5 text-sm font-semibold">
            <Cloud className="size-4" aria-hidden="true" />
            {t('git.branches.remote')}
          </h3>
          <span className="flex items-center gap-1 text-xs text-muted-foreground">
            <Cloud className="size-3.5" aria-hidden="true" />
            {fetched}
          </span>
        </div>
        {remote.length === 0 ? (
          <p className="rounded-xl border border-dashed py-6 text-center text-sm text-muted-foreground">
            {branches.remote.length === 0 ? t('git.branches.noneRemote') : t('git.branches.noMatchRemote')}
          </p>
        ) : (
          <Card className="gap-0 py-0">
            <div className="overflow-x-auto">
              <Table className="min-w-[44rem]">
                <TableCaption className="sr-only">{t('git.branches.remote')}</TableCaption>
                <TableHeader>
                  <TableRow>
                    <TableHead scope="col">{t('git.branches.col.branch')}</TableHead>
                    <TableHead scope="col">{t('git.branches.col.lastCommit')}</TableHead>
                    <TableHead scope="col">{t('git.branches.col.updated')}</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {remote.map((branch) => {
                    const name = `${branch.remote}/${branch.name}`;
                    return (
                      <TableRow key={name} className={isDefaultRemote(branch) ? DEFAULT_ROW : undefined}>
                        <TableCell className="max-w-[20rem]">
                          <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                            <Button variant="link" size="sm" className="h-auto min-w-0 p-0 font-mono" aria-label={t('git.branches.showCommits', { name })} onClick={() => onOpenRef(name)}>
                              <GitBranch aria-hidden="true" />
                              <span className="truncate">{name}</span>
                            </Button>
                            {isDefaultRemote(branch) ? <Badge variant="outline">{t('git.branches.default')}</Badge> : null}
                          </div>
                        </TableCell>
                        <TableCell className="max-w-[22rem]">
                          <div className="flex items-center gap-2">
                            <code className="rounded bg-muted px-1 py-0.5 font-mono text-xs">{shortSha(branch.sha)}</code>
                            <span className="truncate text-sm" title={branch.subject}>
                              {branch.subject}
                            </span>
                          </div>
                        </TableCell>
                        <TableCell className="whitespace-nowrap text-sm tabular-nums text-muted-foreground" title={formatDateTime(branch.committed_at)}>
                          {relativeTime(branch.committed_at, Date.now(), language)}
                        </TableCell>
                      </TableRow>
                    );
                  })}
                </TableBody>
              </Table>
            </div>
          </Card>
        )}
      </section>
      {branches.truncated ? <p className="text-xs text-muted-foreground">{t('git.branches.cut')}</p> : null}
    </div>
  );
}
