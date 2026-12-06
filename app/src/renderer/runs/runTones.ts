import { CheckCircle2, CircleAlert, CircleSlash, Clock, Hand, Loader2, OctagonX, type LucideIcon } from 'lucide-react';

import type { RunCardModel } from './runsModel.js';

export type RunStatus = 'running' | 'waiting' | 'queued' | 'notStarted' | 'completed' | 'failed' | 'cancelled' | 'interrupted';

/** One word and one icon per status, so colour is never the only cue (design § 3.2). The tone classes are the app's tokens. */
export const STATUS_TONES: Readonly<Record<RunStatus, { readonly icon: LucideIcon; readonly chip: string; readonly spin?: boolean; readonly border: string }>> = {
  running: { icon: Loader2, chip: 'bg-info/15 text-branch-head', spin: true, border: 'border-l-info' },
  waiting: { icon: Hand, chip: 'bg-warning text-warning-foreground', border: 'border-l-warning' },
  queued: { icon: Clock, chip: 'bg-muted text-muted-foreground', border: 'border-l-border' },
  notStarted: { icon: CircleAlert, chip: 'bg-destructive/10 text-foreground', border: 'border-l-destructive' },
  completed: { icon: CheckCircle2, chip: 'bg-success/15 text-emerald-700 dark:text-emerald-400', border: 'border-l-success' },
  failed: { icon: CircleAlert, chip: 'bg-destructive/10 text-foreground', border: 'border-l-destructive' },
  cancelled: { icon: OctagonX, chip: 'bg-muted text-muted-foreground', border: 'border-l-border' },
  interrupted: { icon: CircleSlash, chip: 'bg-merged/12 text-merged', border: 'border-l-merged' },
};

export function statusOf(card: RunCardModel): RunStatus {
  switch (card.state) {
    case 'waiting':
      return 'waiting';
    case 'running':
      return 'running';
    case 'queued':
      return 'queued';
    case 'not-started':
      return 'notStarted';
    case 'unseen':
      return card.endTone ?? 'completed';
  }
}

/** The card surface per state (design § 5). */
export const CARD_SURFACE: Readonly<Record<RunCardModel['state'], string>> = {
  waiting: 'border-warning bg-warning/10',
  running: 'bg-card',
  queued: 'bg-muted/40',
  'not-started': 'border-destructive/50 bg-destructive/5',
  unseen: 'bg-card border-l-[3px]',
};
