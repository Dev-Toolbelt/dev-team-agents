// @vitest-environment jsdom
/**
 * The redesigned account screens: identity chips, one-row-at-a-time editing, focus return,
 * flash messages, the delete steps, the brand panel, the code boxes and the section nav.
 */
import './setup.js';
import '@testing-library/jest-dom/vitest';

import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { AccountProvider } from '../../src/renderer/account/AccountContext.js';
import { AccountGate } from '../../src/renderer/account/AccountGate.js';
import { CodeInput } from '../../src/renderer/account/CodeInput.js';
import { trialDaysLeft } from '../../src/renderer/account/IdentityHeader.js';
import { Profile } from '../../src/renderer/account/Profile.js';
import { ProfileNav } from '../../src/renderer/account/ProfileNav.js';
import { SignIn } from '../../src/renderer/account/SignIn.js';
import { ShellInfoProvider } from '../../src/renderer/account/ShellInfo.js';
import { currentTranslator } from '../../src/renderer/account/strings.js';
import { authProfile, authState, blockedState, buildInfo, cliResolutionFound, deferred, fail, fakeBridge, installBridge, ok, signedOutState } from './support.js';
import type { AuthProfile, AuthState, DevteamBridge } from '../../src/shared/api.js';

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  cleanup();
  vi.restoreAllMocks();
});

const DAY = 86_400;
const nowSec = () => Math.floor(Date.now() / 1000);
const trial = (endsAt: number): AuthState =>
  authState({ entitlement: { status: 'trial', reason: null, features: [], trial_ends_at: endsAt, expires_at: null } });
const check = (state: AuthState) => vi.fn(() => Promise.resolve(ok(state, { outcome: state.entitled ? 'success' : 'findings' })));

async function mountProfile(overrides: Partial<DevteamBridge> = {}, state: AuthState = authState(), advanceTimers = false) {
  const bridge = fakeBridge({ authCheck: check(state), ...overrides });
  installBridge(bridge);
  render(
    <AccountProvider enabled>
      <Profile />
    </AccountProvider>,
  );
  await screen.findByRole('button', { name: /edit display name/i });
  const user = advanceTimers ? userEvent.setup({ advanceTimers: vi.advanceTimersByTime }) : userEvent.setup();
  return { bridge, user };
}

const withProfile = (profile: Partial<AuthProfile>): Partial<DevteamBridge> => ({
  authProfileGet: vi.fn(() => Promise.resolve(ok(authProfile(profile)))),
});

describe('identity chips', () => {
  it('counts the trial days left, plural', async () => {
    await mountProfile({}, trial(nowSec() + 3 * DAY + 3600));
    expect(screen.getByText('3 days left')).toBeInTheDocument();
  });

  it('says "1 day left" in the singular', async () => {
    await mountProfile({}, trial(nowSec() + DAY + 3600));
    expect(screen.getByText('1 day left')).toBeInTheDocument();
  });

  it('says the trial ends today when less than 24 hours remain', async () => {
    expect(trialDaysLeft(nowSec() + DAY - 3600)).toBe(0);
    await mountProfile({}, trial(nowSec() + DAY - 3600));
    expect(screen.getByText('Trial ends today')).toBeInTheDocument();
  });

  it('says the trial ended, not "ends today", once the end has passed', async () => {
    await mountProfile({}, trial(nowSec() - 10));
    expect(screen.getByText('Trial ended')).toBeInTheDocument();
    expect(screen.queryByText('Trial ends today')).not.toBeInTheDocument();
  });

  it('shows "Verified online" only when online_ok is true', async () => {
    await mountProfile({}, authState({ online_ok: true }));
    expect(screen.getByText('Verified online')).toBeInTheDocument();
    cleanup();
    await mountProfile({}, authState({ online_ok: false }));
    expect(screen.queryByText('Verified online')).not.toBeInTheDocument();
  });

  it.each([
    ['google', 'Account created with Google'],
    ['github', 'Account created with GitHub'],
    ['email', 'Account created with email'],
  ])('says the account was created with %s', async (method, text) => {
    await mountProfile(withProfile({ signup_method: method }));
    expect(await screen.findByText(text)).toBeInTheDocument();
  });
});

