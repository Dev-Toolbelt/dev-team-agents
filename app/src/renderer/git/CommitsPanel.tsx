import { ChevronRight, Info, Loader2, Search, TriangleAlert } from 'lucide-react';
import { useCallback, useEffect, useId, useRef, useState } from 'react';

import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import type { GitBranches, GitCommitSummary, GitLogPage, OperationResult } from '../../shared/api.js';
import { SELECT_CLASS } from '../formStyles.js';
import { useT } from '../i18n/LanguageProvider.js';
import { Problem } from '../Problem.js';
import { unreachable } from '../useOperation.js';
import { CommitFiles, type GitCache } from './CommitFiles.js';
import { CopyHash, copyMessage, type CopyState } from './CopyHash.js';
import { counted, currentTip, formatDateTime, normalizeQuery, QUERY_MAX, refOptions, unavailableNotice } from './format.js';
import { Slot } from './Slot.js';

/** How long typing pauses before the filter is sent. */
export const FILTER_DEBOUNCE_MS = 300;

type Failure = Extract<OperationResult<GitLogPage>, { ok: false }>;

interface Listing {
  readonly commits: readonly GitCommitSummary[];
  /** `null` on a repository with no commit yet. */
  readonly tip: string | null;
  readonly nextSkip: number | null;
  readonly scanned: number;
  readonly query: string | null;
}

function mergeCommits(existing: readonly GitCommitSummary[], more: readonly GitCommitSummary[]): readonly GitCommitSummary[] {
  const seen = new Set(existing.map((commit) => commit.sha));
  return [...existing, ...more.filter((commit) => !seen.has(commit.sha))];
}

function listingOf(page: GitLogPage, before: readonly GitCommitSummary[]): Listing {
  return { commits: mergeCommits(before, page.commits), tip: page.tip, nextSkip: page.next_skip, scanned: page.scanned, query: page.query };
}

/**
 * The commit log of one ref, 50 at a time and anchored to the `tip` the first page returned, so new commits
 * never shift a page. The filter is a literal search done by the CLI over that same history.
 */
