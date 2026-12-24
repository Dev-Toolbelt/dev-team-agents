import { memo, useLayoutEffect, useRef, useState } from 'react';
import { ChevronRight } from 'lucide-react';

import { cn } from '@/lib/utils';
import type { WorkflowActivityEntry } from '../../shared/api.js';
import { useScopedId } from '../navigation/tabScope.js';
import { useCopy } from './copy.js';

/** Within this many pixels of the end counts as "at the bottom". */
const BOTTOM_SLACK = 24;

const LEVEL_CLASS = {
  info: '',
  warn: 'text-amber-700 dark:text-amber-400',
  error: 'text-destructive',
} as const;

/**
 * The step's activity, oldest first. The box follows new lines until the reader scrolls up, and
 * follows again once they scroll back to the end. A line that has more to show than fits (the
 * command behind a shell line, a file's full path) is cut to one row and opens when clicked.
 */
export const ActivityLog = memo(function ActivityLog({ entries, label }: { entries: readonly WorkflowActivityEntry[]; label: string }) {
  const COPY = useCopy();
  const scopedId = useScopedId();
  const box = useRef<HTMLDivElement>(null);
  const following = useRef(true);
  // Where the box was at its last scroll, to tell the reader scrolling up from the content growing.
  const lastTop = useRef(0);
  const [open, setOpen] = useState<ReadonlySet<number>>(() => new Set());
  // The newest line's number, not the count: the count stops changing once the kept lines hit their cap.
  const lastSeq = entries.at(-1)?.seq;

  const atEnd = (element: HTMLElement) => element.scrollHeight - element.scrollTop - element.clientHeight <= BOTTOM_SLACK;

  // Before paint, so a new line never shows for a frame below the fold.
  useLayoutEffect(() => {
    const element = box.current;
    if (element === null || !following.current) return;
    // The box sits higher than where it was last seen: the reader scrolled up and that scroll's
    // event has not arrived yet. It is theirs, and jumping to the end now would undo it.
    if (element.scrollTop < lastTop.current - 1 && !atEnd(element)) {
      following.current = false;
      lastTop.current = element.scrollTop;
      return;
    }
    element.scrollTop = element.scrollHeight;
    lastTop.current = element.scrollTop;
  }, [lastSeq]);

  // Opening a line is reading it, so the box stops following; but a detail short enough to leave
  // the box at its end moves nothing and sends no scroll event, and there it goes on following.
  useLayoutEffect(() => {
    const element = box.current;
    if (element !== null && atEnd(element)) following.current = true;
  }, [open]);

  function toggle(seq: number) {
    // Opening a line is reading it: the box stops following until the reader goes back to the end.
    if (!open.has(seq)) following.current = false;
    setOpen((previous) => {
      const next = new Set(previous);
      if (!next.delete(seq)) next.add(seq);
      return next;
    });
  }

  return (
    <div
      ref={box}
      role="log"
      tabIndex={0}
      aria-label={label}
      onScroll={(event) => {
        const element = event.currentTarget;
        const top = element.scrollTop;
        // Only a move up is the reader's: new lines make the content taller without moving the
        // box, and a scroll event for the box's own jump to the end may arrive after more lines
        // did. Reaching the end, however it happened, resumes following.
        if (atEnd(element)) following.current = true;
        else if (top < lastTop.current) following.current = false;
        lastTop.current = top;
      }}
      // No scroll anchoring: once the kept lines hit their cap, each new line drops the oldest one,
      // and a browser that shifts the box to keep its place would read as the reader scrolling up.
      className="max-h-72 overflow-auto rounded-md border bg-muted/40 p-2 font-mono text-xs outline-none [overflow-anchor:none] focus-visible:ring-[3px] focus-visible:ring-ring/50"
    >
      {entries.length === 0 ? (
        <p className="text-muted-foreground">{COPY.run.noActivity}</p>
      ) : (
        <ul className="space-y-1.5 leading-relaxed">
          {entries.map((entry) => {
            const level = entry.level === 'info' ? null : <span className="font-semibold">{COPY.run.level[entry.level]}: </span>;
            if (entry.detail === undefined) {
              return (
                // Indented by the width of a control's chevron, so every line's text starts in one column.
                <li key={entry.seq} className={cn('pl-4 break-words', LEVEL_CLASS[entry.level])}>
                  {level}
                  {entry.message}
                </li>
              );
            }
            const expanded = open.has(entry.seq);
            const detailId = scopedId(`activity-detail-${String(entry.seq)}`);
            return (
              <li key={entry.seq} className={LEVEL_CLASS[entry.level]}>
                <button
                  type="button"
                  aria-expanded={expanded}
                  aria-controls={expanded ? detailId : undefined}
                  onClick={() => toggle(entry.seq)}
                  className="flex w-full items-center gap-1 rounded-sm text-left outline-none hover:bg-muted focus-visible:ring-[3px] focus-visible:ring-ring/50"
                >
                  <ChevronRight className={cn('size-3 shrink-0 text-muted-foreground motion-safe:transition-transform', expanded && 'rotate-90')} aria-hidden="true" />
                  <span className={expanded ? 'min-w-0 break-words' : 'min-w-0 truncate'}>
                    {level}
                    {entry.message}
                  </span>
                </button>
                {expanded ? (
                  <pre id={detailId} className="mt-1 ml-4 rounded-sm border bg-background p-2 break-all whitespace-pre-wrap text-foreground">
                    {entry.detail}
                  </pre>
                ) : null}
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
});
