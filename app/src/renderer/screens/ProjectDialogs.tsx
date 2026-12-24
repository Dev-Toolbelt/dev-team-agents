/**
 * The two per-project actions that live on the project screen: pin and unbind. They used to
 * be row buttons; a row is for scanning, and unbind in particular should not sit one stray
 * click from a list of a hundred projects.
 */
import { useState } from 'react';

import { Button } from '@/components/ui/button';
import { Checkbox } from '@/components/ui/checkbox';
import {
  Dialog,
  DialogBody,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { useT } from '../i18n/LanguageProvider.js';
import { useScopedId } from '../navigation/tabScope.js';
import { Problem } from '../Problem.js';
import { useAction } from '../useOperation.js';
import { Notice } from '../WriteButton.js';
import type { ProjectRecord, UnbindReport } from '../../shared/api.js';

/** Set or release a pin. `setPin(id, null)` releases it — not `setPin(id, '')`. */
export function PinDialog({
  open,
  onOpenChange,
  projectId,
  name,
  currentPin,
  onChanged,
  onCloseAutoFocus,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  projectId: string;
  name: string;
  currentPin: string | null;
  onChanged: () => void;
  /** Where focus goes when the dialog closes, for an opener that is gone by then. */
  onCloseAutoFocus?: ((event: Event) => void) | undefined;
}) {
  const t = useT();
  const scoped = useScopedId();
  const [version, setVersion] = useState('');
  const pin = useAction((v: string | null) => window.devteam.setPin(projectId, v));

  function close() {
    pin.reset();
    setVersion('');
    onOpenChange(false);
  }

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (next) onOpenChange(true);
        else if (pin.state.phase !== 'pending') close();
      }}
    >
      <DialogContent {...(onCloseAutoFocus !== undefined ? { onCloseAutoFocus } : {})}>
        <DialogHeader>
          <DialogTitle>{t('projects.pin.title', { name })}</DialogTitle>
          <DialogDescription>
            {currentPin !== null
              ? t('projects.pin.pinned', { version: currentPin })
              : t('projects.pin.notPinned')}
          </DialogDescription>
        </DialogHeader>

        <DialogBody className="space-y-4">
          <div className="grid gap-2">
            <Label htmlFor={scoped('pin-version')}>{t('projects.pin.version')}</Label>
            <Input
              id={scoped('pin-version')}
              value={version}
              onChange={(event) => setVersion(event.target.value)}
              placeholder={t('projects.pin.placeholder')}
            />
          </div>

          {pin.state.phase === 'done' && !pin.state.result.ok ? <Problem problem={pin.state.result} /> : null}
          {pin.state.phase === 'done' && pin.state.result.ok ? (
            <p className="text-sm text-muted-foreground">
              {pin.state.result.data.pin !== null ? t('projects.pin.pinnedTo', { version: pin.state.result.data.pin }) : t('projects.pin.released')}
            </p>
          ) : null}
          {pin.state.phase === 'done' ? <Notice result={pin.state.result} /> : null}
        </DialogBody>

        <DialogFooter>
          {currentPin !== null ? (
            <Button
              variant="outline"
              disabled={pin.state.phase === 'pending'}
              onClick={() => {
                void pin.run(null).then((result) => {
                  if (result.ok) onChanged();
                });
              }}
            >
              {t('projects.pin.release')}
            </Button>
          ) : null}
          <Button
            disabled={pin.state.phase === 'pending' || version.trim() === ''}
            onClick={() => {
              void pin.run(version.trim()).then((result) => {
                if (result.ok) onChanged();
              });
            }}
          >
            {pin.state.phase === 'pending' ? t('projects.pin.setting') : t('projects.pin.set')}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

/**
 * Unbind's explicit confirm step. States what will happen, and keeps the destructive button
 * disabled until the user ticks the acknowledgement — opening the dialog and pressing the
 * button once is not enough.
 */
