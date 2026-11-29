import { CheckCircle2, Circle, CircleAlert, CircleSlash, Hand, Loader2 } from 'lucide-react';

import { cn } from '@/lib/utils';
import type { WorkflowStepStatus } from '../../shared/api.js';
import { COPY } from './copy.js';

const ICONS: Readonly<Record<WorkflowStepStatus, { readonly Icon: typeof Circle; readonly tone: string; readonly spin?: boolean }>> = {
  pending: { Icon: Circle, tone: 'text-muted-foreground' },
  running: { Icon: Loader2, tone: 'text-primary', spin: true },
  done: { Icon: CheckCircle2, tone: 'text-emerald-600 dark:text-emerald-400' },
  failed: { Icon: CircleAlert, tone: 'text-destructive' },
  'needs-input': { Icon: Hand, tone: 'text-amber-700 dark:text-amber-400' },
  interrupted: { Icon: CircleSlash, tone: 'text-amber-700 dark:text-amber-400' },
};

/** The status as an icon and as a word: colour is never the only cue. */
export function StepStatus({ status }: { status: WorkflowStepStatus }) {
  const { Icon, tone, spin } = ICONS[status];
  return (
    <span className={cn('inline-flex items-center gap-1.5 text-xs font-medium', tone)}>
      <Icon className={cn('size-4', spin === true && 'motion-safe:animate-spin')} aria-hidden="true" />
      {COPY.run.status[status]}
    </span>
  );
}
