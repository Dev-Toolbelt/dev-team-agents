import type { AppLanguageState } from '../../shared/api.js';
import { setAppLanguageState } from './languageStore.js';

/** What a window falls back to when the main process cannot answer: English, never a blank screen. */
function fallbackState(): AppLanguageState {
  const system = typeof navigator === 'undefined' ? '' : navigator.language;
  return { choice: 'auto', resolved: 'en', systemLanguage: system, regionalLocale: system, enabled: false };
}

/**
 * Read before a window's first render, so no screen paints in the wrong language first. The state is
 * also stored for non-hook callers, which run during that first render before any effect has.
 */
export async function readInitialLanguage(
  source: () => Promise<AppLanguageState> = () => window.devteam.appLanguage(),
): Promise<AppLanguageState> {
  let state: AppLanguageState;
  try {
    state = await source();
  } catch {
    state = fallbackState();
  }
  setAppLanguageState(state);
  return state;
}
