/**
 * Launch lock and catalog hygiene for notification text (app-language-setting S12, S5).
 * While the lock is on nothing changes for the user: the message the hook wrote, in the user's
 * conversation language, is shown as received. With the lock off the catalog text applies.
 */
import { describe, expect, it, vi } from 'vitest';

import type * as I18n from '../../src/shared/i18n/index.js';

const lock = vi.hoisted(() => ({ enabled: false }));

vi.mock('../../src/shared/i18n/index.js', async (orig) => {
  const actual = await orig<typeof I18n>();
  return {
    ...actual,
    get APP_LANGUAGE_ENABLED() {
      return lock.enabled;
    },
  };
});

import { createTranslator } from '../../src/shared/i18n/index.js';
import * as notification from '../../src/shared/i18n/notification.js';
import { notificationText } from '../../src/shared/notificationText.js';
import { trayMenuTemplate } from '../../src/main/menuTemplates.js';

const pt = createTranslator('pt-BR');
const SPANISH = 'El health check nunca se ha ejecutado en este proyecto.';
const record = { code: 'health_check.never', message: SPANISH, level: 'info', projectName: 'Acme' } as const;

describe('launch lock [spec:app-language-setting#S12]', () => {
  it('shows the message as received for a known code while the lock is on', () => {
    lock.enabled = false;
    expect(notificationText(record, pt)).toBe(SPANISH);
  });

  it('shows the same message in the tray list while the lock is on', () => {
    lock.enabled = false;
    type Item = { label?: string; submenu?: Item[] };
    const feed = { items: [{ id: '1', projectId: 'p1', ...record }], unread: 1, paused: false } as never;
    const handlers = { appName: 'App', onOpen: vi.fn(), onOpenProject: vi.fn(), onPause: vi.fn(), onQuit: vi.fn() };
    const menu = trayMenuTemplate(pt, feed, handlers) as Item[];
    const labels = menu.find((m) => m.submenu !== undefined)!.submenu!.map((i) => i.label);
    expect(labels[0]).toBe('Acme: ' + SPANISH);
  });

  it('shows the catalog text once the lock is off', () => {
    lock.enabled = true;
    expect(notificationText(record, pt)).toBe(notification.ptBR['notification.health_check.never']);
  });

  it('falls back to the message when the catalog text is empty', () => {
    lock.enabled = true;
    const empty = (() => '') as never;
    expect(notificationText(record, empty)).toBe(SPANISH);
  });
});

describe('notification catalog entries [spec:app-native-surfaces-translation#S5]', () => {
  const ALLOWED = ['projectName', 'level'];
  const placeholders = (text: string): string[] => [...text.matchAll(/\{(\w+)\}/g)].map((m) => m[1]!);

  it.each(Object.keys(notification.en))('%s is non-empty in both languages and uses only projectName and level', (key) => {
    const en = (notification.en as Record<string, string>)[key]!;
    const ptText = (notification.ptBR as Record<string, string>)[key]!;
    expect(en.trim()).not.toBe('');
    expect(ptText.trim()).not.toBe('');
    for (const name of [...placeholders(en), ...placeholders(ptText)]) expect(ALLOWED).toContain(name);
  });
});
