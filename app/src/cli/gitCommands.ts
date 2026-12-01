/**
 * The `devteam git` commands this app may run (per-project Git tab), kept apart from
 * `operations.ts` for the reason `dockerCommands.ts` is.
 *
 * Seven are reads (`compat.READ_ONLY`): nothing in them can change a repository. `cleanup` is the eighth and is
 * `compat.STORE_NEUTRAL` (ADR-0084): its preview reads, and `--apply` deletes stale branches and worktrees, so it
 * is run only from `main/gitIpc.ts` after its checks. `--path` is always a
 * folder main resolved from a project id; `--worktree` is a path main took from the last `git worktrees`
 * body. `--json` is appended by `invoke.ts`.
 *
 * `--query` and `--file` carry text the user typed or a file name, either of which may start with `-`, so
 * they are `inline` (`--query=<text>`): one token argparse cannot read as a flag.
 */

export const GIT_READ_ONLY_COMMANDS: readonly (readonly string[])[] = Object.freeze([
  ['git', 'worktrees'],
  ['git', 'status'],
  ['git', 'branches'],
  ['git', 'log'],
  ['git', 'commit'],
  ['git', 'diff'],
  ['git', 'prs'],
]);

/** `compat.STORE_NEUTRAL`: it writes to the repository only, never to a declared store shape. */
export const GIT_STORE_NEUTRAL_COMMANDS: readonly (readonly string[])[] = Object.freeze([['git', 'cleanup']]);

type Shape = {
  readonly operands: 0 | 1 | 2 | 3;
  readonly flags: Readonly<Record<string, 'value' | 'bare' | 'repeatable' | 'inline'>>;
};

/** Keyed like `COMMAND_SHAPES`: the command words joined with a space. */
export const GIT_SHAPES: Readonly<Record<string, Shape>> = Object.freeze({
  'git worktrees': { operands: 0, flags: { '--path': 'value' } },
  'git status': { operands: 0, flags: { '--path': 'value', '--worktree': 'value' } },
  'git branches': { operands: 0, flags: { '--path': 'value', '--worktree': 'value' } },
  'git log': {
    operands: 0,
    flags: {
      '--path': 'value',
      '--worktree': 'value',
      '--ref': 'value',
      '--tip': 'value',
      '--skip': 'value',
      '--limit': 'value',
      '--query': 'inline',
    },
  },
  'git commit': { operands: 0, flags: { '--path': 'value', '--sha': 'value' } },
  'git diff': {
    operands: 0,
    flags: { '--path': 'value', '--worktree': 'value', '--sha': 'value', '--file': 'inline', '--staged': 'bare', '--unstaged': 'bare' },
  },
  'git prs': { operands: 0, flags: { '--path': 'value', '--state': 'value' } },
  // `--digest` is the preview's own (64 hex characters); `--branch`, `--worktree` and `--remote` are names and paths of that preview.
  'git cleanup': {
    operands: 0,
    flags: { '--path': 'value', '--apply': 'bare', '--digest': 'value', '--branch': 'repeatable', '--worktree': 'repeatable', '--remote': 'repeatable' },
  },
});
