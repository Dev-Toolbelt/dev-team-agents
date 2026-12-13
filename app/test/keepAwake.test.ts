import { EventEmitter } from 'node:events';

import { describe, expect, it, vi } from 'vitest';

import { KeepAwakeController, registerKeepAwakeIpc, releaseKeepAwakeOnAppQuit, releaseKeepAwakeOnSessionEnd, type PowerSaveBlocker } from '../src/main/keepAwake.js';

function blockerFixture(): { readonly blocker: PowerSaveBlocker; readonly started: Set<number>; readonly start: ReturnType<typeof vi.fn>; readonly stop: ReturnType<typeof vi.fn>; readonly isStarted: ReturnType<typeof vi.fn> } {
  const started = new Set<number>();
  const start = vi.fn(() => { started.add(1); return 1; });
  const stop = vi.fn((id: number) => { started.delete(id); return true; });
  const isStarted = vi.fn((id: number) => started.has(id));
  return { blocker: { start, stop, isStarted }, started, start, stop, isStarted };
}

describe('KeepAwakeController', () => {
  it('[spec:autopilot-readiness-settings#S1] starts one confirmed app-suspension blocker and is idempotent', () => {
    const fixture = blockerFixture();
    const controller = new KeepAwakeController(fixture.blocker, 'darwin');

    expect(controller.set(true)).toEqual({ ok: true, state: { active: true, supported: true, platform: 'darwin' } });
    expect(controller.set(true)).toEqual({ ok: true, state: { active: true, supported: true, platform: 'darwin' } });
    expect(fixture.start).toHaveBeenCalledTimes(1);
    expect(fixture.start).toHaveBeenCalledWith('prevent-app-suspension');
  });

  it('[spec:autopilot-readiness-settings#S2] stops the blocker and a new controller starts inactive', () => {
    const fixture = blockerFixture();
    const controller = new KeepAwakeController(fixture.blocker, 'win32');

    controller.set(true);
    expect(controller.set(false)).toEqual({ ok: true, state: { active: false, supported: true, platform: 'win32' } });
    expect(fixture.stop).toHaveBeenCalledWith(1);
    expect(new KeepAwakeController(fixture.blocker, 'win32').state()).toEqual({ active: false, supported: true, platform: 'win32' });
  });

  it('does not start a blocker on unsupported platforms', () => {
    const fixture = blockerFixture();
    const controller = new KeepAwakeController(fixture.blocker, 'linux');

    expect(controller.set(true)).toEqual({ ok: false, message: 'keep_awake_unsupported', state: { active: false, supported: false, platform: 'other' } });
    expect(fixture.start).not.toHaveBeenCalled();
  });

  it('[spec:autopilot-readiness-settings#S3] fails when a started blocker is immediately inactive', () => {
    const fixture = blockerFixture();
    fixture.start.mockImplementation(() => 2);
    const controller = new KeepAwakeController(fixture.blocker, 'darwin');

    expect(controller.set(true)).toEqual({ ok: false, message: 'keep_awake_failed', state: { active: false, supported: true, platform: 'darwin' } });
  });

  it('[spec:autopilot-readiness-settings#S3] returns an unknown state when starting throws', () => {
    const fixture = blockerFixture();
    fixture.start.mockImplementation(() => { throw new Error('unavailable'); });
    const controller = new KeepAwakeController(fixture.blocker, 'darwin');

    expect(controller.set(true)).toEqual({ ok: false, message: 'keep_awake_failed', state: null });
  });

  it('[spec:autopilot-readiness-settings#S3] propagates an unreadable state and never starts a second blocker', () => {
    const fixture = blockerFixture();
    const controller = new KeepAwakeController(fixture.blocker, 'darwin');
    controller.set(true);
    fixture.isStarted.mockImplementation(() => { throw new Error('unknown'); });

    expect(() => controller.state()).toThrow('unknown');
    expect(controller.set(true)).toEqual({ ok: false, message: 'keep_awake_failed', state: null });
    expect(fixture.start).toHaveBeenCalledTimes(1);
  });

  it.each([
    ['throws while still active', (fixture: ReturnType<typeof blockerFixture>) => fixture.stop.mockImplementation(() => { throw new Error('stop'); }), { active: true, supported: true, platform: 'darwin' }],
    ['returns false while still active', (fixture: ReturnType<typeof blockerFixture>) => fixture.stop.mockReturnValue(false), { active: true, supported: true, platform: 'darwin' }],
    ['throws after stopping', (fixture: ReturnType<typeof blockerFixture>) => fixture.stop.mockImplementation(() => { fixture.started.delete(1); throw new Error('stop'); }), { active: false, supported: true, platform: 'darwin' }],
    ['returns false after stopping', (fixture: ReturnType<typeof blockerFixture>) => fixture.stop.mockImplementation(() => { fixture.started.delete(1); return false; }), { active: false, supported: true, platform: 'darwin' }],
  ])('[spec:autopilot-readiness-settings#S3] returns the confirmed post-failure state when stop %s', (_case, arrange, state) => {
    const fixture = blockerFixture();
    const controller = new KeepAwakeController(fixture.blocker, 'darwin');
    controller.set(true);
    arrange(fixture);

    expect(controller.set(false)).toEqual({ ok: false, message: 'keep_awake_failed', state });
    expect(fixture.start).toHaveBeenCalledTimes(1);
  });

  it('[spec:autopilot-readiness-settings#S3] keeps an unconfirmed failed stop retryable without creating a second blocker', () => {
    const fixture = blockerFixture();
    const controller = new KeepAwakeController(fixture.blocker, 'darwin');
    controller.set(true);
    fixture.stop.mockReturnValue(false);
    fixture.isStarted.mockImplementationOnce((id: number) => fixture.started.has(id)).mockImplementationOnce(() => { throw new Error('unknown'); });

    expect(controller.set(false)).toEqual({ ok: false, message: 'keep_awake_failed', state: null });
    fixture.isStarted.mockImplementation((id: number) => fixture.started.has(id));
    expect(controller.set(true)).toEqual({ ok: true, state: { active: true, supported: true, platform: 'darwin' } });
    expect(fixture.start).toHaveBeenCalledTimes(1);
  });

  it('[spec:autopilot-readiness-settings#S3] can retry a failed stop without creating a new blocker', () => {
    const fixture = blockerFixture();
    const controller = new KeepAwakeController(fixture.blocker, 'darwin');
    controller.set(true);
    fixture.stop.mockReturnValueOnce(false);

    expect(controller.set(false)).toMatchObject({ ok: false, state: { active: true } });
    expect(controller.set(false)).toEqual({ ok: true, state: { active: false, supported: true, platform: 'darwin' } });
    expect(fixture.start).toHaveBeenCalledTimes(1);
    expect(fixture.stop).toHaveBeenCalledTimes(2);
  });
});

