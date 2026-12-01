import { CircleCheck } from 'lucide-react';

import { Card } from '@/components/ui/card';
import type { GitStatus } from '../../shared/api.js';
import { changeSections, statusDiffKind } from './format.js';
import { FileRow } from './FileRow.js';

const CAPTIONS = {
  conflicted: 'Working tree',
  staged: 'Index vs HEAD',
  unstaged: 'Working tree vs index',
  untracked: 'Not tracked by git',
} as const;

/** Staged, unstaged and untracked files of the viewed worktree, conflicted first. Nothing here changes them. */
export function ChangesPanel({ projectId, worktree, status, version }: { projectId: string; worktree: string; status: GitStatus; version: string }) {
  const sections = changeSections(status);
  if (sections.length === 0) {
    return (
      <div className="flex flex-col items-center gap-2 rounded-xl border border-dashed py-10 text-center">
        <CircleCheck className="size-6 text-success" aria-hidden="true" />
        <p className="text-sm font-medium">Working tree clean</p>
        <p className="max-w-md text-sm text-muted-foreground">This worktree has no staged, unstaged or untracked files.</p>
      </div>
    );
  }
  return (
    <div className="space-y-5">
      {sections.map((section) => (
        <section key={section.id} aria-labelledby={`git-changes-${section.id}`} className="space-y-2">
          <div className="flex flex-wrap items-baseline justify-between gap-x-3">
            <h3 id={`git-changes-${section.id}`} className="text-sm font-semibold">
              {section.title}
            </h3>
            <span className="text-xs text-muted-foreground">{section.note}</span>
          </div>
          <Card className="gap-0 overflow-hidden py-0">
            <ul aria-labelledby={`git-changes-${section.id}`}>
              {section.files.map((file) => (
                <FileRow
                  key={`${section.id}:${file.path}`}
                  projectId={projectId}
                  worktree={worktree}
                  file={file}
                  target={{ kind: statusDiffKind(section.id) }}
                  caption={CAPTIONS[section.id]}
                  version={version}
                />
              ))}
            </ul>
          </Card>
        </section>
      ))}
      {status.truncated ? <p className="text-xs text-muted-foreground">This list is cut at 2,000 files per section.</p> : null}
    </div>
  );
}
