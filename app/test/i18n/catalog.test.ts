/**
 * The shared translation catalog's core: Auto resolution, the launch lock, and the per-text
 * English fallback. Contract: docs/specs/app-language-setting-contract.md (§ Interfaces / Types).
 */
import { afterEach, describe, expect, it, vi } from 'vitest';

import {
  APP_LANGUAGE_ENABLED,
  createTranslator,
  resolveUiLanguage,
} from '../../src/shared/i18n/index.js';
import * as account from '../../src/shared/i18n/account.js';
import * as menu from '../../src/shared/i18n/menu.js';
import * as tray from '../../src/shared/i18n/tray.js';

afterEach(() => {
  vi.doUnmock('../../src/shared/i18n/account.js');
  vi.resetModules();
});

describe('launch lock [spec:app-language-setting#S12]', () => {
  it('ships enabled once Portuguese launches [spec:app-language-setting#S13]', () => {
    expect(APP_LANGUAGE_ENABLED).toBe(true);
  });

  it.each([
    ['auto', ['pt-BR']],
    ['pt-BR', ['pt-BR']],
    ['pt-BR', ['en-US']],
    ['auto', ['pt-PT']],
  ] as const)('shows English whatever the choice (%s) or computer language (%j) while disabled', (choice, systems) => {
    expect(resolveUiLanguage(choice, systems, false)).toBe('en');
  });
});

describe('resolveUiLanguage once enabled', () => {
  it.each([
    [['pt-BR'], 'pt-BR'],
    [['pt-PT'], 'pt-BR'],
    [['PT'], 'pt-BR'],
    [['en-US'], 'en'],
    [['fr-FR', 'pt-BR'], 'en'],
    [[], 'en'],
  ] as const)('Auto with system languages %j resolves to %s', (systems, expected) => {
    expect(resolveUiLanguage('auto', systems, true)).toBe(expected);
  });

  it('an explicit choice wins over the computer language', () => {
    expect(resolveUiLanguage('en', ['pt-BR'], true)).toBe('en');
    expect(resolveUiLanguage('pt-BR', ['en-US'], true)).toBe('pt-BR');
  });
});

describe('createTranslator', () => {
  it('replaces {name} placeholders and leaves an unknown one as written', () => {
    const t = createTranslator('en');
    expect(t('shell.back.to', { name: 'Ana' })).toBe('Back to Ana');
    expect(t('shell.back.to')).toBe('Back to {name}');
  });

  it('translates account texts to Portuguese', () => {
    expect(createTranslator('pt-BR')('account.loading')).toBe('Verificando sua conta…');
    expect(createTranslator('en')('account.loading')).toBe('Checking your account…');
  });

  it.each([
    ['menu', menu],
    ['tray', tray],
  ] as const)('shows English for a %s text with no Portuguese translation, never blank or a key [spec:app-language-setting#S9]', async (area, real) => {
    // Arrange: the area loses its Portuguese, so its texts are untranslated
    const path = '../../src/shared/i18n/' + area + '.js';
    try {
      vi.resetModules();
      vi.doMock(path, () => ({ ...real, ptBR: Object.fromEntries(Object.keys(real.ptBR).map((k) => [k, ''])) }));
      const { createTranslator: create } = await import('../../src/shared/i18n/index.js');
      const t = create('pt-BR');
      const english: Record<string, string> = { ...real.en };
      for (const key of Object.keys(english)) {
        // Act
        const text = t(key as never, { app: 'X', count: 1 });
        // Assert
        expect(text).not.toBe('');
        expect(text).not.toBe(key);
        expect(text).toBe(english[key]!.replace('{app}', 'X').replace('{count}', '1'));
      }
    } finally {
      vi.doUnmock(path);
    }
  });

  it('keeps the translated texts of a screen in Portuguese while an untranslated one falls back [spec:app-language-setting#S9]', async () => {
    // Arrange: one account text loses its Portuguese
    vi.resetModules();
    vi.doMock('../../src/shared/i18n/account.js', async (original) => {
      const real = await original<typeof account>();
      return { ...real, ptBR: { ...real.ptBR, 'account.screen': '' } };
    });
    const { createTranslator: create } = await import('../../src/shared/i18n/index.js');
    // Act
    const t = create('pt-BR');
    // Assert
    expect(t('account.screen')).toBe('The Account screen');
    expect(t('account.loading')).toBe('Verificando sua conta…');
  });
});

describe('plural selection and unknown keys [spec:app-language-setting#S9]', () => {
  async function withMock() {
    vi.resetModules();
    vi.doMock('../../src/shared/i18n/account.js', async (original) => {
      const real = await original<typeof account>();
      return {
        ...real,
        en: { ...real.en, 'x.one': '{count} file', 'x.other': '{count} files' },
        ptBR: { ...real.ptBR, 'x.one': '', 'x.other': '{count} arquivos' },
      };
    });
    return import('../../src/shared/i18n/index.js');
  }

  it('picks one or other from count in English and Portuguese, falling back per form', async () => {
    const { createTranslator: create } = await withMock();
    const key = 'x' as never;
    expect(create('en')(key, { count: 1 })).toBe('1 file');
    expect(create('en')(key, { count: 2 })).toBe('2 files');
    expect(create('pt-BR')(key, { count: 2 })).toBe('2 arquivos');
    expect(create('pt-BR')(key, { count: 1 })).toBe('1 file');
  });

  it('shows a visible English placeholder for a key no area defines, never blank or the key', () => {
    const text = createTranslator('pt-BR')('nowhere.key' as never);
    expect(text).not.toBe('');
    expect(text).not.toBe('nowhere.key');
    expect(createTranslator('en')('toString' as never)).toBe(text);
  });
});

describe('catalog modules', () => {
  it('give every area module an English table and a Portuguese table of the same keys', () => {
    for (const mod of [account, menu, tray]) {
      expect(Object.keys(mod.ptBR).sort()).toEqual(Object.keys(mod.en).sort());
    }
  });

  it('keep keys unique across areas', () => {
    const keys = [account, menu, tray].flatMap((m) => Object.keys(m.en));
    expect(new Set(keys).size).toBe(keys.length);
  });
});
