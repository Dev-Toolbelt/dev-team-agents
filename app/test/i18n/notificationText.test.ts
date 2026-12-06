/**
 * A notification's text is chosen by its code: translated when the catalog has an entry for the code
 * (its fields build the whole text), exactly as received otherwise (S5, S6, S7; amended S5/S6).
 * Contract: docs/specs/app-native-surfaces-translation-contract.md step 4.
 *
 * Seams pinned here (new):
 * - `src/shared/notificationText.ts` exports `notificationText(item: { code, message, level?, projectName? }, t)`:
 *   the catalog text of key `notification.<code>` when the catalog defines it, else `item.message` untouched.
 *   It never returns the translator's missing-text placeholder.
 * - `NotificationCenterDeps.translate?: () => Translate` (English when omitted), read when a banner or a bell
 *   status detail is built; the banner body and the critical line of a summary banner use `notificationText`.
 * - `NotificationCenter.refreshLanguage()` rebuilds the status detail in the current language and emits the
 *   feed through `onFeedChange` (what the language-change callback in `src/main/index.ts` calls).
 * - `trayMenuTemplate` labels each recent item with `notificationText(item, t)`.
 * - The renderer bell shows `notificationText(item, useT())` (see test/renderer/notificationBellLanguage.test.tsx).
 */
import { readFileSync } from 'node:fs';
import { join, resolve } from 'node:path';

import { describe, expect, it, vi } from 'vitest';

import type * as I18n from '../../src/shared/i18n/index.js';

vi.mock('../../src/shared/i18n/index.js', async (orig) => ({
  ...(await orig<typeof I18n>()),
  APP_LANGUAGE_ENABLED: true,
}));

import { createTranslator } from '../../src/shared/i18n/index.js';
import { notificationText } from '../../src/shared/notificationText.js';
import { trayMenuTemplate } from '../../src/main/menuTemplates.js';
import { NotificationCenter, type NativeNotice, type NotificationCenterDeps } from '../../src/main/notifications.js';
import type { QueuedNotification } from '../../src/shared/api.js';
import type { WatchEvent } from '../../src/cli/operations.js';

const ROOT = resolve(__dirname, '../..');
const en = createTranslator('en');
const pt = createTranslator('pt-BR');

const NEVER_EN = 'The health check has never been run on this project! Click here to run it.';
const NEVER_PT = 'O health check nunca foi executado neste projeto! Clique aqui para executá-lo.';
const UNTRANSLATED = 'Context window approaching its limit (≈57%).';

const known = { code: 'health_check.never', message: NEVER_EN, level: 'info', projectName: 'Acme' } as const;
const unknown = { code: 'context.warning', message: UNTRANSLATED, level: 'warning', projectName: 'Acme' } as const;

describe('notificationText [spec:app-native-surfaces-translation#S5]', () => {
  it('translates a code that has a catalog entry', () => {
    expect(notificationText(known, pt)).toBe(NEVER_PT);
    expect(notificationText({ ...known, code: 'layout.upgrade_available', message: 'x' }, pt)).toMatch(/^Este projeto ainda guarda/);
  });

  it('gives the English catalog text under English, which equals what the hook sent', () => {
    expect(notificationText(known, en)).toBe(NEVER_EN);
  });

  it('shows the message exactly as received for a code with no entry, in any language', () => {
    expect(notificationText(unknown, pt)).toBe(UNTRANSLATED);
    expect(notificationText(unknown, en)).toBe(UNTRANSLATED);
  });

  it('shows the message as received when the record has no code at all', () => {
    expect(notificationText({ message: 'Build is green' }, pt)).toBe('Build is green');
  });
});

describe('tray recent list [spec:app-native-surfaces-translation#S6]', () => {
  const handlers = () => ({ appName: 'Dev Team Agents', onOpen: vi.fn(), onOpenProject: vi.fn(), onPause: vi.fn(), onQuit: vi.fn() });
  const feed = (items: unknown[]) => ({ items, unread: items.length, paused: false }) as never;
  type Item = { label?: string; submenu?: Item[] };
  const recent = (t: typeof en, items: unknown[]) => {
    const menu = trayMenuTemplate(t, feed(items), handlers()) as Item[];
    return menu.find((m) => m.submenu !== undefined)!.submenu!.map((i) => i.label);
  };
  const withIds = (n: unknown) => ({ id: '1', projectId: 'p1', ...(n as object) });

  it('translates an item whose code has an entry and leaves the others as received', () => {
    const labels = recent(pt, [withIds(known), withIds(unknown)]);
    expect(labels[0]).toContain('Acme: O health check nunca foi executado');
    expect(labels[1]).toBe('Acme: ' + UNTRANSLATED);
  });

  it('English is today\'s text', () => {
    expect(recent(en, [withIds(known)])[0]).toContain('Acme: The health check has never been run');
  });
});

function queued(id: string, overrides: Partial<QueuedNotification> = {}): QueuedNotification {
  return { id, level: 'warning', code: 'c', message: 'message ' + id, ts: 1790000000, projectId: 'p1', sessionId: 's', expiresAt: 0, seen: false, ...overrides };
}

type Handlers = Parameters<NotificationCenterDeps['startStream']>[0];

