// @vitest-environment jsdom
/**
 * The provider's picture on the account screens (initials as the fallback), when it is loaded,
 * and the header's menu button, now left of the logo.
 */
import './setup.js';
import '@testing-library/jest-dom/vitest';

import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { App } from '../../src/renderer/App.js';
import { AccountMenu } from '../../src/renderer/account/AccountMenu.js';
import { AccountProvider } from '../../src/renderer/account/AccountContext.js';
import { Profile } from '../../src/renderer/account/Profile.js';
import { Avatar } from '../../src/renderer/account/support.js';
import type { AuthAvatarImage, DevteamBridge } from '../../src/shared/api.js';
import {
  authState,
  blockedState,
  cliResolutionNotFound,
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

describe('the header account button', () => {
  function mountMenu(overrides: Partial<DevteamBridge>) {
    installBridge(fakeBridge(overrides));
    render(
      <AccountProvider enabled>
        <AccountMenu onOpen={vi.fn()} />
      </AccountProvider>,
    );
  }

  it('shows the picture once it arrives, with the same accessible name', async () => {
    mountMenu(withAvatar(picture()));
    const button = await screen.findByRole('button', { name: /account: ana souza/i });
    await waitFor(() => expect(button.querySelector('img')).toHaveAttribute('src', PICTURE));
  });

  it('shows the initials while there is no picture, and when the picture never loads', async () => {
    mountMenu({ authAvatar: vi.fn(() => Promise.reject(new Error('gone'))) });
    const button = await screen.findByRole('button', { name: /account: ana souza/i });
    expect(button).toHaveTextContent('AS');
    expect(button.querySelector('img')).toBeNull();
  });
});

describe('the profile picture', () => {
  async function mountProfile(image: AuthAvatarImage, extra: Partial<DevteamBridge> = {}) {
    installBridge(fakeBridge(withAvatar(image, extra)));
    render(
      <AccountProvider enabled>
        <Profile />
      </AccountProvider>,
    );
    await screen.findByRole('heading', { level: 2, name: 'Ana Souza' });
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

describe('the header menu button', () => {
  it('is left of the logo, in the no-drag row, and is the first stop of the Tab order', async () => {
    installBridge(fakeBridge());
    const user = userEvent.setup();
    render(<App />);
    const menu = await screen.findByRole('button', { name: 'Menu' });
    const logo = screen.getByRole('heading', { level: 1 });
    expect(menu.compareDocumentPosition(logo) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(menu.closest('.no-drag')).not.toBeNull();
    expect(menu.closest('.no-drag')).toBe(logo.closest('.no-drag'));
    await user.tab();
    expect(menu).toHaveFocus();
  });

  it('opens its list aligned to the left edge of the button', async () => {
    installBridge(fakeBridge());
    const user = userEvent.setup();
    render(<App />);
    await user.click(await screen.findByRole('button', { name: 'Menu' }));
    expect(await screen.findByRole('menu')).toHaveAttribute('data-align', 'start');
  });

  it('keeps its slot, empty, when there is no menu, so the logo does not move', async () => {
    installBridge(fakeBridge({ resolveCli: vi.fn(() => Promise.resolve(cliResolutionNotFound())) }));
    render(<App />);
    expect(await screen.findByText(/no devteam cli on this host/i)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Menu' })).not.toBeInTheDocument();
    const slot = document.querySelector('[data-slot="nav-menu-slot"]');
    expect(slot).not.toBeNull();
    expect(slot?.className).toContain('size-9');
    expect(slot?.childElementCount).toBe(0);
  });
});
