/**
 * The two channels of the persisted workspace tabs (ADR-0124). What the renderer sends is never
 * written as it is: `normalizeNavigationState` rebuilds it from the model's own fields. Tabs of
 * projects that are not listed are kept; dropping them is the renderer's decision.
 */

import type { IpcMain } from 'electron';

import { CHANNELS } from '../shared/api.js';
import { normalizeNavigationState, type NavigationState, type NavigationStateAnswer } from '../shared/navigationState.js';
import { currentMainTranslator } from './mainTranslator.js';
import { trustedHandler, type RendererTarget } from './security.js';
import { readSettings, writeNavigationState } from './settings.js';

export interface NavigationIpcDeps {
  readonly ipcMain: Pick<IpcMain, 'handle'>;
  readonly rendererTarget: Pick<RendererTarget, 'indexUrl' | 'devServerOrigin'>;
  readonly userDataDir: string;
}

export function registerNavigationIpc(deps: NavigationIpcDeps): void {
  const handle = (channel: string, listener: Parameters<typeof trustedHandler>[1]): void =>
    deps.ipcMain.handle(channel, trustedHandler(deps.rendererTarget, listener));

  handle(CHANNELS.navigationState, async (): Promise<NavigationState> => (await readSettings(deps.userDataDir)).navigation);

  handle(CHANNELS.saveNavigationState, async (_event, raw: unknown): Promise<NavigationStateAnswer> => {
    const state = normalizeNavigationState(raw);
    try {
      await writeNavigationState(deps.userDataDir, state);
    } catch (error) {
      const reason = error instanceof Error ? error.message : String(error);
      return { ok: false, message: currentMainTranslator()('dialog.navigation.notSaved', { reason }) };
    }
    return { ok: true, state };
  });
}
