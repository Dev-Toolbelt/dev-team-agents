/**
 * A failure while the main-process translator refreshes, after the language is saved, never fails
 * the save, skips the broadcast or skips the rebuild callback.
 * Contract: docs/specs/app-native-surfaces-translation-contract.md (§ Messages written by the app's own process).
 */
import { mkdtemp, readFile, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

import type * as I18n from '../../src/shared/i18n/index.js';
import type * as Settings from '../../src/main/settings.js';

import { afterEach, beforeEach, describe, expect, it, onTestFinished, vi } from 'vitest';

let dir: string;
beforeEach(async () => {
  dir = await mkdtemp(join(tmpdir(), 'app-language-refresh-'));
});
afterEach(async () => {
  await rm(dir, { recursive: true, force: true });
});

type Handler = (...args: unknown[]) => unknown;

describe('a rejecting refresh after the save [spec:app-native-surfaces-translation#S7]', () => {
  it('still answers ok, broadcasts the change and calls the callback', async () => {
    vi.resetModules();
    const handlers = new Map<string, Handler>();
    const send = vi.fn();
    vi.doMock('electron', () => ({
      ipcMain: { handle: (channel: string, listener: Handler) => handlers.set(channel, listener) },
      app: { getPreferredSystemLanguages: () => ['en-US'], getSystemLocale: () => 'en-US' },
      BrowserWindow: { getAllWindows: () => [{ isDestroyed: () => false, webContents: { send } }] },
    }));
    vi.doMock('../../src/shared/i18n/index.js', async (original) => ({
      ...(await original<typeof I18n>()),
      APP_LANGUAGE_ENABLED: true,
    }));
    let failing = false;
    vi.doMock('../../src/main/settings.js', async (original) => {
      const real = await original<typeof Settings>();
      return {
        ...real,
        readSettings: async (userDataDir: string) => {
          if (failing) throw new Error('settings unreadable');
          return real.readSettings(userDataDir);
        },
        writeAppLanguage: async (userDataDir: string, choice: Parameters<typeof real.writeAppLanguage>[1]) => {
          await real.writeAppLanguage(userDataDir, choice);
          failing = true;
        },
      };
    });
    onTestFinished(() => {
      vi.doUnmock('electron');
      vi.doUnmock('../../src/shared/i18n/index.js');
      vi.doUnmock('../../src/main/settings.js');
    });

    const trusted = { indexUrl: 'file:///app/dist/renderer/index.html', devServerOrigin: null };
    const changed = vi.fn();
    const ipc = await import('../../src/main/appLanguageIpc.js');
    ipc.registerAppLanguageIpc({
      userDataDir: dir,
      trustedRenderer: trusted,
      trustedAboutRenderer: { indexUrl: 'file:///a/about.html', devServerOrigin: null },
      onLanguageChanged: changed,
    });
    const answer = (await handlers.get('devteam:set-app-language')!(
      { senderFrame: { url: trusted.indexUrl, parent: null } },
      { choice: 'pt-BR' },
    )) as { ok: boolean };

    expect(answer.ok).toBe(true);
    expect(send).toHaveBeenCalledOnce();
    expect(changed).toHaveBeenCalledOnce();
    failing = false;
    expect(JSON.parse(await readFile(join(dir, 'settings.json'), 'utf8'))).toMatchObject({ appLanguage: 'pt-BR' });
  });
});
