import { Loader2 } from 'lucide-react';
import { useEffect, useMemo, useRef, useState } from 'react';

import { Button } from '@/components/ui/button';
import { cn } from '@/lib/utils';
import type { GitDiff, GitDiffTarget, OperationResult } from '../../shared/api.js';
import { Problem } from '../Problem.js';
import { unreachable } from '../useOperation.js';
import { diffLines, sameJson, type DiffLineKind } from './format.js';

/** Commit diffs only: the object store does not change, so a (sha, path) answer lives as long as the tab. */
export type DiffCache = Map<string, GitDiff>;

const LINE_CLASS: Readonly<Record<DiffLineKind, string>> = {
  add: 'bg-success/15',
  del: 'bg-destructive/15',
  hunk: 'bg-info/10 text-muted-foreground',
  meta: 'text-muted-foreground',
  context: '',
};

function cacheKey(target: GitDiffTarget, path: string): string | null {
  return target.kind === 'commit' ? `${target.sha}\u0000${path}` : null;
}

type Load = { readonly phase: 'loading' } | { readonly phase: 'done'; readonly result: OperationResult<GitDiff> };

/**
 * One file's diff, as plain text. Every line is a text node: nothing in the diff is parsed as markup, and a
 * `+` / `−` gutter character carries the change besides the colour. Staged and unstaged diffs are read
 * again on every open; only a commit's diff is cached.
 */
export function DiffView({
  projectId,
  worktree,
  target,
  path,
  caption,
  cache,
  version,
}: {
  projectId: string;
  worktree: string;
  target: GitDiffTarget;
  path: string;
  /** The right-hand line of the header, such as `Working tree vs index`. */
  caption: string;
  cache?: DiffCache;
  /** Changes when the working tree may have: every settled status read and every manual Refresh. A staged or unstaged diff is read again then, over the one on show. */
  version?: string;
}) {
  const key = cacheKey(target, path);
  const [load, setLoad] = useState<Load>(() => {
    const hit = key !== null ? cache?.get(key) : undefined;
    return hit !== undefined ? { phase: 'done', result: { ok: true, outcome: 'success', data: hit, command: 'devteam git diff', durationMs: 0 } } : { phase: 'loading' };
  });
  const [nonce, setNonce] = useState(0);
  const first = useRef(true);

  useEffect(() => {
    // A first render that started from a cache hit has nothing to fetch.
    if (first.current) {
      first.current = false;
      if (load.phase === 'done') return undefined;
    }
    let live = true;
    setLoad((previous) => (previous.phase === 'done' && previous.result.ok ? previous : { phase: 'loading' }));
    void window.devteam.gitDiff(projectId, worktree, target, path).then(
      (result) => {
        if (!live) return;
        if (result.ok && key !== null) cache?.set(key, result.data);
        setLoad((previous) => (previous.phase === 'done' && previous.result.ok && result.ok && sameJson(previous.result.data, result.data) ? previous : { phase: 'done', result }));
      },
      (error: unknown) => {
        if (live) setLoad({ phase: 'done', result: unreachable(error) });
      },
    );
    return () => {
      live = false;
    };
    // `target` is rebuilt by callers each render; its identity is the sha and path below.
  }, [projectId, worktree, key, path, target.kind, nonce, version]);

  const data = load.phase === 'done' && load.result.ok ? load.result.data : null;
  const lines = useMemo(() => (data !== null && !data.binary && !data.untracked ? diffLines(data.text) : []), [data]);

  if (load.phase === 'loading') {
    return (
      <p role="status" className="flex items-center gap-2 py-3 text-sm text-muted-foreground">
        <Loader2 className="size-4 animate-spin" aria-hidden="true" />
        Reading the diff of {path}…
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
  const diff = load.result.data;
  let body: React.ReactNode;
  if (diff.untracked) body = <p className="px-3 py-3 text-sm text-muted-foreground">No earlier version to compare. git does not track this file yet.</p>;
  else if (diff.binary) body = <p className="px-3 py-3 text-sm text-muted-foreground">Binary file, no text diff.</p>;
  else if (lines.length === 0) body = <p className="px-3 py-3 text-sm text-muted-foreground">No text changes to show.</p>;
  else {
    body = (
      <pre tabIndex={0} aria-label={`Diff of ${path}`} className="max-h-[min(28rem,55vh)] overflow-auto py-1 font-mono text-xs leading-relaxed">
        {lines.map((line, index) => (
          <span key={index} data-kind={line.kind} className={cn('flex min-w-max px-2', LINE_CLASS[line.kind])}>
            <span className="w-4 shrink-0 select-none text-muted-foreground">
              {line.gutter}
            </span>
            <span className="whitespace-pre">{line.text}</span>
          </span>
        ))}
      </pre>
    );
  }
  return (
    <div className="overflow-hidden rounded-md border bg-background">
      <div className="flex flex-wrap justify-between gap-x-3 gap-y-1 border-b bg-muted/40 px-3 py-1.5 text-xs text-muted-foreground">
        <span className="font-mono">{path}</span>
        <span>{caption}</span>
      </div>
      {body}
      {diff.truncated && !diff.binary && !diff.untracked ? (
        <p className="border-t px-3 py-1.5 text-xs text-muted-foreground">This diff is cut at 5,000 lines or 512 KB. Open the file in your editor to see the rest.</p>
      ) : null}
    </div>
  );
}
