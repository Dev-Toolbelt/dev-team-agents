/**
 * The shared regional-format helpers: dates and numbers follow the computer's regional format,
 * money is always US dollars with that format's separators.
 *
 * Contract for the implementation, app/src/renderer/i18n/format.ts:
 *   - formatDate(at: Date | number, locale: string, opts?: { timeZone?: string }): string
 *       day/month/year, two-digit day and month (03/12/2026 pt-BR, 12/03/2026 en-US); `at` is a Date or epoch ms
 *   - formatDateTime(at: Date | number, locale: string, opts?: { timeZone?: string }): string
 *       the date, a space, and a 24-hour HH:mm
 *   - formatNumber(value: number, locale: string, opts?: { minimumFractionDigits?: number; maximumFractionDigits?: number }): string
 *   - formatUsd(value: number, locale: string, opts?: { maximumFractionDigits?: number }): string
 *       style currency, currency USD, 2 decimals unless `maximumFractionDigits` asks for more
 *   - regionalLocale(): string, the `regionalLocale` of the provider's state (languageStore.ts), the runtime
 *       default locale while no provider is mounted
 *   - useRegionalLocale(): string, the hook form, reading `useAppLanguage().regionalLocale`
 */
import { describe, expect, it } from 'vitest';

import { formatDate, formatDateTime, formatNumber, formatUsd } from '../../src/renderer/i18n/format.js';

/** Intl joins the symbol and the digits with a no-break space; the text a reader sees is the same. */
const plain = (text: string) => text.replace(/[\u00a0\u202f]/g, ' ');

describe('the runtime has the locale data the formats need', () => {
  it('knows pt-BR separators', () => {
    expect(plain(new Intl.NumberFormat('pt-BR').format(1234.5))).toBe('1.234,5');
  });
});

describe('dates follow the regional format [spec:app-regional-formats#S1]', () => {
  const at = Date.UTC(2026, 11, 3, 13, 47);

  it('shows 03/12/2026 under the Brazilian format and 12/03/2026 under the United States format', () => {
    expect(formatDate(at, 'pt-BR', { timeZone: 'UTC' })).toBe('03/12/2026');
    expect(formatDate(at, 'en-US', { timeZone: 'UTC' })).toBe('12/03/2026');
  });

  it('accepts a Date as well as epoch milliseconds', () => {
    expect(formatDate(new Date(at), 'pt-BR', { timeZone: 'UTC' })).toBe('03/12/2026');
  });

  it('shows the date and a 24-hour time', () => {
    expect(formatDateTime(at, 'pt-BR', { timeZone: 'UTC' })).toBe('03/12/2026 13:47');
    expect(formatDateTime(at, 'en-US', { timeZone: 'UTC' })).toBe('12/03/2026 13:47');
  });
});

describe('numbers follow the regional format [spec:app-regional-formats#S2]', () => {
  it('uses the comma decimal and dot thousands of a Brazilian region', () => {
    expect(formatNumber(1234.5, 'pt-BR')).toBe('1.234,5');
  });

  it('uses the United States separators there', () => {
    expect(formatNumber(1234.5, 'en-US')).toBe('1,234.5');
  });
});

describe('money is always US dollars [spec:app-regional-formats#S3]', () => {
  it.each(['pt-BR', 'en-US', 'en-GB', 'de-DE', 'fr-FR', 'ja-JP', 'es-ES'])('%s: a dollar sign and no other currency', (locale) => {
    const text = plain(formatUsd(1234.56, locale));
    expect(text).toContain('$');
    expect(text).not.toMatch(/R\$|€|£|¥|BRL|EUR/);
  });

  it('never converts: the digits are the amount given', () => {
    expect(plain(formatUsd(10, 'pt-BR'))).toBe('US$ 10,00');
    expect(plain(formatUsd(10, 'ja-JP'))).toMatch(/10/);
  });
});

describe('money uses the regional separators [spec:app-regional-formats#S4]', () => {
  it('shows US$ 1.234,56 under the Brazilian format', () => {
    expect(plain(formatUsd(1234.56, 'pt-BR'))).toBe('US$ 1.234,56');
  });

  it('shows $1,234.56 under the United States format', () => {
    expect(plain(formatUsd(1234.56, 'en-US'))).toBe('$1,234.56');
  });
});

describe('precision is unchanged [spec:app-regional-formats#S5]', () => {
  it('keeps the decimal places a caller asks for, in either format', () => {
    expect(plain(formatUsd(1234.5678, 'pt-BR', { maximumFractionDigits: 4 }))).toBe('US$ 1.234,5678');
    expect(plain(formatUsd(1234.5678, 'en-US', { maximumFractionDigits: 4 }))).toBe('$1,234.5678');
    expect(plain(formatUsd(0.5, 'en-US', { maximumFractionDigits: 4 }))).toBe('$0.50');
  });

  it('keeps one fixed decimal when asked', () => {
    expect(formatNumber(1.5, 'pt-BR', { minimumFractionDigits: 1, maximumFractionDigits: 1 })).toBe('1,5');
    expect(formatNumber(2, 'pt-BR', { minimumFractionDigits: 1, maximumFractionDigits: 1 })).toBe('2,0');
  });

  it('does not add decimals to a whole number by default', () => {
    expect(formatNumber(1234, 'pt-BR')).toBe('1.234');
  });
});
