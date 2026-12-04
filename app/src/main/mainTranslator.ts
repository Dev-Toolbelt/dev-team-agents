/**
 * The translator for messages the main process writes itself (contract: Messages written by the
 * app's own process). The language is the machine-wide one `devteam:app-language` returns: the
 * saved choice resolved with the computer's languages, read when the message is built so a
 * language change applies to the next message without a restart.
 *
 * Kept free of Electron imports so any main-process module can use it and stay testable;
 * `registerAppLanguageIpc` supplies the user-data folder and the computer's languages.
 * Before that registration, and while the launch lock is on, the answer is English.
 */

import { readSettings } from './settings.js';
import {
  APP_LANGUAGE_ENABLED,
  createTranslator,
  resolveUiLanguage,
  type Translate,
} from '../shared/i18n/index.js';

interface LanguageSource {
  readonly userDataDir: string;
  readonly systemLanguages: () => readonly string[];
}

/** English, for pure builders called without a translator (and before the language source exists). */
export const englishTranslator: Translate = createTranslator('en');

let source: LanguageSource | null = null;
let latest: Translate = englishTranslator;

export function setMainLanguageSource(next: LanguageSource): void {
  source = next;
}

/** The translator for the language resolved at this moment. */
export async function mainTranslator(): Promise<Translate> {
  const current = source;
  if (current === null || !APP_LANGUAGE_ENABLED) {
    latest = englishTranslator;
    return latest;
  }
  const { appLanguage } = await readSettings(current.userDataDir);
  latest = createTranslator(resolveUiLanguage(appLanguage, current.systemLanguages(), APP_LANGUAGE_ENABLED));
  return latest;
}

/**
 * The translator of the last `mainTranslator()` answer, for code that builds a message in a
 * synchronous callback (a status line, a window title). `registerAppLanguageIpc` refreshes it
 * at start and after every language change, so it is never older than the last change.
 */
export function currentMainTranslator(): Translate {
  return latest;
}