describe('keep-awake IPC registration', () => {
  function registration() {
    const fixture = blockerFixture();
    const controller = new KeepAwakeController(fixture.blocker, 'darwin');
    const handlers = new Map<string, (event: unknown, raw?: unknown) => unknown>();
    const ipcMain = { handle: vi.fn((channel: string, handler: (event: unknown, raw?: unknown) => unknown) => handlers.set(channel, handler)) };
    registerKeepAwakeIpc({
      ipcMain,
      rendererTarget: { indexUrl: 'file:///app/dist/renderer/index.html', bundleDir: '/bundle', devServerOrigin: null },
      controller,
    });
    return { fixture, handlers };
  }

  function sender(url: string, parent: object | null = null) {
    return { senderFrame: { url, parent } };
  }

  it('accepts a trusted renderer and refuses an untrusted sender', () => {
    const { fixture, handlers } = registration();
    expect(handlers.get('devteam:set-keep-awake')!(sender('file:///app/dist/renderer/index.html'), { enabled: true })).toMatchObject({ ok: true, state: { active: true } });
    expect(() => handlers.get('devteam:set-keep-awake')!(sender('https://example.test'), { enabled: false })).toThrow('IPC call refused');
    expect(fixture.stop).not.toHaveBeenCalled();
  });

  it('rejects invalid payloads before mutating the blocker', () => {
    const { fixture, handlers } = registration();
    expect(handlers.get('devteam:set-keep-awake')!(sender('file:///app/dist/renderer/index.html'), { enabled: 'true' })).toEqual({ ok: false, message: 'keep_awake_invalid', state: { active: false, supported: true, platform: 'darwin' } });
    expect(fixture.start).not.toHaveBeenCalled();
    expect(fixture.stop).not.toHaveBeenCalled();
  });
});

describe('keep-awake cleanup registration', () => {
  it('releases on will-quit and session-end, but not an unrelated event', () => {
    const fixture = blockerFixture();
    const controller = new KeepAwakeController(fixture.blocker, 'darwin');
    const events = new EventEmitter();
    const appTarget = { on: (event: 'will-quit', listener: () => void) => events.on(event, listener) };
    const windowTarget = { on: (event: 'session-end', listener: () => void) => events.on(event, listener) };

    controller.set(true);
    releaseKeepAwakeOnAppQuit(appTarget, controller);
    releaseKeepAwakeOnSessionEnd(windowTarget, controller);
    events.emit('before-quit');
    expect(controller.state().active).toBe(true);
    events.emit('will-quit');
    expect(controller.state().active).toBe(false);
    controller.set(true);
    events.emit('session-end');
    expect(controller.state().active).toBe(false);
  });
});
