import type { ReactNode } from 'react';

import { useAccount } from './AccountContext.js';
import { Blocked, blockedReason, type BlockedReason } from './Blocked.js';
import { SignIn } from './SignIn.js';
import { useAccountTranslator } from './strings.js';

/**
 * Accounts are mandatory (ADR-0029, as amended): the app shows nothing of itself until the
 * account is signed in and entitled, **whatever `gate_mode` the CLI is in**. The CLI's own
 * gate may still only warn; this one is the app's.
 *
 *  - signed out: the sign-in screen, alone and full window;
 *  - not entitled (trial ended, banned, no valid licence) or the check failed: the blocked
 *    screen, which can check again or sign out;
 *  - entitled, including from the CLI's cached licence while offline: the app.
 *
 * While the first answer is pending nothing is shown either, so a signed-out person never
 * sees a flash of a screen they may not use.
 */
export function AccountGate({ enabled = true, children }: { enabled?: boolean; children: ReactNode }) {
  const t = useAccountTranslator();
  const { view, apply } = useAccount();

  // With no CLI there is no account to ask about; the children (the "no CLI" screen) stay
  // reachable. The gate keeps its place in the tree either way, so nothing remounts when a CLI is found.
  if (!enabled) return <>{children}</>;

  if (view.kind === 'loading') {
    return (
      <p role="status" className="flex h-full items-center justify-center text-sm text-muted-foreground">
        {t('account.loading')}
      </p>
    );
  }
  if (view.kind === 'entitled') return <>{children}</>;

  const reason: BlockedReason = view.kind === 'unknown' ? 'error' : blockedReason(view.status);
  return reason === 'signed_out' ? <SignIn onSignedIn={apply} /> : <Blocked reason={reason} />;
}
