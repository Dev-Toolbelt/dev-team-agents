import { useEffect, useId, useMemo, useRef, useState } from 'react';
import { ChevronDown, CircleAlert, Clock, Hand, Loader2, Play } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { Hint } from '@/components/ui/tooltip';
import { Toaster } from '@/components/ui/sonner';
import { cn } from '@/lib/utils';
import { useT } from '../i18n/LanguageProvider.js';
import { RunCard } from './RunCard.js';
import { useRunAnnouncement, useRunsOptional, useRuns } from './RunsProvider.js';

export const RUN_DOCK_ID = 'run-dock';

const IS_MAC = typeof navigator !== 'undefined' && /mac/i.test(navigator.platform);

/** The counts the segment reads from the cards (design § 4.1). Not started and failed runs both ask for attention. */
export function useRunCounts() {
  const runs = useRunsOptional();
  return useMemo(() => {
    const cards = runs?.cards ?? [];
    const count = (predicate: (state: string, tone: string | null) => boolean) => cards.filter((card) => predicate(card.state, card.endTone)).length;
    return {
      total: cards.length,
      running: count((state) => state === 'running'),
      waiting: count((state) => state === 'waiting'),
      queued: count((state) => state === 'queued'),
      failed: count((state, tone) => state === 'not-started' || (state === 'unseen' && tone === 'failed')),
      done: count((state, tone) => state === 'unseen' && tone !== 'failed'),
    };
  }, [runs?.cards]);
}

/**
 * The Execuções segment of the status bar, or its floating pill on the Board (which has no status bar). Hidden when
 * nothing runs, waits, is queued or is unseen. Clicking it, or Cmd/Ctrl+J, toggles the dock.
 */
export function RunSegment({ floating = false }: { floating?: boolean }) {
  const t = useT();
  const runs = useRunsOptional();
  const counts = useRunCounts();
  if (runs === null || counts.total === 0) return null;
  const parts = [
    counts.running > 0 ? { key: 'running', count: counts.running, text: t('runs.surface.segment.running', { count: counts.running }), tone: '' } : null,
    counts.waiting > 0 ? { key: 'waiting', count: counts.waiting, text: t('runs.surface.segment.waiting', { count: counts.waiting }), tone: 'rounded-full bg-warning px-2 text-warning-foreground' } : null,
    counts.queued > 0 ? { key: 'queued', count: counts.queued, text: t('runs.surface.segment.queued', { count: counts.queued }), tone: '' } : null,
    counts.failed > 0 ? { key: 'failed', count: counts.failed, text: t('runs.surface.segment.failed', { count: counts.failed }), tone: 'text-destructive' } : null,
    counts.done > 0 ? { key: 'done', count: counts.done, text: t('runs.surface.segment.done', { count: counts.done }), tone: '' } : null,
  ].filter((part): part is NonNullable<typeof part> => part !== null);
  const Icon = counts.running > 0 ? Loader2 : counts.waiting > 0 ? Hand : counts.queued > 0 ? Clock : counts.failed > 0 ? CircleAlert : Play;
  const sentence = parts.map((part) => part.text).join(', ');
  const shortcut = (IS_MAC ? '⌘' : 'Ctrl+') + 'J';
  return (
    <Hint content={t('runs.surface.segment.hint', { shortcut })}>
      <Button
        type="button"
        variant={floating ? 'outline' : 'ghost'}
        size="xs"
        data-run-segment=""
        aria-expanded={runs.dockOpen}
        aria-controls={RUN_DOCK_ID}
        aria-label={t('runs.surface.segment.label') + ': ' + sentence}
        title={runs.dockOpen ? t('runs.surface.segment.close') : t('runs.surface.segment.open')}
        onClick={() => toggleDock(runs.dockOpen, runs.setDockOpen, true)}
        className={cn(floating ? 'fixed right-3 bottom-3 z-30 h-8 rounded-full bg-card px-3 shadow-md' : 'ml-auto')}
      >
        <Icon className={cn('size-3.5', counts.running > 0 && 'motion-safe:animate-spin')} aria-hidden="true" />
        <span className="font-semibold">{t('runs.surface.segment.label')}</span>
        {parts.map((part) => (
          <span key={part.key} className={cn('tabular-nums', part.tone)} aria-hidden="true">
            <span className="min-[1100px]:hidden">{part.count}</span>
            <span className="max-[1099px]:hidden">{part.text}</span>
          </span>
        ))}
      </Button>
    </Hint>
  );
}

