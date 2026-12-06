// @vitest-environment jsdom
/**
 * The account screens (ADR-0029). What must never happen here: the app usable while the
 * gate says it is not (in `enforce`), a flash of the app before the first answer, a secret
 * that outlives the call that carried it, a destructive action without its typed
 * confirmation, or a failure that shows the CLI's own text (which carries the address) or
 * reveals whether an address is registered.
 */
import './setup.js';
import '@testing-library/jest-dom/vitest';

import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { App } from '../../src/renderer/App.js';
import { AccountProvider, FOCUS_RECHECK_MS } from '../../src/renderer/account/AccountContext.js';
import { AccountMenu } from '../../src/renderer/account/AccountMenu.js';
import { AccountGate } from '../../src/renderer/account/AccountGate.js';
import { Profile } from '../../src/renderer/account/Profile.js';
import { SignIn } from '../../src/renderer/account/SignIn.js';
import { authProfile, authState, blockedState, cliResolutionNotFound, deferred, fail, fakeBridge, installBridge, ok, signedOutState } from './support.js';
import type { AuthState, DevteamBridge, WorkflowQueueEntry } from '../../src/shared/api.js';

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const GOOD_CODE = '12345678';
const TOAST_HOST = 'section[aria-label*="Notifications"]';

function mountGate(bridge: DevteamBridge) {
  installBridge(bridge);
  render(
    <AccountProvider enabled>
      <AccountGate>
        <p>the app itself</p>
      </AccountGate>
    </AccountProvider>,
  );
}

const checkReturning = (state: AuthState) =>
  vi.fn(() => Promise.resolve(ok(state, { outcome: state.entitled ? 'success' : 'findings' })));

/**
 * The Account page is drawn after the tabs, which stay mounted (the Board among them, hidden by CSS
 * that jsdom does not apply) and carry their own way back: the page's is the last one in the tree.
 */
const accountBack = () => screen.getAllByRole('button', { name: /back to projects/i }).at(-1)!;

describe('the gate', () => {
  it('shows nothing of the app until the first answer', async () => {
    const pending = deferred<ReturnType<typeof ok<AuthState>>>();
    mountGate(fakeBridge({ authCheck: vi.fn(() => pending.promise) }));
    expect(screen.getByRole('status')).toHaveTextContent(/checking your account/i);
    expect(screen.queryByText('the app itself')).not.toBeInTheDocument();
    pending.resolve(ok(authState()));
    expect(await screen.findByText('the app itself')).toBeInTheDocument();
  });

  it('renders the app untouched for an entitled account', async () => {
    mountGate(fakeBridge());
    expect(await screen.findByText('the app itself')).toBeInTheDocument();
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });

  it('in enforce mode shows only the sign-in screen when signed out', async () => {
    mountGate(fakeBridge({ authCheck: checkReturning(signedOutState({ gate_mode: 'enforce' })) }));
    expect(await screen.findByRole('heading', { name: /sign in to dev team agents/i })).toBeInTheDocument();
    expect(screen.queryByText('the app itself')).not.toBeInTheDocument();
  });

  it.each([
    ['trial_expired', /your trial has ended/i],
    ['banned', /this account is blocked/i],
    ['needs_online_check', /connection is needed/i],
    ['invalid', /could not be verified/i],
  ] as const)('in enforce mode shows the blocked screen for %s', async (status, title) => {
    mountGate(fakeBridge({ authCheck: checkReturning(blockedState(status, { gate_mode: 'enforce' })) }));
    expect(await screen.findByRole('heading', { name: title })).toBeInTheDocument();
    expect(screen.queryByText('the app itself')).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: /check again/i })).toBeInTheDocument();
    expect(screen.getByText(/projects and files are untouched/i)).toBeInTheDocument();
  });

  it('check again asks the CLI again and lets the person in once it is entitled', async () => {
    const user = userEvent.setup();
    const authCheck = vi
      .fn()
      .mockResolvedValueOnce(ok(blockedState('needs_online_check', { gate_mode: 'enforce' }), { outcome: 'findings' }))
      .mockResolvedValue(ok(authState({ gate_mode: 'enforce' })));
    mountGate(fakeBridge({ authCheck }));
    await user.click(await screen.findByRole('button', { name: /check again/i }));
    expect(await screen.findByText('the app itself')).toBeInTheDocument();
    expect(authCheck).toHaveBeenCalledTimes(2);
  });

  it('signing out from the blocked screen goes through the CLI and re-checks', async () => {
    const user = userEvent.setup();
    const authCheck = vi
      .fn()
      .mockResolvedValueOnce(ok(blockedState('trial_expired', { gate_mode: 'enforce' }), { outcome: 'findings' }))
      .mockResolvedValue(ok(signedOutState({ gate_mode: 'enforce' }), { outcome: 'findings' }));
    const authLogout = vi.fn(() => Promise.resolve(ok({ signed_in: false, server_revoked: true })));
    mountGate(fakeBridge({ authCheck, authLogout }));
    await user.click(await screen.findByRole('button', { name: /sign out/i }));
    expect(authLogout).toHaveBeenCalledOnce();
    expect(await screen.findByRole('heading', { name: /sign in to dev team agents/i })).toBeInTheDocument();
  });

  it('in warn mode a not-entitled account still sees only the blocked screen, with no banner', async () => {
    mountGate(fakeBridge({ authCheck: checkReturning(blockedState('trial_expired', { gate_mode: 'warn' })) }));
    expect(await screen.findByRole('heading', { name: /your trial has ended/i })).toBeInTheDocument();
    expect(screen.queryByText('the app itself')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /open account|dismiss/i })).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: /check again/i })).toBeInTheDocument();
  });

  it('in warn mode a signed-out person gets the sign-in screen and nothing of the app', async () => {
    mountGate(fakeBridge({ authCheck: checkReturning(signedOutState({ gate_mode: 'warn' })) }));
    expect(await screen.findByRole('heading', { name: /sign in to dev team agents/i })).toBeInTheDocument();
    expect(screen.queryByText('the app itself')).not.toBeInTheDocument();
    expect(screen.queryByText(/you are not signed in/i)).not.toBeInTheDocument();
  });

  it('treats a failed check as unknown, never as entitled: the blocked screen with Check again', async () => {
    mountGate(fakeBridge({ authCheck: vi.fn(() => Promise.resolve(fail('boom', { reason: 'not_configured' }))) }));
    expect(await screen.findByRole('heading', { name: /could not be checked/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /check again/i })).toBeInTheDocument();
    expect(screen.queryByText('the app itself')).not.toBeInTheDocument();
    expect(screen.queryByText('boom')).not.toBeInTheDocument();
  });

  it('survives a rejected bridge call', async () => {
    mountGate(fakeBridge({ authCheck: vi.fn(() => Promise.reject(new Error('ipc down'))) }));
    expect(await screen.findByRole('heading', { name: /could not be checked/i })).toBeInTheDocument();
    expect(screen.queryByText('the app itself')).not.toBeInTheDocument();
  });
});

describe('background re-checks and reloads', () => {
  const entitled = () => ok(authState(), { outcome: 'success' });

  async function backgroundRecheck() {
    const real = Date.now();
    vi.spyOn(Date, 'now').mockReturnValue(real + 5 * 60_000);
    window.dispatchEvent(new Event('focus'));
    await new Promise((resolve) => setTimeout(resolve, 20));
  }

  it('keeps the app mounted when a background re-check fails after an entitled answer', async () => {
    const authCheck = vi.fn().mockResolvedValueOnce(entitled()).mockResolvedValue(fail('boom', { reason: 'not_configured' }));
    mountGate(fakeBridge({ authCheck }));
    expect(await screen.findByText('the app itself')).toBeInTheDocument();
    await backgroundRecheck();
    expect(authCheck).toHaveBeenCalledTimes(2);
    expect(screen.getByText('the app itself')).toBeInTheDocument();
  });

  it('still locks when a background re-check answers that the account is not entitled', async () => {
    const authCheck = vi.fn().mockResolvedValueOnce(entitled()).mockResolvedValue(ok(blockedState('banned'), { outcome: 'findings' }));
    mountGate(fakeBridge({ authCheck }));
    expect(await screen.findByText('the app itself')).toBeInTheDocument();
    await backgroundRecheck();
    expect(await screen.findByRole('heading', { name: /this account is blocked/i })).toBeInTheDocument();
    expect(screen.queryByText('the app itself')).not.toBeInTheDocument();
  });

  it('the first check still fails closed', async () => {
    mountGate(fakeBridge({ authCheck: vi.fn(() => Promise.resolve(fail('boom', { reason: 'not_configured' }))) }));
    expect(await screen.findByRole('heading', { name: /could not be checked/i })).toBeInTheDocument();
    expect(screen.queryByText('the app itself')).not.toBeInTheDocument();
  });

  it('does not reuse a stale entitled answer when the provider is disabled and enabled again', async () => {
    const pending = deferred<ReturnType<typeof ok<AuthState>>>();
    const authCheck = vi.fn().mockResolvedValueOnce(entitled()).mockReturnValueOnce(pending.promise);
    installBridge(fakeBridge({ authCheck }));
    const tree = (enabled: boolean) => (
      <AccountProvider enabled={enabled}>
        <AccountGate enabled={enabled}>
          <p>the app itself</p>
        </AccountGate>
      </AccountProvider>
    );
    const view = render(tree(true));
    expect(await screen.findByText('the app itself')).toBeInTheDocument();
    view.rerender(tree(false));
    view.rerender(tree(true));
    expect(await screen.findByRole('status')).toHaveTextContent(/checking your account/i);
    expect(screen.queryByText('the app itself')).not.toBeInTheDocument();
    pending.resolve(entitled());
    expect(await screen.findByText('the app itself')).toBeInTheDocument();
  });
});

