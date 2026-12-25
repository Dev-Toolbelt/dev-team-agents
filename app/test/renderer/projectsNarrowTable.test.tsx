// @vitest-environment jsdom
/**
 * The Projects table in a narrow container. jsdom applies no container query, so these check what
 * it can: the hidden values are also under the project name, the classes that switch between the
 * two, and the column spans that must hold in both layouts.
 */
import './setup.js';
import '@testing-library/jest-dom/vitest';

import { cleanup, render, screen, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { Projects } from '../../src/renderer/screens/Projects.js';
import { NARROW_ONLY, WIDE_ONLY, WIDE_ONLY_COLUMNS } from '../../src/renderer/screens/projectColumns.js';
import { environment, fakeBridge, installBridge, ok, project } from './support.js';

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const listed = project({
  mode: 'copy',
  providers: ['claude', 'codex'],
  preferences: { auto_update: true, worktree_active: false, suppress_notifications: false },
});

function mount() {
  installBridge(
    fakeBridge({
      listProjects: vi.fn(() => Promise.resolve(ok({ current: '2.48.0', projects: [listed] }))),
      projectFolders: vi.fn(() => Promise.resolve({ folders: [{ id: 'empty', name: 'Empty', parentId: null, collapsed: false }], membership: {} })),
    }),
  );
  render(<Projects environment={environment()} />);
}

const hasClasses = (element: Element, classes: string) => classes.split(' ').every((name) => element.classList.contains(name));
/** How many columns a row covers, in the wide layout or in the narrow one. */
const span = (row: HTMLElement, layout: 'wide' | 'narrow') =>
  [...row.querySelectorAll<HTMLTableCellElement>('td, th')]
    .filter((cell) => layout === 'wide' || !hasClasses(cell, WIDE_ONLY))
    .reduce((total, cell) => total + cell.colSpan, 0);

describe('Projects — the narrow table', () => {
  it('repeats every hidden column, named, under the project name', async () => {
    mount();
    // The folders land after the list and remount the rows: query only once they are in.
    await screen.findByText(/drag projects here/i);
    const row = (await screen.findByRole('button', { name: /project-1 — open project/i })).closest('tr')!;
    const details = row.querySelector<HTMLElement>('[data-narrow-details]')!;

    expect(hasClasses(details, NARROW_ONLY)).toBe(true);
    const terms = [...details.querySelectorAll('dt')].map((term) => term.textContent);
    expect(terms).toEqual(['Mode', 'Providers', 'Worktree', 'Notifications']);
    const [mode, providers, worktree, notifications] = [...details.querySelectorAll('dd')];
    expect(mode).toHaveTextContent('copy');
    expect(within(providers!).getByText('Claude Code')).toBeInTheDocument();
    expect(within(providers!).getByText('Codex')).toBeInTheDocument();
    expect(worktree).toHaveTextContent('Off');
    expect(notifications).toHaveTextContent('On');
  });

  it('hides exactly those columns, and keeps the actions', async () => {
    mount();
    await screen.findByText('project-1');

    const hidden = screen.getAllByRole('columnheader').filter((header) => hasClasses(header, WIDE_ONLY));
    expect(hidden.map((header) => header.textContent)).toEqual(['Mode', 'Providers', 'Worktree', 'Notifications']);
    expect(hidden).toHaveLength(WIDE_ONLY_COLUMNS);
    expect(hasClasses(screen.getByRole('columnheader', { name: 'Actions' }), WIDE_ONLY)).toBe(false);
  });

  it('covers the same columns in every row, in both layouts', async () => {
    mount();
    await screen.findByText(/drag projects here/i);

    const rows = screen.getAllByRole('row');
    const columns = span(rows[0]!, 'wide');
    for (const row of rows) {
      expect(span(row, 'wide')).toBe(columns);
      expect(span(row, 'narrow')).toBe(columns - WIDE_ONLY_COLUMNS);
    }
  });
});
