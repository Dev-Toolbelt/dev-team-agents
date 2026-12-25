import { useEffect, useRef, useState, type FocusEvent } from 'react';

const NAVIGATION_KEYS: ReadonlySet<string> = new Set(['Tab', 'ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight', 'Home', 'End']);

/** Keeps the shared `Button`'s focus border from reading as a second ring. */
export const BUTTON_FOCUS_BORDER = 'focus-visible:border-border dark:focus-visible:border-input';

/**
 * The focus ring of a container that is being used with a pointer. CSS cannot do it alone:
 * any later key, the Shift of a screenshot shortcut included, turns `:focus-visible` on for
 * the element that was clicked. Only a navigation key or focus leaving brings the ring back.
 */
export function usePointerFocus() {
  const [pointer, setPointer] = useState(false);
  /** The element whose blur just cleared the mark. */
  const dropped = useRef<EventTarget | null>(null);

  // On the window: Tab may enter the container from outside, after a click that moved no focus.
  useEffect(() => {
    if (!pointer) return;
    const onKey = (event: KeyboardEvent) => {
      if (NAVIGATION_KEYS.has(event.key)) setPointer(false);
    };
    window.addEventListener('keydown', onKey, true);
    return () => window.removeEventListener('keydown', onKey, true);
  }, [pointer]);

  return {
    ringClass: pointer ? 'focus-visible:ring-0' : 'focus-visible:ring-1 focus-visible:ring-ring focus-visible:ring-inset',
    containerProps: {
      'data-pointer-focus': pointer ? '' : undefined,
      onPointerDownCapture: () => setPointer(true),
      onBlur: (event: FocusEvent<HTMLElement>) => {
        dropped.current = null;
        // Still the active element: the window lost focus, not the element.
        if (document.activeElement === event.target || event.currentTarget.contains(event.relatedTarget)) return;
        if (pointer) dropped.current = event.target;
        setPointer(false);
      },
      // React also bubbles focus from the container's portals (its menu), which the DOM does not
      // contain: focus landing there right after the blur never left, so the mark comes back.
      onFocus: (event: FocusEvent<HTMLElement>) => {
        if (dropped.current !== null && event.relatedTarget === dropped.current) setPointer(true);
        dropped.current = null;
      },
    },
  };
}