describe('the gate holds in every gate_mode', () => {
  it.each([
    ['trial_expired', /your trial has ended/i],
    ['banned', /this account is blocked/i],
    ['needs_online_check', /connection is needed/i],
    ['invalid', /could not be verified/i],
  ] as const)('%s locks the app in warn mode and in enforce mode alike', async (status, title) => {
    for (const mode of ['warn', 'enforce'] as const) {
      mountGate(fakeBridge({ authCheck: checkReturning(blockedState(status, { gate_mode: mode })) }));
      expect(await screen.findByRole('heading', { name: title })).toBeInTheDocument();
      expect(screen.queryByText('the app itself')).not.toBeInTheDocument();
      expect(screen.queryByRole('alert')).not.toBeInTheDocument();
      cleanup();
    }
  });

  it('a document without gate_mode locks the app too: the app never follows the warn default', async () => {
    const withoutMode: Record<string, unknown> = { ...blockedState('trial_expired') };
    Reflect.deleteProperty(withoutMode, 'gate_mode');
    mountGate(fakeBridge({ authCheck: checkReturning(withoutMode as unknown as AuthState) }));
    expect(await screen.findByRole('heading', { name: /your trial has ended/i })).toBeInTheDocument();
    expect(screen.queryByText('the app itself')).not.toBeInTheDocument();
  });

  it.each(['warn', 'enforce'] as const)('an entitled account passes in %s mode, from the CLI cache too', async (mode) => {
    mountGate(fakeBridge({ authCheck: checkReturning(authState({ gate_mode: mode, online_ok: false })) }));
    expect(await screen.findByText('the app itself')).toBeInTheDocument();
  });
});

describe('sign-up confirmation code retry', () => {
  async function toCodeScreen(overrides: Partial<DevteamBridge>) {
    const bridge = fakeBridge({
      authPasswordSignUpStart: vi.fn(() => Promise.resolve(ok({ pending: true as const }))),
      ...overrides,
    });
    installBridge(bridge);
    const onSignedIn = vi.fn();
    render(<SignIn onSignedIn={onSignedIn} />);
    const user = userEvent.setup();
    await user.click(screen.getByRole('tab', { name: /email and password/i }));
    await user.click(screen.getByRole('button', { name: /create an account/i }));
    await user.type(screen.getByLabelText(/email address/i), 'ana@example.com');
    await user.type(screen.getByLabelText(/choose a password/i), 'a-long-enough-password');
    await user.click(screen.getByRole('button', { name: /create account/i }));
    await screen.findByRole('heading', { name: /confirm your email/i });
    return { bridge, onSignedIn, user };
  }

  it('a wrong code keeps the code screen and the pending address, and the right code then signs in', async () => {
    const authPasswordSignUpFinish = vi
      .fn()
      .mockResolvedValueOnce(fail('invalid code for ana@example.com', { reason: 'invalid_code' }))
      .mockResolvedValue(ok(authState()));
    const { bridge, onSignedIn, user } = await toCodeScreen({ authPasswordSignUpFinish });
    await user.type(screen.getByLabelText(/^code/i), '00000000');
    await user.click(screen.getByRole('button', { name: /confirm and sign in/i }));
    expect(await screen.findByRole('alert')).toHaveTextContent('That code is not valid or has expired.');
    expect(screen.getByRole('heading', { name: /confirm your email/i })).toBeInTheDocument();
    expect(screen.getByText(/ana@example\.com can sign up/i)).toBeInTheDocument();
    expect(onSignedIn).not.toHaveBeenCalled();
    expect(bridge.authPasswordSignUpCancel).not.toHaveBeenCalled();
    expect(bridge.authPasswordSignUpStart).toHaveBeenCalledOnce();

    await user.clear(screen.getByLabelText(/^code/i));
    await user.type(screen.getByLabelText(/^code/i), GOOD_CODE);
    await user.click(screen.getByRole('button', { name: /confirm and sign in/i }));
    await waitFor(() => expect(onSignedIn).toHaveBeenCalledOnce());
    expect(authPasswordSignUpFinish).toHaveBeenNthCalledWith(1, '00000000');
    expect(authPasswordSignUpFinish).toHaveBeenNthCalledWith(2, GOOD_CODE);
    // The held sign-up finished, so leaving the screen has nothing left to forget.
    expect(bridge.authPasswordSignUpCancel).not.toHaveBeenCalled();
  });

  it('never shows the CLI text, the address from the failure, the code or the password after a failure', async () => {
    const { user } = await toCodeScreen({
      authPasswordSignUpFinish: vi.fn(() =>
        Promise.resolve(fail('rejected 00000000 for ana@example.com pw a-long-enough-password', { reason: 'invalid_code' })),
      ),
    });
    await user.type(screen.getByLabelText(/^code/i), '00000000');
    await user.click(screen.getByRole('button', { name: /confirm and sign in/i }));
    await screen.findByRole('alert');
    expect(document.body.textContent).not.toContain('rejected');
    expect(document.body.textContent).not.toContain('a-long-enough-password');
    expect(screen.queryByDisplayValue('a-long-enough-password')).not.toBeInTheDocument();
  });

  it('cancelling after a wrong code clears the pending sign-up and returns to the sign-in screen', async () => {
    const { bridge, user } = await toCodeScreen({
      authPasswordSignUpFinish: vi.fn(() => Promise.resolve(fail('nope', { reason: 'invalid_code' }))),
    });
    await user.type(screen.getByLabelText(/^code/i), '00000000');
    await user.click(screen.getByRole('button', { name: /confirm and sign in/i }));
    await screen.findByRole('alert');
    await user.click(screen.getByRole('button', { name: /^cancel$/i }));
    expect(bridge.authPasswordSignUpCancel).toHaveBeenCalledOnce();
    expect(screen.getByRole('heading', { name: /sign in to dev team agents/i })).toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: /confirm your email/i })).not.toBeInTheDocument();
  });
});

