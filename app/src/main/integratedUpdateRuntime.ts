import { IntegratedUpdateCoordinator, type IntegratedUpdatePorts, type IntegratedUpdatePlan } from './integratedUpdateCoordinator.js';
import { MutationGate } from './mutationGate.js';

export type ManagedChannel = 'homebrew' | 'local' | 'custom';
export type CliSource = 'configured' | 'path' | 'homebrew' | 'winget' | 'installer';

export function managedChannel(platform: NodeJS.Platform, source: CliSource): ManagedChannel {
  if (source === 'configured' || source === 'path') return 'custom';
  if (source === 'homebrew') return 'homebrew';
  if (source === 'installer' || (platform === 'win32' && source === 'winget')) return 'local';
  return 'custom';
}

export interface IntegratedUpdateRuntime {
  readonly coordinator: IntegratedUpdateCoordinator;
  readonly mutationBlocked: () => boolean;
  readonly tryEnterMutation: (continuation?: boolean) => (() => void) | null;
}

/** Composition-root helper: one lease gates all normal writes while this coordinator mutates. */
export function createIntegratedUpdateRuntime(ports: Omit<IntegratedUpdatePorts, 'acquireMutationLease' | 'releaseMutationLease'>): IntegratedUpdateRuntime {
  const gate = new MutationGate();
  const coordinator = new IntegratedUpdateCoordinator({
    ...ports,
    acquireMutationLease: () => gate.acquireExclusive(),
    releaseMutationLease: () => gate.releaseExclusive(),
  });
  return { coordinator, mutationBlocked: () => gate.isExclusive(), tryEnterMutation: (continuation) => gate.tryEnter(continuation) };
}

export function customPathPlan(plan: IntegratedUpdatePlan, source: CliSource): IntegratedUpdatePlan {
  return source === 'configured' || source === 'path' ? { ...plan, blockedReason: 'update_cli_custom_path_blocked' } : plan;
}
