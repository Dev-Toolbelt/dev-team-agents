/** Shared, renderer-safe contract for the integrated App, CLI and core updater. */

export type UpdateComponent = 'app' | 'cli' | 'core';

export type UpdateProgress =
  | { readonly kind: 'indeterminate' }
  | {
      readonly kind: 'determinate';
      readonly transferred: number;
      readonly total: number;
      readonly bytesPerSecond: number;
      readonly etaSeconds: number | null;
      readonly percent: number;
    };

export type IntegratedUpdatePhase =
  | 'idle'
  | 'checking'
  | 'available'
  | 'consent-required'
  | 'preparing-app'
  | 'downloading-cli'
  | 'waiting-for-idle'
  | 'installing-cli'
  | 'updating-core'
  | 'ready-to-restart'
  | 'restarting'
  | 'current'
  | 'blocked'
  | 'partial'
  | 'error';

export interface IntegratedUpdateVersions {
  readonly app: { readonly installed: string | null; readonly target: string | null };
  readonly cli: { readonly installed: string | null; readonly target: string | null };
  readonly core: { readonly installed: string | null; readonly target: string | null };
}

export interface IntegratedUpdateSnapshot {
  readonly phase: IntegratedUpdatePhase;
  readonly automaticUpdates: boolean;
  readonly versions: IntegratedUpdateVersions;
  readonly completed: readonly UpdateComponent[];
  /** Components withheld while another eligible component may still update. */
  readonly blockedComponents?: Partial<Readonly<Record<UpdateComponent, string>>>;
  readonly progress: UpdateProgress;
  readonly errorCode: string | null;
  readonly retryable: boolean;
}

export const UPDATE_CHANNELS = {
  snapshot: 'devteam:update-snapshot',
  check: 'devteam:update-check',
  start: 'devteam:update-start',
  retry: 'devteam:update-retry',
  setAutomatic: 'devteam:update-set-automatic',
  changed: 'devteam:update-changed',
} as const;

export interface UpdateBridge {
  updateSnapshot: () => Promise<IntegratedUpdateSnapshot>;
  checkForIntegratedUpdate: () => Promise<IntegratedUpdateSnapshot>;
  startIntegratedUpdate: () => Promise<IntegratedUpdateSnapshot>;
  retryIntegratedUpdate: () => Promise<IntegratedUpdateSnapshot>;
  setAutomaticUpdates: (enabled: boolean) => Promise<IntegratedUpdateSnapshot>;
  onIntegratedUpdateChanged: (listener: (snapshot: IntegratedUpdateSnapshot) => void) => () => void;
}