describe('sign-in', () => {
  function mount(overrides: Partial<DevteamBridge> = {}) {
    const bridge = fakeBridge(overrides);
    installBridge(bridge);
    const onSignedIn = vi.fn();
    render(<SignIn onSignedIn={onSignedIn} />);
    return { bridge, onSignedIn, user: userEvent.setup() };
  }

  it.each([
    ['google', /continue with google/i],
    ['github', /continue with github/i],
  ] as const)('signs in with %s through the CLI and says the browser is waiting', async (provider, name) => {
    const pending = deferred<ReturnType<typeof ok<AuthState>>>();
    const { bridge, onSignedIn, user } = mount({ authLoginOAuth: vi.fn(() => pending.promise) });
    await user.click(screen.getByRole('button', { name }));
    expect(bridge.authLoginOAuth).toHaveBeenCalledWith(provider);
    expect(screen.getByRole('status')).toHaveTextContent(/finish signing in in your browser/i);
    expect(screen.getByRole('button', { name: /continue with google/i })).toBeDisabled();
    pending.resolve(ok(authState()));
    await waitFor(() => expect(onSignedIn).toHaveBeenCalledWith(authState()));
  });

  it('signs in with an emailed code in two steps', async () => {
    const { bridge, onSignedIn, user } = mount({
      authOtpStart: vi.fn(() => Promise.resolve(ok({ sent: true }))),
      authOtpVerify: vi.fn(() => Promise.resolve(ok(authState()))),
    });
    await user.type(screen.getByLabelText(/email address/i), '  Ana@Example.com ');
    await user.click(screen.getByRole('button', { name: /send me a code/i }));
    expect(bridge.authOtpStart).toHaveBeenCalledWith('ana@example.com', null);
    expect(await screen.findByText(/if ana@example.com can sign in/i)).toBeInTheDocument();
    await user.type(screen.getByLabelText(/^code/i), '1234 5678');
    await user.click(screen.getByRole('button', { name: /^sign in$/i }));
    expect(bridge.authOtpVerify).toHaveBeenCalledWith('ana@example.com', '1234 5678');
    await waitFor(() => expect(onSignedIn).toHaveBeenCalledOnce());
  });

  it('validates on submit and sends nothing for a bad address or code', async () => {
    const { bridge, user } = mount();
    await user.click(screen.getByRole('button', { name: /send me a code/i }));
    expect(screen.getByText(/this field is required/i)).toBeInTheDocument();
    await user.type(screen.getByLabelText(/email address/i), 'nope');
    await user.click(screen.getByRole('button', { name: /send me a code/i }));
    expect(screen.getByText(/does not look like an email/i)).toBeInTheDocument();
    expect(bridge.authOtpStart).not.toHaveBeenCalled();
  });

  it('refuses a malformed code without calling verify and a wrong code shows a generic sentence', async () => {
    const { bridge, user } = mount({
      authOtpStart: vi.fn(() => Promise.resolve(ok({ sent: true }))),
      authOtpVerify: vi.fn(() => Promise.resolve(fail('invalid code for ana@example.com', { reason: 'invalid_code', exitCode: 1 }))),
    });
    await user.type(screen.getByLabelText(/email address/i), 'ana@example.com');
    await user.click(screen.getByRole('button', { name: /send me a code/i }));
    await user.type(await screen.findByLabelText(/^code/i), '123');
    await user.click(screen.getByRole('button', { name: /^sign in$/i }));
    expect(screen.getByText(/code is 8 digits/i)).toBeInTheDocument();
    expect(bridge.authOtpVerify).not.toHaveBeenCalled();
    await user.clear(screen.getByLabelText(/^code/i));
    await user.type(screen.getByLabelText(/^code/i), GOOD_CODE);
    await user.click(screen.getByRole('button', { name: /^sign in$/i }));
    expect(await screen.findByRole('alert')).toHaveTextContent('That code is not valid or has expired.');
    // The CLI's own sentence names the address; it is never shown.
    expect(screen.queryByText(/invalid code for ana@example.com/)).not.toBeInTheDocument();
  });

  it('signs in with email and password and shows a generic error for a wrong one', async () => {
    const authPasswordSignIn = vi
      .fn()
      .mockResolvedValueOnce(fail('invalid credentials', { reason: 'invalid_credentials' }))
      .mockResolvedValue(ok(authState()));
    const { onSignedIn, user } = mount({ authPasswordSignIn });
    await user.click(screen.getByRole('tab', { name: /email and password/i }));
    await user.type(screen.getByLabelText(/email address/i), 'ana@example.com');
    await user.type(screen.getByLabelText(/^password$/i), 'wrong-password');
    await user.click(screen.getByRole('button', { name: /^sign in$/i }));
    expect(await screen.findByRole('alert')).toHaveTextContent('The email or password is not correct.');
    await user.clear(screen.getByLabelText(/^password$/i));
    await user.type(screen.getByLabelText(/^password$/i), 'correct-horse-battery');
    await user.click(screen.getByRole('button', { name: /^sign in$/i }));
    await waitFor(() => expect(onSignedIn).toHaveBeenCalledOnce());
    expect(authPasswordSignIn).toHaveBeenLastCalledWith('ana@example.com', 'correct-horse-battery');
  });

  it('the password field can be revealed and hidden again', async () => {
    const { user } = mount();
    await user.click(screen.getByRole('tab', { name: /email and password/i }));
    const field = screen.getByLabelText(/^password$/i);
    expect(field).toHaveAttribute('type', 'password');
    await user.click(screen.getByRole('button', { name: /^show$/i }));
    expect(field).toHaveAttribute('type', 'text');
    await user.click(screen.getByRole('button', { name: /^hide$/i }));
    expect(field).toHaveAttribute('type', 'password');
  });

  it('creates an account: password policy, then the emailed code, and clears the password after start', async () => {
    const authPasswordSignUpStart = vi.fn(() => Promise.resolve(ok({ pending: true as const })));
    const authPasswordSignUpFinish = vi.fn(() => Promise.resolve(ok(authState())));
    const { onSignedIn, user } = mount({ authPasswordSignUpStart, authPasswordSignUpFinish });
    await user.click(screen.getByRole('tab', { name: /email and password/i }));
    await user.click(screen.getByRole('button', { name: /create an account/i }));
    await user.type(screen.getByLabelText(/name \(optional\)/i), 'Ana');
    await user.type(screen.getByLabelText(/email address/i), 'ana@example.com');
    await user.type(screen.getByLabelText(/choose a password/i), 'short');
    await user.click(screen.getByRole('button', { name: /create account/i }));
    expect(screen.getByText(/10 to 64 characters/i, { selector: '[role=alert]' })).toBeInTheDocument();
    expect(authPasswordSignUpStart).not.toHaveBeenCalled();
    await user.clear(screen.getByLabelText(/choose a password/i));
    await user.type(screen.getByLabelText(/choose a password/i), 'a-long-enough-password');
    await user.click(screen.getByRole('button', { name: /create account/i }));
    expect(authPasswordSignUpStart).toHaveBeenCalledWith('ana@example.com', 'a-long-enough-password', 'Ana');
    expect(await screen.findByRole('heading', { name: /confirm your email/i })).toBeInTheDocument();
    expect(screen.queryByDisplayValue('a-long-enough-password')).not.toBeInTheDocument();
    await user.type(screen.getByLabelText(/^code/i), GOOD_CODE);
    await user.click(screen.getByRole('button', { name: /confirm and sign in/i }));
    expect(authPasswordSignUpFinish).toHaveBeenCalledWith(GOOD_CODE);
    await waitFor(() => expect(onSignedIn).toHaveBeenCalledOnce());
  });

  it('cancelling a sign-up that is waiting for its code forgets it', async () => {
    const authPasswordSignUpCancel = vi.fn(() => Promise.resolve());
    const { user } = mount({
      authPasswordSignUpStart: vi.fn(() => Promise.resolve(ok({ pending: true as const }))),
      authPasswordSignUpCancel,
    });
    await user.click(screen.getByRole('tab', { name: /email and password/i }));
    await user.click(screen.getByRole('button', { name: /create an account/i }));
    await user.type(screen.getByLabelText(/email address/i), 'ana@example.com');
    await user.type(screen.getByLabelText(/choose a password/i), 'a-long-enough-password');
    await user.click(screen.getByRole('button', { name: /create account/i }));
    await user.click(await screen.findByRole('button', { name: /^cancel$/i }));
    expect(authPasswordSignUpCancel).toHaveBeenCalledOnce();
    expect(screen.getByRole('heading', { name: /sign in to dev team agents/i })).toBeInTheDocument();
  });

  it('leaving the screen while a sign-up waits also forgets it', async () => {
    const authPasswordSignUpCancel = vi.fn(() => Promise.resolve());
    const bridge = fakeBridge({
      authPasswordSignUpStart: vi.fn(() => Promise.resolve(ok({ pending: true as const }))),
      authPasswordSignUpCancel,
    });
    installBridge(bridge);
    const { unmount } = render(<SignIn onSignedIn={vi.fn()} />);
    const user = userEvent.setup();
    await user.click(screen.getByRole('tab', { name: /email and password/i }));
    await user.click(screen.getByRole('button', { name: /create an account/i }));
    await user.type(screen.getByLabelText(/email address/i), 'ana@example.com');
    await user.type(screen.getByLabelText(/choose a password/i), 'a-long-enough-password');
    await user.click(screen.getByRole('button', { name: /create account/i }));
    await screen.findByRole('heading', { name: /confirm your email/i });
    unmount();
    expect(authPasswordSignUpCancel).toHaveBeenCalledOnce();
  });

  it('resets a forgotten password: send the code, then code and new password', async () => {
    const authPasswordResetStart = vi.fn(() => Promise.resolve(ok({ sent: true })));
    const authPasswordResetFinish = vi.fn(() => Promise.resolve(ok(authState())));
    const { onSignedIn, user } = mount({ authPasswordResetStart, authPasswordResetFinish });
    await user.click(screen.getByRole('tab', { name: /email and password/i }));
    await user.click(screen.getByRole('button', { name: /forgot your password/i }));
    await user.type(screen.getByLabelText(/email address/i), 'ana@example.com');
    await user.click(screen.getByRole('button', { name: /send the code/i }));
    expect(authPasswordResetStart).toHaveBeenCalledWith('ana@example.com');
    await user.type(await screen.findByLabelText(/^code/i), GOOD_CODE);
    await user.type(screen.getByLabelText(/new password/i), 'short');
    await user.click(screen.getByRole('button', { name: /set the new password/i }));
    expect(authPasswordResetFinish).not.toHaveBeenCalled();
    await user.clear(screen.getByLabelText(/new password/i));
    await user.type(screen.getByLabelText(/new password/i), 'a-brand-new-password');
    await user.click(screen.getByRole('button', { name: /set the new password/i }));
    expect(authPasswordResetFinish).toHaveBeenCalledWith('ana@example.com', GOOD_CODE, 'a-brand-new-password');
    await waitFor(() => expect(onSignedIn).toHaveBeenCalledOnce());
  });

  it('answers the same whether or not an address is known: the sent step does not depend on the address', async () => {
    // The CLI answers `sent: true` for any address (SR-10); the screen must not vary either.
    const { user } = mount({ authOtpStart: vi.fn(() => Promise.resolve(ok({ sent: true }))) });
    await user.type(screen.getByLabelText(/email address/i), 'nobody@example.com');
    await user.click(screen.getByRole('button', { name: /send me a code/i }));
    expect(await screen.findByText(/if nobody@example.com can sign in/i)).toBeInTheDocument();
  });

  it('maps rate limiting and an unreachable server to their own generic sentences', async () => {
    const { user } = mount({
      authOtpStart: vi
        .fn()
        .mockResolvedValueOnce(fail('too many requests; try again in 30 seconds', { reason: 'rate_limited', exitCode: 3 }))
        .mockResolvedValueOnce(fail('x', { reason: 'unreachable', exitCode: 3 }))
        .mockResolvedValueOnce(fail('weird', { kind: 'contract-breach', exitCode: null })),
    });
    await user.type(screen.getByLabelText(/email address/i), 'ana@example.com');
    await user.click(screen.getByRole('button', { name: /send me a code/i }));
    expect(await screen.findByRole('alert')).toHaveTextContent(/too many attempts/i);
    await user.click(screen.getByRole('button', { name: /send me a code/i }));
    await waitFor(() => expect(screen.getByRole('alert')).toHaveTextContent(/could not be reached/i));
    await user.click(screen.getByRole('button', { name: /send me a code/i }));
    await waitFor(() => expect(screen.getByRole('alert')).toHaveTextContent('Something went wrong. Try again.'));
    expect(screen.queryByText('weird')).not.toBeInTheDocument();
  });

  it('speaks Portuguese when the OS language is pt-BR', () => {
    vi.spyOn(window.navigator, 'language', 'get').mockReturnValue('pt-BR');
    mount();
    expect(screen.getByRole('heading', { name: /entre no dev team agents/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /continuar com o google/i })).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: /código por e-mail/i })).toBeInTheDocument();
  });

  describe('the one-minute wait clause in the code lead', () => {
    const EN_HINT = /wait a minute before asking again/i;
    const PT_HINT = /espere um minuto antes de pedir outro/i;

    it('tells the person to wait a minute in the sign-in lead, worded the same for any address', async () => {
      const { user } = mount({ authOtpStart: vi.fn(() => Promise.resolve(ok({ sent: true }))) });
      await user.type(screen.getByLabelText(/email address/i), 'ana@example.com');
      await user.click(screen.getByRole('button', { name: /send me a code/i }));
      expect(await screen.findByText(/if ana@example.com can sign in/i)).toBeInTheDocument();
      expect(screen.getByText(EN_HINT).textContent).toBe(
        'If ana@example.com can sign in, a code was sent to it. It is valid for 10 minutes; if you just asked, wait a minute before asking again.',
      );
    });

    it('tells the person to wait a minute after the password-reset code is sent', async () => {
      const { user } = mount({ authPasswordResetStart: vi.fn(() => Promise.resolve(ok({ sent: true }))) });
      await user.click(screen.getByRole('tab', { name: /email and password/i }));
      await user.click(screen.getByRole('button', { name: /forgot your password/i }));
      await user.type(screen.getByLabelText(/email address/i), 'ana@example.com');
      await user.click(screen.getByRole('button', { name: /send the code/i }));
      expect(await screen.findByLabelText(/^code/i)).toBeInTheDocument();
      expect(screen.getByText(EN_HINT)).toBeInTheDocument();
    });

    it('says it in Portuguese for both code steps', async () => {
      vi.spyOn(window.navigator, 'language', 'get').mockReturnValue('pt-BR');
      const { user } = mount({
        authOtpStart: vi.fn(() => Promise.resolve(ok({ sent: true }))),
        authPasswordResetStart: vi.fn(() => Promise.resolve(ok({ sent: true }))),
      });
      await user.type(screen.getByLabelText(/endereço de e-mail/i), 'ana@example.com');
      await user.click(screen.getByRole('button', { name: /enviar um código/i }));
      expect(await screen.findByText(/se ana@example.com puder entrar/i)).toBeInTheDocument();
      expect(screen.getByText(PT_HINT)).toBeInTheDocument();
      cleanup();
      const second = mount({ authPasswordResetStart: vi.fn(() => Promise.resolve(ok({ sent: true }))) });
      await second.user.click(screen.getByRole('tab', { name: /e-mail e senha/i }));
      await second.user.click(screen.getByRole('button', { name: /esqueceu a senha/i }));
      await second.user.type(screen.getByLabelText(/endereço de e-mail/i), 'ana@example.com');
      await second.user.click(screen.getByRole('button', { name: /enviar o código/i }));
      expect(await screen.findByText(PT_HINT)).toBeInTheDocument();
    });
  });

  describe('a provider switched off on the server', () => {
    it('says it in Portuguese when signing in', async () => {
      vi.spyOn(window.navigator, 'language', 'get').mockReturnValue('pt-BR');
      const { user } = mount({
        authLoginOAuth: vi.fn(() => Promise.resolve(fail('provider disabled', { reason: 'provider_disabled', exitCode: 3 }))),
      });
      await user.click(screen.getByRole('button', { name: /continuar com o google/i }));
      expect(await screen.findByText(/entrar com google não está disponível no momento/i)).toBeInTheDocument();
      expect(screen.getByRole('button', { name: /continuar com o google/i })).toBeEnabled();
    });

    it.each([
      ['google', /continue with google/i, /sign-in with google is not available/i],
      ['github', /continue with github/i, /sign-in with github is not available/i],
    ] as const)('says %s is not available, not the generic error, and re-enables the button', async (_provider, name, message) => {
      const { user } = mount({
        authLoginOAuth: vi.fn(() => Promise.resolve(fail('provider disabled', { reason: 'provider_disabled', exitCode: 3 }))),
      });
      await user.click(screen.getByRole('button', { name }));
      expect(await screen.findByText(message)).toBeInTheDocument();
      expect(screen.queryByText(/something went wrong/i)).not.toBeInTheDocument();
      expect(screen.getByRole('button', { name })).toBeEnabled();
    });
  });
});

