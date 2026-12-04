/**
 * The IPC channels for the account (ADR-0029): one per named operation in `shared/api.ts`.
 *
 * Every channel runs a `devteam auth` command through `cli/accountOperations.ts`; the
 * renderer supplies values (an address, a code, a password) and never a command. Every
 * argument is re-checked here and again by the operation — a type is a compile-time claim
 * and this is a process boundary. **Nothing the renderer sends is logged or kept**: a code
 * or password lives in the one call that carries it. The only state this module holds is
 * the *address* of a password sign-up waiting for its emailed code (`SignUpFlow`) and which
 * one-at-a-time operations are running (`exclusive`); no password, code or token.
 */

import {
  authCheck,
  authDeleteConfirm,
  authDeleteStart,
  authEmailChangeConfirm,
  authEmailChangeStart,
  authAvatarShow,
  authIdentityLink,
  authIdentityUnlink,
  authLoginOAuth,
  authLogout,
  authOtpStart,
  authOtpVerify,
  authPasswordChange,
  authPasswordResetFinish,
  authPasswordResetStart,
  authPasswordSignIn,
  authPasswordSignUpFinish,
  authPasswordSignUpSend,
  authProfileGet,
  authProfileUpdate,
  authStatus,
} from '../cli/accountOperations.js';
import { cancelInFlight } from '../cli/invoke.js';
import { OAUTH_CANCEL_KEY } from '../cli/accountOperations.js';
import type { CliContext } from '../cli/operations.js';
import { AUTH_PROVIDERS } from '../shared/accountRules.js';
import {
  CHANNELS,
  type AuthAvatarAnswer,
  type AuthAvatarImage,
  type AuthProvider,
  type AuthSignUpPending,
  type AuthState,
  type OperationResult,
} from '../shared/api.js';
import { createAvatarLoader } from './accountAvatar.js';
import { mainTranslator } from './mainTranslator.js';

type Failure = Extract<OperationResult<never>, { ok: false }>;

async function refusedArgument(command: string): Promise<Failure> {
  const t = await mainTranslator();
  return {
    ok: false,
    kind: 'refused',
    message: t('dialog.argumentRefused', { command: `devteam ${command}` }),
    exitCode: null,
    command: `devteam ${command}`,
    durationMs: 0,
  };
}

async function noCli(): Promise<Failure> {
  const t = await mainTranslator();
  return {
    ok: false,
    kind: 'unavailable',
    message: t('dialog.cliMissing'),
    hint: t('dialog.cliMissingHint'),
    exitCode: null,
    command: 'devteam',
    durationMs: 0,
  };
}

/**
 * The one password sign-up in flight, as two CLI runs: `start` sends the confirmation code
 * (`--send-code`) and remembers the address; `finish` completes it (`--finish`) with the
 * code. Only the address is held here; the provider keeps the unconfirmed account. A
 * wrong code leaves the sign-up open so the user can retype it; `cancel` forgets it.
 */
export class SignUpFlow {
  private email: string | null = null;
  /** Bumped by every start and cancel, so a slow earlier start cannot claim the flow. */
  private generation = 0;

  async start(
    context: CliContext,
    email: string,
    password: string,
    name: string | null,
  ): Promise<OperationResult<AuthSignUpPending>> {
    this.cancel();
    const mine = this.generation;
    const sent = await authPasswordSignUpSend(context, email, password, name);
    if (!sent.ok) return sent;
    if (mine !== this.generation) {
      return {
        ok: false,
        kind: 'refused',
        message: (await mainTranslator())('account.main.signUpReplaced'),
        exitCode: null,
        command: 'devteam auth login',
        durationMs: 0,
      };
    }
    this.email = email;
    return { ...sent, data: { pending: true } };
  }

  async finish(context: CliContext, code: string): Promise<OperationResult<AuthState>> {
    const email = this.email;
    if (email === null) {
      return {
        ok: false,
        kind: 'refused',
        message: (await mainTranslator())('account.main.signUpWaiting'),
        exitCode: null,
        command: 'devteam auth login',
        durationMs: 0,
      };
    }
    const result = await authPasswordSignUpFinish(context, email, code);
    if (result.ok && this.email === email) this.email = null;
    return result;
  }

  cancel(): void {
    this.email = null;
    this.generation += 1;
  }
}

export interface AccountIpcDeps {
  /** `ipcMain.handle` behind the sender check — see `trustedHandler` in `security.ts`. */
  readonly handle: (channel: string, listener: (event: unknown, ...args: unknown[]) => unknown) => void;
  readonly context: () => Promise<CliContext | null>;
  /** The picture's `data:` URL from the CLI's answer; the real one reads and checks the file (`accountAvatar.ts`). */
  readonly loadAvatar?: (answer: AuthAvatarAnswer) => Promise<string | null>;
}

const isString = (value: unknown): value is string => typeof value === 'string';
const isProvider = (value: unknown): value is AuthProvider => AUTH_PROVIDERS.includes(value as AuthProvider);

