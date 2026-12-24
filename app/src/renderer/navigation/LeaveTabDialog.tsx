import { Button } from '@/components/ui/button';
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { useT } from '../i18n/LanguageProvider.js';

/** Asked before a tab is closed or changes project while it holds unsaved edits or a running action. */
export interface LeaveRequest {
  readonly kind: 'close' | 'switch';
  /** The project being left. */
  readonly name: string;
  readonly unsaved: number;
  readonly running: number;
}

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
  const closing = shown.kind === 'close';
  const title = closing
    ? unsaved
      ? t('nav.guard.closeUnsavedTitle')
      : t('nav.guard.closeRunningTitle')
    : unsaved
      ? t('nav.guard.switchUnsavedTitle')
      : t('nav.guard.switchRunningTitle');
  const confirm = closing
    ? unsaved
      ? t('nav.guard.discardClose')
      : t('nav.guard.close')
    : unsaved
      ? t('nav.guard.discardSwitch')
      : t('nav.guard.switch');

  return (
    <Dialog open={request !== null} onOpenChange={(open) => (open ? undefined : onCancel())}>
      <DialogContent onCloseAutoFocus={onCloseAutoFocus}>
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
          <DialogDescription>
            {unsaved ? t('nav.guard.unsaved', { count: shown.unsaved, name: shown.name }) : null}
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
