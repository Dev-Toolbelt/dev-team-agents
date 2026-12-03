/**
 * The desktop app's translation catalog: one module per area, Auto resolution, the launch lock
 * and the translator with a per-text English fallback. Free of DOM and Node APIs: the main,
 * preload and renderer builds all compile it.
 */

import * as about from './about.js';
import * as account from './account.js';
import * as board from './board.js';
import * as catalog from './catalog.js';
import * as dialog from './dialog.js';
import * as git from './git.js';
import * as integrations from './integrations.js';
import * as menu from './menu.js';
import * as notification from './notification.js';
import * as onboarding from './onboarding.js';
import * as preferences from './preferences.js';
import * as projects from './projects.js';
import * as shell from './shell.js';
import * as tray from './tray.js';

export type AppLanguageChoice = 'auto' | 'en' | 'pt-BR';
export type UiLanguage = 'en' | 'pt-BR';

/** Build-time launch lock: while false the interface stays English whatever the choice. */
export const APP_LANGUAGE_ENABLED = false;

type EnglishTables =
  & typeof about.en & typeof account.en & typeof board.en & typeof catalog.en
  & typeof dialog.en & typeof git.en & typeof integrations.en & typeof menu.en
  & typeof notification.en & typeof onboarding.en & typeof preferences.en
  & typeof projects.en & typeof shell.en & typeof tray.en;

export type MessageKey = keyof EnglishTables;

export type Translate = (key: MessageKey, vars?: Readonly<Record<string, string | number>>) => string;

export function resolveUiLanguage(
  choice: AppLanguageChoice,
  systemLanguages: readonly string[],
  enabled: boolean,
): UiLanguage {
  if (!enabled) return 'en';
  if (choice !== 'auto') return choice;
  return (systemLanguages[0] ?? '').toLowerCase().startsWith('pt') ? 'pt-BR' : 'en';
}

const AREAS: readonly { en: Readonly<Record<string, string>>; ptBR: Readonly<Record<string, string>> }[] = [
  about, account, board, catalog, dialog, git, integrations, menu,
  notification, onboarding, preferences, projects, shell, tray,
];

export function createTranslator(language: UiLanguage): Translate {
  return (key, vars) => {
    const count = vars?.['count'];
    const form = typeof count === 'number' ? new Intl.PluralRules(language).select(count) : undefined;
    const name = form !== undefined && form !== 'one' ? 'other' : form;
    const picked = name !== undefined && findText(`${key}.${name}`) !== undefined ? `${key}.${name}` : key;
    return fill(findText(picked, language) ?? '', vars);
  };
}

function fill(value: string, vars: Readonly<Record<string, string | number>> | undefined): string {
  return value.replace(/\{(\w+)\}/g, (match, name: string) => {
    const given = vars?.[name];
    return given === undefined ? match : String(given);
  });
}

function findText(key: string, language: UiLanguage = 'en'): string | undefined {
  const area = AREAS.find((a) => key in a.en);
  if (area === undefined) return undefined;
  const translated = language === 'pt-BR' ? area.ptBR[key] : undefined;
  return translated !== undefined && translated !== '' ? translated : area.en[key];
}
