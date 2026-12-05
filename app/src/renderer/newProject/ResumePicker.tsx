import { useId, useState } from 'react';
import { ChevronRight, Loader2 } from 'lucide-react';

import type { WorkflowDefinition, WorkflowRunRow } from '../../shared/api.js';
import { BackNav } from '../BackNav.js';
import { Empty, LoadingScreen, Problem } from '../Problem.js';
import { useFocusOnMount } from '../onboarding/CopyButton.js';
import { toastRefusal } from '../toasts.js';
import { useOperation } from '../useOperation.js';
import { useCopy } from './copy.js';

const NO_TOOLS: ReadonlySet<string> = new Set();

/**
 * "Resume a workflow…": the registered projects whose last run can continue (`workflow status
 * --all`, `resumable` decided by the CLI), each by its name in this app. The folder dialog is not
 * offered: a run lives in a project the store already knows.
 */
export function ResumePicker({
  definitions,
  toolNames = NO_TOOLS,
  nameOf,
  onBack,
  onOpen,
}: {
  definitions: readonly WorkflowDefinition[];
  /** Names of the standalone tools: a tool run is run again, never resumed, so its rows are left out. */
  toolNames?: ReadonlySet<string>;
  /** The project's name in this app, else its folder's name. */
  nameOf: (path: string, projectId: string) => string;
  onBack: () => void;
  /** Resolves once the run's screen is open, or the attempt failed and said so. */
  onOpen: (path: string) => Promise<void>;
}) {
  const COPY = useCopy();
  const { state } = useOperation((): ReturnType<typeof window.devteam.workflowRuns> => window.devteam.workflowRuns());
  const [opening, setOpening] = useState<string | null>(null);
  const headingRef = useFocusOnMount<HTMLHeadingElement>();
  const idPrefix = useId();

  async function open(row: WorkflowRunRow) {
    // Not `disabled` while one opens: a disabled button drops keyboard focus to the page.
    if (opening !== null) return;
    setOpening(row.path);
    try {
      await onOpen(row.path);
    } catch (error) {
      toastRefusal(COPY.resume.openFailed, String(error), 'workflow-resume-open');
    } finally {
      setOpening(null);
    }
  }

  const rows = state.phase === 'done' && state.result.ok ? state.result.data.runs.filter((row) => row.resumable && !(row.workflow !== null && toolNames.has(row.workflow))) : [];
  return (
    <section aria-labelledby="resume-heading" className="mx-auto max-w-3xl space-y-5">
      <BackNav to={COPY.intake.back} onBack={onBack} />
      <header className="space-y-1">
        <h2 id="resume-heading" ref={headingRef} tabIndex={-1} className="text-lg font-semibold outline-hidden">
          {COPY.resume.title}
        </h2>
        <p className="text-sm text-muted-foreground">{COPY.resume.intro}</p>
      </header>
      {state.phase !== 'done' ? (
        <LoadingScreen what={COPY.resume.loading} />
      ) : !state.result.ok ? (
        <Problem problem={state.result} />
      ) : rows.length === 0 ? (
        <Empty>{COPY.resume.empty}</Empty>
      ) : (
        <ul className="space-y-2">
          {rows.map((row) => {
            const definition = definitions.find((candidate) => candidate.name === row.workflow);
            const total = definition?.steps.length ?? row.steps_total;
            const upgrade = definition !== undefined && definition.steps.length > row.steps_total;
            const name = nameOf(row.path, row.project_id);
            const busy = opening === row.path;
            const nameId = `${idPrefix}-${row.project_id}-name`;
            const detailsId = `${idPrefix}-${row.project_id}-details`;
            return (
              <li key={row.project_id}>
                <button
                  type="button"
                  aria-disabled={opening !== null}
                  aria-busy={busy}
                  aria-labelledby={nameId}
                  aria-describedby={detailsId}
                  onClick={() => void open(row)}
                  className="flex w-full items-center gap-3 rounded-md border p-3 text-left outline-none transition-colors hover:bg-accent/50 focus-visible:ring-[3px] focus-visible:ring-ring/50 aria-disabled:opacity-60"
                >
                  <span className="min-w-0 flex-1 space-y-1">
                    <span id={nameId} className="block truncate text-sm font-medium">
                      {name}
                    </span>
                    <span id={detailsId} className="block space-y-1">
                      <span className="block truncate font-mono text-xs text-muted-foreground" title={row.path}>
                        {row.path}
                      </span>
                      <span className="block text-xs text-muted-foreground">
                        {definition?.title ?? row.workflow ?? '?'} · {COPY.resume.progress(Math.min(row.steps_done, total), total)}
                      </span>
                      {upgrade ? <span className="block text-xs text-amber-700 dark:text-amber-400">{COPY.resume.upgrade}</span> : null}
                    </span>
                  </span>
                  {busy ? <Loader2 className="size-4 animate-spin" aria-hidden="true" /> : <ChevronRight className="size-4" aria-hidden="true" />}
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
