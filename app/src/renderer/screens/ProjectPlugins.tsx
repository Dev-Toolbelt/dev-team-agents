import { useCallback, useEffect, useRef, useState } from 'react';
import { CircleAlert, Puzzle } from 'lucide-react';

import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import type { EnvironmentReport, PluginList, ProjectRecord } from '../../shared/api.js';
import { useT } from '../i18n/LanguageProvider.js';
import { Slot } from '../git/Slot.js';
import { useScopedId } from '../navigation/tabScope.js';
import { PageLayout } from '../PageLayout.js';
import { PluginCard } from '../plugins/PluginCard.js';
import { PluginCatalogCard } from '../plugins/PluginCatalogCard.js';
import { Empty, Loading, Problem } from '../Problem.js';
import { useOnActivate } from '../useOnDeactivate.js';
import { useOperation } from '../useOperation.js';

/**
 * The Plugins tab of one project's screen: one card per plugin the CLI lists, drawn only from
 * what `plugin list` says (ADR-0019 § 5). A plugin added to the core appears here with no
 * change to the app.
 *
 * `onDirtyChange` reports the number of unsaved config edits across all cards, so the screen
 * that owns the tabs can warn before the person leaves with edits pending.
 */
export function ProjectPlugins({
  project,
  environment,
  onDirtyChange,
  onRunningChange,
  active = true,
}: {
  project: ProjectRecord;
  environment: EnvironmentReport | null;
  /** Whether the section is on show; it stays mounted while hidden and reads again on return. */
  active?: boolean;
  onDirtyChange: (count: number) => void;
  /** How many actions are running across all cards, so leaving can warn about them. */
  onRunningChange: (count: number) => void;
}) {
  const t = useT();
  const scoped = useScopedId();
  const projectId = project.project_id;
  const { state, refreshing, reload } = useOperation(() => window.devteam.projectPlugins(projectId), [projectId]);
  // Another tab of the same project may have written since; drafts live in the cards and stay.
  useOnActivate(active, reload);
  const [openCards, setOpenCards] = useState<Readonly<Record<string, boolean>>>({});
  const setCardOpen = useCallback((name: string, open: boolean) => {
    setOpenCards((previous) => (previous[name] === open ? previous : { ...previous, [name]: open }));
  }, []);
  const [dirty, setDirty] = useState<Readonly<Record<string, number>>>({});

  // The last list that loaded. A reload that fails must not unmount the cards: their drafts
  // are the only copy of what the person typed.
  const lastGood = useRef<PluginList | null>(null);
  if (state.phase === 'done' && state.result.ok) lastGood.current = state.result.data;

  const cardDirty = useCallback((name: string, count: number) => {
    if (count > 0) setCardOpen(name, true);
    setDirty((previous) => {
      if ((previous[name] ?? 0) === count) return previous;
      const next = { ...previous };
      if (count === 0) delete next[name];
      else next[name] = count;
      return next;
    });
  }, [setCardOpen]);

  const [running, setRunning] = useState<Readonly<Record<string, number>>>({});
  const cardRunning = useCallback((name: string, count: number) => {
    if (count > 0) setCardOpen(name, true);
    setRunning((previous) => {
      if ((previous[name] ?? 0) === count) return previous;
      const next = { ...previous };
      if (count === 0) delete next[name];
      else next[name] = count;
      return next;
    });
  }, [setCardOpen]);
  const runningTotal = Object.values(running).reduce((sum, count) => sum + count, 0);
  useEffect(() => {
    onRunningChange(runningTotal);
  }, [runningTotal, onRunningChange]);

  const total = Object.values(dirty).reduce((sum, count) => sum + count, 0);
  useEffect(() => {
    onDirtyChange(total);
  }, [total, onDirtyChange]);

  const seenState = useRef(state);
  const listVersion = useRef(0);
  if (seenState.current !== state) {
    seenState.current = state;
    if (state.phase === 'done') listVersion.current += 1;
  }

  const trail = [{ label: t('nav.section.plugins') }];
  const list = lastGood.current;
  if (list === null) {
    return (
      <PageLayout trail={trail}>
        {state.phase === 'loading' ? (
          <Loading what="devteam plugin list" />
        ) : !state.result.ok ? (
          <div className="space-y-4">
            <Problem problem={state.result} />
            <Button variant="outline" size="sm" onClick={reload}>
              {t('integrations.list.tryAgain')}
            </Button>
          </div>
        ) : null}
      </PageLayout>
    );
  }

  const reloadProblem = state.phase === 'done' && !state.result.ok ? state.result : null;
  const projectPlugins = list.plugins.filter((plugin) => plugin.scope !== 'global');
  const categories = [...projectPlugins]
    .sort((a, b) => (a.category?.label ?? '').localeCompare(b.category?.label ?? '') || a.title.localeCompare(b.title))
    .reduce<ReadonlyMap<string, { readonly label: string; readonly plugins: PluginList['plugins'] }>>((groups, plugin) => {
      const id = plugin.category?.id ?? 'other';
      const previous = groups.get(id);
      const next = previous === undefined ? { label: plugin.category?.label ?? t('integrations.plugin.otherCategory'), plugins: [plugin] } : { ...previous, plugins: [...previous.plugins, plugin] };
      return new Map(groups).set(id, next);
    }, new Map());

  return (
    <PageLayout trail={trail} className="gap-5">
      {reloadProblem !== null ? (
        <div className="space-y-2">
          <Problem problem={reloadProblem} />
          <Button variant="outline" size="sm" onClick={reload}>
            {t('integrations.list.tryAgain')}
          </Button>
        </div>
      ) : null}
      {list.invalid.length > 0 ? (
        <Alert variant="destructive" role="status">
          <CircleAlert />
          <AlertTitle>
            {list.invalid.length === 1 ? t('integrations.plugin.skippedOne') : t('integrations.plugin.skippedMany', { count: list.invalid.length })}
          </AlertTitle>
          <AlertDescription>
            <p>{t('integrations.plugin.skippedBody')}</p>
            <ul className="mt-1 list-disc pl-5">
              {list.invalid.map((item) => (
                <li key={item.name_or_dir}>
                  <span className="font-mono">{item.name_or_dir}</span>: {item.problem}
                </li>
              ))}
            </ul>
          </AlertDescription>
        </Alert>
      ) : null}
      {projectPlugins.length === 0 ? (
        <div className="flex flex-col items-center gap-2 rounded-xl border border-dashed py-10 text-center">
          <Puzzle className="size-6 text-muted-foreground" aria-hidden="true" />
          <NoPlugins project={project} />
        </div>
      ) : (
        <>
          {[...categories.entries()].map(([id, group]) => (
            <section key={id} aria-labelledby={scoped(`plugin-category-${id}`)} className="space-y-3">
              <h3 id={scoped(`plugin-category-${id}`)} className="text-sm font-semibold tracking-wide text-muted-foreground">{group.label}</h3>
              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3">
                {group.plugins.map((plugin) => <PluginCatalogCard key={plugin.name} plugin={plugin} onOpen={() => setCardOpen(plugin.name, true)} />)}
              </div>
            </section>
          ))}
          {projectPlugins.map((plugin) => (
            <PluginCard key={plugin.name} projectId={projectId} plugin={plugin} environment={environment} refreshing={refreshing} reloadFailed={reloadProblem !== null} listVersion={listVersion.current} onChanged={reload} onDirtyChange={cardDirty} onRunningChange={cardRunning} open={openCards[plugin.name] ?? false} onOpenChange={setCardOpen} lockedReason={(dirty[plugin.name] ?? 0) > 0 ? t('integrations.plugin.lockedDirty') : (running[plugin.name] ?? 0) > 0 ? t('integrations.plugin.lockedRunning') : null} />
          ))}
        </>
      )}
    </PageLayout>
  );
}

