import { useId, useLayoutEffect, useRef, useState, type KeyboardEvent, type PointerEvent } from 'react';
import { PanelRightClose, PanelRightOpen } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { Hint } from '@/components/ui/tooltip';
import type { OutlineItem } from '../canvasModel.js';
import { useT } from '../i18n/LanguageProvider.js';
import { OUTLINE_MAX_WIDTH, OUTLINE_MIN_WIDTH, type OutlinePatch, type OutlineView } from '../../shared/navigationState.js';
import { usePointerFocus } from '../usePointerFocus.js';
import { CanvasOutline } from './CanvasOutline.js';

const STEP = 16;
const TEXT_MARGIN = 16;
/** Kept free beside the outline: 256 px of canvas and a gap, plus the details panel and its gap. */
const RESERVED = 268;
const RESERVED_WITH_DETAILS = 600;

const pixels = (value: string) => Number.parseFloat(value) || 0;
/** The CSS cap may hold the panel below the width asked for; an unlaid-out panel reports 0. */
const onScreen = (width: number, rendered: number) => (rendered > 0 ? Math.min(width, rendered) : width);

/**
 * The width at which every open row is readable, within what the window leaves. A row's text is
 * read at its natural width, never its current box, so measuring again does not raise the limit.
 */
function fittingWidth(panel: HTMLElement, detailsOpen: boolean): number {
  const tree = panel.querySelector<HTMLElement>('[role="tree"]');
  if (tree === null) return OUTLINE_MIN_WIDTH;
  let widest = 0;
  for (const label of tree.querySelectorAll<HTMLElement>('[data-outline-label]')) {
    const row = label.parentElement!;
    const textStart = label.getBoundingClientRect().left - row.getBoundingClientRect().left;
    widest = Math.max(widest, textStart + label.scrollWidth + pixels(getComputedStyle(row).paddingRight));
  }
  const treeStyle = getComputedStyle(tree);
  const chrome = panel.offsetWidth - tree.clientWidth + pixels(treeStyle.paddingLeft) + pixels(treeStyle.paddingRight);
  let fit = Math.ceil(widest + chrome + TEXT_MARGIN);

  const container = panel.parentElement;
  if (container !== null && container.clientWidth > 0) {
    const style = getComputedStyle(container);
    const inner = container.clientWidth - pixels(style.paddingLeft) - pixels(style.paddingRight);
    fit = Math.min(fit, inner - (detailsOpen ? RESERVED_WITH_DETAILS : RESERVED));
  }
  return Math.max(OUTLINE_MIN_WIDTH, Math.min(OUTLINE_MAX_WIDTH, fit));
}

interface Drag {
  readonly pointerId: number;
  readonly startX: number;
  readonly startWidth: number;
  readonly limit: number;
  width: number;
}

/**
 * The outline beside the canvas: a title row that collapses it to a rail, and a left edge that
 * resizes it. The tree stays mounted while collapsed, so the search and the open rows survive.
 */
