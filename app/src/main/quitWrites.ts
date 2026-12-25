/**
 * Holds the quit once while settings writes are on their way. The renderer's last save (the
 * workspace tabs) arrives while the windows close, after `before-quit`. One-shot: a write that
 * never settles must not keep the app from quitting.
 */
export interface QuitTarget {
  on(event: 'will-quit', listener: (event: { preventDefault(): void }) => void): unknown;
  quit(): void;
}

export function holdQuitForWrites(app: QuitTarget, hasPending: () => boolean, settle: () => Promise<void>): void {
  let waited = false;
  app.on('will-quit', (event) => {
    if (waited || !hasPending()) return;
    event.preventDefault();
    void settle().finally(() => {
      waited = true;
      app.quit();
    });
  });
}