export function registerAccountIpc(deps: AccountIpcDeps): { readonly signUp: SignUpFlow } {
  const signUp = new SignUpFlow();
  const { handle } = deps;

  /** Resolve the CLI, then run `call` with it; `NO_CLI` when none was found. */
  async function withCli<T>(call: (ctx: CliContext) => Promise<OperationResult<T>>): Promise<OperationResult<T>> {
    const ctx = await deps.context();
    return ctx === null ? noCli() : call(ctx);
  }

  /**
   * Operations that must never run twice at once: a double click or a second window would
   * otherwise start two browser sign-ins, two links or two deletions. `group` names what
   * conflicts; the OAuth flows share one, because both own the loopback listener.
   */
  const running = new Set<string>();
  async function exclusive<T>(
    group: string,
    command: string,
    call: () => Promise<OperationResult<T>>,
  ): Promise<OperationResult<T>> {
    if (running.has(group)) {
      return {
        ok: false,
        kind: 'refused',
        message: (await mainTranslator())('account.main.inProgress'),
        exitCode: null,
        command: `devteam ${command}`,
        durationMs: 0,
      };
    }
    running.add(group);
    try {
      return await call();
    } finally {
      running.delete(group);
    }
  }

  handle(CHANNELS.authStatus, () => withCli(authStatus));
  handle(CHANNELS.authCheck, () => withCli(authCheck));
  handle(CHANNELS.authLogout, () => withCli(authLogout));
  handle(CHANNELS.authProfileGet, () => withCli(authProfileGet));
  // The renderer gets a `data:` URL or nothing, never the path: any failure is "no picture".
  const loadAvatar = deps.loadAvatar ?? createAvatarLoader();
  handle(CHANNELS.authAvatar, async (): Promise<AuthAvatarImage> => {
    const none: AuthAvatarImage = { src: null, source: 'initials' };
    try {
      const answer = await withCli(authAvatarShow);
      if (!answer.ok) return none;
      const src = await loadAvatar(answer.data);
      return src === null ? none : { src, source: answer.data.source };
    } catch {
      return none;
    }
  });
  handle(CHANNELS.authDeleteStart, () => withCli(authDeleteStart));

  handle(CHANNELS.authLoginOAuth, (_event, provider) =>
    isProvider(provider)
      ? exclusive('oauth', 'auth login', () => withCli((ctx) => authLoginOAuth(ctx, provider)))
      : refusedArgument('auth login'),
  );
  handle(CHANNELS.authCancelOAuth, () => {
    cancelInFlight(OAUTH_CANCEL_KEY);
  });
  handle(CHANNELS.authOtpStart, (_event, email, name) =>
    isString(email) && (name === null || isString(name))
      ? withCli((ctx) => authOtpStart(ctx, email, name))
      : refusedArgument('auth otp start'),
  );
  handle(CHANNELS.authOtpVerify, (_event, email, code) =>
    isString(email) && isString(code) ? withCli((ctx) => authOtpVerify(ctx, email, code)) : refusedArgument('auth otp verify'),
  );
  handle(CHANNELS.authPasswordSignIn, (_event, email, password) =>
    isString(email) && isString(password)
      ? withCli((ctx) => authPasswordSignIn(ctx, email, password))
      : refusedArgument('auth login'),
  );

  handle(CHANNELS.authPasswordSignUpStart, (_event, email, password, name) =>
    isString(email) && isString(password) && (name === null || isString(name))
      ? exclusive('sign-up', 'auth login', () => withCli((ctx) => signUp.start(ctx, email, password, name)))
      : refusedArgument('auth login'),
  );
  handle(CHANNELS.authPasswordSignUpFinish, (_event, code) =>
    isString(code) ? withCli((ctx) => signUp.finish(ctx, code)) : refusedArgument('auth login'),
  );
  handle(CHANNELS.authPasswordSignUpCancel, () => {
    signUp.cancel();
  });

  handle(CHANNELS.authPasswordResetStart, (_event, email) =>
    isString(email) ? withCli((ctx) => authPasswordResetStart(ctx, email)) : refusedArgument('auth password reset'),
  );
  handle(CHANNELS.authPasswordResetFinish, (_event, email, code, password) =>
    isString(email) && isString(code) && isString(password)
      ? withCli((ctx) => authPasswordResetFinish(ctx, email, code, password))
      : refusedArgument('auth password reset'),
  );
  handle(CHANNELS.authPasswordChange, (_event, current, next) =>
    isString(current) && isString(next) ? withCli((ctx) => authPasswordChange(ctx, current, next)) : refusedArgument('auth password change'),
  );
  handle(CHANNELS.authProfileUpdate, (_event, name) =>
    isString(name) ? withCli((ctx) => authProfileUpdate(ctx, name)) : refusedArgument('auth profile update'),
  );
  handle(CHANNELS.authEmailChangeStart, (_event, email) =>
    isString(email) ? withCli((ctx) => authEmailChangeStart(ctx, email)) : refusedArgument('auth profile email'),
  );
  handle(CHANNELS.authEmailChangeConfirm, (_event, email, codeNew, codeCurrent) =>
    isString(email) && isString(codeNew) && (codeCurrent === null || isString(codeCurrent))
      ? withCli((ctx) => authEmailChangeConfirm(ctx, email, codeNew, codeCurrent))
      : refusedArgument('auth profile email'),
  );
  handle(CHANNELS.authIdentityLink, (_event, provider) =>
    isProvider(provider)
      ? exclusive('oauth', 'auth profile link', () => withCli((ctx) => authIdentityLink(ctx, provider)))
      : refusedArgument('auth profile link'),
  );
  handle(CHANNELS.authIdentityUnlink, (_event, provider) =>
    isProvider(provider) ? withCli((ctx) => authIdentityUnlink(ctx, provider)) : refusedArgument('auth profile unlink'),
  );
  handle(CHANNELS.authDeleteConfirm, (_event, code) =>
    isString(code)
      ? exclusive('delete', 'auth delete', () => withCli((ctx) => authDeleteConfirm(ctx, code)))
      : refusedArgument('auth delete'),
  );

  return { signUp };
}
