import { memo, useId, useState } from 'react';
import { Globe } from 'lucide-react';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { cn } from '@/lib/utils';
import { formatDuration } from '../boardModel.js';
import { useT } from '../i18n/LanguageProvider.js';
import { useCopy } from '../newProject/copy.js';
import { useNow } from '../newProject/useNow.js';
import { toastAnswer } from '../toasts.js';
import { useToolsCopy } from '../tools/copy.js';
import { toolIcon } from '../tools/toolIcons.js';
import { CARD_SURFACE, STATUS_TONES, statusOf } from './runTones.js';
import { StopRunDialog } from './StopRunDialog.js';
import type { RunCardModel } from './runsModel.js';
import { agoText, clockTime, queuedLine, waitedText } from './runsText.js';
import { useRunNames, useRuns } from './RunsProvider.js';

export type RunCardVariant = 'dock' | 'screen';

/** The tool's icon tile: the Static site (any project workflow) gets the globe. */
function Tile({ card, wide, tool }: { card: RunCardModel; wide: boolean; tool: boolean }) {
  const Icon = tool && card.workflow !== null ? toolIcon(card.workflow) : Globe;
  return (
    <span
      className={cn(
        'flex shrink-0 items-center justify-center rounded-lg',
        wide ? 'size-10' : 'size-9',
        card.state === 'waiting' ? 'bg-warning/25 text-warning-foreground' : 'bg-muted text-foreground',
      )}
    >
      <Icon className="size-5" aria-hidden="true" />
    </span>
  );
}

/**
 * One run in any of its five states (running, waiting, queued, not started, finished-unseen). A card is an
 * `<li>`; only its actions are interactive, and it holds no live region: the surface announces (design § 5, § 9).
 */
