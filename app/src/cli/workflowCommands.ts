/**
 * The project-workflow commands this app may run (ADR-0073), kept apart from `operations.ts`
 * for the reason `onboardingCommands.ts` is.
 *
 * `list`, `preflight`, `status` and `artifact` only read; `export` is store-neutral (below); `run` creates a folder's repository,
 * binds it and runs provider commands, and `answer` records a decision in the run record; the framework
 * classifies both in `compat.MUTATING`, so they join `GATED_COMMANDS`. `test/operations.test.ts` checks both lists against `compat.py`.
 *
 * `run` never completes on its own; it goes through `streamDevteam`, which consults the same shapes
 * (`workflowOperations.ts`). So does `clarify` (ADR-0120), the tool's pre-run check, which is `compat.READ_ONLY`.
 */

export const WORKFLOW_READ_ONLY_COMMANDS: readonly (readonly string[])[] = Object.freeze([
  ['workflow', 'list'],
  ['workflow', 'preflight'],
  ['workflow', 'status'],
  ['workflow', 'artifact'],
  // ADR-0094: the machine's run history and the outputs of a bound project.
  ['workflow', 'history'],
  ['workflow', 'outputs'],
  // ADR-0120: the pre-run check. It runs a read-only provider session in a throwaway folder of the store, removed when it
  // ends, and writes nothing in a project: `compat.READ_ONLY`.
  ['workflow', 'clarify'],
]);

/**
 * `compat.STORE_NEUTRAL`: `export` reads a step's files and writes only the file the caller names
 * with `--to`, never the store or the project. A declared client is never refused it, so it is
 * listed with the read-only commands in `operations.ts`; the test tells the two tables apart.
 */
export const WORKFLOW_STORE_NEUTRAL_COMMANDS: readonly (readonly string[])[] = Object.freeze([['workflow', 'export']]);

export const WORKFLOW_GATED_COMMANDS: readonly (readonly string[])[] = Object.freeze([
  ['workflow', 'run'],
  // ADR-0086: records the user's decision at an approval step in the run record (`compat.MUTATING`).
  ['workflow', 'answer'],
]);

type Shape = {
  readonly operands: 0 | 1 | 2 | 3;
  readonly flags: Readonly<Record<string, 'value' | 'bare' | 'repeatable' | 'inline'>>;
};

/** Keyed like `COMMAND_SHAPES`: the command words joined with a space. */
export const WORKFLOW_SHAPES: Readonly<Record<string, Shape>> = Object.freeze({
  'workflow list': { operands: 0, flags: { '--kind': 'value' } },
  // The operand is the workflow's name; `--input` is `key=path`, once per file.
  'workflow preflight': {
    operands: 1,
    flags: {
      '--path': 'value',
      '--standalone': 'bare',
      '--provider': 'value',
      '--repo': 'value',
      '--mode': 'value',
      '--input': 'repeatable',
      '--option': 'repeatable',
    },
  },
  'workflow run': {
    operands: 1,
    flags: {
      '--path': 'value',
      '--standalone': 'bare',
      '--provider': 'value',
      '--repo': 'value',
      '--visibility': 'value',
      '--mode': 'value',
      '--input': 'repeatable',
      '--option': 'repeatable',
      '--resume': 'bare',
      '--answers-file': 'value',
    },
  },
  // ADR-0120. The operand is the tool's name; `--answers-file` is a file main wrote in its own data directory.
  'workflow clarify': {
    operands: 1,
    flags: {
      '--path': 'value',
      '--standalone': 'bare',
      '--provider': 'value',
      '--input': 'repeatable',
      '--option': 'repeatable',
      '--answers-file': 'value',
    },
  },
  // The operand is the approval step's id; `--choice` is one of the ids the `approval` event listed.
  'workflow answer': { operands: 1, flags: { '--choice': 'value', '--notes': 'value', '--path': 'value' } },
  // `--all`: one row per registered project that holds a run record (the resume picker).
  // `--run` (ADR-0094): the kept record of one run of the folder, by its id.
  'workflow status': { operands: 0, flags: { '--path': 'value', '--all': 'bare', '--workflow': 'value', '--run': 'value' } },
  // The operand is a step id.
  'workflow artifact': { operands: 1, flags: { '--path': 'value', '--workflow': 'value', '--run': 'value' } },
  // ADR-0094. The text and the cursor may begin with `-`, so they travel as `--flag=value`.
  'workflow history': {
    operands: 0,
    flags: {
      '--path': 'value',
      '--workflow': 'repeatable',
      '--kind': 'value',
      '--project': 'repeatable',
      '--no-project': 'bare',
      '--status': 'repeatable',
      '--since': 'value',
      '--until': 'value',
      '--query': 'inline',
      '--limit': 'value',
      '--cursor': 'inline',
    },
  },
  'workflow outputs': { operands: 0, flags: { '--path': 'value' } },
  // The operand is a step id; `--written` (a tool run's results, ADR-0092) takes none. `--to` is the
  // absolute destination the user chose; it never leaves the main process.
  'workflow export': {
    operands: 1,
    flags: {
      '--to': 'value',
      '--written': 'bare',
      '--key': 'value',
      '--file': 'value',
      '--overwrite': 'bare',
      '--path': 'value',
      '--workflow': 'value',
    },
  },
});