describe('double submit', () => {
  type Pending = ReturnType<typeof deferred<ReturnType<typeof ok<AuthState>>>>;
  type Flow = {
    readonly name: string;
    readonly button: RegExp;
    readonly open: (user: ReturnType<typeof userEvent.setup>) => Promise<void>;
    readonly bridge: (pending: Pending) => { overrides: Partial<DevteamBridge>; op: () => ReturnType<typeof vi.fn> };
  };

  const passwordTab = (user: ReturnType<typeof userEvent.setup>) =>
    user.click(screen.getByRole('tab', { name: /email and password/i }));

  const flows: readonly Flow[] = [
    {
      name: 'email and password sign-in',
      button: /^sign in$/i,
      open: async (user) => {
        await passwordTab(user);
        await user.type(screen.getByLabelText(/email address/i), 'ana@example.com');
        await user.type(screen.getByLabelText(/^password/i), 'a-long-enough-password');
      },
      bridge: (pending) => {
        const fn = vi.fn(() => pending.promise);
        return { overrides: { authPasswordSignIn: fn }, op: () => fn };
      },
    },
    {
      name: 'requesting the emailed code',
      button: /send me a code/i,
      open: async (user) => {
        await user.type(screen.getByLabelText(/email address/i), 'ana@example.com');
      },
      bridge: (pending) => {
        const fn = vi.fn(() => pending.promise as never);
        return { overrides: { authOtpStart: fn }, op: () => fn };
      },
    },
    {
      name: 'sign-up: sending the code',
      button: /create account/i,
      open: async (user) => {
        await passwordTab(user);
        await user.click(screen.getByRole('button', { name: /create an account/i }));
        await user.type(screen.getByLabelText(/email address/i), 'ana@example.com');
        await user.type(screen.getByLabelText(/choose a password/i), 'a-long-enough-password');
      },
      bridge: (pending) => {
        const fn = vi.fn(() => pending.promise as never);
        return { overrides: { authPasswordSignUpStart: fn }, op: () => fn };
      },
    },
    {
      name: 'password reset: sending the code',
      button: /send the code/i,
      open: async (user) => {
        await passwordTab(user);
        await user.click(screen.getByRole('button', { name: /forgot your password/i }));
        await user.type(screen.getByLabelText(/email address/i), 'ana@example.com');
      },
      bridge: (pending) => {
        const fn = vi.fn(() => pending.promise as never);
        return { overrides: { authPasswordResetStart: fn }, op: () => fn };
      },
    },
  ];

  async function mountFlow(flow: Flow) {
    const pending = deferred<ReturnType<typeof ok<AuthState>>>();
    const { overrides, op } = flow.bridge(pending);
    installBridge(fakeBridge(overrides));
    render(<SignIn onSignedIn={vi.fn()} />);
    const user = userEvent.setup();
    await flow.open(user);
    return { user, op: op(), pending };
  }

  it.each(flows.map((flow) => [flow.name, flow] as const))('%s: repeated clicks call the operation once', async (_name, flow) => {
    const { user, op } = await mountFlow(flow);
    const button = screen.getByRole('button', { name: flow.button });
    await user.click(button);
    await user.click(button);
    await user.dblClick(button);
    expect(op).toHaveBeenCalledTimes(1);
    expect(screen.getByRole('button', { name: /working/i })).toBeDisabled();
  });

  it.each(flows.map((flow) => [flow.name, flow] as const))('%s: repeated Enter calls the operation once', async (_name, flow) => {
    const { user, op } = await mountFlow(flow);
    await user.keyboard('{Enter}');
    await user.keyboard('{Enter}');
    await user.keyboard('{Enter}');
    expect(op).toHaveBeenCalledTimes(1);
  });

  it.each(flows.map((flow) => [flow.name, flow] as const))('%s: a failure frees the button for a new attempt', async (_name, flow) => {
    const { user, op, pending } = await mountFlow(flow);
    await user.click(screen.getByRole('button', { name: flow.button }));
    pending.resolve(fail('unavailable'));
    const button = await screen.findByRole('button', { name: flow.button });
    expect(button).toBeEnabled();
    expect(op).toHaveBeenCalledTimes(1);
  });

  it.each(flows.map((flow) => [flow.name, flow] as const))(
    '%s: a second submit event dispatched while the first is pending still calls the operation once',
    async (_name, flow) => {
      const { op } = await mountFlow(flow);
      const form = screen.getByRole('button', { name: flow.button }).closest('form') as HTMLFormElement;
      fireEvent.submit(form);
      fireEvent.submit(form);
      expect(op).toHaveBeenCalledTimes(1);
    },
  );

  it('the code step (login and sign-up) calls verify once for repeated clicks', async () => {
    const pending = deferred<ReturnType<typeof ok<AuthState>>>();
    const authOtpVerify = vi.fn(() => pending.promise);
    installBridge(fakeBridge({ authOtpStart: vi.fn(() => Promise.resolve(ok({ sent: true }))), authOtpVerify }));
    render(<SignIn onSignedIn={vi.fn()} />);
    const user = userEvent.setup();
    await user.type(screen.getByLabelText(/email address/i), 'ana@example.com');
    await user.click(screen.getByRole('button', { name: /send me a code/i }));
    await user.type(await screen.findByLabelText(/^code/i), GOOD_CODE);
    const button = screen.getByRole('button', { name: /^sign in$/i });
    await user.click(button);
    await user.click(button);
    await user.keyboard('{Enter}');
    expect(authOtpVerify).toHaveBeenCalledTimes(1);
  });

  it('sign-up finish calls the operation once for repeated clicks', async () => {
    const pending = deferred<ReturnType<typeof ok<AuthState>>>();
    const authPasswordSignUpFinish = vi.fn(() => pending.promise);
    installBridge(
      fakeBridge({ authPasswordSignUpStart: vi.fn(() => Promise.resolve(ok({ pending: true as const }))), authPasswordSignUpFinish }),
    );
    render(<SignIn onSignedIn={vi.fn()} />);
    const user = userEvent.setup();
    await passwordTab(user);
    await user.click(screen.getByRole('button', { name: /create an account/i }));
    await user.type(screen.getByLabelText(/email address/i), 'ana@example.com');
    await user.type(screen.getByLabelText(/choose a password/i), 'a-long-enough-password');
    await user.click(screen.getByRole('button', { name: /create account/i }));
    await user.type(await screen.findByLabelText(/^code/i), GOOD_CODE);
    const button = screen.getByRole('button', { name: /confirm and sign in/i });
    await user.click(button);
    await user.click(button);
    expect(authPasswordSignUpFinish).toHaveBeenCalledTimes(1);
  });

  it('password reset finish calls the operation once for repeated clicks', async () => {
    const pending = deferred<ReturnType<typeof ok<AuthState>>>();
    const authPasswordResetFinish = vi.fn(() => pending.promise);
    installBridge(fakeBridge({ authPasswordResetStart: vi.fn(() => Promise.resolve(ok({ sent: true }))), authPasswordResetFinish }));
    render(<SignIn onSignedIn={vi.fn()} />);
    const user = userEvent.setup();
    await passwordTab(user);
    await user.click(screen.getByRole('button', { name: /forgot your password/i }));
    await user.type(screen.getByLabelText(/email address/i), 'ana@example.com');
    await user.click(screen.getByRole('button', { name: /send the code/i }));
    await user.type(await screen.findByLabelText(/^code/i), GOOD_CODE);
    await user.type(screen.getByLabelText(/new password/i), 'a-brand-new-password');
    const button = screen.getByRole('button', { name: /set the new password/i });
    await user.click(button);
    await user.click(button);
    expect(authPasswordResetFinish).toHaveBeenCalledTimes(1);
  });
});

