import { createContext, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';

import type { AppLanguageState } from '../../shared/api.js';
import { createTranslator, type Translate } from '../../shared/i18n/index.js';
import { setAppLanguageState } from './languageStore.js';

/** What a view sees when no provider is mounted: English, with the launch lock on. */
const DEFAULT_STATE: AppLanguageState = {
  choice: 'auto',
  resolved: 'en',
  systemLanguage: '',
  regionalLocale: '',
  enabled: false,
};

const LanguageContext = createContext<AppLanguageState>(DEFAULT_STATE);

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
  const latest = useRef(state);
  latest.current = state;
  // Set while rendering so non-hook code called by a child in this same render already sees it.
  setAppLanguageState(state);

  useEffect(() => {
    setAppLanguageState(latest.current);
    const unsubscribe = subscribe(setState);
    return () => {
      unsubscribe();
      setAppLanguageState(null);
    };
  }, [subscribe]);

  return <LanguageContext.Provider value={state}>{children}</LanguageContext.Provider>;
}

export function useAppLanguage(): AppLanguageState {
  return useContext(LanguageContext);
}

export function useT(): Translate {
  const { resolved } = useAppLanguage();
  return useMemo(() => createTranslator(resolved), [resolved]);
}