export function CanvasOutlinePanel({
  items,
  selectedId,
  onSelect,
  view,
  onViewChange,
  detailsOpen,
  canClear,
  onClear,
}: {
  items: readonly OutlineItem[];
  selectedId: string | null;
  onSelect: (id: string) => void;
  view: OutlineView;
  onViewChange: (patch: OutlinePatch) => void;
  detailsOpen: boolean;
  canClear: boolean;
  onClear: () => void;
}) {
  const t = useT();
  const id = useId();
  const panel = useRef<HTMLDivElement>(null);
  const drag = useRef<Drag | null>(null);
  const [dragged, setDragged] = useState<number | null>(null);
  const [fit, setFit] = useState(OUTLINE_MIN_WIDTH);
  const { ringClass, containerProps } = usePointerFocus();
  const collapsed = view.collapsed === true;
  const width = dragged ?? view.width ?? OUTLINE_MIN_WIDTH;

  const [rendered, setRendered] = useState(0);
  const shownWidth = onScreen(width, rendered);

  const toggle = useRef<HTMLButtonElement>(null);
  const [showHint, setShowHint] = useState(false);
  const returning = useRef(false);

  // Collapsing from outside (leaving full screen) hides whatever held the focus. This runs before
  // anything forces layout, and the focus it hands over must not raise the toggle's tooltip.
  useLayoutEffect(() => {
    if (!collapsed || !panel.current!.contains(document.activeElement)) return;
    returning.current = true;
    toggle.current!.focus();
    returning.current = false;
  }, [collapsed]);

  // The observer covers the changes no render here sees, such as the window being resized.
  useLayoutEffect(() => {
    const element = panel.current!;
    const read = () => setRendered(element.offsetWidth);
    read();
    const observer = new ResizeObserver(read);
    observer.observe(element);
    return () => observer.disconnect();
  }, [width, detailsOpen, collapsed]);

  // Collapsing takes the edge away, and with it any pointer event that would end the drag.
  useLayoutEffect(
    () => () => {
      drag.current = null;
      setDragged(null);
    },
    [collapsed],
  );

  const measure = () => {
    const element = panel.current!;
    const fitting = fittingWidth(element, detailsOpen);
    const shown = onScreen(width, element.offsetWidth);
    setFit(fitting);
    // Rows folded since the last resize do not pull the panel in on the next one.
    return { fitting, shown, limit: Math.max(fitting, shown) };
  };
  const clamp = (value: number, limit: number) => Math.round(Math.max(OUTLINE_MIN_WIDTH, Math.min(limit, value)));

  const startDrag = (event: PointerEvent<HTMLDivElement>) => {
    if (event.button !== 0 || drag.current !== null) return;
    event.preventDefault();
    const { shown, limit } = measure();
    event.currentTarget.focus();
    event.currentTarget.setPointerCapture(event.pointerId);
    drag.current = { pointerId: event.pointerId, startX: event.clientX, startWidth: shown, limit, width: shown };
  };
  const moveDrag = (event: PointerEvent<HTMLDivElement>) => {
    const current = drag.current;
    if (current === null || current.pointerId !== event.pointerId) return;
    // The panel is on the right, so moving left widens it.
    current.width = clamp(current.startWidth + current.startX - event.clientX, current.limit);
    setDragged(current.width);
  };
  const endDrag = (event: PointerEvent<HTMLDivElement>) => {
    const current = drag.current;
    if (current === null || current.pointerId !== event.pointerId) return;
    drag.current = null;
    setDragged(null);
    if (current.width !== current.startWidth) onViewChange({ width: current.width });
  };

  // Writing the width already on screen would overwrite a wider saved one the window is capping.
  const resize = (next: number, shown: number) => {
    if (next !== shown) onViewChange({ width: next });
  };

  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;
    event.preventDefault();
    event.stopPropagation();
    const { fitting, shown, limit } = measure();
    const next =
      event.key === 'Home'
        ? OUTLINE_MIN_WIDTH
        : event.key === 'End'
          ? fitting
          : clamp(shown + (event.key === 'ArrowLeft' ? STEP : -STEP), limit);
    resize(next, shown);
  };

  const toggleLabel = t(collapsed ? 'board.outline.expand' : 'board.outline.collapse');

  return (
    <div
      ref={panel}
      id={id}
      data-panel="outline"
      {...containerProps}
      style={{ width: collapsed ? 40 : width }}
      className={`relative flex min-h-0 shrink-0 flex-col rounded-lg border bg-card ${
        collapsed ? '' : detailsOpen ? 'max-w-[max(288px,calc(100%-600px))]' : 'max-w-[max(288px,calc(100%-268px))]'
      }`}
    >
      <div
        role="separator"
        hidden={collapsed}
        aria-orientation="vertical"
        aria-label={t('board.outline.resize')}
        aria-controls={id}
        aria-valuemin={OUTLINE_MIN_WIDTH}
        aria-valuemax={Math.max(fit, shownWidth)}
        aria-valuenow={shownWidth}
        tabIndex={0}
        onFocus={() => measure()}
        onPointerDown={startDrag}
        onPointerMove={moveDrag}
        onPointerUp={endDrag}
        onPointerCancel={endDrag}
        onLostPointerCapture={endDrag}
        onDoubleClick={() => {
          const { fitting, shown } = measure();
          resize(shown === fitting ? OUTLINE_MIN_WIDTH : fitting, shown);
        }}
        onKeyDown={onKeyDown}
        className={`absolute inset-y-2 -left-[5px] z-10 w-2 cursor-col-resize touch-none rounded-full outline-hidden after:absolute after:inset-y-0 after:left-[3px] after:w-0.5 after:rounded-full hover:after:bg-primary ${ringClass}`}
      />
      <div className={`flex shrink-0 items-center gap-2 ${collapsed ? 'justify-center p-1' : 'justify-between border-b py-1 pr-1 pl-3'}`}>
        <h3 hidden={collapsed} className="truncate text-sm font-medium">
          {t('board.outline.title')}
        </h3>
        <Hint
          content={toggleLabel}
          side="left"
          open={showHint}
          onOpenChange={(open) => {
            if (!open || !returning.current) setShowHint(open);
          }}
        >
          <Button
            ref={toggle}
            variant="ghost"
            size="icon-sm"
            className={ringClass}
            aria-label={toggleLabel}
            aria-expanded={!collapsed}
            onClick={() => onViewChange({ collapsed: !collapsed })}
          >
            {collapsed ? <PanelRightOpen aria-hidden="true" /> : <PanelRightClose aria-hidden="true" />}
          </Button>
        </Hint>
      </div>
      <div hidden={collapsed} className="flex min-h-0 flex-1 flex-col">
        <CanvasOutline items={items} selectedId={selectedId} onSelect={onSelect} ringClass={ringClass} canClear={canClear} onClear={onClear} />
      </div>
    </div>
  );
}
