import { Bot, CircleSlash, Clock, ExternalLink, FolderGit2, Pencil, TriangleAlert, Unplug, XCircle } from 'lucide-react';

import { Badge } from '@/components/ui/badge';
import { Hint } from '@/components/ui/tooltip';
import { useT } from '../i18n/LanguageProvider.js';
import { destinationOf, openTaskLink as openLink } from '../taskLinks.js';
import { LINK_BUTTON_CLASS } from './PrBadge.js';
import type { BoardRef, BoardReview, BoardWorktree, OpenTaskLinkRequest } from '../../shared/api.js';

/** The explanation is in the text too, not only in `title`, so keyboard and screen-reader users get it. */
export function BadgeHint({ text }: { text: string }) {
  return <span className="sr-only">{`. ${text}`}</span>;
}

export function StaleBadge({ count }: { count?: number }) {
  const t = useT();
  return (
    <Badge variant="outline" className="border-warning text-foreground" title={t('board.badge.staleTitle')}>
      <Clock aria-hidden="true" />
      {count === undefined ? t('board.badge.stale') : t('board.badge.staleCount', { count })}
    </Badge>
  );
}

export function AgentBadge({ name }: { name: string | null }) {
  const t = useT();
  return (
    <Badge variant="outline" className="border-info text-foreground" title={t('board.badge.agentTitle')}>
      <Bot aria-hidden="true" />
      {t('board.badge.agent') + (name === null ? '' : ': ' + name)}
    </Badge>
  );
}

/**
 * Shown only when the task was started in a linked worktree. A button rather than a focusable
 * image, so the tooltip opens from the keyboard on an element whose role says it can take focus;
 * it does nothing when pressed. Its name carries the same text as the tooltip on purpose: the path
 * must be reachable with the tooltip closed, at the cost of a screen reader possibly repeating it
 * while the tooltip is open and describes the button.
 */
export function WorktreeMark({ worktree }: { worktree: BoardWorktree }) {
  const t = useT();
  const text =
    worktree.branch !== null
      ? t('board.badge.worktreeBranch', { path: worktree.path, branch: worktree.branch })
      : t('board.badge.worktree', { path: worktree.path });
  return (
    <Hint content={text}>
      <button
        type="button"
        aria-label={text}
        className="inline-flex items-center rounded-sm text-info focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:outline-hidden"
      >
        <FolderGit2 className="size-3.5" aria-hidden="true" />
      </button>
    </Hint>
  );
}

export function DirectBadge() {
  const t = useT();
  return (
    <Badge variant="outline" className="border-info text-foreground" title={t('board.badge.directTitle')}>
      <Pencil aria-hidden="true" />
      {t('board.badge.direct')}
    </Badge>
  );
}

export function IssueBadge({ issue, request, className }: { issue: BoardRef; request: OpenTaskLinkRequest; className?: string }) {
  const t = useT();
  const name = t('board.badge.openIssue', { key: issue.key });
  const destination = destinationOf(issue.url);
  return (
    <Hint content={destination === '' ? name : name + ' (' + destination + ')'}>
      <button
        type="button"
        aria-label={name}
        onClick={() => void openLink(request)}
        className={className === undefined ? LINK_BUTTON_CLASS : `${LINK_BUTTON_CLASS} ${className}`}
      >
        {issue.key}
        <ExternalLink className="size-3" aria-hidden="true" />
      </button>
    </Hint>
  );
}

export function InterruptedBadge() {
  const t = useT();
  return (
    <Badge variant="outline" className="border-warning text-foreground" title={t('board.badge.interruptedTitle')}>
      <CircleSlash aria-hidden="true" />
      {t('board.badge.interrupted')}
    </Badge>
  );
}

export function FailedBadge() {
  const t = useT();
  return (
    <Badge variant="outline" className="border-destructive text-foreground" title={t('board.badge.failedTitle')}>
      <XCircle aria-hidden="true" />
      {t('board.badge.failed')}
    </Badge>
  );
}

export function FindingsBadge({ label }: { label: string }) {
  const t = useT();
  const hint = t('board.badge.findingsHint');
  return (
    <Badge variant="outline" className="border-destructive text-foreground" title={hint}>
      <TriangleAlert aria-hidden="true" />
      {label}
      <BadgeHint text={hint} />
    </Badge>
  );
}

/** The sentence a findings count reads as; no count says only that there are findings. */
export function findingsSentence(count: number | null | undefined, t: ReturnType<typeof useT>): string {
  if (count === null || count === undefined || count === 0) return t('board.badge.findings');
  return t(count === 1 ? 'board.badge.findingsOne' : 'board.badge.findingsMany', { count });
}

/**
 * The card's findings badge: the icon and the count only. The sentence and the hint are the tooltip
 * and the accessible name, so the meaning is not left to the icon and the colour.
 */
export function FindingsIconBadge({ count }: { count: number | null | undefined }) {
  const t = useT();
  const sentence = findingsSentence(count, t);
  const hint = t('board.badge.findingsHint');
  const shown = count !== null && count !== undefined && count > 0 ? count : null;
  return (
    <Hint content={`${sentence}. ${hint}`}>
      <Badge variant="outline" className="border-destructive text-foreground tabular-nums">
        <TriangleAlert aria-hidden="true" />
        {shown === null ? null : <span aria-hidden="true">{shown}</span>}
        <span className="sr-only">{sentence}</span>
        <BadgeHint text={hint} />
      </Badge>
    </Hint>
  );
}

/** The review badge: the state is always in the words (or the tooltip), never only in the colour. */
export function ReviewBadge({ review, compact = false }: { review: BoardReview; compact?: boolean }) {
  const t = useT();
  if (review.state === 'findings') {
    return compact ? <FindingsIconBadge count={review.findings} /> : <FindingsBadge label={findingsSentence(review.findings, t)} />;
  }
  if (review.state === 'unknown') {
    return (
      <Badge variant="outline" className="border-info text-foreground">
        <Clock aria-hidden="true" />
        {t('board.badge.inReview')}
      </Badge>
    );
  }
  const hint = review.state === 'pending' ? t('board.badge.reviewPendingHint') : t('board.badge.reviewUnreadHint');
  return (
    <Badge variant="outline" className="border-warning text-foreground" title={hint}>
      <Clock aria-hidden="true" />
      {review.state === 'pending' ? t('board.badge.awaitingReview') : t('board.badge.resultNotRead')}
      <BadgeHint text={hint} />
    </Badge>
  );
}

/** The overview's badge, with its count. */
export function AbandonedBadge({ count }: { count?: number }) {
  const t = useT();
  return (
    <Badge variant="outline" className="border-destructive text-foreground" title={t('board.badge.abandonedTitle')}>
      <TriangleAlert aria-hidden="true" />
      {count === undefined ? t('board.badge.abandoned') : t('board.badge.abandonedCount', { count })}
    </Badge>
  );
}

/** The card's abandoned badge: an icon of its own, with the title as tooltip and the word as the name. */
export function AbandonedIconBadge() {
  const t = useT();
  const hint = t('board.badge.abandonedTitle');
  return (
    <Hint content={hint}>
      <Badge variant="outline" className="border-destructive text-foreground">
        <Unplug aria-hidden="true" />
        <span className="sr-only">{t('board.badge.abandoned')}</span>
        <BadgeHint text={hint} />
      </Badge>
    </Hint>
  );
}
