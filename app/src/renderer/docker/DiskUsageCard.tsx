import { HardDrive, RefreshCw } from 'lucide-react';
import { useEffect, useRef, type ReactNode } from 'react';

import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import type { DockerUsage } from '../../shared/api.js';
import { Loading, Problem } from '../Problem.js';
import { useOperation } from '../useOperation.js';
import { COPY, formatBytes, NOT_MEASURED } from './format.js';

function Size({ bytes }: { bytes: number | null }) {
  return bytes === null ? <span className="text-muted-foreground">{NOT_MEASURED}</span> : <>{formatBytes(bytes)}</>;
}

type Row = readonly [label: string, value: ReactNode];

function Group({ title, rows }: { title: string; rows: readonly Row[] }) {
  return (
    <>
      <dt className="col-span-2 mt-2 font-medium first:mt-0">{title}</dt>
      {rows.map(([label, value]) => (
        <div key={label} className="contents">
          <dt className="text-muted-foreground">{label}</dt>
          <dd className="tabular-nums">{value}</dd>
        </div>
      ))}
    </>
  );
}

/** `3 volumes`, then the size or `size not measured` (S73). */
function VolumesValue({ count, bytes }: { count: number | null; bytes: number | null }) {
  if (count === null) return <Size bytes={bytes} />;
  return (
    <>
      {count} {count === 1 ? 'volume' : 'volumes'},{' '}
      {bytes === null ? <span className="text-muted-foreground">size not measured</span> : formatBytes(bytes)}
    </>
  );
}

function Rows({ usage }: { usage: DockerUsage }) {
  const own = usage.projects[0];
  return (
    <>
      <dl className="grid grid-cols-[auto_1fr] gap-x-6 gap-y-1 text-sm">
        <Group
          title="This project"
          rows={[
            ['Containers', <Size key="c" bytes={own?.containers_bytes ?? null} />],
            ['Images built by Compose', <Size key="i" bytes={own?.images_bytes ?? null} />],
            ['Volumes', <VolumesValue key="v" count={own?.volumes_count ?? null} bytes={own?.volumes_bytes ?? null} />],
            ['Reclaimable', <Size key="r" bytes={own?.reclaimable_bytes ?? null} />],
          ]}
        />
        <Group
          title="Not attributed to any project"
          rows={[
            ['Containers', <Size key="c" bytes={usage.unattributed.containers_bytes} />],
            ['Images', <Size key="i" bytes={usage.unattributed.images_bytes} />],
            ['Volumes', <Size key="v" bytes={usage.unattributed.volumes_bytes} />],
            ['Build cache', <Size key="b" bytes={usage.unattributed.build_cache_bytes} />],
          ]}
        />
        <p className="col-span-2 text-xs text-muted-foreground">
          devteam only reports these. It never removes anything that is not tied to a project in this checkout.
        </p>
        <Group
          title="Total on this Docker engine"
          rows={[
            ['Containers', <Size key="c" bytes={usage.totals.containers_bytes} />],
            ['Images', <Size key="i" bytes={usage.totals.images_bytes} />],
            ['Volumes', <Size key="v" bytes={usage.totals.volumes_bytes} />],
            ['Build cache', <Size key="b" bytes={usage.totals.build_cache_bytes} />],
            ['Reclaimable', <Size key="r" bytes={usage.totals.reclaimable_bytes} />],
          ]}
        />
      </dl>
      {usage.mode === 'fast' ? <p className="text-xs text-muted-foreground">{COPY.usageFastNote}</p> : null}
    </>
  );
}

/**
 * Disk usage (S55): read-only, loaded when the card mounts and whenever `reloadKey` changes, never on a
 * timer. The app reads the fast mode and never asks for `--full`, which can take minutes. A failure stays inside the card.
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
