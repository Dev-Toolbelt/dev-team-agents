import { useLayoutEffect, useState } from 'react';

import { Button } from '@/components/ui/button';
import { Hint } from '@/components/ui/tooltip';
import { cn } from '@/lib/utils';
import { useT } from './i18n/LanguageProvider.js';

/**
 * The bar a form shows while it has unsaved edits: what is pending, Discard, and Save.
 *
 * By default it is fixed to the bottom edge of the main area, above the status bar and beside the
 * sidebar, so Save is always in the same place whatever the length of the form: a sticky bar sat
 * right under a short form, mid-window. A spacer of the bar's height keeps the end of the form
 * from hiding behind it. It stops short of the right edge so the content's scrollbar stays
 * reachable. Outside a `<main>` it is fixed to the window.
 *
 * `inline` drops that placement, for a form that lives inside a card (a plugin's config) and
 * must not pin itself to the window edge.
 */
export function SaveBar({
  dirtyCount,
  invalid,
  status,
  saving,
  canSave,
  withheld,
  onDiscard,
  onSave,
  inline = false,
  sticky = false,
  label,
  saveLabel,
  savingLabel,
  shortcut = true,
}: {
  dirtyCount: number;
  invalid: number;
  /** The same sentence the screen's always-mounted live region announces. */
  status: string;
  saving: boolean;
  canSave: boolean;
  withheld: string | null;
  onDiscard: () => void;
  onSave: () => void;
  inline?: boolean;
  /** With `inline`: stick to the bottom of the nearest scrolling ancestor (a dialog body). */
  sticky?: boolean;
  label?: string;
  saveLabel?: string;
  savingLabel?: string;
  /** Whether to advertise ⌘S; only the screen that binds the shortcut should. */
  shortcut?: boolean;
}) {
  const t = useT();
  const shown = dirtyCount > 0 || saving;
  const [spacer, setSpacer] = useState<HTMLDivElement | null>(null);
  const placement = useMainAreaBottom(spacer);
  if (!shown) return null;
  const barLabel = label ?? t('shell.saveBar.label');
  const saveButton = (
    <Button size="sm" disabled={!canSave} onClick={onSave}>
      {saving ? (savingLabel ?? t('shell.saveBar.saving')) : (saveLabel ?? t('shell.saveBar.save'))}
      {!saving && shortcut ? (
        <kbd className="ml-1 rounded border border-current/30 px-1 font-sans text-[10px] opacity-70">⌘S</kbd>
      ) : null}
    </Button>
  );
  const bar = (
    <div
      role="region"
      aria-label={barLabel}
      className={cn(
        'flex flex-wrap items-center justify-between gap-3 border-t bg-card/95 py-3',
        inline
          ? cn('rounded-b-xl px-5', sticky && 'sticky bottom-0 z-10')
          : 'fixed bottom-0 left-0 right-[10px] z-20 px-6 shadow-[0_-4px_12px_-8px_rgb(0_0_0/0.25)] backdrop-blur',
      )}
      {...(!inline && placement !== null ? { style: placement } : {})}
    >
      <p className={cn('text-sm', invalid > 0 ? 'text-destructive' : 'text-muted-foreground')}>
        {saving ? t('shell.saveBar.saving') : status}
      </p>
      <div className="flex items-center gap-2">
        <Button variant="outline" size="sm" disabled={saving} onClick={onDiscard}>
          {t('shell.saveBar.discard')}
        </Button>
        {withheld !== null ? (
          <Hint content={t('shell.common.withheld', { reason: withheld })}>
            <span className="inline-flex">{saveButton}</span>
          </Hint>
        ) : (
          saveButton
        )}
      </div>
    </div>
  );
  if (inline) return bar;
  return (
    <>
      <div ref={setSpacer} aria-hidden="true" data-testid="save-bar-spacer" className="h-16 shrink-0" />
      {bar}
    </>
  );
}

/** Where the `<main>` around `inside` ends, as the offsets of a fixed element; `null` without one. */
function useMainAreaBottom(inside: HTMLElement | null) {
  const [placement, setPlacement] = useState<{ left: number; bottom: number } | null>(null);
  useLayoutEffect(() => {
    const main = inside?.closest('main') ?? null;
    if (main === null) return;
    const measure = () => {
      const box = main.getBoundingClientRect();
      const next = { left: box.left, bottom: window.innerHeight - box.bottom };
      setPlacement((previous) => (previous?.left === next.left && previous.bottom === next.bottom ? previous : next));
    };
    measure();
    if (typeof ResizeObserver === 'undefined') return;
    // The area changes size with the window, the sidebar and the status bar.
    const observer = new ResizeObserver(measure);
    observer.observe(main);
    return () => observer.disconnect();
  }, [inside]);
  return placement;
}
