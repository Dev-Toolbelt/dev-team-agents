import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react';
import { CircleAlert, Puzzle } from 'lucide-react';

import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import type { EnvironmentReport, GlobalPluginList } from '../../shared/api.js';
import { useT } from '../i18n/LanguageProvider.js';
import { PageLayout } from '../PageLayout.js';
import { Empty, Loading, Problem } from '../Problem.js';
import { useOperation, unreachable } from '../useOperation.js';
import { PluginCard } from '../plugins/PluginCard.js';
import { PluginCatalogCard } from '../plugins/PluginCatalogCard.js';

/** Machine-wide plugins are installed, configured and enabled once for every bound project. */
export function GlobalPlugins({
  environment,
  active = true,
  onDirtyChange,
  onRunningChange,
}: {
  environment: EnvironmentReport | null;
  active?: boolean;
  /** How many edits are unsaved and how many actions run, across the cards. */
  onDirtyChange?: ((count: number) => void) | undefined;
  onRunningChange?: ((count: number) => void) | undefined;
}) {
  const t = useT();
  const { state, refreshing, reload } = useOperation(() => window.devteam.globalPlugins?.() ?? Promise.resolve(unreachable('Global plugins require an updated app and CLI.')), []);
  const [openCards, setOpenCards] = useState<Readonly<Record<string, boolean>>>({});
  const [running, setRunning] = useState<Readonly<Record<string, number>>>({});
  const listVersion = useRef(0);
  const [dirty, setDirty] = useState<Readonly<Record<string, number>>>({});
  const lastGood = useRef<GlobalPluginList | null>(null);
  if (state.phase === 'done' && state.result.ok) lastGood.current = state.result.data;
  const setCardOpen = useCallback((name: string, open: boolean) => setOpenCards((previous) => ({ ...previous, [name]: open })), []);
  const setCardRunning = useCallback((name: string, count: number) => setRunning((previous) => previous[name] === count ? previous : ({ ...previous, [name]: count })), []);
  const setCardDirty = useCallback((name: string, count: number) => setDirty((previous) => previous[name] === count ? previous : ({ ...previous, [name]: count })), []);
  const dirtyTotal = Object.values(dirty).reduce((sum, count) => sum + count, 0);
  const runningTotal = Object.values(running).reduce((sum, count) => sum + count, 0);
  useEffect(() => onDirtyChange?.(dirtyTotal), [dirtyTotal]);
  useEffect(() => onRunningChange?.(runningTotal), [runningTotal]);
  const lastState = useRef(state);
  if (lastState.current !== state) { lastState.current = state; if (state.phase === 'done') listVersion.current += 1; }
  const reloadRef = useRef(reload);
  reloadRef.current = reload;
  const wasActive = useRef(active);
  useEffect(() => { if (active && !wasActive.current) reloadRef.current(); wasActive.current = active; }, [active]);
  const list = lastGood.current;
  const page = (children: ReactNode) => (
    <PageLayout trail={[{ label: t('integrations.globalPlugins.title') }]} description={t('integrations.globalPlugins.intro')} className="gap-5">
      {children}
    </PageLayout>
  );
  if (list === null) {
    if (state.phase === 'loading') return page(<Loading what="devteam plugin global list" />);
    if (!state.result.ok) return page(<div className="space-y-2"><Problem problem={state.result} /><Button onClick={reload}>{t('integrations.list.tryAgain')}</Button></div>);
  }
  if (list === null) return null;
  const reloadProblem = state.phase === 'done' && !state.result.ok ? state.result : null;
  const categories = [...list.plugins].sort((a, b) => (a.category?.label ?? '').localeCompare(b.category?.label ?? '') || a.title.localeCompare(b.title)).reduce<ReadonlyMap<string, { readonly label: string; readonly plugins: GlobalPluginList['plugins'] }>>((groups, plugin) => {
    const id = plugin.category?.id ?? 'other'; const previous = groups.get(id);
    return new Map(groups).set(id, previous === undefined ? { label: plugin.category?.label ?? t('integrations.plugin.otherCategory'), plugins: [plugin] } : { ...previous, plugins: [...previous.plugins, plugin] });
  }, new Map());
  return page(<>
    {list.legacy_project_settings > 0 ? <Alert><CircleAlert /><AlertTitle>{t('integrations.globalPlugins.legacyTitle')}</AlertTitle><AlertDescription>{t('integrations.globalPlugins.legacyBody', { count: list.legacy_project_settings })}</AlertDescription></Alert> : null}
    {reloadProblem !== null ? <div className="space-y-2"><Problem problem={reloadProblem} /><Button variant="outline" size="sm" onClick={reload}>{t('integrations.list.tryAgain')}</Button></div> : null}
    {list.invalid.length > 0 ? <Alert variant="destructive"><CircleAlert /><AlertTitle>{t('integrations.plugin.skippedOne')}</AlertTitle><AlertDescription>{t('integrations.plugin.skippedBody')}</AlertDescription></Alert> : null}
    {list.plugins.length === 0 ? <div className="flex flex-col items-center gap-2 rounded-xl border border-dashed py-10 text-center"><Puzzle className="size-6 text-muted-foreground" aria-hidden="true" /><Empty>{t('integrations.globalPlugins.empty')}</Empty></div> : <>{[...categories.entries()].map(([id, group]) => <section key={id} aria-labelledby={`global-plugin-category-${id}`} className="space-y-3"><h3 id={`global-plugin-category-${id}`} className="text-sm font-semibold tracking-wide text-muted-foreground">{group.label}</h3><div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3">{group.plugins.map((plugin) => <PluginCatalogCard key={plugin.name} plugin={plugin} onOpen={() => setCardOpen(plugin.name, true)} />)}</div></section>)}{list.plugins.map((plugin) => <PluginCard key={plugin.name} projectId={null} scope="global" plugin={plugin} environment={environment} refreshing={refreshing} reloadFailed={reloadProblem !== null} listVersion={listVersion.current} onChanged={reload} onDirtyChange={setCardDirty} onRunningChange={setCardRunning} open={openCards[plugin.name] ?? false} onOpenChange={setCardOpen} lockedReason={(dirty[plugin.name] ?? 0) > 0 ? t('integrations.plugin.lockedDirty') : (running[plugin.name] ?? 0) > 0 ? t('integrations.plugin.lockedRunning') : null} />)}</>}
  </>);
}
