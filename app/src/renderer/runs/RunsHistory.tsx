import { useEffect, useId, useState } from 'react';
import { Globe, Loader2, MoreHorizontal } from 'lucide-react';

import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from '@/components/ui/dropdown-menu';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import { cn } from '@/lib/utils';
import type { WorkflowDefinition, WorkflowHistoryEntry } from '../../shared/api.js';
import { formatDuration } from '../boardModel.js';
import { useT } from '../i18n/LanguageProvider.js';
import { NATIVE_SELECT_CLASS } from '../nativeSelect.js';
import { ProviderIcon, providerLabel } from '../providers/ProviderIcon.js';
import { Problem } from '../Problem.js';
import { toastInfo, toastRefusal } from '../toasts.js';
import { toolIcon } from '../tools/toolIcons.js';
import { STATUS_TONES, type RunStatus } from './runTones.js';
import { useRunNames, useRuns } from './RunsProvider.js';
import { dayRelation, groupByDay, type HistoryFilters, type HistoryTone, type PeriodFilter } from './runsModel.js';
import { clockTime, shortDate } from './runsText.js';
import { saveRunLog } from './saveLog.js';
import type { HistoryRow, useRunHistory } from './useRunHistory.js';

type History = ReturnType<typeof useRunHistory>;

const TONE_STATUS: Readonly<Record<HistoryTone, RunStatus>> = {
  completed: 'completed',
  failed: 'failed',
  cancelled: 'cancelled',
  interrupted: 'interrupted',
  waiting: 'waiting',
};

const STATUS_CHIPS: readonly HistoryFilters['status'][] = ['all', 'completed', 'failed', 'cancelled', 'interrupted', 'waiting'];
const PERIODS: readonly PeriodFilter[] = ['any', 'today', 'yesterday', 'week'];

function Chip({ pressed, onClick, children }: { pressed: boolean; onClick: () => void; children: string }) {
  return (
    <Button
      type="button"
      size="xs"
      variant="outline"
      aria-pressed={pressed}
      onClick={onClick}
      // The `dark:` twins are needed: the outline variant sets its own dark background and border,
      // which outrank the unprefixed classes and would leave dark text on a dark chip.
      className={cn(
        pressed &&
          'border-foreground bg-foreground text-background hover:bg-foreground hover:text-background dark:border-foreground dark:bg-foreground dark:hover:bg-foreground',
      )}
    >
      {children}
    </Button>
  );
}

function StatusChip({ tone }: { tone: HistoryTone }) {
  const t = useT();
  const status = TONE_STATUS[tone];
  const { icon: Icon, chip, spin } = STATUS_TONES[status];
  return (
    <Badge variant="ghost" className={cn('whitespace-nowrap', chip)}>
      <Icon className={cn(spin === true && 'motion-safe:animate-spin')} aria-hidden="true" />
      {t(('runs.status.' + status) as 'runs.status.running')}
    </Badge>
  );
}

function stepOf(definitions: readonly WorkflowDefinition[], entry: WorkflowHistoryEntry): { index: number; title: string } | null {
  if (entry.failed_step === null) return null;
  const steps = definitions.find((definition) => definition.name === entry.workflow)?.steps ?? [];
  const at = steps.findIndex((step) => step.id === entry.failed_step);
  return at === -1 ? { index: 0, title: entry.failed_step } : { index: at + 1, title: steps[at]?.title ?? entry.failed_step };
}

/** The muted note under a row's label: why it failed, was interrupted or waits (S30). */
function noteOf(t: ReturnType<typeof useT>, definitions: readonly WorkflowDefinition[], row: HistoryRow): string | null {
  const { entry, tone } = row;
  if (tone === 'failed') {
    const step = stepOf(definitions, entry);
    return step === null ? null : step.index === 0 ? step.title : t('runs.note.failedAt', { step: step.index, title: step.title });
  }
  if (tone === 'interrupted') return entry.stop_cause === 'app-quit' ? t('runs.note.interrupted') : null;
  if (tone === 'waiting') return entry.waiting_on === 'decision' ? t('runs.note.waitingDecision') : t('runs.note.waitingApproval');
  return null;
}

