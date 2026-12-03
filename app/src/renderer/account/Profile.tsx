import { useEffect, useMemo } from 'react';
import { Loader2, ShieldAlert } from 'lucide-react';
import { toast } from 'sonner';

import { Alert, AlertDescription } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import type { AuthProfile, AuthState } from '../../shared/api.js';
import { unreachable, useOperation } from '../useOperation.js';
import { useAccount } from './AccountContext.js';
import { DeleteAccount } from './DeleteAccount.js';
import { EmailChange } from './EmailChange.js';
import { IdentityHeader } from './IdentityHeader.js';
import { NotificationPrefs } from './NotificationPrefs.js';
import { PasswordChange } from './PasswordChange.js';
import { IdentityRows, NameRow } from './ProfileRows.js';
import { ProfileNav, type NavItem } from './ProfileNav.js';
import { SettingGroup, EditingProvider } from './SettingRow.js';
import { useAccountTranslator, type Translate } from './strings.js';
import { ErrorLine, describeFailure, useCall } from './support.js';

/**
 * The Account page, shown only to an entitled account (`AccountGate`): an identity header, then
 * groups of rows (name, email, sign-in methods, password) that open into a form one at a time,
 * the notification settings and a separate danger zone with the account deletion. Every action
 * is one named operation; nothing here ever holds a token.
 */
export function Profile({ group }: { group?: string | undefined }) {
  const account = useAccount();
  if (account.state === null) return null;
  return <SignedIn state={account.state} group={group} />;
}

function SignedIn({ state, group }: { state: AuthState; group: string | undefined }) {
  const t = useAccountTranslator();
  const account = useAccount();
  const profile = useOperation<AuthProfile>(() => window.devteam.authProfileGet().catch(unreachable), []);
  const out = useCall(t);

  async function signOut() {
    if (out.inFlight()) return;
    const done = await out.run(() => window.devteam.authLogout());
    if (done !== null) {
      if (done.server_revoked === false) toast.warning(t('profile.signedOutLocalOnly'));
      else toast.success(t('profile.signedOut'));
      await account.refresh();
    }
  }

  const loaded = profile.state.phase !== 'loading' && profile.state.result.ok ? profile.state.result.data : null;
  const profileLoaded = loaded !== null;
  const hasPassword = loaded?.identities.some((identity) => identity.provider === 'email') ?? false;
  const items = useMemo<readonly NavItem[]>(
    () => [
      ...(profileLoaded
        ? [
            { id: 'account-profile', label: t('profile.group.profile') },
            { id: 'account-methods', label: t('profile.identities') },
            ...(hasPassword ? [{ id: 'account-security', label: t('profile.group.security') }] : []),
          ]
        : []),
      { id: 'account-prefs', label: t('profile.group.prefs') },
      { id: 'account-danger', label: t('profile.group.danger') },
    ],
    [profileLoaded, hasPassword, t],
  );

  // A deep link (the bell's "Notification settings") lands on its group.
  useEffect(() => {
    if (group !== undefined) document.getElementById(group)?.scrollIntoView?.({ block: 'start' });
  }, [group, profileLoaded]);

  return (
    <EditingProvider>
      <section aria-labelledby="account-heading" className="mx-auto max-w-4xl space-y-4">
        <IdentityHeader t={t} state={state} profile={loaded} signingOut={out.busy} onSignOut={() => void signOut()} />
        <ErrorLine>{out.error}</ErrorLine>

        {state.secret_backend_insecure ? (
          <Alert variant="destructive">
            <ShieldAlert />
            <AlertDescription>{t('profile.insecureStore')}</AlertDescription>
          </Alert>
        ) : null}

        <div className="grid grid-cols-1 gap-x-8 gap-y-4 min-[700px]:grid-cols-[170px_minmax(0,1fr)]">
          <ProfileNav label={t('profile.nav')} items={items} />
          <div className="max-w-[640px] space-y-[22px]">
            {profile.state.phase === 'loading' ? (
              <p role="status" className="flex items-center gap-2 py-4 text-sm text-muted-foreground">
                <Loader2 className="account-spin size-4" aria-hidden="true" />
                {t('signin.working')}
              </p>
            ) : !profile.state.result.ok ? (
              <div className="space-y-3 rounded-xl border bg-card p-4">
                <ErrorLine>{`${t('profile.loadFailed')} ${describeFailure(profile.state.result, t)}`}</ErrorLine>
                <Button variant="outline" size="sm" onClick={profile.reload}>
                  {t('profile.retry')}
                </Button>
              </div>
            ) : (
              <ProfileGroups
                t={t}
                profile={profile.state.result.data}
                onChanged={() => {
                  profile.reload();
                  void account.recheck();
                  account.reloadAvatar();
                }}
              />
            )}

            <SettingGroup id="account-prefs" title={t('profile.group.prefs')}>
              <NotificationPrefs t={t} />
            </SettingGroup>

            <SettingGroup id="account-danger" title={t('profile.group.danger')} danger>
              <DeleteAccount
                onDeleted={() => {
                  toast.success(t('delete.done'));
                  void account.refresh();
                }}
              />
            </SettingGroup>
          </div>
        </div>
      </section>
    </EditingProvider>
  );
}

function ProfileGroups({ t, profile, onChanged }: { t: Translate; profile: AuthProfile; onChanged: () => void }) {
  const hasPassword = profile.identities.some((identity) => identity.provider === 'email');
  return (
    <>
      <SettingGroup id="account-profile" title={t('profile.group.profile')}>
        <NameRow t={t} initial={profile.display_name ?? ''} onSaved={onChanged} />
        <EmailChange email={profile.email} pending={profile.pending_email} onChanged={onChanged} />
      </SettingGroup>
      <SettingGroup id="account-methods" title={t('profile.identities')}>
        <IdentityRows t={t} identities={profile.identities} onChanged={onChanged} />
      </SettingGroup>
      {hasPassword ? (
        <SettingGroup id="account-security" title={t('profile.group.security')}>
          <PasswordChange />
        </SettingGroup>
      ) : null}
    </>
  );
}
