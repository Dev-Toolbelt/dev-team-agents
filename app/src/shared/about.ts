/** The deliberately small IPC contract of the standalone About window. */

import type { AppLanguageState } from './api.js';
import type { UpdateBridge } from './update.js';

export type AboutUpdateState =
  | { readonly kind: 'checking' }
  | { readonly kind: 'current'; readonly version: string }
  | { readonly kind: 'available'; readonly version: string }
  | { readonly kind: 'downloading'; readonly version: string; readonly percent: number | null }
  | { readonly kind: 'ready'; readonly version: string }
  | { readonly kind: 'restarting'; readonly version: string }
  | { readonly kind: 'unsupported'; readonly reason: 'development' | 'unsigned' | 'platform' | 'release'; readonly releaseUrl: string | null }
  | { readonly kind: 'error'; readonly message: string; readonly releaseUrl: string; readonly code?: 'rate-limit' };

export const RELEASES_PAGE_URL = 'https://github.com/Dev-Toolbelt/dev-team-agents/releases';

export interface AboutFactsView {
  readonly appVersion: string;
  readonly electronVersion: string;
  readonly packaged: boolean;
  readonly codeSigned: boolean;
  readonly cli?: {
    readonly state: 'unresolved' | 'missing' | 'found';
    readonly path: string | null;
    readonly source: string | null;
    readonly storeVersion: string | null;
    readonly jsonContract: number | null;
  };
  readonly mutatingCommandsRun?: readonly string[];
}

export interface AboutBridge {
  readonly integratedUpdate: UpdateBridge;
  facts: () => Promise<AboutFactsView>;
  updateState: () => Promise<AboutUpdateState>;
  checkForAppUpdate: () => Promise<AboutUpdateState>;
  downloadAppUpdate: () => Promise<AboutUpdateState>;
  installAppUpdate: () => Promise<AboutUpdateState>;
  openLink: (kind: AboutLinkKind) => Promise<void>;
  onUpdateState: (listener: (state: AboutUpdateState) => void) => () => void;
  appLanguage: () => Promise<AppLanguageState>;
  onAppLanguageChanged: (listener: (state: AppLanguageState) => void) => () => void;
}

export type AboutLinkKind = 'release' | 'acknowledgments' | 'privacy';

/** What the user sees in every menu, title and About panel. Not the package or bundle id. */
export const DISPLAY_NAME = 'Dev Team Agents';

export const ABOUT_CHANNELS = {
  facts: 'devteam:about-facts',
  updateState: 'devteam:about-update-state',
  checkForUpdate: 'devteam:about-check-for-update',
  downloadUpdate: 'devteam:about-download-update',
  installUpdate: 'devteam:about-install-update',
  openLink: 'devteam:about-open-link',
  updateChanged: 'devteam:about-update-changed',
} as const;