/** Whether the next dock open came from the user, so it takes focus; an automatic open never does. */
let focusNextOpen = false;

function toggleDock(open: boolean, setOpen: (open: boolean) => void, takeFocus: boolean): void {
  focusNextOpen = !open && takeFocus;
  setOpen(!open);
}

function editable(target: EventTarget | null): boolean {
  return target instanceof HTMLElement && (target.matches('input, textarea, select') || target.isContentEditable);
}

/**
 * The panel anchored bottom right, one card per run. Not modal: the page behind stays usable. It closes on Esc, its
 * chevron, or a pointer-down outside it (a toast or the segment is not outside).
 */
export function RunDock({ floatingPill = false }: { floatingPill?: boolean }) {
  const t = useT();
  const runs = useRuns();
  const headingId = useId();
  const panel = useRef<HTMLElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const opener = useRef<Element | null>(null);
  const { dockOpen, setDockOpen, cards, navigate, closeDetail, place } = runs;

  // Cmd/Ctrl+J, from anywhere but a text field.
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key.toLowerCase() !== 'j' || !(IS_MAC ? event.metaKey : event.ctrlKey) || event.altKey || event.shiftKey || editable(event.target)) return;
      event.preventDefault();
      toggleDock(dockOpen, setDockOpen, true);
    };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [dockOpen, setDockOpen]);

  useEffect(() => {
    if (!dockOpen) {
      opener.current = null;
      return;
    }
    // Where focus was when the panel opened, however it opened: Esc and the chevron give it back.
    opener.current = document.activeElement;
    if (focusNextOpen) heading.current?.focus();
    focusNextOpen = false;
    // Esc from anywhere: an auto-opened panel takes no focus, so its own keydown would never hear it. A dialog or menu
    // on top keeps its own Esc.
    const onEscape = (event: KeyboardEvent) => {
      if (event.key !== 'Escape' || event.defaultPrevented) return;
      if (document.querySelector('[role="dialog"], [role="menu"], [role="alertdialog"], [role="listbox"]') !== null) return;
      if (editable(event.target) || editable(document.activeElement)) return;
      close();
    };
    document.addEventListener('keydown', onEscape);
    const onPointer = (event: PointerEvent) => {
      const target = event.target as Element | null;
      if (target === null || panel.current?.contains(target) === true) return;
      if (target.closest('[data-run-segment], [data-sonner-toast], [role="dialog"], [role="menu"]') !== null) return;
      setDockOpen(false);
    };
    document.addEventListener('pointerdown', onPointer);
    return () => {
      document.removeEventListener('keydown', onEscape);
      document.removeEventListener('pointerdown', onPointer);
    };
  }, [dockOpen, setDockOpen]);

  // The last card going closes the panel after saying so for a moment.
  useEffect(() => {
    if (!dockOpen || cards.length > 0) return;
    const timer = setTimeout(() => setDockOpen(false), 2000);
    return () => clearTimeout(timer);
  }, [dockOpen, cards.length, setDockOpen]);

  function close() {
    setDockOpen(false);
    const back = opener.current instanceof HTMLElement && opener.current.isConnected ? opener.current : document.querySelector<HTMLElement>('[data-run-segment]');
    opener.current = null;
    back?.focus();
  }

  if (!dockOpen) return null;
  return (
    <section
      ref={panel}
      id={RUN_DOCK_ID}
      aria-labelledby={headingId}
      className={cn(
        'fixed right-4 z-30 flex max-h-[calc(100vh-9rem)] w-96 max-w-[calc(100vw-2rem)] flex-col rounded-xl border bg-popover text-popover-foreground shadow-lg motion-safe:animate-in motion-safe:fade-in-0 motion-safe:slide-in-from-bottom-1',
        floatingPill ? 'bottom-14' : 'bottom-10',
      )}
    >
      <header className="flex items-center justify-between gap-2 border-b px-4 py-3">
        <h2 id={headingId} ref={heading} tabIndex={-1} className="text-sm font-semibold outline-hidden">
          {t('runs.surface.dock.heading', { count: cards.length })}
        </h2>
        <Button type="button" variant="ghost" size="icon" className="size-8" aria-label={t('runs.surface.dock.collapse')} onClick={close}>
          <ChevronDown aria-hidden="true" />
        </Button>
      </header>
      {cards.length === 0 ? (
        <p className="p-4 text-sm text-muted-foreground">{t('runs.surface.dock.empty')}</p>
      ) : (
        <ul aria-label={t('runs.surface.dock.list')} className="space-y-2 overflow-auto p-3">
          {cards.map((card) => (
            <RunCard key={card.key} card={card} variant="dock" />
          ))}
        </ul>
      )}
      <footer className="border-t bg-background px-4 py-2.5 text-sm">
        <Button
          type="button"
          variant="link"
          size="sm"
          className="h-auto p-0"
          onClick={() => {
            closeDetail();
            navigate({ tabId: place.tabId, section: 'runs' });
            setDockOpen(false);
          }}
        >
          {t('runs.surface.dock.viewAll')}
        </Button>
      </footer>
    </section>
  );
}

