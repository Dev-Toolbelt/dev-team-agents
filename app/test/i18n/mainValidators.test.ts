/**
 * The validators the main process runs on user input answer in the language of the app (ADR-0090):
 * the plugin config refusals through the IPC path, and `valueProblem` for the preferences table.
 * English stays the default for a caller that passes no translator.
 */
import { mkdtemp, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

import { afterEach, beforeEach, describe, expect, it, onTestFinished, vi } from 'vitest';

import type * as I18n from '../../src/shared/i18n/index.js';
import type * as ApiModule from '../../src/shared/api.js';
import { createTranslator } from '../../src/shared/i18n/index.js';
import { pluginValueProblem } from '../../src/shared/pluginRules.js';
import {
  validateBranchName,
  validateBrowserName,
  validateLanguageTag,
  validateRelativePath,
  valueProblem,
} from '../../src/shared/preferenceRules.js';
import type { Translate } from '../../src/shared/i18n/index.js';
import { readLauncherManifest, resolveFixtureBinary } from '../fixtures/launcher-manifest.js';

const FAKE = fileURLToPath(new URL('../fixtures/fake-devteam-write.mjs', import.meta.url));
const { binary: FAKE_BINARY, available: launcherAvailable } = resolveFixtureBinary(FAKE, readLauncherManifest()?.fakeDevteamWrite);
const skip = process.platform === 'win32' && !launcherAvailable;

const TRUSTED_RENDERER = { indexUrl: 'file:///app/dist/renderer/index.html', devServerOrigin: null } as const;
const TRUSTED = { senderFrame: { url: TRUSTED_RENDERER.indexUrl, parent: null } };

const pt = createTranslator('pt-BR');
const en = createTranslator('en');

type Handler = (...args: unknown[]) => unknown;
type Failure = Extract<ApiModule.OperationResult<never>, { ok: false }>;

let dir: string;
beforeEach(async () => {
  dir = await mkdtemp(join(tmpdir(), 'devteam-main-validators-'));
});
afterEach(async () => {
  await rm(dir, { recursive: true, force: true });
});

/** `ipc.js` registered against the fake CLI, with the main language resolved from the saved choice. */
async function register(language: string) {
  vi.resetModules();
  const handlers = new Map<string, Handler>();
  vi.doMock('electron', () => ({
    ipcMain: { handle: (channel: string, listener: Handler) => handlers.set(channel, listener) },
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
  const send = (key: string, value: unknown) =>
    handlers.get(CHANNELS.updatePluginConfig)!(TRUSTED, 'proj-1', 'demo', [{ key, action: 'set', value }]) as Promise<Failure>;
  const preferences = (changes: unknown) =>
    handlers.get(CHANNELS.updateProjectPreferences)!(TRUSTED, 'proj-1', changes) as Promise<Failure>;
  return { send, preferences };
}

describe('plugin config refusals follow the main language', () => {
  const depth = { key: 'depth', type: 'integer', label: 'Depth', required: false, default: 3, min: 1, max: 9 } as never;

  it.skipIf(skip)('is Portuguese under pt-BR: a value that does not fit, and a key the plugin does not declare', async () => {
    const { send } = await register('pt-BR');
    const badValue = await send('depth', 99);
    expect(badValue.kind).toBe('refused');
    expect(badValue.message).toBe(`\`depth\`: ${pluginValueProblem(depth, 99, pt)}`);
    expect(badValue.message).not.toBe(`\`depth\`: ${pluginValueProblem(depth, 99, en)}`);

    const unknown = await send('ghost', 'x');
    expect(unknown.message).toBe('`ghost` não é uma configuração que o plugin `demo` declara.');
  });

  it.skipIf(skip)('stays English by default, with today\'s wording', async () => {
    const { send } = await register('en');
    expect((await send('depth', 99)).message).toBe(`\`depth\`: ${pluginValueProblem(depth, 99)}`);
    expect((await send('ghost', 'x')).message).toBe('`ghost` is not a setting `demo` declares.');
  });
});

describe('preference value refusals follow the main language', () => {
  it.skipIf(skip)('is Portuguese through the preferences IPC under pt-BR', async () => {
    const { preferences } = await register('pt-BR');
    const range = await preferences([{ key: 'session_no_commit_turns', action: 'set', value: 0 }]);
    expect(range.kind).toBe('refused');
    expect(range.message).toContain('`session_no_commit_turns` precisa estar entre 1 e 200.');
    const tag = await preferences([{ key: 'language', action: 'set', value: 'not a tag' }]);
    expect(tag.message).toContain(valueProblem('language', 'not a tag', pt) as string);
  });

  it.skipIf(skip)('stays English under en', async () => {
    const { preferences } = await register('en');
    expect((await preferences([{ key: 'session_no_commit_turns', action: 'set', value: 0 }])).message).toContain(
      '`session_no_commit_turns` must be between 1 and 200.',
    );
  });
});

describe('valueProblem takes an optional translator', () => {
  it('answers in Portuguese for a validator-backed key and for a range key', () => {
    expect(valueProblem('worktree_base_branch', 'has space', pt)).toBe(pt('preferences.problem.branchSpaces'));
    expect(valueProblem('language', '-x', pt)).toBe(pt('preferences.problem.noDash'));
    expect(valueProblem('update_check_interval_hours', 0, pt)).toBe('`update_check_interval_hours` precisa estar entre 1 e 720.');
    expect(valueProblem('update_check_interval_hours', 1.5, pt)).toBe('`update_check_interval_hours` precisa ser um número inteiro.');
    expect(valueProblem('telemetry', 'yes', pt)).toBe('`telemetry` precisa estar ligado ou desligado.');
    expect(valueProblem('review_gate_mode', 'never', pt)).toBe('`review_gate_mode` precisa ser um destes: ask, auto, skip.');
    expect(valueProblem('auto_update', true, pt)).toBe('`auto_update` é somente leitura aqui.');
    expect(valueProblem('ci_cd_detected', 'x', pt)).toBe('`ci_cd_detected` precisa ser sim, não ou detecção automática.');
    expect(valueProblem('worktree_path', null, pt)).toBe('`worktree_path` não pode ficar vazio.');
    expect(valueProblem('language', 5, pt)).toBe('`language` precisa ser um texto.');
    expect(valueProblem('not_a_key', 1, pt)).toBe('`not_a_key` não é uma preferência que este app edita.');
  });

  it('answers in English with no translator, and with the English one', () => {
    expect(valueProblem('update_check_interval_hours', 0)).toBe('`update_check_interval_hours` must be between 1 and 720.');
    expect(valueProblem('update_check_interval_hours', 1.5)).toBe('`update_check_interval_hours` must be a whole number.');
    expect(valueProblem('worktree_base_branch', 'has space')).toBe('A branch name cannot contain spaces.');
    expect(valueProblem('telemetry', 'yes')).toBe('`telemetry` must be on or off.');
    expect(valueProblem('ci_cd_detected', 'x')).toBe('`ci_cd_detected` must be yes, no or auto-detect.');
    expect(valueProblem('review_gate_mode', 'never')).toBe('`review_gate_mode` must be one of: ask, auto, skip.');
    expect(valueProblem('worktree_path', null)).toBe('`worktree_path` cannot be empty.');
    expect(valueProblem('language', 5)).toBe('`language` must be text.');
    expect(valueProblem('auto_update', true)).toBe('`auto_update` is read-only here.');
    expect(valueProblem('not_a_key', 1)).toBe('`not_a_key` is not a preference this app edits.');
    expect(valueProblem('update_check_interval_hours', 0, en)).toBe(valueProblem('update_check_interval_hours', 0));
  });
});

describe('the inline English fallback matches the English catalog, one row per refusal kind', () => {
  const rows: ReadonlyArray<readonly [string, (t?: Translate) => string | null]> = [
    ['unknownKey', (t) => valueProblem('not_a_key', 1, t)],
    ['readOnly', (t) => valueProblem('auto_update', true, t)],
    ['onOrOff', (t) => valueProblem('telemetry', 'yes', t)],
    ['yesNoAuto', (t) => valueProblem('ci_cd_detected', 'x', t)],
    ['wholeNumber', (t) => valueProblem('update_check_interval_hours', 1.5, t)],
    ['between', (t) => valueProblem('update_check_interval_hours', 0, t)],
    ['oneOf', (t) => valueProblem('review_gate_mode', 'never', t)],
    ['cannotBeEmpty', (t) => valueProblem('worktree_path', null, t)],
    ['mustBeText', (t) => valueProblem('language', 5, t)],
    ['emptyOrSpaces', (t) => valueProblem('language', ' en', t)],
    ['noDash', (t) => valueProblem('language', '-x', t)],
    ['controlChars', (t) => valueProblem('language', 'a\u0001b', t)],
    ['reserved', (t) => valueProblem('language', 'null', t)],
    ['tooLong', (t) => valueProblem('language', 'a'.repeat(201), t)],
    ['languageTag', (t) => validateLanguageTag('not a tag', t)],
    ['branchDash', (t) => validateBranchName('-x', t)],
    ['branchSpaces', (t) => validateBranchName('a b', t)],
    ['branchChars', (t) => validateBranchName('a~b', t)],
    ['branchSequences', (t) => validateBranchName('a..b', t)],
    ['branchEnds', (t) => validateBranchName('a/', t)],
    ['pathRelative', (t) => validateRelativePath('/abs', t)],
    ['pathInside', (t) => validateRelativePath('a/../b', t)],
    ['pathDash', (t) => validateRelativePath('-x', t)],
    ['browserName', (t) => validateBrowserName('--', t)],
  ];

  it.each(rows)('%s', (_kind, run) => {
    const fallback = run();
    expect(fallback).not.toBeNull();
    expect(run(en)).toBe(fallback);
  });
});
