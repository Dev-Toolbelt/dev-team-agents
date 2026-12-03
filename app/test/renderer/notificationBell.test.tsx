// @vitest-environment jsdom
/**
 * The header's bell. It mirrors a feed the main process owns — these tests pin what it
 * shows, what opening it tells the main process, and that it names projects rather than
 * printing their ids.
 */
import './setup.js';
import '@testing-library/jest-dom/vitest';

import { cleanup, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { NotificationBell } from '../../src/renderer/NotificationBell.js';
import type { NotificationFeed } from '../../src/shared/api.js';
import { appNotification, fakeBridge, installBridge, notificationFeed } from './support.js';

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

function renderBell(feed: NotificationFeed, overrides: Parameters<typeof fakeBridge>[0] = {}) {
  const bridge = fakeBridge({
    notificationFeed: vi.fn(() => Promise.resolve(feed)),
    markNotificationsRead: vi.fn(() => Promise.resolve({ ...feed, unread: 0 })),
    ...overrides,
  });
  installBridge(bridge);
  const onOpenProject = vi.fn();
  const onIntent = vi.fn();
  const onOpenSettings = vi.fn();
  render(<NotificationBell onOpenProject={onOpenProject} onIntent={onIntent} onOpenSettings={onOpenSettings} />);
  return { bridge, onOpenProject, onIntent, onOpenSettings };
}

describe('NotificationBell', () => {
  it('announces the unread count in its accessible name', async () => {
    renderBell(notificationFeed({ items: [appNotification()], unread: 1 }));
    expect(await screen.findByRole('button', { name: 'Notifications, 1 new' })).toBeInTheDocument();
  });

  it('opening it marks the list read and shows each item by project name, never by id', async () => {
    const user = userEvent.setup();
    const { bridge } = renderBell(
      notificationFeed({ items: [appNotification({ projectId: 'c0ffee-uuid', projectName: 'Storefront' })], unread: 1 }),
    );
    await user.click(await screen.findByRole('button', { name: /notifications, 1 new/i }));
    const panel = await screen.findByRole('dialog', { name: 'Notifications' });
    expect(within(panel).getByText('Storefront')).toBeInTheDocument();
    expect(within(panel).queryByText(/c0ffee-uuid/)).not.toBeInTheDocument();
    expect(bridge.markNotificationsRead).toHaveBeenCalled();
  });

  it('says the level in words, not only by icon colour', async () => {
    const user = userEvent.setup();
    renderBell(notificationFeed({ items: [appNotification({ level: 'critical' })] }));
    await user.click(await screen.findByRole('button', { name: 'Notifications' }));
    expect(await screen.findByText(/Critical:/)).toBeInTheDocument();
  });

  it('presents an available update as news of its own, not as a plain info', async () => {
    const user = userEvent.setup();
    renderBell(notificationFeed({ items: [appNotification({ level: 'info', code: 'update.available' })] }));
    await user.click(await screen.findByRole('button', { name: 'Notifications' }));
    expect(await screen.findByText(/Update available:/)).toBeInTheDocument();
    expect(screen.queryByText(/Info:/)).not.toBeInTheDocument();
  });

  it('clicking an item opens its project', async () => {
    const user = userEvent.setup();
    const { onOpenProject } = renderBell(notificationFeed({ items: [appNotification({ projectId: 'proj-7' })] }));
    await user.click(await screen.findByRole('button', { name: 'Notifications' }));
    await user.click(await screen.findByRole('button', { name: /Storefront/ }));
    expect(onOpenProject).toHaveBeenCalledWith('proj-7');
  });

  it('an update notice is shown under the app name and a click asks for the update banner', async () => {
    const user = userEvent.setup();
    const { onOpenProject, onIntent } = renderBell(
      notificationFeed({ items: [appNotification({ level: 'info', code: 'update.available', projectName: 'Storefront' })] }),
    );
    await user.click(await screen.findByRole('button', { name: 'Notifications' }));
    const panel = await screen.findByRole('dialog', { name: 'Notifications' });
    expect(within(panel).queryByText('Storefront')).not.toBeInTheDocument();
    await user.click(within(panel).getByRole('button', { name: /Dev Team Agents/ }));
    expect(onIntent).toHaveBeenCalledWith({ kind: 'update' });
    expect(onOpenProject).not.toHaveBeenCalled();
  });

  it('a click on health_check.never asks for that project\'s health check', async () => {
    const user = userEvent.setup();
    const { onOpenProject, onIntent } = renderBell(
      notificationFeed({ items: [appNotification({ code: 'health_check.never', projectId: 'proj-3' })] }),
    );
    await user.click(await screen.findByRole('button', { name: 'Notifications' }));
    await user.click(await screen.findByRole('button', { name: /Storefront/ }));
    expect(onIntent).toHaveBeenCalledWith({ kind: 'health-check', projectId: 'proj-3' });
    expect(onOpenProject).not.toHaveBeenCalled();
  });

  it('points to the notification settings in the Account screen and no longer holds the switches', async () => {
    const user = userEvent.setup();
    const { onOpenSettings } = renderBell(notificationFeed());
    await user.click(await screen.findByRole('button', { name: 'Notifications' }));
    expect(screen.queryByRole('switch')).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /notification settings/i }));
    expect(onOpenSettings).toHaveBeenCalledOnce();
    expect(screen.queryByRole('button', { name: /notification settings/i })).not.toBeInTheDocument();
  });
});
