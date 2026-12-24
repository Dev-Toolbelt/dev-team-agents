/**
 * The board of the first project in the feed, hosted as a workspace tab hosts it: the feed above,
 * the board/canvas choice held by the host (ADR-0124).
 */
import { useState } from 'react';

import { BoardFeedProvider, useBoardFeed } from '../../src/renderer/boardFeed.js';
import { boardProjectName } from '../../src/renderer/boardModel.js';
import { ProjectBoard } from '../../src/renderer/screens/ProjectBoard.js';
import type { BoardView } from '../../src/shared/navigationState.js';

export interface HostedBoardProps {
  readonly clock?: () => number;
  readonly active?: boolean;
}

function FirstProject({ clock, active = true }: HostedBoardProps) {
  const { feed } = useBoardFeed();
  const [view, setView] = useState<BoardView>('board');
  const [projectId, setProjectId] = useState<string | null>(null);
  const first = feed.projects[0];
  // The tab keeps its project even when the feed stops listing it.
  if (projectId === null && first !== undefined) setProjectId(first.project_id);
  // With an empty feed the tab still shows a project: the one the fixtures call `proj-a`.
  const shown = projectId ?? 'proj-a';
  const project = feed.projects.find((each) => each.project_id === shown);
  const name = project === undefined ? 'storefront' : boardProjectName(project, {});
  return (
    <ProjectBoard
      projectId={shown}
      name={name}
      view={view}
      onViewChange={setView}
      active={active}
      {...(clock !== undefined ? { clock } : {})}
    />
  );
}

export function Board(props: HostedBoardProps) {
  return (
    <BoardFeedProvider>
      <FirstProject {...props} />
    </BoardFeedProvider>
  );
}
