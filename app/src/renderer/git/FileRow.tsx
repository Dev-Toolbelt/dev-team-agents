import { useId, useState } from 'react';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import type { GitDiffTarget, GitFileChange } from '../../shared/api.js';
import { DiffView, type DiffCache } from './DiffView.js';
import { changeWord, fileLabel, formatStat, pathParts } from './format.js';

export function ChangeBadge({ letter }: { letter: string }) {
  const word = changeWord(letter);
  return (
    <Badge variant={letter === 'U' ? 'destructive' : 'outline'} className="w-9 font-mono" title={word}>
      <span aria-hidden="true">{letter}</span>
      <span className="sr-only">{word}</span>
    </Badge>
  );
}

function PathText({ path }: { path: string }) {
  const { dir, base } = pathParts(path);
  return (
    <>
      <span className="text-muted-foreground">{dir}</span>
      {base}
    </>
  );
}

/**
 * One changed file with its inline diff toggle, shared by Changes and a commit's file list. The diff
 * mounts on first open and is read from the CLI then, and again on every status read and Refresh; closing it unmounts it, so a working-tree diff is never shown stale on the next open.
 */
export function FileRow({
  projectId,
  worktree,
  file,
  target,
  caption,
  cache,
  version,
}: {
  projectId: string;
  worktree: string;
  file: GitFileChange;
  target: GitDiffTarget;
  caption: string;
  cache?: DiffCache;
  /** Passed to the open diff so it is read again when the working tree may have changed. */
  version?: string;
}) {
  const [open, setOpen] = useState(false);
  const slot = useId();
  const stat = formatStat(file);
  return (
    <li className="border-b last:border-b-0">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 px-3 py-2">
        <ChangeBadge letter={file.change} />
        <span className="min-w-0 flex-1 break-all font-mono text-sm" title={fileLabel(file)}>
          {file.orig_path !== null ? (
            <>
              <PathText path={file.orig_path} />
              <span className="text-muted-foreground"> → </span>
            </>
          ) : null}
          <PathText path={file.path} />
        </span>
        {stat !== null ? (
          <span className="text-xs tabular-nums">
            <span className="text-success">{stat.add}</span> <span className="text-destructive">{stat.del}</span>
          </span>
        ) : file.binary ? (
          <span className="text-xs text-muted-foreground">binary</span>
        ) : null}
        <Button
          variant="ghost"
          size="xs"
          aria-expanded={open}
          aria-controls={slot}
          aria-label={`${open ? 'Hide' : 'View'} diff of ${fileLabel(file)}`}
          onClick={() => setOpen((value) => !value)}
        >
          {open ? 'Hide diff' : 'View diff'}
        </Button>
      </div>
      <div id={slot} hidden={!open} className="px-3 pb-3">
        {open ? (
          <DiffView
            projectId={projectId}
            worktree={worktree}
            target={target}
            path={file.path}
            caption={caption}
            {...(version !== undefined ? { version } : {})}
            {...(cache !== undefined ? { cache } : {})}
          />
        ) : null}
      </div>
    </li>
  );
}
