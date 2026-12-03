import { useState, type FormEvent } from 'react';

import { Button } from '@/components/ui/button';
import { newPasswordProblem, signInPasswordProblem } from '../../shared/accountRules.js';
import { SettingRow, useFlash, useRow, useRowBusy } from './SettingRow.js';
import { useAccountTranslator } from './strings.js';
import { ErrorLine, Field, useCall } from './support.js';

/** Current password, then the new one; both are cleared as soon as the call returns. */
export function PasswordChange() {
  const t = useAccountTranslator();
  const [flash, setFlash] = useFlash();
  // Not every other device was signed out: the person must act on it, so it stays.
  const [partial, setPartial] = useState<string | null>(null);
  return (
    <SettingRow
      id="password"
      label={t('profile.password')}
      value={<span aria-hidden="true">••••••••</span>}
      actionLabel={t('profile.changePassword')}
      note={
        partial !== null || flash !== null ? (
          <p role="status" className="text-muted-foreground">
            {partial ?? flash}
          </p>
        ) : null
      }
    >
      <PasswordForm
        onChanged={(revoked) => {
          setPartial(revoked ? null : t('profile.passwordChangedPartial'));
          setFlash(revoked ? t('profile.passwordChanged') : null);
        }}
      />
    </SettingRow>
  );
}

function PasswordForm({ onChanged }: { onChanged: (otherSessionsRevoked: boolean) => void }) {
  const t = useAccountTranslator();
  const row = useRow();
  const [current, setCurrent] = useState('');
  const [next, setNext] = useState('');
  const [attempted, setAttempted] = useState(false);
  const call = useCall(t);
  useRowBusy(call.busy);

  const track = (setter: (value: string) => void, other: string) => (value: string) => {
    setter(value);
    row.setDirty(value !== '' || other !== '');
  };

  async function submit(event: FormEvent) {
    event.preventDefault();
    setAttempted(true);
    if (signInPasswordProblem(current) !== null || newPasswordProblem(next) !== null) return;
    if (call.inFlight()) return;
    const done = await call.run(() => window.devteam.authPasswordChange(current, next));
    setCurrent('');
    setNext('');
    // Emptied on purpose; it must not read as a validation error.
    setAttempted(false);
    if (done !== null) {
      row.close();
      onChanged(done.other_sessions_revoked);
    }
  }

  return (
    <form className="space-y-3" onSubmit={(event) => void submit(event)} noValidate>
      <Field
        id="password-current"
        label={t('profile.currentPassword')}
        secret
        autoComplete="current-password"
        autoFocus
        value={current}
        onChange={track(setCurrent, next)}
        problem={attempted ? signInPasswordProblem(current) : null}
        disabled={call.busy}
        t={t}
      />
      <Field
        id="password-new"
        label={t('profile.newPassword')}
        secret
        autoComplete="new-password"
        help={t('signin.passwordHelp')}
        value={next}
        onChange={track(setNext, current)}
        problem={attempted ? newPasswordProblem(next) : null}
        disabled={call.busy}
        t={t}
      />
      <ErrorLine>{call.error}</ErrorLine>
      <div className="flex gap-2">
        <Button type="submit" className="h-10" disabled={call.busy}>
          {t('profile.changePassword')}
        </Button>
        <Button type="button" variant="ghost" className="h-10" disabled={call.busy} onClick={row.close}>
          {t('signin.cancel')}
        </Button>
      </div>
    </form>
  );
}
