/**
 * The IPC channels for the app language: the main process owns the state (contract,
 * Interfaces section). Kept apart from `ipc.ts` because none of these run a CLI command.
 *
 * The renderer supplies one value, a choice, and it is re-checked here: a type is a
 * compile-time claim and this is a process boundary (ADR-0046). A failed write changes
 * nothing, and the message sent back never names a folder.
 */

import { app, BrowserWindow, ipcMain } from 'electron';

import { readSettings, writeAppLanguage } from './settings.js';
import { trustedHandler, type RendererTarget } from './security.js';

import { CHANNELS, type AppLanguageAnswer, type AppLanguageState } from '../shared/api.js';
import { APP_LANGUAGE_CHOICES, APP_LANGUAGE_ENABLED, resolveUiLanguage, type AppLanguageChoice } from '../shared/i18n/index.js';

export interface AppLanguageIpcDeps {
  /** Who may call these channels; see `trustedHandler` in `security.ts`. */
  readonly trustedRenderer: Pick<RendererTarget, 'indexUrl' | 'devServerOrigin'>;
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

export function registerAppLanguageIpc(deps: AppLanguageIpcDeps): void {
  const handle = (channel: string, listener: Parameters<typeof trustedHandler>[1]): void =>
    ipcMain.handle(channel, trustedHandler(deps.trustedRenderer, listener));

  handle(CHANNELS.appLanguage, async () => stateFor((await readSettings(deps.userDataDir)).appLanguage));

  handle(CHANNELS.setAppLanguage, async (_event, request: unknown): Promise<AppLanguageAnswer> => {
    const choice = typeof request === 'object' && request !== null ? (request as { choice?: unknown }).choice : undefined;
    if (!APP_LANGUAGE_ENABLED) return { ok: false, message: 'The app language cannot be changed in this build.' };
    if (!isChoice(choice)) return { ok: false, message: 'That is not an app language this app offers.' };
    try {
      await writeAppLanguage(deps.userDataDir, choice);
    } catch {
      return { ok: false, message: 'The language could not be saved. Nothing was changed.' };
    }
    const state = stateFor(choice);
    for (const window of BrowserWindow.getAllWindows()) {
      if (!window.isDestroyed()) window.webContents.send(CHANNELS.appLanguageChanged, state);
    }
    return { ok: true, state };
  });
}
