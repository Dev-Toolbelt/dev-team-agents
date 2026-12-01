/**
 * The `devteam git` commands this app may run (per-project Git tab), kept apart from
 * `operations.ts` for the reason `dockerCommands.ts` is.
 *
 * All seven are reads (`compat.READ_ONLY`): nothing here can change a repository. `--path` is always a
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
});
