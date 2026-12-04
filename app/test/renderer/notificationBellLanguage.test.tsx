// @vitest-environment jsdom
/**
 * The bell shows a notification's text by its code through `notificationText(item, useT())`, and an open
 * bell follows a language change (S6, S7). A code with no catalog entry keeps the message as received.
 */
import './setup.js';
import '@testing-library/jest-dom/vitest';

import { act, cleanup, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import type * as I18n from '../../src/shared/i18n/index.js';

vi.mock('../../src/shared/i18n/index.js', async (orig) => ({
  ...(await orig<typeof I18n>()),
  APP_LANGUAGE_ENABLED: true,
}));

import { NotificationBell } from '../../src/renderer/NotificationBell.js';
import { LanguageProvider } from '../../src/renderer/i18n/LanguageProvider.js';
import type { AppLanguageState } from '../../src/shared/api.js';
import { appNotification, fakeBridge, installBridge, notificationFeed } from './support.js';

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const lang = (resolved: 'en' | 'pt-BR'): AppLanguageState => ({
  choice: resolved === 'en' ? 'auto' : 'pt-BR', resolved, systemLanguage: resolved, regionalLocale: resolved, enabled: true,
});

const NEVER_EN = 'The health check has never been run on this project! Click here to run it.';
const NEVER_PT = 'O health check nunca foi executado neste projeto! Clique aqui para executá-lo.';
const OTHER = 'Context window approaching its limit (≈57%).';

async function open(initial: AppLanguageState) {
  const feed = notificationFeed({
    items: [
      appNotification({ id: 'a', code: 'health_check.never', level: 'info', message: NEVER_EN }),
      appNotification({ id: 'b', code: 'context.warning', message: OTHER }),
    ],
    unread: 2,
  });
  installBridge(fakeBridge({
    notificationFeed: vi.fn(() => Promise.resolve(feed)),
    markNotificationsRead: vi.fn(() => Promise.resolve({ ...feed, unread: 0 })),
  }));
  let emit: (s: AppLanguageState) => void = () => undefined;
  render(
    <LanguageProvider initial={initial} subscribe={(l) => { emit = l; return () => undefined; }}>
      <NotificationBell onOpenProject={vi.fn()} onIntent={vi.fn()} onOpenSettings={vi.fn()} />
    </LanguageProvider>,
  );
  await userEvent.setup().click(await screen.findByRole('button', { name: /notifications/i }));
  return (s: AppLanguageState) => act(() => emit(s));
}

describe('notification bell texts [spec:app-native-surfaces-translation#S6]', () => {
  it('under pt-BR translates a code with an entry and keeps the other message as received', async () => {
    await open(lang('pt-BR'));
    expect(await screen.findByText(NEVER_PT)).toBeVisible();
    expect(screen.getByText(OTHER)).toBeVisible();
    expect(screen.queryByText(NEVER_EN)).not.toBeInTheDocument();
  });

  it('under English shows the received messages', async () => {
    await open(lang('en'));
    expect(await screen.findByText(NEVER_EN)).toBeVisible();
    expect(screen.getByText(OTHER)).toBeVisible();
  });
});

describe('notification bell language change [spec:app-native-surfaces-translation#S7]', () => {
  it('re-renders an open bell in the new language without touching untranslated messages', async () => {
    const change = await open(lang('en'));
    expect(await screen.findByText(NEVER_EN)).toBeVisible();
    change(lang('pt-BR'));
    expect(await screen.findByText(NEVER_PT)).toBeVisible();
    expect(screen.getByText(OTHER)).toBeVisible();
    change(lang('en'));
    expect(await screen.findByText(NEVER_EN)).toBeVisible();
  });
});