export function CommitsPanel({
  projectId,
  worktree,
  gitRef,
  onRef,
  branches,
  headSha,
  headLabel,
  active,
  refreshToken,
  cache,
}: {
  projectId: string;
  worktree: string;
  /** `null` is the viewed worktree's HEAD. */
  gitRef: string | null;
  onRef: (ref: string | null) => void;
  branches: GitBranches | null;
  headSha: string | null;
  headLabel: string;
  /** This sub-tab and the Git tab are both on show. */
  active: boolean;
  refreshToken: number;
  cache: GitCache;
}) {
  const t = useT();
  const [input, setInput] = useState('');
  const [query, setQuery] = useState<string | null>(null);
  const [listing, setListing] = useState<Listing | null>(null);
  const [failure, setFailure] = useState<Failure | null>(null);
  const [unavailable, setUnavailable] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [more, setMore] = useState(false);
  const [copy, setCopy] = useState<{ short: string; state: CopyState }>({ short: '', state: 'idle' });
  const copyTimer = useRef<number | undefined>(undefined);
  const [expanded, setExpanded] = useState<ReadonlySet<string>>(new Set());
  const [nonce, setNonce] = useState(0);
  const generation = useRef(0);
  const shownRef = useRef(gitRef);
  const listId = useId();

  useEffect(() => () => window.clearTimeout(copyTimer.current), []);

  function copied(short: string, state: CopyState) {
    window.clearTimeout(copyTimer.current);
    setCopy({ short, state });
    copyTimer.current = window.setTimeout(() => setCopy({ short: '', state: 'idle' }), 2500);
  }

  useEffect(() => {
    const timer = window.setTimeout(() => setQuery(normalizeQuery(input)), FILTER_DEBOUNCE_MS);
    return () => window.clearTimeout(timer);
  }, [input]);

  // A refresh while another sub-tab is on show reloads this one when it is next shown.
  const seenToken = useRef(refreshToken);
  useEffect(() => {
    if (!active || seenToken.current === refreshToken) return;
    seenToken.current = refreshToken;
    setNonce((n) => n + 1);
  }, [active, refreshToken]);

  // Page 1 for this worktree, ref and filter. A response for an earlier request is dropped, and so is a
  // "load more" still in flight: its answer would be discarded, so its busy state ends here, not there.
  // A new filter keeps the previous list (dimmed) until its page arrives; another ref starts empty.
  useEffect(() => {
    const mine = ++generation.current;
    setLoading(true);
    setMore(false);
    window.clearTimeout(copyTimer.current);
    setCopy({ short: '', state: 'idle' });
    setFailure(null);
    setUnavailable(null);
    if (shownRef.current !== gitRef) setListing(null);
    shownRef.current = gitRef;
    void window.devteam
      .gitLog(projectId, worktree, { skip: 0, ...(gitRef !== null ? { ref: gitRef } : {}), ...(query !== null ? { query } : {}) })
      .catch((error: unknown) => unreachable(error))
      .then((result) => {
        if (generation.current !== mine) return;
        setLoading(false);
        if (!result.ok) {
          setListing(null);
          setFailure(result);
        } else if (!result.data.available) {
          setListing(null);
          setUnavailable(result.data.reason);
        } else setListing(listingOf(result.data, []));
      });
    return () => {
      generation.current += 1;
    };
  }, [projectId, worktree, gitRef, query, nonce]);

  const loadMore = useCallback(() => {
    if (listing === null || listing.nextSkip === null) return;
    const mine = generation.current;
    setMore(true);
    void window.devteam
      .gitLog(projectId, worktree, { skip: listing.nextSkip, ...(listing.tip !== null ? { tip: listing.tip } : {}), ...(gitRef !== null ? { ref: gitRef } : {}), ...(query !== null ? { query } : {}) })
      .catch((error: unknown) => unreachable(error))
      .then((result) => {
        if (generation.current !== mine) return;
        setMore(false);
        if (!result.ok) setFailure(result);
        else if (!result.data.available) setUnavailable(result.data.reason);
        else {
          setFailure(null);
          setListing(listingOf(result.data, listing.commits));
        }
      });
  }, [listing, projectId, worktree, gitRef, query]);

  function toggle(sha: string) {
    setExpanded((previous) => {
      const next = new Set(previous);
      if (!next.delete(sha)) next.add(sha);
      return next;
    });
  }

  const options = branches !== null ? refOptions(branches, t) : [];
  const now = currentTip(gitRef, branches, headSha);
  const moved = listing !== null && listing.tip !== null && now !== null && now !== '' && now !== listing.tip;
  const refName = gitRef ?? headLabel;

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
        <div className="flex flex-wrap items-center gap-3">
          <div className="relative">
            <Search className="pointer-events-none absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
            <Input
              type="search"
              value={input}
              maxLength={QUERY_MAX}
              placeholder={t('git.commits.filterPlaceholder')}
              aria-label={t('git.commits.filterLabel')}
              className="w-72 max-w-full pl-8"
              onChange={(event) => setInput(event.target.value)}
            />
          </div>
          <label className="flex items-center gap-2 text-xs text-muted-foreground">
            {t('git.commits.branch')}
            <select
              className={`${SELECT_CLASS} w-64 max-w-full font-mono`}
              aria-label={t('git.commits.browse')}
              value={gitRef ?? ''}
              onChange={(event) => onRef(event.target.value === '' ? null : event.target.value)}
            >
              <option value="">{t('git.commits.headOption', { label: headLabel })}</option>
              {(['Local', 'Remote'] as const).map((group) => {
                const inGroup = options.filter((option) => option.group === group);
                return inGroup.length === 0 ? null : (
                  <optgroup key={group} label={t(group === 'Local' ? 'git.group.local' : 'git.group.remote')}>
                    {inGroup.map((option) => (
                      <option key={option.value} value={option.value}>
                        {option.label}
                      </option>
                    ))}
                  </optgroup>
                );
              })}
            </select>
          </label>
        </div>
        <p className="text-xs text-muted-foreground" aria-live="polite">
          {listing === null || loading
            ? ''
            : query !== null
              ? counted(t, 'git.commits.matchesOne', 'git.commits.matchesMany', listing.commits.length, { scanned: listing.scanned })
              : counted(t, 'git.commits.loadedOne', 'git.commits.loadedMany', listing.commits.length)}
        </p>
      </div>

      {failure !== null ? (
        <div className="space-y-2">
          <Problem problem={failure} />
          <Button variant="outline" size="sm" onClick={() => setNonce((n) => n + 1)}>
            {t('git.tryAgain')}
          </Button>
        </div>
      ) : null}

      {unavailable !== null ? (
        <Alert className="border-warning text-foreground">
          <TriangleAlert />
          <AlertTitle>{unavailableNotice(unavailable, t).title}</AlertTitle>
          <AlertDescription>
            {unavailableNotice(unavailable, t).body}
            <Button variant="outline" size="sm" className="ml-3" onClick={() => setNonce((n) => n + 1)}>
              {t('git.tryAgain')}
            </Button>
          </AlertDescription>
        </Alert>
      ) : null}

      <span role="status" className={copy.state === 'failed' ? 'block text-xs text-muted-foreground' : 'sr-only'}>
        {copyMessage(copy.state, t)}
      </span>

      {loading ? (
        <p role="status" className={`flex items-center gap-2 text-sm text-muted-foreground ${listing === null ? 'py-6' : 'py-1'}`}>
          <Loader2 className="size-4 animate-spin" aria-hidden="true" />
          {t('git.commits.reading', { name: refName })}
        </p>
      ) : null}

      {listing !== null ? (
        <Card className={`gap-0 overflow-hidden py-0 ${loading ? 'opacity-60' : ''}`} aria-busy={loading}>
          {moved ? (
            <div role="status" className="flex flex-wrap items-center gap-2 border-b bg-info/10 px-4 py-2 text-sm">
              <Info className="size-4 text-info" aria-hidden="true" />
              <span>
                <Slot text={t('git.commits.moved')} slots={{ ref: <span className="font-mono">{refName}</span> }} />
              </span>
              <Button variant="ghost" size="xs" onClick={() => setNonce((n) => n + 1)}>
                {t('git.commits.reload')}
              </Button>
            </div>
          ) : null}
          {listing.commits.length === 0 ? (
            <div className="space-y-2 px-4 py-8 text-center text-sm text-muted-foreground">
              {query === null ? (
                <p>{t('git.commits.none')}</p>
              ) : (
                <p>{t('git.commits.noMatch', { query, scanned: listing.scanned })}</p>
              )}
            </div>
          ) : (
            <ul id={listId} aria-label={t('git.commits.listLabel', { name: refName })}>
              {listing.commits.map((commit) => {
                const open = expanded.has(commit.sha);
                const detail = `${listId}-${commit.sha}`;
                return (
                  <li key={commit.sha} className="border-b last:border-b-0">
                    <div className="relative flex flex-wrap items-center gap-x-3 gap-y-1 px-3 py-2 transition-colors hover:bg-muted/60 has-[button:focus-visible]:bg-muted/60">
                      <Button
                        variant="ghost"
                        size="icon-xs"
                        className="static after:absolute after:inset-0 focus-visible:ring-0 focus-visible:after:ring-2 focus-visible:after:ring-inset focus-visible:after:ring-ring"
                        aria-expanded={open}
                        aria-controls={detail}
                        aria-label={t(open ? 'git.commits.hideDetails' : 'git.commits.showDetails', { short: commit.short, subject: commit.subject })}
                        onClick={() => toggle(commit.sha)}
                      >
                        <ChevronRight className={open ? 'rotate-90 transition-transform' : 'transition-transform'} aria-hidden="true" />
                      </Button>
                      <span className="relative z-10">
                        <CopyHash short={commit.short} state={copy.short === commit.short ? copy.state : 'idle'} onResult={(state) => copied(commit.short, state)} />
                      </span>
                      <span className="min-w-0 flex-1 basis-64 truncate text-sm" title={commit.subject}>
                        {commit.subject}
                      </span>
                      <span className="max-w-[12rem] truncate text-sm text-muted-foreground" title={commit.author_name}>
                        {commit.author_name}
                      </span>
                      <span className="whitespace-nowrap text-xs tabular-nums text-muted-foreground">{formatDateTime(commit.committed_at)}</span>
                    </div>
                    <div id={detail} hidden={!open} className="border-t bg-muted/30 px-4 py-3 sm:pl-12">
                      {open ? <CommitFiles projectId={projectId} worktree={worktree} sha={commit.sha} cache={cache} /> : null}
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
          {listing.nextSkip !== null ? (
            <div className="flex flex-wrap items-center justify-center gap-3 border-t p-3">
              {query !== null && listing.commits.length < 50 ? (
                <span className="text-xs text-muted-foreground">{t('git.commits.noMoreMatches', { scanned: listing.scanned })}</span>
              ) : null}
              <Button variant="outline" size="sm" disabled={more || loading} aria-busy={more} onClick={loadMore}>
                {more ? <Loader2 className="animate-spin" aria-hidden="true" /> : null}
                {query !== null ? t('git.commits.searchFurther') : t('git.commits.loadMore')}
              </Button>
            </div>
          ) : null}
        </Card>
      ) : null}
    </div>
  );
}
