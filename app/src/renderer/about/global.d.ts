import type { AboutBridge } from '../../shared/about.js';

declare global {
  interface Window {
    readonly devteamAbout: AboutBridge;
  }
}

export {};