describe('setting rows', () => {
  it('opens one row at a time, closing a clean one at once', async () => {
    const { user } = await mountProfile();
    await user.click(screen.getByRole('button', { name: /edit display name/i }));
    expect(screen.getByLabelText(/display name/i)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /change email/i }));
    expect(screen.getByLabelText(/new email address/i)).toBeInTheDocument();
    expect(screen.queryByLabelText(/^display name$/i)).not.toBeInTheDocument();
    expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument();
  });

  it('asks inline before displacing a row with a typed draft; Discard switches', async () => {
    const { user } = await mountProfile();
    await user.click(screen.getByRole('button', { name: /edit display name/i }));
    await user.type(screen.getByLabelText(/display name/i), 'x');
    await user.click(screen.getByRole('button', { name: /change email/i }));
    const ask = screen.getByRole('alertdialog');
    expect(ask).toHaveTextContent(/discard what you started typing/i);
    expect(screen.queryByLabelText(/new email address/i)).not.toBeInTheDocument();
    await user.click(within(ask).getByRole('button', { name: /^discard$/i }));
    expect(await screen.findByLabelText(/new email address/i)).toBeInTheDocument();
    expect(screen.queryByLabelText(/^display name$/i)).not.toBeInTheDocument();
    expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument();
  });

  it('Keep editing leaves the draft where it was', async () => {
    const { user } = await mountProfile();
    await user.click(screen.getByRole('button', { name: /edit display name/i }));
    await user.type(screen.getByLabelText(/display name/i), 'Z');
    await user.click(screen.getByRole('button', { name: /change email/i }));
    await user.click(within(screen.getByRole('alertdialog')).getByRole('button', { name: /keep editing/i }));
    expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument();
    expect(screen.getByLabelText(/display name/i)).toHaveValue('Ana SouzaZ');
    expect(screen.queryByLabelText(/new email address/i)).not.toBeInTheDocument();
  });

  it('leaves the focus on the new form when another row displaces the open one', async () => {
    const { user } = await mountProfile();
    await user.click(screen.getByRole('button', { name: /edit display name/i }));
    await user.click(screen.getByRole('button', { name: /change email/i }));
    expect(await screen.findByLabelText(/new email address/i)).toHaveFocus();
    expect(screen.getByRole('button', { name: /edit display name/i })).not.toHaveFocus();
  });

  it('a row with a call in flight cannot be displaced, and its success still lands', async () => {
    const pending = deferred<ReturnType<typeof ok<{ display_name: string }>>>();
    const authProfileUpdate = vi.fn(() => pending.promise);
    const { user } = await mountProfile({ authProfileUpdate });
    await user.click(screen.getByRole('button', { name: /edit display name/i }));
    await user.type(screen.getByLabelText(/display name/i), 'x');
    await user.click(screen.getByRole('button', { name: /save name/i }));
    await user.click(screen.getByRole('button', { name: /change email/i }));
    expect(screen.queryByLabelText(/new email address/i)).not.toBeInTheDocument();
    expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument();
    expect(screen.getByLabelText(/display name/i)).toBeInTheDocument();
    await act(() => {
      pending.resolve(ok({ display_name: 'Ana Souzax' }));
      return Promise.resolve();
    });
    expect(await screen.findByText('Name saved.')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /change email/i }));
    expect(await screen.findByLabelText(/new email address/i)).toBeInTheDocument();
  });

  it('focuses the first field on open and returns focus to the trigger on Cancel, without calling the bridge', async () => {
    const authProfileUpdate = vi.fn(() => Promise.resolve(ok({ display_name: 'x' })));
    const { user } = await mountProfile({ authProfileUpdate });
    const trigger = screen.getByRole('button', { name: /edit display name/i });
    await user.click(trigger);
    expect(screen.getByLabelText(/display name/i)).toHaveFocus();
    await user.click(screen.getByRole('button', { name: /^cancel$/i }));
    expect(screen.queryByLabelText(/^display name$/i)).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: /edit display name/i })).toHaveFocus();
    expect(authProfileUpdate).not.toHaveBeenCalled();
  });
});