function RowActions({ row }: { row: HistoryRow }) {
  const t = useT();
  const runs = useRuns();
  const { entry, tone } = row;
  const [zipping, setZipping] = useState(false);
  const label = entry.label ?? entry.workflow;
  const isTool = entry.kind === 'tool';
  const standalone = entry.destination === 'standalone';
  const canRef = runs.features.includes('run-ref');
  // Main refuses every standalone resume (app-tools S20): a tool run is run again, a project run resumes.
  const resumable = entry.resumable && !standalone && tone !== 'completed' && (entry.kind === 'project' || tone === 'waiting');
  const ref = { path: entry.path, workflow: entry.workflow, runId: entry.run_id };

  async function download() {
    setZipping(true);
    try {
      const answer = await window.devteam.saveToolResults(entry.path, entry.workflow);
      if (answer.saved) toastInfo(t('runs.detail.fileOpened'), 'tool-results-save');
      else if (!answer.cancelled) toastRefusal(t('runs.detail.fileRefused'), answer.message ?? '', 'tool-results-save');
    } catch (error) {
      toastRefusal(t('runs.detail.fileRefused'), String(error), 'tool-results-save');
    } finally {
      setZipping(false);
    }
  }
  async function reveal() {
    try {
      const answer = await window.devteam.revealToolFolder(entry.path);
      if (!answer.ok) toastRefusal(t('runs.detail.fileRefused'), answer.message, 'tool-results-reveal');
    } catch (error) {
      toastRefusal(t('runs.detail.fileRefused'), String(error), 'tool-results-reveal');
    }
  }

  // One condition for the note and for every action that needs the folder. `workspace` describes a run folder only.
  const folderGone = !entry.folder_exists || (standalone && !entry.workspace);
  return (
    <div className="flex items-center justify-end gap-1.5">
      {tone === 'waiting' && resumable ? (
        <Button type="button" size="sm" onClick={() => void runs.resumeRun(entry.path, entry.workflow, entry.run_id)}>
          {t('runs.table.resume')}
        </Button>
      ) : null}
      <Button type="button" size="sm" variant="outline" aria-label={t('runs.table.detailsLabel', { label })} onClick={() => runs.openDetail({ ...ref, entry })}>
        {t('runs.table.details')}
      </Button>
      {/* The menu closes on select, and a large zip takes a while: the row says it is still being written. */}
      {/* Mounted while empty so the change is announced, and out of the flow then, so it adds no gap. */}
      <span role="status" className={zipping ? 'flex items-center gap-1 text-xs text-muted-foreground' : 'sr-only'}>
        {zipping ? (
          <>
            <Loader2 className="size-3 motion-safe:animate-spin" aria-hidden="true" />
            {t('runs.table.saving')}
          </>
        ) : null}
      </span>
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <Button type="button" size="icon-sm" variant="ghost" aria-label={t('runs.table.moreLabel', { label })}>
            <MoreHorizontal aria-hidden="true" />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end" aria-label={t('runs.table.more')}>
          {folderGone ? <p role="note" className="px-2 py-1.5 text-xs text-muted-foreground">{t('runs.table.folderGone')}</p> : null}
          {isTool ? (
            <DropdownMenuItem
              disabled={!canRef || folderGone}
              title={folderGone ? t('runs.table.inputsGone') : undefined}
              onSelect={() => void runs.runAgain(ref)}
            >
              {t('runs.table.runAgain')}
            </DropdownMenuItem>
          ) : null}
          {resumable && tone !== 'waiting' ? <DropdownMenuItem onSelect={() => void runs.resumeRun(entry.path, entry.workflow, entry.run_id)}>{t('runs.table.resume')}</DropdownMenuItem> : null}
          <DropdownMenuItem disabled={folderGone} onSelect={() => void saveRunLog(t, entry.path, entry.workflow, entry.run_id)}>
            {t('runs.log.download')}
          </DropdownMenuItem>
          {standalone ? (
            <>
              <DropdownMenuItem disabled={folderGone || zipping} title={folderGone ? t('runs.table.folderGone') : undefined} onSelect={() => void download()}>
                {t('runs.table.download')}
              </DropdownMenuItem>
              <DropdownMenuItem disabled={folderGone} title={folderGone ? t('runs.table.folderGone') : undefined} onSelect={() => void reveal()}>
                {t('runs.table.reveal')}
              </DropdownMenuItem>
            </>
          ) : null}
          {!standalone && entry.project_id !== null ? (
            <DropdownMenuItem onSelect={() => runs.openProject(entry.project_id as string)}>{t('runs.table.library')}</DropdownMenuItem>
          ) : null}
        </DropdownMenuContent>
      </DropdownMenu>
    </div>
  );
}

