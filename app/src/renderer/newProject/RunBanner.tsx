import { Loader2 } from 'lucide-react';

import { Button } from '@/components/ui/button';
import type { WorkflowDefinition, WorkflowSnapshot } from '../../shared/api.js';
import { useCopy } from './copy.js';
import { currentStep, isLive } from './runModel.js';

/** One compact line per run of this session that has not ended, with a way back to its screen. */
export function RunBanner({
  runs,
  definitions,
  onView,
}: {
  runs: Readonly<Record<string, WorkflowSnapshot>>;
  definitions: readonly WorkflowDefinition[];
  onView: (path: string) => void;
}) {
  const COPY = useCopy();
  const live = Object.values(runs).filter(isLive);
  if (live.length === 0) return null;
  return (
    <ul aria-label={COPY.banner.region} className="space-y-2">
      {live.map((run) => {
        const title = definitions.find((definition) => definition.name === run.workflow)?.title ?? run.workflow ?? COPY.banner.fallbackTitle;
        const step = currentStep(run)?.step.title ?? COPY.banner.fallbackStep;
        return (
          <li key={run.projectPath} className="flex items-center gap-3 rounded-md border bg-card px-3 py-2 text-sm">
            <Loader2 className="size-4 shrink-0 motion-safe:animate-spin text-muted-foreground" aria-hidden="true" />
            {/* The path stays out of the live region: a step change is announced, a folder path is not. */}
            <span className="min-w-0 flex-1 truncate">
              <span role="status">{COPY.banner.running(title, step)}</span>
              <span className="ml-2 text-xs text-muted-foreground">{run.projectPath}</span>
            </span>
            <Button variant="outline" size="xs" aria-label={COPY.banner.viewLabel(title)} onClick={() => onView(run.projectPath)}>
              {COPY.banner.view}
            </Button>
          </li>
        );
      })}
    </ul>
  );
}
