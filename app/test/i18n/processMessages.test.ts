/**
 * Messages the app's own process writes (S8) and its native dialogs (S4): one accessor gives the
 * translator for the language resolved when the message is built; CLI text passes through unchanged.
 * Contract: docs/specs/app-native-surfaces-translation-contract.md (§ Messages written by the app's own process).
 *
 * Accessor name pinned here: `mainTranslator(): Promise<Translate>` exported by `src/main/appLanguageIpc.ts`,
 * valid once `registerAppLanguageIpc` has run (it reads the same state `devteam:app-language` returns).
 */
import { mkdtemp, rm, writeFile } from 'node:fs/promises';
import { readFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';

import type * as I18n from '../../src/shared/i18n/index.js';

import { afterEach, beforeEach, describe, expect, it, onTestFinished, vi } from 'vitest';

import * as account from '../../src/shared/i18n/account.js';
import * as dialog from '../../src/shared/i18n/dialog.js';

const ROOT = resolve(__dirname, '../..');
const TRUSTED_RENDERER = { indexUrl: 'file:///app/dist/renderer/index.html', devServerOrigin: null } as const;
const ABOUT_RENDERER = { indexUrl: 'file:///app/dist/renderer/about.html', devServerOrigin: null } as const;
const TRUSTED = { senderFrame: { url: TRUSTED_RENDERER.indexUrl, parent: null } };

let dir: string;
beforeEach(async () => {
  dir = await mkdtemp(join(tmpdir(), 'devteam-process-messages-'));
});
afterEach(async () => {
  await rm(dir, { recursive: true, force: true });
});

type Handler = (...args: unknown[]) => unknown;

async function load(options: { enabled?: boolean; languages?: readonly string[]; saved?: string } = {}) {
  const { enabled = true, languages = ['en-US'], saved } = options;
  if (saved !== undefined) await writeFile(join(dir, 'settings.json'), JSON.stringify({ appLanguage: saved }), 'utf8');
  vi.resetModules();
  const handlers = new Map<string, Handler>();
  vi.doMock('electron', () => ({
    ipcMain: { handle: (channel: string, listener: Handler) => handlers.set(channel, listener) },
    app: { getPreferredSystemLanguages: () => languages, getSystemLocale: () => languages[0] ?? 'en-US' },
    BrowserWindow: { getAllWindows: () => [] },
  }));
  vi.doMock('../../src/shared/i18n/index.js', async (importOriginal) => ({
    ...(await importOriginal<typeof I18n>()),
    APP_LANGUAGE_ENABLED: enabled,
  }));
  onTestFinished(() => {
    vi.doUnmock('electron');
    vi.doUnmock('../../src/shared/i18n/index.js');
  });
  const ipc = await import('../../src/main/appLanguageIpc.js');
  ipc.registerAppLanguageIpc({ userDataDir: dir, trustedRenderer: TRUSTED_RENDERER, trustedAboutRenderer: ABOUT_RENDERER });
  const set = (choice: string) => Promise.resolve(handlers.get('devteam:set-app-language')!(TRUSTED, { choice }));
  return { ipc, set };
}

describe('the main-process translator accessor [spec:app-native-surfaces-translation#S8]', () => {
  it('returns English while the launch lock is on and English is resolved', async () => {
    const { ipc } = await load({ enabled: true, languages: ['en-US'] });
    const t = await ipc.mainTranslator();
    expect(t('preferences.appLanguage.invalid')).not.toBe('[missing text]');
  });

  it('returns English while the launch lock is off, whatever the saved choice', async () => {
    const { ipc } = await load({ enabled: false, saved: 'pt-BR', languages: ['pt-BR'] });
    const english = (await load({ enabled: false, languages: ['en-US'] })).ipc;
    expect((await ipc.mainTranslator())('preferences.appLanguage.invalid')).toBe(
      (await english.mainTranslator())('preferences.appLanguage.invalid'),
    );
  });

  it('follows the resolved language, and a language change, without a restart', async () => {
    const { ipc, set } = await load({ enabled: true, saved: 'en', languages: ['pt-BR'] });
    const before = (await ipc.mainTranslator())('preferences.appLanguage.invalid');

    await set('pt-BR');
    const after = (await ipc.mainTranslator())('preferences.appLanguage.invalid');

    expect(after).not.toBe(before);
  });

  it('resolves Auto from the computer language each time it is asked', async () => {
    const { ipc } = await load({ enabled: true, languages: ['pt-BR'] });
    const pt = (await ipc.mainTranslator())('preferences.appLanguage.invalid');
    const en = (await (await load({ enabled: true, saved: 'en', languages: ['pt-BR'] })).ipc.mainTranslator())(
      'preferences.appLanguage.invalid',
    );
    expect(pt).not.toBe(en);
  });
});

describe('a refusal the app writes, wrapped around CLI text [spec:app-native-surfaces-translation#S8]', () => {
  const failing = (error: Error) => ({
    platform: 'win32' as NodeJS.Platform,
    arch: 'x64',
    tempDir: tmpdir(),
    fetch: (() => Promise.reject(error)) as unknown as typeof fetch,
    runInstaller: () => Promise.resolve(0),
  });

  it('keeps today\'s English literal when English is resolved', async () => {
    await load({ enabled: true, saved: 'en' });
    const { installCli } = await import('../../src/main/cliInstaller.js');
    const result = await installCli({ ...failing(new Error('boom')), platform: 'linux' });
    expect(result.message).toBe('The app installs the CLI on Windows (x64, arm64) and macOS only.');
  });

  it('is Portuguese when pt-BR is resolved, with CLI/system text inserted byte-for-byte', async () => {
    await load({ enabled: true, saved: 'pt-BR' });
    const { installCli } = await import('../../src/main/cliInstaller.js');
    const unsupported = await installCli({ ...failing(new Error('x')), platform: 'linux' });
    expect(unsupported.message).not.toBe('The app installs the CLI on Windows (x64, arm64) and macOS only.');
    const failed = await installCli(failing(new Error('ECONNRESET é raw')));
    expect(failed.outcome).toBe('failed');
    expect(failed.message).toContain('Error: ECONNRESET é raw');
    expect(failed.message.startsWith('Could not read the releases from GitHub')).toBe(false);
  });
});

/** Former literals per owned file: after the move they live in the catalog, not in the source. */
const PINNED: Readonly<Record<string, readonly string[]>> = {
  'src/main/ipc.ts': ['No `devteam` CLI was found on this host.', 'was not given an argument this app recognises.'],
  'src/main/dockerIpc.ts': ['No `devteam` CLI was found on this host.', 'Remove ${plural('],
  'src/main/gitIpc.ts': ['That link could not be opened.', 'Links are opening too fast. Wait a moment and try again.', 'The browser could not be opened.'],
  'src/main/taskBoardIpc.ts': ['That link could not be opened.', 'Links are opening too fast. Wait a moment and try again.'],
  'src/main/workflowIpc.ts': ['That is not a workflow.', 'That is not an input.', 'is outside the project folder.'],
  'src/main/cliInstaller.ts': ['devteam is installed.', 'The app installs the CLI on Windows (x64, arm64) and macOS only.', 'Homebrew was not found.'],
  'src/main/appUpdater.ts': ['The application release response was invalid.', 'Too many application release pages to check safely.'],
  'src/main/accountIpc.ts': ['A newer sign-up replaced this one.', 'No sign-up is waiting for a code. Start again.', 'This is already in progress.'],
};

describe('owned files no longer hold their English literals [spec:app-native-surfaces-translation#S4]', () => {
  for (const [file, literals] of Object.entries(PINNED)) {
    it.each(literals)(file + ' has moved %s', (literal) => {
      expect(readFileSync(join(ROOT, file), 'utf8')).not.toContain(literal);
    });
  }

  it('keeps the English of each moved literal in the catalog', () => {
    const english = [...Object.values(dialog.en), ...Object.values(account.en)].join('\n');
    for (const literal of ['That link could not be opened.', 'That is not a workflow.', 'A newer sign-up replaced this one.']) {
      expect(english).toContain(literal);
    }
  });
});

describe('main-process catalog keys [spec:app-native-surfaces-translation#S8]', () => {
  it('dialog has English texts and none of its Portuguese is empty', () => {
    const entries = Object.entries(dialog.en);
    expect(entries.length).toBeGreaterThan(0);
    for (const [key] of entries) expect((dialog.ptBR as Record<string, string>)[key], key).toBeTruthy();
  });

  it('every account key has a non-empty Portuguese text', () => {
    for (const key of Object.keys(account.en)) expect((account.ptBR as Record<string, string>)[key], key).toBeTruthy();
  });

  it('keeps variables (paths, branches, CLI text) as placeholders in both languages', () => {
    const names = (text: string) => [...text.matchAll(/\{(\w+)\}/g)].map((m) => m[1]).sort();
    for (const [key, en] of Object.entries(dialog.en)) {
      expect(names((dialog.ptBR as Record<string, string>)[key] ?? ''), key).toEqual(names(en));
    }
  });

  it('keeps account messages generic: no address or CLI text variable (ADR-0029 SR-10)', () => {
    for (const key of Object.keys(account.en)) {
      const text = (account.en as Record<string, string>)[key]!;
      if (/^(account|signin|signup|auth)\.(error|failed|refused|generic)/.test(key)) {
        expect(text).not.toMatch(/\{(email|address|cli|output|stderr|message)\}/);
      }
    }
  });
});

describe('the baseline [spec:app-native-surfaces-translation#S8]', () => {
  it('no longer lists the account and dialog areas', () => {
    const baseline = JSON.parse(readFileSync(join(ROOT, 'i18n-baseline.json'), 'utf8')) as { areas: Record<string, unknown[]> };
    expect(baseline.areas['account'] ?? []).toEqual([]);
    expect(baseline.areas['dialog'] ?? []).toEqual([]);
  });
});
