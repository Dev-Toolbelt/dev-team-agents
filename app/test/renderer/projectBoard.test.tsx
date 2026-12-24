// @vitest-environment jsdom
/** The board of one project on its own, as a workspace tab hosts it (ADR-0124). */
import './setup.js';
import '@testing-library/jest-dom/vitest';

import { act, cleanup, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useState } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { BoardFeedProvider } from '../../src/renderer/boardFeed.js';
import { TabScope } from '../../src/renderer/navigation/tabScope.js';
import { ProjectBoard } from '../../src/renderer/screens/ProjectBoard.js';
import type { BoardFeed } from '../../src/shared/api.js';
import type { BoardView } from '../../src/shared/navigationState.js';
import { NOW, boardProject, boardSession, boardTask } from '../fixtures/board.js';
import { boardFeed, fakeBridge, installBridge } from './support.js';

// The canvas has its own tests; here it only has to exist.
vi.mock('../../src/renderer/screens/Canvas.js', () => ({ Canvas: () => <p>canvas stub</p> }));

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const clock = () => NOW * 1000;

const storefront = () =>
  boardFeed({
    projects: [boardProject({ project_id: 'proj-a', root: '/repo/storefront', sessions: [boardSession({ tasks: [boardTask({ key: 'a', content: 'Wire the cart' })] })] })],
  });

function setup(feed: BoardFeed | Promise<BoardFeed> = storefront()) {
  let push: (next: BoardFeed) => void = () => undefined;
  const bridge = fakeBridge({
    taskBoard: vi.fn(() => Promise.resolve(feed)),
    onTaskBoard: vi.fn((listener: (next: BoardFeed) => void) => {
      push = listener;
      return () => undefined;
    }),
  });
  installBridge(bridge);
  return { bridge, push: (next: BoardFeed) => act(() => push(next)) };
}

function Hosted({ projectId = 'proj-a', active = true, initial = 'board' }: { projectId?: string; active?: boolean; initial?: BoardView }) {
  const [view, setView] = useState<BoardView>(initial);
  return <ProjectBoard projectId={projectId} name="Storefront" view={view} onViewChange={setView} active={active} clock={clock} />;
}

const heading = () => screen.getByRole('heading', { level: 2 });

describe('ProjectBoard', () => {
  it('shows the project under its name, with the switch and controls in the header', async () => {
    setup();
    render(
      <BoardFeedProvider>
        <Hosted />
      </BoardFeedProvider>,
    );
    expect(await screen.findByText('Wire the cart')).toBeInTheDocument();
    expect(heading()).toHaveTextContent(/^Storefront$/);
    const header = heading().closest('header')!;
    expect(within(header).getByRole('group', { name: 'View' })).toBeInTheDocument();
    expect(within(header).getByLabelText('Period')).toHaveValue('7d');
    expect(within(header).getByRole('button', { name: 'Refresh' })).toBeInTheDocument();
    expect(within(header).getByRole('button', { name: 'Board settings' })).toBeInTheDocument();
  });

  it('switches to the canvas through the host, filling the height', async () => {
    const user = userEvent.setup();
    setup();
    render(
      <BoardFeedProvider>
        <Hosted />
      </BoardFeedProvider>,
    );
    await screen.findByText('Wire the cart');
    await user.click(screen.getByRole('button', { name: 'Canvas' }));
    expect(await screen.findByText('canvas stub')).toBeVisible();
    expect(screen.getByRole('button', { name: 'Canvas' })).toHaveAttribute('aria-pressed', 'true');
    expect(heading()).toHaveTextContent(/^Storefront\s*Canvas$/);
    expect(heading().closest('section')).toHaveClass('flex-1');
  });

  it('says so when the project has no tasks', async () => {
    setup();
    render(
      <BoardFeedProvider>
        <Hosted projectId="proj-empty" />
      </BoardFeedProvider>,
    );
    expect(await screen.findByText(/This project has no tasks yet/)).toBeInTheDocument();
    expect(screen.queryByRole('group', { name: 'Kanban columns' })).not.toBeInTheDocument();
  });

  it('shares one subscription and one first read between boards, with no repeated id', async () => {
    const { bridge, push } = setup();
    render(
      <BoardFeedProvider>
        <TabScope tabId="t1">
          <Hosted />
        </TabScope>
        <TabScope tabId="t2">
          <Hosted />
        </TabScope>
      </BoardFeedProvider>,
    );
    expect(await screen.findAllByText('Wire the cart')).toHaveLength(2);
    expect(bridge.onTaskBoard).toHaveBeenCalledTimes(1);
    expect(bridge.taskBoard).toHaveBeenCalledTimes(1);
    const ids = Array.from(document.querySelectorAll('[id]'), (each) => each.id);
    expect(new Set(ids).size).toBe(ids.length);
    expect(ids).toEqual(expect.arrayContaining(['board-period--t1', 'board-period--t2']));

    push(boardFeed({ projects: [] }));
    expect(screen.getAllByText(/This project has no tasks yet/)).toHaveLength(2);
  });

  it('drops a failure notice on the board that was left, and keeps it on the others', async () => {
    const user = userEvent.setup();
    const { bridge } = setup();
    vi.mocked(bridge.refreshTaskBoard).mockRejectedValue(new Error('main is gone'));
    const boards = (firstActive: boolean) => (
      <BoardFeedProvider>
        <TabScope tabId="t1">
          <Hosted active={firstActive} />
        </TabScope>
        <TabScope tabId="t2">
          <Hosted />
        </TabScope>
      </BoardFeedProvider>
    );
    const view = render(boards(true));
    await screen.findAllByText('Wire the cart');
    await user.click(screen.getAllByRole('button', { name: 'Refresh' })[0]!);
    expect(await screen.findAllByRole('alert')).toHaveLength(2);

    view.rerender(boards(false));
    view.rerender(boards(true));
    expect(screen.getAllByRole('alert')).toHaveLength(1);
  });

  it('draws no controls or notices while hidden', async () => {
    setup(boardFeed({ ...storefront(), status: 'retrying' }));
    render(
      <BoardFeedProvider>
        <Hosted active={false} />
      </BoardFeedProvider>,
    );
    await screen.findByText('Wire the cart');
    expect(screen.queryByLabelText('Period')).not.toBeInTheDocument();
    expect(screen.queryByText('Reconnecting to the task stream.')).not.toBeInTheDocument();
  });

  it('keeps its own period when the host gives none', async () => {
    const user = userEvent.setup();
    setup();
    render(
      <BoardFeedProvider>
        <Hosted />
      </BoardFeedProvider>,
    );
    await screen.findByText('Wire the cart');
    await user.selectOptions(screen.getByLabelText('Period'), 'all');
    expect(screen.getByLabelText('Period')).toHaveValue('all');
  });

  it('retires the alert of a failed first read when a push arrives', async () => {
    const failed = Promise.reject(new Error('boom'));
    failed.catch(() => undefined);
    const { push } = setup(failed);
    render(
      <BoardFeedProvider>
        <Hosted />
      </BoardFeedProvider>,
    );
    expect(await screen.findByText('The task board could not be loaded: boom')).toBeInTheDocument();
    push(storefront());
    expect(screen.queryByText(/could not be loaded/)).not.toBeInTheDocument();
    expect(screen.getByText('Wire the cart')).toBeInTheDocument();
  });
});
