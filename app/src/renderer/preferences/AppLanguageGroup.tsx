import { useEffect, useId, useState } from 'react';

import type { AppLanguageChoice } from '../../shared/i18n/index.js';
import { useAppLanguage, useT } from '../i18n/LanguageProvider.js';
import { NATIVE_SELECT_CLASS } from '../nativeSelect.js';

const CHOICES: readonly { readonly value: AppLanguageChoice; readonly key: 'auto' | 'en' | 'ptBR' }[] = [
  { value: 'auto', key: 'auto' },
  { value: 'en', key: 'en' },
  { value: 'pt-BR', key: 'ptBR' },
];

const isChoice = (value: string): value is AppLanguageChoice => CHOICES.some((c) => c.value === value);

/**
 * The "App" group: the language of this app's own screens. It is machine-wide, written through the
 * main process and never through the CLI's preferences, and it is absent while the launch lock is on.
 */
export function AppLanguageGroup() {
  const t = useT();
  const state = useAppLanguage();
  const [shown, setShown] = useState<AppLanguageChoice>(state.choice);
  const [problem, setProblem] = useState<string | null>(null);
  const titleId = useId();
  const selectId = useId();
  const helpId = useId();

  useEffect(() => setShown(state.choice), [state.choice]);

  if (!state.enabled) return null;

  const choose = (next: string) => {
    if (!isChoice(next)) return;
    const previous = shown;
    setShown(next);
    setProblem(null);
    void window.devteam.setAppLanguage(next).then((answer) => {
      if (answer.ok) return;
      setShown(previous);
      setProblem(answer.message);
    });
  };

  return (
    <section aria-labelledby={titleId} className="rounded-xl border bg-card text-card-foreground shadow-sm">
      <header className="rounded-t-xl border-b bg-muted/40 px-5 py-4">
        <h3 id={titleId} className="text-base font-semibold tracking-tight">
          {t('preferences.app.title')}
        </h3>
        <p className="text-sm text-muted-foreground">{t('preferences.app.description')}</p>
      </header>
      <div className="space-y-2 px-5 py-4">
        <label htmlFor={selectId} className="text-sm font-medium">
          {t('preferences.appLanguage.label')}
        </label>
        <div>
          <select
            id={selectId}
            aria-describedby={helpId}
            className={NATIVE_SELECT_CLASS}
            value={shown}
            onChange={(event) => choose(event.target.value)}
          >
            {CHOICES.map((choice) => (
              <option key={choice.value} value={choice.value}>
                {t(`preferences.appLanguage.${choice.key}`)}
              </option>
            ))}
          </select>
        </div>
        <p id={helpId} className="text-sm text-muted-foreground">
          {t('preferences.appLanguage.help')}
        </p>
        {problem === null ? null : (
          <p role="alert" className="text-sm break-words whitespace-pre-wrap text-destructive">
            {problem}
          </p>
        )}
      </div>
    </section>
  );
}
