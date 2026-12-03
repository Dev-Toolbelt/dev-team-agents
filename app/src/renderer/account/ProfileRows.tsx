import { useState, type FormEvent } from 'react';
import { Loader2 } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { displayNameProblem, type AuthProvider } from '../../shared/accountRules.js';
import type { AuthIdentity } from '../../shared/api.js';
import { AuthProviderMark, authProviderLabel } from '../providers/ProviderIcon.js';
import { SettingRow, useFlash, useRow, useRowBusy } from './SettingRow.js';
import type { Translate } from './strings.js';
import { ErrorLine, Field, useCall } from './support.js';

const LINKABLE: readonly AuthProvider[] = ['google', 'github'];
/** Brand names stay as they are; the email method is a word, so it is translated. */
const identityLabel = (t: Translate, provider: string): string =>
  provider === 'email' ? t('profile.providerEmail') : authProviderLabel(provider);

export function NameRow({ t, initial, onSaved }: { t: Translate; initial: string; onSaved: () => void }) {
  const [saved, setSaved] = useFlash();
  return (
    <SettingRow
      id="name"
      label={t('profile.name')}
      value={initial === '' ? <span className="text-muted-foreground">{t('profile.nameEmpty')}</span> : initial}
      actionLabel={t('profile.edit')}
      actionName={t('profile.editName')}
      note={
        saved !== null ? (
          <p role="status" className="text-muted-foreground">
            {saved}
          </p>
        ) : null
      }
    >
      <NameForm
        t={t}
        initial={initial}
        onSaved={() => {
          setSaved(t('profile.nameSaved'));
          onSaved();
        }}
      />
    </SettingRow>
  );
}

function NameForm({ t, initial, onSaved }: { t: Translate; initial: string; onSaved: () => void }) {
  const row = useRow();
  const [name, setName] = useState(initial);
  const [attempted, setAttempted] = useState(false);
  const call = useCall(t);
  useRowBusy(call.busy);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setAttempted(true);
    if (displayNameProblem(name) !== null) return;
    const done = await call.run(() => window.devteam.authProfileUpdate(name));
    if (done !== null) {
      row.close();
      onSaved();
    }
  }

  return (
    <form className="space-y-3" onSubmit={(event) => void submit(event)} noValidate>
      <Field
        id="profile-name"
        label={t('profile.name')}
        hideLabel
        autoComplete="name"
        autoFocus
        value={name}
        onChange={(value) => {
          setName(value);
          row.setDirty(value !== initial);
        }}
        problem={attempted ? displayNameProblem(name) : null}
        disabled={call.busy}
        t={t}
      />
      <ErrorLine>{call.error}</ErrorLine>
      <div className="flex gap-2">
        <Button type="submit" className="h-10" disabled={call.busy}>
          {t('profile.saveName')}
        </Button>
        <Button type="button" variant="ghost" className="h-10" disabled={call.busy} onClick={row.close}>
          {t('signin.cancel')}
        </Button>
      </div>
    </form>
  );
}

/** One row per sign-in method: the ones the account has, then the ones it could link. */
export function IdentityRows({
  t,
  identities,
  onChanged,
}: {
  t: Translate;
  identities: readonly AuthIdentity[];
  onChanged: () => void;
}) {
  const call = useCall(t);
  const [working, setWorking] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [confirming, setConfirming] = useState<AuthProvider | null>(null);
  const linked = new Set(identities.map((identity) => identity.provider));
  const onlyOne = identities.length <= 1;

  async function link(provider: AuthProvider) {
    if (call.inFlight()) return;
    setWorking(`link-${provider}`);
    setNotice(null);
    const done = await call.run(() => window.devteam.authIdentityLink(provider), { provider, action: 'link' });
    setWorking(null);
    if (done !== null) {
      setNotice(t('profile.linked', { provider: identityLabel(t, provider) }));
      onChanged();
    }
  }

  async function unlink(provider: AuthProvider) {
    // Unlinking is a step a person should mean: the first click asks, the second does it.
    if (confirming !== provider) {
      setConfirming(provider);
      return;
    }
    if (call.inFlight()) return;
    setConfirming(null);
    setWorking(`unlink-${provider}`);
    setNotice(null);
    const done = await call.run(() => window.devteam.authIdentityUnlink(provider));
    setWorking(null);
    if (done !== null) {
      setNotice(t('profile.unlinked', { provider: identityLabel(t, provider) }));
      onChanged();
    }
  }

  const mark = (provider: string) =>
    provider === 'google' || provider === 'github' ? <AuthProviderMark provider={provider} /> : null;

  return (
    <>
      {identities.map((identity, index) => {
        const provider = identity.provider;
        return (
          <SettingRow
            key={identity.id ?? `${provider}-${index}`}
            id={`identity-${provider}-${index}`}
            label={identityLabel(t, provider)}
            value={
              <span className="inline-flex items-center gap-2">
                {mark(provider)}
                <span className="truncate">{identity.email ?? ''}</span>
              </span>
            }
            actions={
              LINKABLE.includes(provider as AuthProvider) ? (
                <Button
                  variant="outline"
                  size="sm"
                  className="max-[700px]:h-10"
                  disabled={call.busy || onlyOne}
                  title={onlyOne ? t('error.last_identity') : undefined}
                  onClick={() => void unlink(provider as AuthProvider)}
                >
                  {working === `unlink-${provider}` ? <Loader2 className="account-spin" aria-hidden="true" /> : null}
                  {confirming === provider
                    ? t('profile.unlinkConfirm', {
                        provider: identityLabel(t, provider),
                      })
                    : t('profile.unlink', {
                        provider: identityLabel(t, provider),
                      })}
                </Button>
              ) : undefined
            }
          />
        );
      })}
      {LINKABLE.filter((provider) => !linked.has(provider)).map((provider) => (
        <SettingRow
          key={provider}
          id={`identity-${provider}`}
          label={identityLabel(t, provider)}
          value={<span className="text-muted-foreground">{t('profile.notLinked')}</span>}
          actions={
            <Button
              variant="outline"
              size="sm"
              className="max-[700px]:h-10"
              disabled={call.busy}
              onClick={() => void link(provider)}
            >
              {working === `link-${provider}` ? <Loader2 className="account-spin" aria-hidden="true" /> : null}
              {t('profile.link', { provider: identityLabel(t, provider) })}
            </Button>
          }
        />
      ))}
      {working?.startsWith('link-') || call.error !== null || notice !== null ? (
        <div className="space-y-2 border-t px-4 py-3 text-sm">
          {working?.startsWith('link-') ? (
            <p role="status" className="flex flex-wrap items-center gap-2 text-muted-foreground">
              {t('signin.browserWaiting')}
              <Button
                variant="link"
                size="sm"
                className="h-auto p-0 text-tab-active"
                onClick={() => void window.devteam.authCancelOAuth()}
              >
                {t('signin.cancel')}
              </Button>
            </p>
          ) : null}
          <ErrorLine>{call.error}</ErrorLine>
          {notice !== null ? (
            <p role="status" className="text-muted-foreground">
              {notice}
            </p>
          ) : null}
        </div>
      ) : null}
    </>
  );
}
