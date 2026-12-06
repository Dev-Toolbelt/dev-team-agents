import { useEffect, useRef, useState } from 'react';
import { Check, Copy } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { Hint } from '@/components/ui/tooltip';
import { hostPlatformFrom } from '../../shared/directoryPaths.js';
import { useT } from '../i18n/LanguageProvider.js';

type CopyState = 'idle' | 'copied' | 'failed';

const HOST_PLATFORM = hostPlatformFrom(typeof navigator === 'undefined' ? undefined : navigator.platform);
const OPEN_HINT_KEY = HOST_PLATFORM === 'darwin' ? 'projects.path.openFinder' : HOST_PLATFORM === 'win32' ? 'projects.path.openExplorer' : 'projects.path.openFolder';
const COPIED_MS = 2000;
const FAILED_MS = 5000;

/**
 * A project's folder path: the text opens the folder in the file manager (main resolves the id, the
 * renderer never names a path to open), and a button beside it copies the path.
 */
export function ProjectPath({ projectId, path }: { projectId: string; path: string }) {
  const t = useT();
  const [copy, setCopy] = useState<CopyState>('idle');
  const [openError, setOpenError] = useState<string | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(
    () => () => {
      if (timer.current !== null) clearTimeout(timer.current);
    },
    [],
  );

  function report(next: CopyState) {
    setCopy(next);
    if (timer.current !== null) clearTimeout(timer.current);
    timer.current = setTimeout(() => setCopy('idle'), next === 'failed' ? FAILED_MS : COPIED_MS);
  }

  async function open() {
    setOpenError(null);
    try {
      const answer = await window.devteam.openProjectFolder(projectId);
      if (!answer.ok) setOpenError(answer.message);
    } catch {
      setOpenError(t('projects.path.openFailed'));
    }
  }

  async function copyPath() {
    try {
      await navigator.clipboard.writeText(path);
      report('copied');
    } catch {
      report('failed');
    }
  }

  const status = copy === 'copied' ? t('projects.path.copied') : copy === 'failed' ? t('projects.path.copyFailed') : '';

  return (
    <div className="min-w-0">
      <div className="flex min-w-0 items-center gap-1">
        <Hint content={t(OPEN_HINT_KEY) + ': ' + path}>
          <button
            type="button"
            aria-label={t('projects.path.openAria', { path })}
            onClick={() => void open()}
            className="min-w-0 truncate rounded-sm text-left font-mono text-xs text-muted-foreground underline-offset-4 hover:text-foreground hover:underline focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:outline-hidden"
          >
            {path}
          </button>
        </Hint>
        <Hint content={t('projects.path.copy')}>
          <Button type="button" variant="ghost" size="icon-xs" aria-label={t('projects.path.copy')} onClick={() => void copyPath()}>
            {copy === 'copied' ? <Check className="text-success" aria-hidden="true" /> : <Copy aria-hidden="true" />}
          </Button>
        </Hint>
      </div>
      <span role="status" aria-live="polite" className="sr-only">
        {status}
      </span>
      {copy === 'failed' ? (
        <p className="text-xs text-destructive" aria-hidden="true">
          {status}
        </p>
      ) : null}
      {openError !== null ? (
        <p role="alert" className="text-xs text-destructive">
          {openError}
        </p>
      ) : null}
    </div>
  );
}
