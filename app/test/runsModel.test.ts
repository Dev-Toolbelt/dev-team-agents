/** The pure rules behind the run cards and the history (spec app-run-center S5, S14, S30-S34). */
import { describe, expect, it } from 'vitest';

import {
  NO_FILTERS,
  groupByDay,
  historyTone,
  periodRange,
  sortCards,
  toHistoryQuery,
  uniqueLabel,
  type RunCardModel,
} from '../src/renderer/runs/runsModel.js';
import type { WorkflowHistoryEntry } from '../src/shared/api.js';

const card = (key: string, state: RunCardModel['state'], overrides: Partial<RunCardModel> = {}): RunCardModel => ({
  key,
  state,
  label: key,
  workflow: 'logo-kit',
  path: '/p',
  standalone: false,
  startedAt: 1_000,
  endedAt: null,
  step: null,
  progress: 0,
  endTone: null,
  failedStep: null,
  fileCount: 0,
  hasApproval: false,
  provider: null,
  queue: null,
  ...overrides,
});

describe('the card order', () => {
  it('[spec:app-run-center#S5] puts a run waiting for the user first, then not-started, running, queued and finished-unseen', () => {
    const sorted = sortCards([card('done', 'unseen', { endedAt: 5 }), card('queued', 'queued'), card('run', 'running'), card('stuck', 'not-started'), card('wait', 'waiting')]);
    expect(sorted.map((entry) => entry.key)).toEqual(['wait', 'stuck', 'run', 'queued', 'done']);
  });

  it('[spec:app-run-center#S5] keeps the oldest start first among running runs, the first queued first, and the newest finished first', () => {
    const sorted = sortCards([
      card('late', 'running', { startedAt: 3_000 }),
      card('early', 'running', { startedAt: 1_000 }),
      card('q2', 'queued', { queue: { id: 'q2', position: 2, total: 2, blockerLabel: null, external: false, enqueuedAt: 20, problem: null, projectId: 'p' } }),
      card('q1', 'queued', { queue: { id: 'q1', position: 1, total: 2, blockerLabel: null, external: false, enqueuedAt: 10, problem: null, projectId: 'p' } }),
      card('old', 'unseen', { endedAt: 100 }),
      card('new', 'unseen', { endedAt: 200 }),
    ]);
    expect(sorted.map((entry) => entry.key)).toEqual(['early', 'late', 'q1', 'q2', 'new', 'old']);
  });
});

describe('the label collision suffix', () => {
  it('[spec:app-run-center#S14] leaves a free label alone and numbers the repeats from 2, filling the first free number', () => {
    expect(uniqueLabel('Design System · logo.png', [])).toBe('Design System · logo.png');
    expect(uniqueLabel('Design System · logo.png', ['Design System · logo.png'])).toBe('Design System · logo.png (2)');
    expect(uniqueLabel('Design System · logo.png', ['Design System · logo.png', 'Design System · logo.png (2)'])).toBe('Design System · logo.png (3)');
    expect(uniqueLabel('A', ['A', 'A (3)'])).toBe('A (2)');
  });

  it('[spec:app-run-center#S14] compares labels as typed, so a different case or spacing is a different name', () => {
    expect(uniqueLabel('Logo', ['logo', 'Logo '])).toBe('Logo');
  });
});

describe('what the history sends the CLI', () => {
  const now = new Date(2026, 11, 5, 15, 30);
  const day = 86_400;
  const midnight = new Date(2026, 11, 5).getTime() / 1000;

  it('asks for every status the list shows, a page at a time, with no other filter by default', () => {
    expect(toHistoryQuery(NO_FILTERS, now, 50, null)).toEqual({ statuses: ['completed', 'failed', 'cancelled', 'interrupted', 'needs-input'], limit: 50 });
  });

  it('sends the search, project, tool, status and period to the CLI and the cursor of the next page', () => {
    expect(toHistoryQuery({ query: ' acme ', project: 'p-1', period: 'yesterday', tool: 'logo-kit', status: 'waiting' }, now, 50, 'cursor-2')).toEqual({
      workflows: ['logo-kit'],
      projectIds: ['p-1'],
      statuses: ['needs-input'],
      since: midnight - day,
      until: midnight,
      query: 'acme',
      limit: 50,
      cursor: 'cursor-2',
    });
  });

  it('maps the site chip to the project workflows and No project to the standalone runs', () => {
    expect(toHistoryQuery({ ...NO_FILTERS, tool: 'site' }, now, 50, null)).toMatchObject({ kind: 'project' });
    expect(toHistoryQuery({ ...NO_FILTERS, project: 'none' }, now, 50, null)).toMatchObject({ noProject: true });
  });

  it('cuts the search at 80 characters and counts the periods in local days', () => {
    expect(toHistoryQuery({ ...NO_FILTERS, query: 'x'.repeat(200) }, now, 50, null).query).toHaveLength(80);
    expect(periodRange('today', now)).toEqual({ since: midnight });
    expect(periodRange('week', now)).toEqual({ since: midnight - 6 * day });
    expect(periodRange('any', now)).toEqual({});
  });
});

describe('the history rows', () => {
  const at = (day: number, hour: number) => new Date(2026, 11, day, hour).getTime() / 1000;

  it('groups rows by local day, keeping their order', () => {
    const groups = groupByDay([{ s: at(5, 14) }, { s: at(5, 9) }, { s: at(4, 22) }, { s: at(2, 8) }], (row) => row.s);
    expect(groups.map((group) => group.rows.length)).toEqual([2, 1, 1]);
    expect(groups.map((group) => group.key)).toEqual(['2026-12-5', '2026-12-4', '2026-12-2']);
  });

  const entry = (status: WorkflowHistoryEntry['status']): WorkflowHistoryEntry => ({
    run_id: 'r1',
    workflow: 'static-site',
    kind: 'project',
    destination: null,
    path: '/p',
    project_id: 'p1',
    provider: null,
    label: null,
    origin: 'app',
    started_at: 1,
    finished_at: 2,
    status,
    failed_step: null,
    waiting_on: status === 'needs-input' ? 'approval' : null,
    stop_cause: null,
    written_count: 0,
    resumable: true,
    folder_exists: true,
    workspace: false,
  });

  it('lists a run left waiting as Aguardando você, but not the one the screen already shows as a live waiting card, nor a running one', () => {
    expect(historyTone(entry('needs-input'), new Set())).toBe('waiting');
    expect(historyTone(entry('needs-input'), new Set(['r1']))).toBeNull();
    expect(historyTone(entry('running'), new Set())).toBeNull();
    expect(historyTone(entry('failed'), new Set())).toBe('failed');
  });
});
