/**
 * The `appLanguage` field of the app's own settings file (contract, Schema section).
 */
import { mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

import type * as FsPromises from 'node:fs/promises';

import { afterEach, beforeEach, describe, expect, it, onTestFinished, vi } from 'vitest';

import { readSettings, SETTINGS_FILE_NAME, writeAppLanguage, writeOnboardingCompleted } from '../src/main/settings.js';

let dir: string;
beforeEach(async () => {
  dir = await mkdtemp(join(tmpdir(), 'devteam-app-language-'));
});
afterEach(async () => {
  await rm(dir, { recursive: true, force: true });
});

const file = () => join(dir, SETTINGS_FILE_NAME);
const seed = (body: string) => writeFile(file(), body, 'utf8');

describe('appLanguage read rule', () => {
  it('[spec:app-language-setting#S2] defaults to auto when there is no settings file', async () => {
    // Act
    const settings = await readSettings(dir);

    // Assert
    expect(settings.appLanguage).toBe('auto');
    expect(settings.problem).toBeUndefined();
  });

  it('[spec:app-language-setting#S2] defaults to auto when the file has no appLanguage key', async () => {
    // Arrange
    await seed(JSON.stringify({ onboardingCompleted: true }));

    // Act
    const settings = await readSettings(dir);

    // Assert
    expect(settings.appLanguage).toBe('auto');
  });

  it.each(['auto', 'en', 'pt-BR'] as const)('[spec:app-language-setting#S7] reads the saved choice %s', async (choice) => {
    // Arrange
    await seed(JSON.stringify({ appLanguage: choice }));

    // Act
    const settings = await readSettings(dir);

    // Assert
    expect(settings.appLanguage).toBe(choice);
  });

  it.each([
    ['an unknown string', 'fr'],
    ['a wrong case', 'PT-br'],
    ['a number', 7],
    ['null', null],
    ['an object', {}],
    ['an empty string', ''],
  ])('[spec:app-language-setting#S8] treats %s as auto and reports no problem', async (_label, value) => {
    // Arrange
    await seed(JSON.stringify({ appLanguage: value, cliPath: '/bin/devteam' }));

    // Act
    const settings = await readSettings(dir);

    // Assert
    expect(settings.appLanguage).toBe('auto');
    expect(settings.problem).toBeUndefined();
    expect(settings.cliPath).toBe('/bin/devteam');
  });

  it('[spec:app-language-setting#S8] behaves as auto when the file is damaged', async () => {
    // Arrange
    await seed('{ not json');

    // Act
    const settings = await readSettings(dir);

    // Assert
    expect(settings.appLanguage).toBe('auto');
  });
});

describe('writeAppLanguage', () => {
  it('[spec:app-language-setting#S7] persists the choice so a later read (a restart) finds it', async () => {
    // Act
    await writeAppLanguage(dir, 'pt-BR');

    // Assert
    expect((await readSettings(dir)).appLanguage).toBe('pt-BR');
  });

  it('[spec:app-language-setting#S7] keeps every other key as found', async () => {
    // Arrange
    await seed(
      JSON.stringify({
        cliPath: '/bin/devteam',
        projectNames: { p1: 'Shop' },
        openAtLogin: true,
        onboardingCompleted: true,
        boardStaleAfterMinutes: 45,
        futureKey: { keep: 'me' },
      }),
    );

    // Act
    await writeAppLanguage(dir, 'en');

    // Assert
    const written = JSON.parse(await readFile(file(), 'utf8')) as Record<string, unknown>;
    expect(written).toMatchObject({
      appLanguage: 'en',
      cliPath: '/bin/devteam',
      projectNames: { p1: 'Shop' },
      openAtLogin: true,
      onboardingCompleted: true,
      boardStaleAfterMinutes: 45,
      futureKey: { keep: 'me' },
    });
  });

  it('[spec:app-language-setting#S7] survives a later write of another setting', async () => {
    // Arrange
    await writeAppLanguage(dir, 'pt-BR');

    // Act
    await writeOnboardingCompleted(dir);

    // Assert
    const settings = await readSettings(dir);
    expect(settings.appLanguage).toBe('pt-BR');
    expect(settings.onboardingCompleted).toBe(true);
  });

  it('[spec:app-language-setting#S8] refuses to overwrite a file it could not read', async () => {
    // Arrange
    await seed('{ not json');

    // Act
    const attempt = writeAppLanguage(dir, 'en');

    // Assert
    await expect(attempt).rejects.toThrow();
    expect(await readFile(file(), 'utf8')).toBe('{ not json');
  });

  it('[spec:app-language-setting#S7] rejects the write when the file cannot be re-read, so unknown keys are never dropped', async () => {
    // Arrange: the first read (the settings check) succeeds, the second (the keys to carry forward) fails
    const original = JSON.stringify({ futureKey: { keep: 'me' } });
    await seed(original);
    vi.resetModules();
    let reads = 0;
    vi.doMock('node:fs/promises', async (importOriginal) => {
      const real = await importOriginal<typeof FsPromises>();
      return {
        ...real,
        readFile: (...args: Parameters<typeof real.readFile>) => {
          reads += 1;
          if (reads === 2) return Promise.reject(Object.assign(new Error('denied'), { code: 'EACCES' }));
          return real.readFile(...args);
        },
      };
    });
    onTestFinished(() => {
      vi.doUnmock('node:fs/promises');
    });
    const mod = await import('../src/main/settings.js');

    // Act
    const attempt = mod.writeAppLanguage(dir, 'en');

    // Assert
    await expect(attempt).rejects.toThrow('denied');
    expect(await readFile(file(), 'utf8')).toBe(original);
  });
});
