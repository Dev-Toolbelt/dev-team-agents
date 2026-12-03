/**
 * The main process as owner of the app language state: the two channels and the change event
 * (contract, Interfaces section). Mocked electron; the launch lock is flipped by mocking the i18n module.
 */
import { mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

import type * as I18n from '../src/shared/i18n/index.js';

import { afterEach, beforeEach, describe, expect, it, onTestFinished, vi } from 'vitest';

const GET = 'devteam:app-language';
const SET = 'devteam:set-app-language';
const CHANGED = 'devteam:app-language-changed';

const TRUSTED_RENDERER = { indexUrl: 'file:///app/dist/renderer/index.html', devServerOrigin: null } as const;
const ABOUT_RENDERER = { indexUrl: 'file:///app/dist/renderer/about.html', devServerOrigin: null } as const;
const TRUSTED = { senderFrame: { url: TRUSTED_RENDERER.indexUrl, parent: null } };

type Handler = (...args: unknown[]) => unknown;

interface State {
  readonly choice: string;
  readonly resolved: string;
  readonly systemLanguage: string;
  readonly regionalLocale: string;
  readonly enabled: boolean;
}
type Answer = { readonly ok: true; readonly state: State } | { readonly ok: false; readonly message: string };

interface FakeWindow {
  readonly isDestroyed: () => boolean;
  readonly webContents: { readonly send: ReturnType<typeof vi.fn> };
}
const fakeWindow = (destroyed = false): FakeWindow => ({ isDestroyed: () => destroyed, webContents: { send: vi.fn() } });

let dir: string;
beforeEach(async () => {
  dir = await mkdtemp(join(tmpdir(), 'devteam-app-language-ipc-'));
});
afterEach(async () => {
  await rm(dir, { recursive: true, force: true });
});

interface Options {
  readonly enabled?: boolean;
  readonly languages?: readonly string[];
  readonly locale?: string;
  readonly windows?: readonly FakeWindow[];
}

async function load(options: Options = {}) {
  const { enabled = true, languages = ['en-US'], locale = 'en-US', windows = [fakeWindow()] } = options;
  vi.resetModules();
  const handlers = new Map<string, Handler>();
  vi.doMock('electron', () => ({
    ipcMain: { handle: (channel: string, listener: Handler) => handlers.set(channel, listener) },
    app: { getPreferredSystemLanguages: () => languages, getSystemLocale: () => locale },
    BrowserWindow: { getAllWindows: () => windows },
  }));
  vi.doMock('../src/shared/i18n/index.js', async (importOriginal) => ({
    ...(await importOriginal<typeof I18n>()),
    APP_LANGUAGE_ENABLED: enabled,
  }));
  onTestFinished(() => {
    vi.doUnmock('electron');
    vi.doUnmock('../src/shared/i18n/index.js');
  });
  const { registerAppLanguageIpc } = await import('../src/main/appLanguageIpc.js');
  registerAppLanguageIpc({ userDataDir: dir, trustedRenderer: TRUSTED_RENDERER, trustedAboutRenderer: ABOUT_RENDERER });
  const call = (channel: string, event: unknown, ...args: unknown[]) => Promise.resolve().then(() => handlers.get(channel)!(event, ...args));
  const get = () => Promise.resolve(handlers.get(GET)!(TRUSTED)) as Promise<State>;
  const set = (choice: unknown) => Promise.resolve(handlers.get(SET)!(TRUSTED, { choice })) as Promise<Answer>;
  return { get, set, call };
}

const settingsPath = () => join(dir, 'settings.json');

describe('devteam:app-language', () => {
  it('[spec:app-language-setting#S2] answers auto on a first run, with the full state shape', async () => {
    // Arrange
    const { get } = await load({ enabled: true, languages: ['pt-BR', 'en-US'], locale: 'pt-BR' });

    // Act
    const state = await get();

    // Assert
    expect(state).toEqual({ choice: 'auto', resolved: 'pt-BR', systemLanguage: 'pt-BR', regionalLocale: 'pt-BR', enabled: true });
  });

  it('[spec:app-language-setting#S2] reports an empty systemLanguage when the system lists none', async () => {
    // Arrange
    const { get } = await load({ languages: [] });

    // Act
    const state = await get();

    // Assert
    expect(state).toMatchObject({ systemLanguage: '', resolved: 'en', choice: 'auto' });
  });

  it('[spec:app-language-setting#S2] resolves to en and reports enabled false while the launch lock is off', async () => {
    // Arrange
    await writeFile(settingsPath(), JSON.stringify({ appLanguage: 'pt-BR' }), 'utf8');
    const { get } = await load({ enabled: false, languages: ['pt-BR'] });

    // Act
    const state = await get();

    // Assert
    expect(state).toMatchObject({ choice: 'pt-BR', resolved: 'en', enabled: false, systemLanguage: 'pt-BR' });
  });

  it('[spec:app-language-setting#S7] answers the saved choice after a restart', async () => {
    // Arrange
    const first = await load();
    await first.set('pt-BR');

    // Act
    const second = await load();
    const state = await second.get();

    // Assert
    expect(state).toMatchObject({ choice: 'pt-BR', resolved: 'pt-BR' });
  });

  it.each([
    ['an unknown value', 'klingon'],
    ['a non-string', 42],
  ])('[spec:app-language-setting#S8] opens as auto with %s saved', async (_label, value) => {
    // Arrange
    await writeFile(settingsPath(), JSON.stringify({ appLanguage: value }), 'utf8');
    const { get } = await load({ languages: ['pt-PT'] });

    // Act
    const state = await get();

    // Assert
    expect(state).toMatchObject({ choice: 'auto', resolved: 'pt-BR' });
  });

  it('[spec:app-language-setting#S8] opens as auto when settings.json is damaged', async () => {
    // Arrange
    await writeFile(settingsPath(), '{ broken', 'utf8');
    const { get } = await load();

    // Act
    const state = await get();

    // Assert
    expect(state.choice).toBe('auto');
  });
});

describe('devteam:set-app-language', () => {
  it('[spec:app-language-setting#S7] saves the choice, answers the new state and keeps other settings keys', async () => {
    // Arrange
    await writeFile(settingsPath(), JSON.stringify({ cliPath: '/bin/devteam', onboardingCompleted: true }), 'utf8');
    const { set, get } = await load({ languages: ['en-US'] });

    // Act
    const answer = await set('pt-BR');

    // Assert
    expect(answer).toEqual({
      ok: true,
      state: { choice: 'pt-BR', resolved: 'pt-BR', systemLanguage: 'en-US', regionalLocale: 'en-US', enabled: true },
    });
    expect(await get()).toMatchObject({ choice: 'pt-BR' });
    const written = JSON.parse(await readFile(settingsPath(), 'utf8')) as Record<string, unknown>;
    expect(written).toMatchObject({ appLanguage: 'pt-BR', cliPath: '/bin/devteam', onboardingCompleted: true });
  });

  it('[spec:app-language-setting#S7] refuses while the launch lock is off and writes nothing', async () => {
    // Arrange
    const { set } = await load({ enabled: false });

    // Act
    const answer = await set('pt-BR');

    // Assert
    expect(answer).toMatchObject({ ok: false, message: expect.any(String) });
    await expect(readFile(settingsPath(), 'utf8')).rejects.toMatchObject({ code: 'ENOENT' });
  });

  it.each([
    ['an unknown value', 'fr'],
    ['a non-string', 3],
    ['nothing', undefined],
  ])('[spec:app-language-setting#S8] refuses %s and writes nothing', async (_label, choice) => {
    // Arrange
    const { set, get } = await load();

    // Act
    const answer = await set(choice);

    // Assert
    expect(answer.ok).toBe(false);
    expect((await get()).choice).toBe('auto');
    await expect(readFile(settingsPath(), 'utf8')).rejects.toMatchObject({ code: 'ENOENT' });
  });

  it('[spec:app-language-setting#S7] answers ok:false without a file path and keeps the state when the write fails', async () => {
    // Arrange
    await writeFile(settingsPath(), '{ broken', 'utf8');
    const { set, get } = await load();

    // Act
    const answer = await set('en');

    // Assert
    expect(answer.ok).toBe(false);
    if (!answer.ok) expect(answer.message).not.toContain(dir);
    expect((await get()).choice).toBe('auto');
    expect(await readFile(settingsPath(), 'utf8')).toBe('{ broken');
  });
});

describe('devteam:app-language-changed', () => {
  it('[spec:app-language-setting#S7] reaches every live window, About included, with the new state', async () => {
    // Arrange
    const main = fakeWindow();
    const about = fakeWindow();
    const closed = fakeWindow(true);
    const { set } = await load({ windows: [main, about, closed] });

    // Act
    const answer = await set('pt-BR');

    // Assert
    expect(answer.ok).toBe(true);
    const expected = { choice: 'pt-BR', resolved: 'pt-BR', systemLanguage: 'en-US', regionalLocale: 'en-US', enabled: true };
    expect(main.webContents.send).toHaveBeenCalledExactlyOnceWith(CHANGED, expected);
    expect(about.webContents.send).toHaveBeenCalledExactlyOnceWith(CHANGED, expected);
    expect(closed.webContents.send).not.toHaveBeenCalled();
  });

  it('[spec:app-language-setting#S7] is not sent when the set is refused', async () => {
    // Arrange
    const win = fakeWindow();
    const { set } = await load({ enabled: false, windows: [win] });

    // Act
    await set('en');

    // Assert
    expect(win.webContents.send).not.toHaveBeenCalled();
  });
});

describe('sender trust', () => {
  const ABOUT = { senderFrame: { url: ABOUT_RENDERER.indexUrl, parent: null } };
  const untrusted = [
    ['no senderFrame', {}],
    ['a null senderFrame', { senderFrame: null }],
    ['a child frame', { senderFrame: { url: TRUSTED_RENDERER.indexUrl, parent: {} } }],
    ['a foreign URL', { senderFrame: { url: 'https://example.com/', parent: null } }],
  ] as const;

  it.each(untrusted)('refuses get from %s without reading settings', async (_label, event) => {
    // Arrange
    await writeFile(settingsPath(), JSON.stringify({ appLanguage: 'pt-BR' }), 'utf8');
    const { call } = await load();

    // Act
    const attempt = call(GET, event);

    // Assert
    await expect(attempt).rejects.toThrow('refused');
  });

  it.each(untrusted)('refuses set from %s and writes nothing', async (_label, event) => {
    // Arrange
    const win = fakeWindow();
    const { call } = await load({ windows: [win] });

    // Act
    const attempt = call(SET, event, { choice: 'pt-BR' });

    // Assert
    await expect(attempt).rejects.toThrow('refused');
    await expect(readFile(settingsPath(), 'utf8')).rejects.toMatchObject({ code: 'ENOENT' });
    expect(win.webContents.send).not.toHaveBeenCalled();
  });

  it('accepts get from the About window', async () => {
    // Arrange
    const { call } = await load();

    // Act
    const state = await call(GET, ABOUT);

    // Assert
    expect(state).toMatchObject({ choice: 'auto', enabled: true });
  });

  it('refuses set from the About window and writes nothing', async () => {
    // Arrange
    const { call } = await load();

    // Act
    const attempt = call(SET, ABOUT, { choice: 'pt-BR' });

    // Assert
    await expect(attempt).rejects.toThrow('refused');
    await expect(readFile(settingsPath(), 'utf8')).rejects.toMatchObject({ code: 'ENOENT' });
  });
});

describe('refusal messages', () => {
  it('are in the resolved language', async () => {
    // Arrange
    await writeFile(settingsPath(), JSON.stringify({ appLanguage: 'pt-BR' }), 'utf8');
    const { set } = await load();

    // Act
    const answer = await set('fr');

    // Assert
    expect(answer).toEqual({ ok: false, message: 'Esse não é um idioma que o app oferece.' });
  });
});
