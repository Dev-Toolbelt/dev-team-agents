import { useCallback, useEffect, useMemo, useRef } from 'react';
import { ExternalLink, FileX, Folder, FolderSearch } from 'lucide-react';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import type { ProjectRecord, WorkflowOutputGroup, WorkflowOutputItem } from '../../shared/api.js';
import type { MessageKey } from '../../shared/i18n/index.js';
import { KIND_ICONS, kindOfName } from '../files/fileKind.js';
import { FileGrid } from '../files/FileGrid.js';
import { useFileOpener } from '../files/useFileOpener.js';
import { ThumbCard } from '../files/ThumbCard.js';
import { usePreviewQueue, type PreviewAnswer } from '../files/usePreviewQueue.js';
import { formatDateTime, regionalLocale } from '../i18n/format.js';
import { useT } from '../i18n/LanguageProvider.js';
import { useScopedId } from '../navigation/tabScope.js';
import { PageLayout } from '../PageLayout.js';
import { Empty, Problem } from '../Problem.js';
import { toastRefusal } from '../toasts.js';
import type { RunOutputsState } from './useRunOutputs.js';

/** The run the Library opened for: the page scrolls to its block. `token` changes with every request. */
export interface LibraryFocus {
  readonly runId: string | null;
  readonly token: number;
}

/** What a run link asks the shell for: that run's detail on the Runs screen. */
export interface OutputRunRef {
  readonly projectPath: string;
  readonly workflow: string;
  readonly runId: string;
}

const SOURCE_KEYS: Readonly<Record<string, MessageKey>> = {
  'design-system': 'projects.runOutputs.source.design-system',
  'logo-kit': 'projects.runOutputs.source.logo-kit',
  'seo-guide': 'projects.runOutputs.source.seo-guide',
  'static-site': 'projects.runOutputs.source.static-site',
};

const TYPE_KEYS: Readonly<Record<WorkflowOutputItem['kind'], MessageKey>> = {
  image: 'projects.runOutputs.type.image',
  html: 'projects.runOutputs.type.html',
  text: 'projects.runOutputs.type.text',
  pdf: 'projects.runOutputs.type.pdf',
  other: 'projects.runOutputs.type.other',
};

/** Source order: the tools the app knows first, any other tool next, the project workflow last. */
function sourceRank(group: WorkflowOutputGroup): number {
  const known = Object.keys(SOURCE_KEYS).indexOf(group.workflow);
  if (known >= 0 && group.kind === 'tool') return known;
  return group.kind === 'tool' ? 10 : 20;
}

function nameOf(item: WorkflowOutputItem): string {
  const parts = item.path.split('/');
  return parts[parts.length - 1] ?? item.path;
}

const isVisual = (item: WorkflowOutputItem): boolean => item.type === 'file' && (item.kind === 'image' || item.kind === 'html');

/**
 * The Library tab of a project (D2): what its tools and the site workflow left, by source and then by
 * run. A file that is gone stays on its card or row, marked, with its actions off. Open and reveal go
 * through the artifact calls of the run, which name the file by step and key and never by path.
 */
