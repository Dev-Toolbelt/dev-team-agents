/**
 * The REAL preload bridge against a fake `ipcRenderer`: what it sends is what main's validator sees.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { credentialsOpsProblem } from '../src/cli/operations.js';
import { boardSettingsProblem } from '../src/main/settings.js';
import { parseToolRequest, parseWorkflowRequest } from '../src/main/workflowIpc.js';
import { CHANNELS, type DevteamBridge, type WorkflowRequest } from '../src/shared/api.js';

const invoke = vi.fn(() => Promise.resolve(undefined));
let exposed: DevteamBridge | null = null;

vi.mock('electron', () => ({
  ipcMain: { handle: vi.fn() },
  ipcRenderer: { invoke: (...args: unknown[]) => (invoke as (...a: unknown[]) => unknown)(...args), on: vi.fn(), removeListener: vi.fn() },
  contextBridge: {
    exposeInMainWorld: (_name: string, api: unknown) => {
      exposed = api as DevteamBridge;
    },
  },
}));

beforeEach(async () => {
  invoke.mockClear();
  await import('../src/preload/index.js');
});

describe('preload bridge — setBoardSettings', () => {
  it('sends all three board settings, and main accepts the payload', async () => {
    await exposed!.setBoardSettings({ staleAfterMinutes: 30, doneRetentionHours: 14, directTodoTtlHours: 48 });
    const call = (invoke.mock.calls as unknown[][]).find((args) => args[0] === CHANNELS.setBoardSettings)!;
    const payload = call[1];
    expect(payload).toEqual({ staleAfterMinutes: 30, doneRetentionHours: 14, directTodoTtlHours: 48 });
    expect(boardSettingsProblem(payload)).toBeNull();
  });
});

describe('preload bridge — keep awake', () => {
  it('sends the requested boolean inside the named payload without coercion', async () => {
    await exposed!.setKeepAwake(true);
    const call = (invoke.mock.calls as unknown[][]).find((args) => args[0] === CHANNELS.setKeepAwake)!;
    expect(call).toEqual([CHANNELS.setKeepAwake, { enabled: true }]);
  });

  it('reads the confirmed state through its own named channel', async () => {
    await exposed!.keepAwakeState();
    expect((invoke.mock.calls as unknown[][]).find((args) => args[0] === CHANNELS.keepAwakeState)).toEqual([CHANNELS.keepAwakeState]);
  });
});

describe('preload bridge — credentialsLocalPatch', () => {
  it('keeps `from` on a move, and main accepts the payload', async () => {
    const hash = 'a'.repeat(64);
    await exposed!.credentialsLocalPatch('p1', hash, [
      { op: 'move', from: '/example', pointer: '/api' },
      { op: 'set', pointer: '/api/url', value: 'https://staging.test' },
      { op: 'unset', pointer: '/api/username' },
    ]);
    const call = (invoke.mock.calls as unknown[][]).find((args) => args[0] === CHANNELS.credentialsLocalPatch)!;
    const ops = call[3];
    expect(ops).toEqual([
      { op: 'move', from: '/example', pointer: '/api' },
      { op: 'set', pointer: '/api/url', value: 'https://staging.test' },
      { op: 'unset', pointer: '/api/username' },
    ]);
    expect(credentialsOpsProblem(ops)).toBeNull();
  });

  it('keeps `from` on a copy and `before` on a reorder, including null', async () => {
    invoke.mockClear();
    const sent = [
      { op: 'copy', from: '/example', pointer: '/example-copy' },
      { op: 'reorder', pointer: '/example-copy', before: '/api' },
      { op: 'reorder', pointer: '/api', before: null },
    ] as const;
    await exposed!.credentialsLocalPatch('p1', 'a'.repeat(64), sent);
    const ops = (invoke.mock.calls as unknown[][]).find((args) => args[0] === CHANNELS.credentialsLocalPatch)![3];
    expect(ops).toEqual(sent);
    expect(credentialsOpsProblem(ops)).toBeNull();
  });
});

describe('preload bridge — integrationPrepare', () => {
  it('forwards only the integration field and registered project id', async () => {
    await exposed!.integrationPrepare?.('github', 'repository', 'acme/app', 'proj-1');
    expect((invoke.mock.calls as unknown[][]).find((args) => args[0] === CHANNELS.integrationPrepare)).toEqual([
      CHANNELS.integrationPrepare,
      'github',
      'repository',
      'acme/app',
      'proj-1',
    ]);
  });
});

describe('preload bridge — workflow request', () => {
  const request = (mode: WorkflowRequest['mode']): WorkflowRequest => ({
    workflow: 'static-site',
    path: '/tmp/acme-site',
    provider: 'claude',
    repository: 'acme/site',
    visibility: 'private',
    mode,
    inputs: { brief: ['id-1'], logo: ['id-2', 'id-3'] },
    options: { cms: 'none' },
  });

  it('sends a preflight asked before a tool and a repository are chosen, and main accepts it as one', async () => {
    invoke.mockClear();
    await exposed!.workflowPreflight({ ...request('link'), provider: null, repository: '' });
    const call = (invoke.mock.calls as unknown[][]).find((args) => args[0] === CHANNELS.workflowPreflight)!;
    expect(parseWorkflowRequest(call[1], true)).toEqual({ ...request('link'), provider: null, repository: '' });
    // The same payload is not a start.
    expect(parseWorkflowRequest(call[1])).toBeTypeOf('string');
  });

  it('asks for the tools of a workflow folder, and to open a chosen file, on channels of their own', async () => {
    invoke.mockClear();
    await exposed!.workflowDetect('/tmp/acme-site');
    await exposed!.openWorkflowInput('id-1', 'preview');
    const calls = invoke.mock.calls as unknown[][];
    expect(calls.find((args) => args[0] === CHANNELS.workflowDetect)).toEqual([CHANNELS.workflowDetect, '/tmp/acme-site']);
    expect(calls.find((args) => args[0] === CHANNELS.openWorkflowInput)).toEqual([CHANNELS.openWorkflowInput, 'id-1', 'preview']);
    // The intake screen must not reach for the bind flow's detect: main checks a different set of folders there.
    expect(calls.some((args) => args[0] === CHANNELS.detectProject)).toBe(false);
  });

  it.each(['workflowPreflight', 'workflowStart'] as const)('%s keeps every field, and main accepts the payload', async (method) => {
    for (const mode of ['auto', 'link', 'copy', 'vendored'] as const) {
      invoke.mockClear();
      await exposed![method](request(mode));
      const call = (invoke.mock.calls as unknown[][]).find((args) => args[0] === CHANNELS[method])!;
      expect(parseWorkflowRequest(call[1])).toEqual(request(mode));
    }
  });
});

describe('preload bridge — tools (ADR-0092)', () => {
  const tool = {
    workflow: 'logo-kit',
    destination: 'project',
    path: '/tmp/acme-site',
    provider: 'claude',
    inputs: { 'logo-reference': ['id-1'] },
    options: { profile: 'max' },
  } as const;

  it.each(['toolPreflight', 'toolStart'] as const)('%s sends the tool shape only, on its own channel', async (method) => {
    invoke.mockClear();
    await exposed![method]({ ...tool, repository: 'acme/x', visibility: 'public', mode: 'link' } as never);
    const call = (invoke.mock.calls as unknown[][]).find((args) => args[0] === CHANNELS[method])!;
    expect(call[1]).toEqual(tool);
    expect(parseToolRequest(call[1])).toEqual(tool);
  });

  it('sends a standalone tool with no path, and main reads none', async () => {
    invoke.mockClear();
    await exposed!.toolStart({ ...tool, destination: 'standalone', path: '/tmp/ignored' } as never);
    const call = (invoke.mock.calls as unknown[][]).find((args) => args[0] === CHANNELS.toolStart)!;
    expect(parseToolRequest(call[1])).toEqual({ workflow: 'logo-kit', destination: 'standalone', provider: 'claude', inputs: tool.inputs, options: tool.options });
  });

  it('sends the results save and the folder reveal on their own channels', async () => {
    invoke.mockClear();
    await exposed!.saveToolResults('/run/1', 'logo-kit');
    await exposed!.revealToolFolder('/run/1');
    expect(invoke.mock.calls as unknown[][]).toEqual([
      [CHANNELS.saveToolResults, '/run/1', 'logo-kit'],
      [CHANNELS.revealToolFolder, '/run/1'],
    ]);
  });

  it('asks for the tool list on request, and sends the trailing workflow name as given or null', async () => {
    invoke.mockClear();
    await exposed!.workflowList('tool');
    await exposed!.workflowList();
    await exposed!.workflowStatus('/tmp/acme-site', 'logo-kit');
    await exposed!.workflowStatus('/tmp/acme-site');
    await exposed!.workflowArtifact('/tmp/acme-site', 'logo-kit', 'logo-kit');
    const calls = invoke.mock.calls as unknown[][];
    expect(calls.filter((args) => args[0] === CHANNELS.workflowList)).toEqual([
      [CHANNELS.workflowList, 'tool'],
      [CHANNELS.workflowList, null],
    ]);
    expect(calls.filter((args) => args[0] === CHANNELS.workflowStatus)).toEqual([
      [CHANNELS.workflowStatus, '/tmp/acme-site', 'logo-kit', null],
      [CHANNELS.workflowStatus, '/tmp/acme-site', null, null],
    ]);
    expect(calls.find((args) => args[0] === CHANNELS.workflowArtifact)).toEqual([CHANNELS.workflowArtifact, '/tmp/acme-site', 'logo-kit', 'logo-kit', null]);
  });
});
