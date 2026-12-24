/**
 * The Projects table's two layouts, chosen by the width of the table's own container: the sidebar
 * takes part of the window, so the window's width says nothing about the room left.
 *
 * In a narrow table the Mode, Providers, Worktree and Notifications columns are hidden and their
 * values move under the project name, so the row actions stay on screen. A row that spans columns
 * splits its span the same way, or the hidden columns would come back as empty ones.
 *
 * The full table needs about 75rem in the worst case (Portuguese actions, folders, a long name).
 * The classes spell that width out each time: Tailwind only generates classes it can read whole.
 */

/** A column, or the part of a spanning cell, that only the wide table has. */
export const WIDE_ONLY = 'hidden @min-[75rem]:table-cell';

/** What the narrow table adds in place of the hidden columns. */
export const NARROW_ONLY = '@min-[75rem]:hidden';

/** Lets the project name wrap in the narrow table instead of pushing the actions out. */
export const NARROW_WRAP_NAME = '@max-[75rem]:whitespace-normal @max-[75rem]:[overflow-wrap:anywhere]';

/** Lets the name's badges drop below it in the narrow table. */
export const NARROW_WRAP_ROW = '@max-[75rem]:flex-wrap';

/** How many columns `WIDE_ONLY` hides. */
export const WIDE_ONLY_COLUMNS = 4;
