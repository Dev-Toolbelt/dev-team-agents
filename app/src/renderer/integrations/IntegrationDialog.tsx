import { useState } from 'react';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Dialog, DialogBody, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { cn } from '@/lib/utils';
import type { Standing } from '../cards/CardShell.js';
import { useT } from '../i18n/LanguageProvider.js';

/**
 * The editor of one integration, opened from its tile. Closing it (Escape, the X, the backdrop) while
 * edits are unsaved asks first, as leaving a screen with pending edits does; while an operation runs it
 * stays open, because the answer would have nowhere to land.
 */
export function IntegrationDialog({
  open,
  onClose,
  title,
  icon,
  description,
  standing,
  dirtyCount,
  running,
  onDiscard,
  children,
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  icon: React.ReactNode;
  description: string;
  standing: Standing;
  dirtyCount: number;
  running: boolean;
  /** Throws the pending edits away; called when the person confirms closing. */
  onDiscard: () => void;
  children: React.ReactNode;
}) {
  const t = useT();
  const [asking, setAsking] = useState(false);

  function request(next: boolean) {
    if (next) return;
    if (running) return;
    if (dirtyCount > 0) {
      setAsking(true);
      return;
    }
    onClose();
  }

  return (
    <>
      <Dialog open={open} onOpenChange={request}>
        <DialogContent className="gap-0 p-0 sm:max-w-2xl">
          <DialogHeader className="px-5 py-4 pr-12">
            <div className="flex min-w-0 items-start gap-3">
              <span className="flex size-10 shrink-0 items-center justify-center rounded-lg border bg-muted/40">{icon}</span>
              <div className="min-w-0 space-y-1">
                <div className="flex flex-wrap items-center gap-2">
                  <DialogTitle>{title}</DialogTitle>
                  <Badge variant={standing.variant} className={cn('font-normal', standing.className)}>
                    {standing.label}
                  </Badge>
                </div>
                <DialogDescription>{description}</DialogDescription>
              </div>
            </div>
          </DialogHeader>
          <DialogBody className="mx-0 px-0" aria-label={t('integrations.dialog.settingsLabel', { title })}>{children}</DialogBody>
        </DialogContent>
      </Dialog>

      <Dialog open={asking} onOpenChange={setAsking}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{t('integrations.dialog.discardTitle')}</DialogTitle>
            <DialogDescription>
              {t(dirtyCount === 1 ? 'integrations.dialog.discardBodyOne' : 'integrations.dialog.discardBodyMany', { count: dirtyCount, title })}
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="outline" onClick={() => setAsking(false)}>
              {t('integrations.common.keepEditing')}
            </Button>
            <Button
              variant="destructive"
              onClick={() => {
                setAsking(false);
                onDiscard();
                onClose();
              }}
            >
              {t('integrations.dialog.discardChanges')}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}
