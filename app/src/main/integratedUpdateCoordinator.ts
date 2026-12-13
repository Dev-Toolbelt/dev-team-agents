import type { IntegratedUpdateSnapshot, UpdateComponent, UpdateProgress } from '../shared/update.js';
import { compareSemver } from './integratedUpdateSecurity.js';

export interface IntegratedUpdatePlan {
  readonly versions: IntegratedUpdateSnapshot['versions'];
  readonly cliNeedsUpdate: boolean;
  readonly coreNeedsUpdate: boolean;
  readonly appNeedsUpdate: boolean;
  readonly minAppVersion: string | null;
  readonly blockedReason?: string;
  readonly blockedComponents?: IntegratedUpdateSnapshot['blockedComponents'];
}
export interface IntegratedUpdatePorts {
  readonly automaticUpdates: () => Promise<boolean>;
  readonly discover: () => Promise<IntegratedUpdatePlan>;
  /** Must return the version electron-updater has downloaded and verified, or null. */
  readonly prepareApp: () => Promise<string | null>;
  readonly waitForIdle: () => Promise<void>;
  /** Synchronous final recheck closes the idle-await to reservation race. */
  readonly isIdle?: () => boolean;
  readonly acquireMutationLease: () => Promise<boolean>;
  readonly releaseMutationLease: () => void;
  readonly installCli: () => Promise<void>;
  /** Re-resolve after the swap; stale configured paths are never trusted. */
  readonly rereadCliVersion: () => Promise<string | null>;
  /** The core command reports the actual activated version, never an assumed discovery target. */
  readonly updateCore: () => Promise<{ readonly version: string; readonly hasProblems: boolean }>;
  readonly restartApp: () => Promise<void>;
}

const indeterminate: UpdateProgress = Object.freeze({ kind: 'indeterminate' });

/** Main-owned serial coordinator. It has no renderer-controlled URLs, paths or commands. */
export class IntegratedUpdateCoordinator {
  private snapshot: IntegratedUpdateSnapshot = emptySnapshot(false);
  private readonly listeners = new Set<(snapshot: IntegratedUpdateSnapshot) => void>();
  private recoveryRequired = false;
  private inFlight: Promise<IntegratedUpdateSnapshot> | null = null;

  public constructor(private readonly ports: IntegratedUpdatePorts) {}
  public current(): IntegratedUpdateSnapshot { return this.snapshot; }
  public subscribe(listener: (snapshot: IntegratedUpdateSnapshot) => void): () => void { this.listeners.add(listener); return () => this.listeners.delete(listener); }
  /** A renderer check is strictly discovery; it never mutates even after opt-in. */
  public async check(): Promise<IntegratedUpdateSnapshot> { return this.run('check'); }
  /** Startup alone may turn a prior explicit opt-in into a mutation attempt. */
  public async automatic(): Promise<IntegratedUpdateSnapshot> { return (await this.ports.automaticUpdates()) ? this.run('automatic') : this.run('check'); }
  public async start(): Promise<IntegratedUpdateSnapshot> { return this.run('manual'); }
  /** The installer reports only transport measurements; install/core remain indeterminate. */
  public reportCliStage(stage: 'downloading' | 'installing'): void {
    this.set({ ...this.snapshot, phase: stage === 'downloading' ? 'downloading-cli' : 'installing-cli', progress: indeterminate });
  }
  public reportCliProgress(transferred: number, total: number, bytesPerSecond: number): void {
    if (total <= 0 || transferred < 0 || bytesPerSecond < 0) return;
    const percent = Math.min(100, Math.floor((transferred / total) * 100));
    const remaining = Math.max(0, total - transferred);
    this.set({ ...this.snapshot, phase: 'downloading-cli', progress: { kind: 'determinate', transferred, total, bytesPerSecond, etaSeconds: bytesPerSecond > 0 ? Math.ceil(remaining / bytesPerSecond) : null, percent } });
  }
  public setAutomaticUpdates(enabled: boolean): IntegratedUpdateSnapshot { return this.set({ ...this.snapshot, automaticUpdates: enabled }); }
  /** Called only when the safe-shutdown handoff rejects after a restart was requested. */
  public releaseAfterRejectedHandoff(): void {
    this.set({ ...this.snapshot, phase: this.snapshot.completed.length === 0 ? 'error' : 'partial', errorCode: 'update_app_handoff_rejected', retryable: true });
    this.ports.releaseMutationLease();
  }

