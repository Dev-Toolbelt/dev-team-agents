/**
 * The app's existing formatting call sites use the regional locale, not the runtime default, a
 * fixed English format, or the app language. Plus a source guard that no call site is left.
 *
 * The regional locale comes from the provider's state (`regionalLocale`); these tests set it
 * through `setAppLanguageState` (app/src/renderer/i18n/languageStore.ts, which exists).
 */
import { readFileSync, readdirSync, statSync } from 'node:fs';
import { join, relative } from 'node:path';

import { afterEach, describe, expect, it } from 'vitest';

import { setAppLanguageState } from '../../src/renderer/i18n/languageStore.js';
import { formatDateTime as boardDateTime } from '../../src/renderer/boardModel.js';
import { costLabel, formatTokens } from '../../src/renderer/canvasModel.js';
import { formatBytes as dockerBytes } from '../../src/renderer/docker/format.js';
import { formatBytes as fileBytes } from '../../src/renderer/files/format.js';
import { formatDateTime as gitDateTime } from '../../src/renderer/git/format.js';
import { formatDuration } from '../../src/renderer/plugins/ActionRow.js';
import { formatInteger } from '../../src/renderer/preferences/schema.js';
import type { AppLanguageState, CostEstimate } from '../../src/shared/api.js';

afterEach(() => setAppLanguageState(null));

const plain = (text: string) => text.replace(/[\u00a0\u202f]/g, ' ');

/** The app language and the regional format are independent: say both. */
function region(regionalLocale: string, resolved: AppLanguageState['resolved'] = 'en'): void {
  setAppLanguageState({ choice: 'auto', resolved, systemLanguage: resolved, regionalLocale, enabled: true });
}

const cost = (usd: string): CostEstimate => ({
  known_usd: usd,
  state: 'known',
  priced_tokens: 1,
  total_tokens: 1,
  basis: 'snapshot',
  source: null,
  as_of: null,
});

describe('dates [spec:app-regional-formats#S1]', () => {
  const at = Date.UTC(2026, 11, 3, 13, 47) / 1000;

  it('the task board shows the regional date on an English app', () => {
    region('pt-BR', 'en');
    expect(boardDateTime(at, undefined, 'UTC')).toBe('03/12/2026 13:47');
    region('en-US', 'en');
    expect(boardDateTime(at, undefined, 'UTC')).toBe('12/03/2026 13:47');
  });

  it('follows the region, not the app language', () => {
    region('en-US', 'pt-BR');
    expect(boardDateTime(at, undefined, 'UTC')).toBe('12/03/2026 13:47');
  });

  it('the git screens use the regional format too', () => {
    const iso = '2026-12-03T13:47:00Z';
    region('pt-BR', 'en');
    const brazil = gitDateTime(iso);
    region('en-US', 'en');
    const states = gitDateTime(iso);
    expect(brazil).toBe(
      new Intl.DateTimeFormat('pt-BR', { dateStyle: 'medium', timeStyle: 'short' }).format(Date.parse(iso)),
    );
    expect(states).toBe(
      new Intl.DateTimeFormat('en-US', { dateStyle: 'medium', timeStyle: 'short' }).format(Date.parse(iso)),
    );
  });
});

describe('numbers [spec:app-regional-formats#S2]', () => {
  it('preferences group digits with the regional separator, not always the English one', () => {
    region('pt-BR', 'en');
    expect(formatInteger(1234567, true)).toBe('1.234.567');
    region('en-US', 'pt-BR');
    expect(formatInteger(1234567, true)).toBe('1,234,567');
  });

  it('token counts use the regional decimal separator', () => {
    region('pt-BR', 'en');
    expect(formatTokens(1234)).toBe('1,2k');
    region('en-US', 'en');
    expect(formatTokens(1234)).toBe('1.2k');
  });

  it('sizes and durations shown with one decimal use it', () => {
    region('pt-BR', 'en');
    expect(plain(dockerBytes(1536))).toBe('1,5 KB');
    expect(plain(fileBytes(1536))).toBe('1,5 KB');
    expect(formatDuration(1500)).toBe('1,5 s');
    region('en-US', 'en');
    expect(plain(dockerBytes(1536))).toBe('1.5 KB');
    expect(plain(fileBytes(1536))).toBe('1.5 KB');
    expect(formatDuration(1500)).toBe('1.5 s');
  });
});

describe('money [spec:app-regional-formats#S3] [spec:app-regional-formats#S4] [spec:app-regional-formats#S5]', () => {
  it('costs are US dollars with the regional separators and four decimals as before', () => {
    region('pt-BR', 'en');
    expect(plain(costLabel(cost('1234.5678')))).toBe('US$ 1.234,5678');
    region('en-US', 'pt-BR');
    expect(plain(costLabel(cost('1234.5678')))).toBe('$1,234.5678');
  });

  it('keeps today\'s two-decimal minimum', () => {
    region('pt-BR', 'en');
    expect(plain(costLabel(cost('3.5')))).toBe('US$ 3,50');
  });

  it('is never converted, whatever the region', () => {
    region('ja-JP', 'en');
    expect(costLabel(cost('10'))).toContain('$');
    expect(costLabel(cost('10'))).not.toMatch(/R\$|€|£|¥/);
  });
});

describe('no call site is left outside the shared helpers [spec:app-regional-formats#S2]', () => {
  const src = join(import.meta.dirname, '..', '..', 'src');
  const root = src;
  const files: string[] = [];
  const walk = (dir: string): void => {
    for (const name of readdirSync(dir)) {
      const full = join(dir, name);
      if (statSync(full).isDirectory()) walk(full);
      else if (/\.tsx?$/.test(name)) files.push(full);
    }
  };
  for (const area of ['renderer', 'main', 'shared']) walk(join(src, area));

  // Intl.RelativeTimeFormat (git/format.ts) is language, not region, and Intl.PluralRules is not a format.
  const FORBIDDEN = /\.toLocale(Date|Time)?String\s*\(|\bIntl\.(NumberFormat|DateTimeFormat|ListFormat)\s*\(|\.toFixed\s*\(|\.toPrecision\s*\(/;

  it('formats dates, numbers and money only through app/src/renderer/i18n/format.ts', () => {
    const offenders = files
      .filter((f) => relative(root, f) !== join('renderer', 'i18n', 'format.ts'))
      .flatMap((f) =>
        readFileSync(f, 'utf8')
          .split('\n')
          .map((line, i) => ({ f: relative(root, f), n: i + 1, line }))
          .filter(({ line }) => FORBIDDEN.test(line) && !line.includes('i18n-format-exempt'))
          .map(({ f: file, n, line }) => file + ':' + String(n) + '  ' + line.trim()),
      );
    expect(offenders).toEqual([]);
  });
});
