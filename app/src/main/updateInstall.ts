export interface UpdateShutdownDependencies {
  readonly stopWorkflows: () => void;
  readonly terminateCancellable: () => void;
  readonly hasPendingWrites: () => boolean;
  readonly settleWrites: () => Promise<void>;
  readonly hasPendingClipboard: () => boolean;
  readonly settleClipboard: () => Promise<void>;
  readonly install: () => boolean;
  readonly onHandoff: () => void;
  readonly onRejected: () => void;
}

/** Runs the irreversible updater handoff only after the same barriers as a normal quit. */
export async function installAfterSafeShutdown(deps: UpdateShutdownDependencies): Promise<void> {
  deps.stopWorkflows();
  deps.terminateCancellable();
  const waits: Promise<void>[] = [];
  if (deps.hasPendingWrites()) waits.push(deps.settleWrites());
  if (deps.hasPendingClipboard()) waits.push(deps.settleClipboard());
  await Promise.all(waits);
  if (deps.install()) deps.onHandoff();
  else deps.onRejected();
}
