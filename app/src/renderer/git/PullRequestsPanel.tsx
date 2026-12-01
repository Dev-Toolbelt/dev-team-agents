import { CircleCheck, ExternalLink, GitPullRequest, Loader2, Search } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Table, TableBody, TableCaption, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import type { GitPr, GitPrState } from '../../shared/api.js';
import { SELECT_CLASS } from '../formStyles.js';
import { Loading, Problem } from '../Problem.js';
import { toastRefusal } from '../toasts.js';
import { useOperation } from '../useOperation.js';
import { formatClock, formatDateTime, prBadge, prMatches, prNotice, prSourceLine, relativeTime } from './format.js';
import { PrDialog } from './PrDialog.js';
import { BranchBadges, StateBadge } from './PrBadges.js';

const STATES: readonly { value: GitPrState; label: string }[] = [
  { value: 'open', label: 'Open' },
  { value: 'merged', label: 'Merged' },
  { value: 'closed', label: 'Closed' },
  { value: 'all', label: 'All' },
];

/** `feat/x` or `owner:feat/x` (a fork's head) belongs to the viewed worktree's branch `feat/x`. */
function isHeadOf(pr: GitPr, branch: string | null): boolean {
  return branch !== null && pr.head !== null && (pr.head === branch || pr.head.endsWith(`:${branch}`));
}

function isPrState(value: string): value is GitPrState {
  return STATES.some((option) => option.value === value);
}

/**
 * Pull requests of the project's GitHub repository. They are repository-wide, so switching worktree only
 * moves the marker; they are read on first open, on Refresh and when the state select changes, never on a timer.
 */
