// @vitest-environment jsdom
/**
 * Run links by place (ADR-0124): each workspace tab keeps its own run detail, Minimize and the way back return to the
 * tab and section they came from, a closed tab is never returned to, and a tab's history starts on its project.
 */
import './setup.js';
import '@testing-library/jest-dom/vitest';

import { act, cleanup, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useState } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { TabScope } from '../../src/renderer/navigation/tabScope.js';
import { RunsProvider, useRuns, type RunsContextValue, type ShellPlace } from '../../src/renderer/runs/RunsProvider.js';
import { RunsScreen } from '../../src/renderer/runs/RunsScreen.js';
import type { WorkflowHistory, WorkflowSnapshot } from '../../src/shared/api.js';
import { fakeBridge, installBridge, ok, workflowDefinition, workflowSnapshot, workflowStep } from './support.js';

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const tool = workflowDefinition({ name: 'logo-kit', kind: 'tool', title: 'Logo Kit', steps: [{ id: 'logo-kit', title: 'Logo kit', approx_minutes: 3, kind: 'command' }] });
const history: WorkflowHistory = { runs: [], next_cursor: null, total: 0, facets: { projects: [{ project_id: 'p2', path: '/work/other' }], standalone: true } };

function bridge() {
  const fake = fakeBridge({
    workflowList: vi.fn((kind?: 'project' | 'tool') => Promise.resolve(ok({ workflows: kind === 'tool' ? [tool] : [workflowDefinition()], features: ['history', 'outputs', 'run-ref', 'label'] }))),
    workflowHistory: vi.fn(() => Promise.resolve(ok(history))),
  });
  installBridge(fake);
  return fake;
}

const running = (path: string, label: string): WorkflowSnapshot =>
  workflowSnapshot({ projectPath: path, workflow: 'logo-kit', run_id: `run-${path}`, label, steps: [workflowStep({ id: 'logo-kit', title: 'Logo kit', status: 'running', started_at: 1_790_000_000 })] });

let api: RunsContextValue;
let go: (place: ShellPlace) => void;
function Grab() {
  api = useRuns();
  return null;
}

const TABS = [null, 'a', 'b'] as const;

function Shell({ initialProjectId }: { initialProjectId?: string }) {
  const [place, setPlace] = useState<ShellPlace>({ tabId: 'a', section: 'board' });
  go = setPlace;
  return (
    <RunsProvider place={place} onNavigate={setPlace}>
      <Grab />
      <p data-testid="place">{`${place.tabId ?? 'all'}:${place.section}`}</p>
      {TABS.map((tabId) => (
        <div key={tabId ?? 'all'} data-testid={`tab-${tabId ?? 'all'}`} hidden={place.tabId !== tabId}>
          <TabScope tabId={tabId ?? 'all'}>
            <RunsScreen tabId={tabId} active={place.tabId === tabId && place.section === 'runs'} initialProjectId={tabId === 'a' ? initialProjectId : undefined} />
          </TabScope>
        </div>
      ))}
    </RunsProvider>
  );
}

const adopt = (snapshot: WorkflowSnapshot) =>
  act(async () => {
    api.adoptRun(snapshot);
    await Promise.resolve();
  });
const move = (tabId: string | null, section: ShellPlace['section']) => act(() => go({ tabId, section }));
const open = (path: string) => act(() => api.openDetail({ path, workflow: 'logo-kit', runId: `run-${path}` }));
const tab = (id: string) => within(screen.getByTestId(`tab-${id}`));
const anyProjectFilter = { projectIds: expect.anything() as unknown };
const place = () => screen.getByTestId('place');

async function twoDetails() {
  bridge();
  render(<Shell />);
  await adopt(running('/a', 'Run A'));
  await adopt(running('/b', 'Run B'));
  open('/a');
  move('b', 'metrics');
  open('/b');
}