describe('flash messages', () => {
  it('"Name saved." disappears after 4 seconds', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const { user } = await mountProfile({ authProfileUpdate: vi.fn((name: string) => Promise.resolve(ok({ display_name: name }))) }, authState(), true);
    await user.click(screen.getByRole('button', { name: /edit display name/i }));
    await user.type(screen.getByLabelText(/display name/i), '!');
    await user.click(screen.getByRole('button', { name: /save name/i }));
    expect(await screen.findByText('Name saved.')).toBeInTheDocument();
    act(() => void vi.advanceTimersByTime(3000));
    expect(screen.getByText('Name saved.')).toBeInTheDocument();
    act(() => void vi.advanceTimersByTime(1100));
    expect(screen.queryByText('Name saved.')).not.toBeInTheDocument();
  });

  it('"Email changed." disappears after 4 seconds', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const { user } = await mountProfile(
      {
        authEmailChangeStart: vi.fn(() => Promise.resolve(ok({ sent: true }))),
        authEmailChangeConfirm: vi.fn(() => Promise.resolve(ok({ confirmed: true, email: 'n@example.com' }))),
      },
      authState(),
      true,
    );
    await user.click(screen.getByRole('button', { name: /change email/i }));
    await user.type(screen.getByLabelText(/new email address/i), 'n@example.com');
    await user.click(screen.getByRole('button', { name: /send me a code/i }));
    await user.type(await screen.findByLabelText(/code sent to the new address/i), '12345678');
    await user.click(screen.getByRole('button', { name: /confirm the change/i }));
    expect(await screen.findByText('Email changed.')).toBeInTheDocument();
    act(() => void vi.advanceTimersByTime(4100));
    expect(screen.queryByText('Email changed.')).not.toBeInTheDocument();
  });

  it('the "waiting for the other address" note stays past 4 seconds', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const { user } = await mountProfile(
      {
        authEmailChangeStart: vi.fn(() => Promise.resolve(ok({ sent: true }))),
        authEmailChangeConfirm: vi.fn(() => Promise.resolve(ok({ confirmed: false, email: 'ana.souza@example.com' }))),
      },
      authState(),
      true,
    );
    await user.click(screen.getByRole('button', { name: /change email/i }));
    await user.type(screen.getByLabelText(/new email address/i), 'n@example.com');
    await user.click(screen.getByRole('button', { name: /send me a code/i }));
    await user.type(await screen.findByLabelText(/code sent to the new address/i), '12345678');
    await user.click(screen.getByRole('button', { name: /confirm the change/i }));
    expect(await screen.findByText(/waiting for the other address/i)).toBeInTheDocument();
    act(() => void vi.advanceTimersByTime(10_000));
    expect(screen.getByText(/waiting for the other address/i)).toBeInTheDocument();
  });
});

describe('password notice lifetime', () => {
  async function changePassword(revoked: boolean) {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const { user } = await mountProfile(
      { authPasswordChange: vi.fn(() => Promise.resolve(ok({ changed: true as const, other_sessions_revoked: revoked }))) },
      authState(),
      true,
    );
    await user.click(screen.getByRole('button', { name: /^change password$/i }));
    await user.type(screen.getByLabelText(/current password/i), 'old-password-1');
    await user.type(screen.getByLabelText(/^new password$/i), 'new-password-123');
    await user.click(screen.getByRole('button', { name: /^change password$/i }));
  }

  it('the success notice shows, then expires after 4 seconds', async () => {
    await changePassword(true);
    expect(await screen.findByText(/other devices were signed out/i)).toBeInTheDocument();
    act(() => void vi.advanceTimersByTime(3000));
    expect(screen.getByText(/other devices were signed out/i)).toBeInTheDocument();
    act(() => void vi.advanceTimersByTime(1100));
    expect(screen.queryByText(/other devices were signed out/i)).not.toBeInTheDocument();
  });

  it('the partial-success warning stays after 4 seconds, because the person must act', async () => {
    await changePassword(false);
    expect(await screen.findByText(/could not be signed out/i)).toBeInTheDocument();
    act(() => void vi.advanceTimersByTime(10_000));
    expect(screen.getByText(/could not be signed out/i)).toBeInTheDocument();
  });
});