export function ProjectRunOutputs({
  project,
  state,
  active,
  revision,
  focus,
  onOpenRun,
  onRetry,
}: {
  project: ProjectRecord;
  state: RunOutputsState;
  active: boolean;
  /** Refreshes that followed a run's end: each one is announced while the tab is on show. */
  revision: number;
  focus: LibraryFocus | null;
  onOpenRun?: ((ref: OutputRunRef) => void) | undefined;
  onRetry?: (() => void) | undefined;
}) {
  const t = useT();
  const scoped = useScopedId();
  const root = useRef<HTMLDivElement>(null);
  const ready = state.phase === 'ready' ? state : null;
  const groups = useMemo(() => (ready === null ? [] : [...ready.outputs.groups].sort((a, b) => sourceRank(a) - sourceRank(b))), [ready]);

  const previewIds = useMemo(
    () =>
      groups.flatMap((group, g) =>
        group.items.filter((item) => item.exists && item.kind === 'image' && item.type === 'file').map((item) => previewId(g, item)),
      ),
    [groups],
  );
  const loadPreview = useCallback(
    async (id: string): Promise<PreviewAnswer> => {
      for (const [g, group] of groups.entries()) {
        const item = group.items.find((candidate) => previewId(g, candidate) === id);
        if (item === undefined) continue;
        return window.devteam.workflowOutputPreview(project.path, item.path);
      }
      return { ok: false };
    },
    [groups, project.path],
  );
  const previews = usePreviewQueue(previewIds, loadPreview);
  const { openFile, prompt } = useFileOpener((id, mode) => window.devteam.openWorkflowOutput(id, mode));

  useEffect(() => {
    if (focus === null || ready === null) return;
    const target = focus.runId === null ? null : root.current?.querySelector<HTMLElement>(`[data-run-id="${CSS.escape(focus.runId)}"]`);
    (target ?? root.current)?.scrollIntoView({ block: 'start' });
    target?.querySelector<HTMLElement>('h4')?.focus();
  }, [focus?.token, ready === null]);

  const trail = [{ label: t('nav.section.library') }];

  if (ready === null) {
    return (
      <PageLayout trail={trail}>
        {state.phase === 'loading' ? (
          <p role="status" className="text-sm text-muted-foreground">
            {t('projects.runOutputs.loading')}
          </p>
        ) : state.phase === 'failed' ? (
          <div className="space-y-3">
            <Problem problem={state.problem} />
            {onRetry !== undefined ? (
              <Button variant="outline" size="sm" onClick={onRetry}>
                {t('projects.common.tryAgain')}
              </Button>
            ) : null}
          </div>
        ) : (
          <Empty>{t('projects.runOutputs.empty')}</Empty>
        )}
      </PageLayout>
    );
  }

  const missing = groups.reduce((sum, group) => sum + group.items.filter((item) => !item.exists).length, 0);

  async function open(item: WorkflowOutputItem, group: WorkflowOutputGroup) {
    const id = ['library-open', group.workflow, item.path].join('-');
    try {
      const file = await window.devteam.workflowOutputFile(project.path, item.path);
      if (file.ok) openFile({ id: file.id, name: file.name });
      else toastRefusal(t('projects.files.openRefused'), file.message, id);
    } catch (error) {
      toastRefusal(t('projects.files.openRefused'), String(error), id);
    }
  }

  async function reveal(item: WorkflowOutputItem, group: WorkflowOutputGroup) {
    const id = ['library-reveal', group.workflow, item.path].join('-');
    try {
      const answer = await window.devteam.revealWorkflowOutput(project.path, item.path);
      if (!answer.ok) toastRefusal(t('projects.runOutputs.revealRefused'), answer.message, id);
    } catch (error) {
      toastRefusal(t('projects.runOutputs.revealRefused'), String(error), id);
    }
  }

  const locale = regionalLocale();
  const whenOf = (group: WorkflowOutputGroup): string =>
    group.finished_at === null ? t('projects.runOutputs.noDate') : formatDateTime(new Date(group.finished_at * 1000), locale);

  return (
    <div ref={root}>
      <PageLayout
        trail={trail}
        className="gap-6"
        description={
          <>
            <p>{t('projects.runOutputs.intro')}</p>
            <p className="mt-1 text-xs">
              {t('projects.runOutputs.total', { count: ready.outputs.count })}
              {missing > 0 ? ` · ${t('projects.runOutputs.missing', { count: missing })}` : ''}
            </p>
          </>
        }
      >
        <p role="status" className="sr-only">
          {active && revision > 0 ? <span key={revision}>{t('projects.runOutputs.updated')}</span> : null}
        </p>

        {prompt}
        {groups.map((group, g) => {
          const sourceKey = SOURCE_KEYS[group.workflow];
          const title = sourceKey !== undefined ? t(sourceKey) : group.title;
          const facts = group.run_id === null ? undefined : ready.runs.get(group.run_id);
          const heading = t('projects.runOutputs.runHeading', { label: facts?.label ?? title, when: whenOf(group) });
          const visual = group.items.filter(isVisual);
          const rows = group.items.filter((item) => !isVisual(item));
          const headingId = scoped(`library-source-${g}`);
          return (
            <section key={group.workflow} aria-labelledby={headingId} className="space-y-3">
              <h3 id={headingId} className="text-sm font-semibold">
                {t('projects.runOutputs.sourceCount', { title, count: group.items.length })}
              </h3>
              <div data-run-id={group.run_id ?? undefined} className="space-y-3 rounded-lg border bg-card p-3">
                <div className="flex flex-wrap items-center gap-2">
                  <h4 tabIndex={-1} className="text-sm font-medium outline-hidden focus-visible:ring-[3px] focus-visible:ring-ring/50">
                    {group.run_id !== null && facts !== undefined && onOpenRun !== undefined ? (
                      <button
                        type="button"
                        aria-label={t('projects.runOutputs.runLink', { label: facts.label ?? title })}
                        className="text-left underline-offset-4 hover:underline focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:outline-hidden"
                        onClick={() => onOpenRun({ projectPath: project.path, workflow: group.workflow, runId: group.run_id as string })}
                      >
                        {heading}
                      </button>
                    ) : (
                      heading
                    )}
                  </h4>
                  {facts?.origin === 'cli' ? <Badge variant="outline">{t('projects.runOutputs.viaCli')}</Badge> : null}
                </div>

                {visual.length > 0 ? (
                  <FileGrid aria-label={t('projects.runOutputs.group', { title })}>
                    {visual.map((item) => {
                      const name = nameOf(item);
                      const preview = previews[previewId(g, item)];
                      const showing = preview?.phase === 'ready' ? 'image' : preview === undefined && previewIds.includes(previewId(g, item)) ? 'loading' : 'icon';
                      const openable = item.exists;
                      return (
                        <ThumbCard
                          key={item.path}
                          name={name}
                          kind={t(TYPE_KEYS[item.kind])}
                          showing={item.exists ? showing : 'icon'}
                          preview={item.exists ? preview : undefined}
                          icon={KIND_ICONS[kindOfName(name)]}
                          {...(openable ? { onOpen: () => void open(item, group), openLabel: t('projects.runOutputs.openNamed', { name }) } : {})}
                        >
                          {!item.exists ? (
                            <Badge variant="outline" className="absolute top-1 left-1 bg-card">
                              <FileX aria-hidden="true" />
                              {t('projects.runOutputs.notFound')}
                            </Badge>
                          ) : (
                            <Button
                              type="button"
                              variant="secondary"
                              size="icon-xs"
                              aria-label={t('projects.runOutputs.revealNamed', { name })}
                              title={t('projects.runOutputs.reveal')}
                              onClick={() => void reveal(item, group)}
                              className="absolute top-1 right-1 opacity-90"
                            >
                              <FolderSearch aria-hidden="true" />
                            </Button>
                          )}
                        </ThumbCard>
                      );
                    })}
                  </FileGrid>
                ) : null}

                {rows.length > 0 ? (
                  <ul aria-label={t('projects.runOutputs.group', { title })} className="divide-y rounded-md border">
                    {rows.map((item) => {
                      const name = nameOf(item);
                      const Icon = item.type === 'folder' ? Folder : KIND_ICONS[kindOfName(name)];
                      const type = item.type === 'folder' ? t('projects.runOutputs.folder') : t(TYPE_KEYS[item.kind]);
                      return (
                        <li key={item.path} className={`flex flex-wrap items-center gap-3 px-3 py-2 ${item.exists ? '' : 'opacity-70'}`}>
                          <Icon className="size-5 shrink-0 text-muted-foreground" aria-hidden="true" />
                          <div className="min-w-0 flex-1">
                            <p className="truncate text-sm font-medium" title={item.path}>
                              {name}
                            </p>
                            <p className="text-xs text-muted-foreground">{t('projects.runOutputs.meta', { type, when: whenOf(group) })}</p>
                          </div>
                          {!item.exists ? (
                            <Badge variant="outline">
                              <FileX aria-hidden="true" />
                              {t('projects.runOutputs.notFound')}
                            </Badge>
                          ) : null}
                          <Button
                            type="button"
                            variant="outline"
                            size="xs"
                            disabled={!item.exists || item.type === 'folder'}
                            aria-label={t('projects.runOutputs.openNamed', { name })}
                            title={item.exists && item.type === 'folder' ? t('projects.runOutputs.openUnavailable') : undefined}
                            onClick={() => void open(item, group)}
                          >
                            <ExternalLink aria-hidden="true" />
                            {t('projects.runOutputs.open')}
                          </Button>
                          <Button
                            type="button"
                            variant="outline"
                            size="xs"
                            disabled={!item.exists}
                            aria-label={t('projects.runOutputs.revealNamed', { name })}
                            onClick={() => void reveal(item, group)}
                          >
                            <FolderSearch aria-hidden="true" />
                            {t('projects.runOutputs.reveal')}
                          </Button>
                        </li>
                      );
                    })}
                  </ul>
                ) : null}
              </div>
            </section>
          );
        })}
      </PageLayout>
    </div>
  );
}

function previewId(group: number, item: WorkflowOutputItem): string {
  return [String(group), item.path].join(':');
}
