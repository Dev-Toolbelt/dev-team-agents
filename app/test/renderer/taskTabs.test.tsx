// @vitest-environment jsdom
/** Intake and run tabs in the real shell (ADR-0124). */
import './setup.js';
import '@testing-library/jest-dom/vitest';

import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import type { WorkflowEventMessage, WorkflowHistoryEntry } from '../../src/shared/api.js';
import { normalizeNavigationState, type NavigationState } from '../../src/shared/navigationState.js';
import { RunDock } from '../../src/renderer/runs/RunSurface.js';
import { projectState, Shell, tabStrip } from './projectShell.js';
import { deferred, detectReport, environment, fakeBridge, installBridge, ok, project as projectRecord, workflowDefinition, workflowSnapshot, workflowStep } from './support.js';

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const tool = workflowDefinition({
  name: 'logo-kit',
  kind: 'tool',
  title: 'Logo Kit',
  steps: [{ id: 'logo-kit', title: 'Logo kit', approx_minutes: 3, kind: 'command' }],
  inputs: [{ key: 'logo-reference', label: 'Logo references', min: 1, extensions: ['png'] }],
});

const running = (path: string, label: string) =>
  workflowSnapshot({
    projectPath: path,
    workflow: 'logo-kit',
    run_id: `run-${path}`,
    label,
    destination: 'standalone',
    steps: [workflowStep({ id: 'logo-kit', title: 'Logo kit', status: 'running', started_at: 1_790_000_000 })],
  });

const entry = (id: string): WorkflowHistoryEntry => ({
  run_id: id,
  workflow: 'logo-kit',
  kind: 'tool',
  destination: 'standalone',
  path: `/runs/${id}`,
  project_id: null,
  provider: 'claude',
  label: `Logo Kit · ${id}`,
  origin: 'app',
  started_at: 1_790_000_000,
  finished_at: 1_790_000_100,
  status: 'completed',
  failed_step: null,
  waiting_on: null,
  stop_cause: null,
  written_count: 0,
  resumable: false,
  folder_exists: true,
  workspace: true,
});

const second = { ...tool, name: 'seo-guide', title: 'SEO guide' };
const twoTools = vi.fn((kind?: 'project' | 'tool') => Promise.resolve(ok({ workflows: kind === 'tool' ? [tool, second] : [workflowDefinition()], features: ['history', 'run-ref', 'label'] })));
const queuedEntry = { id: 'q1', workflow: 'logo-kit', projectPath: '/work/acme', projectId: 'p1', label: 'Logo Kit · mark.png', provider: 'claude' as const, enqueuedAt: 1, position: 1, state: 'queued' as const, blocker: null, problem: null };

function start(overrides: Parameters<typeof fakeBridge>[0] = {}, initialState?: NavigationState) {
  let push: (message: WorkflowEventMessage) => void = () => undefined;
  const bridge = fakeBridge({
    listProjects: vi.fn(() => Promise.resolve(ok({ current: '2.48.0', projects: [] }))),
    workflowList: vi.fn((kind?: 'project' | 'tool') => Promise.resolve(ok({ workflows: kind === 'tool' ? [tool] : [workflowDefinition()], features: ['history', 'run-ref', 'label'] }))),
    workflowDetect: vi.fn(() => Promise.resolve(ok(detectReport()))),
    toolPreflight: vi.fn(() => Promise.resolve(ok({ ready: true, checks: [] }))),
    chooseWorkflowInputs: vi.fn(() => Promise.resolve({ chosen: true as const, files: [{ id: 'f1', name: 'mark.png', size: 10 }], refused: [] })),
    workflowHistory: vi.fn(() => Promise.resolve(ok({ runs: [entry('r1'), entry('r2')], next_cursor: null, total: 2, facets: { projects: [], standalone: true } }))),
    onWorkflowEvent: vi.fn((listener: (message: WorkflowEventMessage) => void) => {
      push = listener;
      return () => undefined;
    }),
    ...overrides,
  });
  installBridge(bridge);
  const view = render(<Shell environment={environment()} extra={<RunDock />} {...(initialState !== undefined ? { initialState } : {})} />);
  return { bridge, view, user: userEvent.setup(), event: (message: WorkflowEventMessage) => act(() => push(message)) };
}