describe('profile', () => {
  async function mount(overrides: Partial<DevteamBridge> = {}, state: AuthState = authState()) {
    const bridge = fakeBridge({ authCheck: checkReturning(state), ...overrides });
    installBridge(bridge);
    render(
      <AccountProvider enabled>
        <Profile />
      </AccountProvider>,
    );
    await screen.findByRole('button', { name: /edit display name/i });
    return { bridge, user: userEvent.setup() };
  }

  it('shows the person, their initials, the licence and their sign-in methods', async () => {
    await mount();
    expect(screen.getByRole('heading', { level: 2, name: 'Ana Souza' })).toBeInTheDocument();
    expect(screen.getByText('AS')).toBeInTheDocument();
    expect(screen.getByText('Active')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /unlink google/i })).toBeEnabled();
    expect(screen.getByRole('button', { name: /link github/i })).toBeInTheDocument();
  });

  it('shows a trial with its end date', async () => {
    await mount(
      {},
      authState({ entitlement: { status: 'trial', reason: null, features: [], trial_ends_at: 1_900_000_000, expires_at: null } }),
    );
    expect(screen.getByText('Trial')).toBeInTheDocument();
    expect(screen.getByText(/trial ends/i)).toBeInTheDocument();
  });

  it('warns when the machine keeps the session in a plain file', async () => {
    await mount({}, authState({ secret_backend_insecure: true }));
    expect(screen.getByRole('alert')).toHaveTextContent(/plain file/i);
  });

  it('updates the display name, validating first', async () => {
    const authProfileUpdate = vi.fn((name: string) => Promise.resolve(ok({ display_name: name })));
    const { user } = await mount({ authProfileUpdate });
    await user.click(screen.getByRole('button', { name: /edit display name/i }));
    const field = screen.getByLabelText(/display name/i);
    await user.clear(field);
    await user.click(screen.getByRole('button', { name: /save name/i }));
    expect(screen.getByText(/this field is required/i)).toBeInTheDocument();
    expect(authProfileUpdate).not.toHaveBeenCalled();
    await user.type(field, 'Ana S.');
    await user.click(screen.getByRole('button', { name: /save name/i }));
    expect(authProfileUpdate).toHaveBeenCalledWith('Ana S.');
    expect(await screen.findByText('Name saved.')).toBeInTheDocument();
  });

  it('changes the email in two steps with both codes', async () => {
    const authEmailChangeStart = vi.fn(() => Promise.resolve(ok({ sent: true })));
    const authEmailChangeConfirm = vi.fn(() => Promise.resolve(ok({ confirmed: true, email: 'new@example.com' })));
    const { user } = await mount({ authEmailChangeStart, authEmailChangeConfirm });
    await user.click(screen.getByRole('button', { name: /change email/i }));
    await user.type(screen.getByLabelText(/new email address/i), 'New@Example.com');
    await user.click(screen.getByRole('button', { name: /send me a code/i }));
    expect(authEmailChangeStart).toHaveBeenCalledWith('new@example.com');
    await user.type(await screen.findByLabelText(/code sent to the new address/i), GOOD_CODE);
    await user.click(screen.getByRole('button', { name: /confirm the change/i }));
    expect(authEmailChangeConfirm).toHaveBeenCalledWith('new@example.com', GOOD_CODE, null);
    expect(await screen.findByText('Email changed.')).toBeInTheDocument();
  });

  it('says it is waiting when only one of two addresses has confirmed', async () => {
    const { user } = await mount({
      authEmailChangeStart: vi.fn(() => Promise.resolve(ok({ sent: true }))),
      authEmailChangeConfirm: vi.fn(() => Promise.resolve(ok({ confirmed: false, email: 'ana.souza@example.com' }))),
    });
    await user.click(screen.getByRole('button', { name: /change email/i }));
    await user.type(screen.getByLabelText(/new email address/i), 'new@example.com');
    await user.click(screen.getByRole('button', { name: /send me a code/i }));
    await user.type(await screen.findByLabelText(/code sent to the new address/i), GOOD_CODE);
    await user.click(screen.getByRole('button', { name: /confirm the change/i }));
    expect(await screen.findByText(/waiting for the other address/i)).toBeInTheDocument();
  });

  it('says the provider is not available when linking is refused because it is switched off', async () => {
    const authIdentityLink = vi.fn(() => Promise.resolve(fail('provider disabled', { reason: 'provider_disabled', exitCode: 3 })));
    const { user } = await mount({ authIdentityLink });
    await user.click(screen.getByRole('button', { name: /link github/i }));
    expect(await screen.findByText(/linking github is not available right now/i)).toBeInTheDocument();
    expect(screen.queryByText(/something went wrong/i)).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: /link github/i })).toBeEnabled();
  });

  it('says the provider is not available in Portuguese when linking is switched off', async () => {
    vi.spyOn(window.navigator, 'language', 'get').mockReturnValue('pt-BR');
    const authIdentityLink = vi.fn(() => Promise.resolve(fail('provider disabled', { reason: 'provider_disabled', exitCode: 3 })));
    const bridge = fakeBridge({ authCheck: checkReturning(authState()), authIdentityLink });
    installBridge(bridge);
    render(
      <AccountProvider enabled>
        <Profile />
      </AccountProvider>,
    );
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: /vincular github/i }));
    expect(await screen.findByText(/vincular o github não está disponível no momento/i)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /vincular github/i })).toBeEnabled();
  });

  it('links and unlinks providers, and reloads the profile afterwards', async () => {
    const authIdentityLink = vi.fn(() => Promise.resolve(ok({ linked: 'github', identities: [] })));
    const authIdentityUnlink = vi.fn(() => Promise.resolve(ok({ unlinked: 'google' })));
    const { bridge, user } = await mount({ authIdentityLink, authIdentityUnlink });
    await user.click(screen.getByRole('button', { name: /link github/i }));
    expect(authIdentityLink).toHaveBeenCalledWith('github');
    expect(await screen.findByText('GitHub linked.')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /unlink google/i }));
    // The first click only asks; nothing is unlinked until it is confirmed.
    expect(authIdentityUnlink).not.toHaveBeenCalled();
    await user.click(screen.getByRole('button', { name: /click again to unlink google/i }));
    expect(authIdentityUnlink).toHaveBeenCalledWith('google');
    await waitFor(() => expect(vi.mocked(bridge.authProfileGet).mock.calls.length).toBeGreaterThanOrEqual(3));
  });

  it('will not offer to unlink the only sign-in method', async () => {
    await mount({
      authProfileGet: vi.fn(() => Promise.resolve(ok(authProfile({ identities: [{ id: 'g', provider: 'google', email: 'a@b.co' }] })))),
    });
    expect(screen.getByRole('button', { name: /unlink google/i })).toBeDisabled();
  });

  it('explains a refused unlink in generic words', async () => {
    const { user } = await mount({
      authIdentityUnlink: vi.fn(() => Promise.resolve(fail('only way to sign in', { reason: 'last_identity', exitCode: 1 }))),
    });
    await user.click(screen.getByRole('button', { name: /unlink google/i }));
    await user.click(screen.getByRole('button', { name: /click again to unlink google/i }));
    expect(await screen.findByRole('alert')).toHaveTextContent(/only way to sign in, so it cannot be removed/i);
  });

  it('changes the password: policy, both values sent, and the fields are gone afterwards', async () => {
    const authPasswordChange = vi.fn(() => Promise.resolve(ok({ changed: true as const, other_sessions_revoked: true })));
    const { user } = await mount({ authPasswordChange });
    await user.click(screen.getByRole('button', { name: /^change password$/i }));
    await user.type(screen.getByLabelText(/current password/i), 'old-password-1');
    await user.type(screen.getByLabelText(/^new password$/i), 'short');
    await user.click(screen.getByRole('button', { name: /^change password$/i }));
    expect(authPasswordChange).not.toHaveBeenCalled();
    await user.clear(screen.getByLabelText(/^new password$/i));
    await user.type(screen.getByLabelText(/^new password$/i), 'new-password-123');
    await user.click(screen.getByRole('button', { name: /^change password$/i }));
    expect(authPasswordChange).toHaveBeenCalledWith('old-password-1', 'new-password-123');
    expect(await screen.findByText(/other devices were signed out/i)).toBeInTheDocument();
    expect(screen.queryByDisplayValue('new-password-123')).not.toBeInTheDocument();
    expect(screen.queryByDisplayValue('old-password-1')).not.toBeInTheDocument();
  });

  it('a wrong current password reports one generic failure and clears both fields without nagging', async () => {
    const { user } = await mount({
      authPasswordChange: vi.fn(() => Promise.resolve(fail('invalid credentials', { reason: 'invalid_credentials', exitCode: 1 }))),
    });
    await user.click(screen.getByRole('button', { name: /^change password$/i }));
    await user.type(screen.getByLabelText(/current password/i), 'wrong-password-1');
    await user.type(screen.getByLabelText(/^new password$/i), 'new-password-123');
    await user.click(screen.getByRole('button', { name: /^change password$/i }));
    expect(await screen.findByRole('alert')).toHaveTextContent('The email or password is not correct.');
    expect(screen.getByLabelText(/current password/i)).toHaveValue('');
    expect(screen.getAllByRole('alert')).toHaveLength(1);
  });

  it('omits the password section for an account with no password sign-in', async () => {
    await mount({
      authProfileGet: vi.fn(() => Promise.resolve(ok(authProfile({ identities: [{ id: 'g', provider: 'google', email: null }] })))),
    });
    expect(screen.queryByRole('heading', { name: /^password$/i })).not.toBeInTheDocument();
  });

  it('signs out through the CLI and the profile is gone, the gate showing the sign-in next', async () => {
    const authCheck = vi
      .fn()
      .mockResolvedValueOnce(ok(authState()))
      .mockResolvedValue(ok(signedOutState(), { outcome: 'findings' }));
    const authLogout = vi.fn(() => Promise.resolve(ok({ signed_in: false, server_revoked: true })));
    const { user } = await mount({ authCheck, authLogout });
    await user.click(screen.getAllByRole('button', { name: /^sign out$/i })[0]!);
    expect(authLogout).toHaveBeenCalledOnce();
    await waitFor(() => expect(screen.queryByRole('heading', { level: 2, name: 'Ana Souza' })).not.toBeInTheDocument());
  });

  describe('double submit', () => {
    it('change password: a second submit while pending calls once and keeps the typed values until it settles', async () => {
      const pending = deferred<ReturnType<typeof ok<{ changed: true; other_sessions_revoked: boolean }>>>();
      const authPasswordChange = vi.fn(() => pending.promise);
      const { user } = await mount({ authPasswordChange });
      await user.click(screen.getByRole('button', { name: /^change password$/i }));
      await user.type(screen.getByLabelText(/current password/i), 'old-password-1');
      await user.type(screen.getByLabelText(/^new password$/i), 'new-password-123');
      const form = screen.getByLabelText(/^new password$/i).closest('form') as HTMLFormElement;
      fireEvent.submit(form);
      fireEvent.submit(form);
      expect(authPasswordChange).toHaveBeenCalledTimes(1);
      expect(screen.getByDisplayValue('old-password-1')).toBeInTheDocument();
      expect(screen.getByDisplayValue('new-password-123')).toBeInTheDocument();
      pending.resolve(ok({ changed: true as const, other_sessions_revoked: true }));
      expect(await screen.findByText(/other devices were signed out/i)).toBeInTheDocument();
      expect(authPasswordChange).toHaveBeenCalledTimes(1);
      expect(screen.queryByDisplayValue('new-password-123')).not.toBeInTheDocument();
      expect(screen.queryByDisplayValue('old-password-1')).not.toBeInTheDocument();
    });

    it('delete account: a second confirmation while pending calls once and keeps the typed code', async () => {
      const pending = deferred<ReturnType<typeof ok<{ deleted: true }>>>();
      const authDeleteConfirm = vi.fn(() => pending.promise);
      const { user } = await mount({
        authDeleteStart: vi.fn(() => Promise.resolve(ok({ sent: true }))),
        authDeleteConfirm,
        authCheck: vi.fn().mockResolvedValueOnce(ok(authState())).mockResolvedValue(ok(signedOutState(), { outcome: 'findings' })),
      });
      await user.click(screen.getByRole('button', { name: /delete my account/i }));
      await user.type(screen.getByLabelText(/type delete to confirm/i), 'DELETE');
      await user.click(screen.getByRole('button', { name: /send a confirmation code/i }));
      await user.type(await screen.findByLabelText(/confirmation code/i), GOOD_CODE);
      const form = screen.getByLabelText(/confirmation code/i).closest('form') as HTMLFormElement;
      fireEvent.submit(form);
      fireEvent.submit(form);
      await user.click(screen.getByRole('button', { name: /delete account permanently|working/i }));
      expect(authDeleteConfirm).toHaveBeenCalledTimes(1);
      expect(screen.getByDisplayValue(GOOD_CODE)).toBeInTheDocument();
      pending.resolve(ok({ deleted: true as const }));
      await waitFor(() => expect(screen.queryByRole('heading', { level: 2, name: 'Ana Souza' })).not.toBeInTheDocument());
      expect(authDeleteConfirm).toHaveBeenCalledTimes(1);
    });

    it('link: a second click while pending calls once and the working state survives until it settles', async () => {
      const pending = deferred<ReturnType<typeof ok<{ linked: string; identities: never[] }>>>();
      const authIdentityLink = vi.fn(() => pending.promise);
      await mount({ authIdentityLink });
      const button = screen.getByRole('button', { name: /link github/i });
      fireEvent.click(button);
      fireEvent.click(button);
      expect(authIdentityLink).toHaveBeenCalledTimes(1);
      expect(screen.getByRole('button', { name: /link github/i })).toBeDisabled();
      pending.resolve(ok({ linked: 'github', identities: [] }));
      expect(await screen.findByText('GitHub linked.')).toBeInTheDocument();
      expect(authIdentityLink).toHaveBeenCalledTimes(1);
    });

    it('unlink: a second confirming click while pending calls once and the working state survives until it settles', async () => {
      const pending = deferred<ReturnType<typeof ok<{ unlinked: string }>>>();
      const authIdentityUnlink = vi.fn(() => pending.promise);
      const { user } = await mount({ authIdentityUnlink });
      await user.click(screen.getByRole('button', { name: /unlink google/i }));
      const confirm = screen.getByRole('button', { name: /click again to unlink google/i });
      fireEvent.click(confirm);
      fireEvent.click(confirm);
      expect(authIdentityUnlink).toHaveBeenCalledTimes(1);
      expect(authIdentityUnlink).toHaveBeenCalledWith('google');
      expect(screen.getByRole('button', { name: /link github/i })).toBeDisabled();
      pending.resolve(ok({ unlinked: 'google' }));
      await waitFor(() => expect(screen.getByRole('button', { name: /link github/i })).toBeEnabled());
      expect(authIdentityUnlink).toHaveBeenCalledTimes(1);
    });
  });

  describe('delete account', () => {
    it('sends nothing until the confirmation word is typed, then needs the emailed code', async () => {
      const authDeleteStart = vi.fn(() => Promise.resolve(ok({ sent: true })));
      const authDeleteConfirm = vi.fn(() => Promise.resolve(ok({ deleted: true as const })));
      const authCheck = vi
        .fn()
        .mockResolvedValueOnce(ok(authState()))
        .mockResolvedValue(ok(signedOutState(), { outcome: 'findings' }));
      const { user } = await mount({ authDeleteStart, authDeleteConfirm, authCheck });
      await user.click(screen.getByRole('button', { name: /delete my account/i }));
      const send = screen.getByRole('button', { name: /send a confirmation code/i });
      expect(send).toBeDisabled();
      await user.type(screen.getByLabelText(/type delete to confirm/i), 'delet');
      expect(send).toBeDisabled();
      await user.type(screen.getByLabelText(/type delete to confirm/i), 'e');
      expect(send).toBeEnabled();
      await user.click(send);
      expect(authDeleteStart).toHaveBeenCalledOnce();
      expect(authDeleteConfirm).not.toHaveBeenCalled();
      await user.type(await screen.findByLabelText(/confirmation code/i), GOOD_CODE);
      await user.click(screen.getByRole('button', { name: /delete account permanently/i }));
      expect(authDeleteConfirm).toHaveBeenCalledWith(GOOD_CODE);
      await waitFor(() => expect(screen.queryByRole('heading', { level: 2, name: 'Ana Souza' })).not.toBeInTheDocument());
    });

    it('can be cancelled before anything is sent', async () => {
      const authDeleteStart = vi.fn();
      const { user } = await mount({ authDeleteStart });
      await user.click(screen.getByRole('button', { name: /delete my account/i }));
      await user.click(screen.getByRole('button', { name: /^cancel$/i }));
      expect(authDeleteStart).not.toHaveBeenCalled();
      expect(screen.getByRole('button', { name: /delete my account/i })).toBeInTheDocument();
    });

    it('a wrong code reports a generic failure and deletes nothing', async () => {
      const { user } = await mount({
        authDeleteStart: vi.fn(() => Promise.resolve(ok({ sent: true }))),
        authDeleteConfirm: vi.fn(() => Promise.resolve(fail('bad', { reason: 'invalid_code', exitCode: 1 }))),
      });
      await user.click(screen.getByRole('button', { name: /delete my account/i }));
      await user.type(screen.getByLabelText(/type delete to confirm/i), 'DELETE');
      await user.click(screen.getByRole('button', { name: /send a confirmation code/i }));
      await user.type(await screen.findByLabelText(/confirmation code/i), GOOD_CODE);
      await user.click(screen.getByRole('button', { name: /delete account permanently/i }));
      expect(await screen.findByRole('alert')).toHaveTextContent('That code is not valid or has expired.');
      expect(screen.getByRole('heading', { level: 2, name: 'Ana Souza' })).toBeInTheDocument();
    });
  });
});

