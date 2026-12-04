import { LogOut } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { initialsOf } from '../../shared/accountRules.js';
import type { AuthProfile, AuthState } from '../../shared/api.js';
import { authProviderLabel } from '../providers/ProviderIcon.js';
import { useAccount } from './AccountContext.js';
import { type Translate } from './strings.js';
import { Avatar } from './support.js';
import { formatDate, regionalLocale } from '../i18n/format.js';

const DAY_SECONDS = 86_400;

/** Whole days left in a trial: 0 for the last 24 hours and for a trial that already ended. */
export function trialDaysLeft(endsAt: number, nowMs: number = Date.now()): number {
  return Math.max(0, Math.floor((endsAt * 1000 - nowMs) / (DAY_SECONDS * 1000)));
}

function Chip({ children, dot }: { children: string; dot?: 'success' | 'warning' }) {
  return (
    <span className="inline-flex items-center gap-1.5 rounded-full border bg-card px-2.5 py-0.5 text-xs text-foreground">
      {dot !== undefined ? (
        <span aria-hidden="true" className={`size-1.5 rounded-full ${dot === 'success' ? 'bg-success' : 'bg-warning'}`} />
      ) : null}
      {children}
    </span>
  );
}

function signupChip(t: Translate, method: string): string {
  return method === 'email' ? t('profile.chip.signupEmail') : t('profile.chip.signup', { method: authProviderLabel(method) });
}

function trialChip(t: Translate, endsAt: number): string {
  if (endsAt * 1000 <= Date.now()) return t('profile.chip.trialEnded');
  const days = trialDaysLeft(endsAt);
  if (days === 0) return t('profile.chip.trialToday');
  return days === 1 ? t('profile.chip.trialDay') : t('profile.chip.trialDays', { days: String(days) });
}

/**
 * Who this is and the state of the account, from the CLI's own document: the name, the
 * address, the licence, whether it was checked online and, once the profile loads, how the
 * account was created. The header does not wait for the profile. The avatar is the provider's
 * picture when there is one, else the initials.
 */
export function IdentityHeader({
  t,
  state,
  profile,
  signingOut,
  onSignOut,
}: {
  t: Translate;
  state: AuthState;
  profile: AuthProfile | null;
  signingOut: boolean;
  onSignOut: () => void;
}) {
  const { avatar } = useAccount();
  const name = state.account?.display_name ?? null;
  const email = state.account?.email ?? null;
  const { status, trial_ends_at: ends } = state.entitlement;
  const licensed = status === 'active' || status === 'trial';
  const date = ends === null ? null : formatDate(ends * 1000, regionalLocale());
  return (
    <header className="flex flex-wrap items-center gap-4 rounded-xl border bg-gradient-to-b from-primary/10 to-background px-5 py-5">
      <Avatar initials={initialsOf(name, email)} src={avatar.src} className="size-16 text-xl ring-1 ring-border" />
      <div className="min-w-0 flex-1 space-y-1.5">
        <div>
          <h2 id="account-heading" tabIndex={-1} className="truncate text-[21px] leading-tight font-semibold outline-hidden">
            {name ?? email ?? t('profile.title')}
          </h2>
          {name !== null && email !== null ? <p className="truncate text-sm text-muted-foreground">{email}</p> : null}
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          {licensed ? (
            <Chip dot={status === 'active' ? 'success' : 'warning'}>
              {status === 'active' ? t('profile.license.active') : t('profile.license.trial')}
            </Chip>
          ) : null}
          {status === 'trial' && ends !== null ? <Chip>{trialChip(t, ends)}</Chip> : null}
          {status === 'trial' && date !== null ? <Chip>{t('profile.license.trialEnds', { date })}</Chip> : null}
          {state.online_ok === true ? <Chip>{t('profile.chip.verified')}</Chip> : null}
          {profile?.signup_method != null ? <Chip>{signupChip(t, profile.signup_method)}</Chip> : null}
        </div>
      </div>
      <Button variant="outline" className="h-10" disabled={signingOut} onClick={onSignOut}>
        <LogOut aria-hidden="true" />
        {t('profile.signOut')}
      </Button>
    </header>
  );
}