/** Search, selects and chips of the Histórico. The search is debounced; the rest apply at once. */
function Filters({ history }: { history: History }) {
  const t = useT();
  const runs = useRuns();
  const names = useRunNames();
  const searchId = useId();
  const projectId = useId();
  const periodId = useId();
  const { filters, setFilters } = history;
  const [text, setText] = useState(filters.query);
  useEffect(() => setText(filters.query), [filters.query]);
  useEffect(() => {
    if (text === filters.query) return;
    const timer = setTimeout(() => setFilters((previous) => ({ ...previous, query: text })), 250);
    return () => clearTimeout(timer);
  }, [text, filters.query, setFilters]);
  const toolChips = (runs.tools !== null && runs.tools.ok ? runs.tools.data.workflows : []).map((tool) => ({ value: tool.name, label: tool.title }));
  const periodLabel: Readonly<Record<PeriodFilter, string>> = {
    any: t('runs.history.periodAny'),
    today: t('runs.history.periodToday'),
    yesterday: t('runs.history.periodYesterday'),
    week: t('runs.history.periodWeek'),
  };
  return (
    <div className="flex flex-wrap items-end gap-3">
      <div className="space-y-1">
        <Label htmlFor={searchId}>{t('runs.history.search')}</Label>
        <Input id={searchId} type="search" maxLength={80} value={text} placeholder={t('runs.history.searchPlaceholder')} onChange={(event) => setText(event.target.value)} className="w-56" />
      </div>
      <div className="space-y-1">
        <Label htmlFor={projectId}>{t('runs.history.project')}</Label>
        <select id={projectId} className={NATIVE_SELECT_CLASS} value={filters.project} onChange={(event) => setFilters((previous) => ({ ...previous, project: event.target.value }))}>
          <option value="all">{t('runs.history.allProjects')}</option>
          <option value="none">{t('runs.noProject')}</option>
          {/* A starting project with no run yet is not among the facets, and the select must still name it. */}
          {filters.project !== 'all' && filters.project !== 'none' && history.facets.projects.every((project) => project.project_id !== filters.project) ? (
            <option value={filters.project}>{names.directory.find((entry) => entry.id === filters.project)?.name ?? filters.project}</option>
          ) : null}
          {history.facets.projects.map((project) => (
            <option key={project.project_id} value={project.project_id}>
              {names.nameOf(project.path, project.project_id)}
            </option>
          ))}
        </select>
      </div>
      <div className="space-y-1">
        <Label htmlFor={periodId}>{t('runs.history.period')}</Label>
        <select id={periodId} className={NATIVE_SELECT_CLASS} value={filters.period} onChange={(event) => setFilters((previous) => ({ ...previous, period: event.target.value as PeriodFilter }))}>
          {PERIODS.map((period) => (
            <option key={period} value={period}>
              {periodLabel[period]}
            </option>
          ))}
        </select>
      </div>
      <div role="group" aria-label={t('runs.history.tool')} className="flex flex-wrap items-center gap-1.5">
        <Chip pressed={filters.tool === 'all'} onClick={() => setFilters((previous) => ({ ...previous, tool: 'all' }))}>
          {t('runs.history.all')}
        </Chip>
        {toolChips.map((chip) => (
          <Chip key={chip.value} pressed={filters.tool === chip.value} onClick={() => setFilters((previous) => ({ ...previous, tool: chip.value }))}>
            {chip.label}
          </Chip>
        ))}
        <Chip pressed={filters.tool === 'site'} onClick={() => setFilters((previous) => ({ ...previous, tool: 'site' }))}>
          {t('runs.site.title')}
        </Chip>
      </div>
      <div role="group" aria-label={t('runs.history.statusGroup')} className="flex flex-wrap items-center gap-1.5">
        {STATUS_CHIPS.map((status) => (
          <Chip key={status} pressed={filters.status === status} onClick={() => setFilters((previous) => ({ ...previous, status }))}>
            {status === 'all' ? t('runs.history.all') : t(('runs.status.' + TONE_STATUS[status]) as 'runs.status.running')}
          </Chip>
        ))}
      </div>
      {history.filtersActive ? (
        <Button type="button" variant="link" size="xs" onClick={history.clear}>
          {t('runs.history.clear')}
        </Button>
      ) : null}
    </div>
  );
}

