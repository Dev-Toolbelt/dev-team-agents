import type * as fsPromises from 'node:fs/promises';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { holdQuitForWrites } from '../src/main/quitWrites.js';
import { hasPendingSettingsWrites, settleSettingsWrites, writeOpenAtLogin } from '../src/main/settings.js';

// A disk that never answers: the write stays pending for good.
vi.mock('node:fs/promises', async (importOriginal) => ({
  ...(await importOriginal<typeof fsPromises>()),
  readFile: () => new Promise<never>(() => undefined),
}));

afterEach(() => {
  vi.useRealTimers();
});

describe('quitting with a write that never settles', () => {
  it('holds the quit once, then lets it through', async () => {
    // Arrange
    vi.useFakeTimers();
    let willQuit: (event: { preventDefault(): void }) => void = () => undefined;
    const prevented = vi.fn();
    const quit = vi.fn(() => willQuit({ preventDefault: prevented }));
    holdQuitForWrites(
      { on: (_event, listener) => (willQuit = listener), quit },
      hasPendingSettingsWrites,
      () => settleSettingsWrites(1_000),
    );
    void writeOpenAtLogin('/nowhere', true);

    // Act
    willQuit({ preventDefault: prevented });
    await vi.advanceTimersByTimeAsync(5_000);

    // Assert
    expect(hasPendingSettingsWrites()).toBe(true);
    expect(prevented).toHaveBeenCalledOnce();
    expect(quit).toHaveBeenCalledOnce();
  });
});