export const RunCard = memo(function RunCard({ card, variant = 'dock' }: { card: RunCardModel; variant?: RunCardVariant }) {
  const t = useT();
  const COPY = useCopy();
  const TOOLS = useToolsCopy();
  const runs = useRuns();
  const names = useRunNames();
  // The dock and each tab's Runs screen may show the same card at once.
  const headingId = useId();
  const now = useNow(card.state === 'running' || card.state === 'queued' || card.state === 'unseen');
  const [confirm, setConfirm] = useState<'stop' | 'release' | 'remove' | null>(null);
  const status = statusOf(card);
  const tone = STATUS_TONES[status];
  const Icon = tone.icon;
  const wide = variant === 'screen';
  const definition = runs.definitions.find((candidate) => candidate.name === card.workflow);
  const isTool = card.standalone || definition?.kind === 'tool';
  const projectName = card.queue !== null ? names.nameOf(card.path, card.queue.projectId) : names.nameOf(card.path);
  const destination = card.standalone ? t('runs.noProject') : t('runs.card.project', { name: projectName });
  const startTime = card.startedAt === null ? '' : clockTime(card.startedAt);
  const destinationLine = startTime === '' ? destination : t('runs.card.destination', { destination, time: startTime });
  const ended = card.state === 'unseen';
  const open = () => runs.openDetail({ path: card.path, workflow: card.workflow, runId: ended ? card.key : null });

  const stateLine = (() => {
    switch (card.state) {
      case 'running':
        return card.step?.title ?? t('runs.card.starting');
      case 'waiting':
        return card.hasApproval ? t('runs.card.waitingApproval') : t('runs.card.waitingDecision');
      case 'queued':
        return queuedLine(t, card, projectName);
      case 'not-started':
        return card.queue?.problem ?? t('runs.card.notStartedFallback');
      case 'unseen':
        return card.endTone === 'failed' && card.failedStep !== null
          ? t('runs.card.failedAt', { step: card.failedStep.index, title: card.failedStep.title })
          : t(('runs.card.endedAgo.' + (card.endTone ?? 'completed')) as 'runs.card.endedAgo.completed', { ago: agoText(t, card.endedAt, now * 1000) });
    }
  })();

  async function stop() {
    setConfirm(null);
    const refused = isTool ? TOOLS.run.stopRefused : COPY.run.stopRefused;
    try {
      toastAnswer(await window.devteam.workflowStop(card.path), isTool ? TOOLS.run.stopping : COPY.run.stopping, refused, 'workflow-stop');
    } catch (error) {
      toastAnswer({ ok: false, message: String(error) }, '', refused, 'workflow-stop');
    }
  }

  const destructive = 'text-destructive hover:text-destructive';
  const queueId = card.queue?.id ?? null;
  const actions = (() => {
    switch (card.state) {
      case 'running':
      case 'waiting':
        return (
          <>
            <Button type="button" size="sm" variant="outline" aria-label={t('runs.card.detailsLabel', { label: card.label })} onClick={open}>
              {t('runs.card.details')}
            </Button>
            <Button type="button" size="sm" variant="ghost" className={destructive} onClick={() => setConfirm(card.state === 'running' ? 'stop' : 'release')}>
              {t('runs.card.cancel')}
            </Button>
          </>
        );
      case 'queued':
        return (
          <>
            {card.queue?.external === true ? null : (
              <Button type="button" size="sm" variant="outline" onClick={() => runs.openDetail({ path: card.path })}>
                {t('runs.card.seeBlocker')}
              </Button>
            )}
            <Button type="button" size="sm" variant="ghost" className={destructive} onClick={() => setConfirm('remove')}>
              {t('runs.card.removeFromQueue')}
            </Button>
          </>
        );
      case 'not-started':
        return (
          <>
            <Button type="button" size="sm" variant="outline" onClick={() => queueId !== null && void runs.retryQueued(queueId)}>
              {t('runs.card.retry')}
            </Button>
            <Button type="button" size="sm" variant="ghost" className={destructive} onClick={() => queueId !== null && void runs.removeFromQueue(queueId)}>
              {t('runs.card.remove')}
            </Button>
          </>
        );
      case 'unseen':
        return (
          <>
            <Button type="button" size="sm" variant="outline" onClick={open}>
              {card.endTone === 'completed' ? t('runs.card.viewResult') : t('runs.card.viewWhatHappened')}
            </Button>
            <Button type="button" size="sm" variant="ghost" onClick={() => runs.dismiss(card)}>
              {t('runs.card.dismiss')}
            </Button>
          </>
        );
    }
  })();

  return (
    <li aria-labelledby={headingId} className={cn('space-y-3 rounded-lg border', wide ? 'p-4' : 'p-3', CARD_SURFACE[card.state], ended && tone.border)}>
      <div className="flex items-start gap-3">
        <Tile card={card} wide={wide} tool={isTool} />
        <div className="min-w-0 flex-1 space-y-0.5">
          <p id={headingId} className="line-clamp-2 text-sm font-semibold" title={card.label}>
            {card.label}
          </p>
          <p className="truncate text-xs text-muted-foreground" title={card.standalone ? t('runs.card.destinationTitle', { path: card.path }) : destinationLine}>
            {destinationLine}
          </p>
          <p className={cn('text-xs', card.state === 'queued' ? 'line-clamp-2' : 'truncate')} title={stateLine}>
            {stateLine}
          </p>
        </div>
        <div className="flex shrink-0 flex-col items-end gap-1">
          <Badge variant="ghost" className={cn('whitespace-nowrap', tone.chip)}>
            <Icon className={cn(tone.spin === true && 'motion-safe:animate-spin')} aria-hidden="true" />
            {t(('runs.status.' + status) as 'runs.status.running')}
          </Badge>
          {card.state === 'queued' && card.queue !== null && card.queue.total > 1 ? (
            <span className="text-xs text-muted-foreground">{t('runs.card.position', { position: card.queue.position })}</span>
          ) : null}
        </div>
      </div>

      {card.state === 'running' && card.step !== null ? (
        <div className="space-y-1">
          <div
            role="progressbar"
            aria-label={t('runs.card.progressLabel', { label: card.label })}
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={card.progress}
            aria-valuetext={t('runs.card.stepCount', { current: card.step.current, total: card.step.total })}
            className={cn('w-full overflow-hidden rounded-full bg-muted', wide ? 'h-2' : 'h-1.5')}
          >
            <div className="h-full rounded-full bg-primary motion-safe:transition-[width]" style={{ width: `${card.progress}%` }} />
          </div>
          <p className="flex justify-between text-xs text-muted-foreground">
            <span>{t('runs.card.stepCount', { current: card.step.current, total: card.step.total })}</span>
            {card.startedAt !== null ? <span className="font-mono tabular-nums">{formatDuration(now - card.startedAt / 1000)}</span> : null}
          </p>
        </div>
      ) : null}

      {card.state === 'waiting' ? (
        <div className="flex items-center justify-between gap-2 rounded-md bg-warning/20 px-2.5 py-2">
          <p className="text-sm font-medium">{card.hasApproval ? t('runs.card.waitingApproval') : t('runs.card.waitingDecision')}</p>
          <Button type="button" size="sm" onClick={open}>
            {definition !== undefined && definition.kind !== 'tool' ? t('runs.card.reviewLayout') : t('runs.card.review')}
          </Button>
        </div>
      ) : null}

      {card.state === 'queued' && card.queue !== null ? <p className="text-xs text-muted-foreground">{waitedText(t, card.queue.enqueuedAt, now * 1000)}</p> : null}
      {ended && card.endTone === 'completed' && card.fileCount > 0 ? <p className="text-xs text-muted-foreground">{t('runs.card.files', { count: card.fileCount })}</p> : null}

      <div className="flex flex-wrap justify-end gap-2">{actions}</div>

      <StopRunDialog open={confirm === 'stop'} onOpenChange={(next) => setConfirm(next ? 'stop' : null)} tool={isTool} onConfirm={() => void stop()} />
      <Dialog open={confirm === 'release'} onOpenChange={(next) => setConfirm(next ? 'release' : null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{t('runs.stop.waitingTitle')}</DialogTitle>
            <DialogDescription>{t('runs.stop.waitingBody')}</DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => setConfirm(null)}>
              {t('runs.stop.waitingKeep')}
            </Button>
            <Button
              type="button"
              variant="destructive"
              onClick={() => {
                setConfirm(null);
                void runs.stopWaiting(card.path);
              }}
            >
              {t('runs.stop.waitingConfirm')}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
      <Dialog open={confirm === 'remove'} onOpenChange={(next) => setConfirm(next ? 'remove' : null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{t('runs.card.removeTitle')}</DialogTitle>
            <DialogDescription>{t('runs.card.removeBody', { label: card.label })}</DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => setConfirm(null)}>
              {t('runs.card.removeKeep')}
            </Button>
            <Button
              type="button"
              variant="destructive"
              onClick={() => {
                setConfirm(null);
                if (queueId !== null) void runs.removeFromQueue(queueId);
              }}
            >
              {t('runs.card.removeConfirm')}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </li>
  );
});