/**
 * One polite live region for every run: a run ending, needing approval, starting from the queue or not starting.
 * At most one message a second; steps are never announced from here (design § 9).
 */
export function RunLiveRegion() {
  const [text, setText] = useState('');
  const last = useRef(0);
  const queue = useRef<string[]>([]);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const frame = useRef<number | null>(null);
  const announcements = useRunAnnouncement();
  // A region that mounts again (StrictMode, a remount of the shell) starts after what was already said.
  const said = useRef(announcements.at(-1)?.nonce ?? 0);

  const drain = useRef<() => void>(() => undefined);
  drain.current = () => {
    if (timer.current !== null || queue.current.length === 0) return;
    const wait = Math.max(0, 1000 - (Date.now() - last.current));
    timer.current = setTimeout(() => {
      timer.current = null;
      const next = queue.current.shift();
      if (next === undefined) return;
      last.current = Date.now();
      // A repeated sentence is still a new announcement: the text is replaced, not kept.
      setText('');
      frame.current = requestAnimationFrame(() => {
        frame.current = null;
        setText(next);
      });
      drain.current();
    }, wait);
  };

  // Every announcement is kept in order, and each is said at least a second after the one before.
  useEffect(() => {
    for (const item of announcements) {
      if (item.nonce <= said.current) continue;
      said.current = item.nonce;
      queue.current.push(item.text);
    }
    drain.current();
  }, [announcements]);

  useEffect(
    () => () => {
      if (timer.current !== null) clearTimeout(timer.current);
      if (frame.current !== null) cancelAnimationFrame(frame.current);
      // Cleared, so a remount does not find a timer that never fires and stall `drain`.
      timer.current = null;
      frame.current = null;
    },
    [],
  );
  return (
    <p aria-live="polite" aria-atomic="true" className="sr-only">
      {text}
    </p>
  );
}

/** The app's toast host: top right while the dock is open, so it never covers the dock (decision 4). */
export function RunsToaster() {
  const runs = useRunsOptional();
  return <Toaster position={runs?.dockOpen === true ? 'top-right' : 'bottom-right'} richColors />;
}
