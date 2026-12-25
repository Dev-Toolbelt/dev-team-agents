import { type ReactNode, type RefObject } from 'react';
import { Coins, Cpu, FolderGit2, GitBranch } from 'lucide-react';

import { Badge } from '@/components/ui/badge';
import { Dialog, DialogBody, DialogContent, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import { useT } from '../i18n/LanguageProvider.js';
import type { MessageKey } from '../../shared/i18n/index.js';
import { costLabel, displayedCost, nodeTokensLabel } from '../canvasModel.js';
import {
  cardKey,
  formatDateTime,
  formatDuration,
  formatDurationMinutes,
  isRunning,
  splitAgentTask,
  stepDurations,
  taskTitle,
  timeInColumn,
  type KanbanItem,
} from '../boardModel.js';
import { providerLabel, ProviderIcon } from '../providers/ProviderIcon.js';
import type { BoardColumn, BoardTask, GraphNode } from '../../shared/api.js';
import { ModelCostTable } from './ModelCostTable.js';
import { PrBadge } from './PrBadge.js';
import { AgentBadge, DirectBadge, FailedBadge, IssueBadge, InterruptedBadge, ReviewBadge, StaleBadge, AbandonedBadge } from './TaskBadges.js';

const COLUMN_KEY: Readonly<Record<BoardColumn, MessageKey>> = {
  todo: 'board.step.pending',
  in_progress: 'board.step.in_progress',
  in_review: 'board.step.in_review',
  pr_created: 'board.step.pr_created',
  done: 'board.step.completed',
};

const KIND_KEY: Readonly<Record<BoardTask['kind'], MessageKey>> = {
  agent: 'board.detail.kindAgent',
  direct: 'board.detail.kindDirect',
  todo: 'board.detail.kindTodo',
};

/** An empty value: a muted dash that a screen reader says as "None". */
export function NoValue() {
  const t = useT();
  return (
    <span className="text-muted-foreground">
      <span aria-hidden="true">-</span>
      <span className="sr-only">{t('board.detail.none')}</span>
    </span>
  );
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section aria-label={title} className="space-y-2">
      <h3 className="text-xs font-semibold tracking-wide text-muted-foreground uppercase">{title}</h3>
      {children}
    </section>
  );
}

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="grid grid-cols-[7.5rem_minmax(0,1fr)] items-start gap-3 text-sm">
      <dt className="text-muted-foreground">{label}</dt>
      <dd className="flex min-w-0 flex-wrap items-center gap-1.5 break-words [overflow-wrap:anywhere]">{children}</dd>
    </div>
  );
}

function Moment({ epoch }: { epoch: number | null }) {
  if (epoch === null) return <NoValue />;
  return (
    <time dateTime={new Date(epoch * 1000).toISOString()} className="tabular-nums">
      {formatDateTime(epoch)}
    </time>
  );
}

/**
 * Everything the board knows about one task, read-only. The task is looked up in the live kanban
 * view on every render by its owner (`item`), so a snapshot that changes or removes it is
 * reflected here; the caller closes the dialog once the task leaves the view.
 */
export function TaskDetailDialog({
  item,
  projectId,
  node,
  now,
  asOf,
  board,
  onClose,
}: {
  item: KanbanItem | null;
  projectId: string;
  node: GraphNode | undefined;
  now: number;
  asOf?: number | undefined;
  /** The board that opened the dialog: another tab may hold a card with the same key. */
  board: RefObject<HTMLElement | null>;
  onClose: () => void;
}) {
  return (
    <Dialog open={item !== null} onOpenChange={(open) => (open ? undefined : onClose())}>
      {item === null ? null : <TaskDetail item={item} projectId={projectId} node={node} now={now} asOf={asOf} board={board} />}
    </Dialog>
  );
}

