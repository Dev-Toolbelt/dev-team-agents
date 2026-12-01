import { useEffect, useState } from 'react';

import { normalizeWorktreePath } from './format.js';

/**
 * The normalized paths of the worktrees that have a Docker stack, from `docker status` through the existing IPC.
 * A failure (no Docker, no CLI) is an empty set: the icon is a hint, never a requirement. Read when `enabled`
 * turns on and each time `token` changes.
 */
export function useDockerWorktrees(projectId: string, enabled: boolean, token: number): ReadonlySet<string> {
  const [paths, setPaths] = useState<ReadonlySet<string>>(new Set());
  useEffect(() => {
    if (!enabled) return undefined;
    let live = true;
    void window.devteam.dockerStatus(projectId).then(
      (result) => {
        if (!live) return;
        setPaths(
          result.ok && result.data.status.engine.available
            ? new Set(result.data.status.stacks.flatMap((stack) => (stack.worktree === null ? [] : [normalizeWorktreePath(stack.worktree)])))
            : new Set(),
        );
      },
      () => {
        if (live) setPaths(new Set());
      },
    );
    return () => {
      live = false;
    };
  }, [projectId, enabled, token]);
  return paths;
}
