import { useEffect, type RefObject } from 'react';

const DRAG_THRESHOLD_PX = 4;
const INTERACTIVE = 'button, a, input, select, textarea, summary, [role="button"]';

/**
 * Click-and-drag horizontal scrolling for a row, with the mouse only: touch scrolls natively
 * and Shift + wheel and the arrow keys keep working. A drag begins after a few pixels of
 * horizontal travel, so a plain click is still a click; the click that ends a real drag is
 * swallowed. While dragging, snapping and text selection are off. The row's `cursor` and
 * `data-dragging` attribute carry the visual state; the cursor classes live on the caller's row.
 */
export function useDragScroll(ref: RefObject<HTMLElement | null>, enabled: boolean): void {
  useEffect(() => {
    const element = ref.current;
    if (element === null || !enabled) return undefined;
    let start: { x: number; scroll: number; pointerId: number } | null = null;
    let dragging = false;
    let swallowClick = false;
    let swallowTimer: ReturnType<typeof setTimeout> | undefined;

    const finish = (event: PointerEvent) => {
      if (start === null) return;
      if (dragging) {
        if (element.hasPointerCapture(event.pointerId)) element.releasePointerCapture(event.pointerId);
        swallowClick = true;
        // The click, when there is one, fires right after the release; if it never comes
        // (released outside the row) the flag must not eat a later, real click.
        swallowTimer = setTimeout(() => {
          swallowClick = false;
        }, 0);
        element.removeAttribute('data-dragging');
        element.style.scrollSnapType = '';
        element.style.userSelect = '';
      }
      start = null;
      dragging = false;
    };

    const onDown = (event: PointerEvent) => {
      if (event.pointerType !== 'mouse' || event.button !== 0) return;
      if (event.target instanceof Element && event.target.closest(INTERACTIVE) !== null) return;
      start = { x: event.clientX, scroll: element.scrollLeft, pointerId: event.pointerId };
    };
    const onMove = (event: PointerEvent) => {
      if (start === null) return;
      if ((event.buttons & 1) === 0) {
        start = null;
        return;
      }
      const delta = event.clientX - start.x;
      if (!dragging) {
        if (Math.abs(delta) < DRAG_THRESHOLD_PX) return;
        dragging = true;
        element.setPointerCapture(start.pointerId);
        element.setAttribute('data-dragging', '');
        element.style.scrollSnapType = 'none';
        element.style.userSelect = 'none';
      }
      element.scrollLeft = start.scroll - delta;
    };
    const onClick = (event: MouseEvent) => {
      if (!swallowClick) return;
      swallowClick = false;
      event.stopPropagation();
      event.preventDefault();
    };

    element.addEventListener('pointerdown', onDown);
    element.addEventListener('pointermove', onMove);
    element.addEventListener('pointerup', finish);
    element.addEventListener('pointercancel', finish);
    element.addEventListener('click', onClick, true);
    return () => {
      element.removeEventListener('pointerdown', onDown);
      element.removeEventListener('pointermove', onMove);
      element.removeEventListener('pointerup', finish);
      element.removeEventListener('pointercancel', finish);
      element.removeEventListener('click', onClick, true);
      clearTimeout(swallowTimer);
      element.removeAttribute('data-dragging');
      element.style.scrollSnapType = '';
      element.style.userSelect = '';
    };
  }, [ref, enabled]);
}