function TaskDetail({
  item,
  projectId,
  node,
  now,
  asOf,
  board,
}: {
  item: KanbanItem;
  projectId: string;
  node: GraphNode | undefined;
  now: number;
  asOf?: number | undefined;
  board: RefObject<HTMLElement | null>;
}) {
  const t = useT();
  const { session, task } = item;
  const running = isRunning(session, task);
  const split = task.kind === 'agent' ? splitAgentTask(task.content) : null;
  const title = taskTitle(session, task);
  const format = task.column === 'in_progress' ? formatDuration : formatDurationMinutes;
  const clock = running ? now : 0;
  const inColumn = timeInColumn(session, task, clock, running, asOf);
  const steps = stepDurations(task, clock, running, inColumn, asOf, t).filter((step) => step.status !== 'completed');
  const where = session.branch;
  const request = (link: { type: 'pr' | 'ref'; index: number; expect: string }) => ({
    project_id: projectId,
    session_id: session.session_id,
    task_key: task.key,
    link,
  });
  const statuses: { readonly key: string; readonly badge: ReactNode; readonly text: string }[] = [];
  if (task.failed) statuses.push({ key: 'failed', badge: <FailedBadge />, text: t('board.badge.failedTitle') });
  if (task.interrupted) statuses.push({ key: 'interrupted', badge: <InterruptedBadge />, text: t('board.badge.interruptedTitle') });
  if (task.review !== null && task.column === 'in_review') {
    const text =
      task.review.state === 'findings'
        ? t('board.badge.findingsHint')
        : task.review.state === 'pending'
          ? t('board.badge.reviewPendingHint')
          : task.review.state === 'unknown'
            ? t('board.detail.reviewUnknownHint')
            : t('board.badge.reviewUnreadHint');
    statuses.push({ key: 'review', badge: <ReviewBadge review={task.review} />, text });
  }
  if (task.stale) statuses.push({ key: 'stale', badge: <StaleBadge />, text: t('board.badge.staleTitle') });
  if (task.abandoned) statuses.push({ key: 'abandoned', badge: <AbandonedBadge />, text: t('board.badge.abandonedTitle') });
  const key = cardKey(session.session_id, task.key);

  return (
    <DialogContent
      aria-describedby={undefined}
      className="gap-0 overflow-hidden p-0 sm:max-w-2xl"
      onCloseAutoFocus={(event) => {
        // No trigger element: hand focus back to the card the dialog was opened from.
        const card = Array.from(board.current?.querySelectorAll<HTMLElement>('[data-card]') ?? []).find((each) => each.dataset['card'] === key);
        const opener = card?.querySelector<HTMLElement>('[data-card-open]');
        if (opener !== null && opener !== undefined) {
          event.preventDefault();
          opener.focus();
        }
      }}
    >
      <DialogHeader className="gap-3 border-b p-6 pr-12">
        <DialogTitle className="text-base leading-snug break-words [overflow-wrap:anywhere]">{title}</DialogTitle>
        <div className="flex flex-wrap items-center gap-1.5">
          {task.kind === 'agent' ? <AgentBadge name={split?.agent ?? null} /> : null}
          {task.kind === 'direct' ? <DirectBadge /> : null}
          {task.kind === 'todo' ? <Badge variant="outline">{t(KIND_KEY.todo)}</Badge> : null}
          <Badge variant="secondary">{t(COLUMN_KEY[task.column])}</Badge>
        </div>
      </DialogHeader>
      <DialogBody className="mx-0 space-y-6 px-6 py-5">
        <Section title={t('board.detail.status')}>
          {statuses.length === 0 ? (
            <NoValue />
          ) : (
            <ul className="space-y-2">
              {statuses.map((each) => (
                <li key={each.key} className="flex flex-wrap items-center gap-2 text-sm">
                  {each.badge}
                  <span className="text-muted-foreground">{each.text}</span>
                </li>
              ))}
            </ul>
          )}
        </Section>

        <Section title={t('board.detail.details')}>
          <dl className="space-y-2">
            <Row label={t('board.detail.kind')}>{t(KIND_KEY[task.kind])}</Row>
            <Row label={t('board.detail.agent')}>{split?.agent ?? (task.agent_type !== null && task.agent_type !== '' ? task.agent_type : <NoValue />)}</Row>
            <Row label={t('board.detail.session')}>
              <ProviderIcon provider={session.provider} decorative />
              <span>{providerLabel(session.provider)}</span>
              <span className="text-muted-foreground">{session.title ?? session.session_id.slice(0, 8)}</span>
            </Row>
            <Row label={t('board.detail.branch')}>
              {where === null ? (
                <NoValue />
              ) : (
                <span className="inline-flex items-center gap-1 font-mono">
                  <GitBranch className="size-3.5" aria-hidden="true" />
                  {where}
                </span>
              )}
            </Row>
            <Row label={t('board.detail.worktree')}>
              {task.worktree === null ? (
                <NoValue />
              ) : (
                <span className="inline-flex items-center gap-1 font-mono">
                  <FolderGit2 className="size-3.5 shrink-0 text-info" aria-hidden="true" />
                  {task.worktree.path}
                  {task.worktree.branch !== null ? ` (${task.worktree.branch})` : ''}
                </span>
              )}
            </Row>
            <Row label={t('board.detail.pullRequest')}>
              {task.pr === null ? <NoValue /> : <PrBadge pr={task.pr} request={request({ type: 'pr', index: 0, expect: String(task.pr.number) })} />}
            </Row>
            <Row label={t('board.detail.issues')}>
              {task.refs.length === 0 ? (
                <NoValue />
              ) : (
                task.refs.map((issue, index) => (
                  <IssueBadge key={`${issue.url}:${index}`} issue={issue} request={request({ type: 'ref', index, expect: issue.key })} />
                ))
              )}
            </Row>
            <Row label={t('board.detail.review')}>{task.review !== null ? <ReviewBadge review={task.review} /> : <NoValue />}</Row>
            <Row label={t('board.card.createdAt')}>
              <Moment epoch={task.created_at} />
            </Row>
            <Row label={t('board.card.finishedAt')}>
              <Moment epoch={task.completed_at} />
            </Row>
          </dl>
        </Section>

        <Section title={t('board.detail.usage')}>
          {node === undefined ? <NoValue /> : <Usage node={node} />}
        </Section>

        <Section title={t('board.card.timePerStep')}>
          {steps.length === 0 ? (
            <NoValue />
          ) : (
            <Table className="text-xs tabular-nums">
              <TableHeader>
                <TableRow>
                  <TableHead className="h-8 px-2">{t('board.detail.step')}</TableHead>
                  <TableHead className="h-8 px-2 text-right">{t('board.detail.duration')}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {steps.map((step) => (
                  <TableRow key={step.status}>
                    <TableCell className="px-2 py-1.5">
                      {step.label}
                      {step.current ? ' ' + t('board.card.now') : ''}
                    </TableCell>
                    <TableCell className="px-2 py-1.5 text-right">{format(step.seconds)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </Section>

        {task.kind === 'direct' ? (
          <Section title={t('board.detail.prompts', { count: task.turns.length })}>
            {task.turns.length === 0 ? (
              <NoValue />
            ) : (
              <ol className="space-y-2">
                {task.turns.map((turn, index) => (
                  <li key={`${turn.at}-${index}`} className="rounded-md border bg-muted/40 p-2 text-sm break-words [overflow-wrap:anywhere]">
                    <span className="mb-0.5 block text-xs text-muted-foreground">{t('board.detail.promptN', { n: index + 1 })}</span>
                    {turn.text === '' ? <span title={t('board.direct.notCaptured')}>{'—'}</span> : turn.text}
                  </li>
                ))}
              </ol>
            )}
          </Section>
        ) : null}
      </DialogBody>
    </DialogContent>
  );
}

function Usage({ node }: { node: GraphNode }) {
  const t = useT();
  return (
    <div className="space-y-3">
      <dl className="space-y-2">
        <Row label={t('board.detail.model')}>
          {node.model === null ? (
            <NoValue />
          ) : (
            <Badge variant="outline" className="max-w-full border-info font-mono text-foreground">
              <Cpu aria-hidden="true" />
              <span className="truncate">{node.model}</span>
            </Badge>
          )}
        </Row>
        <Row label={t('board.detail.tokens')}>
          <Badge variant="secondary" className="tabular-nums">
            <Coins aria-hidden="true" />
            {nodeTokensLabel(node, t)}
          </Badge>
        </Row>
        <Row label={t('board.detail.estimate')}>{costLabel(displayedCost(node), t)}</Row>
      </dl>
      {node.model_costs !== undefined && node.model_costs.length > 0 ? <ModelCostTable entries={node.model_costs} /> : null}
    </div>
  );
}