function build(translate?: NotificationCenterDeps['translate'], startStream?: NotificationCenterDeps['startStream']) {
  const handlersSeen: Handlers[] = [];
  const shown: NativeNotice[] = [];
  const feeds: { detail: string | null }[] = [];
  const timers: { fn: () => void; ms: number }[] = [];
  const deps: NotificationCenterDeps = {
    startStream: startStream ?? ((h) => { handlersSeen.push(h); return Promise.resolve({ stop: vi.fn(), pid: 1 }); }),
    ack: () => Promise.resolve(),
    projectName: () => Promise.resolve('Acme'),
    nativeSupported: () => true,
    showNative: (n) => shown.push(n),
    openProject: vi.fn(), openIntent: vi.fn(), showApp: vi.fn(),
    onFeedChange: (f) => feeds.push({ detail: f.detail }),
    setTimer: (fn, ms) => { timers.push({ fn, ms }); return timers.length; },
    clearTimer: () => undefined,
    ...(translate === undefined ? {} : { translate }),
  };
  const center = new NotificationCenter(deps);
  const emit = (e: WatchEvent) => handlersSeen[handlersSeen.length - 1]!.onEvent(e);
  const exitOnce = () => handlersSeen[handlersSeen.length - 1]!.onEnd({ kind: 'exited', code: 1, signal: null, stderr: '' });
  const flush = () => new Promise((r) => setTimeout(r, 0));
  return { center, shown, feeds, emit, exitOnce, flush };
}

describe('system notice [spec:app-native-surfaces-translation#S5]', () => {
  it('shows the translated text of a code with an entry and the received message otherwise', async () => {
    const h = build(() => pt);
    await h.center.start();
    h.emit({ event: 'ready', projects: 1 });
    h.emit({ event: 'notification', notification: queued('1', { code: 'health_check.never', message: NEVER_EN, level: 'info' }) });
    h.emit({ event: 'notification', notification: queued('2', { code: 'context.warning', message: UNTRANSLATED }) });
    await h.flush();
    expect(h.shown.map((n) => n.body).sort()).toEqual([NEVER_PT, UNTRANSLATED].sort());
  });

  it('keeps the received message under English, as today', async () => {
    const h = build();
    await h.center.start();
    h.emit({ event: 'ready', projects: 1 });
    h.emit({ event: 'notification', notification: queued('1', { code: 'health_check.never', message: NEVER_EN }) });
    await h.flush();
    expect(h.shown[0]!.body).toBe(NEVER_EN);
  });

  it('reads the language when the banner is built, so a change applies to the next one', async () => {
    let current = en;
    const h = build(() => current);
    await h.center.start();
    h.emit({ event: 'ready', projects: 1 });
    h.emit({ event: 'notification', notification: queued('1', { code: 'health_check.never', message: NEVER_EN }) });
    await h.flush();
    current = pt;
    h.emit({ event: 'notification', notification: queued('2', { code: 'health_check.never', message: NEVER_EN }) });
    await h.flush();
    expect(h.shown.map((n) => n.body)).toEqual([NEVER_EN, NEVER_PT]);
  });

  it('a critical record leads a summary banner with its text by the same rule', async () => {
    const h = build(() => pt);
    await h.center.start();
    for (let i = 0; i < 4; i += 1) {
      h.emit({ event: 'notification', notification: queued('b' + i, i === 0 ? { code: 'health_check.never', message: NEVER_EN, level: 'critical' } : {}) });
    }
    h.emit({ event: 'ready', projects: 1 });
    await h.flush();
    expect(h.shown).toHaveLength(1);
    expect(h.shown[0]!.body).toContain(NEVER_PT);
  });
});

describe('bell status details [spec:app-native-surfaces-translation#S7]', () => {
  const NO_CLI = 'No devteam CLI was found, so there is nothing to watch.';

  it('say what is wrong in the current language when there is no CLI', async () => {
    const h = build(() => pt, () => Promise.resolve(null));
    await h.center.start();
    const detail = h.center.snapshot().detail!;
    expect(detail).not.toBe(NO_CLI);
    expect(detail).not.toContain('[missing text]');
    expect(detail.length).toBeGreaterThan(0);
  });

  it('stay as today under English', async () => {
    const h = build(() => en, () => Promise.resolve(null));
    await h.center.start();
    expect(h.center.snapshot().detail).toBe(NO_CLI);
  });

  it('a retry detail follows the language and still carries the delay', async () => {
    const h = build(() => pt);
    await h.center.start();
    h.exitOnce();
    const detail = h.center.snapshot().detail!;
    expect(detail).not.toMatch(/Retrying/);
    expect(detail).toContain('1');
    expect(detail).not.toContain('[missing text]');
    const english = build(() => en);
    await english.center.start();
    english.exitOnce();
    expect(english.center.snapshot().detail).toMatch(/Retrying in 1 s\.$/);
  });

  it('a language change rebuilds the detail and emits the feed', async () => {
    let current = en;
    const h = build(() => current, () => Promise.resolve(null));
    await h.center.start();
    const before = h.center.snapshot().detail;
    h.feeds.length = 0;
    current = pt;
    h.center.refreshLanguage();
    expect(h.feeds).toHaveLength(1);
    expect(h.feeds[0]!.detail).not.toBe(before);
    expect(h.center.snapshot().detail).toBe(h.feeds[0]!.detail);
  });
});

describe('wiring and baseline [spec:app-native-surfaces-translation#S7]', () => {
  it('index.ts hands the center the current translator and refreshes it on a language change', () => {
    const source = readFileSync(join(ROOT, 'src/main/index.ts'), 'utf8');
    expect(source).toMatch(/translate:\s*currentMainTranslator/);
    expect(source).toMatch(/center\??\.refreshLanguage\(\)/);
  });

  it('the notification area leaves the English-text baseline', () => {
    const baseline = JSON.parse(readFileSync(join(ROOT, 'i18n-baseline.json'), 'utf8')) as { areas: Record<string, unknown[]> };
    expect(baseline.areas['notification'] ?? []).toEqual([]);
  });
});
