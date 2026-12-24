/**
 * The Account area keeps following the computer's language until the launch lock flips, and its
 * texts live in the shared catalog. [spec:app-language-setting#S12]
 */
import { afterEach, describe, expect, it, vi } from 'vitest';

import { en as catalogEn, ptBR as catalogPtBR } from '../../src/shared/i18n/account.js';
import { currentLocale, currentTranslator, localeFrom, translator } from '../../src/renderer/account/strings.js';

afterEach(() => vi.unstubAllGlobals());

describe('account strings after the move into the catalog [spec:app-language-setting#S12]', () => {
  it.each([
    ['pt-BR', 'pt-BR'],
    ['pt-PT', 'pt-BR'],
    ['en-US', 'en'],
    ['fr', 'en'],
    [undefined, 'en'],
  ] as const)('localeFrom(%s) is %s', (language, expected) => {
    expect(localeFrom(language)).toBe(expected);
  });

  it('follows navigator.language, read at call time', () => {
    vi.stubGlobal('navigator', { language: 'pt-BR' });
    expect(currentLocale()).toBe('pt-BR');
    expect(currentTranslator()('account.loading')).toBe('Verificando sua conta…');
    vi.stubGlobal('navigator', { language: 'en-US' });
    expect(currentTranslator()('account.loading')).toBe('Checking your account…');
  });

  it('still fills rule values and caller values into messages', () => {
    expect(translator('en')('signin.codeHelp')).toBe('8 digits');
    expect(translator('en')('signin.codeSentTo', { email: 'a@b.co' })).toContain('a@b.co');
  });

  it('serves the same texts from the catalog module', () => {
    expect(catalogEn['account.loading']).toBe('Checking your account…');
    expect(catalogPtBR['account.loading']).toBe('Verificando sua conta…');
    expect(Object.keys(catalogPtBR).sort()).toEqual(Object.keys(catalogEn).sort());
  });
});
