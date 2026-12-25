/**
 * The scrolling area of the window, between the header or tab strip and the status bar. Its padding is
 * the breathing room of every screen. `relative` makes it the containing block of every `sr-only` text
 * inside; `min-h-0` keeps it in the window. What it holds must not be shorter than its own content
 * (no `min-h-0` on a page that scrolls), or the bottom padding is lost once the page scrolls.
 */
export const MAIN_AREA_CLASS = 'relative flex min-h-0 flex-1 flex-col overflow-auto px-6 pt-5 pb-8';

/** For a bar that sticks to the foot of the area: reaches through its bottom padding, so nothing shows under the bar. */
export const MAIN_AREA_STICKY_BOTTOM = 'sticky -bottom-8';
