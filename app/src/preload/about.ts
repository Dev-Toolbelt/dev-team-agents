import { contextBridge, ipcRenderer } from 'electron';

import { ABOUT_CHANNELS, type AboutBridge, type AboutLinkKind, type AboutUpdateState } from '../shared/about.js';

const bridge: AboutBridge = {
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
};

contextBridge.exposeInMainWorld('devteamAbout', bridge);
