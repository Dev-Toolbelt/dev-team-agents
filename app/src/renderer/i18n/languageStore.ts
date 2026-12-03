import type { AppLanguageState } from '../../shared/api.js';

let current: AppLanguageState | null = null;

/** The provider's current state for code that is not a hook; `null` while no provider is mounted. */
export function getAppLanguageState(): AppLanguageState | null {
  return current;
}

export function setAppLanguageState(state: AppLanguageState | null): void {
  current = state;
}
