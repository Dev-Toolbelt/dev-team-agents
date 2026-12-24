// @vitest-environment jsdom
/**
 * The Library section of a project (spec app-run-center S44-S50): always listed (ADR-0124); what it shows while it
 * reads, with no file, against an older CLI and with files; and the landing of "Ver na Biblioteca do projeto".
 */
import './setup.js';
import '@testing-library/jest-dom/vitest';

import { cleanup, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useState } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { RunsProvider, useRuns } from '../../src/renderer/runs/RunsProvider.js';
import { ProjectWorkspace, type WorkspaceSection } from '../../src/renderer/screens/ProjectWorkspace.js';
import type { WorkflowOutputs } from '../../src/shared/api.js';
import { renderProject, sectionButton } from './projectShell.js';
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

/** The project's sections on their own, starting on Metrics, with the host's section choice. */
function Sections(extra: Partial<React.ComponentProps<typeof ProjectWorkspace>>) {
  const [section, setSection] = useState<WorkspaceSection>('metrics');
  return (
    <>
      <button type="button" onClick={() => setSection('library')}>
        show library
      </button>
      <output data-testid="section">{section}</output>
      <ProjectWorkspace
        project={project()}
        environment={environment()}
        active
        section={section}
        onSectionChange={setSection}
        onStatusChange={() => undefined}
        {...extra}
      />
    </>
  );
}

const settings = (extra: Partial<React.ComponentProps<typeof ProjectWorkspace>> = {}) => <Sections {...extra} />;

const openLibrary = () => userEvent.setup().click(screen.getByRole('button', { name: 'show library' }));

const EMPTY = 'This project has no generated files yet.';

describe('what the Library section shows', () => {
  it('[spec:app-run-center#S48] is always listed, and says so when the project has no outputs', async () => {
    const bridge = fakeBridge({ workflowOutputs: vi.fn(() => Promise.resolve(ok({ groups: [], count: 0 }))) });
    const { user } = renderProject({ section: 'metrics', overrides: { workflowOutputs: bridge.workflowOutputs } });
    await screen.findByRole('navigation', { name: 'Sections' });
    expect(bridge.workflowOutputs).not.toHaveBeenCalled();
    await user.click(sectionButton('Library'));
    expect(await screen.findByText(EMPTY)).toBeInTheDocument();
    expect(bridge.workflowOutputs).toHaveBeenCalledWith('/repo/project-1');
    expect(sectionButton('Library')).toHaveAttribute('aria-current', 'page');
  });

  it('[spec:app-run-center#S47] says it is reading, and lists the files when the answer lands', async () => {
    const pending = deferred<ReturnType<typeof ok<WorkflowOutputs>>>();
    installBridge(fakeBridge({ workflowOutputs: vi.fn(() => pending.promise) }));
    render(settings());
    await openLibrary();
    expect(await screen.findByText('Reading the files…')).toBeInTheDocument();
    expect(screen.queryByText(EMPTY)).not.toBeInTheDocument();
    pending.resolve(ok(outputs()));
    expect(await screen.findByText('notes.md')).toBeInTheDocument();
  });

  it('[spec:app-run-center#S59] shows the refusal of an older CLI, never "no generated files", and reads again on request', async () => {
    const workflowOutputs = vi.fn(() => Promise.resolve(fail('Update the CLI to list outputs.')));
    installBridge(fakeBridge({ workflowOutputs }));
    render(settings());
    await openLibrary();
    expect(await screen.findByText(/Update the CLI/)).toBeInTheDocument();
    expect(screen.queryByText(EMPTY)).not.toBeInTheDocument();
    await userEvent.setup().click(screen.getByRole('button', { name: 'Try again' }));
    await waitFor(() => expect(workflowOutputs).toHaveBeenCalledTimes(2));
  });

  it('reports a read that throws as a failure, not as an empty library', async () => {
    installBridge(fakeBridge({ workflowOutputs: vi.fn(() => Promise.reject(new Error('ipc'))) }));
    render(settings());
    await openLibrary();
    expect(await screen.findByRole('button', { name: 'Try again' })).toBeInTheDocument();
    expect(screen.queryByText(EMPTY)).not.toBeInTheDocument();
  });

  it('[spec:app-run-center#S47][spec:app-run-center#S49] lists what the tools left, by source', async () => {
    installBridge(fakeBridge({ workflowOutputs: vi.fn(() => Promise.resolve(ok(outputs()))) }));
    render(settings());
    await openLibrary();
    expect(await screen.findByText(/logo kit/i, { selector: 'h3' })).toBeInTheDocument();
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
    await openLibrary();
    await screen.findByText(/logo kit/i, { selector: 'h3' });
    expect(screen.getByText('via CLI')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Show notes.md in folder' })).toBeInTheDocument();
    await user.click(await screen.findByRole('button', { name: 'Open run Logo Kit · acme.png' }));
    expect(onOpenRun).toHaveBeenCalledWith({ projectPath: '/repo/project-1', workflow: 'logo-kit', runId: 'run-7' });
  });

  it('[spec:app-run-center#S49] gives no run link for a run the history does not hold', async () => {
    installBridge(fakeBridge({ workflowOutputs: vi.fn(() => Promise.resolve(ok(outputs()))) }));
    render(settings({ onOpenRun: vi.fn() }));
    await openLibrary();
    await screen.findByText('notes.md');
    expect(screen.queryByRole('button', { name: /^Open run/ })).not.toBeInTheDocument();
  });
});

describe('Ver na Biblioteca do projeto', () => {
  it('lands on the Library section when the project has files', async () => {
    installBridge(fakeBridge({ workflowOutputs: vi.fn(() => Promise.resolve(ok(outputs()))) }));
    const handled = vi.fn();
    render(settings({ libraryRequest: { runId: 'run-7', token: 1 }, onLibraryRequestHandled: handled }));
    expect(await screen.findByText('notes.md')).toBeInTheDocument();
    expect(screen.getByTestId('section')).toHaveTextContent('library');
    await waitFor(() => expect(handled).toHaveBeenCalledTimes(1));
  });

  it('lands on the Library section, says there are no files and drops the request', async () => {
    installBridge(fakeBridge({ workflowOutputs: vi.fn(() => Promise.resolve(ok({ groups: [], count: 0 }))) }));
    const handled = vi.fn();
    render(settings({ libraryRequest: { runId: 'run-7', token: 1 }, onLibraryRequestHandled: handled }));
    expect(await screen.findByText(EMPTY)).toBeInTheDocument();
    expect(screen.getByTestId('section')).toHaveTextContent('library');
    await waitFor(() => expect(handled).toHaveBeenCalledTimes(1));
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
