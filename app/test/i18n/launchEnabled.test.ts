/**
 * The shipped default once Portuguese is enabled (app-language-setting S13). Nothing here stubs
 * the launch lock: each case reads the constant the release ships. The lock's off behavior (S12)
 * stays covered by the tests that stub `enabled: false` on purpose.
 */
import { mkdtemp, rm } from 'node:fs/promises';
import { readFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';

import { afterEach, beforeEach, describe, expect, it, onTestFinished, vi } from 'vitest';

import { APP_LANGUAGE_ENABLED, createTranslator, legacyAreaLanguage } from '../../src/shared/i18n/index.js';
import * as notification from '../../src/shared/i18n/notification.js';
import { notificationText } from '../../src/shared/notificationText.js';

const ROOT = resolve(__dirname, '../..');

type Handler = (...args: unknown[]) => unknown;
interface State {
  readonly choice: string;
  readonly resolved: string;
  readonly systemLanguage: string;
  readonly regionalLocale: string;
  readonly enabled: boolean;
}

let dir: string;
beforeEach(async () => {
  dir = await mkdtemp(join(tmpdir(), 'devteam-launch-enabled-'));
});
afterEach(async () => {
  await rm(dir, { recursive: true, force: true });
});

async function loadShippedIpc(languages: readonly string[]) {
  vi.resetModules();
  const handlers = new Map<string, Handler>();
  vi.doMock('electron', () => ({
    ipcMain: { handle: (channel: string, listener: Handler) => handlers.set(channel, listener) },
    app: { getPreferredSystemLanguages: () => languages, getSystemLocale: () => languages[0] ?? 'en-US' },
    BrowserWindow: { getAllWindows: () => [] },
  }));
  onTestFinished(() => vi.doUnmock('electron'));
  const { registerAppLanguageIpc } = await import('../../src/main/appLanguageIpc.js');
  const { CHANNELS } = await import('../../src/shared/api.js');
  const trusted = { indexUrl: 'file:///app/dist/renderer/index.html', devServerOrigin: null } as const;
  const about = { indexUrl: 'file:///app/dist/renderer/about.html', devServerOrigin: null } as const;
  registerAppLanguageIpc({ userDataDir: dir, trustedRenderer: trusted, trustedAboutRenderer: about });
  const event = { senderFrame: { url: trusted.indexUrl, parent: null } };
  const get = () => Promise.resolve(handlers.get(CHANNELS.appLanguage)!(event)) as Promise<State>;
  const set = (choice: unknown) =>
    Promise.resolve(handlers.get(CHANNELS.setAppLanguage)!(event, { choice })) as Promise<
      { ok: true; state: State } | { ok: false; message: string }
    >;
  return { get, set };
}

describe('the shipped launch lock [spec:app-language-setting#S13]', () => {
  it('is enabled', () => {
    expect(APP_LANGUAGE_ENABLED).toBe(true);
  });

  it('leaves the completeness baseline empty (the completeness check itself is test/i18n/completeness.test.ts)', () => {
    const baseline = JSON.parse(readFileSync(join(ROOT, 'i18n-baseline.json'), 'utf8')) as { areas: Record<string, unknown[]> };
    expect(baseline.areas).toEqual({});
  });
});

describe('main process with the shipped lock [spec:app-language-setting#S13]', () => {
  it('reports the state as enabled', async () => {
    const { get } = await loadShippedIpc(['pt-BR']);

    expect(await get()).toMatchObject({ choice: 'auto', resolved: 'pt-BR', enabled: true });
  });

  it('accepts a save', async () => {
    const { set, get } = await loadShippedIpc(['en-US']);

    const answer = await set('pt-BR');

    expect(answer).toMatchObject({ ok: true, state: { choice: 'pt-BR', resolved: 'pt-BR', enabled: true } });
    expect(await get()).toMatchObject({ choice: 'pt-BR', resolved: 'pt-BR' });
  });

  it('makes the Account area follow the App language, not the computer, when the choice is English on a pt computer', async () => {
    const { set } = await loadShippedIpc(['pt-BR']);

    const answer = await set('en');

    expect(answer.ok).toBe(true);
    if (answer.ok) expect(legacyAreaLanguage(answer.state as Parameters<typeof legacyAreaLanguage>[0])).toBe('en');
  });
});

describe('notification text with the shipped lock [spec:app-language-setting#S13]', () => {
  it('shows the catalog text of a known code instead of the message as received', () => {
    const spanish = 'El health check nunca se ha ejecutado en este proyecto.';
    const record = { code: 'health_check.never', message: spanish, level: 'info', projectName: 'Acme' } as const;

    expect(notificationText(record, createTranslator('pt-BR'))).toBe(notification.ptBR['notification.health_check.never']);
  });
});
