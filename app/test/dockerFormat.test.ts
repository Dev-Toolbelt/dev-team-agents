/**
 * The Docker tab's pure presentation rules (ADR-0081): sizes, uptimes, the disabled reasons of
 * Stop, Clean, Up and Down, and what each settled action tells the user.
 */
import { afterAll, beforeAll, describe, expect, it } from 'vitest';

import {
  cleanDisabledReason,
  cleanFeedback,
  copyFor,
  downDisabledReason,
  downFeedback,
  engineLine,
  formatBytes,
  formatUptime,
  logServices,
  logsFailureMessage,
  orderStacks,
  stopDisabledReason,
  stopFeedback,
  upDisabledReason,
  upFeedback,
} from '../src/renderer/docker/format.js';
import { setAppLanguageState } from '../src/renderer/i18n/languageStore.js';
import { createTranslator } from '../src/shared/i18n/index.js';
import type { DockerCleanBody, DockerDownBody, DockerEngine, DockerStack, DockerStatus, DockerStopBody, DockerUpBody } from '../src/shared/api.js';

const COPY = copyFor(createTranslator('en'));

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
  config_files: ['/p/compose.yaml'],
  services: [{ service: 'web', container: 'c', state: 'running', health: null, ports: [], started_at: null, uptime_seconds: 1 }],
  ...overrides,
});
const status = (overrides: Partial<DockerStatus> = {}): DockerStatus => ({ engine: ENGINE, stacks: [stack()], orphans: [], warnings: [], ...overrides });
const okResult = <T>(data: T) => ({ ok: true as const, outcome: 'success' as const, data, command: 'devteam docker', durationMs: 1 });

