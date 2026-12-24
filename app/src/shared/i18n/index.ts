/**
 * The desktop app's translation catalog: one module per area, Auto resolution, the launch lock
 * and the translator with a per-text English fallback. Free of DOM and Node APIs: the main,
 * preload and renderer builds all compile it.
 */

import * as about from './about.js';
import * as account from './account.js';
import * as autopilot from './autopilot.js';
import * as board from './board.js';
import * as catalog from './catalog.js';
import * as dialog from './dialog.js';
import * as git from './git.js';
import * as integrations from './integrations.js';
import * as menu from './menu.js';
import * as navigation from './navigation.js';
import * as notification from './notification.js';
import * as onboarding from './onboarding.js';
import * as preferences from './preferences.js';
import * as projects from './projects.js';
import * as runs from './runs.js';
import * as shell from './shell.js';
import * as tray from './tray.js';
import * as update from './update.js';

export type AppLanguageChoice = 'auto' | 'en' | 'pt-BR';
export const APP_LANGUAGE_CHOICES: readonly AppLanguageChoice[] = ['auto', 'en', 'pt-BR'];
export type UiLanguage = 'en' | 'pt-BR';

/** Build-time launch lock: while false the interface stays English whatever the choice. */
export const APP_LANGUAGE_ENABLED = true;

type EnglishTables =
  & typeof about.en & typeof account.en & typeof autopilot.en & typeof board.en & typeof catalog.en
  & typeof dialog.en & typeof git.en & typeof integrations.en & typeof menu.en
  & typeof navigation.en & typeof notification.en & typeof onboarding.en & typeof preferences.en
  & typeof projects.en & typeof runs.en & typeof shell.en & typeof tray.en
  & typeof update.en;

/**
 * The language of the areas that were translated before the setting existed (Account, agent
 * catalog): the computer's language while the launch lock is on, the setting once it is off.
 */
export function legacyAreaLanguage(state: {
  readonly enabled: boolean;
  readonly resolved: UiLanguage;
  readonly systemLanguage: string;
}): UiLanguage {
  return state.enabled ? state.resolved : resolveUiLanguage('auto', [state.systemLanguage], true);
}

/** `a.b.one` and `a.b.other` are the forms of one plural text, asked for as `a.b` with a numeric `count`. */
type PluralBase<K> = K extends `${infer Base}.one` | `${infer Base}.other` ? Base : never;

export type MessageKey = keyof EnglishTables | PluralBase<keyof EnglishTables>;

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

interface AreaTables {
  readonly en: Readonly<Record<string, string>>;
  readonly ptBR: Readonly<Record<string, string>>;
}

const AREAS: readonly AreaTables[] = [
  about, account, autopilot, board, catalog, dialog, git, integrations, menu,
  navigation, notification, onboarding, preferences, projects, runs, shell, tray,
  update,
];

/** Key to the area that owns it. A key in two areas is a mistake, caught when the module loads. */
const OWNERS: ReadonlyMap<string, AreaTables> = (() => {
  const owners = new Map<string, AreaTables>();
  for (const area of AREAS) {
    for (const key of Object.keys(area.en)) {
      if (owners.has(key)) throw new Error('Translation key "' + key + '" is defined in two areas');
      owners.set(key, area);
    }
  }
  return owners;
})();

/** Shown for a key no area defines: visible, English, and neither blank nor a raw key (S9). */
export const MISSING_TEXT = '[missing text]';

export function createTranslator(language: UiLanguage): Translate {
  return (key, vars) => {
    const count = vars?.['count'];
    const form = typeof count === 'number' ? new Intl.PluralRules(language).select(count) : undefined;
    const name = form !== undefined && form !== 'one' ? 'other' : form;
    const picked = name !== undefined && OWNERS.has(`${key}.${name}`) ? `${key}.${name}` : key;
    return fill(findText(picked, language) ?? MISSING_TEXT, vars);
  };
}

function fill(value: string, vars: Readonly<Record<string, string | number>> | undefined): string {
  return value.replace(/\{(\w+)\}/g, (match, name: string) => {
    const given = vars?.[name];
    return given === undefined ? match : String(given);
  });
}

function findText(key: string, language: UiLanguage = 'en'): string | undefined {
  const area = OWNERS.get(key);
  if (area === undefined) return undefined;
  const translated = language === 'pt-BR' ? area.ptBR[key] : undefined;
  return translated !== undefined && translated !== '' ? translated : area.en[key];
}
