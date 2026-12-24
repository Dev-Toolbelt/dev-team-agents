import { forwardRef } from 'react';

import { cn } from '@/lib/utils';
import { GitBranchIcon } from '../git/octicons.js';
import { Slot } from '../git/Slot.js';
import { useT } from '../i18n/LanguageProvider.js';
import { useScopedId } from '../navigation/tabScope.js';

/**
 * The stacks of one isolated worktree, under a heading that names it relative to the project root.
 * `highlighted` is set for a moment when the Git tab sent the person here for this worktree.
 */
export const WorktreeGroup = forwardRef<HTMLElement, { path: string; label: string; highlighted: boolean; children: React.ReactNode }>(function WorktreeGroup(
  { path, label, highlighted, children },
  ref,
) {
  const t = useT();
  const scoped = useScopedId();
  const headingId = scoped(`docker-worktree-${path.replace(/[^A-Za-z0-9_-]/g, '-')}`);
  return (
    <section
      ref={ref}
      aria-labelledby={headingId}
      data-docker-worktree={path}
      data-highlighted={highlighted ? 'true' : undefined}
      className={cn('space-y-3 rounded-xl border border-transparent p-2 transition-colors', highlighted && 'border-primary bg-primary/5')}
    >
      <h4 id={headingId} tabIndex={-1} className="flex min-w-0 items-center gap-2 text-sm font-semibold outline-none">
        <GitBranchIcon className="size-4 shrink-0 text-muted-foreground" />
        <span className="min-w-0 break-all">
          <Slot text={t('git.docker.group.title')} slots={{ label: <span className="font-mono">{label}</span> }} />
        </span>
      </h4>
      {children}
    </section>
  );
});
