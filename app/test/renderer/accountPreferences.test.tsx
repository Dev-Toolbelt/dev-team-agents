// @vitest-environment jsdom
/**
 * The two settings that moved from the bell into the Account screen: suspending the native
 * notifications and starting the app at login. Same behaviors the bell's tests pinned.
 */
import './setup.js';
import '@testing-library/jest-dom/vitest';

import { cleanup, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { NotificationPrefs } from '../../src/renderer/account/NotificationPrefs.js';
import { EditingProvider } from '../../src/renderer/account/SettingRow.js';
import { currentTranslator } from '../../src/renderer/account/strings.js';
import { backgroundSettings, fakeBridge, installBridge, notificationFeed } from './support.js';

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

function mountPrefs(overrides: Parameters<typeof fakeBridge>[0] = {}) {
  const bridge = fakeBridge({ notificationFeed: vi.fn(() => Promise.resolve(notificationFeed())), ...overrides });
  installBridge(bridge);
  render(
    <EditingProvider>
      <NotificationPrefs t={currentTranslator()} />
    </EditingProvider>,
  );
  return { bridge, user: userEvent.setup() };
}

describe('notification and startup settings', () => {
  it('shows the login item as the OS reports it, including a registration macOS refused', async () => {
    mountPrefs({
      backgroundSettings: vi.fn(() =>
        Promise.resolve(
          backgroundSettings({
            openAtLogin: true,
            loginItemStatus: 'not-registered',
            detail: 'macOS did not register it. This build is not signed.',
          }),
        ),
      ),
    });
    expect(await screen.findByRole('switch', { name: /start at login/i })).toBeChecked();
    expect(screen.getByText(/did not register it/)).toBeInTheDocument();
  });

  it('disables the login switch on a development build, and says why', async () => {
    mountPrefs({
      backgroundSettings: vi.fn(() =>
        Promise.resolve(backgroundSettings({ loginItemStatus: 'unsupported', detail: 'A development build runs the stock Electron binary.' })),
      ),
    });
    expect(await screen.findByRole('switch', { name: /start at login/i })).toBeDisabled();
    expect(screen.getByText(/development build runs the stock/i)).toBeInTheDocument();
  });

  it('suspending notifications goes to the main process', async () => {
    const { bridge, user } = mountPrefs();
    const toggle = await screen.findByRole('switch', { name: /pause system notifications/i });
    await user.click(toggle);
    expect(bridge.setNotificationsPaused).toHaveBeenCalledWith(true);
  });

  it('keeps the switch where it was when the change is refused', async () => {
    const { user } = mountPrefs({ setNotificationsPaused: vi.fn(() => Promise.reject(new Error('refused'))) });
    const toggle = await screen.findByRole('switch', { name: /pause system notifications/i });
    await user.click(toggle);
    expect(toggle).not.toBeChecked();
    expect(await screen.findByText('refused')).toBeInTheDocument();
  });

  it('shows a refused login-item change, keeps the previous state, and leaves no unhandled rejection', async () => {
    const unhandled = vi.fn();
    process.on('unhandledRejection', unhandled);
    const { bridge, user } = mountPrefs({
      backgroundSettings: vi.fn(() => Promise.resolve(backgroundSettings({ openAtLogin: false }))),
      setOpenAtLogin: vi.fn(() => Promise.reject(new Error('settings.json is corrupt'))),
    });
    await user.click(await screen.findByRole('switch', { name: /start at login/i }));
    expect(await screen.findByText(/settings\.json is corrupt/)).toBeInTheDocument();
    expect(bridge.setOpenAtLogin).toHaveBeenCalledWith(true);
    expect(screen.getByRole('switch', { name: /start at login/i })).not.toBeChecked();
    await new Promise((resolve) => setTimeout(resolve, 0));
    process.off('unhandledRejection', unhandled);
    expect(unhandled).not.toHaveBeenCalled();
  });

  it('says so when the login setting cannot be read, and survives failing reads', async () => {
    mountPrefs({
      notificationFeed: vi.fn(() => Promise.reject(new Error('untrusted sender'))),
      backgroundSettings: vi.fn(() => Promise.reject(new Error('untrusted sender'))),
    });
    expect(await screen.findByText(/could not read the start-at-login setting/i)).toBeInTheDocument();
    expect(screen.getByRole('switch', { name: /pause system notifications/i })).not.toBeChecked();
  });
});
