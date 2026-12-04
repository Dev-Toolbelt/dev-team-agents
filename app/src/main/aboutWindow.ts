import type { BrowserWindow, BrowserWindowConstructorOptions } from 'electron';

import { ABOUT_CHANNELS, type AboutUpdateState } from '../shared/about.js';
import type { Translate } from '../shared/i18n/index.js';
import type { RendererTarget } from './security.js';

const APP_NAME = 'Dev Team Agents';

export interface AboutWindowDependencies {
  readonly createWindow: (options: BrowserWindowConstructorOptions) => BrowserWindow;
  readonly harden: (contents: Electron.WebContents, target: RendererTarget) => void;
  readonly target: RendererTarget;
  readonly preload: string;
  readonly indexUrl: string;
  readonly packaged: boolean;
  readonly check: () => Promise<AboutUpdateState>;
  readonly translate: () => Translate;
}

/** One focused window: opening it again focuses the existing view and refreshes only safe states. */
export class AboutWindow {
  private value: BrowserWindow | null = null;

  public constructor(private readonly dependencies: AboutWindowDependencies) {}

  public open(): BrowserWindow {
    const existing = this.value;
    if (existing !== null && !existing.isDestroyed()) {
      existing.show();
      existing.focus();
      void this.dependencies.check();
      return existing;
    }
    const window = this.dependencies.createWindow({
      width: 760,
      height: 600,
      minWidth: 560,
      minHeight: 500,
      title: this.dependencies.translate()('about.title', { app: APP_NAME }),
      show: false,
      resizable: true,
      webPreferences: {
        preload: this.dependencies.preload,
        sandbox: true,
        contextIsolation: true,
        nodeIntegration: false,
        webSecurity: true,
        devTools: !this.dependencies.packaged,
      },
    });
    this.value = window;
    this.dependencies.harden(window.webContents, this.dependencies.target);
    window.once('ready-to-show', () => window.show());
    window.on('closed', () => { if (this.value === window) this.value = null; });
    void window.loadURL(this.dependencies.indexUrl);
    void this.dependencies.check();
    return window;
  }

  public send(state: AboutUpdateState): void {
    if (this.value !== null && !this.value.isDestroyed()) this.value.webContents.send(ABOUT_CHANNELS.updateChanged, state);
  }

  /** Sets an open window's title from the current language; does nothing when none is open. */
  public retitle(): void {
    if (this.value !== null && !this.value.isDestroyed()) this.value.setTitle(this.dependencies.translate()('about.title', { app: APP_NAME }));
  }

  public target(): RendererTarget { return this.dependencies.target; }
}
