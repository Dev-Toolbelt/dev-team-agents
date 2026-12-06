import { ArrowLeft } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { Hint } from '@/components/ui/tooltip';
import { useT } from './i18n/LanguageProvider.js';

/**
 * The way back from a detail screen to the list it was opened from. One component, so every
 * drill-down reads the same: an arrow and the destination's name above the heading.
 *
 * The visible text is the destination alone; the accessible name says it is a way back, which
 * the arrow says to a sighted user and nothing says to a screen reader. `compact` drops the
 * visible text to an icon-only button for a row that shares its line with a heading: the
 * accessible name stays "Back to X" and the destination moves to a tooltip.
 */
export function BackNav({ to, onBack, compact = false }: { to: string; onBack: () => void; compact?: boolean }) {
  const t = useT();
  if (compact) {
    return (
      <nav aria-label={t('shell.back.nav')}>
        <Hint content={t('shell.back.to', { name: to })}>
          <Button variant="ghost" size="icon" className="size-8 text-muted-foreground" aria-label={t('shell.back.to', { name: to })} onClick={onBack}>
            <ArrowLeft aria-hidden="true" />
          </Button>
        </Hint>
      </nav>
    );
  }
  return (
    <nav aria-label={t('shell.back.nav')}>
      <Button variant="ghost" size="sm" className="-ml-2 text-muted-foreground" aria-label={t('shell.back.to', { name: to })} onClick={onBack}>
        <ArrowLeft aria-hidden="true" />
        {to}
      </Button>
    </nav>
  );
}
