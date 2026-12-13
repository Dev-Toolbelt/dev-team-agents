import type { IntegratedUpdateSnapshot } from '../shared/update.js';
import { useT } from './i18n/LanguageProvider.js';

export function UpdateRestrictions({ blocked }: { readonly blocked: IntegratedUpdateSnapshot['blockedComponents'] }) {
  const t = useT();
  if (blocked === undefined || Object.keys(blocked).length === 0) return null;
  return <ul aria-label={t('update.restrictions')} className="space-y-1 text-sm">
    {(['app', 'cli', 'core'] as const).map((component) => {
      const code = blocked[component];
      if (code === undefined) return null;
      const detail = code === 'update_cli_custom_path_blocked' ? t('update.customPath')
        : code === 'update_cli_unavailable' ? t('update.cliMissing')
          : code === 'update_cli_asset_unavailable' ? t('update.assetMissing')
            : code === 'update_cli_trust_unavailable' ? t('update.trustMissing') : t('update.componentBlocked');
      return <li key={component}><strong>{t(`update.component.${component}`)}</strong>: {detail}</li>;
    })}
  </ul>;
}
