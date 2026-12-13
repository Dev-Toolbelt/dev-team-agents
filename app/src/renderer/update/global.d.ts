import type { AppLanguageState } from '../../shared/api.js';
import type { UpdateBridge } from '../../shared/update.js';

declare global {
  interface Window {
    readonly devteamUpdate: UpdateBridge & {
      appLanguage: () => Promise<AppLanguageState>;
      onAppLanguageChanged: (listener: (state: AppLanguageState) => void) => () => void;
    };
  }
}

export {};
