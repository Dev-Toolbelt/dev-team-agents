import { contextBridge, ipcRenderer } from 'electron';

import { UPDATE_CHANNELS, type UpdateBridge, type IntegratedUpdateSnapshot } from '../shared/update.js';
import { CHANNELS, type AppLanguageState } from '../shared/api.js';

const bridge: UpdateBridge & {
  appLanguage: () => Promise<AppLanguageState>;
  onAppLanguageChanged: (listener: (state: AppLanguageState) => void) => () => void;
} = {
  updateSnapshot: () => ipcRenderer.invoke(UPDATE_CHANNELS.snapshot),
  checkForIntegratedUpdate: () => ipcRenderer.invoke(UPDATE_CHANNELS.check),
  startIntegratedUpdate: () => ipcRenderer.invoke(UPDATE_CHANNELS.start),
  retryIntegratedUpdate: () => ipcRenderer.invoke(UPDATE_CHANNELS.retry),
  setAutomaticUpdates: (enabled) => ipcRenderer.invoke(UPDATE_CHANNELS.setAutomatic, enabled),
  onIntegratedUpdateChanged: (listener) => {
    const handler = (_event: Electron.IpcRendererEvent, snapshot: IntegratedUpdateSnapshot) => listener(snapshot);
    ipcRenderer.on(UPDATE_CHANNELS.changed, handler);
    return () => ipcRenderer.removeListener(UPDATE_CHANNELS.changed, handler);
  },
  appLanguage: () => ipcRenderer.invoke(CHANNELS.appLanguage),
  onAppLanguageChanged: (listener) => {
    const handler = (_event: Electron.IpcRendererEvent, state: AppLanguageState) => listener(state);
    ipcRenderer.on(CHANNELS.appLanguageChanged, handler);
    return () => ipcRenderer.removeListener(CHANNELS.appLanguageChanged, handler);
  },
};

contextBridge.exposeInMainWorld('devteamUpdate', bridge);
