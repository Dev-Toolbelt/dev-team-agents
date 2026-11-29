/**
 * The look of a native `<select>`, matching the app's inputs. The app has no wrapper around a
 * select primitive, so the screens that need one share this class instead of copying it.
 */
export const NATIVE_SELECT_CLASS =
  'h-9 rounded-md border border-input bg-transparent px-3 py-1 text-sm shadow-xs outline-none transition-[color,box-shadow] focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50 disabled:cursor-not-allowed disabled:opacity-50 dark:bg-input/30';
