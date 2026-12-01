import { HardDrive, RefreshCw } from 'lucide-react';
import { useEffect, useRef } from 'react';

import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import type { DockerUsage } from '../../shared/api.js';
import { Loading, Problem } from '../Problem.js';
import { useOperation } from '../useOperation.js';
import { formatBytes } from './format.js';

function Group({ title, rows }: { title: string; rows: readonly (readonly [string, number | null])[] }) {
  return (
    <>
      <dt className="col-span-2 mt-2 font-medium first:mt-0">{title}</dt>
      {rows.map(([label, value]) => (
        <div key={label} className="contents">
          <dt className="text-muted-foreground">{label}</dt>
          <dd className="tabular-nums">{formatBytes(value)}</dd>
        </div>
      ))}
    </>
  );
}

function Rows({ usage }: { usage: DockerUsage }) {
  const own = usage.projects[0];
  return (
    <dl className="grid grid-cols-[auto_1fr] gap-x-6 gap-y-1 text-sm">
      <Group
        title="This project"
        rows={[
          ['Images', own?.images_bytes ?? null],
          ['Volumes', own?.volumes_bytes ?? null],
          ['Reclaimable', own?.reclaimable_bytes ?? null],
        ]}
      />
      <Group
        title="Not attributed to any project"
        rows={[
          ['Images', usage.unattributed.images_bytes],
          ['Volumes', usage.unattributed.volumes_bytes],
          ['Build cache', usage.unattributed.build_cache_bytes],
        ]}
      />
      <p className="col-span-2 text-xs text-muted-foreground">
        devteam only reports these. It never removes anything that is not tied to a project in this checkout.
      </p>
      <Group
        title="Total on this Docker engine"
        rows={[
          ['Images', usage.totals.images_bytes],
          ['Volumes', usage.totals.volumes_bytes],
          ['Build cache', usage.totals.build_cache_bytes],
          ['Reclaimable', usage.totals.reclaimable_bytes],
        ]}
      />
    </dl>
  );
}

/**
 * Disk usage (S55): read-only, loaded when the card mounts and whenever `reloadKey` changes, never on a
 * timer, because `docker system df -v` is slow on a large engine. A failure stays inside the card.
 */
export function DiskUsageCard({ projectId, reloadKey }: { projectId: string; reloadKey: number }) {
  const { state, refreshing, reload } = useOperation(() => window.devteam.dockerUsage(projectId), [projectId]);
  const seen = useRef(reloadKey);
  useEffect(() => {
    if (seen.current === reloadKey) return;
    seen.current = reloadKey;
    reload();
  }, [reloadKey]);

  return (
    <Card className="space-y-3 p-4">
      <div className="flex items-center justify-between gap-3">
        <h3 id="docker-disk-heading" className="flex items-center gap-2 text-sm font-semibold">
          <HardDrive className="size-4" aria-hidden="true" />
          Disk usage
        </h3>
        <Button variant="ghost" size="sm" aria-label="Refresh disk usage" aria-busy={refreshing} onClick={reload}>
          <RefreshCw className={refreshing ? 'animate-spin' : undefined} aria-hidden="true" />
        </Button>
      </div>
      {state.phase === 'loading' ? (
        <Loading what="devteam docker usage" />
      ) : !state.result.ok ? (
        <Problem problem={state.result} />
      ) : (
        <Rows usage={state.result.data} />
      )}
    </Card>
  );
}
