import { Loader2 } from 'lucide-react';

import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import type { OperationResult } from '../../shared/api.js';
import { useT } from '../i18n/LanguageProvider.js';

/** How often and how many times a status that failed with "could not list containers" is read again by itself. */
export const STARTING_RETRY_MS = 5_000;
export const STARTING_RETRIES = 6;

/**
 * The engine is installed but the daemon does not answer yet: `devteam docker status` exits 3 and says it
 * could not list containers. That is what a Docker that is still starting looks like, and it passes.
 */
export function isStartingFailure(result: OperationResult<unknown> | null): boolean {
  if (result === null || result.ok || result.exitCode !== 3) return false;
  const text = `${result.message} ${result.hint ?? ''} ${result.reason ?? ''}`.toLowerCase();
  return text.includes('could not list containers');
}

export function DockerStarting({ attempts, refreshing, onRetry }: { attempts: number; refreshing: boolean; onRetry: () => void }) {
  const t = useT();
  const waiting = attempts < STARTING_RETRIES;
  return (
    <Alert role="status" className="text-foreground">
      <Loader2 className={refreshing ? 'animate-spin motion-reduce:animate-none' : undefined} aria-hidden="true" />
      <AlertTitle>{t('git.docker.starting.title')}</AlertTitle>
      <AlertDescription>
        <p>
          {waiting
            ? t('git.docker.starting.waiting', { seconds: STARTING_RETRY_MS / 1000, attempts, retries: STARTING_RETRIES })
            : t('git.docker.starting.gaveUp')}
        </p>
        <Button variant="outline" size="sm" disabled={refreshing} onClick={onRetry}>
          {t('git.docker.starting.retry')}
        </Button>
      </AlertDescription>
    </Alert>
  );
}
