import { memo } from 'react';
import type { Node, NodeProps } from '@xyflow/react';
import { Activity, Bot, ChevronDown, ChevronRight, CircleAlert, CircleCheck, CircleHelp, Pause, UserRound } from 'lucide-react';

import { Hint } from '@/components/ui/tooltip';
import { formatDateTime } from '../boardModel.js';
import { costLabel, frameTokensLabel, turnTitle, type TraceProblem } from '../canvasModel.js';
import { useT } from '../i18n/LanguageProvider.js';
import type { MessageKey } from '../../shared/i18n/index.js';
import { ProviderIcon, providerLabel } from '../providers/ProviderIcon.js';
import { PrBadge } from './PrBadge.js';
import type { BoardSessionStatus, GraphGroup } from '../../shared/api.js';

export type CanvasGroupData = {
  readonly group: GraphGroup;
  readonly projectId: string;
  readonly sessionId: string;
  readonly collapsed: boolean;
  /** Nodes not drawn because this frame is collapsed. */
  readonly hidden: number;
  /** The CLI drew this session without its trace: none was found, or it could not be read. */
  readonly traceProblem: TraceProblem | null;
  readonly dimmed: boolean;
  readonly onToggle: (id: string, shownCollapsed: boolean) => void;
};

export type CanvasFlowGroup = Node<CanvasGroupData, 'canvasGroup'>;

interface SessionStatusStyle {
  readonly icon: typeof Activity;
  readonly label: MessageKey;
  /** The frame's border: a finished session reads green, one waiting on the user amber. */
  readonly border: string;
  readonly text: string;
  /** Says what the status means, where the word alone does not. */
  readonly hint: MessageKey | null;
}

export const SESSION_STATUS: Readonly<Record<BoardSessionStatus, SessionStatusStyle>> = {
  active: { icon: Activity, label: 'board.group.active', border: 'border-info/60', text: 'text-info', hint: null },
  idle: { icon: Pause, label: 'board.group.idle', border: 'border-warning', text: 'text-[var(--canvas-warning-text)]', hint: 'board.group.idleHint' },
  ended: { icon: CircleCheck, label: 'board.group.ended', border: 'border-success/70', text: 'text-[var(--canvas-success-text)]', hint: null },
};

const TRACE_PROBLEM_TEXT: Readonly<Record<TraceProblem, MessageKey>> = {
  missing: 'board.group.traceMissing',
  unreadable: 'board.group.traceUnreadable',
};

function ToggleButton({ collapsed, name, onClick }: { collapsed: boolean; name: string; onClick: () => void }) {
  const t = useT();
  return (
    <button
      type="button"
      aria-expanded={!collapsed}
      aria-label={t(collapsed ? 'board.group.expand' : 'board.group.collapse', { name })}
      onClick={(event) => {
        event.stopPropagation();
        onClick();
      }}
      className="nodrag nopan inline-flex shrink-0 items-center rounded-sm p-0.5 text-muted-foreground hover:bg-accent focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:outline-hidden"
    >
      {collapsed ? <ChevronRight className="size-4" aria-hidden="true" /> : <ChevronDown className="size-4" aria-hidden="true" />}
    </button>
  );
}

function SessionStatusChip({ status, icon: Icon }: { status: SessionStatusStyle; icon: typeof Activity }) {
  const t = useT();
  const chip = (
    <span className={`nodrag nopan ml-auto inline-flex shrink-0 items-center gap-1 font-medium ${status.text}`} data-slot="session-status">
      <Icon className="size-3.5" aria-hidden="true" />
      <span>{t(status.label)}</span>
      {status.hint !== null ? <span className="sr-only">{'. ' + t(status.hint)}</span> : null}
    </span>
  );
  return status.hint === null ? chip : <Hint content={t(status.hint)}>{chip}</Hint>;
}

