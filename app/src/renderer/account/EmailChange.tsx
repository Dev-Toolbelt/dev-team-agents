import { useState, type FormEvent } from 'react';

import { Button } from '@/components/ui/button';
import { codeProblem, emailProblem, normalizeEmail } from '../../shared/accountRules.js';
import { SettingRow, useFlash, useRow, useRowBusy } from './SettingRow.js';
import { useAccountTranslator } from './strings.js';
import { ErrorLine, Field, useCall } from './support.js';

/**
 * Changing the address takes two steps: the new address, then the code sent to it (and, when
 * the server also mailed the old address, that code too — optional here). Neither value is
 * kept after the call that carries it.
 */
export function EmailChange({
  email,
  pending,
  onChanged,
}: {
  email: string | null;
  pending: string | null;
  onChanged: () => void;
}) {
  const t = useAccountTranslator();
  const [flash, setFlash] = useFlash();
  const [waiting, setWaiting] = useState<string | null>(null);

  const note = (
    <>
      {pending !== null ? <p className="text-muted-foreground">{t('profile.pendingEmail', { email: pending })}</p> : null}
      {waiting !== null ? (
        <p role="status" className="text-muted-foreground">
          {waiting}
        </p>
      ) : null}
      {flash !== null ? (
        <p role="status" className="text-muted-foreground">
          {flash}
        </p>
      ) : null}
    </>
  );

  return (
    <SettingRow id="email" label={t('profile.email')} value={email ?? '—'} actionLabel={t('profile.changeEmail')} note={note}>
      <EmailForm
        onWaiting={() => {
          setFlash(null);
          setWaiting(t('profile.emailWaiting'));
        }}
        onChanged={() => {
          setWaiting(null);
          setFlash(t('profile.emailChanged'));
          onChanged();
        }}
      />
    </SettingRow>
  );
}

function EmailForm({ onWaiting, onChanged }: { onWaiting: () => void; onChanged: () => void }) {
  const t = useAccountTranslator();
  const row = useRow();
  const [target, setTarget] = useState<string | null>(null);
  const [newEmail, setNewEmail] = useState('');
  const [codeNew, setCodeNew] = useState('');
  const [codeCurrent, setCodeCurrent] = useState('');
  const [attempted, setAttempted] = useState(false);
  const call = useCall(t);
  useRowBusy(call.busy);

  const changeNew = (value: string) => {
    setNewEmail(value);
    row.setDirty(value !== '');
  };

  async function start(event: FormEvent) {
    event.preventDefault();
    setAttempted(true);
    if (emailProblem(newEmail) !== null) return;
    const sent = await call.run(() => window.devteam.authEmailChangeStart(normalizeEmail(newEmail)));
    if (sent !== null) {
      setTarget(normalizeEmail(newEmail));
      setAttempted(false);
    }
  }

  async function confirm(event: FormEvent) {
    event.preventDefault();
    setAttempted(true);
    const second = codeCurrent.trim() === '' ? null : codeCurrent;
    if (target === null || codeProblem(codeNew) !== null || (second !== null && codeProblem(second) !== null)) return;
    const done = await call.run(() => window.devteam.authEmailChangeConfirm(target, codeNew, second));
    if (done === null) return;
    if (done.confirmed) {
      row.close();
      onChanged();
    } else {
      setCodeNew('');
      setAttempted(false);
      onWaiting();
    }
  }

  const cancel = (
    <Button type="button" variant="ghost" className="h-10" disabled={call.busy} onClick={row.close}>
      {t('signin.cancel')}
    </Button>
  );

  return target === null ? (
    <form className="space-y-3" onSubmit={(event) => void start(event)} noValidate>
      <Field
        id="email-change-new"
        label={t('profile.newEmail')}
        type="email"
        inputMode="email"
        autoComplete="email"
        autoFocus
        value={newEmail}
        onChange={changeNew}
        problem={attempted ? emailProblem(newEmail) : null}
        disabled={call.busy}
        t={t}
      />
      <ErrorLine>{call.error}</ErrorLine>
      <div className="flex gap-2">
        <Button type="submit" className="h-10" disabled={call.busy}>
          {t('signin.sendCode')}
        </Button>
        {cancel}
      </div>
    </form>
  ) : (
    <form className="space-y-3" onSubmit={(event) => void confirm(event)} noValidate>
      <p className="text-sm text-muted-foreground">{t('profile.emailSent', { email: target })}</p>
      <Field
        id="email-change-code-new"
        label={t('profile.codeNew')}
        help={t('signin.codeHelp')}
        inputMode="numeric"
        autoComplete="one-time-code"
        autoFocus
        value={codeNew}
        onChange={setCodeNew}
        problem={attempted ? codeProblem(codeNew) : null}
        disabled={call.busy}
        t={t}
      />
      <Field
        id="email-change-code-current"
        label={t('profile.codeCurrent')}
        inputMode="numeric"
        autoComplete="one-time-code"
        value={codeCurrent}
        onChange={setCodeCurrent}
        problem={attempted && codeCurrent.trim() !== '' ? codeProblem(codeCurrent) : null}
        disabled={call.busy}
        t={t}
      />
      <ErrorLine>{call.error}</ErrorLine>
      <div className="flex gap-2">
        <Button type="submit" className="h-10" disabled={call.busy}>
          {t('profile.confirmEmail')}
        </Button>
        {cancel}
      </div>
    </form>
  );
}
