/**
 * The Environment tab's pure presentation rules (ADR-0081): sizes, uptimes, the disabled reasons of
 * Stop and Clean, and what each settled action tells the user.
 */
import { describe, expect, it } from 'vitest';

import {
  cleanDisabledReason,
  cleanFeedback,
  COPY,
  engineLine,
  formatBytes,
  formatUptime,
  logServices,
  logsFailureMessage,
  orderStacks,
  stopDisabledReason,
  stopFeedback,
} from '../src/renderer/docker/format.js';
import type { DockerCleanBody, DockerEngine, DockerStack, DockerStatus, DockerStopBody } from '../src/shared/api.js';

const ENGINE: DockerEngine = {
  available: true,
  reason: null,
  product: 'orbstack',
  context: 'orbstack',
  endpoint: null,
  remote: false,
  server_version: '27.3',
  compose_version: '2.29',
};
const stack = (overrides: Partial<DockerStack> = {}): DockerStack => ({
  project: 'app',
  working_dir: '/p',
  worktree: null,
  isolated: false,
  orphan: false,
  shared_name: false,
  services: [{ service: 'web', container: 'c', state: 'running', health: null, ports: [], started_at: null, uptime_seconds: 1 }],
  ...overrides,
});
const status = (overrides: Partial<DockerStatus> = {}): DockerStatus => ({ engine: ENGINE, stacks: [stack()], orphans: [], warnings: [], ...overrides });
const okResult = <T>(data: T) => ({ ok: true as const, outcome: 'success' as const, data, command: 'devteam docker', durationMs: 1 });

describe('sizes and times', () => {
  it('[spec:docker-integration#S53] formats bytes in base 1024 and an absent value as a dash', () => {
    expect(formatBytes(0)).toBe('0 B');
    expect(formatBytes(512)).toBe('512 B');
    expect(formatBytes(1536)).toBe('1.5 KB');
    expect(formatBytes(1.5 * 1024 ** 3)).toBe('1.5 GB');
    for (const bad of [null, undefined, -1, NaN, Infinity]) expect(formatBytes(bad)).toBe('—');
  });

  it('[spec:docker-integration#S53] formats uptime with two units at most', () => {
    expect(formatUptime(45)).toBe('45s');
    expect(formatUptime(720)).toBe('12m');
    expect(formatUptime(3 * 3600 + 20 * 60)).toBe('3h 20m');
    expect(formatUptime(2 * 86_400 + 4 * 3600)).toBe('2d 4h');
    expect(formatUptime(null)).toBe('—');
    expect(formatUptime(-3)).toBe('—');
  });

  it('[spec:docker-integration#S53] names the engine from its known fields and leaves out the null ones', () => {
    expect(engineLine(ENGINE)).toBe('OrbStack · context "orbstack" · Docker 27.3 · Compose 2.29');
    expect(engineLine({ ...ENGINE, product: null, context: null, server_version: null, compose_version: null })).toBe('Docker');
  });
});

describe('what is disabled and why', () => {
  it('[spec:docker-integration#S59] disables Stop for an unavailable engine, a remote one, a missing Compose, nothing running and a shared name', () => {
    expect(stopDisabledReason(status())).toBeNull();
    expect(stopDisabledReason(status({ engine: { ...ENGINE, available: false, reason: 'daemon_down' } }))).toMatch(/not running/);
    expect(stopDisabledReason(status({ engine: { ...ENGINE, remote: true } }))).toBe(COPY.disabledRemote);
    expect(stopDisabledReason(status({ engine: { ...ENGINE, compose_version: null } }))).toBe(COPY.disabledNoCompose);
    expect(stopDisabledReason(status({ stacks: [] }))).toBe(COPY.disabledNothing);
    expect(stopDisabledReason(status({ stacks: [stack({ worktree: '/wt' })] }))).toBe(COPY.disabledNothing);
    expect(stopDisabledReason(status({ stacks: [stack({ shared_name: true })] }))).toBe(COPY.disabledShared);
  });

  it('[spec:docker-integration#S59] disables Clean for an unavailable or remote engine and when every orphan shares its name', () => {
    expect(cleanDisabledReason(status())).toBeNull();
    expect(cleanDisabledReason(status({ engine: { ...ENGINE, available: false, reason: 'not_installed' } }))).toMatch(/not installed/);
    expect(cleanDisabledReason(status({ engine: { ...ENGINE, remote: true } }))).toBe(COPY.disabledRemote);
    expect(cleanDisabledReason(status({ orphans: [stack({ shared_name: true })] }))).toBe(COPY.disabledCleanShared);
    expect(cleanDisabledReason(status({ orphans: [stack({ shared_name: true }), stack({ project: 'b' })] }))).toBeNull();
  });

  it('[spec:docker-integration#S58] never offers to start a stack: the copy points to the agent session', () => {
    expect(COPY.noStart).toMatch(/agent session/);
  });
});