describe('sizes and times', () => {
  // Sizes follow the computer's regional format, so the test names one.
  beforeAll(() => setAppLanguageState({ choice: 'auto', resolved: 'en', systemLanguage: 'en', regionalLocale: 'en-US', enabled: true }));
  afterAll(() => setAppLanguageState(null));

  it('[spec:docker-integration#S73] formats bytes in base 1024 and an unmeasured value as Not measured, never zero or a dash', () => {
    expect(formatBytes(0)).toBe('0 B');
    expect(formatBytes(512)).toBe('512 B');
    expect(formatBytes(1536)).toBe('1.5 KB');
    expect(formatBytes(1.5 * 1024 ** 3)).toBe('1.5 GB');
    for (const bad of [null, undefined, -1, NaN, Infinity]) expect(formatBytes(bad)).toBe('Not measured');
    expect(formatBytes(null)).not.toBe(formatBytes(0));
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

  it('[spec:docker-integration#S78] disables Up with a reason for each cause, in the design order', () => {
    const own = stack({ services: [{ service: 'web', container: 'c', state: 'exited', health: null, ports: [], started_at: null, uptime_seconds: null }] });
    expect(upDisabledReason(status({ stacks: [own] }), own)).toBeNull();
    expect(upDisabledReason(status(), null)).toBeNull();
    expect(upDisabledReason(status({ engine: { ...ENGINE, available: false, reason: 'daemon_down' } }), null)).toMatch(/not running/);
    expect(upDisabledReason(status({ engine: { ...ENGINE, remote: true } }), own)).toBe(COPY.disabledRemote);
    expect(upDisabledReason(status({ engine: { ...ENGINE, compose_version: null } }), null)).toBe(COPY.disabledNoCompose);
    expect(upDisabledReason(status(), stack({ shared_name: true }))).toBe(COPY.disabledCardShared);
    expect(upDisabledReason(status(), stack({ config_files: [] }))).toBe(COPY.disabledNoComposeFile);
    expect(upDisabledReason(status(), stack())).toBe(COPY.upAllRunning);
    expect(COPY.upAllRunning).toBe('All services are running.');
  });

  it('[spec:docker-integration#S78] disables Down for the same causes except that all services running does not', () => {
    expect(downDisabledReason(status(), stack())).toBeNull();
    expect(downDisabledReason(status({ engine: { ...ENGINE, remote: true } }), stack())).toBe(COPY.disabledRemote);
    expect(downDisabledReason(status({ engine: { ...ENGINE, compose_version: null } }), stack())).toBe(COPY.disabledNoCompose);
    expect(downDisabledReason(status(), stack({ shared_name: true }))).toBe(COPY.disabledCardShared);
    expect(downDisabledReason(status(), stack({ config_files: [] }))).toBe(COPY.disabledNoComposeFile);
    expect(downDisabledReason(status({ engine: { ...ENGINE, available: false, reason: 'not_installed' } }), stack())).toMatch(/not installed/);
  });
});

describe('what Up and Down tell the user', () => {
  const up = (overrides: Partial<DockerUpBody> = {}): DockerUpBody => ({
    engine: ENGINE,
    applied: true,
    project: 'app',
    new_stack: false,
    working_dir: '/p',
    worktree: null,
    config_files: ['/p/compose.yaml'],
    services: [],
    risks: [],
    config_digest: 'a'.repeat(64),
    included_files: [],
    started: ['web', 'db'],
    failed: [],
    ...overrides,
  });
  const down = (overrides: Partial<DockerDownBody> = {}): DockerDownBody => ({
    engine: ENGINE,
    project: 'app',
    working_dir: '/p',
    worktree: null,
    config_files: [],
    stopped: ['web'],
    failed: [],
    volumes_kept: true,
    ...overrides,
  });

  it('[spec:docker-integration#S76] says nothing for a dismissed dialog and reports a CLI failure', () => {
    expect(upFeedback(okResult({ outcome: 'cancelled' as const }), 'app')).toEqual({ kind: 'none' });
    expect(downFeedback(okResult({ outcome: 'cancelled' as const }), 'app')).toEqual({ kind: 'none' });
    const failure = { ok: false as const, kind: 'refused' as const, message: 'no', exitCode: 3, command: 'devteam docker up', durationMs: 1 };
    expect(upFeedback(failure, null)).toEqual({ kind: 'failure', result: failure });
    expect(downFeedback(failure, 'app')).toEqual({ kind: 'failure', result: failure });
  });

  it('[spec:docker-integration#S76] reports a start, a partial failure and a timeout for Up', () => {
    expect(upFeedback(okResult({ outcome: 'done' as const, body: up() }), 'app')).toEqual({ kind: 'success', message: 'Started app: 2 services running.' });
    expect(upFeedback(okResult({ outcome: 'done' as const, body: up({ started: ['web'] }) }), null)).toEqual({ kind: 'success', message: 'Started app: 1 service running.' });
    const failed = up({ failed: [{ project: 'app', kind: 'stack', name: 'app', reason: 'timeout' }] });
    expect(upFeedback(okResult({ outcome: 'done' as const, body: failed }), 'app')).toEqual({ kind: 'partial', title: 'app did not start', notice: 'app: timeout' });
  });

  it('[spec:docker-integration#S76] reports a Down and a partial failure for Down', () => {
    expect(downFeedback(okResult({ outcome: 'done' as const, body: down() }), 'app')).toEqual({ kind: 'success', message: 'Brought app down. Volumes were kept.' });
    const failed = down({ failed: [{ project: 'app', kind: 'stack', name: 'app', reason: 'busy' }] });
    expect(downFeedback(okResult({ outcome: 'done' as const, body: failed }), 'app')).toEqual({ kind: 'partial', title: 'app could not be brought down', notice: 'app: busy' });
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

describe('files_changed', () => {
  it('[spec:docker-integration#S100] explains a Down refused because the compose files changed', () => {
    const feedback = downFeedback(
      { ok: false, kind: 'conflict', message: 'raw cli text', reason: 'files_changed', exitCode: 4, command: 'devteam docker down', durationMs: 1 },
      'app',
    );
    expect(feedback.kind === 'failure' && feedback.result.message).toMatch(/^The compose files changed since this stack started/);
  });

  it('[spec:docker-integration#S100] lists the stacks a Stop left alone, with the reason in words', () => {
    const body: DockerStopBody = { engine: ENGINE, stopped: [], failed: [], volumes_kept: true, nothing_running: false, skipped: [{ project: 'app', reason: 'files_changed' }] };
    const feedback = stopFeedback({ ok: true, outcome: 'success', data: { outcome: 'done', body }, command: 'devteam docker stop', durationMs: 1 });
    expect(feedback).toEqual({
      kind: 'partial',
      title: '1 stack not stopped',
      notice: 'app: the compose files changed since this stack started; restore them or stop it from its own folder',
    });
  });
});
