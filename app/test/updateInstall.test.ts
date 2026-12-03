import { describe, expect, it, vi } from 'vitest';

import { installAfterSafeShutdown } from '../src/main/updateInstall.js';

describe('installAfterSafeShutdown', () => {
  it('stops workflows, settles writes and secrets, then invokes the updater once', async () => {
    const order: string[] = [];
    let releaseWrites!: () => void;
    let releaseClipboard!: () => void;
    const writes = new Promise<void>((resolve) => { releaseWrites = resolve; });
    const clipboard = new Promise<void>((resolve) => { releaseClipboard = resolve; });
    const stopWorkflows = vi.fn(() => order.push('workflows'));
    const terminateCancellable = vi.fn(() => order.push('terminate'));
    const settleWrites = vi.fn(async () => { order.push('writes'); await writes; });
    const settleClipboard = vi.fn(async () => { order.push('clipboard'); await clipboard; });
    const install = vi.fn(() => true);
    const onHandoff = vi.fn(() => order.push('handoff'));
    const onRejected = vi.fn();
    const pending = installAfterSafeShutdown({
      stopWorkflows,
      terminateCancellable,
      hasPendingWrites: () => true,
      settleWrites,
      hasPendingClipboard: () => true,
      settleClipboard,
      install,
      onHandoff,
      onRejected,
    });

    expect(order).toEqual(['workflows', 'terminate', 'writes', 'clipboard']);
    expect(install).not.toHaveBeenCalled();
    releaseWrites();
    await Promise.resolve();
    expect(install).not.toHaveBeenCalled();
    releaseClipboard();
    await pending;
    expect(install).toHaveBeenCalledOnce();
    expect(onHandoff).toHaveBeenCalledOnce();
    expect(onRejected).not.toHaveBeenCalled();
  });

  it('keeps services active when updater handoff is rejected', async () => {
    const onHandoff = vi.fn();
    const onRejected = vi.fn();
    await installAfterSafeShutdown({
      stopWorkflows: vi.fn(),
      terminateCancellable: vi.fn(),
      hasPendingWrites: () => false,
      settleWrites: vi.fn(() => Promise.resolve()),
      hasPendingClipboard: () => false,
      settleClipboard: vi.fn(() => Promise.resolve()),
      install: () => false,
      onHandoff,
      onRejected,
    });
    expect(onHandoff).not.toHaveBeenCalled();
    expect(onRejected).toHaveBeenCalledOnce();
  });
});
