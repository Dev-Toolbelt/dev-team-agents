import { useEffect, useState, type FocusEvent } from 'react';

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
        if (!event.currentTarget.contains(event.relatedTarget)) setPointer(false);
      },
    },
  };
}
