import { getAppLanguageState } from './languageStore.js';

/**
 * The one place the renderer formats dates, numbers and money. They follow the computer's regional
 * format (`regionalLocale` of the app language state), never the app language; money is always US
 * dollars, never converted. The format-scan guard in test/i18n/regionalCallSites.test.ts fails a
 * call site that formats outside this file, unless the line says `i18n-format-exempt` and why.
 */

type Moment = Date | number;

interface ZoneOption {
  readonly timeZone?: string;
}

function runtimeLocale(): string {
  return new Intl.DateTimeFormat().resolvedOptions().locale;
}

/** The regional locale of the provider's state; the runtime default while none is mounted. */
export function regionalLocale(): string {
  const locale = getAppLanguageState()?.regionalLocale ?? '';
  return locale === '' ? runtimeLocale() : locale;
}

const zone = (options: ZoneOption | undefined): ZoneOption => (options?.timeZone === undefined ? {} : { timeZone: options.timeZone });

/** Day, month and year, two-digit day and month (`03/12/2026` pt-BR, `12/03/2026` en-US). */
export function formatDate(at: Moment, locale: string, options?: ZoneOption): string {
  return new Intl.DateTimeFormat(locale, { day: '2-digit', month: '2-digit', year: 'numeric', ...zone(options) }).format(at);
}

/**
 * The date, a space and a 24-hour `HH:mm`. Two formatters joined by a space: one combined format puts
 * a locale's own separator (`03/12/2026, 13:47`) between the halves.
 */
export function formatDateTime(at: Moment, locale: string, options?: ZoneOption): string {
  const time = new Intl.DateTimeFormat(locale, { hour: '2-digit', minute: '2-digit', hourCycle: 'h23', ...zone(options) }).format(at);
  return `${formatDate(at, locale, options)} ${time}`;
}

/** A moment in a style the caller picks (`dateStyle`, a clock with seconds, a short month) in the regional format. */
export function formatMoment(at: Moment, locale: string, options: Intl.DateTimeFormatOptions): string {
  return new Intl.DateTimeFormat(locale, options).format(at);
}

export function formatNumber(
  value: number,
  locale: string,
  options?: { readonly minimumFractionDigits?: number; readonly maximumFractionDigits?: number; readonly useGrouping?: boolean },
): string {
  return new Intl.NumberFormat(locale, options).format(value);
}

/** Byte sizes with the region's decimal separator, for download and rate readouts. */
export function formatBytes(value: number, locale: string = regionalLocale()): string {
  if (value < 1024) return `${formatNumber(value, locale, { maximumFractionDigits: 0 })} B`;
  const units = ['KB', 'MB', 'GB'];
  let current = value / 1024;
  let index = 0;
  while (current >= 1024 && index < units.length - 1) { current /= 1024; index += 1; }
  return `${formatNumber(current, locale, { maximumFractionDigits: current >= 10 ? 0 : 1 })} ${units[index]}`;
}

/** US dollars with the regional separators: two decimals, or up to `maximumFractionDigits` when more is asked. */
export function formatUsd(value: number, locale: string, options?: { readonly maximumFractionDigits?: number }): string {
  const maximum = options?.maximumFractionDigits ?? 2;
  return new Intl.NumberFormat(locale, {
    style: 'currency',
    currency: 'USD',
    minimumFractionDigits: Math.min(2, maximum),
    maximumFractionDigits: maximum,
  }).format(value);
}

/** The character a region puts between thousands (`.` pt-BR, `,` en-US, a no-break space fr-FR); empty if it has none. */
export function groupSeparator(locale: string): string {
  return new Intl.NumberFormat(locale).formatToParts(1_000_000).find((part) => part.type === 'group')?.value ?? '';
}

/** The character a region puts before the decimals (`,` pt-BR, `.` en-US). */
export function decimalSeparator(locale: string): string {
  return new Intl.NumberFormat(locale).formatToParts(1.5).find((part) => part.type === 'decimal')?.value ?? '.';
}

/**
 * The digits of a whole number typed with thousands separators, or the text unchanged when it is not
 * validly grouped, so a decimal such as `1,5` is never read as a larger integer. Accepted separators:
 * the region's own, spaces, `_`, and `,` when the region does not use it for decimals.
 */
export function ungroupDigits(text: string, locale: string): string {
  if (/^\d+$/.test(text)) return text;
  const decimal = decimalSeparator(locale);
  const separators = new Set([groupSeparator(locale), ' ', '\u00a0', '\u202f', '_']);
  if (decimal !== ',') separators.add(',');
  separators.delete(decimal);
  separators.delete('');
  for (const separator of separators) {
    const parts = text.split(separator);
    if (parts.length > 1 && /^\d{1,3}$/.test(parts[0] ?? '') && parts.slice(1).every((part) => /^\d{3}$/.test(part))) {
      return parts.join('');
    }
  }
  return text;
}