describe('a row with a call in flight', () => {
  it('on failure keeps its form and error, frees the lock, and lets another row open', async () => {
    const pending = deferred<ReturnType<typeof ok<{ display_name: string }>>>();
    const { user } = await mountProfile({ authProfileUpdate: vi.fn(() => pending.promise) });
    await user.click(screen.getByRole('button', { name: /edit display name/i }));
    await user.type(screen.getByLabelText(/^display name$/i), '!');
    await user.click(screen.getByRole('button', { name: /save name/i }));
    expect(screen.getByRole('button', { name: /save name/i })).toBeDisabled();

    await user.click(screen.getByRole('button', { name: /change email/i }));
    expect(screen.queryByLabelText(/new email address/i)).not.toBeInTheDocument();
    expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument();
    expect(screen.getByLabelText(/^display name$/i)).toBeInTheDocument();

    await act(async () => {
      pending.reject(new Error('ipc down'));
      await Promise.resolve();
    });
    expect(await screen.findByRole('alert')).toBeInTheDocument();
    expect(screen.getByLabelText(/^display name$/i)).toHaveValue('Ana Souza!');
    expect(screen.getByRole('button', { name: /save name/i })).toBeEnabled();

    await user.click(screen.getByRole('button', { name: /change email/i }));
    expect(await screen.findByRole('alertdialog')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /^discard$/i }));
    expect(await screen.findByLabelText(/new email address/i)).toBeInTheDocument();
  });

  it('disables Discard in the displacement dialog while the open row is saving', async () => {
    const pending = deferred<ReturnType<typeof ok<{ display_name: string }>>>();
    const { user } = await mountProfile({ authProfileUpdate: vi.fn(() => pending.promise) });
    await user.click(screen.getByRole('button', { name: /edit display name/i }));
    await user.type(screen.getByLabelText(/^display name$/i), '!');
    await user.click(screen.getByRole('button', { name: /change email/i }));
    const ask = screen.getByRole('alertdialog');
    expect(within(ask).getByRole('button', { name: /^discard$/i })).toBeEnabled();

    await user.click(screen.getByRole('button', { name: /save name/i }));
    expect(within(ask).getByRole('button', { name: /^discard$/i })).toBeDisabled();
    expect(within(ask).getByRole('button', { name: /keep editing/i })).toBeEnabled();
    await user.click(within(ask).getByRole('button', { name: /^discard$/i }));
    expect(screen.queryByLabelText(/new email address/i)).not.toBeInTheDocument();
    pending.resolve(ok({ display_name: 'Ana Souza!' }));
  });
});

