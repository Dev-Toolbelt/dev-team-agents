import { useT } from '../i18n/LanguageProvider.js';
import { AppLanguageGroup } from '../preferences/AppLanguageGroup.js';

/** The app-level Settings screen: reachable with no project, and what is set here is machine-wide. */
export function Settings() {
  const t = useT();
  return (
    <section aria-labelledby="app-settings-heading" className="space-y-4">
      <h2 id="app-settings-heading" className="text-base font-semibold">
        {t('shell.tab.settings')}
      </h2>
      <AppLanguageGroup />
    </section>
  );
}