describe('the shell', () => {
  it('shows the initials in the header and opens the Account page, a screen of its own with a way back', async () => {
    installBridge(fakeBridge());
    const user = userEvent.setup();
    render(<App />);
    const avatar = await screen.findByRole('button', { name: /account: ana souza/i });
    expect(avatar).toHaveTextContent('AS');
    await user.click(avatar);
    expect(await screen.findByRole('heading', { level: 2, name: 'Ana Souza' })).toBeInTheDocument();
    expect(screen.queryByRole('tab', { name: 'Account' })).not.toBeInTheDocument();
    expect(screen.getAllByRole('navigation', { name: 'Back' }).at(-1)).toBeInTheDocument();
    await user.click(accountBack());
    expect(screen.queryByRole('heading', { level: 2, name: 'Ana Souza' })).not.toBeInTheDocument();
    expect(screen.getByRole('tab', { name: 'Projects' })).toBeInTheDocument();
  });

  it('the Account page keeps the tabs mounted underneath: going back returns to the screen it came from', async () => {
    installBridge(fakeBridge());
    const user = userEvent.setup();
    render(<App />);
    await screen.findByRole('tab', { name: 'Projects' });
    await user.click(screen.getByRole('button', { name: 'Menu' }));
    await user.click(await screen.findByRole('menuitem', { name: 'Board' }));
    await user.click(await screen.findByRole('button', { name: /account: ana souza/i }));
    await user.click(await screen.findByRole('button', { name: /back to board/i }));
    await user.click(await screen.findByRole('button', { name: 'Menu' }));
    expect(await screen.findByRole('menuitem', { name: 'Board' })).toHaveAttribute('aria-current', 'page');
  });

  it('opening the Account page focuses its heading, and Back focuses the avatar', async () => {
    installBridge(fakeBridge());
    const user = userEvent.setup();
    render(<App />);
    const avatar = await screen.findByRole('button', { name: /account: ana souza/i });
    await user.click(avatar);
    const heading = await screen.findByRole('heading', { level: 2, name: 'Ana Souza' });
    await waitFor(() => expect(heading).toHaveFocus());
    await user.click(accountBack());
    await waitFor(() => expect(screen.getByRole('button', { name: /account: ana souza/i })).toHaveFocus());
  });

  it.each([
    ['signed out', fakeBridge({ authCheck: checkReturning(signedOutState({ gate_mode: 'enforce' })) })],
    ['blocked', fakeBridge({ authCheck: checkReturning(blockedState('trial_expired', { gate_mode: 'enforce' })) })],
    ['still resolving the CLI', fakeBridge({ resolveCli: vi.fn(() => new Promise<never>(() => undefined)) })],
    ['with no CLI found', fakeBridge({ resolveCli: vi.fn(() => Promise.resolve(cliResolutionNotFound())) })],
  ] as const)('the run center asks the CLI for nothing while the app is %s', async (_name, bridge) => {
    installBridge(bridge);
    render(<App />);
    await waitFor(() => expect(document.querySelector(TOAST_HOST)).not.toBeNull());
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 50));
    });
    expect(screen.queryByRole('tab', { name: 'Projects' })).not.toBeInTheDocument();
    expect(bridge.workflowList).not.toHaveBeenCalled();
    expect(bridge.workflowQueueList).not.toHaveBeenCalled();
    expect(bridge.workflowHistory).not.toHaveBeenCalled();
  });

  it.each([
    ['the CLI is resolving', () => fakeBridge({ resolveCli: vi.fn(() => new Promise<never>(() => undefined)) })],
    ['no CLI is found', () => fakeBridge({ resolveCli: vi.fn(() => Promise.resolve(cliResolutionNotFound())) })],
    ['the account is signed out', () => fakeBridge({ authCheck: checkReturning(signedOutState({ gate_mode: 'enforce' })) })],
    ['the account is blocked', () => fakeBridge({ authCheck: checkReturning(blockedState('banned', { gate_mode: 'enforce' })) })],
    ['the account is entitled', () => fakeBridge()],
  ] as const)('shows exactly one toaster host while %s', async (_name, make) => {
    installBridge(make());
    render(<App />);
    await waitFor(() => expect(document.querySelectorAll(TOAST_HOST).length).toBeGreaterThan(0));
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 50));
    });
    expect(document.querySelectorAll(TOAST_HOST)).toHaveLength(1);
  });

  it('a failed background re-check keeps the entitled view, so the run center keeps its runs', async () => {
    let pushQueue: (entries: readonly WorkflowQueueEntry[]) => void = () => undefined;
    const authCheck = vi
      .fn()
      .mockResolvedValueOnce(ok(authState(), { outcome: 'success' }))
      .mockResolvedValue(fail('boom', { reason: 'not_configured' }));
    installBridge(
      fakeBridge({
        authCheck,
        onWorkflowQueue: vi.fn((listener: (entries: readonly WorkflowQueueEntry[]) => void) => {
          pushQueue = listener;
          return () => undefined;
        }),
      }),
    );
    render(<App />);
    await screen.findByRole('tab', { name: 'Projects' });
    act(() =>
      pushQueue([
        {
          id: 'q1',
          workflow: 'logo-kit',
          projectPath: '/work/acme',
          projectId: 'p1',
          label: 'Logo Kit · a.png',
          provider: 'claude',
          enqueuedAt: Date.now(),
          position: 1,
          state: 'queued',
          blocker: { label: 'Design System · a.png', external: false },
          problem: null,
        },
      ]),
    );
    expect(await screen.findByRole('button', { name: /^Runs:/ })).toBeInTheDocument();
    vi.spyOn(Date, 'now').mockReturnValue(Date.now() + FOCUS_RECHECK_MS + 1);
    window.dispatchEvent(new Event('focus'));
    await waitFor(() => expect(authCheck).toHaveBeenCalledTimes(2));
    expect(screen.queryByRole('heading', { name: /could not be checked/i })).not.toBeInTheDocument();
    expect(screen.getByRole('tab', { name: 'Projects' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /^Runs:/ })).toBeInTheDocument();
  });

  it('the run center mounts and asks the CLI once the account is let through', async () => {
    const authCheck = vi
      .fn()
      .mockResolvedValueOnce(ok(signedOutState({ gate_mode: 'enforce' }), { outcome: 'findings' }))
      .mockResolvedValue(ok(authState({ gate_mode: 'enforce' })));
    const bridge = fakeBridge({
      authCheck,
      authOtpStart: vi.fn(() => Promise.resolve(ok({ sent: true }))),
      authOtpVerify: vi.fn(() => Promise.resolve(ok(authState({ gate_mode: 'enforce' })))),
    });
    installBridge(bridge);
    const user = userEvent.setup();
    render(<App />);
    await user.type(await screen.findByLabelText(/email address/i), 'ana@example.com');
    await user.click(screen.getByRole('button', { name: /send me a code/i }));
    expect(bridge.workflowList).not.toHaveBeenCalled();
    await user.type(await screen.findByLabelText(/^code/i), GOOD_CODE);
    await user.click(screen.getByRole('button', { name: /^sign in$/i }));
    expect(await screen.findByRole('tab', { name: 'Projects' })).toBeInTheDocument();
    await waitFor(() => expect(bridge.workflowList).toHaveBeenCalled());
    await waitFor(() => expect(bridge.workflowQueueList).toHaveBeenCalled());
  });

  it('the Account page does not survive a sign-out: signing in again lands on the tabs', async () => {
    const authCheck = vi
      .fn()
      .mockResolvedValueOnce(ok(authState(), { outcome: 'success' }))
      .mockResolvedValue(ok(signedOutState(), { outcome: 'findings' }));
    installBridge(
      fakeBridge({
        authCheck,
        authLogout: vi.fn(() => Promise.resolve(ok({ signed_in: false, server_revoked: true }))),
        authOtpStart: vi.fn(() => Promise.resolve(ok({ sent: true }))),
        authOtpVerify: vi.fn(() => Promise.resolve(ok(authState()))),
      }),
    );
    const user = userEvent.setup();
    render(<App />);
    await user.click(await screen.findByRole('button', { name: /account: ana souza/i }));
    await user.click(await screen.findByRole('button', { name: /sign out/i }));
    expect(await screen.findByRole('heading', { name: /sign in to dev team agents/i })).toBeInTheDocument();
    await user.type(screen.getByLabelText(/email address/i), 'ana@example.com');
    await user.click(screen.getByRole('button', { name: /send me a code/i }));
    await user.type(await screen.findByLabelText(/^code/i), GOOD_CODE);
    await user.click(screen.getByRole('button', { name: /^sign in$/i }));
    expect(await screen.findByRole('tab', { name: 'Projects' })).toBeInTheDocument();
    // The Account page is gone; its heading is what names it (the Board's own way back stays mounted).
    expect(screen.queryByRole('heading', { level: 2, name: 'Ana Souza' })).not.toBeInTheDocument();
  });

  it('shows no notification bell and no account button before the account is entitled', async () => {
    installBridge(fakeBridge({ resolveCli: vi.fn(() => Promise.resolve(cliResolutionNotFound())) }));
    render(<App />);
    expect(await screen.findByText(/no devteam cli on this host/i)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /^notifications/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /account|sign in/i })).not.toBeInTheDocument();
  });

  it('a failed re-check after a profile edit keeps the app mounted', async () => {
    const authCheck = vi
      .fn()
      .mockResolvedValueOnce(ok(authState(), { outcome: 'success' }))
      .mockResolvedValue(fail('boom', { reason: 'not_configured' }));
    installBridge(fakeBridge({ authCheck, authProfileUpdate: vi.fn((name: string) => Promise.resolve(ok({ display_name: name }))) }));
    const user = userEvent.setup();
    render(<App />);
    await user.click(await screen.findByRole('button', { name: /account: ana souza/i }));
    await user.click(await screen.findByRole('button', { name: /edit display name/i }));
    await user.type(screen.getByLabelText(/display name/i), 'x');
    await user.click(screen.getByRole('button', { name: /save name/i }));
    expect(await screen.findByText('Name saved.')).toBeInTheDocument();
    await waitFor(() => expect(authCheck).toHaveBeenCalledTimes(2));
    expect(screen.queryByRole('heading', { name: /could not be checked/i })).not.toBeInTheDocument();
    await user.click(accountBack());
    expect(screen.getByRole('tab', { name: 'Projects' })).toBeInTheDocument();
  });

  it('a deep link lands on the notification settings group, which holds both switches', async () => {
    installBridge(fakeBridge());
    const scrollIntoView = vi.fn();
    Element.prototype.scrollIntoView = scrollIntoView;
    render(
      <AccountProvider enabled>
        <Profile group="account-prefs" />
      </AccountProvider>,
    );
    expect(await screen.findByRole('switch', { name: /start at login/i })).toBeInTheDocument();
    expect(screen.getByRole('switch', { name: /pause system notifications/i })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /notifications and startup/i })).toBeInTheDocument();
    await waitFor(() => expect(scrollIntoView).toHaveBeenCalled());
    expect(scrollIntoView.mock.contexts.some((el: unknown) => (el as HTMLElement).id === 'account-prefs')).toBe(true);
  });

  it('with the check failing in warn mode the app is not shown: the blocked screen, with no header', async () => {
    installBridge(fakeBridge({ authCheck: vi.fn(() => Promise.resolve(fail('boom', { reason: 'not_configured' }))) }));
    render(<App />);
    expect(await screen.findByRole('heading', { name: /could not be checked/i })).toBeInTheDocument();
    expect(screen.queryByRole('tab', { name: 'Projects' })).not.toBeInTheDocument();
    expect(screen.queryByRole('banner')).not.toBeInTheDocument();
  });

  it('shows only the sign-in screen, no tabs, when the gate enforces and the account is signed out', async () => {
    installBridge(fakeBridge({ authCheck: checkReturning(signedOutState({ gate_mode: 'enforce' })) }));
    render(<App />);
    expect(await screen.findByRole('heading', { name: /sign in to dev team agents/i })).toBeInTheDocument();
    expect(screen.queryByRole('tab', { name: 'Projects' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Menu' })).not.toBeInTheDocument();
  });

  it('asks the CLI nothing about the account while no CLI was found', async () => {
    const authCheck = vi.fn(() => Promise.resolve(ok(authState())));
    installBridge(fakeBridge({ authCheck, resolveCli: vi.fn(() => Promise.resolve({ found: false as const, rejected: [], searchedCount: 0, searchedBySource: [], remedy: [] })) }));
    render(<App />);
    await screen.findByText(/no devteam cli on this host/i);
    expect(authCheck).not.toHaveBeenCalled();
  });
});

describe('review follow-ups', () => {
  it('asks again when the window regains focus, at most once a minute', async () => {
    const authCheck = checkReturning(authState());
    mountGate(fakeBridge({ authCheck }));
    await screen.findByText('the app itself');
    expect(authCheck).toHaveBeenCalledTimes(1);
    window.dispatchEvent(new Event('focus'));
    expect(authCheck).toHaveBeenCalledTimes(1);
    const later = Date.now() + FOCUS_RECHECK_MS + 1;
    vi.spyOn(Date, 'now').mockReturnValue(later);
    window.dispatchEvent(new Event('focus'));
    await waitFor(() => expect(authCheck).toHaveBeenCalledTimes(2));
  });

  it('offers a neutral Account button when the check failed', async () => {
    installBridge(fakeBridge({ authCheck: vi.fn(() => Promise.resolve(fail('timeout', { reason: 'unreachable' }))) }));
    render(
      <AccountProvider enabled>
        <AccountMenu onOpen={vi.fn()} />
      </AccountProvider>,
    );
    expect(await screen.findByRole('button', { name: /^account$/i })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /sign in/i })).not.toBeInTheDocument();
  });

  it('a second click landing before the re-render neither calls the browser sign-in again nor clears the waiting line', () => {
    const pending = deferred<ReturnType<typeof ok<AuthState>>>();
    const bridge = fakeBridge({ authLoginOAuth: vi.fn(() => pending.promise) });
    installBridge(bridge);
    render(<SignIn onSignedIn={vi.fn()} />);
    const button = screen.getByRole('button', { name: /continue with google/i });
    act(() => {
      button.click();
      button.click();
    });
    expect(bridge.authLoginOAuth).toHaveBeenCalledTimes(1);
    expect(screen.getByRole('status')).toHaveTextContent(/finish signing in in your browser/i);
    pending.resolve(fail('cancelled', { reason: 'oauth_failed', exitCode: 1 }));
  });

  it('lets the person give up on a browser sign-in', async () => {
    const pending = deferred<ReturnType<typeof ok<AuthState>>>();
    const bridge = fakeBridge({ authLoginOAuth: vi.fn(() => pending.promise) });
    installBridge(bridge);
    render(<SignIn onSignedIn={vi.fn()} />);
    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: /continue with google/i }));
    await user.click(screen.getByRole('button', { name: /^cancel$/i }));
    expect(bridge.authCancelOAuth).toHaveBeenCalledOnce();
    pending.resolve(fail('cancelled', { reason: 'oauth_failed', exitCode: 1 }));
  });

  it('sends the deletion code when Enter is pressed on the confirmation word', async () => {
    const authDeleteStart = vi.fn(() => Promise.resolve(ok({ sent: true })));
    const bridge = fakeBridge({ authCheck: checkReturning(authState()), authDeleteStart, authProfileGet: vi.fn(() => Promise.resolve(ok(authProfile()))) });
    installBridge(bridge);
    render(
      <AccountProvider enabled>
        <Profile />
      </AccountProvider>,
    );
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: /delete my account/i }));
    await user.type(screen.getByLabelText(/type delete to confirm/i), 'delete{Enter}');
    await waitFor(() => expect(authDeleteStart).toHaveBeenCalledOnce());
  });
});