describe('delete steps and provider rows', () => {
  it('marks the current delete step with aria-current as the form advances', async () => {
    const { user } = await mountProfile({ authDeleteStart: vi.fn(() => Promise.resolve(ok({ sent: true }))) });
    await user.click(screen.getByRole('button', { name: /delete my account/i }));
    const steps = screen.getByRole('list', { name: /steps to delete the account/i });
    const current = () => within(steps).getAllByRole('listitem').map((item) => item.getAttribute('aria-current'));
    expect(current()).toEqual(['step', null, null]);
    await user.type(screen.getByLabelText(/type delete to confirm/i), 'delete');
    expect(current()).toEqual([null, 'step', null]);
    await user.click(screen.getByRole('button', { name: /send a confirmation code/i }));
    await user.type(await screen.findByLabelText(/confirmation code/i), '12345678');
    expect(current()).toEqual([null, null, 'step']);
  });

  it('offers "Link GitHub" and "Link Google" for providers the account does not have', async () => {
    await mountProfile(withProfile({ identities: [{ id: 'i-1', provider: 'email', email: 'a@b.co' }] }));
    expect(await screen.findByRole('button', { name: 'Link GitHub' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Link Google' })).toBeInTheDocument();
    expect(screen.getAllByText('Not linked').length).toBe(2);
  });
});

describe('profile load failure', () => {
  it('keeps the header and the danger zone, with a retry', async () => {
    const { bridge, user } = (() => {
      const bridge = fakeBridge({ authCheck: check(authState()), authProfileGet: vi.fn(() => Promise.resolve(fail('boom', { reason: 'unreachable' }))) });
      installBridge(bridge);
      render(
        <AccountProvider enabled>
          <Profile />
        </AccountProvider>,
      );
      return { bridge, user: userEvent.setup() };
    })();
    expect(await screen.findByText(/your profile could not be loaded/i)).toBeInTheDocument();
    expect(screen.getByRole('heading', { level: 3, name: 'Ana Souza' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /delete my account/i })).toBeInTheDocument();
    expect(screen.getByRole('heading', { level: 3, name: /danger zone/i })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /edit display name/i })).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /retry|try again/i }));
    expect(vi.mocked(bridge.authProfileGet).mock.calls.length).toBeGreaterThanOrEqual(2);
  });
});

describe('brand panel, provider marks and Blocked', () => {
  it('shows the logo with the product name and hides the waves from assistive tech', () => {
    installBridge(fakeBridge());
    const { container } = render(<SignIn onSignedIn={vi.fn()} />);
    expect(screen.getByRole('img', { name: 'Dev Team Agents' })).toBeInTheDocument();
    const waves = container.querySelectorAll('svg.account-wave');
    expect(waves.length).toBe(3);
    for (const wave of waves) expect(wave.closest('[aria-hidden="true"]')).not.toBeNull();
  });

  it('draws a decorative provider mark in each provider button, each its own image', () => {
    installBridge(fakeBridge());
    render(<SignIn onSignedIn={vi.fn()} />);
    const sources = ['google', 'github'].map((name) => {
      const button = screen.getByRole('button', { name: new RegExp(`continue with ${name}`, 'i') });
      const mark = button.querySelector('img');
      expect(mark).not.toBeNull();
      expect(mark).toHaveAttribute('aria-hidden', 'true');
      expect(mark?.getAttribute('src')).toBeTruthy();
      return mark?.getAttribute('src');
    });
    expect(new Set(sources).size).toBe(2);
  });

  it('renders the blocked screen inside the brand shell', async () => {
    installBridge(fakeBridge({ authCheck: check(blockedState('trial_expired', { gate_mode: 'enforce' })) }));
    render(
      <AccountProvider enabled>
        <AccountGate>
          <p>the app itself</p>
        </AccountGate>
      </AccountProvider>,
    );
    expect(await screen.findByRole('heading', { name: /your trial has ended/i })).toBeInTheDocument();
    expect(screen.getByRole('img', { name: 'Dev Team Agents' })).toBeInTheDocument();
  });

  it('has no warn banner: a signed-out person in warn mode gets the sign-in shell alone', async () => {
    installBridge(fakeBridge({ authCheck: check(signedOutState()) }));
    render(
      <AccountProvider enabled>
        <AccountGate>
          <p>the app itself</p>
        </AccountGate>
      </AccountProvider>,
    );
    expect(await screen.findByRole('heading', { name: /sign in to dev team agents/i })).toBeInTheDocument();
    expect(screen.queryByText('the app itself')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /dismiss/i })).not.toBeInTheDocument();
    expect(screen.queryByText(/you are not signed in/i)).not.toBeInTheDocument();
  });

  it('the locked layout has no app header, tabs or footer, and shows the app and harness versions', async () => {
    installBridge(fakeBridge({ authCheck: check(signedOutState()) }));
    render(
      <AccountProvider enabled>
        <ShellInfoProvider build={buildInfo({ appVersion: '0.9.0' })} resolution={cliResolutionFound()}>
          <AccountGate>
            <p>the app itself</p>
          </AccountGate>
        </ShellInfoProvider>
      </AccountProvider>,
    );
    await screen.findByRole('heading', { name: /sign in to dev team agents/i });
    expect(screen.queryByRole('banner')).not.toBeInTheDocument();
    expect(screen.queryByRole('contentinfo')).not.toBeInTheDocument();
    expect(screen.queryByRole('navigation', { name: 'Sections' })).not.toBeInTheDocument();
    expect(screen.queryByRole('tab', { name: 'All projects' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /notifications/i })).not.toBeInTheDocument();
    expect(screen.getAllByText(/app 0\.9\.0 beta · harness 2\.48\.0/).length).toBeGreaterThan(0);
  });
});

