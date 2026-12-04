// @vitest-environment jsdom
/**
 * The Board's page header and navigation: the trail per view, the way back, where the
 * Board/Canvas switch lives, and that the kanban row only offers drag-scrolling while it overflows.
 */
import './setup.js';
import '@testing-library/jest-dom/vitest';

import { cleanup, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { Board } from '../../src/renderer/screens/Board.js';
import type { BoardFeed } from '../../src/shared/api.js';
import { NOW, boardProject, boardSession, boardTask } from '../fixtures/board.js';
import { boardFeed, fakeBridge, installBridge } from './support.js';

// The canvas has its own tests; here it only has to exist.
vi.mock('../../src/renderer/screens/Canvas.js', () => ({ Canvas: () => <p>canvas stub</p> }));

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const clock = () => NOW * 1000;

function renderBoard(props: { backTo?: string; onBack?: () => void } = {}) {
  const feed: BoardFeed = boardFeed({
    projects: [boardProject({ project_id: 'proj-a', root: '/repo/storefront', sessions: [boardSession({ tasks: [boardTask({ key: 'a' })] })] })],
  });
  installBridge(
    fakeBridge({
      taskBoard: vi.fn(() => Promise.resolve(feed)),
      onTaskBoard: vi.fn(() => () => undefined),
    }),
  );
  render(<Board clock={clock} {...props} />);
}

const heading = () => screen.getByRole('heading', { level: 2 });

async function openProject(user: ReturnType<typeof userEvent.setup>) {
  const list = await screen.findByRole('list', { name: 'Projects with tasks' });
  await user.click(within(list).getByText('storefront').closest('button')!);
  await screen.findByRole('tab', { name: 'storefront', selected: true });
}

describe('Board page header', () => {
  it('shows the trail for each view: overview, project and canvas', async () => {
    const user = userEvent.setup();
    renderBoard();
    await screen.findByRole('list', { name: 'Projects with tasks' });
    expect(heading()).toHaveTextContent(/^Task board$/);

    await openProject(user);
    expect(heading()).toHaveTextContent(/^Task board\s*storefront$/);

    await user.click(within(screen.getByRole('group', { name: 'View' })).getByRole('button', { name: 'Canvas' }));
    expect(heading()).toHaveTextContent(/^Task board\s*storefront\s*Canvas$/);
    expect(within(heading()).getByText('Canvas')).toHaveAttribute('aria-current', 'page');
  });

  it('returns to the overview from the Task board crumb', async () => {
    const user = userEvent.setup();
    renderBoard();
    await openProject(user);

    await user.click(within(heading()).getByRole('button', { name: 'Task board' }));

    expect(screen.getByRole('tab', { name: 'Overview', selected: true })).toBeInTheDocument();
    expect(heading()).toHaveTextContent(/^Task board$/);
  });

  it('returns from the canvas to the project board from the project crumb', async () => {
    const user = userEvent.setup();
    renderBoard();
    await openProject(user);
    await user.click(within(screen.getByRole('group', { name: 'View' })).getByRole('button', { name: 'Canvas' }));

    await user.click(within(heading()).getByRole('button', { name: 'storefront' }));

    expect(heading()).toHaveTextContent(/^Task board\s*storefront$/);
    expect(within(screen.getByRole('group', { name: 'View' })).getByRole('button', { name: 'Board' })).toHaveAttribute('aria-pressed', 'true');
  });

  it('names the way back "Back to Overview" in a project and goes there', async () => {
    const user = userEvent.setup();
    renderBoard({ backTo: 'Projects', onBack: vi.fn() });
    await openProject(user);

    await user.click(screen.getByRole('button', { name: 'Back to Overview' }));

    expect(screen.getByRole('tab', { name: 'Overview', selected: true })).toBeInTheDocument();
  });

  it('names the way back after the screen it came from on the overview and calls onBack', async () => {
    const user = userEvent.setup();
    const onBack = vi.fn();
    renderBoard({ backTo: 'Projects', onBack });
    await screen.findByRole('list', { name: 'Projects with tasks' });

    await user.click(screen.getByRole('button', { name: 'Back to Projects' }));

    expect(onBack).toHaveBeenCalledTimes(1);
  });

  it('has no back button on the overview when there is nowhere to go back to', async () => {
    renderBoard();
    await screen.findByRole('list', { name: 'Projects with tasks' });
    expect(screen.queryByRole('button', { name: /^Back to/ })).not.toBeInTheDocument();
  });
});

describe('Board/Canvas switch', () => {
  it('is absent on the overview and sits in the tabs row once a project tab is active', async () => {
    const user = userEvent.setup();
    renderBoard();
    await screen.findByRole('list', { name: 'Projects with tasks' });
    expect(screen.queryByRole('group', { name: 'View' })).not.toBeInTheDocument();

    await openProject(user);
    const view = screen.getByRole('group', { name: 'View' });
    expect(view.parentElement?.parentElement).toContainElement(screen.getByRole('tablist', { name: 'Board tabs' }));
    // The project has no heading of its own any more.
    expect(screen.queryByRole('heading', { level: 3 })).not.toBeInTheDocument();

    await user.click(screen.getByRole('tab', { name: 'Overview' }));
    expect(screen.queryByRole('group', { name: 'View' })).not.toBeInTheDocument();
  });
});

describe('Kanban row drag-scrolling', () => {
  it('offers the grab cursor only while the columns overflow', async () => {
    const user = userEvent.setup();
    renderBoard();
    await openProject(user);
    expect(screen.getByRole('group', { name: 'Kanban columns' })).not.toHaveClass('cursor-grab');
    expect(screen.queryByText(/hold and drag to scroll/i)).not.toBeInTheDocument();

    cleanup();
    vi.spyOn(HTMLElement.prototype, 'scrollWidth', 'get').mockReturnValue(1200);
    vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockReturnValue(760);
    renderBoard();
    await openProject(user);
    expect(screen.getByRole('group', { name: 'Kanban columns' })).toHaveClass('cursor-grab');
    expect(screen.getByRole('group', { name: 'Kanban columns' })).toHaveAccessibleDescription(/hold and drag to scroll/i);
  });
});
