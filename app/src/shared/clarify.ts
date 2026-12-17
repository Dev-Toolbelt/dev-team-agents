/**
 * The limits of the tools' pre-run check (ADR-0120), shared by main, which validates what the
 * renderer sends, and the renderer's model, which keeps the user inside them. The CLI applies the
 * same limits again to every answers file; these are the app's copy, never a replacement.
 */

/** Checks one start may spend: the first and two re-checks. */
export const CLARIFY_ROUND_CAP = 3;
/** Questions one answers file may hold (6 per step, 10 per round, 3 rounds). */
export const CLARIFY_ITEMS_MAX = 30;
export const CLARIFY_QUESTION_MAX = 300;
export const CLARIFY_RECOMMENDED_MAX = 200;
export const CLARIFY_ANSWER_MAX = 1_000;
/** `<step-id>.<local-id>`: the namespaced id of a question. */
export const CLARIFY_ITEM_ID = /^[a-z][a-z0-9_-]{0,63}\.[a-z0-9][a-z0-9-]{0,31}$/;
/** The renderer's name for one check, used only to cancel it. */
export const CLARIFY_CHECK_ID = /^[A-Za-z0-9-]{8,64}$/;

/**
 * Control, format (bidi included), private-use and surrogate characters, a line feed excepted: none may reach a file the model
 * reads. Only an answer may hold a line feed (`plainAnswer`); a question and a recommendation are one line (`isPlainText`).
 */
const UNSAFE_CHARACTER = /[^\P{Cc}\n]|[\p{Cf}\p{Co}\p{Cs}]/gu;
/** The same class with every line break refused, the Unicode line and paragraph separators too: what a question or a recommendation may not hold. */
const UNSAFE_IN_LINE = /[\p{Cc}\p{Cf}\p{Co}\p{Cs}\u2028\u2029]/u;
/** What the CLI refuses in any text it writes into a file: it would read as a marker of the harness, never as the user's words. */
const MARKER = /<!--|\[DEVTEAM:/i;

/**
 * An answer as typed, made plain text: line breaks are kept as one line feed (CRLF and the Unicode line and paragraph
 * separators become it), a tab becomes a space, any other control, format or private-use character goes, and nothing past
 * the limit stays. The CLI refuses all of them, so this keeps a paste from failing a whole check.
 */
export function plainAnswer(raw: string): string {
  return raw
    .replace(/\r\n?|\u2028|\u2029/g, '\n')
    .replace(/\t/g, ' ')
    .replace(UNSAFE_CHARACTER, '')
    .slice(0, CLARIFY_ANSWER_MAX);
}

/** Whether an answer holds a marker the CLI refuses (`<!--` or `[DEVTEAM:`). */
export function hasMarker(answer: string): boolean {
  return MARKER.test(answer);
}

/**
 * Whether text read from the CLI or sent by the renderer (a question, a recommendation) is one plain line within `max`, with
 * no marker; nothing else is shown or handed on. A line feed is refused here: only an answer may have one.
 */
export function isPlainText(value: unknown, max: number): value is string {
  return typeof value === 'string' && value.length > 0 && value.length <= max && !UNSAFE_IN_LINE.test(value) && !MARKER.test(value);
}
