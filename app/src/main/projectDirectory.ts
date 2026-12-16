import { homedir } from 'node:os';
import path, { type PlatformPath } from 'node:path';

const PROJECT_DIR = '.dev-team-agents';

/**
 * The folder a picked directory stands for: a choice that is, or is inside, a
 * `.dev-team-agents` folder is the project holding that folder. When that project would be
 * the home folder or a filesystem root the choice is returned untouched, because the CLI
 * refuses the original path and would accept the rewritten one.
 */
export function projectFolderFor(chosen: string, home: string = homedir(), paths: PlatformPath = path): string {
  const { root } = paths.parse(chosen);
  const segments = chosen.slice(root.length).split(paths.sep);
  const index = segments.findIndex((segment) => segment.toLowerCase() === PROJECT_DIR);
  if (index <= 0) return chosen;
  const outside = root + segments.slice(0, index).join(paths.sep);
  if (paths.relative(home, outside) === '') return chosen;
  return outside;
}
