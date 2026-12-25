import { Globe } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { useT } from '../i18n/LanguageProvider.js';
import { useScopedId } from '../navigation/tabScope.js';
import { useToolsCopy } from '../tools/copy.js';
import { toolIcon } from '../tools/toolIcons.js';
import { useRuns } from './RunsProvider.js';

/** One card per tool and the Static site, each saying what the user gets (S29, S50). Always on the Runs screen. */
export function RunsStartCards() {
  const t = useT();
  const TOOLS = useToolsCopy();
  const runs = useRuns();
  const scopedId = useScopedId();
  const tools = runs.tools !== null && runs.tools.ok ? runs.tools.data.workflows : [];
  const sites = runs.workflows !== null && runs.workflows.ok ? runs.workflows.data.workflows : [];
  const site = sites[0];
  if (tools.length === 0 && site === undefined) return null;
  return (
    <section aria-labelledby={scopedId('runs-start-heading')} className="space-y-3">
      <h4 id={scopedId('runs-start-heading')} className="text-sm font-medium">
        {t('runs.screen.startHere')}
      </h4>
      <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {tools.map((tool) => {
          const Icon = toolIcon(tool.name);
          return (
            <li key={tool.name} className="flex flex-col gap-3 rounded-lg border bg-card p-4">
              <span className="flex size-10 items-center justify-center rounded-lg bg-muted">
                <Icon className="size-5" aria-hidden="true" />
              </span>
              <div className="flex-1 space-y-1">
                <p className="text-sm font-semibold">{tool.title}</p>
                <p className="text-xs text-muted-foreground">{TOOLS.menu.hint(tool.name) ?? tool.description ?? ''}</p>
              </div>
              <Button type="button" size="sm" variant="outline" aria-label={t('runs.screen.startLabel', { tool: tool.title })} onClick={() => runs.requestIntake({ kind: 'tool-intake', workflow: tool.name })}>
                {t('runs.screen.start')}
              </Button>
            </li>
          );
        })}
        {site !== undefined ? (
          <li className="flex flex-col gap-3 rounded-lg border bg-card p-4">
            <span className="flex size-10 items-center justify-center rounded-lg bg-muted">
              <Globe className="size-5" aria-hidden="true" />
            </span>
            <div className="flex-1 space-y-1">
              <p className="text-sm font-semibold">{t('runs.site.title')}</p>
              <p className="text-xs text-muted-foreground">{t('runs.site.hint')}</p>
            </div>
            <Button type="button" size="sm" variant="outline" aria-label={t('runs.screen.startLabel', { tool: t('runs.site.title') })} onClick={() => runs.requestIntake({ kind: 'intake', workflow: site.name })}>
              {t('runs.screen.start')}
            </Button>
          </li>
        ) : null}
      </ul>
    </section>
  );
}
