import { Check, Copy } from 'lucide-react';

import { Button } from '@/components/ui/button';
import type { Translate } from '../../shared/i18n/index.js';
import { useT } from '../i18n/LanguageProvider.js';

export type CopyState = 'idle' | 'copied' | 'failed';

/** What a copy outcome says, for the one live region of the list that holds the buttons. */
export function copyMessage(state: CopyState, t: Translate): string {
  return state === 'copied' ? t('git.copy.done') : state === 'failed' ? t('git.copy.failed') : '';
}

/**
 * The short hash and a button that copies exactly those characters. The hash stays selectable text, so when
 * the clipboard is refused the person can still copy it by hand. The outcome goes to `onResult`; the list that
 * holds the rows owns the one timer that clears it and the one live region that announces it.
 */
export function CopyHash({ short, state, onResult }: { short: string; state: CopyState; onResult: (state: CopyState) => void }) {
  const t = useT();
  async function copy() {
    try {
      await navigator.clipboard.writeText(short);
      onResult('copied');
    } catch {
      onResult('failed');
    }
  }

  return (
    <span className="inline-flex items-center gap-1">
      <code className="rounded bg-muted px-1 py-0.5 font-mono text-xs select-text">{short}</code>
      <Button type="button" variant="ghost" size="icon-xs" aria-label={t('git.copy.label', { short })} onClick={() => void copy()}>
        {state === 'copied' ? <Check className="text-success" aria-hidden="true" /> : <Copy aria-hidden="true" />}
      </Button>
    </span>
  );
}