type User = ReturnType<typeof userEvent.setup>;

async function openTool(user: User, name = /Logo Kit/) {
  await user.click(await screen.findByRole('tab', { name: 'All projects' }));
  const button = (await screen.findAllByRole('button', { name: 'Tools' }))[0]!;
  await waitFor(() => expect(button).not.toHaveAttribute('aria-disabled', 'true'));
  await user.click(button);
  await user.click(await screen.findByRole('menuitem', { name }));
  await screen.findByRole('button', { name: /Add files/ });
}

const openRuns = async (user: User) => user.click(within(await screen.findByRole('navigation', { name: 'Sections' })).getByRole('button', { name: /^Runs/ }));
const stripTabs = () => within(tabStrip()).getAllByRole('tab').map((tab) => tab.getAttribute('aria-label'));
const closeTab = async (user: User, name: RegExp) => {
  within(tabStrip()).getByRole('tab', { name }).focus();
  await user.keyboard('{Delete}');
};

async function startRun(user: User) {
  await user.click(screen.getByRole('button', { name: /Add files/ }));
  const button = screen.getByRole('button', { name: 'Start' });
  await waitFor(() => expect(button).toBeEnabled());
  await user.click(button);
}

describe('a tool tab', () => {
  it('opens beside the others, and opening the tool again shows it', async () => {
    const { user } = start();
    await openTool(user);
    expect(stripTabs()).toEqual(['All projects', 'Logo Kit']);
    expect(screen.getByRole('tab', { name: 'Logo Kit' })).toHaveAttribute('aria-selected', 'true');
    await openTool(user);
    expect(stripTabs()).toEqual(['All projects', 'Logo Kit']);
  });

  it('repeats no id when two tools that share an input key are open', async () => {
    const { user } = start({ workflowList: twoTools });
    await openTool(user);
    await openTool(user, /SEO guide/);
    const ids = [...document.querySelectorAll('[id]')].map((element) => element.id);
    expect(ids.filter((id) => id.startsWith('input-logo-reference'))).toHaveLength(2);
    expect(ids.filter((id, index) => ids.indexOf(id) !== index)).toEqual([]);
  });

  it('picks the AI tool of the form whose label was clicked, and repeats no id across the two', async () => {
    const installed = ['claude', 'codex'].map((name) => ({ name, binary: `/usr/local/bin/${name}`, version: '1.0.0', usable: true }));
    const report = detectReport({ providers: { installed, in_project: [], suggested: 'claude' } });
    const { user } = start({ workflowList: twoTools, workflowDetect: vi.fn(() => Promise.resolve(ok(report))) });
    const shown = () => within(document.querySelector<HTMLElement>('[role="tabpanel"]:not([hidden])')!);
    const settings = async () => user.click(shown().getByRole('button', { name: /More settings/ }));
    await openTool(user);
    await settings();
    await openTool(user, /SEO guide/);
    await settings();
    const chosen = () => [...document.querySelectorAll('[role="radio"][aria-checked="true"]')].filter((radio) => radio.getAttribute('value') === 'codex');
    expect(chosen()).toHaveLength(0);

    await user.click(await shown().findByText('Codex (OpenAI)'));
    expect(shown().getByRole('radio', { name: /Codex/ })).toBeChecked();
    expect(chosen()).toHaveLength(1);
    const ids = [...document.querySelectorAll('[id]')].map((element) => element.id);
    expect(ids.filter((id, index) => ids.indexOf(id) !== index)).toEqual([]);
  });

  it('closes at once while untouched', async () => {
    const { user } = start();
    await openTool(user);
    await closeTab(user, /^Logo Kit/);
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(stripTabs()).toEqual(['All projects']);
  });

  it('asks before closing once it holds files, keeps them across tabs, and starts over after', async () => {
    const { user } = start();
    await openTool(user);
    await user.click(screen.getByRole('button', { name: /Add files/ }));
    await user.click(await screen.findByRole('tab', { name: 'All projects' }));
    await user.click(screen.getByRole('tab', { name: /^Logo Kit/ }));
    expect(screen.getByText('mark.png')).toBeInTheDocument();

    await closeTab(user, /^Logo Kit/);
    const dialog = await screen.findByRole('dialog');
    expect(dialog).toHaveTextContent('What you chose in Logo Kit will be lost.');
    await user.click(within(dialog).getByRole('button', { name: 'Keep editing' }));
    expect(screen.getByText('mark.png')).toBeInTheDocument();

    await closeTab(user, /^Logo Kit/);
    await user.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Discard and close' }));
    await openTool(user);
    expect(screen.queryByText('mark.png')).not.toBeInTheDocument();
  });

  it('becomes the run’s tab on Start, in the same place, and Minimize closes it and goes back', async () => {
    const snapshot = running('/runs/1', 'Logo Kit · mark.png');
    const { user } = start({ toolStart: vi.fn(() => Promise.resolve({ started: true as const, snapshot })) });
    await openTool(user);
    await startRun(user);
    await waitFor(() => expect(stripTabs()).toEqual(['All projects', 'Logo Kit · mark.png · Running']));
    expect(screen.getByRole('heading', { level: 2, name: 'Logo Kit · mark.png' })).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Minimize' }));
    expect(stripTabs()).toEqual(['All projects']);
    expect(screen.getByRole('tab', { name: 'All projects' })).toHaveAttribute('aria-selected', 'true');
  });

  it('closes when its run joins the queue of a busy project', async () => {
    const { user } = start({
      toolStart: vi.fn(() =>
        Promise.resolve({
          started: false as const,
          queued: true as const,
          entry: { id: 'q1', workflow: 'logo-kit', projectPath: '/work/acme', projectId: 'p1', label: 'Logo Kit · mark.png', provider: 'claude' as const, enqueuedAt: 1, position: 1, state: 'queued' as const, blocker: null, problem: null },
        }),
      ),
    });
    await openTool(user);
    await startRun(user);
    await waitFor(() => expect(stripTabs()).toEqual(['All projects']));
    expect(await screen.findByText(/Logo Kit · mark\.png/, { selector: '[data-sonner-toast] *' })).toBeInTheDocument();
  });
});