export function PullRequestsPanel({
  projectId,
  active,
  refreshToken,
  viewedBranch,
  onCount,
}: {
  projectId: string;
  active: boolean;
  refreshToken: number;
  viewedBranch: string | null;
  /** The number of open pull requests once known, `null` while it is not; it feeds the sub-tab's badge. */
  onCount?: (count: number | null) => void;
}) {
  const [prState, setPrState] = useState<GitPrState>('open');
  const { state, refreshing, reload } = useOperation(() => window.devteam.gitPrs(projectId, prState), [projectId, prState]);
  const [updatedAt, setUpdatedAt] = useState<Date | null>(null);
  const [query, setQuery] = useState('');
  const [openNumber, setOpenNumber] = useState<number | null>(null);

  const seenToken = useRef(refreshToken);
  useEffect(() => {
    if (!active || seenToken.current === refreshToken) return;
    seenToken.current = refreshToken;
    reload();
    // `reload` is a new closure every render; the token and activity are what decide a reload.
  }, [active, refreshToken]);

  const seenState = useRef(state);
  useEffect(() => {
    if (seenState.current === state) return;
    seenState.current = state;
    if (state.phase === 'done' && state.result.ok) setUpdatedAt(new Date());
    // A reload that no longer lists the open pull request closes its dialog instead of leaving a stale number behind.
    if (state.phase === 'done' && state.result.ok && state.result.data.available) {
      const listed = state.result.data.prs;
      setOpenNumber((current) => (current !== null && !listed.some((pr) => pr.number === current) ? null : current));
    }
  }, [state]);

  // The badge counts open pull requests: it follows the open list, and keeps its last value under another state.
  const countRef = useRef(onCount);
  useEffect(() => {
    countRef.current = onCount;
  });
  useEffect(() => {
    if (prState !== 'open' || state.phase !== 'done') return;
    countRef.current?.(state.result.ok && state.result.data.available ? state.result.data.prs.length : null);
  }, [prState, state]);

  async function openPr(number: number) {
    const opened = await window.devteam.gitOpenPr(projectId, number).catch(() => null);
    if (opened === null) toastRefusal('The pull request was not opened', 'The app could not reach its main process.', 'git-pr');
    else if (!opened.ok) toastRefusal('The pull request was not opened', opened.message, 'git-pr');
  }

  const select = (
    <label className="flex items-center gap-2 text-xs text-muted-foreground">
      State
      <select className={`${SELECT_CLASS} w-36`} aria-label="Pull request state" value={prState} onChange={(event) => {
          if (isPrState(event.target.value)) setPrState(event.target.value);
        }}>
        {STATES.map((option) => (
          <option key={option.value} value={option.value}>
            {option.label}
          </option>
        ))}
      </select>
    </label>
  );

  let body: React.ReactNode;
  if (state.phase === 'loading') body = <Loading what="devteam git prs" />;
  else if (!state.result.ok) {
    body = (
      <div className="space-y-2">
        <Problem problem={state.result} />
        <Button variant="outline" size="sm" onClick={reload}>
          Try again
        </Button>
      </div>
    );
  } else if (!state.result.data.available) {
    const notice = prNotice(state.result.data.reason, state.result.data.host);
    body = (
      <div className="flex flex-col items-center gap-2 rounded-xl border border-dashed py-10 text-center">
        <GitPullRequest className="size-6 text-muted-foreground" aria-hidden="true" />
        <p className="text-sm font-medium">Pull requests are not available</p>
        <p className="max-w-md text-sm text-muted-foreground">{notice.text}</p>
        {notice.retry ? (
          <Button variant="outline" size="sm" onClick={reload}>
            Try again
          </Button>
        ) : null}
      </div>
    );
  } else {
    const data = state.result.data;
    const shown = data.prs.filter((pr) => prMatches(pr, query));
    body =
      data.prs.length === 0 ? (
        <div className="flex flex-col items-center gap-2 rounded-xl border border-dashed py-10 text-center">
          <CircleCheck className="size-6 text-muted-foreground" aria-hidden="true" />
          <p className="text-sm text-muted-foreground">No {prState === 'all' ? '' : `${prState} `}pull requests.</p>
        </div>
      ) : shown.length === 0 ? (
        <p className="rounded-xl border border-dashed py-6 text-center text-sm text-muted-foreground">No pull request matches the search.</p>
      ) : (
        <>
          <Card className="gap-0 py-0">
            <div className="overflow-x-auto">
              <Table className="min-w-[44rem]">
                <TableCaption className="sr-only">{STATES.find((option) => option.value === prState)?.label} pull requests</TableCaption>
                <TableHeader>
                  <TableRow>
                    <TableHead scope="col">Pull request</TableHead>
                    <TableHead scope="col">Branches</TableHead>
                    <TableHead scope="col">Author</TableHead>
                    <TableHead scope="col">State</TableHead>
                    <TableHead scope="col">Updated</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {shown.map((pr) => (
                    <TableRow
                      key={pr.number}
                      className="cursor-pointer"
                      tabIndex={0}
                      aria-haspopup="dialog"
                      aria-label={`Pull request #${pr.number}: ${pr.title}. Show details`}
                      onClick={() => setOpenNumber(pr.number)}
                      onKeyDown={(event) => {
                        if (event.target === event.currentTarget && (event.key === 'Enter' || event.key === ' ')) {
                          event.preventDefault();
                          setOpenNumber(pr.number);
                        }
                      }}
                    >
                      <TableCell className="max-w-[24rem]">
                        <div className="flex items-center gap-2">
                          <Button
                            variant="link"
                            size="sm"
                            className="h-auto shrink-0 p-0"
                            aria-label={`Open pull request #${pr.number} in browser`}
                            onClick={(event) => {
                              event.stopPropagation();
                              void openPr(pr.number);
                            }}
                          >
                            #{pr.number}
                            <ExternalLink aria-hidden="true" />
                          </Button>
                          <span className="truncate text-sm" title={pr.title}>
                            {pr.title}
                          </span>
                          {isHeadOf(pr, viewedBranch) ? <Badge variant="default">This worktree</Badge> : null}
                        </div>
                      </TableCell>
                      <TableCell>
                        <BranchBadges head={pr.head} base={pr.base} />
                      </TableCell>
                      <TableCell className="text-sm">{pr.author ?? '—'}</TableCell>
                      <TableCell>
                        <StateBadge kind={prBadge(pr)} />
                      </TableCell>
                      <TableCell className="whitespace-nowrap text-sm tabular-nums text-muted-foreground" title={formatDateTime(pr.updated_at)}>
                        {relativeTime(pr.updated_at)}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          </Card>
          {data.truncated ? <p className="text-xs text-muted-foreground">Only the newest pull requests are listed.</p> : null}
        </>
      );
  }

  const answer = state.phase === 'done' && state.result.ok && state.result.data.available ? state.result.data : null;
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
        <div className="flex flex-wrap items-center gap-3">
          {select}
          <label className="relative">
            <span className="sr-only">Search pull requests</span>
            <Search className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
            <Input type="search" value={query} placeholder="Search title and description" className="w-72 max-w-full pl-8" onChange={(event) => setQuery(event.target.value)} />
          </label>
        </div>
        <span className="flex items-center gap-2 text-xs text-muted-foreground">
          {refreshing && state.phase === 'done' ? <Loader2 className="size-3.5 animate-spin" aria-hidden="true" /> : null}
          {answer !== null ? prSourceLine(answer.source, answer.repository) : null}
          {answer !== null && updatedAt !== null ? ` · Updated ${formatClock(updatedAt)}` : null}
        </span>
      </div>
      {body}
      <PrDialog
        pr={answer?.prs.find((pr) => pr.number === openNumber) ?? null}
        onClose={() => setOpenNumber(null)}
        onOpenOnGitHub={(number) => void openPr(number)}
      />
    </div>
  );
}
