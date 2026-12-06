import { Brush } from 'lucide-react';

import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import { useT } from '../i18n/LanguageProvider.js';

/** What a panel needs from the cleanup preview to draw its banner; `undefined` means no control at all. */
export interface CleanupOffer {
  readonly kind: 'branches' | 'worktrees';
  readonly title: string;
  /** Information lines under the title: old unmerged work, the remote section's read-only reason. */
  readonly notes: readonly string[];
  readonly onOpen: () => void;
}

export function CleanupBanner({ offer }: { offer: CleanupOffer }) {
  const t = useT();
  return (
    <Alert role="status" className="flex items-start justify-between gap-3">
      <Brush />
      <div className="min-w-0 flex-1">
        <AlertTitle>{offer.title}</AlertTitle>
        {offer.notes.length > 0 ? (
          <AlertDescription>
            {offer.notes.map((note) => (
              <p key={note}>{note}</p>
            ))}
          </AlertDescription>
        ) : null}
      </div>
      <Button variant="outline" size="sm" onClick={offer.onOpen}>
        {t('git.cleanup.open')}
      </Button>
    </Alert>
  );
}
