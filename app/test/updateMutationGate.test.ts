import { fileURLToPath } from 'node:url';
import { describe, expect, it, vi } from 'vitest';
import { run, type CliContext } from '../src/cli/operations.js';
import { startWorkflowRun, type WorkflowInvocation } from '../src/cli/workflowOperations.js';
import type { streamDevteam } from '../src/cli/stream.js';
import { MutationGate } from '../src/main/mutationGate.js';

const binary = fileURLToPath(new URL('./fixtures/fake-devteam.mjs', import.meta.url));
const invocation: WorkflowInvocation = { workflow: 'static-site', path: '/project', provider: 'claude', repository: 'acme/site', visibility: 'private', mode: 'link', inputs: [] };
const handlers = { onEvent: vi.fn(), onInvalid: vi.fn(), onEnd: vi.fn() };

describe('updater mutation reservation at the execution boundary', () => {
  // Windows launches a non-.exe through the Python shim in launch.ts, so the `.mjs`
  // fixture cannot be used as the child here. The other cases need no real spawn.
  it.skipIf(process.platform === 'win32')('drains an already executing CLI command and refuses a stale context before spawning', async () => {
    const gate = new MutationGate();
    let entered!: () => void;
    const enteredPromise = new Promise<void>((resolve) => { entered = resolve; });
    const context: CliContext = { binary, cwd: '/', enterMutation: () => { const release = gate.tryEnter(); entered(); return release; } };
    const first = run(context, ['version'], (body) => body);
    await enteredPromise;
    let exclusive = false;
    const acquired = gate.acquireExclusive().then((value) => { exclusive = value; });
    expect(exclusive).toBe(false);
    // The context existed before acquireExclusive. The command must still be refused.
    expect(await run(context, ['version'], (body) => body)).toMatchObject({ ok: false, kind: 'refused', durationMs: 0 });
    expect(await first).toMatchObject({ ok: true });
    await acquired;
    expect(exclusive).toBe(true);
    gate.releaseExclusive();
    expect(await run(context, ['version'], (body) => body)).toMatchObject({ ok: true });
  });

  it('holds a workflow reservation until stream end and rejects new or queued starts', async () => {
    const gate = new MutationGate();
    const context: CliContext = { binary, cwd: '/', enterMutation: () => gate.tryEnter() };
    const spawn = vi.fn<typeof streamDevteam>(() => ({ pid: 1, stop: vi.fn() }));
    expect(typeof startWorkflowRun(context, invocation, handlers, spawn)).toBe('object');
    let exclusive = false;
    const acquired = gate.acquireExclusive().then(() => { exclusive = true; });
    expect(exclusive).toBe(false);
    expect(typeof startWorkflowRun(context, invocation, handlers, spawn)).toBe('string');
    expect(spawn).toHaveBeenCalledOnce();
    spawn.mock.calls[0]![0].onEnd({ kind: 'exited', code: 0, signal: null, stderr: '' });
    await acquired;
    expect(exclusive).toBe(true);
  });

  it('releases the reservation when stream startup throws', async () => {
    const gate = new MutationGate();
    const spawn = vi.fn<typeof streamDevteam>(() => { throw new Error('spawn failed'); });
    expect(() => startWorkflowRun({ binary, cwd: '/', enterMutation: () => gate.tryEnter() }, invocation, handlers, spawn)).toThrow('spawn failed');
    expect(await gate.acquireExclusive()).toBe(true);
  });

  it('allows only completion work while draining and no continuation after acquisition', async () => {
    const gate = new MutationGate();
    const release = gate.tryEnter()!;
    const acquired = gate.acquireExclusive();
    expect(gate.tryEnter()).toBeNull();
    const continuation = gate.tryEnter(true)!;
    release();
    continuation();
    expect(await acquired).toBe(true);
    expect(gate.tryEnter(true)).toBeNull();
  });
});