export function UnbindDialog({
  open,
  onOpenChange,
  project,
  name,
  onUnbound,
  onCloseAutoFocus,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  project: ProjectRecord;
  name: string;
  onUnbound: () => void;
  onCloseAutoFocus?: ((event: Event) => void) | undefined;
}) {
  const t = useT();
  const scoped = useScopedId();
  const unbind = useAction(() => window.devteam.unbindProject(project.project_id));
  const [understood, setUnderstood] = useState(false);
  const pending = unbind.state.phase === 'pending';
  const unbound = unbind.state.phase === 'done' && unbind.state.result.ok;

  // The list reloads when the dialog closes, not when the write lands: a successful unbind
  // takes the user off this project's screen, and with it this dialog and the quarantine
  // report the user has to read. Every way out — Done, Cancel, Esc, a click outside — comes through here, so a
  // dismissal after success cannot leave the list stale.
  function close() {
    if (pending) return;
    unbind.reset();
    setUnderstood(false);
    onOpenChange(false);
    if (unbound) onUnbound();
  }

  return (
    <Dialog open={open} onOpenChange={(next) => (next ? onOpenChange(true) : close())}>
      <DialogContent {...(onCloseAutoFocus !== undefined ? { onCloseAutoFocus } : {})}>
        <DialogHeader>
          <DialogTitle>{t('projects.unbind.title', { name })}</DialogTitle>
          <DialogDescription>
            {t('projects.unbind.removesLink')} <span className="font-mono">{project.path}</span>.
          </DialogDescription>
        </DialogHeader>

        <DialogBody className="space-y-4">
          {unbound ? null : (
            <div className="space-y-3 text-sm">
              <ul className="list-inside list-disc space-y-1 text-muted-foreground">
                <li>{t('projects.unbind.quarantined')}</li>
                <li>
                  <span className="font-mono">project.json</span>
                  {t('projects.unbind.keptAfter')}
                </li>
                <li>{t('projects.unbind.bindAgain')}</li>
              </ul>
              <div className="flex items-start gap-2">
                <Checkbox
                  id={scoped('unbind-confirm')}
                  checked={understood}
                  disabled={pending}
                  onCheckedChange={(checked) => setUnderstood(checked === true)}
                />
                <Label htmlFor={scoped('unbind-confirm')} className="font-normal leading-snug">
                  {t('projects.unbind.confirm', { name })}
                </Label>
              </div>
            </div>
          )}

          {unbind.state.phase === 'done' && !unbind.state.result.ok ? <Problem problem={unbind.state.result} /> : null}
          {unbind.state.phase === 'done' && unbind.state.result.ok ? (
            <UnbindResultSummary report={unbind.state.result.data} />
          ) : null}
          {unbind.state.phase === 'done' ? <Notice result={unbind.state.result} /> : null}
        </DialogBody>

        <DialogFooter>
          <Button variant="outline" disabled={pending} onClick={close}>
            {t('projects.common.cancel')}
          </Button>
          {unbound ? (
            <Button onClick={close}>{t('projects.common.done')}</Button>
          ) : (
            <Button
              variant="destructive"
              disabled={pending || !understood}
              onClick={() => void unbind.run()}
            >
              {unbind.state.phase === 'pending' ? t('projects.unbind.unbinding') : t('projects.unbind.button')}
            </Button>
          )}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

/**
 * `quarantined` is the one the user must read — it names where their files went.
 * `unlinked` is ~159 entries on a claude-only bind, so its length is shown, not the list.
 */

function UnbindResultSummary({ report }: { report: UnbindReport }) {
  const t = useT();
  return (
    <div className="space-y-1 text-sm">
      <p>
        {report.unlinked.length === 1
          ? t('projects.unbind.linksOne', { count: 1 })
          : t('projects.unbind.linksMany', { count: report.unlinked.length })}
      </p>
      {report.quarantined.length > 0 ? (
        <div>
          <p className="font-medium">{t('projects.unbind.quarantinedTo')}</p>
          <ul className="list-inside list-disc font-mono text-xs text-muted-foreground">
            {report.quarantined.map((entry, index) => (
              <li key={index}>{entry.to ?? t('projects.unbind.noDestination')}</li>
            ))}
          </ul>
        </div>
      ) : null}
      {report.problems.length > 0 ? (
        <p className="text-destructive">
          {report.problems.length === 1
            ? t('projects.unbind.problemsOne', { count: 1 })
            : t('projects.unbind.problemsMany', { count: report.problems.length })}
        </p>
      ) : null}
    </div>
  );
}

