/**
 * The workspace tab shortcuts (ADR-0124): ⌘T / Ctrl+T opens the "+" picker, ⌘W / Ctrl+W closes the
 * tab on show, Ctrl+Tab and Ctrl+Shift+Tab move through the tabs. They live only while the caller is
 * mounted. The native menu must not bind the same keys (`main/menuTemplates.ts`).
 */
import { useEffect, useRef } from 'react';

import { hostPlatformFrom } from '../../shared/directoryPaths.js';

export interface TabShortcutHandlers {
  readonly onNewTab: () => void;
  readonly onCloseTab: () => void;
  readonly onStepTab: (step: 1 | -1) => void;
}

const onMac = () => hostPlatformFrom(typeof navigator === 'undefined' ? undefined : navigator.platform) === 'darwin';

/** How the new-tab and close-tab keys are shown, and named for `aria-keyshortcuts`. */
export function tabShortcutLabel(key: 'T' | 'W'): { readonly shown: string; readonly aria: string } {
  return onMac() ? { shown: `⌘${key}`, aria: `Meta+${key}` } : { shown: `Ctrl+${key}`, aria: `Control+${key}` };
}

/** A dialog that holds the window; one left inside a hidden page does not count. */
const modalOnShow = () =>
  Array.from(document.querySelectorAll('[data-slot="dialog-content"], [aria-modal="true"]')).some(
    (element) => element.closest('[hidden]') === null,
  );

export function useTabShortcuts(handlers: TabShortcutHandlers): void {
  const latest = useRef(handlers);
  latest.current = handlers;

  useEffect(() => {
    // On `window`, so every handler closer to the focus has had its say through `defaultPrevented`.
    function onKey(event: KeyboardEvent) {
      if (event.defaultPrevented || event.isComposing || event.altKey) return;
      const mac = onMac();
      // On macOS, Ctrl+T and Ctrl+W edit text.
      const primary = mac ? event.metaKey && !event.ctrlKey : event.ctrlKey && !event.metaKey;
      const letter = event.key.toLowerCase();
      const step = event.key === 'Tab' && event.ctrlKey && !event.metaKey ? (event.shiftKey ? -1 : 1) : null;
      const opens = primary && !event.shiftKey && letter === 't';
      const closes = primary && !event.shiftKey && letter === 'w';
      if (step === null && !opens && !closes) return;
      if (modalOnShow()) return;
      event.preventDefault();
      if (step !== null) latest.current.onStepTab(step);
      else if (event.repeat) return;
      else if (opens) latest.current.onNewTab();
      else latest.current.onCloseTab();
    }
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);
}
