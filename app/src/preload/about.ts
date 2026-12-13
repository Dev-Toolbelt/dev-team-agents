import { contextBridge, ipcRenderer } from 'electron';

import { CHANNELS, type AppLanguageState } from '../shared/api.js';
import { ABOUT_CHANNELS, type AboutBridge, type AboutLinkKind, type AboutUpdateState } from '../shared/about.js';
import { UPDATE_CHANNELS, type IntegratedUpdateSnapshot, type UpdateBridge } from '../shared/update.js';

function updateBridge(): UpdateBridge {
  return { updateSnapshot: () => ipcRenderer.invoke(UPDATE_CHANNELS.snapshot), checkForIntegratedUpdate: () => ipcRenderer.invoke(UPDATE_CHANNELS.check), startIntegratedUpdate: () => ipcRenderer.invoke(UPDATE_CHANNELS.start), retryIntegratedUpdate: () => ipcRenderer.invoke(UPDATE_CHANNELS.retry), setAutomaticUpdates: (enabled) => ipcRenderer.invoke(UPDATE_CHANNELS.setAutomatic, enabled), onIntegratedUpdateChanged: (listener) => { const handler = (_event: Electron.IpcRendererEvent, snapshot: IntegratedUpdateSnapshot) => listener(snapshot); ipcRenderer.on(UPDATE_CHANNELS.changed, handler); return () => ipcRenderer.removeListener(UPDATE_CHANNELS.changed, handler); } };
}

const bridge: AboutBridge = {
  integratedUpdate: updateBridge(),
  facts: () => ipcRenderer.invoke(ABOUT_CHANNELS.facts),
  updateState: () => ipcRenderer.invoke(ABOUT_CHANNELS.updateState),
  checkForAppUpdate: () => ipcRenderer.invoke(ABOUT_CHANNELS.checkForUpdate),
  downloadAppUpdate: () => ipcRenderer.invoke(ABOUT_CHANNELS.downloadUpdate),
  installAppUpdate: () => ipcRenderer.invoke(ABOUT_CHANNELS.installUpdate),
  openLink: (kind: AboutLinkKind) => ipcRenderer.invoke(ABOUT_CHANNELS.openLink, kind),
  onUpdateState: (listener) => {
    const handler = (_event: Electron.IpcRendererEvent, state: AboutUpdateState) => listener(state);
    ipcRenderer.on(ABOUT_CHANNELS.updateChanged, handler);
    return () => ipcRenderer.removeListener(ABOUT_CHANNELS.updateChanged, handler);
  },
  appLanguage: () => ipcRenderer.invoke(CHANNELS.appLanguage),
  onAppLanguageChanged: (listener) => {
    const handler = (_event: Electron.IpcRendererEvent, state: AppLanguageState) => listener(state);
    ipcRenderer.on(CHANNELS.appLanguageChanged, handler);
    return () => ipcRenderer.removeListener(CHANNELS.appLanguageChanged, handler);
  },
};

contextBridge.exposeInMainWorld('devteamAbout', bridge);
