import { useEffect, useRef, useState } from 'react';
import { AlertTriangle, Check, Copy } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { addToPathText } from '../../shared/toolsSummary.js';
import { useT } from '../i18n/LanguageProvider.js';

const COPIED_MS = 2000;

/**
 * The bin directory a person still has to add to PATH: the sentence names the folder only, and the
 * button copies the full path. A refused clipboard shows the path, so it can be copied by hand.
 */
export function PathNotice({ dir, count }: { dir: string; count: number }) {
  const t = useT();
  const [copy, setCopy] = useState<'idle' | 'copied' | 'failed'>('idle');
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(
    () => () => {
      if (timer.current !== null) clearTimeout(timer.current);
    },
    [],
  );

  async function copyPath() {
    if (timer.current !== null) clearTimeout(timer.current);
    // Emptied first: a live region whose text does not change announces nothing the second time.
    setCopy('idle');
    try {
      await navigator.clipboard.writeText(dir);
      setCopy('copied');
      timer.current = setTimeout(() => setCopy('idle'), COPIED_MS);
    } catch {
      setCopy('failed');
    }
  }

  return (
    <div className="space-y-2 rounded-md border border-amber-500/60 px-3 py-2 text-sm text-amber-800 dark:text-amber-300">
      <div className="flex flex-wrap items-center gap-2">
        <AlertTriangle className="size-4 shrink-0" aria-hidden="true" />
        <span role="status" className="min-w-0 flex-1 break-words">{addToPathText(t, dir, count)}</span>
        <Button type="button" variant="outline" size="sm" onClick={() => void copyPath()}>
          {copy === 'copied' ? <Check aria-hidden="true" /> : <Copy aria-hidden="true" />}
          {t('projects.path.copy')}
        </Button>
      </div>
      <div role="status" aria-live="polite" className={copy === 'idle' ? 'sr-only' : 'text-xs'}>
        {copy === 'copied' ? t('projects.path.copied') : null}
        {copy === 'failed' ? (
          <>
            <p>{t('projects.path.copyFailed')}</p>
            <code className="select-all break-all font-mono">{dir}</code>
          </>
        ) : null}
      </div>
    </div>
  );
}
