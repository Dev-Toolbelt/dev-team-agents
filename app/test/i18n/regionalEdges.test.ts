/**
 * Edge cases of the regional formats: a grouped number written into an editable draft must parse
 * back to the same integer in every region, and sizes and token counts never gain a separator.
 */
import { afterEach, describe, expect, it } from 'vitest';

import { groupSeparator } from '../../src/renderer/i18n/format.js';
import { setAppLanguageState } from '../../src/renderer/i18n/languageStore.js';
import { formatTokens } from '../../src/renderer/canvasModel.js';
import { formatBytes as dockerBytes } from '../../src/renderer/docker/format.js';
import { formatBytes as fileBytes } from '../../src/renderer/files/format.js';
import { formatDuration } from '../../src/renderer/plugins/ActionRow.js';
import { FIELDS, formatInteger, parseDraft, type Field } from '../../src/renderer/preferences/schema.js';

afterEach(() => setAppLanguageState(null));

function region(regionalLocale: string): void {
  setAppLanguageState({ choice: 'auto', resolved: 'en', systemLanguage: 'en-US', regionalLocale, enabled: true });
}

const plain = (text: string) => text.replace(/[\u00a0\u202f]/g, ' ');

const grouped = FIELDS.find((field): field is Field => field.control.type === 'integer' && field.control.grouped === true);

describe('a grouped integer survives the draft round trip [spec:app-regional-formats#S2]', () => {
  it('has an integer field that shows grouping', () => {
    expect(grouped).toBeDefined();
  });

  it.each(['pt-BR', 'en-US', 'de-DE'])('%s: stepper, preset and reset values parse back to the same integer', (locale) => {
    region(locale);
    const control = grouped!.control;
    if (control.type !== 'integer') throw new Error('not an integer field');
    const values = [control.min, control.max, Math.round((control.min + control.max) / 2), 200_000, 1_234_567].filter(
      (v) => v >= control.min && v <= control.max,
    );
    expect(values.length).toBeGreaterThan(0);
    for (const value of values) {
      const draft = formatInteger(value, true);
      expect(parseDraft(grouped!, { kind: 'text', text: draft })).toEqual({ ok: true, value });
    }
  });

  it('shows 200.000 under pt-BR and accepts it, and still accepts a pasted 200,000', () => {
    region('pt-BR');
    expect(formatInteger(200_000, true)).toBe('200.000');
    expect(parseDraft(grouped!, { kind: 'text', text: '200.000' })).toEqual({ ok: true, value: 200_000 });
    expect(parseDraft(grouped!, { kind: 'text', text: '200,000' })).toEqual({ ok: true, value: 200_000 });
    expect(parseDraft(grouped!, { kind: 'text', text: '200 000' })).toEqual({ ok: true, value: 200_000 });
    expect(parseDraft(grouped!, { kind: 'text', text: '200_000' })).toEqual({ ok: true, value: 200_000 });
  });

  it('en-US still refuses a decimal point as not whole', () => {
    region('en-US');
    expect(parseDraft(grouped!, { kind: 'text', text: '1.5' })).toEqual({ ok: false, error: 'Whole numbers only.' });
  });

  it.each([
    ['pt-BR', '.'],
    ['de-DE', '.'],
    ['en-US', ','],
  ])('%s groups thousands with %j', (locale, separator) => {
    expect(groupSeparator(locale)).toBe(separator);
  });
});

describe('sizes, durations and token counts never gain a thousands separator [spec:app-regional-formats#S2]', () => {
  it.each(['pt-BR', 'en-US'])('%s: the edge values keep the digits unbroken', (locale) => {
    region(locale);
    expect(formatTokens(999_999)).toMatch(/^1000k$/);
    expect(formatTokens(1_500_000_000)).not.toMatch(/[.,\s\u00a0]\d{3}M$/);
    expect(plain(fileBytes(2000 * 1024 * 1024 * 1024))).toBe('2000 GB');
    expect(plain(dockerBytes(1500 * 1024 ** 4))).toMatch(/^1500[.,]0 TB$/);
    expect(formatDuration(1_500_000)).toMatch(/^1500[.,]0 s$/);
  });
});
