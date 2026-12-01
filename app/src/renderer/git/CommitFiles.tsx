import { Loader2 } from 'lucide-react';
import { useEffect, useState } from 'react';

import { Button } from '@/components/ui/button';
import type { GitCommitDetail, OperationResult } from '../../shared/api.js';
import { Problem } from '../Problem.js';
import { unreachable } from '../useOperation.js';
import type { DiffCache } from './DiffView.js';
import { FileRow } from './FileRow.js';
import { formatDateTime, shortSha, totalsLine } from './format.js';

/** What the Commits panel keeps for the life of the tab. Main keeps 200 file lists, so this stays under it. */
export interface GitCache {
  readonly commits: Map<string, GitCommitDetail>;
  readonly diffs: DiffCache;
}

export const COMMITS_KEPT = 150;

export function newGitCache(): GitCache {
  return { commits: new Map(), diffs: new Map() };
}

function remember(cache: GitCache, detail: GitCommitDetail): void {
  cache.commits.delete(detail.sha);
  cache.commits.set(detail.sha, detail);
  while (cache.commits.size > COMMITS_KEPT) {
    const oldest = cache.commits.keys().next();
    if (oldest.done === true) break;
    cache.commits.delete(oldest.value);
  }
}

type Load = { readonly phase: 'loading' } | { readonly phase: 'done'; readonly result: OperationResult<GitCommitDetail> };

const COMPARED: Readonly<Record<GitCommitDetail['compared_to'], string>> = {
  parent: 'its parent',
  first_parent: 'its first parent',
  root: 'an empty tree',
};

/**
 * The expanded part of a commit row: full message, parents and the file list with per-file diffs. It calls
 * `gitCommit` before any diff, which is what lets main accept that commit's file paths.
 */
export function CommitFiles({ projectId, worktree, sha, cache }: { projectId: string; worktree: string; sha: string; cache: GitCache }) {
  const [load, setLoad] = useState<Load>(() => {
    const hit = cache.commits.get(sha);
    return hit !== undefined ? { phase: 'done', result: { ok: true, outcome: 'success', data: hit, command: 'devteam git commit', durationMs: 0 } } : { phase: 'loading' };
  });
  const [nonce, setNonce] = useState(0);

  useEffect(() => {
    // Main still holds this commit's file list as long as it is in the cache here.
    if (nonce === 0 && cache.commits.has(sha)) return undefined;
    let live = true;
    setLoad({ phase: 'loading' });
    void window.devteam.gitCommit(projectId, sha).then(
      (result) => {
        if (!live) return;
        if (result.ok) remember(cache, result.data);
        setLoad({ phase: 'done', result });
      },
      (error: unknown) => {
        if (live) setLoad({ phase: 'done', result: unreachable(error) });
      },
    );
    return () => {
      live = false;
    };
  }, [projectId, sha, cache, nonce]);

  if (load.phase === 'loading') {
    return (
      <p role="status" className="flex items-center gap-2 py-3 text-sm text-muted-foreground">
        <Loader2 className="size-4 animate-spin" aria-hidden="true" />
        Reading commit {shortSha(sha)}…
      </p>
    );
  }
  if (!load.result.ok) {
    return (
      <div className="space-y-2 py-2">
        <Problem problem={load.result} />
        <Button variant="outline" size="sm" onClick={() => setNonce((n) => n + 1)}>
          Try again
        </Button>
      </div>
    );
  }
  const commit = load.result.data;
  return (
    <div className="space-y-3">
      <pre className="whitespace-pre-wrap font-sans text-sm">{commit.message}</pre>
      <p className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
        <span>
          Author {commit.author_name}, {formatDateTime(commit.authored_at)}
        </span>
        {commit.committer_name !== commit.author_name ? <span>Committer {commit.committer_name}</span> : null}
        <span>
          {commit.parents.length === 0 ? 'No parent (root commit)' : `Parent${commit.parents.length === 1 ? '' : 's'} ${commit.parents.map(shortSha).join(', ')}`}
        </span>
        <span>{totalsLine(commit.files)}</span>
      </p>
      {commit.files.length > 0 ? (
        <>
          <ul aria-label={`Files changed in ${commit.short}`} className="overflow-hidden rounded-md border bg-card">
            {commit.files.map((file) => (
              <FileRow
                key={`${file.orig_path ?? ''}>${file.path}`}
                projectId={projectId}
                worktree={worktree}
                file={file}
                target={{ kind: 'commit', sha: commit.sha }}
                caption={`${commit.short} vs ${COMPARED[commit.compared_to]}`}
                cache={cache.diffs}
              />
            ))}
          </ul>
          {commit.truncated ? <p className="text-xs text-muted-foreground">Only the first 1,000 files are listed.</p> : null}
        </>
      ) : (
        <p className="text-sm text-muted-foreground">This commit changes no files.</p>
      )}
    </div>
  );
}
