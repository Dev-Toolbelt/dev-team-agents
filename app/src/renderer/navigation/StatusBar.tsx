/**
 * The status bar at the foot of every screen: this app's version and the harness's, or why the
 * harness version is not known yet, and the runs indicator.
 */
import { CircleAlert } from 'lucide-react';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Hint } from '@/components/ui/tooltip';
import { cn } from '@/lib/utils';
import type { BuildInfo, CliResolution } from '../../shared/api.js';
import { isPrerelease } from '../../shared/appVersion.js';
import { useT } from '../i18n/LanguageProvider.js';
import { RunSegment } from '../runs/RunSurface.js';

export interface StatusBarProps {
  readonly build: BuildInfo | null;
  readonly resolution: CliResolution | null;
  readonly busy: boolean;
  readonly onRetry: () => void;
  /** The first run shows no harness version (ADR-0030 section 3). */
  readonly hideHarness?: boolean;
  readonly className?: string;
}

export function StatusBar({ build, resolution, busy, onRetry, hideHarness = false, className }: StatusBarProps) {
  return (
    // A top-level <footer>, outside any sectioning element, so it is the page's `contentinfo`.
    <footer className={cn('flex shrink-0 items-center gap-4 border-t bg-card/60 px-6 py-1.5', className)}>
      {build !== null ? <AppVersion version={build.appVersion} /> : null}
      <CliLine resolution={resolution} busy={busy} onRetry={onRetry} hideHarness={hideHarness} />
      <RunSegment />
    </footer>
  );
}

/** Named, so the bar never shows a bare number; a pre-release carries a "beta" badge. */
function AppVersion({ version }: { version: string }) {
  const t = useT();
  return (
    <span className="flex items-center gap-1.5 text-xs text-muted-foreground">
      {t('shell.status.app', { version })}
      {isPrerelease(version) ? (
        <Hint content={t('shell.status.betaHint')}>
          <Badge className="bg-warning text-warning-foreground">{t('shell.status.beta')}</Badge>
        </Hint>
      ) : null}
    </span>
  );
}

function CliLine({ resolution, busy, onRetry, hideHarness }: Pick<StatusBarProps, 'resolution' | 'busy' | 'onRetry' | 'hideHarness'>) {
  const t = useT();
  if (busy || resolution === null) {
    return <span className="text-xs text-muted-foreground">{t('shell.status.looking')}</span>;
  }
  if (!resolution.found) {
    return (
      <span className="flex items-center gap-2 text-xs text-destructive">
        <CircleAlert className="size-3.5" aria-hidden="true" />
        {t('shell.status.noCli')}
        <Button variant="link" size="sm" className="h-auto p-0 text-xs" onClick={onRetry}>
          {t('shell.common.lookAgain')}
        </Button>
      </span>
    );
  }
  if (hideHarness) return null;
  return (
    <span className="text-xs text-muted-foreground">
      {t('shell.status.harness', { version: resolution.cli.storeVersion ?? t('shell.status.notInstalled') })}
    </span>
  );
}
