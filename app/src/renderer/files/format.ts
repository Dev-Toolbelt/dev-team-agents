import { formatNumber, regionalLocale } from '../i18n/format.js';

/** A file size for people: 512 B, 4.2 KB, 18 MB. */
export function formatBytes(bytes: number): string {
  const size = Math.max(0, Number.isFinite(bytes) ? bytes : 0);
  if (size < 1024) return `${Math.round(size)} B`;
  const units = ['KB', 'MB', 'GB'];
  let value = size / 1024;
  let unit = 0;
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024;
    unit += 1;
  }
  return `${formatNumber(value < 10 ? value : Math.round(value), regionalLocale(), value < 10 ? { minimumFractionDigits: 1, maximumFractionDigits: 1, useGrouping: false } : { useGrouping: false })} ${units[unit]}`;
}