describe('a start still in flight', () => {
  it('does not move the user when it is answered queued after they left the tab', async () => {
    const answer = deferred<never>();
    const { user } = start({ toolStart: vi.fn(() => answer.promise) });
    await openTool(user);
    await startRun(user);
    await openRuns(user);
    await act(async () => {
      answer.resolve({ started: false, queued: true, entry: queuedEntry } as never);
      await Promise.resolve();
    });
    await waitFor(() => expect(stripTabs()).toEqual(['All projects', 'Runs']));
    expect(screen.getByRole('tab', { name: 'Runs' })).toHaveAttribute('aria-selected', 'true');
    expect(await screen.findByRole('region', { name: /Runs · / })).toBeInTheDocument();
  });

  it('leaves a form filled again since as it is, and keeps the run', async () => {
    const answer = deferred<never>();
    const { user } = start({
      toolStart: vi.fn(() => answer.promise),
      workflowRunAgainInputs: vi.fn(() => Promise.resolve({ ok: true as const, workflow: 'logo-kit', destination: 'standalone' as const, projectId: null, provider: null, options: {}, files: [] })),
    });
    await openTool(user);
    await startRun(user);
    await openRuns(user);
    await user.click(await screen.findByRole('button', { name: 'More actions for Logo Kit · r1' }));
    await user.click(await screen.findByRole('menuitem', { name: 'Run again' }));
    await user.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Discard and fill' }));
    await act(async () => {
      answer.resolve({ started: true, snapshot: running('/runs/1', 'Logo Kit · mark.png') } as never);
      await Promise.resolve();
    });

    expect(stripTabs().filter((name) => name?.startsWith('Logo Kit'))).toEqual(['Logo Kit']);
    expect(screen.getByRole('button', { name: /Add files/ })).toBeInTheDocument();
    await openRuns(user);
    expect(await screen.findByRole('button', { name: 'Details of Logo Kit · mark.png' })).toBeInTheDocument();
  });

  /** A started tool run whose answer the test holds back, with Run again offered for it. */
  async function startHeld() {
    const answer = deferred<never>();
    const started = start({
      toolStart: vi.fn(() => answer.promise),
      workflowRunAgainInputs: vi.fn(() => Promise.resolve({ ok: true as const, workflow: 'logo-kit', destination: 'standalone' as const, projectId: null, provider: null, options: {}, files: [] })),
    });
    await openTool(started.user);
    await startRun(started.user);
    const resolve = (value: unknown) =>
      act(async () => {
        answer.resolve(value as never);
        await Promise.resolve();
      });
    return { ...started, resolve };
  }
  const startedAnswer = () => ({ started: true, snapshot: running('/runs/1', 'Logo Kit · mark.png') });
  const queuedAnswer = { started: false, queued: true, entry: queuedEntry };

  it.each([
    ['started', startedAnswer(), ['All projects', 'Logo Kit · mark.png · Running', 'Runs', 'Logo Kit']],
    ['queued', queuedAnswer, ['All projects', 'Runs', 'Logo Kit']],
  ])('gives Run again a new form, without asking, once the start it asked about is answered %s', async (_, value, tabs) => {
    const { user, resolve } = await startHeld();
    await openRuns(user);
    await user.click(await screen.findByRole('button', { name: 'More actions for Logo Kit · r1' }));
    await user.click(await screen.findByRole('menuitem', { name: 'Run again' }));
    expect(await screen.findByRole('dialog')).toHaveTextContent('will be lost');
    await resolve(value);

    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(stripTabs()).toEqual(tabs);
    expect(screen.getByRole('tab', { name: 'Logo Kit' })).toHaveAttribute('aria-selected', 'true');
    expect(await screen.findByRole('button', { name: /Add files/ })).toBeInTheDocument();
    expect(screen.queryByText('mark.png', { selector: '[role="tabpanel"]:not([hidden]) *' })).not.toBeInTheDocument();
    await waitFor(() => expect(document.activeElement).toBe(screen.getByRole('tab', { name: 'Logo Kit' })));
  });

  it.each([
    ['started', startedAnswer(), ['All projects', 'Logo Kit · mark.png · Running']],
    ['queued', queuedAnswer, ['All projects']],
  ])('dismisses the close question once the start is answered %s, with focus on a tab', async (_, value, tabs) => {
    const { user, resolve } = await startHeld();
    await closeTab(user, /^Logo Kit/);
    expect(await screen.findByRole('dialog')).toBeInTheDocument();
    await resolve(value);

    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(stripTabs()).toEqual(tabs);
    await waitFor(() => expect(within(tabStrip()).getAllByRole('tab')).toContain(document.activeElement));
  });

  it('asks before closing a tab during the pre-run check, which closing stops', async () => {
    const checked = { ...tool, steps: [{ ...tool.steps[0]!, clarify: true }] };
    const toolClarifyCancel = vi.fn(() => Promise.resolve());
    const toolStart = vi.fn(() => Promise.resolve({ started: false as const, message: 'not expected' }));
    const { user } = start({
      workflowList: vi.fn((kind?: 'project' | 'tool') => Promise.resolve(ok({ workflows: kind === 'tool' ? [checked] : [workflowDefinition()], features: ['clarify'] }))),
      toolClarify: vi.fn(() => deferred<never>().promise),
      toolClarifyCancel,
      toolStart,
    });
    await openTool(user);
    await startRun(user);
    await closeTab(user, /^Logo Kit/);
    const dialog = await screen.findByRole('dialog');
    expect(dialog).toHaveTextContent('The pre-run check is still running; closing stops it and nothing starts.');
    await user.click(within(dialog).getByRole('button', { name: 'Discard and close' }));
    expect(stripTabs()).toEqual(['All projects']);
    expect(toolClarifyCancel).toHaveBeenCalled();
    expect(toolStart).not.toHaveBeenCalled();
  });

  it('counts only the forms when closing the other tabs after a form became a run', async () => {
    const { user } = start(
      {
        listProjects: vi.fn(() => Promise.resolve(ok({ current: '2.48.0', projects: [projectRecord()] }))),
        workflowList: twoTools,
        toolStart: vi.fn(() => Promise.resolve({ started: true as const, snapshot: running('/runs/1', 'Logo Kit · mark.png') })),
      },
      projectState('metrics', projectRecord().project_id),
    );
    await openTool(user);
    await startRun(user);
    await waitFor(() => expect(within(tabStrip()).getByRole('tab', { name: /^Logo Kit · mark/ })).toBeInTheDocument());
    await openTool(user, /SEO guide/);
    await user.click(screen.getByRole('button', { name: /Add files/ }));
    fireEvent.contextMenu(within(tabStrip()).getByRole('tab', { name: /^project-1/ }));
    await user.click(await screen.findByRole('menuitem', { name: 'Close other tabs' }));
    const dialog = await screen.findByRole('dialog');
    expect(dialog).toHaveTextContent('1 change in the other tabs will be lost.');
    expect(dialog).not.toHaveTextContent('being started');
  });
});

