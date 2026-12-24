import { CircleCheck } from 'lucide-react';

import { Card } from '@/components/ui/card';
import type { GitStatus } from '../../shared/api.js';
import type { MessageKey } from '../../shared/i18n/index.js';
import { useT } from '../i18n/LanguageProvider.js';
import { useScopedId } from '../navigation/tabScope.js';
import { changeSections, statusDiffKind } from './format.js';
import { FileRow } from './FileRow.js';

const CAPTIONS: Readonly<Record<'conflicted' | 'staged' | 'unstaged' | 'untracked', MessageKey>> = {
  conflicted: 'git.changes.caption.conflicted',
  staged: 'git.changes.caption.staged',
  unstaged: 'git.changes.caption.unstaged',
  untracked: 'git.changes.caption.untracked',
};

/** Staged, untracked and unstaged files of the viewed worktree, conflicted first. Nothing here changes them. */
export function ChangesPanel({ projectId, worktree, status, version }: { projectId: string; worktree: string; status: GitStatus; version: string }) {
  const t = useT();
  const scoped = useScopedId();
  const sections = changeSections(status, t);
  if (sections.length === 0) {
    return (
      <div className="flex flex-col items-center gap-2 rounded-xl border border-dashed py-10 text-center">
        <CircleCheck className="size-6 text-success" aria-hidden="true" />
        <p className="text-sm font-medium">{t('git.changes.clean')}</p>
        <p className="max-w-md text-sm text-muted-foreground">{t('git.changes.cleanBody')}</p>
      </div>
    );
  }
  return (
    <div className="space-y-5">
      {sections.map((section) => (
        <section key={section.id} aria-labelledby={scoped(`git-changes-${section.id}`)} className="space-y-2">
          <div className="flex flex-wrap items-baseline justify-between gap-x-3">
            <h3 id={scoped(`git-changes-${section.id}`)} className="text-sm font-semibold">
              {section.title}
            </h3>
            <span className="text-xs text-muted-foreground">{section.note}</span>
          </div>
          <Card className="gap-0 overflow-hidden py-0">
            <ul aria-labelledby={scoped(`git-changes-${section.id}`)}>
              {section.files.map((file) => (
                <FileRow
                  key={`${section.id}:${file.path}`}
                  projectId={projectId}
                  worktree={worktree}
                  file={file}
                  target={{ kind: statusDiffKind(section.id) }}
                  caption={t(CAPTIONS[section.id])}
                  version={version}
                />
              ))}
            </ul>
          </Card>
        </section>
      ))}
      {status.truncated ? <p className="text-xs text-muted-foreground">{t('git.changes.cut')}</p> : null}
    </div>
  );
}
