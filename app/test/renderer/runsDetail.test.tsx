// @vitest-environment jsdom
/** A run's detail (spec app-run-center S39-S46, S52): header, sections, a live run, the failed variant, names only, moved files. */
import './setup.js';
import '@testing-library/jest-dom/vitest';

import { cleanup, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import type { WorkflowRunRecord } from '../../src/shared/api.js';
import { fakeBridge, installBridge, ok, workflowDefinition, workflowSnapshot, workflowStep } from './support.js';
import { render, RunScreen } from './newProjectSupport.js';

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const tool = workflowDefinition({ name: 'logo-kit', kind: 'tool', title: 'Logo Kit', steps: [{ id: 'logo-kit', title: 'Logo kit', approx_minutes: 3, kind: 'command' }] });
const site = workflowDefinition();
const step = (status: 'done' | 'running' | 'failed' | 'pending', at = 1_790_000_000) =>
  workflowStep({ id: 'logo-kit', title: 'Logo kit', status, started_at: status === 'pending' ? null : at, finished_at: status === 'done' ? at + 90 : null });
const finished = workflowSnapshot({
  projectPath: '/work/acme',
  workflow: 'logo-kit',
  destination: 'project',
  run_id: 'r1',
  label: 'Logo Kit · acme.png',
  origin: 'cli',
  state: 'ended',
  end: { reason: 'completed', failed_step: null, written: ['brand/logo.svg'] },
  steps: [step('done')],
});
const record = (inputs: WorkflowRunRecord['inputs'] = {}): WorkflowRunRecord => ({
  workflow: 'logo-kit',
  run_id: 'r1',
  provider: 'claude',
  repository: null,
  visibility: null,
  mode: null,
  options: {},
  answers: {},
  steps: [],
  resumable: false,
  inputs,
});
const common = { definition: tool, projectName: 'Acme', projectId: 'p1' as string | null, record: record(), provider: 'claude', onMinimize: undefined, onBack: vi.fn(), onResumed: vi.fn() };
const bridge = (extra: Parameters<typeof fakeBridge>[0] = {}) => installBridge(fakeBridge({ workflowArtifact: vi.fn(() => Promise.resolve(ok({ artifacts: [] }))), ...extra }));

describe('the header', () => {
  it('[spec:app-run-center#S39] shows the label, status, who started it, tool, project link, times, AI tool and the run-again action', async () => {
    const user = userEvent.setup();
    bridge();
    const onOpenProject = vi.fn();
    const onRunAgain = vi.fn();
    const onOpenLibrary = vi.fn();
    render(<RunScreen {...common} snapshot={finished} onOpenProject={onOpenProject} onRunAgain={onRunAgain} onOpenLibrary={onOpenLibrary} />);
    expect(screen.getByRole('heading', { level: 2, name: 'Logo Kit · acme.png' })).toBeInTheDocument();
    expect(screen.getByText('Completed')).toBeInTheDocument();
    expect(screen.getByText('via CLI')).toBeInTheDocument();
    const facts = screen.getByRole('heading', { level: 2 }).closest('header')!;
    for (const label of ['Tool:', 'Project:', 'Started:', 'Ended:', 'Duration:', 'AI tool:']) expect(within(facts).getByText(label)).toBeInTheDocument();
    expect(within(facts).getByText('1m 30s')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Acme' }));
    expect(onOpenProject).toHaveBeenCalledWith('p1');
    await user.click(screen.getByRole('button', { name: 'Run again with the same files' }));
    expect(onRunAgain).toHaveBeenCalledTimes(1);
    await user.click(screen.getByRole('button', { name: 'See in the project Library' }));
    expect(onOpenLibrary).toHaveBeenCalledWith('p1');
  });

  it('[spec:app-run-center#S39] says No project for a run with no project, and offers Resume instead of run again for a site run', () => {
    bridge();
    const standalone = workflowSnapshot({ ...finished, destination: 'standalone', projectPath: '/runs/1' });
    const { unmount } = render(<RunScreen {...common} projectId={null} snapshot={standalone} />);
    expect(screen.getByText('Project:').closest('div')).toHaveTextContent('No project');
    unmount();
    const failedSite = workflowSnapshot({ projectPath: '/work/acme', workflow: 'static-site', state: 'ended', end: { reason: 'failed', failed_step: 'brief' }, steps: [workflowStep({ id: 'brief', title: 'Client briefing', status: 'failed', started_at: 1 })] });
    render(<RunScreen {...common} definition={site} snapshot={failedSite} onResume={vi.fn()} onRunAgain={vi.fn()} record={{ ...record(), workflow: 'static-site', resumable: true }} />);
    expect(screen.getAllByRole('button', { name: 'Resume' }).length).toBeGreaterThan(0);
    expect(screen.queryByRole('button', { name: /Run again/ })).not.toBeInTheDocument();
  });
});

describe('the sections of an ended run', () => {
  it('[spec:app-run-center#S40][spec:app-run-center#S52] puts What was done, then the files, then Activity folded behind View details, with Steps and Inputs used beside them', async () => {
    const user = userEvent.setup();
    bridge();
    render(<RunScreen {...common} snapshot={finished} />);
    const order = ['What was done', /^Files produced/, 'Activity'].map((name) => screen.getByRole('heading', { level: 3, name }));
    for (let at = 1; at < order.length; at += 1) expect(order[at - 1]!.compareDocumentPosition(order[at]!) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(screen.getByRole('heading', { level: 3, name: 'Steps' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { level: 3, name: 'Inputs used' })).toBeInTheDocument();
    const toggle = screen.getByRole('button', { name: 'View details' });
    expect(toggle).toHaveAttribute('aria-expanded', 'false');
    await user.click(toggle);
    expect(screen.getByRole('button', { name: 'Hide details' })).toHaveAttribute('aria-expanded', 'true');
  });
});

describe('a live run', () => {
  it('[spec:app-run-center#S41] keeps Minimize and Stop in the sticky header, starts with Activity folded and shows the step count', () => {
    bridge();
    const live = workflowSnapshot({ projectPath: '/runs/1', workflow: 'logo-kit', destination: 'standalone', steps: [step('running')] });
    render(<RunScreen {...common} projectId={null} snapshot={live} onMinimize={vi.fn()} />);
    for (const name of ['Minimize', 'Stop']) expect(screen.getByRole('button', { name }).closest('.sticky')).not.toBeNull();
    expect(screen.getByRole('button', { name: 'View details' })).toHaveAttribute('aria-expanded', 'false');
    expect(screen.getByRole('progressbar', { name: 'Steps of the run' })).toHaveAttribute('aria-valuetext', 'Step 1 of 1: Logo kit');
  });

  it('[spec:app-run-center#S41] shows the approval step of a waiting run where the user answers it', () => {
    bridge();
    const waiting = workflowSnapshot({
      state: 'ended',
      end: { reason: 'needs-input', failed_step: 'approval' },
      approval: { step: 'approval', choices: [{ id: 'a', label: 'Quiet', thesis: 'x' }] },
      steps: [workflowStep({ id: 'approval', title: 'Approve a layout', status: 'needs-input', started_at: 1 })],
    });
    render(<RunScreen {...common} definition={site} snapshot={waiting} onMinimize={vi.fn()} />);
    expect(screen.getByRole('heading', { name: 'Choose a layout to continue' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Minimize' })).toBeInTheDocument();
  });
});

describe('a failed run', () => {
  it('[spec:app-run-center#S44] says which step failed and why, marks the later steps Not run, and makes run again the main action', () => {
    bridge();
    const failed = workflowSnapshot({
      projectPath: '/runs/1',
      workflow: 'logo-kit',
      destination: 'standalone',
      state: 'ended',
      end: { reason: 'failed', failed_step: 'one' },
      problem: 'The provider stopped early.',
      steps: [workflowStep({ id: 'one', title: 'First', status: 'failed', started_at: 1 }), workflowStep({ id: 'two', title: 'Second' })],
    });
    render(<RunScreen {...common} projectId={null} snapshot={failed} onRunAgain={vi.fn()} />);
    expect(screen.getByText('Failed at step 1: First')).toBeInTheDocument();
    expect(screen.getByText('The provider stopped early.')).toBeInTheDocument();
    expect(within(screen.getByRole('region', { name: 'Steps' })).getByText('Not run')).toBeInTheDocument();
    expect(screen.getAllByRole('button', { name: 'Run again' }).length).toBeGreaterThan(0);
  });
});

describe('Inputs used', () => {
  it('[spec:app-run-center#S45] shows each client file by its name and type, never its path, and no content', () => {
    bridge();
    render(<RunScreen {...common} snapshot={finished} record={record({ logo: ['client-inputs/logo-reference/acme-logo.png', 'client-inputs/logo-reference/notes.pdf'] })} />);
    const inputs = screen.getByRole('region', { name: 'Inputs used' });
    expect(within(inputs).getByText('acme-logo.png')).toBeInTheDocument();
    expect(within(inputs).getByText(/· PNG/)).toBeInTheDocument();
    expect(within(inputs).getByText(/· PDF/)).toBeInTheDocument();
    expect(inputs).not.toHaveTextContent('client-inputs');
    expect(inputs).not.toHaveTextContent('/');
  });
});

describe('files that were moved', () => {
  it('[spec:app-run-center#S46] marks a produced file Not found with Open and Show in folder off, while the others keep their actions', async () => {
    const files = [
      { key: 'logo', path: '/work/acme/brand/logo.svg', kind: 'markdown' as const, content: '# x' },
      { key: 'gone', path: '/work/acme/brand/gone.md', kind: 'markdown' as const, content: '# y' },
    ];
    const item = (path: string, exists: boolean) => ({ step: 'logo-kit', key: path, title: path, path, type: 'file' as const, kind: 'text' as const, exists });
    bridge({
      workflowArtifact: vi.fn(() => Promise.resolve(ok({ artifacts: files }))),
      workflowOutputs: vi.fn(() => Promise.resolve(ok({ count: 2, groups: [{ workflow: 'logo-kit', kind: 'tool' as const, title: 'Logo Kit', run_id: 'r1', finished_at: 1, items: [item(files[0]!.path, true), item(files[1]!.path, false)] }] }))),
    });
    render(<RunScreen {...common} snapshot={finished} />);
    const region = await screen.findByRole('region', { name: /Files produced/ });
    await waitFor(() => expect(within(region).getByText('Not found')).toBeInTheDocument());
    expect(within(region).getByRole('button', { name: 'Open gone.md' })).toBeDisabled();
    expect(within(region).getByRole('button', { name: 'Show gone.md in folder' })).toBeDisabled();
    expect(within(region).getByRole('button', { name: 'Show logo.svg in folder' })).toBeEnabled();
  });

  it('[spec:app-run-center#S46] turns Download .zip and Show in folder off for a run folder that is gone', () => {
    bridge();
    const entry = { run_id: 'r1', workflow: 'logo-kit', kind: 'tool' as const, destination: 'standalone' as const, path: '/runs/1', project_id: null, provider: 'claude', label: 'L', origin: 'app' as const, started_at: 1, finished_at: 2, status: 'completed' as const, failed_step: null, waiting_on: null, stop_cause: null, written_count: 1, resumable: false, folder_exists: false, workspace: true };
    const standalone = workflowSnapshot({ ...finished, destination: 'standalone', projectPath: '/runs/1' });
    render(<RunScreen {...common} projectId={null} snapshot={standalone} past={{ runId: 'r1', entry }} onRunAgain={vi.fn()} />);
    expect(screen.getByRole('button', { name: 'Download .zip' })).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Show in folder' })).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Run again with the same files' })).toBeDisabled();
  });
});

describe('a tool run that is waiting for the user', () => {
  const waitingEntry = (over: Record<string, unknown> = {}) => ({ run_id: 'r1', workflow: 'logo-kit', kind: 'tool' as const, destination: 'standalone' as const, path: '/runs/1', project_id: null, provider: 'claude', label: 'L', origin: 'app' as const, started_at: 1, finished_at: 2, status: 'needs-input' as const, failed_step: 'logo-kit', waiting_on: 'decision' as 'decision' | null, stop_cause: null, written_count: 0, resumable: false, folder_exists: true, workspace: true, ...over });
  const waitingSnapshot = (over: Parameters<typeof workflowSnapshot>[0] = {}) =>
    workflowSnapshot({ projectPath: '/runs/1', workflow: 'logo-kit', destination: 'standalone', state: 'ended', end: { reason: 'needs-input', failed_step: 'logo-kit' }, steps: [step('running')], ...over });
  const DECISION = 'This run stopped because a step asked for a decision, and a tool run cannot be resumed. Run it again to start over.';
  const APPROVAL = 'This run stopped to ask for your approval, and a tool run cannot be resumed. Run it again to start over.';
  const expectWaitingWithoutResume = () => {
    const alert = screen.getAllByText('Waiting for you').map((el) => el.closest('[role="status"]')).find((el) => el !== null);
    expect(alert).toBeTruthy();
    expect(alert?.textContent ?? '').not.toMatch(/\bresume\b/i);
    expect(screen.queryByRole('button', { name: /resume/i })).not.toBeInTheDocument();
  };

  it('[spec:app-run-center#S44] offers Run again on a past run that waits on a decision, and never says Resume', async () => {
    bridge();
    const onRunAgain = vi.fn();
    render(<RunScreen {...common} projectId={null} snapshot={waitingSnapshot()} past={{ runId: 'r1', entry: waitingEntry() }} onRunAgain={onRunAgain} />);
    expect(screen.getByText(DECISION)).toBeInTheDocument();
    await userEvent.setup().click(screen.getByRole('button', { name: 'Run again' }));
    expect(onRunAgain).toHaveBeenCalled();
    expectWaitingWithoutResume();
  });

  it('[spec:app-run-center#S44] offers Run again on a past run that waits on an approval, and never says Resume', async () => {
    bridge();
    const onRunAgain = vi.fn();
    render(<RunScreen {...common} projectId={null} snapshot={waitingSnapshot()} past={{ runId: 'r1', entry: waitingEntry({ waiting_on: null }) }} onRunAgain={onRunAgain} />);
    expect(screen.getByText(APPROVAL)).toBeInTheDocument();
    await userEvent.setup().click(screen.getByRole('button', { name: 'Run again' }));
    expect(onRunAgain).toHaveBeenCalled();
    expectWaitingWithoutResume();
  });

  it('offers Run again on a live ended tool run that needs input, and never says Resume', async () => {
    bridge();
    const onRunAgain = vi.fn();
    render(<RunScreen {...common} projectId={null} snapshot={waitingSnapshot()} onRunAgain={onRunAgain} />);
    expect(screen.getByText(DECISION)).toBeInTheDocument();
    await userEvent.setup().click(screen.getByRole('button', { name: 'Run again' }));
    expect(onRunAgain).toHaveBeenCalled();
    expectWaitingWithoutResume();
  });

  it('[spec:app-run-center#S46] turns Run again off when the run folder is gone', () => {
    bridge();
    render(<RunScreen {...common} projectId={null} snapshot={waitingSnapshot()} past={{ runId: 'r1', entry: waitingEntry({ folder_exists: false }) }} onRunAgain={vi.fn()} />);
    expect(screen.getByRole('button', { name: 'Run again' })).toBeDisabled();
  });

  it('[spec:app-run-center#S44] keeps the Resume wording and no Run again for a project run', () => {
    bridge();
    const entry = waitingEntry({ destination: 'project', project_id: 'p1', resumable: true, path: '/work/acme' });
    const snapshot = waitingSnapshot({ projectPath: '/work/acme', destination: 'project', workflow: 'site' });
    render(<RunScreen {...common} definition={site} record={{ ...record(), resumable: true }} snapshot={snapshot} past={{ runId: 'r1', entry }} onResume={vi.fn()} onRunAgain={vi.fn()} />);
    expect(screen.getByRole('button', { name: 'Resume' })).toBeInTheDocument();
    expect(screen.getByText('This run stopped because a step asked for a decision. Resume it to continue.')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Run again/ })).not.toBeInTheDocument();
  });

  it('keeps Resume and the project wording on a project-bound tool run that can be resumed', () => {
    bridge();
    const entry = waitingEntry({ destination: 'project', project_id: 'p1', resumable: true, path: '/work/acme' });
    const snapshot = waitingSnapshot({ projectPath: '/work/acme', destination: 'project' });
    render(<RunScreen {...common} record={{ ...record(), resumable: true }} snapshot={snapshot} past={{ runId: 'r1', entry }} onResume={vi.fn()} onRunAgain={vi.fn()} />);
    expect(screen.getByRole('button', { name: 'Resume' })).toBeInTheDocument();
    expect(screen.getByText('This run stopped because a step asked for a decision. Resume it to continue.')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Run again/ })).not.toBeInTheDocument();
  });

  it('keeps the project wording and no Run again on a live project-bound tool run that can be resumed', () => {
    bridge();
    const snapshot = waitingSnapshot({ projectPath: '/work/acme', destination: 'project' });
    render(<RunScreen {...common} record={{ ...record(), resumable: true }} snapshot={snapshot} onResume={vi.fn()} onRunAgain={vi.fn()} />);
    expect(screen.getByText('This run stopped to ask for your approval. Resume it to answer.')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Run again/ })).not.toBeInTheDocument();
  });
});

