// @vitest-environment jsdom
/**
 * The bell's own labels (trigger, dialog, heading, empty state, level words, status chips, relative
 * times, settings link) follow the interface language. Notification texts are TASK-017's and untouched.
 */
import './setup.js';
import '@testing-library/jest-dom/vitest';

import { cleanup, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import type * as I18n from '../../src/shared/i18n/index.js';

vi.mock('../../src/shared/i18n/index.js', async (orig) => ({
  ...(await orig<typeof I18n>()),
  APP_LANGUAGE_ENABLED: true,
}));

import { NotificationBell } from '../../src/renderer/NotificationBell.js';
import { LanguageProvider } from '../../src/renderer/i18n/LanguageProvider.js';
import type { AppLanguageState, NotificationFeed } from '../../src/shared/api.js';
import { appNotification, fakeBridge, installBridge, notificationFeed } from './support.js';

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const lang = (resolved: 'en' | 'pt-BR'): AppLanguageState => ({
  choice: resolved === 'en' ? 'auto' : 'pt-BR', resolved, systemLanguage: resolved, regionalLocale: resolved, enabled: true,
});

const nowSeconds = () => Math.floor(Date.now() / 1000);

function mount(resolved: 'en' | 'pt-BR', feed: NotificationFeed) {
  installBridge(fakeBridge({
    notificationFeed: vi.fn(() => Promise.resolve(feed)),
    markNotificationsRead: vi.fn(() => Promise.resolve({ ...feed, unread: 0 })),
  }));
  render(
    <LanguageProvider initial={lang(resolved)} subscribe={() => () => undefined}>
      <NotificationBell onOpenProject={vi.fn()} onIntent={vi.fn()} onOpenSettings={vi.fn()} />
    </LanguageProvider>,
  );
}

async function openBell(name: string | RegExp) {
  await userEvent.setup().click(await screen.findByRole('button', { name }));
}

describe('bell trigger label [spec:app-interface-translation#S8]', () => {
  it('under pt-BR is announced in Portuguese for unread, paused and idle', async () => {
    mount('pt-BR', notificationFeed({ unread: 2, items: [appNotification()] }));
    expect(await screen.findByRole('button', { name: 'Notificações, 2 novas' })).toBeInTheDocument();
    cleanup();
    mount('pt-BR', notificationFeed({ paused: true }));
    expect(await screen.findByRole('button', { name: 'Notificações, pausadas' })).toBeInTheDocument();
    cleanup();
    mount('pt-BR', notificationFeed());
    expect(await screen.findByRole('button', { name: 'Notificações' })).toBeInTheDocument();
  });

  it('under English is identical to today', async () => {
    mount('en', notificationFeed({ unread: 2, items: [appNotification()] }));
    expect(await screen.findByRole('button', { name: 'Notifications, 2 new' })).toBeInTheDocument();
    cleanup();
    mount('en', notificationFeed({ paused: true }));
    expect(await screen.findByRole('button', { name: 'Notifications, paused' })).toBeInTheDocument();
  });
});

describe('bell popover [spec:app-interface-translation#S8]', () => {
  it('under pt-BR translates the dialog name, heading, empty state, status chip and settings link', async () => {
    mount('pt-BR', notificationFeed({ status: 'live' }));
    await openBell('Notificações');
    const panel = await screen.findByRole('dialog', { name: 'Notificações' });
    expect(within(panel).getByRole('heading', { name: 'Notificações' })).toBeVisible();
    expect(within(panel).getByText(
      'Nada por aqui ainda. Os avisos das suas sessões de agente aparecem aqui e como notificações do sistema.',
    )).toBeVisible();
    expect(within(panel).getByText('ao vivo')).toBeVisible();
    expect(within(panel).getByRole('button', { name: 'Configurações de notificações' })).toBeVisible();
    expect(within(panel).queryByText(/Nothing yet|Notification settings/)).not.toBeInTheDocument();
  });

  it('under pt-BR translates the other status chips', async () => {
    for (const [status, word] of [['unavailable', 'desligado'], ['retrying', 'reconectando'], ['starting', 'iniciando']] as const) {
      mount('pt-BR', notificationFeed({ status }));
      await openBell('Notificações');
      expect(await screen.findByText(word)).toBeVisible();
      cleanup();
    }
  });

  it('under English keeps today\'s labels', async () => {
    mount('en', notificationFeed({ status: 'live' }));
    await openBell('Notifications');
    const panel = await screen.findByRole('dialog', { name: 'Notifications' });
    expect(within(panel).getByText(/Nothing yet\. Notices from your agent sessions/)).toBeVisible();
    expect(within(panel).getByText('live')).toBeVisible();
    expect(within(panel).getByRole('button', { name: 'Notification settings' })).toBeVisible();
  });

  it('under pt-BR says the level word and relative time in Portuguese while the message stays as received [spec:app-interface-translation#S9]', async () => {
    const message = 'Context window approaching its limit (≈57%).';
    mount('pt-BR', notificationFeed({
      unread: 3,
      items: [
        appNotification({ id: 'a', level: 'critical', code: 'context.critical', message, ts: nowSeconds() - 5 * 60 }),
        appNotification({ id: 'b', level: 'warning', code: 'context.warning', message, ts: nowSeconds() - 3 * 3600 }),
        appNotification({ id: 'c', level: 'info', code: 'update.available', message: 'Update 9.9.9 is available.', ts: nowSeconds() - 10 }),
      ],
    }));
    await openBell(/Notificações/);
    const panel = await screen.findByRole('dialog', { name: 'Notificações' });
    expect(within(panel).getByText('Crítico:')).toBeInTheDocument();
    expect(within(panel).getByText('Aviso:')).toBeInTheDocument();
    expect(within(panel).getByText('Atualização disponível:')).toBeInTheDocument();
    expect(within(panel).getByText('5 min atrás')).toBeInTheDocument();
    expect(within(panel).getByText('3 h atrás')).toBeInTheDocument();
    expect(within(panel).getByText('agora há pouco')).toBeInTheDocument();
    expect(within(panel).getAllByText(message).length).toBe(2);
  });
});

describe('bell catalog and baseline [spec:app-interface-translation#S10]', () => {
  it('has a non-empty Portuguese text for every bell key', async () => {
    const shell = await import('../../src/shared/i18n/shell.js');
    const keys = Object.keys(shell.en).filter((k) => k.startsWith('bell.'));
    expect(keys.length).toBeGreaterThan(0);
    for (const key of keys) {
      expect((shell.ptBR as Record<string, string>)[key]?.trim(), key).toBeTruthy();
    }
  });

  it('no longer lists NotificationBell.tsx in the shell baseline entry while the other shell paths remain', async () => {
    const { readFileSync } = await import('node:fs');
    const path = await import('node:path');
    const baseline = JSON.parse(readFileSync(path.join(import.meta.dirname, '..', '..', 'i18n-baseline.json'), 'utf8')) as {
      areas: Record<string, string[]>;
    };
    expect(baseline.areas.shell).not.toContain('src/renderer/NotificationBell.tsx');
    expect(baseline.areas.shell).toContain('src/renderer/App.tsx');
  });
});
