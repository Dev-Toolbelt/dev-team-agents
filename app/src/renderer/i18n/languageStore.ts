import type { AppLanguageState } from '../../shared/api.js';
import { createTranslator, type Translate } from '../../shared/i18n/index.js';

let current: AppLanguageState | null = null;

/** The provider's current state for code that is not a hook; `null` while no provider is mounted. */
export function getAppLanguageState(): AppLanguageState | null {
  return current;
}

export function setAppLanguageState(state: AppLanguageState | null): void {
  current = state;
}

/** A translator for the language the provider shows now, for code that is not a hook (toasts, operation helpers). English while no provider is mounted. */
export function storeTranslator(): Translate {
  return createTranslator(current?.resolved ?? 'en');
}
