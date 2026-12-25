import type { EnvironmentReport } from '../../shared/api.js';
import { useT } from '../i18n/LanguageProvider.js';
import { IntegrationCards } from '../integrations/IntegrationList.js';
import { PageLayout } from '../PageLayout.js';

/**
 * The top-level Integrations tab: one card per integration the CLI lists, in account mode —
 * the token, the account fields, Test connection and Disconnect (ADR-0023).
 */
export function Integrations({
  environment,
  active = true,
  onAccountChanged,
  onDirtyChange,
  onRunningChange,
}: {
  environment: EnvironmentReport | null;
  /** The tab is showing; the list reloads on each return to it. */
  active?: boolean;
  /** An account write or test succeeded: the project screens' account readouts are now stale. */
  onAccountChanged?: (() => void) | undefined;
  onDirtyChange?: ((count: number) => void) | undefined;
  onRunningChange?: ((count: number) => void) | undefined;
}) {
  const t = useT();
  return (
    <PageLayout trail={[{ label: t('integrations.title') }]} description={t('integrations.intro')}>
      <IntegrationCards
        mode="account"
        projectId={null}
        environment={environment}
        active={active}
        onAccountChanged={onAccountChanged}
        {...(onDirtyChange !== undefined ? { onDirtyChange } : {})}
        {...(onRunningChange !== undefined ? { onRunningChange } : {})}
      />
    </PageLayout>
  );
}
