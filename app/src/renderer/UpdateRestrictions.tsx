import type { IntegratedUpdateSnapshot } from '../shared/update.js';
import { useT } from './i18n/LanguageProvider.js';

export function UpdateRestrictions({ blocked, condensedTrust = false }: { readonly blocked: IntegratedUpdateSnapshot['blockedComponents']; readonly condensedTrust?: boolean }) {
  const t = useT();
  if (blocked === undefined) return null;
  const grouped = new Map<string, Array<'app' | 'cli' | 'core'>>();
  for (const component of ['app', 'cli', 'core'] as const) {
    const code = blocked[component];
    // The rate limit is a property of the check, not of a component, and the surrounding screen already states it.
    if (code === undefined || code === 'update_app_rate_limited') continue;
    grouped.set(code, [...(grouped.get(code) ?? []), component]);
  }
  if (grouped.size === 0) return null;

  return <ul aria-label={t('update.restrictions')} className="space-y-1 text-sm">
    {[...grouped.entries()].map(([code, components]) => {
      const detail = condensedTrust && (code === 'update_trust_unavailable' || code === 'update_cli_trust_unavailable')
        ? t('update.componentsWithheld', { components: components.map((component) => t(`update.component.${component}`)).join(', ') })
        : code === 'update_cli_custom_path_blocked' ? t('update.customPath')
        : code === 'update_cli_unavailable' ? t('update.cliMissing')
          : code === 'update_cli_asset_unavailable' ? t('update.assetMissing')
            : code === 'update_cli_trust_unavailable' ? t('update.trustMissing')
              : code === 'update_trust_unavailable' ? t('update.buildTrustMissing') : t('update.componentBlocked');
      return condensedTrust && (code === 'update_trust_unavailable' || code === 'update_cli_trust_unavailable')
        ? <li key={code}>{detail}</li>
        : <li key={code}><strong>{components.map((component) => t(`update.component.${component}`)).join(', ')}</strong>: {detail}</li>;
    })}
  </ul>;
}
