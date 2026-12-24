// @vitest-environment jsdom
/**
 * The Board's page header and navigation: the trail per view, where the
 * Board/Canvas switch lives, and that the kanban row only offers drag-scrolling while it overflows.
 */
import './setup.js';
import '@testing-library/jest-dom/vitest';

import { cleanup, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { Board } from './boardHost.js';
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

function renderBoard() {
  const feed: BoardFeed = boardFeed({
    projects: [boardProject({ project_id: 'proj-a', root: '/repo/storefront', sessions: [boardSession({ tasks: [boardTask({ key: 'a' })] })] })],
  });
  installBridge(
    fakeBridge({
      taskBoard: vi.fn(() => Promise.resolve(feed)),
      onTaskBoard: vi.fn(() => () => undefined),
    }),
  );
  render(<Board clock={clock} />);
}

const heading = () => screen.getByRole('heading', { level: 2 });

async function openProject() {
  await screen.findByRole('group', { name: 'Kanban columns' });
}

describe('Board page header', () => {
  it('shows the trail for each view: project and canvas', async () => {
    const user = userEvent.setup();
    renderBoard();
    await openProject();
    expect(heading()).toHaveTextContent(/^storefront$/);

    await user.click(within(screen.getByRole('group', { name: 'View' })).getByRole('button', { name: 'Canvas' }));
    expect(heading()).toHaveTextContent(/^storefront\s*Canvas$/);
    expect(within(heading()).getByText('Canvas')).toHaveAttribute('aria-current', 'page');
  });

  it('returns from the canvas to the project board from the project crumb', async () => {
    const user = userEvent.setup();
    renderBoard();
    await openProject();
    await user.click(within(screen.getByRole('group', { name: 'View' })).getByRole('button', { name: 'Canvas' }));

    await user.click(within(heading()).getByRole('button', { name: 'storefront' }));

    expect(heading()).toHaveTextContent(/^storefront$/);
    expect(within(screen.getByRole('group', { name: 'View' })).getByRole('button', { name: 'Board' })).toHaveAttribute('aria-pressed', 'true');
  });
});

describe('Board/Canvas switch', () => {
  it('sits in the page header', async () => {
    renderBoard();
    await openProject();
    expect(heading().closest('header')).toContainElement(screen.getByRole('group', { name: 'View' }));
    // The project has no heading of its own.
    expect(screen.queryByRole('heading', { level: 3 })).not.toBeInTheDocument();
  });
});

describe('Kanban row drag-scrolling', () => {
  it('offers the grab cursor only while the columns overflow', async () => {
    renderBoard();
    await openProject();
    expect(screen.getByRole('group', { name: 'Kanban columns' })).not.toHaveClass('cursor-grab');
    expect(screen.queryByText(/hold and drag to scroll/i)).not.toBeInTheDocument();

    cleanup();
    vi.spyOn(HTMLElement.prototype, 'scrollWidth', 'get').mockReturnValue(1200);
    vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockReturnValue(760);
    renderBoard();
    await openProject();
    expect(screen.getByRole('group', { name: 'Kanban columns' })).toHaveClass('cursor-grab');
    expect(screen.getByRole('group', { name: 'Kanban columns' })).toHaveAccessibleDescription(/hold and drag to scroll/i);
  });
});
