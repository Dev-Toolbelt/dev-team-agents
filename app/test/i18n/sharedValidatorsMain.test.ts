/**
 * The project rename answer of the main process follows the main language (TASK-023, D-019).
 * Driven the way `mainValidators.test.ts` drives it.
 */
import { mkdtemp, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

import { afterEach, beforeEach, describe, expect, it, onTestFinished, vi } from 'vitest';

import { PROJECT_NAME_MAX_LENGTH, projectNameProblem } from '../../src/shared/api.js';
import type * as ApiModule from '../../src/shared/api.js';
import type * as I18n from '../../src/shared/i18n/index.js';
import { createTranslator } from '../../src/shared/i18n/index.js';
import { readLauncherManifest, resolveFixtureBinary } from '../fixtures/launcher-manifest.js';

const pt = createTranslator('pt-BR');
const FAKE = fileURLToPath(new URL('../fixtures/fake-devteam-write.mjs', import.meta.url));
const { binary: FAKE_BINARY, available: launcherAvailable } = resolveFixtureBinary(FAKE, readLauncherManifest()?.fakeDevteamWrite);
const skip = process.platform === 'win32' && !launcherAvailable;
const TRUSTED_RENDERER = { indexUrl: 'file:///app/dist/renderer/index.html', devServerOrigin: null } as const;
const TRUSTED = { senderFrame: { url: TRUSTED_RENDERER.indexUrl, parent: null } };
const ENGLISH = { empty: 'A project needs a name.', long: `A name is at most ${PROJECT_NAME_MAX_LENGTH} characters.` };
const tooLong = 'x'.repeat(PROJECT_NAME_MAX_LENGTH + 1);

describe('the project rename answer follows the main language [spec:app-native-surfaces-translation#S8]', () => {
  let dir: string;
  beforeEach(async () => {
    dir = await mkdtemp(join(tmpdir(), 'devteam-shared-validators-'));
  });
  afterEach(async () => {
    await rm(dir, { recursive: true, force: true });
  });

  async function renameWith(language: string, name: unknown) {
    vi.resetModules();
    const handlers = new Map<string, (...args: unknown[]) => unknown>();
    vi.doMock('electron', () => ({
      ipcMain: { handle: (channel: string, listener: (...args: unknown[]) => unknown) => handlers.set(channel, listener) },
      dialog: { showOpenDialog: vi.fn(), showMessageBox: vi.fn() },
    }));
    vi.doMock('../../src/shared/i18n/index.js', async (original) => ({
      ...(await original<typeof I18n>()),
      APP_LANGUAGE_ENABLED: true,
    }));
    onTestFinished(() => {
      vi.doUnmock('electron');
      vi.doUnmock('../../src/shared/i18n/index.js');
    });
    await writeFile(join(dir, 'settings.json'), JSON.stringify({ cliPath: FAKE_BINARY, appLanguage: language }), 'utf8');
    const { registerIpc } = await import('../../src/main/ipc.js');
    const translator = await import('../../src/main/mainTranslator.js');
    translator.setMainLanguageSource({ userDataDir: dir, systemLanguages: () => ['en-US'] });
    await translator.mainTranslator();
    registerIpc({ userDataDir: dir, appVersion: '0.0.0-test', electronVersion: '39.8.10', packaged: false, trustedRenderer: TRUSTED_RENDERER });
    const { CHANNELS } = await import('../../src/shared/api.js');
    return (await handlers.get(CHANNELS.renameProject)!(TRUSTED, 'proj-1', name)) as Extract<ApiModule.RenameProjectAnswer, { ok: false }>;
  }

  it.skipIf(skip)('answers in Portuguese under pt-BR', async () => {
    const empty = await renameWith('pt-BR', '   ');
    expect(empty.ok).toBe(false);
    expect(empty.message).toBe(projectNameProblem('   ', pt));
    expect(empty.message).not.toBe(ENGLISH.empty);
    expect(empty.message).not.toMatch(/^[a-z]+(\.[A-Za-z]+)+$/);
    const long = await renameWith('pt-BR', tooLong);
    expect(long.message).toBe(projectNameProblem(tooLong, pt));
  });

  it.skipIf(skip)('keeps today\'s English under en', async () => {
    expect((await renameWith('en', '   ')).message).toBe(ENGLISH.empty);
    expect((await renameWith('en', tooLong)).message).toBe(ENGLISH.long);
  });
});