describe('a run detail belongs to the tab that opened it', () => {
  it('keeps one per tab, with no repeated id, and none in All projects', async () => {
    await twoDetails();
    expect(api.detailOf('a')?.path).toBe('/a');
    expect(api.detailOf('b')?.path).toBe('/b');
    expect(api.detailOf(null)).toBeNull();
    expect(tab('a').getByRole('button', { name: 'Minimize', hidden: true })).toBeInTheDocument();
    expect(tab('b').getByRole('button', { name: 'Minimize' })).toBeInTheDocument();
    const ids = Array.from(document.querySelectorAll('[id]'), (element) => element.id);
    expect(ids.filter((id, index) => ids.indexOf(id) !== index)).toEqual([]);
  });

  it('minimizes back to the tab and section it was opened from, leaving the other tab as it was', async () => {
    const user = userEvent.setup();
    await twoDetails();
    await user.click(tab('b').getByRole('button', { name: 'Minimize' }));
    expect(place()).toHaveTextContent('b:metrics');
    expect(api.detailOf('b')).toBeNull();
    move('a', 'runs');
    await user.click(tab('a').getByRole('button', { name: 'Minimize' }));
    expect(place()).toHaveTextContent('a:board');
  });

  it('keeps the first way back when a second detail is opened from the Runs section, and Back stays in the tab', async () => {
    const user = userEvent.setup();
    await twoDetails();
    open('/a');
    expect(api.detailOf('b')?.from).toEqual({ tabId: 'b', section: 'metrics' });
    act(() => api.closeDetail('b'));
    expect(api.detailOf('a')?.path).toBe('/a');
    move('a', 'runs');
    act(() => api.closeDetail());
    expect(api.detailOf('a')).toBeNull();
    expect(place()).toHaveTextContent('a:runs');
    open('/a');
    // Opened from the history of a project tab: Minimize goes to that project's Board.
    await user.click(tab('a').getByRole('button', { name: 'Minimize' }));
    expect(place()).toHaveTextContent('a:board');
  });
});

describe('a closed tab', () => {
  it('loses its detail, and a way back to it leads to All projects', async () => {
    await twoDetails();
    act(() => api.dropTab('b'));
    move('a', 'runs');
    expect(api.detailOf('b')).toBeNull();
    expect(api.detailOf('a')?.path).toBe('/a');
    act(() => api.navigate({ tabId: 'b', section: 'metrics' }));
    expect(place()).toHaveTextContent('all:projects');
  });

  it('is not the place an intake returns to', () => {
    bridge();
    render(<Shell />);
    move('b', 'runs');
    act(() => api.requestIntake({ kind: 'tool-intake', workflow: 'logo-kit' }));
    expect(place()).toHaveTextContent('all:projects');
    expect(api.intakeRequest?.returnPlace).toEqual({ tabId: 'b', section: 'runs' });
    act(() => api.dropTab('b'));
    act(() => api.navigate(api.intakeRequest?.returnPlace as ShellPlace));
    expect(place()).toHaveTextContent('all:projects');
  });
});

describe('a Library link', () => {
  it('carries the place it was asked from', () => {
    bridge();
    render(<Shell />);
    act(() => api.openLibrary('p1', 'run-1'));
    expect(api.libraryRequest).toMatchObject({ projectId: 'p1', runId: 'run-1', from: { tabId: 'a', section: 'board' } });
  });
});

describe('the history of a project tab', () => {
  it('starts on the project, and the user can clear it', async () => {
    const user = userEvent.setup();
    const fake = bridge();
    render(<Shell initialProjectId="p1" />);
    move('a', 'runs');
    const select = await tab('a').findByRole('combobox', { name: 'Project' });
    // The project has no run yet, so it is not among the facets: it is still the one selected.
    expect(select).toHaveValue('p1');
    await waitFor(() => expect(fake.workflowHistory).toHaveBeenLastCalledWith(expect.objectContaining({ projectIds: ['p1'] })));
    await user.click(tab('a').getAllByRole('button', { name: 'Clear filters' })[0] as HTMLElement);
    expect(select).toHaveValue('all');
    await waitFor(() => expect(fake.workflowHistory).toHaveBeenLastCalledWith(expect.not.objectContaining(anyProjectFilter)));
  });

  it('has no filter by default', async () => {
    const fake = bridge();
    render(<Shell />);
    move(null, 'runs');
    expect(await tab('all').findByRole('combobox', { name: 'Project' })).toHaveValue('all');
    await waitFor(() => expect(fake.workflowHistory).toHaveBeenLastCalledWith(expect.not.objectContaining(anyProjectFilter)));
  });
});
