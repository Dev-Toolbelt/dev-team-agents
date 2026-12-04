/**
 * Follow-ups of the main-process messages: the board settings refusals through the catalog, and a
 * language refresh that finishes out of order never replacing a newer answer.
 * Contract: docs/specs/app-native-surfaces-translation-contract.md (§ Messages written by the app's own process).
 */
import { mkdtemp, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import type * as I18n from '../../src/shared/i18n/index.js';
import type * as Settings from '../../src/main/settings.js';

import { createTranslator } from '../../src/shared/i18n/index.js';
import { boardSettingsProblem } from '../../src/main/settings.js';

describe('board settings refusals follow the language [spec:app-native-surfaces-translation#S8]', () => {
  const broken = { staleAfterMinutes: 2, doneRetentionHours: 7, directTodoTtlHours: 24 };

  it('keeps today\'s English', () => {
    expect(boardSettingsProblem(broken)).toMatch(/^the stale threshold \(minutes\) must be between 5 and 1440$/);
    expect(boardSettingsProblem({ ...broken, staleAfterMinutes: 1.5 })).toBe('the stale threshold (minutes) must be a whole number');
    expect(boardSettingsProblem(null)).toBe('the board settings are not an object');
  });

  it('is Portuguese under pt-BR, with the bounds as variables', () => {
    const t = createTranslator('pt-BR');
    expect(boardSettingsProblem(broken, t)).toBe('o limite de inatividade (minutos) deve estar entre 5 e 1440');
    expect(boardSettingsProblem({ ...broken, staleAfterMinutes: 1.5 }, t)).toBe('o limite de inatividade (minutos) deve ser um número inteiro');
    expect(boardSettingsProblem(null, t)).not.toBe('the board settings are not an object');
  });
});

describe('overlapping language refreshes end on the last one asked [spec:app-native-surfaces-translation#S8]', () => {
  let dir: string;
  beforeEach(async () => {
    dir = await mkdtemp(join(tmpdir(), 'devteam-translator-order-'));
  });
  afterEach(async () => {
    vi.doUnmock('../../src/main/settings.js');
    vi.doUnmock('../../src/shared/i18n/index.js');
    await rm(dir, { recursive: true, force: true });
  });

  it('ignores an older refresh that finishes after a newer one', async () => {
    vi.resetModules();
    vi.doMock('../../src/shared/i18n/index.js', async (original) => ({
      ...(await original<typeof I18n>()),
      APP_LANGUAGE_ENABLED: true,
    }));
    let calls = 0;
    vi.doMock('../../src/main/settings.js', async (original) => {
      const real = await original<typeof Settings>();
      return {
        ...real,
        readSettings: async (userDataDir: string) => {
          calls += 1;
          const first = calls === 1;
          const settings = await real.readSettings(userDataDir);
          if (first) await new Promise((resolve) => setTimeout(resolve, 120));
          return settings;
        },
      };
    });
    const translator = await import('../../src/main/mainTranslator.js');
    translator.setMainLanguageSource({ userDataDir: dir, systemLanguages: () => ['en-US'] });

    await writeFile(join(dir, 'settings.json'), JSON.stringify({ appLanguage: 'en' }), 'utf8');
    const slow = translator.mainTranslator();
    await new Promise((resolve) => setTimeout(resolve, 30));
    await writeFile(join(dir, 'settings.json'), JSON.stringify({ appLanguage: 'pt-BR' }), 'utf8');
    const fast = translator.mainTranslator();

    await fast;
    await slow;

    const english = createTranslator('en')('preferences.appLanguage.invalid');
    expect(translator.currentMainTranslator()('preferences.appLanguage.invalid')).not.toBe(english);
    expect((await slow)('preferences.appLanguage.invalid')).toBe(english);
  });
});
