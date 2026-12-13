import { CHANNELS, type KeepAwakeAnswer, type KeepAwakePlatform, type KeepAwakeState } from '../shared/api.js';
import { trustedHandler, type RendererTarget } from './security.js';
import type { IpcMain } from 'electron';

export interface PowerSaveBlocker {
  start: (type: 'prevent-app-suspension') => number;
  stop: (id: number) => boolean;
  isStarted: (id: number) => boolean;
}

export interface KeepAwakeIpcRegistration {
  readonly ipcMain: Pick<IpcMain, 'handle'>;
  readonly rendererTarget: RendererTarget;
  readonly controller: KeepAwakeController;
}

export interface AppQuitTarget {
  on: (event: 'will-quit', listener: () => void) => void;
}

export interface SessionEndTarget {
  on: (event: 'session-end', listener: () => void) => void;
}

const platformFor = (value: NodeJS.Platform): KeepAwakePlatform => value === 'darwin' || value === 'win32' ? value : 'other';

export class KeepAwakeController {
  private blockerId: number | null = null;

  public constructor(private readonly blocker: PowerSaveBlocker, private readonly platform: NodeJS.Platform = process.platform) {}

  public state(): KeepAwakeState {
    if (this.blockerId !== null && !this.blocker.isStarted(this.blockerId)) this.blockerId = null;
    return { active: this.blockerId !== null, supported: this.platform === 'darwin' || this.platform === 'win32', platform: platformFor(this.platform) };
  }

  public set(enabled: boolean): KeepAwakeAnswer {
    if (!this.supported()) return { ok: false, message: 'keep_awake_unsupported', state: this.snapshot(false) };
    try {
      if (enabled) {
        if (this.blockerId === null) this.blockerId = this.blocker.start('prevent-app-suspension');
        const state = this.state();
        if (!state.active) return { ok: false, message: 'keep_awake_failed', state };
        return { ok: true, state };
      } else {
        const state = this.stop();
        return { ok: true, state };
      }
    } catch {
      return this.failed();
    }
  }

  public release(): void {
    try { this.stop(); } catch { /* Shutdown must not throw. */ }
  }

  private stop(): KeepAwakeState {
    const id = this.blockerId;
    if (id === null) return this.snapshot(false);
    if (!this.blocker.isStarted(id)) {
      this.blockerId = null;
      return this.snapshot(false);
    }
    if (!this.blocker.stop(id)) throw new Error('keep_awake_stop_failed');
    if (this.blocker.isStarted(id)) throw new Error('keep_awake_still_started');
    this.blockerId = null;
    return this.snapshot(false);
  }

  private supported(): boolean {
    return this.platform === 'darwin' || this.platform === 'win32';
  }

  private snapshot(active: boolean): KeepAwakeState {
    return { active, supported: this.supported(), platform: platformFor(this.platform) };
  }

  private failed(): KeepAwakeAnswer {
    if (this.blockerId === null) return { ok: false, message: 'keep_awake_failed', state: null };
    try {
      return { ok: false, message: 'keep_awake_failed', state: this.state() };
    } catch {
      return { ok: false, message: 'keep_awake_failed', state: null };
    }
  }
}

/** Releases the request only after Electron begins an actual application quit. */
export function releaseKeepAwakeOnAppQuit(target: AppQuitTarget, controller: KeepAwakeController): void {
  target.on('will-quit', () => controller.release());
}

/** Releases the request when the operating system ends the window session. */
export function releaseKeepAwakeOnSessionEnd(target: SessionEndTarget, controller: KeepAwakeController): void {
  target.on('session-end', () => controller.release());
}

/** Register only the two named keep-awake operations behind the caller's trusted-handler guard. */
export function registerKeepAwakeIpc(registration: KeepAwakeIpcRegistration): void {
  const { ipcMain, rendererTarget, controller } = registration;
  ipcMain.handle(CHANNELS.keepAwakeState, trustedHandler(rendererTarget, () => controller.state()));
  ipcMain.handle(CHANNELS.setKeepAwake, trustedHandler(rendererTarget, (_event, raw: unknown) => {
    if (
      typeof raw !== 'object'
      || raw === null
      || Array.isArray(raw)
      || Object.keys(raw).length !== 1
      || !Object.hasOwn(raw, 'enabled')
      || typeof (raw as { readonly enabled?: unknown }).enabled !== 'boolean'
    ) {
      return { ok: false, message: 'keep_awake_invalid', state: controller.state() };
    }
    return controller.set((raw as { readonly enabled: boolean }).enabled);
  }));
}
