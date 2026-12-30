import type { ReactNode } from 'react';
import { toast } from 'sonner';

import { storeTranslator } from './i18n/languageStore.js';
import { problemTitle } from './Problem.js';
import type { OperationResult } from '../shared/api.js';

/** How long a success stays up. A notice gets longer: it is a sentence the user has to read. */
const SUCCESS_MS = 4_000;
const NOTICE_MS = 12_000;

/**
 * A write action's outcome, reported as a toast rather than written into the screen.
 *
 * Results used to render inline beside the button that started them — inside a table cell,
 * which pushed the row's height and width around. A toast is out of the layout, and it goes
 * away, so a stale result is never waiting on screen when the user comes back to the tab.
 *
 * A failure stays until it is closed: a toast that fades on its own is how a failed write
 * goes unread. A success that carried a stderr `notice` keeps that notice verbatim — see
 * `Notice` in `WriteButton.tsx` for why it matters.
 */
export function toastResult(result: OperationResult<unknown>, success: string, id?: string, action?: ToastAction): void {
  if (!result.ok) {
    toastFailure(result, id);
    return;
  }
  if (result.notice !== undefined) {
    toast.warning(storeTranslator()('shell.toast.reportedThis', { success }), {
      ...idOf(id),
      ...keptAction(action),
      description: <p className="whitespace-pre-wrap font-mono text-xs">{result.notice}</p>,
      duration: action === undefined ? NOTICE_MS : Infinity,
      closeButton: true,
    });
    return;
  }
  if (action !== undefined) {
    // No timer on a toast with a button: it would take the control away before it is reached (WCAG 2.2.1).
    toast.success(success, { ...idOf(id), ...keptAction(action), duration: Infinity, closeButton: true });
    return;
  }
  toast.success(success, { ...idOf(id), duration: SUCCESS_MS });
}

/** A toast button that leaves its toast up: Sonner dismisses it on a click unless the event is cancelled. */
function keptAction(action: ToastAction | undefined) {
  if (action === undefined) return {};
  return {
    action: {
      label: action.label,
      onClick: (event: { preventDefault: () => void }) => {
        event.preventDefault();
        action.onClick();
      },
    },
  };
}

/**
 * A failed operation, kept until it is closed. `id` lets a retry of the same action replace
 * its earlier failure instead of stacking a second one under it.
 */
export function toastFailure(
  result: Extract<OperationResult<unknown>, { ok: false }>,
  id?: string,
  action?: { readonly label: string; readonly onClick: () => void },
): void {
  toast.error(problemTitle(result), {
    ...idOf(id),
    ...(action !== undefined ? { action } : {}),
    description: (
      <>
        <p>{result.message}</p>
        {result.hint !== undefined ? <p className="opacity-80">{result.hint}</p> : null}
      </>
    ),
    duration: Infinity,
    closeButton: true,
  });
}

/**
 * A command that succeeded but could not do all of it — `sync --all` with problems. Reported
 * as a failure: a green toast that fades is how "3 could not be synced" goes unread.
 */
export function toastPartialFailure(title: string, notice?: string): void {
  toast.error(title, {
    description: notice !== undefined ? <p className="whitespace-pre-wrap font-mono text-xs">{notice}</p> : undefined,
    duration: Infinity,
    closeButton: true,
  });
}

/** The answer of a workflow action that is not a CLI result: `{ ok }` with the main process's reason. */
export function toastAnswer(
  answer: { readonly ok: true } | { readonly ok: false; readonly message: string },
  success: string,
  failureTitle: string,
  id?: string,
): void {
  if (answer.ok) toast.success(success, { ...idOf(id), duration: SUCCESS_MS });
  else toastRefusal(failureTitle, answer.message, id);
}

/** A request the main process declined, kept until closed like every failure. */
export function toastRefusal(title: string, message: ReactNode, id?: string, action?: ToastAction): void {
  // Sonner merges into the live toast of the same id: a key left out keeps its old value, so `action` is always said.
  const button = action?.keep === true ? keptAction(action) : { action };
  toast.error(title, { ...idOf(id), ...button, description: <p>{message}</p>, duration: Infinity, closeButton: true });
}

/** A button on a toast, such as View result. */
export interface ToastAction {
  readonly label: string;
  readonly onClick: () => void;
  /** A refusal's toast stays up after the button is pressed; other toasts keep their own rule. */
  readonly keep?: boolean;
}

/** A fact the user asked for that is not an error, such as a folder with nothing to resume. */
export function toastInfo(message: string, id?: string, action?: ToastAction): void {
  // Said even when empty, for the same reason as in `toastRefusal`: a success may replace a refusal under one id.
  toast.message(message, { ...idOf(id), action, description: undefined, duration: NOTICE_MS, closeButton: true });
}

/** Sonner's options are exact: an `id` key set to `undefined` is not the same as no key. */
function idOf(id: string | undefined): { id?: string } {
  return id === undefined ? {} : { id };
}

/** A batch with per-item failures: one toast, failures listed, kept until closed when any failed. */
export function toastBatch(title: string, failures: readonly { readonly id: string; readonly name: string; readonly message: string }[]): void {
  if (failures.length === 0) {
    toast.success(title, { duration: SUCCESS_MS });
    return;
  }
  toast.error(title, {
    description: (
      <ul className="list-disc pl-4">
        {failures.map((failure) => (
          <li key={failure.id}>
            <span className="font-medium">{failure.name}</span>: {failure.message}
          </li>
        ))}
      </ul>
    ),
    duration: Infinity,
    closeButton: true,
  });
}

/** A tracker link the main process refused to open; kept until closed, like every failure. */
export function toastLinkRefused(message: string): void {
  toast.error(storeTranslator()('shell.toast.linkRefused'), { id: 'task-link', description: <p>{message}</p>, duration: Infinity, closeButton: true });
}
