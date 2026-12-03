import type { AppLanguageState } from '../../shared/api.js';

/** What a window falls back to when the main process cannot answer: English, never a blank screen. */
function fallbackState(): AppLanguageState {
  const system = typeof navigator === 'undefined' ? '' : navigator.language;
  return { choice: 'auto', resolved: 'en', systemLanguage: system, regionalLocale: system, enabled: false };
}

/** Read before a window's first render, so no screen paints in the wrong language first. */
export async function readInitialLanguage(
  source: () => Promise<AppLanguageState> = () => window.devteam.appLanguage(),
): Promise<AppLanguageState> {
  try {
    return await source();
  } catch {
    return fallbackState();
  }
}
