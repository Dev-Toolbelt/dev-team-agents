import { Badge } from '@/components/ui/badge';
import { useT } from '../i18n/LanguageProvider.js';
import { RunCard } from './RunCard.js';
import { RunDetailHost } from './RunDetailHost.js';
import { RunsHistory } from './RunsHistory.js';
import { useRuns } from './RunsProvider.js';
import { useRunHistory } from './useRunHistory.js';

/**
 * The top-level Execuções tab: what is running now, then everything that ran on this computer. A run's detail replaces
 * the lists; Minimize or the way back returns to them or to the screen the user came from. The tab stays mounted, so
 * the history is read when it becomes the visible one.
 */
export function RunsScreen({ active }: { active: boolean }) {
  const t = useT();
  const runs = useRuns();
  const history = useRunHistory(active);
  if (runs.detail !== null) return <RunDetailHost target={runs.detail} />;
  const inProgress = runs.cards.filter((card) => card.state !== 'unseen');
  return (
    <section aria-labelledby="runs-heading" className="mx-auto max-w-6xl space-y-6">
      <header className="space-y-1">
        <h2 id="runs-heading" className="text-base font-semibold">
          {t('runs.screen.heading')}
        </h2>
        <p className="line-clamp-2 text-sm text-muted-foreground">{t('runs.screen.intro')}</p>
      </header>
      {inProgress.length > 0 ? (
        <section aria-labelledby="runs-progress-heading" className="space-y-3">
          <h3 id="runs-progress-heading" className="flex items-center gap-2 text-sm font-semibold">
            {t('runs.screen.inProgress')}
            <Badge variant="secondary">{inProgress.length}</Badge>
          </h3>
          <ul className="grid gap-3 lg:grid-cols-2">
            {inProgress.map((card) => (
              <RunCard key={card.key} card={card} variant="screen" />
            ))}
          </ul>
        </section>
      ) : null}
      <section aria-labelledby="runs-history-heading" className="space-y-3">
        <h3 id="runs-history-heading" className="text-sm font-semibold">
          {t('runs.screen.history')}
        </h3>
        <RunsHistory history={history} inProgressCount={inProgress.length} />
      </section>
    </section>
  );
}