describe('run tabs', () => {
  it('gives each run of the history its own tab, side by side, while Runs keeps the list', async () => {
    const { user } = start();
    await openRuns(user);
    await user.click(await screen.findByRole('button', { name: 'Details of Logo Kit · r1' }));
    await openRuns(user);
    expect(await screen.findByRole('table', { name: 'Run history' })).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Details of Logo Kit · r2' }));
    await openRuns(user);
    await user.click(screen.getByRole('button', { name: 'Details of Logo Kit · r1' }));
    expect(stripTabs().filter((name) => name?.startsWith('Logo Kit ·'))).toHaveLength(2);
    expect(within(tabStrip()).getByRole('tab', { name: /^Logo Kit · r1/ })).toHaveAttribute('aria-selected', 'true');
  });

  it('opens from a card and from the toast of its end, and closing it leaves the run going', async () => {
    const snapshot = running('/runs/1', 'Logo Kit · mark.png');
    const { bridge, user, event } = start({ toolStart: vi.fn(() => Promise.resolve({ started: true as const, snapshot })) });
    await openTool(user);
    await startRun(user);
    await waitFor(() => expect(stripTabs()).toHaveLength(2));
    await closeTab(user, /^Logo Kit · mark/);
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(bridge.workflowStop).not.toHaveBeenCalled();

    await openRuns(user);
    await user.click(await screen.findByRole('button', { name: 'Details of Logo Kit · mark.png' }));
    expect(stripTabs()).toEqual(['All projects', 'Runs', 'Logo Kit · mark.png · Running']);
    await closeTab(user, /^Logo Kit · mark/);

    event({ projectPath: '/runs/1', event: { event: 'end', reason: 'completed', failed_step: null } });
    await user.click(await screen.findByRole('button', { name: 'View result' }));
    expect(stripTabs()).toEqual(['All projects', 'Runs', 'Logo Kit · mark.png · Completed']);
  });

  it('asks before Run again fills an open intake that holds files', async () => {
    const workflowRunAgainInputs = vi.fn(() =>
      Promise.resolve({ ok: true as const, workflow: 'logo-kit', destination: 'standalone' as const, projectId: null, provider: null, options: {}, files: [] }),
    );
    const { user } = start({ workflowRunAgainInputs });
    await openTool(user);
    await user.click(screen.getByRole('button', { name: /Add files/ }));
    await openRuns(user);
    await user.click(await screen.findByRole('button', { name: 'More actions for Logo Kit · r1' }));
    await user.click(await screen.findByRole('menuitem', { name: 'Run again' }));

    const dialog = await screen.findByRole('dialog');
    expect(dialog).toHaveTextContent('What you chose in Logo Kit will be lost.');
    await user.click(within(dialog).getByRole('button', { name: 'Keep editing' }));
    expect(screen.getByText('mark.png')).toBeInTheDocument();
    expect(stripTabs().filter((name) => /^Logo Kit(?! ·)/.test(name ?? ''))).toHaveLength(1);
  });

  it('keeps the question on screen when Run again asks to replace a form meanwhile, and leaves the form alone', async () => {
    const answer = deferred<never>();
    const { user } = start({ workflowRunAgainInputs: vi.fn(() => answer.promise) });
    await openTool(user);
    await user.click(screen.getByRole('button', { name: /Add files/ }));
    await openRuns(user);
    await user.click(await screen.findByRole('button', { name: 'More actions for Logo Kit · r1' }));
    await user.click(await screen.findByRole('menuitem', { name: 'Run again' }));
    await closeTab(user, /^Logo Kit(?! ·)/);
    const dialog = await screen.findByRole('dialog');
    await act(async () => {
      answer.resolve({ ok: true, workflow: 'logo-kit', destination: 'standalone', projectId: null, provider: null, options: {}, files: [] } as never);
      await Promise.resolve();
    });

    expect(screen.getByRole('dialog')).toBe(dialog);
    expect(within(dialog).getByRole('button', { name: 'Discard and close' })).toBeInTheDocument();
    await user.click(within(dialog).getByRole('button', { name: 'Keep editing' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(screen.getByText('mark.png')).toBeInTheDocument();
  });

  it('opens from the run panel', async () => {
    const snapshot = running('/runs/1', 'Logo Kit · mark.png');
    const { user } = start({ toolStart: vi.fn(() => Promise.resolve({ started: true as const, snapshot })) });
    await openTool(user);
    await startRun(user);
    await user.click(await screen.findByRole('button', { name: 'Minimize' }));
    const dock = await screen.findByRole('region', { name: /Runs · 1 in total/ });
    await user.click(within(dock).getByRole('button', { name: 'Details of Logo Kit · mark.png' }));
    expect(within(tabStrip()).getByRole('tab', { name: /^Logo Kit · mark/ })).toHaveAttribute('aria-selected', 'true');
    expect(screen.getByRole('heading', { level: 2, name: 'Logo Kit · mark.png' })).toBeInTheDocument();
  });

  it('heads a past run that cannot be read with its label', async () => {
    const { user } = start({ workflowStatus: vi.fn(() => Promise.resolve({ ok: false as const, kind: 'unavailable' as const, message: 'no such path', exitCode: 2, command: 'status', durationMs: 0 })) });
    await openRuns(user);
    await user.click(await screen.findByRole('button', { name: 'Details of Logo Kit · r1' }));
    expect(await screen.findByRole('button', { name: 'Try again' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { level: 2, name: 'Logo Kit · r1' })).toBeInTheDocument();
  });

  it('is not saved: a restart drops it and falls back to All projects', () => {
    const saved = {
      version: 1,
      tabs: [{ id: 'task-1', projectId: null, section: 'runs', boardView: 'board', task: true }],
      activeTabId: 'task-1',
    } as unknown as NavigationState;
    const read = normalizeNavigationState(saved);
    expect(read.tabs).toEqual([]);
    expect(read.activeTabId).toBeNull();
  });
});
