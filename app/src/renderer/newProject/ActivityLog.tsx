import { memo, useEffect, useRef } from 'react';

import { cn } from '@/lib/utils';
import type { WorkflowActivityEntry } from '../../shared/api.js';
import { COPY } from './copy.js';

/** Within this many pixels of the end counts as "at the bottom". */
const BOTTOM_SLACK = 24;

/** The step's activity, oldest first. It follows new lines only while the reader is at the bottom. */
export const ActivityLog = memo(function ActivityLog({ entries, label }: { entries: readonly WorkflowActivityEntry[]; label: string }) {
  const box = useRef<HTMLDivElement>(null);
  const atBottom = useRef(true);
  // The newest line's number, not the count: the count stops changing once the kept lines hit their cap.
  const lastSeq = entries.at(-1)?.seq;

  useEffect(() => {
    const element = box.current;
    if (element !== null && atBottom.current) element.scrollTop = element.scrollHeight;
  }, [lastSeq]);

  return (
    <div
      ref={box}
      role="log"
      tabIndex={0}
      aria-label={label}
      onScroll={(event) => {
        const element = event.currentTarget;
        atBottom.current = element.scrollHeight - element.scrollTop - element.clientHeight <= BOTTOM_SLACK;
      }}
      className="max-h-72 overflow-auto rounded-md border bg-muted/40 p-2 font-mono text-xs outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50"
    >
      {entries.length === 0 ? (
        <p className="text-muted-foreground">{COPY.run.noActivity}</p>
      ) : (
        <ul className="space-y-1.5 leading-relaxed">
          {entries.map((entry) => (
            <li key={entry.seq} className={cn('break-words', entry.level === 'error' && 'text-destructive', entry.level === 'warn' && 'text-amber-700 dark:text-amber-400')}>
              {entry.level === 'info' ? null : <span className="font-semibold">{COPY.run.level[entry.level]}: </span>}
              {entry.message}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
});
