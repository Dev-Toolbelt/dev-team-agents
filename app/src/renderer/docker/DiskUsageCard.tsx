import { HardDrive, RefreshCw } from 'lucide-react';
import { useEffect, useRef, type ReactNode } from 'react';

import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import type { DockerUsage } from '../../shared/api.js';
import { useT } from '../i18n/LanguageProvider.js';
import { useScopedId } from '../navigation/tabScope.js';
import { Loading, Problem } from '../Problem.js';
import { useOperation } from '../useOperation.js';
import { copyFor, formatBytes } from './format.js';

function Size({ bytes }: { bytes: number | null }) {
  const t = useT();
  return bytes === null ? <span className="text-muted-foreground">{t('git.docker.notMeasured')}</span> : <>{formatBytes(bytes, t)}</>;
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
  const t = useT();
  if (count === null) return <Size bytes={bytes} />;
  return (
    <>
      {t(count === 1 ? 'git.docker.usage.volumeOne' : 'git.docker.usage.volumeMany', { count })},{' '}
      {bytes === null ? <span className="text-muted-foreground">{t('git.docker.usage.sizeNotMeasured')}</span> : formatBytes(bytes, t)}
    </>
  );
}

function Rows({ usage }: { usage: DockerUsage }) {
  const t = useT();
  const own = usage.projects[0];
  return (
    <>
      <dl className="grid grid-cols-[auto_1fr] gap-x-6 gap-y-1 text-sm">
        <Group
          title={t('git.docker.usage.project')}
          rows={[
            [t('git.docker.usage.containers'), <Size key="c" bytes={own?.containers_bytes ?? null} />],
            [t('git.docker.usage.images'), <Size key="i" bytes={own?.images_bytes ?? null} />],
            [t('git.docker.usage.volumes'), <VolumesValue key="v" count={own?.volumes_count ?? null} bytes={own?.volumes_bytes ?? null} />],
            [t('git.docker.usage.reclaimable'), <Size key="r" bytes={own?.reclaimable_bytes ?? null} />],
          ]}
        />
      </dl>
      {usage.mode === 'fast' ? <p className="text-xs text-muted-foreground">{copyFor(t).usageFastNote}</p> : null}
    </>
  );
}

/**
 * Disk usage (S55): read-only, loaded when the card mounts and whenever `reloadKey` changes, never on a
 * timer. The app reads the fast mode and never asks for `--full`, which can take minutes. A failure stays inside the card.
 */
export function DiskUsageCard({ projectId, reloadKey }: { projectId: string; reloadKey: number }) {
  const t = useT();
  const scoped = useScopedId();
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
        <h3 id={scoped('docker-disk-heading')} className="flex items-center gap-2 text-sm font-semibold">
          <HardDrive className="size-4" aria-hidden="true" />
          {t('git.docker.usage.heading')}
        </h3>
        <Button variant="ghost" size="sm" aria-label={t('git.docker.usage.refresh')} aria-busy={refreshing} onClick={reload}>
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
