/**
 * The deadline of the two new writes. `invoke.ts` is replaced by a recorder, so the assertion is on the option
 * `invokeDevteam` receives, not on a wall-clock race: a branch delete over a slow disk or a remote call outlives the
 * 20 s default, and killing it halfway would leave a half-applied cleanup.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest';

const invokeDevteam = vi.hoisted(() => vi.fn());

vi.mock('../src/cli/invoke.js', () => ({ invokeDevteam, DEFAULT_TIMEOUT_MS: 20_000 }));

import { dockerMap } from '../src/cli/dockerOperations.js';
import { gitCleanupApply } from '../src/cli/gitOperations.js';
import { GATED_TIMEOUT_MS } from '../src/cli/operations.js';

beforeEach(() => {
  invokeDevteam.mockReset();
  invokeDevteam.mockResolvedValue({
    outcome: 'contract-breach',
    reason: 'no-document',
    detail: 'recorded only',
    exitCode: 0,
    stdout: '',
    stderr: '',
    command: { binary: 'x', args: [], display: 'x' },
    durationMs: 0,
  });
});

const CONTEXT = { binary: '/x/devteam', cwd: '/x' };
const DIGEST = 'a'.repeat(64);
const firstOptions = (): { timeoutMs: number; args: string[] } => (invokeDevteam.mock.calls as { timeoutMs: number; args: string[] }[][])[0]![0]!;

describe('write deadlines', () => {
  it('gives the cleanup apply at least 300 s and --apply as the third word', async () => {
    await gitCleanupApply(CONTEXT, '/p', { digest: DIGEST, branches: ['a'], worktrees: [], remote: [] });
    const options = firstOptions();
    expect(GATED_TIMEOUT_MS).toBeGreaterThanOrEqual(300_000);
    expect(options.timeoutMs).toBeGreaterThanOrEqual(300_000);
    expect(options.args.slice(0, 3)).toEqual(['git', 'cleanup', '--apply']);
  });

  it('gives docker map --apply the long write deadline too', async () => {
    await dockerMap(CONTEXT, '/p', { files: ['infra/compose.yml'] });
    const options = firstOptions();
    expect(options.timeoutMs).toBeGreaterThanOrEqual(300_000);
    expect(options.args.slice(0, 3)).toEqual(['docker', 'map', '--apply']);
  });

  it('spawns nothing for a cleanup with no digest or nothing selected', async () => {
    expect((await gitCleanupApply(CONTEXT, '/p', { digest: 'x', branches: ['a'], worktrees: [], remote: [] })).ok).toBe(false);
    expect((await gitCleanupApply(CONTEXT, '/p', { digest: DIGEST, branches: [], worktrees: [], remote: [] })).ok).toBe(false);
    expect(invokeDevteam).not.toHaveBeenCalled();
  });
});
