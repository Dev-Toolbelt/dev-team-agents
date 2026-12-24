// @vitest-environment jsdom
/**
 * The provider's picture on the account screens (initials as the fallback) and when it is loaded.
 */
import './setup.js';
import '@testing-library/jest-dom/vitest';

import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { AccountProvider } from '../../src/renderer/account/AccountContext.js';
import { Profile } from '../../src/renderer/account/Profile.js';
import { Avatar } from '../../src/renderer/account/support.js';
import type { AuthAvatarImage, DevteamBridge } from '../../src/shared/api.js';
import {
  authState,
  blockedState,
  deferred,
  fakeBridge,
  installBridge,
  ok,
  signedOutState,
} from './support.js';

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

// A 1x1 PNG: the renderer never decodes it in these tests, it only needs a `data:` URL.
const PICTURE = 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==';
const OTHER_PICTURE = `${PICTURE.slice(0, -8)}AAAAAAAA`;

const picture = (source: AuthAvatarImage['source'] = 'google', src: string | null = PICTURE): AuthAvatarImage => ({ src, source });
const withAvatar = (image: AuthAvatarImage, extra: Partial<DevteamBridge> = {}): Partial<DevteamBridge> => ({
  authAvatar: vi.fn(() => Promise.resolve(image)),
  ...extra,
});

describe('Avatar', () => {
  it('shows the picture when it has one and initials when it does not', () => {
    const { container, rerender } = render(<Avatar initials="AS" src={PICTURE} />);
    expect(container.querySelector('img')).toHaveAttribute('src', PICTURE);
    expect(screen.queryByText('AS')).not.toBeInTheDocument();
    rerender(<Avatar initials="AS" />);
    expect(container.querySelector('img')).toBeNull();
    expect(screen.getByText('AS')).toBeInTheDocument();
    rerender(<Avatar initials="AS" src={null} />);
    expect(screen.getByText('AS')).toBeInTheDocument();
  });

  it('is decorative: the picture has no alternative text and is hidden from assistive tech', () => {
    const { container } = render(<Avatar initials="AS" src={PICTURE} />);
    expect(container.querySelector('img')).toHaveAttribute('alt', '');
    expect(container.firstElementChild).toHaveAttribute('aria-hidden', 'true');
  });

  it('falls back to the initials when the picture fails to load, and tries a new one', () => {
    const onImageError = vi.fn();
    const { container, rerender } = render(<Avatar initials="AS" src={PICTURE} onImageError={onImageError} />);
    fireEvent.error(container.querySelector('img') as HTMLImageElement);
    expect(onImageError).toHaveBeenCalledOnce();
    expect(container.querySelector('img')).toBeNull();
    expect(screen.getByText('AS')).toBeInTheDocument();
    rerender(<Avatar initials="AS" src={OTHER_PICTURE} onImageError={onImageError} />);
    expect(container.querySelector('img')).toHaveAttribute('src', OTHER_PICTURE);
  });
});

