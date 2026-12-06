import { createContext, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';

import type { AppLanguageState } from '../../shared/api.js';
import { APP_LANGUAGE_ENABLED, createTranslator, type Translate } from '../../shared/i18n/index.js';
import { setAppLanguageState } from './languageStore.js';

/** What a view sees when no provider is mounted: English, with the launch lock as shipped. */
const DEFAULT_STATE: AppLanguageState = {
  choice: 'auto',
  resolved: 'en',
  systemLanguage: '',
  regionalLocale: '',
  enabled: APP_LANGUAGE_ENABLED,
};

const LanguageContext = createContext<AppLanguageState | null>(null);

type Subscribe = (listener: (state: AppLanguageState) => void) => () => void;

const subscribeToMainWindow: Subscribe = (listener) => window.devteam.onAppLanguageChanged(listener);

/**
 * Holds the app language and replaces it with each change the main process announces. Its children
 * are rendered in place, never remounted, so unsaved input survives a language change.
 */
export function LanguageProvider({
  initial,
  subscribe = subscribeToMainWindow,
  children,
}: {
  readonly initial: AppLanguageState;
  readonly subscribe?: Subscribe;
  readonly children: ReactNode;
}) {
  const [state, setState] = useState(initial);
  const latest = useRef(initial);

  useEffect(() => {
    // Non-hook callers read the store; it is written here and on each change, never while rendering.
    setAppLanguageState(latest.current);
    const unsubscribe = subscribe((next) => {
      latest.current = next;
      setAppLanguageState(next);
      setState(next);
    });
    return () => {
      unsubscribe();
      setAppLanguageState(null);
    };
  }, [subscribe]);

  return <LanguageContext.Provider value={state}>{children}</LanguageContext.Provider>;
}

export function useAppLanguage(): AppLanguageState {
  return useContext(LanguageContext) ?? DEFAULT_STATE;
}

/** The provider's state, or `null` outside any provider, for code that has its own fallback. */
export function useOptionalAppLanguage(): AppLanguageState | null {
  return useContext(LanguageContext);
}

export function useT(): Translate {
  const { resolved } = useAppLanguage();
  return useMemo(() => createTranslator(resolved), [resolved]);
}
