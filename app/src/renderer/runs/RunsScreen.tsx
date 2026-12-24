import { Badge } from '@/components/ui/badge';
import { useT } from '../i18n/LanguageProvider.js';
import { useScopedId } from '../navigation/tabScope.js';
import { PageLayout } from '../PageLayout.js';
import { RunCard } from './RunCard.js';
import { RunDetailHost } from './RunDetailHost.js';
import { RunsHistory } from './RunsHistory.js';
import { useRuns } from './RunsProvider.js';
import { useRunHistory } from './useRunHistory.js';

/**
 * The Execuções screen: what is running now, then everything that ran on this computer. A run's detail replaces
 * the lists; Minimize or the way back returns to them or to the screen the user came from. The screen stays mounted, so
 * the history is read when it becomes the visible one. `tabId` is the workspace tab it is in (`null` is All projects);
 * `initialProjectId` is read on mount, so a host that changes project remounts it.
 */
export function RunsScreen({ active, tabId = null, initialProjectId }: { active: boolean; tabId?: string | null; initialProjectId?: string | undefined }) {
  const t = useT();
  const runs = useRuns();
  const scopedId = useScopedId();
  const history = useRunHistory(active, initialProjectId);
  const detail = runs.detailOf(tabId);
  if (detail !== null) return <RunDetailHost target={detail} tabId={tabId} />;
  const inProgress = runs.cards.filter((card) => card.state !== 'unseen');
  return (
    <PageLayout
      trail={[{ label: t('runs.screen.heading') }]}
      description={<p className="line-clamp-2">{t('runs.screen.intro')}</p>}
      className="mx-auto max-w-6xl gap-6"
    >
      {inProgress.length > 0 ? (
        <section aria-labelledby={scopedId('runs-progress-heading')} className="space-y-3">
          <h3 id={scopedId('runs-progress-heading')} className="flex items-center gap-2 text-sm font-semibold">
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
      <section aria-labelledby={scopedId('runs-history-heading')} className="space-y-3">
        <h3 id={scopedId('runs-history-heading')} className="text-sm font-semibold">
          {t('runs.screen.history')}
        </h3>
        <RunsHistory history={history} inProgressCount={inProgress.length} />
      </section>
    </PageLayout>
  );
}