/**
 * Why a project lists no plugins. Plugins ship in the core version a project resolves to, and
 * `plugins/` is optional there (ADR-0019 amendment), so a version older than the plugin system
 * answers with an empty list rather than an error. Saying which version, and how to move off
 * it, is what lets the person act; "no plugins" alone reads as a broken screen.
 */
function NoPlugins({ project }: { project: ProjectRecord }) {
  const t = useT();
  const version = project.resolves_to;
  const code = 'rounded bg-muted px-1 py-0.5 font-mono text-xs text-foreground';
  return (
    <Empty>
      {version === null ? (
        <>{t('integrations.plugin.noneUnresolved')}</>
      ) : (
        <Slot
          text={t('integrations.plugin.noneShips', { version: '{version}' })}
          slots={{ version: <span className="font-medium text-foreground">{version}</span> }}
        />
      )}
      <span className="mt-2 block">
        {project.pin !== null ? (
          <Slot
            text={t('integrations.plugin.nonePinned', { pin: project.pin, release: '{release}', sync: '{sync}' })}
            slots={{
              release: <code className={code}>devteam pin --release</code>,
              sync: <code className={code}>devteam sync</code>,
            }}
          />
        ) : (
          <Slot
            text={t('integrations.plugin.noneUnpinned', { update: '{update}' })}
            slots={{ update: <code className={code}>devteam update</code> }}
          />
        )}
      </span>
    </Empty>
  );
}
