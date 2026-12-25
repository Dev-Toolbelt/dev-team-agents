import { Braces, Gauge, Puzzle } from 'lucide-react';

import { Badge } from '@/components/ui/badge';
import type { PluginView } from '../../shared/api.js';
import { useT } from '../i18n/LanguageProvider.js';
import { standingOf } from './PluginCard.js';

const categoryArt = {
  'token-efficiency': { Icon: Gauge, className: 'from-cyan-500/25 via-blue-500/15 to-transparent text-cyan-700 dark:text-cyan-300' },
  'code-intelligence': { Icon: Braces, className: 'from-violet-500/25 via-fuchsia-500/15 to-transparent text-violet-700 dark:text-violet-300' },
} as const;

/** A presentational catalog item. Details and all writes remain in the permanently mounted dialog. */
export function PluginCatalogCard({ plugin, onOpen }: { plugin: PluginView; onOpen: () => void }) {
  const t = useT();
  const art = categoryArt[plugin.category?.id as keyof typeof categoryArt] ?? { Icon: Puzzle, className: 'from-slate-500/20 via-slate-400/10 to-transparent text-slate-700 dark:text-slate-300' };
  const standing = standingOf(plugin, t);
  const hasInstallableRequirement = plugin.requirements.some((requirement) => !requirement.found && requirement.managed_tool !== null && requirement.managed_tool !== undefined);
  const action = !plugin.ready && (plugin.install != null || hasInstallableRequirement) ? t('integrations.plugin.install') : !plugin.enabled ? t('integrations.plugin.enable') : !plugin.configured ? t('integrations.plugin.configure') : t('integrations.plugin.manage');

  return (
    <button
      type="button"
      onClick={onOpen}
      className="group flex min-h-72 w-full flex-col overflow-hidden rounded-2xl border bg-card text-left shadow-sm transition-[border-color,box-shadow,transform] duration-200 hover:-translate-y-0.5 hover:border-primary/40 hover:shadow-md focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 motion-reduce:transform-none"
      aria-label={t('integrations.plugin.openDetails', { title: plugin.title })}
    >
      <span className={`flex h-28 items-center justify-center bg-gradient-to-br ${art.className}`} aria-hidden="true">
        <art.Icon className="size-12 drop-shadow-sm" strokeWidth={1.7} />
      </span>
      <span className="flex flex-1 flex-col gap-3 p-4">
        <span className="flex items-start justify-between gap-3">
          <span className="min-w-0">
            <h4 className="block truncate text-base font-semibold">{plugin.title}</h4>
            {plugin.category?.label ? <span className="mt-0.5 block text-xs text-muted-foreground">{plugin.category.label}</span> : null}
          </span>
          <Badge variant={standing.variant} className={standing.className}>{standing.label}</Badge>
        </span>
        <span className="line-clamp-3 text-sm leading-5 text-muted-foreground">{plugin.description}</span>
        <span className="mt-auto flex items-center justify-between gap-2">
          <span className="flex min-w-0 flex-wrap gap-1">
            {(plugin.tags ?? []).slice(0, 2).map((tag) => <Badge key={tag} variant="secondary" className="font-normal">{tag}</Badge>)}
          </span>
          <span className="shrink-0 text-sm font-medium text-primary">{action}</span>
        </span>
      </span>
    </button>
  );
}