  private async run(mode: 'check' | 'automatic' | 'manual'): Promise<IntegratedUpdateSnapshot> {
    if (this.recoveryRequired) return this.snapshot;
    if (this.inFlight !== null) return this.inFlight;
    this.inFlight = this.attempt(mode).finally(() => { this.inFlight = null; });
    return this.inFlight;
  }

  private async attempt(mode: 'check' | 'automatic' | 'manual'): Promise<IntegratedUpdateSnapshot> {
    const automaticUpdates = await this.ports.automaticUpdates();
    this.set({ ...emptySnapshot(automaticUpdates), phase: 'checking' });
    let plan: IntegratedUpdatePlan;
    try { plan = await this.ports.discover(); } catch { return this.fail([], 'update_check_failed'); }
    this.set({ ...this.snapshot, ...(plan.blockedComponents === undefined ? {} : { blockedComponents: plan.blockedComponents }) });
    if (plan.blockedReason !== undefined && !plan.appNeedsUpdate) return this.set({ ...this.snapshot, phase: 'blocked', versions: plan.versions, errorCode: plan.blockedReason, retryable: true });
    const needsMutation = plan.cliNeedsUpdate || plan.coreNeedsUpdate || plan.appNeedsUpdate;
    if (!needsMutation) return this.set({ ...this.snapshot, phase: 'current', versions: plan.versions });
    if (mode === 'check') return this.set({ ...this.snapshot, phase: automaticUpdates ? 'available' : 'consent-required', versions: plan.versions, retryable: true });
    if (mode === 'automatic' && !await this.ports.automaticUpdates()) return this.set({ ...this.snapshot, phase: 'consent-required', versions: plan.versions, retryable: true });
    if (plan.appNeedsUpdate) {
      const target = plan.versions.app.target;
      if (target === null) return this.set({ ...this.snapshot, phase: 'blocked', versions: plan.versions, errorCode: 'update_app_target_missing', retryable: true });
      this.set({ ...this.snapshot, phase: 'preparing-app', versions: plan.versions });
      let prepared: string | null;
      try { prepared = await this.ports.prepareApp(); } catch { return this.fail([], 'update_app_prepare_failed'); }
      if (prepared === null || compareSemver(prepared, target) < 0 || (plan.minAppVersion !== null && compareSemver(prepared, plan.minAppVersion) < 0)) {
        return this.set({ ...this.snapshot, phase: 'blocked', versions: plan.versions, errorCode: 'update_app_minimum_not_met', retryable: true });
      }
    } else if (plan.minAppVersion !== null) {
      const installed = plan.versions.app.installed;
      const compatible = installed !== null && compareSemver(installed, plan.minAppVersion) >= 0;
      if (!compatible) {
        this.set({ ...this.snapshot, phase: 'preparing-app', versions: plan.versions });
        return this.set({ ...this.snapshot, phase: 'blocked', versions: plan.versions, errorCode: 'update_app_minimum_not_met', retryable: true });
      }
    }
    if (mode === 'automatic' && !await this.ports.automaticUpdates()) return this.set({ ...this.snapshot, phase: 'consent-required', versions: plan.versions, retryable: true });
    const completed: UpdateComponent[] = [];
    let handoffRequested = false;
    let cleanupUncertain = false;
    this.set({ ...this.snapshot, phase: 'waiting-for-idle', versions: plan.versions });
    do { await this.ports.waitForIdle(); } while (this.ports.isIdle?.() === false);
    if (!await this.ports.acquireMutationLease()) return this.set({ ...this.snapshot, phase: 'blocked', versions: plan.versions, errorCode: 'update_mutation_busy', retryable: true });
    try {
      if (plan.cliNeedsUpdate || plan.coreNeedsUpdate || plan.appNeedsUpdate) {
        if (mode === 'automatic' && !await this.ports.automaticUpdates()) return this.set({ ...this.snapshot, phase: 'consent-required', versions: plan.versions, retryable: true });
      }
      if (plan.cliNeedsUpdate) {
        if (mode === 'automatic' && !await this.ports.automaticUpdates()) return this.set({ ...this.snapshot, phase: 'consent-required', versions: plan.versions, retryable: true });
        this.set({ ...this.snapshot, phase: 'installing-cli', versions: plan.versions });
        try { await this.ports.installCli(); }
        catch (error) {
          if (error instanceof Error && error.message === 'update_cli_process_cleanup_failed') {
            cleanupUncertain = true;
            this.recoveryRequired = true;
            return this.set({ ...this.snapshot, phase: 'partial', errorCode: error.message, retryable: false, completed });
          }
          // An installer may replace the binary before failing. A missing identity is
          // uncertainty, never evidence that the old installation was preserved.
          const observed = await this.ports.rereadCliVersion().catch(() => null);
          if (observed === null) return this.set({ ...this.snapshot, phase: 'partial', versions: { ...this.snapshot.versions, cli: { ...this.snapshot.versions.cli, installed: null } }, completed, errorCode: 'update_cli_installation_uncertain', retryable: true });
          if (observed !== plan.versions.cli.installed) {
            completed.push('cli');
            this.set({ ...this.snapshot, versions: { ...this.snapshot.versions, cli: { ...this.snapshot.versions.cli, installed: observed } }, completed });
          }
          throw error;
        }
        // The swap is an irreversible boundary even when the following probe fails.
        completed.push('cli');
        const version = await this.ports.rereadCliVersion();
        if (version === null || (plan.versions.cli.target !== null && compareSemver(version, plan.versions.cli.target) < 0)) throw new Error('update_cli_reresolve_failed');
        this.set({ ...this.snapshot, versions: { ...plan.versions, cli: { ...plan.versions.cli, installed: version } }, completed });
      }
      if (plan.coreNeedsUpdate) { if (mode === 'automatic' && !await this.ports.automaticUpdates()) return this.set({ ...this.snapshot, phase: 'consent-required', versions: this.snapshot.versions, completed, retryable: true }); this.set({ ...this.snapshot, phase: 'updating-core', versions: this.snapshot.versions, completed }); const activated = await this.ports.updateCore(); completed.push('core'); this.set({ ...this.snapshot, versions: { ...this.snapshot.versions, core: { ...this.snapshot.versions.core, installed: activated.version } }, completed }); if (activated.hasProblems) throw new Error('update_core_sync_incomplete'); }
      if (!plan.appNeedsUpdate) return this.set({ ...this.snapshot, phase: 'current', versions: this.snapshot.versions, completed, retryable: false });
      if (mode === 'automatic' && !await this.ports.automaticUpdates()) return this.set({ ...this.snapshot, phase: 'consent-required', versions: this.snapshot.versions, completed, retryable: true });
      this.set({ ...this.snapshot, phase: 'ready-to-restart', versions: this.snapshot.versions, completed, retryable: false });
      this.set({ ...this.snapshot, phase: 'restarting', versions: this.snapshot.versions, completed, retryable: false });
      await this.ports.restartApp();
      handoffRequested = true;
      return this.snapshot;
    } catch (error) { return this.fail(completed, error instanceof Error && /^update_[a-z0-9_]+$/.test(error.message) ? error.message : 'update_mutation_failed'); }
    finally { if (!handoffRequested && !cleanupUncertain) this.ports.releaseMutationLease(); }
  }

  private fail(completed: readonly UpdateComponent[], errorCode: string): IntegratedUpdateSnapshot { return this.set({ ...this.snapshot, phase: completed.length === 0 ? 'error' : 'partial', completed, errorCode, retryable: true }); }
  private set(snapshot: IntegratedUpdateSnapshot): IntegratedUpdateSnapshot { this.snapshot = Object.freeze({ ...snapshot, completed: Object.freeze([...snapshot.completed]), progress: snapshot.progress }); for (const listener of this.listeners) listener(this.snapshot); return this.snapshot; }
}

function emptySnapshot(automaticUpdates: boolean): IntegratedUpdateSnapshot {
  return { phase: 'idle', automaticUpdates, versions: { app: { installed: null, target: null }, cli: { installed: null, target: null }, core: { installed: null, target: null } }, completed: [], progress: indeterminate, errorCode: null, retryable: false };
}