describe('CodeInput', () => {
  function Harness({ onChange }: { onChange: (value: string) => void }) {
    return <HarnessInner onChange={onChange} />;
  }
  function HarnessInner({ onChange }: { onChange: (value: string) => void }) {
    const [value, setValue] = useStateShim('');
    return (
      <CodeInput
        id="c"
        label="Code"
        help="help"
        value={value}
        onChange={(next) => {
          setValue(next);
          onChange(next);
        }}
        problem={null}
        disabled={false}
        t={currentTranslator()}
      />
    );
  }

  it('mirrors typed digits in the boxes', async () => {
    const { container } = render(<Harness onChange={vi.fn()} />);
    await userEvent.setup().type(screen.getByLabelText('Code'), '123');
    const boxes = container.querySelectorAll('[aria-hidden="true"] > span');
    expect(boxes.length).toBe(8);
    expect(Array.from(boxes).map((box) => box.textContent).join('')).toBe('123');
  });

  it('hands a grouped paste on whole', () => {
    const onChange = vi.fn();
    render(<Harness onChange={onChange} />);
    fireEvent.change(screen.getByLabelText('Code'), { target: { value: '1234 5678' } });
    expect(onChange).toHaveBeenCalledWith('1234 5678');
  });
});

describe('ProfileNav', () => {
  const items = [
    { id: 'a', label: 'Alpha' },
    { id: 'b', label: 'Beta' },
  ];

  it('is a labelled navigation and works without IntersectionObserver', async () => {
    vi.stubGlobal('IntersectionObserver', undefined);
    render(<ProfileNav label="Account sections" items={items} />);
    const nav = screen.getByRole('navigation', { name: 'Account sections' });
    expect(within(nav).getByRole('link', { name: 'Alpha' })).toHaveAttribute('aria-current', 'location');
    await userEvent.setup().click(within(nav).getByRole('link', { name: 'Beta' }));
    expect(within(nav).getByRole('link', { name: 'Beta' })).toHaveAttribute('aria-current', 'location');
  });
});

describe('Portuguese', () => {
  it('renders the new profile strings in pt-BR', async () => {
    vi.spyOn(window.navigator, 'language', 'get').mockReturnValue('pt-BR');
    installBridge(fakeBridge({ authCheck: check(trial(nowSec() + DAY + 3600)) }));
    render(
      <AccountProvider enabled>
        <Profile />
      </AccountProvider>,
    );
    expect(await screen.findByText('Falta 1 dia')).toBeInTheDocument();
    expect(screen.getByRole('navigation', { name: 'Seções da conta' })).toBeInTheDocument();
    expect(screen.getByText('Zona de perigo', { selector: 'h3' })).toBeInTheDocument();
  });
});

import { useState as useStateShim } from 'react';