describe('the profile picture', () => {
  it('shows the initials while there is no picture, and when the picture never loads', async () => {
    installBridge(fakeBridge({ authAvatar: vi.fn(() => Promise.reject(new Error('gone'))) }));
    render(
      <AccountProvider enabled>
        <Profile />
      </AccountProvider>,
    );
    await screen.findByRole('heading', { level: 3, name: 'Ana Souza' });
    expect(screen.getByText('AS')).toBeInTheDocument();
    expect(document.querySelector('header img')).toBeNull();
  });

  async function mountProfile(image: AuthAvatarImage, extra: Partial<DevteamBridge> = {}) {
    installBridge(fakeBridge(withAvatar(image, extra)));
    render(
      <AccountProvider enabled>
        <Profile />
      </AccountProvider>,
    );
    await screen.findByRole('heading', { level: 3, name: 'Ana Souza' });
  }

  it.each(['google', 'github'] as const)('shows the %s picture in the profile header', async (source) => {
    await mountProfile(picture(source));
    await waitFor(() => expect(document.querySelector('header img')).toHaveAttribute('src', PICTURE));
  });

  it('shows the initials when there is no picture', async () => {
    await mountProfile({ src: null, source: 'initials' });
    expect(screen.getByText('AS')).toBeInTheDocument();
    expect(document.querySelector('header img')).toBeNull();
  });

  it('falls back to the initials when the picture fails to load', async () => {
    await mountProfile(picture('google'));
    await waitFor(() => expect(document.querySelector('header img')).not.toBeNull());
    fireEvent.error(document.querySelector('header img') as HTMLImageElement);
    expect(screen.getByText('AS')).toBeInTheDocument();
    expect(document.querySelector('header img')).toBeNull();
  });

  it('asks for the picture again after a link and after an unlink', async () => {
    const authAvatar = vi.fn(() => Promise.resolve(picture()));
    const authIdentityLink = vi.fn(() => Promise.resolve(ok({ linked: 'github', identities: [] })));
    const authIdentityUnlink = vi.fn(() => Promise.resolve(ok({ unlinked: 'google' })));
    await mountProfile(picture(), { authAvatar, authIdentityLink, authIdentityUnlink });
    const user = userEvent.setup();
    await waitFor(() => expect(authAvatar).toHaveBeenCalledTimes(1));
    await user.click(screen.getByRole('button', { name: /link github/i }));
    await waitFor(() => expect(authAvatar).toHaveBeenCalledTimes(2));
    await user.click(screen.getByRole('button', { name: /unlink google/i }));
    await user.click(screen.getByRole('button', { name: /click again to unlink google/i }));
    await waitFor(() => expect(authAvatar).toHaveBeenCalledTimes(3));
  });

  it('asks for the picture again after a profile change', async () => {
    const authAvatar = vi.fn(() => Promise.resolve(picture()));
    const authProfileUpdate = vi.fn((name: string) => Promise.resolve(ok({ display_name: name })));
    await mountProfile(picture(), { authAvatar, authProfileUpdate });
    const user = userEvent.setup();
    await waitFor(() => expect(authAvatar).toHaveBeenCalledTimes(1));
    await user.click(screen.getByRole('button', { name: /edit display name/i }));
    await user.type(screen.getByLabelText(/display name/i), 'x');
    await user.click(screen.getByRole('button', { name: /save name/i }));
    await waitFor(() => expect(authAvatar).toHaveBeenCalledTimes(2));
  });
});

describe('when the picture is asked for', () => {
  function mountProvider(overrides: Partial<DevteamBridge>) {
    const bridge = fakeBridge(overrides);
    installBridge(bridge);
    render(
      <AccountProvider enabled>
        <p>content</p>
      </AccountProvider>,
    );
    return bridge;
  }

  it('is not while the gate is still deciding, and is once the account is entitled', async () => {
    const pending = deferred<ReturnType<typeof ok<ReturnType<typeof authState>>>>();
    const bridge = mountProvider({ authCheck: vi.fn(() => pending.promise) });
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(bridge.authAvatar).not.toHaveBeenCalled();
    pending.resolve(ok(authState(), { outcome: 'success' }));
    await waitFor(() => expect(bridge.authAvatar).toHaveBeenCalledTimes(1));
  });

  it.each([
    ['signed out', signedOutState()],
    ['blocked', blockedState('banned')],
  ])('is never asked for while %s', async (_name, state) => {
    const bridge = mountProvider({ authCheck: vi.fn(() => Promise.resolve(ok(state, { outcome: 'findings' }))) });
    await waitFor(() => expect(bridge.authCheck).toHaveBeenCalled());
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(bridge.authAvatar).not.toHaveBeenCalled();
  });

  it('is never asked for when the first check fails', async () => {
    const bridge = mountProvider({ authCheck: vi.fn(() => Promise.reject(new Error('ipc down'))) });
    await waitFor(() => expect(bridge.authCheck).toHaveBeenCalled());
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(bridge.authAvatar).not.toHaveBeenCalled();
  });
});
