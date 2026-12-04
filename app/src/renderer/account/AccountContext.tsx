import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';

import type { AuthAvatarImage, AuthState, EntitlementStatus, OperationResult } from '../../shared/api.js';
import { unreachable } from '../useOperation.js';

/** What the shell needs to decide between the app, the account screens and a banner. */
export type AccountView =
  | { readonly kind: 'loading' }
  /** Entitled: nothing to say. */
  | { readonly kind: 'entitled'; readonly state: AuthState }
  /** Not entitled; `status` says why. `state` is the CLI's own document. */
  | {
      readonly kind: 'blocked';
      readonly status: EntitlementStatus;
      readonly state: AuthState;
    }
  /** The check itself failed (no account server, lock…): the account is unknown, not refused. */
  | { readonly kind: 'unknown' };

export interface AccountValue {
  readonly view: AccountView;
  /** Account whose profile and sign-out the header offers; `null` when signed out or unknown. */
  readonly state: AuthState | null;
  /** Ask the CLI again. Resolves once the answer is in. */
  readonly refresh: () => Promise<void>;
  /** Like `refresh`, as a background check: a failed answer keeps an entitled view (after a profile edit). */
  readonly recheck: () => Promise<void>;
  /** A sign-in just produced this document: take it as the current answer. */
  readonly apply: (state: AuthState) => void;
  /** The picture to show (a `data:` URL made by the main process); `src: null` means initials. */
  readonly avatar: AuthAvatarImage;
  /** Ask for the picture again: the profile changed, or a sign-in method was linked or unlinked. */
  readonly reloadAvatar: () => void;
}

const NO_AVATAR: AuthAvatarImage = { src: null, source: 'initials' };

const AccountContext = createContext<AccountValue | null>(null);

/** Re-ask on focus at most this often: focus events come in bursts. */
export const FOCUS_RECHECK_MS = 60_000;
/** And while the window stays open, so a trial that ends or a ban is seen without a restart. */
export const PERIODIC_RECHECK_MS = 15 * 60_000;

export function viewOf(result: OperationResult<AuthState>): AccountView {
  if (!result.ok) return { kind: 'unknown' };
  const state = result.data;
  return state.entitled
    ? { kind: 'entitled', state }
    : {
        kind: 'blocked',
        status: state.signed_in ? state.entitlement.status : 'signed_out',
        state,
      };
}

/**
 * Holds the one answer to "is this account entitled?" (`auth check`), loaded when `enabled`
 * (once a CLI exists to ask), refreshed on demand, when the window regains focus (throttled)
 * and every `PERIODIC_RECHECK_MS`, so the gate follows a trial that ends or a ban while the
 * app is open. Each ask is cheap: the CLI answers from its cache and goes online only when
 * due. Nothing here keeps a credential: the document has none.
 */
export function AccountProvider({ enabled, children }: { enabled: boolean; children: ReactNode }) {
  const [view, setView] = useState<AccountView>({ kind: 'loading' });
  const [avatar, setAvatar] = useState<AuthAvatarImage>(NO_AVATAR);
  const [avatarNonce, setAvatarNonce] = useState(0);
  const generation = useRef(0);
  const lastAsked = useRef(0);

  const take = useCallback((result: OperationResult<AuthState>, background = false) => {
    // A background re-check (focus, timer) that could not run says nothing about the account:
    // an entitled view stays, so the app is not torn down and its drafts are not lost. The first
    // check still fails closed (there is no entitled view yet), a re-check that answers "not
    // entitled" still locks, and a check someone asked for (after a sign-out, say) is believed.
    setView((previous) => (background && !result.ok && previous.kind === 'entitled' ? previous : viewOf(result)));
  }, []);

  const ask = useCallback(async (background: boolean) => {
    const mine = ++generation.current;
    lastAsked.current = Date.now();
    let result: OperationResult<AuthState>;
    try {
      result = await window.devteam.authCheck();
    } catch (error) {
      result = unreachable(error);
    }
    // A slower, older answer must not overwrite a newer one (a sign-in landed meanwhile).
    if (mine === generation.current) take(result, background);
  }, [take]);

  const refresh = useCallback(() => ask(false), [ask]);
  const recheck = useCallback(() => ask(true), [ask]);

  const apply = useCallback(
    (state: AuthState) => {
      generation.current += 1;
      take({
        ok: true,
        outcome: state.entitled ? 'success' : 'findings',
        data: state,
        command: 'devteam auth',
        durationMs: 0,
      });
    },
    [take],
  );

  useEffect(() => {
    if (!enabled) {
      // A reload: the next answer decides, a stale entitled one is not reused.
      generation.current += 1;
      setView({ kind: 'loading' });
      return undefined;
    }
    void ask(true);
    const onFocus = () => {
      if (document.visibilityState !== 'hidden' && Date.now() - lastAsked.current >= FOCUS_RECHECK_MS) void ask(true);
    };
    window.addEventListener('focus', onFocus);
    document.addEventListener('visibilitychange', onFocus);
    const timer = window.setInterval(() => void ask(true), PERIODIC_RECHECK_MS);
    return () => {
      window.removeEventListener('focus', onFocus);
      document.removeEventListener('visibilitychange', onFocus);
      window.clearInterval(timer);
    };
  }, [enabled, ask]);

  // The picture is asked for only once the account is entitled — never while the gate is still
  // deciding — and again when `reloadAvatar` says the profile changed. It never blocks anything:
  // until it arrives (or when it fails) the screens show initials.
  const entitled = view.kind === 'entitled';
  useEffect(() => {
    if (!entitled) {
      setAvatar(NO_AVATAR);
      return undefined;
    }
    let live = true;
    window.devteam
      .authAvatar()
      .then((next) => {
        if (live) setAvatar(next);
      })
      .catch(() => {
        if (live) setAvatar(NO_AVATAR);
      });
    return () => {
      live = false;
    };
  }, [entitled, avatarNonce]);
  const reloadAvatar = useCallback(() => setAvatarNonce((nonce) => nonce + 1), []);

  const value = useMemo<AccountValue>(
    () => ({
      view,
      state: view.kind === 'entitled' || view.kind === 'blocked' ? (view.state.signed_in ? view.state : null) : null,
      refresh,
      recheck,
      apply,
      avatar,
      reloadAvatar,
    }),
    [view, refresh, recheck, apply, avatar, reloadAvatar],
  );
  return <AccountContext.Provider value={value}>{children}</AccountContext.Provider>;
}

export function useAccount(): AccountValue {
  const value = useContext(AccountContext);
  if (value === null) throw new Error('useAccount needs an <AccountProvider>');
  return value;
}