/** The Histórico: filters, the day-grouped table, the footer count and Carregar mais. */
export function RunsHistory({ history }: { history: History }) {
  const t = useT();
  const runs = useRuns();
  const names = useRunNames();
  const now = new Date();
  const days = groupByDay(history.rows, (row) => row.entry.started_at);
  const empty = history.rows.length === 0;

  if (history.phase === 'error') {
    return (
      <div className="space-y-2">
        <Problem problem={{ ok: false, kind: 'unavailable', message: history.message, exitCode: null, command: '(ipc)', durationMs: 0 }} />
        <Button type="button" variant="outline" size="sm" onClick={history.reload}>
          {t('runs.history.tryAgain')}
        </Button>
      </div>
    );
  }
  return (
    <div className="space-y-4">
      {history.oldCli ? (
        <Alert role="status">
          <AlertTitle>{t('runs.screen.oldCliTitle')}</AlertTitle>
          <AlertDescription>{t('runs.screen.oldCli')}</AlertDescription>
        </Alert>
      ) : (
        <Filters history={history} />
      )}

      {history.phase === 'loading' ? (
        <p role="status" className="flex items-center gap-2 text-sm text-muted-foreground">
          <Loader2 className="size-4 motion-safe:animate-spin" aria-hidden="true" />
          {t('runs.history.loading')}
        </p>
      ) : empty ? (
        history.filtersActive ? (
          <div className="space-y-2 text-sm">
            <p>{t('runs.history.noMatch')}</p>
            <p className="text-muted-foreground">{t('runs.history.searchesAll')}</p>
            <Button type="button" variant="link" size="xs" onClick={history.clear}>
              {t('runs.history.clear')}
            </Button>
          </div>
        ) : (
          <p className="text-sm text-muted-foreground">{t('runs.screen.nothing')}</p>
        )
      ) : (
        // The columns follow the room the table has, not the window's: the sidebar takes part of it.
        <div className="@container space-y-4">
          <Table className="table-fixed" aria-label={t('runs.history.label')}>
            <TableHeader>
              <TableRow>
                <TableHead scope="col" className="w-[27%] @5xl:w-[34%]">
                  {t('runs.table.execution')}
                </TableHead>
                <TableHead scope="col" className="w-[17%] @5xl:w-[13%]">
                  {t('runs.table.aiTool')}
                </TableHead>
                <TableHead scope="col" className="w-[14%] @5xl:w-[13%]">
                  {t('runs.table.status')}
                </TableHead>
                <TableHead scope="col" className="w-[8%]">
                  {t('runs.table.started')}
                </TableHead>
                <TableHead scope="col" className="w-[9%]">
                  {t('runs.table.duration')}
                </TableHead>
                <TableHead scope="col" className="w-[9%] @5xl:w-[8%]">
                  {t('runs.table.files')}
                </TableHead>
                <TableHead scope="col" className="w-[16%] text-right @5xl:w-[15%]">
                  <span className="sr-only">{t('runs.table.actions')}</span>
                </TableHead>
              </TableRow>
            </TableHeader>
            {days.map((group) => {
              const relation = dayRelation(group.at, now);
              return (
                <TableBody key={group.key}>
                  <TableRow className="bg-muted/30 hover:bg-muted/30">
                    <TableHead scope="rowgroup" colSpan={7} className="h-8 text-xs font-semibold text-muted-foreground">
                      {relation === 'today' ? t('runs.history.today') : relation === 'yesterday' ? t('runs.history.yesterday') : shortDate(group.at)}
                    </TableHead>
                  </TableRow>
                  {group.rows.map((row) => {
                    const { entry, tone } = row;
                    const definition = runs.definitions.find((candidate) => candidate.name === entry.workflow);
                    const Icon = entry.kind === 'tool' ? toolIcon(entry.workflow) : Globe;
                    const note = noteOf(t, runs.definitions, row);
                    const project = entry.destination === 'standalone' || entry.project_id === null ? t('runs.noProject') : names.nameOf(entry.path, entry.project_id);
                    return (
                      <TableRow key={entry.run_id}>
                        <TableCell>
                          <div className="flex min-w-0 items-center gap-3">
                            <span className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-muted" title={definition?.title ?? entry.workflow}>
                              <Icon className="size-4" aria-hidden="true" />
                            </span>
                            <div className="min-w-0">
                              <p className="truncate text-sm font-medium" title={entry.label ?? entry.workflow}>
                                {entry.label ?? definition?.title ?? entry.workflow}
                              </p>
                              <p className="flex min-w-0 items-center gap-1.5 text-xs text-muted-foreground">
                                <span className="truncate">{project}</span>
                                {entry.origin === 'cli' ? (
                                  <Badge variant="outline" className="shrink-0">
                                    {t('runs.origin.cli')}
                                  </Badge>
                                ) : null}
                                {note !== null ? <span className="truncate">· {note}</span> : null}
                              </p>
                            </div>
                          </div>
                        </TableCell>
                        <TableCell>
                          {entry.provider === null ? (
                            t('runs.table.empty')
                          ) : (
                            <span className="flex items-center gap-1.5 text-sm" title={providerLabel(entry.provider)}>
                              <ProviderIcon provider={entry.provider} decorative />
                              <span className="hidden truncate @4xl:inline">{providerLabel(entry.provider)}</span>
                              <span className="sr-only @4xl:hidden">{providerLabel(entry.provider)}</span>
                            </span>
                          )}
                        </TableCell>
                        <TableCell>
                          <StatusChip tone={tone} />
                        </TableCell>
                        <TableCell className="text-sm tabular-nums">{clockTime(entry.started_at * 1000)}</TableCell>
                        <TableCell className="font-mono text-sm tabular-nums">{entry.finished_at === null ? t('runs.table.empty') : formatDuration(entry.finished_at - entry.started_at)}</TableCell>
                        <TableCell className="text-sm tabular-nums">{entry.written_count > 0 ? entry.written_count : t('runs.table.empty')}</TableCell>
                        <TableCell>
                          <RowActions row={row} />
                        </TableCell>
                      </TableRow>
                    );
                  })}
                </TableBody>
              );
            })}
          </Table>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <p className="text-sm text-muted-foreground">
              {history.total > history.rows.length ? t('runs.history.shownOf', { shown: history.rows.length, total: history.total }) : t('runs.history.shown', { count: history.rows.length })}
            </p>
            {history.hasMore ? (
              <Button type="button" variant="outline" disabled={history.loadingMore} onClick={history.loadMore}>
                {history.loadingMore ? <Loader2 className="motion-safe:animate-spin" aria-hidden="true" /> : null}
                {t('runs.history.loadMore')}
              </Button>
            ) : null}
          </div>
        </div>
      )}
    </div>
  );
}
