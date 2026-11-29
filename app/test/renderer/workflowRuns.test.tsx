// @vitest-environment jsdom
/** The one subscription that keeps every followed run up to date. */
import './setup.js';

import { act, cleanup, renderHook, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { useWorkflowRuns } from '../../src/renderer/newProject/useWorkflowRuns.js';
import type { WorkflowEventMessage, WorkflowSnapshot } from '../../src/shared/api.js';
import { deferred, fakeBridge, installBridge, workflowSnapshot, workflowStep } from './support.js';

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const finding = { level: 'warn', category: 'hooks', message: 'A hook was missing.', hint: null, fixed: true };

describe('useWorkflowRuns', () => {
  it('does not apply twice an event that arrived while the fresh snapshot was on its way', async () => {
    let push: (message: WorkflowEventMessage) => void = () => undefined;
    const fresh = deferred<WorkflowSnapshot | null>();
    installBridge(
      fakeBridge({
        workflowSnapshot: vi.fn(() => fresh.promise),
        onWorkflowEvent: vi.fn((listener: (message: WorkflowEventMessage) => void) => {
          push = listener;
          return () => undefined;
        }),
      }),
    );
    const { result } = renderHook(() => useWorkflowRuns());
    const stale = workflowSnapshot({ steps: [workflowStep({ id: 'project', status: 'running' })] });

    let adopted: Promise<void> = Promise.resolve();
    act(() => {
      adopted = result.current.adopt(stale);
    });
    // Sent by the main process before it took the snapshot below, so that snapshot holds it.
    push({ projectPath: stale.projectPath, event: { event: 'finding', step: 'project', finding } });
    await act(async () => {
      fresh.resolve(workflowSnapshot({ steps: [workflowStep({ id: 'project', status: 'running', findings: [finding] })] }));
      await adopted;
    });

    await waitFor(() => expect(result.current.runs[stale.projectPath]?.steps[0]?.findings).toHaveLength(1));
    // One more frame, in case the queued copy was still waiting to be applied.
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 40));
    });
    expect(result.current.runs[stale.projectPath]?.steps[0]?.findings).toEqual([finding]);

    // An event sent after the snapshot is new, and still applied.
    act(() => push({ projectPath: stale.projectPath, event: { event: 'finding', step: 'project', finding: { ...finding, category: 'skills' } } }));
    await waitFor(() => expect(result.current.runs[stale.projectPath]?.steps[0]?.findings).toHaveLength(2));
  });
});
