import { Button } from '@/components/ui/button';
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import type { MessageKey } from '../../shared/i18n/index.js';
import { useT } from '../i18n/LanguageProvider.js';

/**
 * Asked before a tab is closed, reloaded or changes project, or the other tabs are closed, while
 * unsaved edits or a running action would be lost from view.
 */
export interface LeaveRequest {
  readonly kind: 'close' | 'switch' | 'reload' | 'closeOthers';
  /** The project or section being left; empty for the other tabs. */
  readonly name: string;
  readonly unsaved: number;
  readonly running: number;
}

interface Wording {
  readonly unsavedTitle: MessageKey;
  readonly runningTitle: MessageKey;
  readonly unsavedConfirm: MessageKey;
  readonly runningConfirm: MessageKey;
}

const WORDING: Readonly<Record<LeaveRequest['kind'], Wording>> = {
  close: {
    unsavedTitle: 'nav.guard.closeUnsavedTitle',
    runningTitle: 'nav.guard.closeRunningTitle',
    unsavedConfirm: 'nav.guard.discardClose',
    runningConfirm: 'nav.guard.close',
  },
  switch: {
    unsavedTitle: 'nav.guard.switchUnsavedTitle',
    runningTitle: 'nav.guard.switchRunningTitle',
    unsavedConfirm: 'nav.guard.discardSwitch',
    runningConfirm: 'nav.guard.switch',
  },
  reload: {
    unsavedTitle: 'nav.guard.reloadUnsavedTitle',
    runningTitle: 'nav.guard.reloadRunningTitle',
    unsavedConfirm: 'nav.guard.discardReload',
    runningConfirm: 'nav.guard.reload',
  },
  closeOthers: {
    unsavedTitle: 'nav.guard.othersUnsavedTitle',
    runningTitle: 'nav.guard.othersRunningTitle',
    unsavedConfirm: 'nav.guard.discardOthers',
    runningConfirm: 'nav.guard.closeOthers',
  },
};

export function LeaveTabDialog({
  request,
  onCancel,
  onConfirm,
  onCloseAutoFocus,
}: {
  request: LeaveRequest | null;
  onCancel: () => void;
  onConfirm: () => void;
  onCloseAutoFocus: (event: Event) => void;
}) {
  const t = useT();
  // Kept while the dialog closes, so its text does not blank on the way out.
  const shown = request ?? { kind: 'close' as const, name: '', unsaved: 0, running: 0 };
  const unsaved = shown.unsaved > 0;
  const wording = WORDING[shown.kind];
  const title = t(unsaved ? wording.unsavedTitle : wording.runningTitle);
  const confirm = t(unsaved ? wording.unsavedConfirm : wording.runningConfirm);

  return (
    <Dialog open={request !== null} onOpenChange={(open) => (open ? undefined : onCancel())}>
      <DialogContent onCloseAutoFocus={onCloseAutoFocus}>
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
          <DialogDescription>
            {unsaved
              ? shown.kind === 'closeOthers'
                ? t('nav.guard.othersUnsaved', { count: shown.unsaved })
                : t('nav.guard.unsaved', { count: shown.unsaved, name: shown.name })
              : null}
            {unsaved && shown.running > 0 ? ' ' : null}
            {shown.running > 0 ? t('nav.guard.running', { count: shown.running }) : null}
          </DialogDescription>
        </DialogHeader>
        <DialogFooter>
          <Button variant="outline" onClick={onCancel}>
            {unsaved ? t('nav.guard.keepEditing') : t('nav.guard.stay')}
          </Button>
          <Button variant="destructive" onClick={onConfirm}>
            {confirm}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