/** A session frame (provider, status, branch, PRs, token total) or a turn frame inside it. */
function CanvasGroupView({ data }: NodeProps<CanvasFlowGroup>) {
  const t = useT();
  const { group, collapsed, hidden, traceProblem, dimmed, onToggle, projectId, sessionId } = data;
  if (group.kind === 'turn') {
    const title = turnTitle(group);
    const OriginIcon = group.prompt_origin === 'user' ? UserRound : group.prompt_origin === 'model' ? Bot : CircleHelp;
    const originLabel =
      group.prompt_origin === 'user' ? t('board.group.userPrompt') : group.prompt_origin === 'model' ? t('board.group.modelPrompt') : t('board.group.originUnknown');
    return (
      <div
        className={`h-full w-full rounded-md border border-border/80 bg-[var(--canvas-frame-turn)] ${dimmed ? 'opacity-40' : ''}`}
        data-kind="turn"
      >
        <div className="flex h-10 items-center gap-2 px-3 text-xs">
          <ToggleButton collapsed={collapsed} name={t('board.group.turnName', { title })} onClick={() => onToggle(group.id, collapsed)} />
          <OriginIcon className="size-3.5 shrink-0 text-muted-foreground" aria-label={originLabel} />
          <span className="min-w-0 truncate font-semibold" title={title}>
            {title}
          </span>
          {group.at !== null ? (
            <time className="shrink-0 text-muted-foreground tabular-nums" dateTime={new Date(group.at * 1000).toISOString()}>
              {formatDateTime(group.at)}
            </time>
          ) : null}
          <span className="ml-auto shrink-0 text-muted-foreground tabular-nums">{frameTokensLabel(group, t)}</span>
          <span className="shrink-0 text-muted-foreground tabular-nums">{costLabel(group.cost, t)}</span>
          {collapsed && hidden > 0 ? (
            <span className="shrink-0 rounded-full bg-muted px-1.5 font-medium tabular-nums">{t('board.group.hidden', { count: hidden })}</span>
          ) : null}
        </div>
      </div>
    );
  }
  const status = group.status === null ? null : SESSION_STATUS[group.status];
  const StatusIcon = status?.icon;
  return (
    <div
      className={`h-full w-full rounded-lg border-2 ${status?.border ?? 'border-border'} bg-[var(--canvas-frame-session)] ${dimmed ? 'opacity-40' : ''}`}
      data-kind="session"
      data-session-status={group.status ?? undefined}
    >
      <div className="space-y-1 px-3 pt-2.5 text-xs">
        <div className="flex items-center gap-2">
          <ToggleButton collapsed={collapsed} name={t('board.group.sessionName', { label: group.label })} onClick={() => onToggle(group.id, collapsed)} />
          {group.provider !== null ? (
            <>
              <ProviderIcon provider={group.provider} decorative />
              <span className="sr-only">{providerLabel(group.provider)}</span>
            </>
          ) : null}
          <span className="min-w-0 truncate text-sm font-semibold" title={group.label}>
            {group.label}
          </span>
          {status !== null && StatusIcon !== undefined ? <SessionStatusChip status={status} icon={StatusIcon} /> : null}
        </div>
        <div className="flex items-center gap-3 pl-6 text-muted-foreground">
          <span className="min-w-0 truncate font-mono">{group.branch ?? t('board.noBranch')}</span>
          <span className="shrink-0 tabular-nums">{frameTokensLabel(group, t)}</span>
          <span className="shrink-0 tabular-nums">{costLabel(group.cost, t)}</span>
          {group.prs.length > 0 ? (
            <span className="nodrag nopan flex shrink-0 items-center gap-1.5">
              {group.prs.map((pr, index) => (
                <PrBadge
                  key={`${pr.url}:${index}`}
                  pr={pr}
                  request={{ project_id: projectId, session_id: sessionId, task_key: null, link: { type: 'pr', index, expect: String(pr.number) } }}
                />
              ))}
            </span>
          ) : null}
          {collapsed && hidden > 0 ? (
            <span className="ml-auto shrink-0 rounded-full bg-muted px-1.5 font-medium text-foreground tabular-nums">{t('board.group.hidden', { count: hidden })}</span>
          ) : null}
        </div>
        {traceProblem !== null && !collapsed ? (
          <p className="flex items-center gap-1 pl-6 text-warning-foreground dark:text-warning" role="note">
            <CircleAlert className="size-3.5 shrink-0" aria-hidden="true" />
            {t(TRACE_PROBLEM_TEXT[traceProblem])}
          </p>
        ) : null}
      </div>
    </div>
  );
}

export const CanvasGroup = memo(CanvasGroupView);
