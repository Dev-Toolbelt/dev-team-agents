import { CircleX, GitMerge, GitPullRequest, GitPullRequestDraft } from 'lucide-react';

import { Badge } from '@/components/ui/badge';
import { useT } from '../i18n/LanguageProvider.js';
import type { PrBadge } from './format.js';

export function StateBadge({ kind }: { kind: PrBadge }) {
  const t = useT();
  switch (kind) {
    case 'open':
      return (
        <Badge variant="outline">
          <GitPullRequest className="text-success" aria-hidden="true" />
          {t('git.pr.state.open')}
        </Badge>
      );
    case 'draft':
      return (
        <Badge variant="outline">
          <GitPullRequestDraft aria-hidden="true" />
          {t('git.pr.state.draft')}
        </Badge>
      );
    case 'merged':
      return (
        <Badge variant="outline">
          <GitMerge aria-hidden="true" />
          {t('git.pr.state.merged')}
        </Badge>
      );
    case 'closed':
      return (
        <Badge variant="outline">
          <CircleX aria-hidden="true" />
          {t('git.pr.state.closed')}
        </Badge>
      );
  }
}

/** `head → base`: the head in `--branch-head` (blue), the base in `--branch-base` (warm grey), both AA in each theme. */
export function BranchBadges({ head, base }: { head: string | null; base: string | null }) {
  const t = useT();
  if (head === null || base === null) return <span className="text-xs text-muted-foreground">—</span>;
  return (
    <span className="inline-flex flex-wrap items-center gap-1.5">
      <span className="sr-only">{`${t('git.pr.from')} `}</span>
      <Badge variant="outline" className="border-branch-head font-mono text-branch-head">
        {head}
      </Badge>
      <span aria-hidden="true">→</span>
      <span className="sr-only">{` ${t('git.pr.into')} `}</span>
      <Badge variant="outline" className="border-branch-base font-mono text-branch-base">
        {base}
      </Badge>
    </span>
  );
}
