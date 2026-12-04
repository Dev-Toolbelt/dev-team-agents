import type { EnvironmentReport } from '../../shared/api.js';
import { useT } from '../i18n/LanguageProvider.js';
import { IntegrationCards } from '../integrations/IntegrationList.js';

/**
 * The top-level Integrations tab: one card per integration the CLI lists, in account mode —
 * the token, the account fields, Test connection and Disconnect (ADR-0023).
 */
export function Integrations({
  environment,
  active = true,
  onAccountChanged,
}: {
  environment: EnvironmentReport | null;
  /** The tab is showing; the list reloads on each return to it. */
  active?: boolean;
  /** An account write or test succeeded: the project screens' account readouts are now stale. */
  onAccountChanged?: (() => void) | undefined;
}) {
  const t = useT();
  return (
    <section aria-label={t('integrations.title')} className="space-y-4">
      <p className="text-sm text-muted-foreground">{t('integrations.intro')}</p>
      <IntegrationCards mode="account" projectId={null} environment={environment} active={active} onAccountChanged={onAccountChanged} />
    </section>
  );
}
