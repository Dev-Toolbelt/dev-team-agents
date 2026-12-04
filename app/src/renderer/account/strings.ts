/**
 * The Account area's public text API. The texts live in the shared catalog
 * (`shared/i18n/account.ts`); this module keeps the window's language following the computer's
 * (`navigator.language`) until the launch lock flips (`app-language-setting` S12).
 */

import { CODE_LENGTH, PASSWORD_MAX_CHARS, PASSWORD_MIN_CHARS } from '../../shared/accountRules.js';
import type { AppLanguageState } from '../../shared/api.js';
import { createTranslator, legacyAreaLanguage, type UiLanguage } from '../../shared/i18n/index.js';
import { useOptionalAppLanguage } from '../i18n/LanguageProvider.js';
import { getAppLanguageState } from '../i18n/languageStore.js';
import type { en } from '../../shared/i18n/account.js';

export type StringKey = keyof typeof en;

export type Locale = UiLanguage;

export function localeFrom(language: string | undefined): Locale {
  return (language ?? '').toLowerCase().startsWith('pt') ? 'pt-BR' : 'en';
}

export type Translate = (key: StringKey, vars?: Readonly<Record<string, string>>) => string;

/** Values every message may name, taken from the rules rather than repeated in the text. */
const RULE_VARS: Readonly<Record<string, string>> = {
  digits: String(CODE_LENGTH),
  min: String(PASSWORD_MIN_CHARS),
  max: String(PASSWORD_MAX_CHARS),
};

export function translator(locale: Locale): Translate {
  const translate = createTranslator(locale);
  return (key, vars) => translate(key, vars === undefined ? RULE_VARS : { ...RULE_VARS, ...vars });
}

function localeFor(state: AppLanguageState | null): Locale {
  if (state !== null) return legacyAreaLanguage(state);
  return localeFrom(typeof navigator === 'undefined' ? undefined : navigator.language);
}

function followedLocale(): Locale {
  return localeFor(getAppLanguageState());
}

/** The translator for this window's language. Read at call time so a test can set it per case. */
export function currentTranslator(): Translate {
  return translator(followedLocale());
}

export function currentLocale(): Locale {
  return followedLocale();
}

/** For a component: follows the provider's value, so it re-renders on a change. */
export function useAccountTranslator(): Translate {
  return translator(localeFor(useOptionalAppLanguage()));
}