describe('stacks and services', () => {
  it('[spec:docker-integration#S53] puts this checkout first, then worktrees by path, and logs cover this checkout only', () => {
    const ordered = orderStacks([stack({ project: 'z', worktree: '/z' }), stack({ project: 'own' }), stack({ project: 'a', worktree: '/a' })]);
    expect(ordered.map((entry) => entry.project)).toEqual(['own', 'a', 'z']);
    expect(logServices(status({ stacks: [stack({ worktree: '/wt' })] }))).toEqual([]);
    expect(logServices(status())).toEqual(['web']);
  });
});

describe('what a settled action says', () => {
  const stopBody = (overrides: Partial<DockerStopBody> = {}): DockerStopBody => ({
    engine: ENGINE,
    stopped: [{ project: 'app', services: 1 }],
    failed: [],
    volumes_kept: true,
    nothing_running: false,
    ...overrides,
  });
  const cleanBody = (overrides: Partial<DockerCleanBody> = {}): DockerCleanBody => ({
    engine: ENGINE,
    applied: true,
    volumes: false,
    orphans: [],
    removed: [{ project: 'o1', containers: [], networks: [], volumes: ['v'] }],
    skipped: [],
    failed: [],
    ...overrides,
  });

  it('[spec:docker-integration#S56] says nothing for a dismissed dialog, and reports success, nothing running and partial failure', () => {
    expect(stopFeedback(okResult({ outcome: 'cancelled' as const }))).toEqual({ kind: 'none' });
    expect(stopFeedback(okResult({ outcome: 'done' as const, body: stopBody() }))).toMatchObject({ kind: 'success' });
    expect(stopFeedback(okResult({ outcome: 'done' as const, body: stopBody({ nothing_running: true }) }))).toMatchObject({ kind: 'info' });
    const partial = stopFeedback(okResult({ outcome: 'done' as const, body: stopBody({ failed: [{ project: 'app', kind: 'container', name: 'c', reason: 'busy' }] }) }));
    expect(partial).toMatchObject({ kind: 'partial', notice: 'app: busy' });
  });

  it('[spec:docker-integration#S57] says nothing for a dismissed dialog, and reports removed, skipped, failed and none to remove', () => {
    expect(cleanFeedback(okResult({ outcome: 'cancelled' as const }))).toEqual({ kind: 'none' });
    expect(cleanFeedback(okResult({ outcome: 'done' as const, body: cleanBody() }))).toMatchObject({ kind: 'success', message: 'Removed 1 orphan stack.' });
    expect(cleanFeedback(okResult({ outcome: 'done' as const, body: cleanBody({ volumes: true }) }))).toMatchObject({ message: expect.stringContaining('Volumes removed: 1') });
    expect(cleanFeedback(okResult({ outcome: 'done' as const, body: cleanBody({ skipped: [{ project: 'o2', reason: 'shared' }] }) }))).toMatchObject({ kind: 'partial', notice: 'o2: shared' });
    expect(cleanFeedback(okResult({ outcome: 'done' as const, body: cleanBody({ applied: false, removed: [] }) }))).toMatchObject({ kind: 'info' });
  });

  it('[spec:docker-integration#S55] explains the two stale-service causes of a logs failure and keeps any other message', () => {
    expect(logsFailureMessage('no_stack', 'x')).toMatch(/no longer has a running stack/);
    expect(logsFailureMessage('unknown_service', 'x')).toMatch(/no longer in the stack/);
    expect(logsFailureMessage(undefined, 'raw')).toBe('raw');
  });
});
