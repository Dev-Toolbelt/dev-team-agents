/**
 * The IPC channels for the app language: the main process owns the state (contract,
 * Interfaces section). Kept apart from `ipc.ts` because none of these run a CLI command.
 *
 * The renderer supplies one value, a choice, and it is re-checked here: a type is a
 * compile-time claim and this is a process boundary (ADR-0046). A failed write changes
 * nothing, and the message sent back never names a folder.
 *
 * Reading the state is open to the main window and the About window; changing it is the
 * main window's alone.
 */

import { app, BrowserWindow, ipcMain } from 'electron';

import { mainTranslator, setMainLanguageSource } from './mainTranslator.js';
import { isTrustedSender, trustedHandler, type RendererTarget } from './security.js';
import { readSettings, writeAppLanguage } from './settings.js';

import { CHANNELS, type AppLanguageAnswer, type AppLanguageState } from '../shared/api.js';
import {
  APP_LANGUAGE_CHOICES,
  APP_LANGUAGE_ENABLED,
  createTranslator,
  resolveUiLanguage,
  type AppLanguageChoice,
  type MessageKey,
} from '../shared/i18n/index.js';

type Target = Pick<RendererTarget, 'indexUrl' | 'devServerOrigin'>;

export interface AppLanguageIpcDeps {
  /** Runs after the translator follows a saved change and the window event is sent; a throw never fails the save. */
  readonly onLanguageChanged?: (state: AppLanguageState) => void | Promise<void>;
  /** The main window: may read and change the language. */
  readonly trustedRenderer: Target;
  /** The About window: may read it only. */
  readonly trustedAboutRenderer: Target;
  readonly trustedUpdateRenderer?: Target;
  readonly userDataDir: string;
}

function isChoice(value: unknown): value is AppLanguageChoice {
  return APP_LANGUAGE_CHOICES.some((choice) => choice === value);
}

function stateFor(choice: AppLanguageChoice): AppLanguageState {
  const languages = app.getPreferredSystemLanguages();
  return {
    choice,
    resolved: resolveUiLanguage(choice, languages, APP_LANGUAGE_ENABLED),
    systemLanguage: languages[0] ?? '',
    regionalLocale: app.getSystemLocale(),
    enabled: APP_LANGUAGE_ENABLED,
  };
}

/** The accessor every main-process message goes through; see `mainTranslator.ts`. */
export { mainTranslator };

export function registerAppLanguageIpc(deps: AppLanguageIpcDeps): void {
  setMainLanguageSource({ userDataDir: deps.userDataDir, systemLanguages: () => app.getPreferredSystemLanguages() });
  void mainTranslator();
  const refuse = (current: AppLanguageChoice, key: MessageKey): AppLanguageAnswer => ({
    ok: false,
    message: createTranslator(stateFor(current).resolved)(key),
  });

  ipcMain.handle(CHANNELS.appLanguage, async (event: Parameters<typeof isTrustedSender>[0]) => {
    if (!isTrustedSender(event, deps.trustedRenderer) && !isTrustedSender(event, deps.trustedAboutRenderer) && (deps.trustedUpdateRenderer === undefined || !isTrustedSender(event, deps.trustedUpdateRenderer))) {
      throw new Error("IPC call refused: the sender is not this app's renderer.");
    }
    return stateFor((await readSettings(deps.userDataDir)).appLanguage);
  });

  ipcMain.handle(
    CHANNELS.setAppLanguage,
    trustedHandler(deps.trustedRenderer, async (_event, request: unknown): Promise<AppLanguageAnswer> => {
      const current = (await readSettings(deps.userDataDir)).appLanguage;
      const choice = typeof request === 'object' && request !== null ? (request as { choice?: unknown }).choice : undefined;
      if (!APP_LANGUAGE_ENABLED) return refuse(current, 'preferences.appLanguage.unavailable');
      if (!isChoice(choice)) return refuse(current, 'preferences.appLanguage.invalid');
      try {
        await writeAppLanguage(deps.userDataDir, choice);
      } catch {
        return refuse(current, 'preferences.appLanguage.saveFailed');
      }
      const state = stateFor(choice);
      // The language is saved: nothing after this may fail the answer or skip the broadcast.
      try {
        await mainTranslator();
      } catch (error) {
        process.stderr.write(`dev-team-agents: the main-process language was not refreshed: ${String(error)}\n`);
      }
      for (const window of BrowserWindow.getAllWindows()) {
        if (!window.isDestroyed()) window.webContents.send(CHANNELS.appLanguageChanged, state);
      }
      try {
        await deps.onLanguageChanged?.(state);
      } catch (error) {
        process.stderr.write(`dev-team-agents: a language change callback failed: ${String(error)}\n`);
      }
      return { ok: true, state };
    }),
  );
}
