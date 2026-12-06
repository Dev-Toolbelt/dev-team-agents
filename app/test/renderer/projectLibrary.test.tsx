// @vitest-environment jsdom
/**
 * The Biblioteca tab of a project (spec app-run-center S44-S50): hidden while there is nothing to list, while the files
 * are being read and against an older CLI; shown once a file exists; and the landing of "Ver na Biblioteca do projeto".
 */
import './setup.js';
import '@testing-library/jest-dom/vitest';

import { cleanup, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { RunsProvider, useRuns } from '../../src/renderer/runs/RunsProvider.js';
import { ProjectSettings } from '../../src/renderer/screens/ProjectSettings.js';
import type { WorkflowOutputs } from '../../src/shared/api.js';
import { deferred, environment, fail, fakeBridge, installBridge, ok, project } from './support.js';

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const outputs = (count = 2): WorkflowOutputs => ({
  count,
  groups: [
    {
      workflow: 'logo-kit',
      kind: 'tool',
      title: 'Logo Kit',
      run_id: 'run-7',
      finished_at: 1_790_000_000,
      items: [
        { step: 'logo-kit', key: 'logo', title: 'logo', path: 'brand/logo.svg', type: 'file' as const, kind: 'image' as const, exists: true },
        { step: 'logo-kit', key: 'notes', title: 'notes', path: 'brand/notes.md', type: 'file' as const, kind: 'text' as const, exists: true },
      ].slice(0, count) satisfies WorkflowOutputs['groups'][number]['items'],
    },
  ],
});

const settings = (extra: Partial<React.ComponentProps<typeof ProjectSettings>> = {}) => (
  <ProjectSettings project={project()} name="project-1" environment={environment()} active onBack={vi.fn()} onChanged={vi.fn()} onUnbound={vi.fn()} {...extra} />
);

describe('when the Biblioteca tab is offered', () => {
  it('[spec:app-run-center#S48] is hidden when the project has no outputs', async () => {
    const bridge = fakeBridge({ workflowOutputs: vi.fn(() => Promise.resolve(ok({ groups: [], count: 0 }))) });
    installBridge(bridge);
    render(settings());
    await waitFor(() => expect(bridge.workflowOutputs).toHaveBeenCalledWith('/repo/project-1'));
    await screen.findByRole('tab', { name: /Metrics/ });
    expect(screen.queryByRole('tab', { name: 'Library' })).not.toBeInTheDocument();
  });

  it('[spec:app-run-center#S47] is hidden while the files are still being read, and appears when the answer lands', async () => {
    const pending = deferred<ReturnType<typeof ok<WorkflowOutputs>>>();
    installBridge(fakeBridge({ workflowOutputs: vi.fn(() => pending.promise) }));
    render(settings());
    await screen.findByRole('tab', { name: /Metrics/ });
    expect(screen.queryByRole('tab', { name: 'Library' })).not.toBeInTheDocument();
    pending.resolve(ok(outputs()));
    expect(await screen.findByRole('tab', { name: 'Library' })).toBeInTheDocument();
  });

  it('[spec:app-run-center#S59] is hidden on an older CLI, whose outputs call is refused, and never shows an error for it', async () => {
    installBridge(fakeBridge({ workflowOutputs: vi.fn(() => Promise.resolve(fail('Update the CLI to list outputs.'))) }));
    render(settings());
    await screen.findByRole('tab', { name: /Metrics/ });
    await new Promise((resolve) => setTimeout(resolve, 30));
    expect(screen.queryByRole('tab', { name: 'Library' })).not.toBeInTheDocument();
    expect(screen.queryByText(/Update the CLI/)).not.toBeInTheDocument();
  });

  it('is hidden when the read itself throws', async () => {
    installBridge(fakeBridge({ workflowOutputs: vi.fn(() => Promise.reject(new Error('ipc'))) }));
    render(settings());
    await screen.findByRole('tab', { name: /Metrics/ });
    await new Promise((resolve) => setTimeout(resolve, 30));
    expect(screen.queryByRole('tab', { name: 'Library' })).not.toBeInTheDocument();
  });

  it('[spec:app-run-center#S47][spec:app-run-center#S49] lists what the tools left once there is something, by source, after the last tab', async () => {
    const user = userEvent.setup();
    installBridge(fakeBridge({ workflowOutputs: vi.fn(() => Promise.resolve(ok(outputs()))) }));
    render(settings());
    const tab = await screen.findByRole('tab', { name: 'Library' });
    expect(screen.getAllByRole('tab').at(-1)).toBe(tab);
    await user.click(tab);
    expect(await screen.findByText(/logo kit/i, { selector: 'h4' })).toBeInTheDocument();
    expect(screen.getByText('notes.md')).toBeInTheDocument();
  });
});

describe('the content of the tab', () => {
  it('[spec:app-run-center#S49] groups the outputs by source, links to the run that made them and offers Open and Show in folder per file', async () => {
    const user = userEvent.setup();
    const onOpenRun = vi.fn();
    installBridge(
      fakeBridge({
        workflowOutputs: vi.fn(() => Promise.resolve(ok(outputs()))),
        workflowHistory: vi.fn(() => Promise.resolve(ok({ runs: [{ run_id: 'run-7', label: 'Logo Kit · acme.png', origin: 'cli' }] as never, next_cursor: null, total: 1, facets: { projects: [], standalone: false } }))),
      }),
    );
    render(settings({ onOpenRun }));
    await user.click(await screen.findByRole('tab', { name: 'Library' }));
    await screen.findByText(/logo kit/i, { selector: 'h4' });
    expect(screen.getByText('via CLI')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Show notes.md in folder' })).toBeInTheDocument();
    await user.click(await screen.findByRole('button', { name: 'Open run Logo Kit · acme.png' }));
    expect(onOpenRun).toHaveBeenCalledWith({ projectPath: '/repo/project-1', workflow: 'logo-kit', runId: 'run-7' });
  });

  it('[spec:app-run-center#S49] gives no run link for a run the history does not hold', async () => {
    const user = userEvent.setup();
    installBridge(fakeBridge({ workflowOutputs: vi.fn(() => Promise.resolve(ok(outputs()))) }));
    render(settings({ onOpenRun: vi.fn() }));
    await user.click(await screen.findByRole('tab', { name: 'Library' }));
    await screen.findByText('notes.md');
    expect(screen.queryByRole('button', { name: /^Open run/ })).not.toBeInTheDocument();
  });
});

describe('Ver na Biblioteca do projeto', () => {
  it('lands on the Library tab when the project has files', async () => {
    installBridge(fakeBridge({ workflowOutputs: vi.fn(() => Promise.resolve(ok(outputs()))) }));
    const handled = vi.fn();
    render(settings({ libraryRequest: { runId: 'run-7', token: 1 }, onLibraryRequestHandled: handled }));
    expect(await screen.findByRole('tab', { name: 'Library', selected: true })).toBeInTheDocument();
    await waitFor(() => expect(handled).toHaveBeenCalledTimes(1));
  });

  it('says the project has no files, stays on Metrics and drops the request when there is nothing to show', async () => {
    installBridge(fakeBridge({ workflowOutputs: vi.fn(() => Promise.resolve(ok({ groups: [], count: 0 }))) }));
    const handled = vi.fn();
    render(settings({ libraryRequest: { runId: 'run-7', token: 1 }, onLibraryRequestHandled: handled }));
    await waitFor(() => expect(handled).toHaveBeenCalledTimes(1));
    expect(screen.queryByRole('tab', { name: 'Library' })).not.toBeInTheDocument();
    expect(await screen.findByRole('tab', { name: /Metrics/, selected: true })).toBeInTheDocument();
  });

  it('is asked of the provider with the project and the run, and opens the project', async () => {
    installBridge(fakeBridge());
    const openProject = vi.fn();
    function Probe() {
      const runs = useRuns();
      return (
        <>
          <button type="button" onClick={() => runs.openLibrary('proj-1', 'run-7')}>
            go
          </button>
          <p data-testid="request">{runs.libraryRequest === null ? 'none' : [runs.libraryRequest.projectId, runs.libraryRequest.runId].join('|')}</p>
          <button type="button" onClick={runs.clearLibraryRequest}>
            clear
          </button>
        </>
      );
    }
    render(
      <RunsProvider onOpenProject={openProject}>
        <Probe />
      </RunsProvider>,
    );
    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: 'go' }));
    expect(openProject).toHaveBeenCalledWith('proj-1');
    expect(screen.getByTestId('request')).toHaveTextContent('proj-1|run-7');
    await user.click(screen.getByRole('button', { name: 'clear' }));
    expect(screen.getByTestId('request')).toHaveTextContent('none');
  });
});