describe('Answers before the run', () => {
  type Clarification = NonNullable<WorkflowRunRecord['clarification']>;
  const withCheck = (clarification: Clarification | null): WorkflowRunRecord => ({ ...record(), clarification });
  const items: Clarification['items'] = [
    { id: 'q1', question: 'Who is the audience?', recommended: 'Small studios', answer: 'Architects & **designers**\nin Lisbon', source: 'answered' },
    { id: 'q2', question: 'Which tone?', recommended: 'Warm and direct', answer: null, source: 'recommendation' },
    { id: 'q3', question: 'Any colour to avoid?', recommended: null, answer: null, source: 'none' },
  ];
  const renderWith = (clarification: Clarification | null, extra: Partial<Parameters<typeof RunScreen>[0]> = {}) => {
    bridge();
    return render(<RunScreen {...common} snapshot={finished} record={withCheck(clarification)} {...extra} />);
  };

  it('[spec:app-run-center#S62] shows a folded section under Activity, with the checks line and a numbered question and answer for each item', async () => {
    const user = userEvent.setup();
    renderWith({ rounds: 2, outcome: 'clear', items });
    const heading = screen.getByRole('heading', { level: 3, name: 'Answers before the run' });
    const activity = screen.getByRole('heading', { level: 3, name: 'Activity' });
    expect(activity.compareDocumentPosition(heading) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    const section = heading.closest('section')!;
    expect(within(section).getByText('Checked 2 times before running.')).toBeInTheDocument();
    const toggle = within(section).getByRole('button', { name: 'Show answers' });
    expect(toggle).toHaveAttribute('aria-expanded', 'false');
    expect(within(section).queryByRole('list')).not.toBeInTheDocument();
    await user.click(toggle);
    expect(within(section).getByRole('button', { name: 'Hide answers' })).toHaveAttribute('aria-expanded', 'true');
    const list = within(section).getByRole('list', { name: 'Answers before the run' });
    const rows = within(list).getAllByRole('listitem');
    expect(rows).toHaveLength(3);
    expect(rows[0]).toHaveTextContent('Who is the audience?');
    expect(rows[1]).toHaveTextContent('Which tone?');
    expect(rows[2]).toHaveTextContent('Any colour to avoid?');
  });

  it('[spec:app-run-center#S62] says Checked 1 time for one round', () => {
    renderWith({ rounds: 1, outcome: 'clear', items });
    expect(screen.getByText('Checked 1 time before running.')).toBeInTheDocument();
  });

  it('[spec:app-run-center#S62] shows the answered text as plain text, the used recommendation marked as such, and No answer when there was neither', async () => {
    const user = userEvent.setup();
    renderWith({ rounds: 1, outcome: 'clear', items });
    await user.click(screen.getByRole('button', { name: 'Show answers' }));
    const rows = within(screen.getByRole('list', { name: 'Answers before the run' })).getAllByRole('listitem');
    expect(rows[0]!.textContent).toContain('Architects & **designers**\nin Lisbon');
    expect(rows[0]!.querySelector('strong')).toBeNull();
    expect(within(rows[0]!).queryByText('Recommendation used')).not.toBeInTheDocument();
    expect(within(rows[1]!).getByText('Recommendation used')).toBeInTheDocument();
    expect(rows[1]).toHaveTextContent('Warm and direct');
    expect(within(rows[2]!).getByText('No answer')).toBeInTheDocument();
    expect(within(rows[2]!).queryByText('Recommendation used')).not.toBeInTheDocument();
  });

  it('[spec:app-run-center#S62] says Ran with open questions when the user ran anyway at the cap, and lists the items', async () => {
    const user = userEvent.setup();
    renderWith({ rounds: 3, outcome: 'cap-reached', items: [{ id: 'q2', question: 'Which tone?', recommended: 'Warm and direct', answer: null, source: 'recommendation' }] });
    expect(screen.getByText('Ran with open questions.')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Show answers' }));
    expect(within(screen.getByRole('list', { name: 'Answers before the run' })).getAllByRole('listitem')).toHaveLength(1);
  });

  it('[spec:app-run-center#S62] says Ran without checking for a skipped check and shows no list and no toggle', () => {
    renderWith({ rounds: 0, outcome: 'skipped', items: [] });
    expect(screen.getByRole('heading', { level: 3, name: 'Answers before the run' })).toBeInTheDocument();
    expect(screen.getByText('Ran without checking.')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /answers/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('list', { name: 'Answers before the run' })).not.toBeInTheDocument();
  });

  it('[spec:app-run-center#S62] shows no section for a record with no check, or a check that cleared with no questions', () => {
    const { unmount } = renderWith(null);
    expect(screen.queryByRole('heading', { name: 'Answers before the run' })).not.toBeInTheDocument();
    unmount();
    renderWith({ rounds: 1, outcome: 'clear', items: [] });
    expect(screen.queryByRole('heading', { name: 'Answers before the run' })).not.toBeInTheDocument();
  });

  it('[spec:app-run-center#S62] shows the section on a past run read from its record', () => {
    renderWith({ rounds: 1, outcome: 'clear', items }, { past: { runId: 'r1', entry: null } });
    expect(screen.getByRole('heading', { level: 3, name: 'Answers before the run' })).toBeInTheDocument();
  });
});

describe('a run that never started', () => {
  const dead = workflowSnapshot({ projectPath: '/work/site', workflow: null, run_id: null, state: 'ended', steps: [], end: { reason: 'failed', failed_step: null }, problem: 'the workflow cannot start', label: 'Logo Kit · a.png' });

  it('offers no Resume and claims no work, even with an earlier record kept for the folder', () => {
    bridge();
    render(<RunScreen {...common} definition={undefined} snapshot={dead} record={{ ...record(), resumable: true }} onResume={vi.fn()} onOpenLibrary={vi.fn()} />);
    expect(screen.getByText('The run did not start.')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Resume' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Run again|Library/ })).not.toBeInTheDocument();
    expect(screen.queryByText(/It worked in/)).not.toBeInTheDocument();
    expect(screen.queryByRole('heading', { level: 3, name: 'What was done' })).not.toBeInTheDocument();
  });

  it('offers its log, naming the run by its folder alone', async () => {
    const api = fakeBridge();
    installBridge(api);
    render(<RunScreen {...common} definition={undefined} snapshot={dead} record={null} onResume={vi.fn()} />);
    expect(screen.getByText('The log can contain client data. Review it before sharing.')).toBeInTheDocument();
    await userEvent.setup().click(screen.getByRole('button', { name: 'Download log' }));
    expect(api.saveRunLog).toHaveBeenCalledWith('/work/site', undefined, undefined);
  });

  it.each(['running', 'ended'] as const)('offers the log of a %s run by its workflow and run id', async (state) => {
    const api = fakeBridge();
    installBridge(api);
    const snapshot = workflowSnapshot({ projectPath: '/work/site', workflow: 'static-site', run_id: 'r1', state, steps: [], end: state === 'ended' ? { reason: 'completed', failed_step: null } : null });
    render(<RunScreen {...common} definition={site} snapshot={snapshot} record={null} onResume={vi.fn()} />);
    await userEvent.setup().click(screen.getByRole('button', { name: 'Download log' }));
    expect(api.saveRunLog).toHaveBeenCalledWith('/work/site', 'static-site', 'r1');
  });

  it('keeps Resume for a resumed run that died before its first line: it has its run id', () => {
    bridge();
    render(<RunScreen {...common} definition={site} snapshot={{ ...dead, workflow: 'static-site', run_id: 'r1' }} record={{ ...record(), resumable: true }} onResume={vi.fn()} />);
    expect(screen.getAllByRole('button', { name: 'Resume' }).length).toBeGreaterThan(0);
  });
});
