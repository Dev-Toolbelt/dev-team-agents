/**
 * The `devteam docker` commands this app may run (ADR-0081), kept apart from `operations.ts` for
 * the reason `workflowCommands.ts` is.
 *
 * `project`, `status`, `usage` and `logs` are `compat.READ_ONLY`. `stop`, `clean`, `up` and `down` are
 * `compat.STORE_NEUTRAL`: they change the engine, never a declared store shape, so a declared
 * client is never refused them and they join `READ_ONLY_COMMANDS` (the never-refused set), not
 * `GATED_COMMANDS`. Their safety is not the gate's: the main process shows a native confirmation
 * naming what it will touch, and builds the canonical argv (`docker stop`, `docker clean --apply
 * --orphans …`) itself. `test/operations.test.ts` checks both lists against `compat.py`.
 *
 * `up --apply` is the only command here that starts a stack, and only after a native dialog; `--all` / `--hint` / `--since` are not allowed: the app
 * acts on one registered project's checkout at a time.
 */

export const DOCKER_READ_ONLY_COMMANDS: readonly (readonly string[])[] = Object.freeze([
  ['docker', 'project'],
  ['docker', 'status'],
  ['docker', 'usage'],
  ['docker', 'logs'],
]);

/** `compat.STORE_NEUTRAL`: they write to the container engine only. */
export const DOCKER_STORE_NEUTRAL_COMMANDS: readonly (readonly string[])[] = Object.freeze([
  ['docker', 'stop'],
  ['docker', 'clean'],
  // `up` previews without `--apply` and starts with it; `down` removes one stack's containers and networks.
  ['docker', 'up'],
  ['docker', 'down'],
]);

/** `compat.MUTATING` (ADR-0085): `map` edits the additive `docker.compose_files` key of `project.json`, a file the user commits. */
export const DOCKER_GATED_COMMANDS: readonly (readonly string[])[] = Object.freeze([['docker', 'map']]);

type Shape = {
  readonly operands: 0 | 1 | 2 | 3;
  readonly flags: Readonly<Record<string, 'value' | 'bare' | 'repeatable'>>;
};

/** Keyed like `COMMAND_SHAPES`: the command words joined with a space. `--path` is always a folder main resolved from a project id. */
export const DOCKER_SHAPES: Readonly<Record<string, Shape>> = Object.freeze({
  'docker project': { operands: 0, flags: { '--path': 'value' } },
  'docker status': { operands: 0, flags: { '--path': 'value', '--orphans': 'bare' } },
  'docker usage': { operands: 0, flags: { '--path': 'value' } },
  // The operand is a service name main checked against the last status of that project.
  'docker logs': { operands: 1, flags: { '--path': 'value', '--tail': 'value', '--errors': 'bare' } },
  'docker stop': { operands: 0, flags: { '--path': 'value' } },
  // `--project` is a compose project name the preview listed and the user confirmed; `--all` is absent.
  'docker clean': {
    operands: 0,
    flags: { '--apply': 'bare', '--orphans': 'bare', '--volumes': 'bare', '--project': 'repeatable', '--path': 'value' },
  },
  // `--project` is the previewed stack name (apply) or a stack name main checked against the last status; one only.
  // `--expect` is the config digest the preview returned (64 hex characters).
  // `--stream` (with `--apply` for `up`) makes the CLI print the compose output as JSON Lines events, ending with the result.
  'docker up': {
    operands: 0,
    flags: { '--apply': 'bare', '--path': 'value', '--project': 'value', '--expect': 'value', '--stream': 'bare' },
  },
  'docker down': { operands: 0, flags: { '--path': 'value', '--project': 'value', '--stream': 'bare' } },
  // `--file` is a relative path main checked; `--apply` is always present and `--file` or `--clear`, never both.
  'docker map': { operands: 0, flags: { '--apply': 'bare', '--path': 'value', '--file': 'repeatable', '--clear': 'bare' } },
});
