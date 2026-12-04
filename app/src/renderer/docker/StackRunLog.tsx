import { CircleAlert, CircleCheck, Info, Loader2, X } from 'lucide-react';
import { memo, useLayoutEffect, useRef, useSyncExternalStore } from 'react';

import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { useT } from '../i18n/LanguageProvider.js';
import type { RunFrame, RunLineStore } from './useRunLog.js';

/** How far from the bottom still counts as "following" the output. */
const FOLLOW_SLACK_PX = 24;

/**
 * The compose output of one Up or Down, shown below the stack card and kept after the run until the user closes it (S95).
 * Every line is a text node: nothing a container prints is ever parsed as HTML. The log region does not announce each line
 * (a build prints thousands); the header and the result line are what a screen reader hears. The caller keys it by operation id,
 * so a new run starts following the output again, and it subscribes to the line store itself: a flush renders this panel only.
 */
export const StackRunLog = memo(function StackRunLog({ frame, store, onClose }: { frame: RunFrame; store: RunLineStore; onClose: () => void }) {
  const t = useT();
  const { lines, trimmed } = useSyncExternalStore(store.subscribe, store.get);
  const scroller = useRef<HTMLDivElement>(null);
  const following = useRef(true);
  const name = frame.project ?? t('git.docker.theStack');
  const title = t(frame.kind === 'up' ? 'git.docker.run.starting' : 'git.docker.run.down', { name });
  const notShown = trimmed + frame.dropped;

  // Follow the newest line unless the user scrolled up to read earlier ones.
  useLayoutEffect(() => {
    const element = scroller.current;
    if (element !== null && following.current) element.scrollTop = element.scrollHeight;
  }, [lines]);

  return (
    <Card className="gap-3 p-4" data-docker-run-log="">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h4 className="flex items-center gap-2 text-sm font-semibold">
          {frame.finished ? null : <Loader2 className="size-4 animate-spin" aria-hidden="true" />}
          {title}
        </h4>
        {frame.finished ? (
          <Button variant="ghost" size="sm" onClick={onClose}>
            <X aria-hidden="true" />
            {t('git.close')}
          </Button>
        ) : null}
      </div>
      {notShown > 0 ? (
        <p className="text-xs text-muted-foreground">
          {t(notShown === 1 ? 'git.docker.run.earlierOne' : 'git.docker.run.earlierMany', { count: notShown })}
        </p>
      ) : null}
      <div
        ref={scroller}
        role="log"
        aria-live="off"
        aria-label={t(frame.kind === 'up' ? 'git.docker.run.outputUp' : 'git.docker.run.outputDown', { name })}
        tabIndex={0}
        onScroll={(event) => {
          const element = event.currentTarget;
          following.current = element.scrollHeight - element.scrollTop - element.clientHeight <= FOLLOW_SLACK_PX;
        }}
        className="max-h-72 min-h-16 overflow-auto rounded-md border bg-muted/40 p-3 font-mono text-xs leading-5"
      >
        {lines.length === 0 ? <span className="text-muted-foreground">{frame.finished ? t('git.docker.run.none') : t('git.docker.run.waiting')}</span> : null}
        {lines.map((line, index) => (
          <div key={trimmed + index} className="whitespace-pre-wrap break-all">
            {line}
          </div>
        ))}
      </div>
      {/* Always in the tree, so the result is announced when it is filled in. */}
      <div role="status" className="text-sm" data-run-tone={frame.summary?.tone}>
        {frame.summary !== null ? (
          <p className="flex items-start gap-2">
            {frame.summary.tone === 'success' ? (
              <CircleCheck className="mt-0.5 size-4 shrink-0 text-success" aria-hidden="true" />
            ) : frame.summary.tone === 'failure' ? (
              <CircleAlert className="mt-0.5 size-4 shrink-0 text-destructive" aria-hidden="true" />
            ) : (
              <Info className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
            )}
            <span>{frame.summary.text}</span>
          </p>
        ) : null}
      </div>
    </Card>
  );
});
