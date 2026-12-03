import { useState, type FormEvent } from 'react';

import { Button } from '@/components/ui/button';
import { DELETE_CONFIRM_WORD, codeProblem } from '../../shared/accountRules.js';
import { useAccountTranslator, type Translate } from './strings.js';
import { SettingRow, useRow, useRowBusy } from './SettingRow.js';
import { ErrorLine, Field, useCall } from './support.js';

/**
 * Deleting is three deliberate steps: reveal the form, type the confirmation word, and enter
 * the fresh code the CLI emails (the server insists on a recent sign-in). Nothing is sent to
 * the CLI before the word matches, and the code is only ever sent with the delete itself.
 */
export function DeleteAccount({ onDeleted }: { onDeleted: () => void }) {
  const t = useAccountTranslator();
  return (
    <SettingRow
      id="delete"
      label={t('delete.title')}
      value={<span className="text-muted-foreground">{t('delete.lead')}</span>}
      actionLabel={t('delete.start')}
      keepValueOpen
    >
      <DeleteForm t={t} onDeleted={onDeleted} />
    </SettingRow>
  );
}

/** Where the person is in the three steps; only shows the state the form already has. */
function Steps({ t, current }: { t: Translate; current: 0 | 1 | 2 }) {
  const labels = [t('delete.step.confirm'), t('delete.step.code'), t('delete.step.delete')] as const;
  return (
    <ol aria-label={t('delete.steps')} className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted-foreground">
      {labels.map((label, index) => (
        <li
          key={label}
          aria-current={index === current ? 'step' : undefined}
          className={index === current ? 'font-semibold text-foreground' : undefined}
        >
          {index + 1}. {label}
        </li>
      ))}
    </ol>
  );
}

function DeleteForm({ t, onDeleted }: { t: Translate; onDeleted: () => void }) {
  const row = useRow();
  const [word, setWord] = useState('');
  const [sent, setSent] = useState(false);
  const [code, setCode] = useState('');
  const [attempted, setAttempted] = useState(false);
  const call = useCall(t);
  useRowBusy(call.busy);

  const confirmed = word.trim().toLowerCase() === DELETE_CONFIRM_WORD;

  async function sendCode() {
    if (!confirmed) return;
    const done = await call.run(() => window.devteam.authDeleteStart());
    if (done !== null) setSent(true);
  }

  async function deleteNow(event: FormEvent) {
    event.preventDefault();
    // Enter on the first step (the typed word) means "send the code", not a silent no-op.
    if (!sent) {
      await sendCode();
      return;
    }
    setAttempted(true);
    if (!confirmed || codeProblem(code) !== null || call.inFlight()) return;
    const done = await call.run(() => window.devteam.authDeleteConfirm(code));
    // The code is spent either way; an emptied field must not read as a validation error.
    setCode('');
    setAttempted(false);
    if (done !== null) {
      row.close();
      onDeleted();
    }
  }

  return (
    <form className="space-y-3" onSubmit={(event) => void deleteNow(event)} noValidate>
      <Steps t={t} current={sent ? (codeProblem(code) === null ? 2 : 1) : confirmed ? 1 : 0} />
      <Field
        id="delete-word"
        label={t('delete.confirmWord', { word: DELETE_CONFIRM_WORD })}
        autoFocus
        value={word}
        onChange={(value) => {
          setWord(value);
          row.setDirty(value !== '');
        }}
        problem={null}
        disabled={call.busy || sent}
        t={t}
      />
      {sent ? (
        <>
          <p role="status" className="text-sm text-muted-foreground">
            {t('delete.codeSent')}
          </p>
          <Field
            id="delete-code"
            label={t('delete.code')}
            help={t('signin.codeHelp')}
            inputMode="numeric"
            autoComplete="one-time-code"
            autoFocus
            value={code}
            onChange={setCode}
            problem={attempted ? codeProblem(code) : null}
            disabled={call.busy}
            t={t}
          />
        </>
      ) : null}
      <ErrorLine>{call.error}</ErrorLine>
      <div className="flex flex-wrap gap-2">
        {sent ? (
          <Button type="submit" variant="destructive" className="h-10" disabled={call.busy || !confirmed}>
            {t('delete.confirm')}
          </Button>
        ) : (
          <Button
            type="button"
            variant="destructive"
            className="h-10"
            disabled={call.busy || !confirmed}
            onClick={() => void sendCode()}
          >
            {t('delete.sendCode')}
          </Button>
        )}
        <Button type="button" variant="ghost" className="h-10" disabled={call.busy} onClick={row.close}>
          {t('delete.cancel')}
        </Button>
      </div>
    </form>
  );
}
