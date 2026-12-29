/**
 * The named operations this app can perform, and nothing else.
 *
 * Read-only for most of this file — `list`, `catalog*`, `doctor`, `prefsList` — plus the
 * project lifecycle's write actions at the bottom: `bindProject`, `unbindProject`,
 * `syncProject`, `syncAllProjects`, `setPin`, `planUpgrade`, `applyUpgrade`, and the
 * project-layer preference writes `prefsSet` / `prefsUnset`, and the global-skills
 * commands `skills list|show|install|remove`. One function
 * per screen's needs. Each builds its own argument vector — the renderer never supplies
 * one — and each validates the payload it got before handing it on.
 *
 * **Validation checks that required keys are present and of the right type. It does not
 * demand an exact key set.** ADR-0014 § 2 makes an *additive* payload change explicitly
 * non-breaking, so a client that rejected an unfamiliar key would break itself on a
 * change the contract permits. A *missing* key is the other direction: it is reported, and
 * where the key is a boolean claim about the world it is reported as **unknown** rather
 * than collapsed into `false` — see `ProjectRecord.path_exists`.
 *
 * **What this build may spawn is enforced, not merely listed.** `COMMAND_SHAPES` is
 * consulted by `run()` on every call, so an argv outside it is refused before a process
 * exists. The `compat` classification of those commands is asserted in
 * `test/operations.test.ts` against the same table the CLI classifies with.
 */

import { invokeDevteam, type InvokeOptions } from './invoke.js';
import { ACCOUNT_COMMANDS, ACCOUNT_SHAPES } from './accountCommands.js';
import { ONBOARDING_GATED_COMMANDS, ONBOARDING_READ_ONLY_COMMANDS, ONBOARDING_SHAPES } from './onboardingCommands.js';
import { DOCKER_GATED_COMMANDS, DOCKER_READ_ONLY_COMMANDS, DOCKER_SHAPES, DOCKER_STORE_NEUTRAL_COMMANDS } from './dockerCommands.js';
import { GIT_READ_ONLY_COMMANDS, GIT_SHAPES, GIT_STORE_NEUTRAL_COMMANDS } from './gitCommands.js';
import { WORKFLOW_GATED_COMMANDS, WORKFLOW_READ_ONLY_COMMANDS, WORKFLOW_SHAPES, WORKFLOW_STORE_NEUTRAL_COMMANDS } from './workflowCommands.js';
import { streamDevteam, type StreamEnd, type StreamHandle } from './stream.js';
import { explain, ranAndAnswered, type CliResult } from './contract.js';
import { CREDENTIALS_MAX_SECRET_BYTES, CREDENTIALS_MAX_SECURE_POINTERS, CREDENTIALS_SAVED_UNREADABLE } from '../shared/api.js';
import { textProblem } from '../shared/preferenceRules.js';
import { PLUGIN_ACTION_ID, PLUGIN_CONFIG_KEY, PLUGIN_NAME } from '../shared/pluginRules.js';
import { asProjectMetrics } from '../shared/projectMetrics.js';
import type {
  BoardColumn,
  BoardCounts,
  BoardLinkHost,
  BoardLinkKind,
  BoardRef,
  BoardSessionPr,
  BoardTaskPr,
  BoardReview,
  BoardReviewState,
  BoardProject,
  BoardSession,
  BoardSessionStatus,
  BoardTask,
  BoardTurn,
  BoardWorktree,
  BindMode,
  GraphEdge,
  GraphEdgeKind,
  GraphGroup,
  GraphGroupKind,
  GraphFindingDetail,
  GraphFindingDisposition,
  GraphFindingSeverity,
  GraphNode,
  GraphNodeKind,
  GraphNodeStatus,
  GraphPromptOrigin,
  GraphTodo,
  CostEstimate,
  ModelCost,
  ProjectMetrics,
  TaskGraph,
  BindProvider,
  BindReport,
  CatalogDetail,
  CatalogEntry,
  CatalogKind,
  CatalogListing,
  CatalogSummary,
  DoctorFinding,
  DoctorReport,
  MigrationMove,
  MigrationPlan,
  MigrationReport,
  NotificationLevel,
  OperationResult,
  PinReport,
  CredentialsLocalView,
  CredentialsPlaintextSecret,
  CredentialsSecureReport,
  CredentialsPatchOp,
  IntegrationConfigWrite,
  IntegrationPrepareReport,
  IntegrationPreparationPhase,
  IntegrationConnectReport,
  IntegrationDisconnectReport,
  IntegrationFact,
  IntegrationField,
  IntegrationList,
  IntegrationResources,
  IntegrationStatus,
  IntegrationTestReport,
  IntegrationTestResult,
  IntegrationView,
  PluginAction,
  PluginConfigField,
  PluginConfigOutcome,
  PluginConfigProblem,
  PluginConfigWrite,
  GlobalPluginList,
  PluginReconciliation,
  GlobalPluginToggleReport,
  InvalidPlugin,
  PluginList,
  PluginInstallReport,
  PluginRequirement,
  PluginRunResult,
  PluginStatus,
  PluginStatusFact,
  PluginToggleReport,
  PluginView,
  PreferencesImport,
  QueuedNotification,
  PreferenceValue,
  PreferenceWrite,
  ProjectList,
  ProjectPreferences,
  ProjectRecord,
  ProblemKind,
  SkillDetail,
  SkillInstallReport,
  SkillList,
  SkillProvider,
  SkillProviderFilter,
  SkillRecord,
  SkillRemoveReport,
  SyncAllReport,
  ToolRecord,
  ToolsReport,
  ToolStatus,
  UnbindReport,
  UpdateCheck,
  StoreAccessProblem,
  StoreAccessReport,
  StoreAccessState,
  UpdateReport,
  UpgradePlan,
  UpgradeReport,
} from '../shared/api.js';

/**
 * Everything an operation needs, and `cwd` is **required**.
 *
 * `cwd` used to be optional, so nothing set it and the child inherited the main process's
 * directory — `app/` under `npm start`, `/` for a Finder launch. `catalog --json` then
 * answered with a real `project_id` from one directory and `null` from another, and
 * `doctor` changed its project finding the same way, which is the state `CLAUDE-md/cli.md`
 * § Catalog forbids: the app "must never report the harness in two different states
 * depending on where the user was standing when they asked". Making it required means a
 * context cannot be constructed without deciding, and the decision is made once, in
 * `main/ipc.ts`.
 *
 * The same directory is also passed as an explicit `--path` to every command that accepts
 * one (see `COMMAND_SHAPES`), so the project answer comes from an argument the app chose
 * rather than from an ambient default. `doctor` gets `--no-project` instead, which is the
 * CLI's own switch for "check the store only, ignoring the cwd".
 */
export type CliContext = Required<Pick<InvokeOptions, 'binary' | 'cwd'>> &
  Pick<InvokeOptions, 'env' | 'timeoutMs' | 'declarationFile' | 'cancelOnQuit' | 'cancelKey'> & {
    /** Main-owned reservation, acquired atomically at execution, never by a renderer. */
    readonly enterMutation?: (continuation?: boolean) => (() => void) | null;
  };
// `secretStdin` is deliberately not part of `CliContext`: a context is reused and may be
// logged, a secret belongs to one invocation only.

/**
 * Subcommands this build runs that a declared client is never refused: `compat.READ_ONLY`,
 * plus the store-neutral leaves this build runs (the account leaves, `workflow export`).
 */
export const READ_ONLY_COMMANDS: readonly (readonly string[])[] = Object.freeze([
  ['version'],
  ['compat'],
  ['list'],
  ['catalog'],
  ['catalog', 'agents'],
  ['catalog', 'skills'],
  ['catalog', 'commands'],
  ['catalog', 'show'],
  ['prefs', 'list'],
  ['plugin', 'list'],
  ['plugin', 'global', 'list'],
  // ADR-0023. `resources` reaches the network but writes nothing the store keeps.
  ['integration', 'list'],
  ['integration', 'show'],
  ['integration', 'resources'],
  // ADR-0024. Reads the local credentials file; secret values are masked by the CLI itself.
  ['cred', 'local', 'show'],
  // ADR-0046. The one read that returns a secret: only `credentialsLocalCopyValue` runs it,
  // and its value goes from the main process to the clipboard, never to the renderer.
  ['cred', 'local', 'copy-value'],
  ['notifications', 'list'],
  ['notifications', 'watch'],
  ['skills', 'list'],
  ['skills', 'show'],
  ['tasks', 'list'],
  ['tasks', 'watch'],
  // The canvas: derives the session/turn/agent graph from the task records and traces.
  ['tasks', 'graph'],
  // Project metrics are a bounded local projection of the same execution traces.
  ['insights', 'report'],
  // ADR-0060. Read-only: reports which helper tools are present on this machine.
  ['tools', 'list'],
  // ADR-0029. Every `auth` leaf is `compat.STORE_NEUTRAL`; see `accountCommands.ts`.
  ...ACCOUNT_COMMANDS,
  // ADR-0030. `detect` inspects a folder and the PATH and writes nothing.
  ...ONBOARDING_READ_ONLY_COMMANDS,
  // ADR-0073. Four reads of a workflow definition, a folder and its stored run record.
  ...WORKFLOW_READ_ONLY_COMMANDS,
  // `workflow export` is `compat.STORE_NEUTRAL`: it writes only the file the user chose.
  ...WORKFLOW_STORE_NEUTRAL_COMMANDS,
  // ADR-0081. Four reads of the engine's compose labels; `docker stop`, `clean`, `up` and `down` are `compat.STORE_NEUTRAL`.
  ...DOCKER_READ_ONLY_COMMANDS,
  ...DOCKER_STORE_NEUTRAL_COMMANDS,
  // The per-project Git tab: seven reads of a repository, none of which writes.
  ...GIT_READ_ONLY_COMMANDS,
  ...GIT_STORE_NEUTRAL_COMMANDS,
]);

/**
 * Subcommands this build runs that the framework classifies in `compat.MUTATING`.
 *
 * **`doctor` alone was the whole list until this build.** It stayed alone because the
 * app had no project lifecycle: nothing else this app ran needed to change the store,
 * and admitting an entry here without needing one would have been a widening with no
 * corresponding capability to justify it.
 *
 * This build adds the five commands that *are* the project lifecycle — `bind`, `unbind`,
 * `sync`, `pin`, `upgrade` — because the UI now offers binding, unbinding, syncing,
 * pinning and upgrading a project, and every one of those five is listed in
 * `compat.MUTATING` with its own reason (`bind`: "writes project.json, the registry
 * entry, the manifest and every artifact"; `unbind`: "removes artifacts and rewrites the
 * registry entry"; `sync`: "rebuilds artifacts and rewrites the manifest"; `pin`: "writes
 * the pin into the registry entry"; `upgrade`: "relocates this project's memory into the
 * store"). None of the five can be reclassified as read-only to avoid this list; the
 * decision this app made instead is to run them, declare its schemas on every
 * invocation as it already did for `doctor`, and accept the framework's exit-4 refusal
 * as the real protection whenever the store is ahead of what this app understands.
 *
 * **Each addition here is deliberate, and the security posture that makes it safe lives
 * in `main/ipc.ts`, not in this file.** This table only says which command words may be
 * spawned; it is `ipc.ts` that resolves every write action's target against the
 * registry's own `list` answer before an argv is built (`resolveProject`), and that
 * treats `bind` — the one command with no existing project to resolve — as the
 * exception, refusing any path the main process did not itself hand back through
 * `chooseProjectDirectory`. Widening this list without that resolution in place would be
 * the defect the whole design exists to prevent.
 *
 * ADR-0024 § 5 widens the list by exactly two leaves, `cred local init` and `cred local
 * patch` (ops on stdin, `--expect-hash` required); ADR-0053 adds `cred local secure`.
 * `cred get`, `cred list` and `cred local exec` stay refused.
 *
 * Adding a further entry is again a decision to widen what this app can change. Make it
 * explicitly; `test/operations.test.ts` fails on an unreviewed addition.
 */
export const GATED_COMMANDS: readonly (readonly string[])[] = Object.freeze([
  ['doctor'],
  ['bind'],
  ['unbind'],
  ['sync'],
  ['pin'],
  ['upgrade'],
  // A v2 install converted from the bind dialog. Its plan writes nothing, but the command is
  // classified mutating by the CLI (`compat.py`) and the gate is per command, not per flag.
  // `--untrack` is the one path by which this app causes a git operation (`git rm -r
  // --cached` on the plan's own paths); see ADR-0015's amendment.
  ['migrate'],
  ['prefs', 'set'],
  ['prefs', 'unset'],
  // ADR-0019. `plugin run` is listed here although only some actions write: the framework
  // cannot know which, and the app has no way to tell the gate a script is harmless.
  ['plugin', 'install'],
  ['plugin', 'enable'],
  ['plugin', 'disable'],
  ['plugin', 'config', 'set'],
  ['plugin', 'config', 'unset'],
  ['plugin', 'run'],
  ['plugin', 'global', 'install'],
  ['plugin', 'global', 'enable'],
  ['plugin', 'global', 'disable'],
  ['plugin', 'global', 'config', 'set'],
  ['plugin', 'global', 'config', 'unset'],
  // ADR-0023. `test` writes the machine-local status record, `connect` writes the account
  // config and the token (which arrives on stdin, never argv).
  ['integration', 'connect'],
  ['integration', 'disconnect'],
  ['integration', 'config', 'set'],
  ['integration', 'config', 'unset'],
  ['integration', 'prepare'],
  ['integration', 'test'],
  // ADR-0024 § 5: the app's only window onto the local credentials file. `init` writes the
  // template, `patch` applies edits read from stdin. The allowlist widens to exactly these
  // two leaves plus `cred local show`; `cred get` and `cred list` stay forbidden.
  ['cred', 'local', 'init'],
  ['cred', 'local', 'patch'],
  // ADR-0053 § 5. One leaf: bare it lists plaintext secrets, with `--apply` it moves them into the
  // OS secret store. Gated as a whole, since the gate is per command. `cred local exec` (which
  // resolves values into a child process) is deliberately absent: a value must not enter this app.
  ['cred', 'local', 'secure'],
  // Writes `notifications-seen.json` in one project's machine-local state directory —
  // the smallest write this app makes, and still a write, so it is declared and gated
  // like every other. The id is validated (`NOTIFICATION_ID`) before it reaches argv.
  ['notifications', 'ack'],
  ['skills', 'install'],
  ['skills', 'remove'],
  // ADR-0060. Downloads helper tools into the user's machine-local bin directory, which is a
  // write outside the store. `tools` is exempt from the CLI's account gate, but not from this one.
  ['tools', 'install'],
  // ADR-0076: removes the core versions no project uses. Run by `main/storeGc.ts` in the
  // background with `--apply`; which versions stay is decided by the CLI's keep-set alone.
  ['store', 'gc'],
  // Grants Codex's Windows sandbox read access to devteam's folders. Run only as `--repair`, after a confirmation.
  ['store', 'access'],
  // ADR-0078: the update banner. `update` installs a release, moves `current` and syncs every
  // unpinned project (`compat.MUTATING`), and runs only from the banner's button. `update
  // --check` only reads GitHub and runs when the app starts and on an `update.available` click;
  // the gate is per command, not per flag.
  ['update'],
  // ADR-0030: the first-run action. It sets the chosen folder up, which is a write.
  ...ONBOARDING_GATED_COMMANDS,
  // ADR-0073: runs a workflow, which creates the repository, binds the folder and runs provider commands.
  ...WORKFLOW_GATED_COMMANDS,
  // ADR-0085: `docker map` writes the committed `project.json`; `docker stop`, `clean`, `up` and `down` stay store-neutral.
  ...DOCKER_GATED_COMMANDS,
]);

/**
 * Deadline for a gated command. `DEFAULT_TIMEOUT_MS` is sized for a read; a write killed at
 * 20 s is killed mid-mutation (a `sync` rebuilding artifacts, an `upgrade` relocating a
 * project's memory), which leaves the store's lock held until the CLI's own stale-lock
 * window passes and the store half-written. Still finite, so a wedged lock wait ends.
 */
export const GATED_TIMEOUT_MS = 5 * 60_000;

/**
 * Deadline for `tools install` (ADR-0060). A first run downloads up to nine tools, `semgrep` alone
 * over 100 MB, and `GATED_TIMEOUT_MS` would kill it mid-download. `bind` and `start` pass
 * `--no-tools` so they keep the short deadline; this step carries the long one. Still finite, so a
 * wedged download ends.
 */
export const TOOLS_INSTALL_TIMEOUT_MS = 30 * 60_000;

/** Deadline for `store access --repair`: it walks access lists, runs the sandbox and may wait on a Windows approval prompt. */
export const STORE_ACCESS_TIMEOUT_MS = 15 * 60_000;

function isStoreAccessArgv(args: readonly string[]): boolean {
  return args[0] === 'store' && args[1] === 'access';
}

function isToolsInstallArgv(args: readonly string[]): boolean {
  return args[0] === 'tools' && args[1] === 'install';
}

function isGatedArgv(args: readonly string[]): boolean {
  return GATED_COMMANDS.some((command) => command.every((word, index) => args[index] === word));
}

/** Every subcommand this build is allowed to run. */
export const ALLOWED_COMMANDS: readonly (readonly string[])[] = Object.freeze([
  ...READ_ONLY_COMMANDS,
  ...GATED_COMMANDS,
]);

export const CATALOG_KINDS: readonly CatalogKind[] = Object.freeze(['agents', 'skills', 'commands']);

// ── the argv boundary ─────────────────────────────────────────────────────────

/**
 * The full shape of every command this app may spawn: the words, how many positional
 * operands may follow, and which flags may be passed.
 *
 * **This table is enforced at runtime by `run()`, and that is the point of it.** The three
 * lists above had *no runtime consumer* — `GATED_COMMANDS` was read once to build a display
 * string, and `invokeDevteam` spawned whatever argv it was handed. A `credGet()` that ran
 * `['cred', 'get', key]` therefore typechecked, linted and passed every test, which made
 * the "never runs `cred get`" assertion a statement about a list nothing consulted.
 *
 * `--json` is deliberately **not** listed for any command: it is appended in `invoke.ts`,
 * so a caller that supplies one is a caller building an argv this layer did not intend.
 * That is also the second line of defence behind `validateEntryName` — an operand that
 * would read as a flag is refused here even if a call site stops validating it.
 */
export interface CommandShape {
  /** Positional operands the app may pass after the command words. `prefs set` takes two (key and value); `plugin config set` takes three. */
  readonly operands: 0 | 1 | 2 | 3;
  /**
   * Flags this command may be passed, and how each is used.
   *
   * `'repeatable'` is `'value'` in every way `argvProblem` checks it — a flag word
   * followed by a value token — named apart so the table states honestly that `bind`
   * means the flag to appear once per provider (`--provider claude --provider codex`)
   * rather than smuggling a joined list through a single occurrence (`--provider
   * "claude,codex"`, which the real CLI's `argparse` would read as one unknown choice).
   *
   * `'inline'` is a value that may start with `-` (a search text, a file named `-x`): it is
   * written `--flag=value` in one token, so `argparse` cannot read it as another flag, and the
   * two-token form is refused.
   */
  readonly flags: Readonly<Record<string, 'value' | 'bare' | 'repeatable' | 'inline'>>;
}

/** Keyed by the command words joined with a space. Pinned to `ALLOWED_COMMANDS` by a test. */
export const COMMAND_SHAPES: Readonly<Record<string, CommandShape>> = Object.freeze({
  version: { operands: 0, flags: {} },
  compat: { operands: 0, flags: {} },
  // `list` reads the registry; it resolves no project, so it takes no `--path`.
  list: { operands: 0, flags: {} },
  catalog: { operands: 0, flags: { '--path': 'value' } },
  'catalog agents': { operands: 0, flags: { '--path': 'value' } },
  'catalog skills': { operands: 0, flags: { '--path': 'value' } },
  'catalog commands': { operands: 0, flags: { '--path': 'value' } },
  'catalog show': { operands: 1, flags: { '--path': 'value' } },
  // `--no-project`: "check the store only, ignoring the cwd". Never `--reassign-identity`.
  // `--machine`: the machine prerequisites only (git, Python, providers), each with its fix.
  // The one positional is a project's path `main/ipc.ts` resolved from its id (`projectHealthCheck`,
  // ADR-0078), never a renderer string. The table cannot forbid a path beside `--machine`; only
  // `doctorMachine` builds that argv, without one, and the CLI ignores a path there.
  doctor: { operands: 1, flags: { '--machine': 'bare' } },
  // The one positional is the directory to bind — the path `chooseProjectDirectory`
  // offered, never one the renderer typed. See `main/ipc.ts` -> `resolveProject`.
  // `--no-tools`: always passed, so a bind never waits on downloads; `installTools` runs apart (ADR-0060).
  bind: {
    operands: 1,
    flags: { '--provider': 'repeatable', '--mode': 'value', '--pin': 'value', '--no-tools': 'bare' },
  },
  // The positional `path` this app never passes: every unbind names its target by
  // `--project-id`, resolved against `list` in `main/ipc.ts` first.
  unbind: { operands: 1, flags: { '--project-id': 'value', '--keep-artifacts': 'bare' } },
  sync: { operands: 1, flags: { '--all': 'bare', '--project-id': 'value' } },
  // `cmd_pin` resolves its target from `--path`/the positional path alone — there is no
  // `--project-id` on this command — so `main/ipc.ts` resolves the id to a path first.
  pin: { operands: 1, flags: { '--path': 'value', '--release': 'bare' } },
  // Same as `pin`: `upgrade.plan`/`upgrade.apply` take only a path, so the positional
  // here is always a path `main/ipc.ts` resolved from a `project_id`, never a renderer
  // string.
  upgrade: { operands: 1, flags: { '--apply': 'bare' } },
  migrate: {
    operands: 1,
    flags: { '--provider': 'repeatable', '--mode': 'value', '--apply': 'bare', '--untrack': 'bare' },
  },
  // The preference commands resolve their project from `--path` alone, so — as with `pin`
  // — the path is always one `main/ipc.ts` resolved from a `project_id`. `--scope` is
  // always `project`: the settings screen edits one project's layer and never the global
  // one, which would silently change every other bound project too.
  'prefs list': { operands: 0, flags: { '--path': 'value' } },
  'prefs set': { operands: 2, flags: { '--scope': 'value', '--path': 'value' } },
  'prefs unset': { operands: 1, flags: { '--scope': 'value', '--path': 'value' } },
  // ADR-0019 § 3. Every plugin command resolves its project from `--path` alone, so the path
  // is one `main/ipc.ts` resolved from a `project_id`. `--force` (enable anyway) is
  // deliberately absent: the UI has no way to say "I know a requirement is missing".
  'plugin list': { operands: 0, flags: { '--path': 'value' } },
  'plugin global list': { operands: 0, flags: {} },
  'plugin global install': { operands: 1, flags: {} },
  'plugin global enable': { operands: 1, flags: {} },
  'plugin global disable': { operands: 1, flags: {} },
  'plugin global config set': { operands: 3, flags: {} },
  'plugin global config unset': { operands: 2, flags: {} },
  'plugin install': { operands: 1, flags: { '--requirement': 'value', '--path': 'value' } },
  'plugin enable': { operands: 1, flags: { '--path': 'value' } },
  'plugin disable': { operands: 1, flags: { '--path': 'value' } },
  'plugin config set': { operands: 3, flags: { '--path': 'value' } },
  'plugin config unset': { operands: 2, flags: { '--path': 'value' } },
  'plugin run': { operands: 2, flags: { '--path': 'value' } },
  // ADR-0023. Project-scope commands resolve their project from `--path`, always one
  // `main/ipc.ts` resolved from a `project_id` (or the app's own neutral directory). `disconnect`
  // is account-level and takes no `--path`. The token is never an argument: it goes over stdin.
  'integration list': { operands: 0, flags: { '--path': 'value' } },
  'integration show': { operands: 1, flags: { '--path': 'value' } },
  'integration connect': { operands: 1, flags: { '--field': 'repeatable', '--path': 'value' } },
  'integration test': { operands: 1, flags: { '--path': 'value' } },
  'integration disconnect': { operands: 1, flags: { '--keep-token': 'bare' } },
  'integration config set': { operands: 3, flags: { '--path': 'value' } },
  'integration config unset': { operands: 2, flags: { '--path': 'value' } },
  'integration prepare': { operands: 3, flags: { '--path': 'value' } },
  'integration resources': { operands: 2, flags: { '--path': 'value' } },
  // ADR-0024. `patch` takes its ops as JSON on stdin, never argv, and `--expect-hash` is
  // mandatory (checked in `credentialsLocalPatch`) so a stale form cannot overwrite a hand edit.
  'cred local show': { operands: 0, flags: { '--path': 'value' } },
  'cred local init': { operands: 0, flags: { '--path': 'value' } },
  'cred local patch': { operands: 0, flags: { '--path': 'value', '--expect-hash': 'value' } },
  'cred local secure': { operands: 0, flags: { '--path': 'value', '--apply': 'bare', '--pointer': 'repeatable' } },
  'cred local copy-value': { operands: 0, flags: { '--path': 'value', '--pointer': 'value', '--expect-hash': 'value' } },
  // One id per ack: the app acknowledges each notification as it shows it. Never `--all`
  // — an ack the user did not see happen is a notification they never got.
  'notifications list': { operands: 0, flags: { '--unseen': 'bare' } },
  'notifications ack': { operands: 1, flags: {} },
  // Streamed, not invoked: `stream.ts`, entered through `watchNotifications` below, which
  // consults this table exactly as `run()` does.
  'notifications watch': { operands: 0, flags: {} },
  // Global (user-level) skills. These take no `--path`: they act on the providers' own
  // directories, never on a project. `--source` is always a path the main process's own
  // picker returned (`main/ipc.ts` -> `installSkill`), and `--root` on `remove`/`show` is a
  // root id copied from a `skills list` record. `install` passes no `--root`: which roots a
  // skill lands in is the CLI's decision from the providers, not this app's.
  'skills list': { operands: 0, flags: { '--provider': 'value' } },
  'skills show': { operands: 1, flags: { '--root': 'value' } },
  'skills install': {
    operands: 0,
    flags: { '--source': 'value', '--provider': 'repeatable', '--replace': 'bare', '--link': 'bare' },
  },
  'skills remove': { operands: 1, flags: { '--root': 'value' } },
  // The task board (ADR-0018). Both are reads of machine-local records. `--stale-after` is
  // the app's own setting in seconds; the app filters periods itself, so `--since` is only
  // allowed on the one-shot `list`.
  'tasks list': { operands: 0, flags: { '--stale-after': 'value', '--since': 'value' } },
  'tasks watch': { operands: 0, flags: { '--stale-after': 'value' } },
  // The canvas (ADR-0015, ADR-0041): a read of one project's records and traces. `--project` is a
  // project id the app's own registry returned, never a path.
  'tasks graph': { operands: 0, flags: { '--project': 'value', '--since': 'value' } },
  'insights report': { operands: 0, flags: { '--project': 'value', '--trend-from': 'value', '--trend-to': 'value' } },
  // ADR-0029: the account. No flag carries a secret; a code or password goes over stdin.
  // ADR-0060. `tools install` and `tools list` take no operand: every missing tool, never a named one.
  'tools list': { operands: 0, flags: {} },
  'tools install': { operands: 0, flags: {} },
  'store gc': { operands: 0, flags: { '--apply': 'bare' } },
  'store access': { operands: 0, flags: { '--repair': 'bare' } },
  // ADR-0078. No `--ref`, `--force` or `--sha256`: the app installs the newest release only.
  update: { operands: 0, flags: { '--check': 'bare' } },
  ...ACCOUNT_SHAPES,
  ...ONBOARDING_SHAPES,
  ...WORKFLOW_SHAPES,
  ...DOCKER_SHAPES,
  ...GIT_SHAPES,
});

/** The longest command in the table, in words, so a longer one added later is never cut short. */
const MAX_COMMAND_WORDS = Math.max(...Object.keys(COMMAND_SHAPES).map((name) => name.split(' ').length));

/**
 * Why this argv may not be spawned, or `null` when it may.
 *
 * Exported for direct testing, but the assertion that matters is the call site: `run()` is
 * the only way an operation reaches `invokeDevteam`, and it consults this first.
 */
export function argvProblem(args: readonly string[]): string | null {
  if (args.length === 0) return 'an empty argument vector is not a command';

  let words = 0;
  let shape: CommandShape | undefined;
  for (let take = Math.min(args.length, MAX_COMMAND_WORDS); take >= 1; take -= 1) {
    const candidate = COMMAND_SHAPES[args.slice(0, take).join(' ')];
    if (candidate !== undefined) {
      words = take;
      shape = candidate;
      break;
    }
  }
  if (shape === undefined) {
    return `\`devteam ${args.join(' ')}\` is not a command this app is allowed to run`;
  }

  const name = args.slice(0, words).join(' ');
  let operands = 0;
  for (let index = words; index < args.length; index += 1) {
    const part = args[index] as string;
    if (part.startsWith('-')) {
      const equals = part.indexOf('=');
      if (equals > 0) {
        const flag = part.slice(0, equals);
        if (shape.flags[flag] !== 'inline') return `\`devteam ${name}\` may not be passed \`${flag}=<value>\``;
        if (equals === part.length - 1) return `\`${flag}\` was passed with no value`;
        continue;
      }
      const takesValue = shape.flags[part];
      if (takesValue === undefined) {
        return `\`devteam ${name}\` may not be passed \`${part}\``;
      }
      if (takesValue === 'inline') return `\`${part}\` must be written \`${part}=<value>\``;
      if (takesValue === 'value' || takesValue === 'repeatable') {
        index += 1;
        const value = args[index];
        if (value === undefined) return `\`${part}\` was passed with no value`;
        if (value.startsWith('-')) return `\`${part}\` was passed \`${value}\`, which would read as another flag`;
      }
      continue;
    }
    operands += 1;
    if (operands > shape.operands) {
      return `\`devteam ${name}\` takes ${shape.operands} operand${shape.operands === 1 ? '' : 's'}, not ${operands}`;
    }
  }
  if (name === 'integration prepare' && !args.slice(words).includes('--path')) {
    return '`devteam integration prepare` requires the registered project `--path`';
  }
  return null;
}

/**
 * The `kind` an error document gets, per exit code. Exhaustive over the four non-zero
 * outcomes, so adding one is a compile error rather than a silent fall-through.
 */
/** The keys of a `devteam docker` refusal the renderer words; anything else a command put in `details` stays in the CLI process. */
const DOCKER_REFUSAL_KEYS = ['cause', 'volumes', 'checkouts', 'references', 'hint'] as const;

function dockerRefusalDetails(details: Readonly<Record<string, unknown>>): Readonly<Record<string, unknown>> {
  return Object.fromEntries(DOCKER_REFUSAL_KEYS.filter((key) => key in details).map((key) => [key, details[key]]));
}

/** The GitHub preparation card can name a few safe collision paths, never arbitrary error details. */
function integrationPrepareRefusalDetails(details: Readonly<Record<string, unknown>>): Readonly<Record<string, unknown>> {
  const rawPaths = details['paths'];
  if (!Array.isArray(rawPaths)) return {};
  const paths = rawPaths
    .filter((path): path is string => typeof path === 'string' && path.length > 0 && path.length <= 240 && Array.from(path).every((character) => character.charCodeAt(0) >= 0x20))
    .slice(0, 5);
  return paths.length > 0 ? { paths } : {};
}

const PROBLEM_KIND_BY_OUTCOME: Readonly<Record<'findings' | 'usage' | 'environment' | 'conflict', ProblemKind>> =
  Object.freeze({
    findings: 'findings',
    usage: 'usage',
    environment: 'environment',
    conflict: 'conflict',
  });

/**
 * Translate a `CliResult` into a screen-facing result, applying `validate` to a payload.
 *
 * The two codes that carry data — 0 and 1 — go down the same path and differ only in the
 * `outcome` field the UI reads. Codes 2, 3 and 4 become problems the UI states, with the
 * CLI's own `error` and `hint` text rather than a message invented here: the CLI's hints
 * are actionable and a paraphrase would be neither.
 */
export function toOperationResult<T>(result: CliResult, validate: (body: Record<string, unknown>) => T | string): OperationResult<T> {
  if (!ranAndAnswered(result)) {
    const kind: ProblemKind = result.outcome;
    return {
      ok: false,
      kind,
      message: explain(result),
      ...(result.outcome === 'unavailable'
        ? { hint: 'The app needs a `devteam` CLI on this host; it deliberately bundles none.' }
        : {}),
      exitCode: result.outcome === 'contract-breach' ? result.exitCode : null,
      command: result.command.display,
      durationMs: result.durationMs,
    };
  }

  if (result.document.kind === 'error') {
    if (result.outcome === 'success') {
      // Exit 0 carrying an error document contradicts the contract in both directions;
      // there is no honest `kind` for it, so it is reported rather than labelled.
      return {
        ok: false,
        kind: 'contract-breach',
        message: `${result.command.display} exited 0 but emitted an error document: ${result.document.error}`,
        exitCode: result.exitCode,
        command: result.command.display,
        durationMs: result.durationMs,
      };
    }
    return {
      ok: false,
      // One entry per outcome that can carry an error document, so a code cannot fall
      // through to a label that is wrong. `findings` fell through to `'environment'`,
      // which titled an exit-1 error document "The environment is not ready".
      kind: PROBLEM_KIND_BY_OUTCOME[result.outcome],
      message: result.document.error,
      ...(result.document.hint !== undefined ? { hint: result.document.hint } : {}),
      ...(typeof result.document.details?.['reason'] === 'string'
        ? { reason: result.document.details['reason'] }
        : {}),
      ...(result.document.details !== undefined && result.command.args[0] === 'docker' ? { details: dockerRefusalDetails(result.document.details) } : {}),
      ...(result.document.details !== undefined && result.command.args.slice(0, 2).join(' ') === 'integration prepare' ? { details: integrationPrepareRefusalDetails(result.document.details) } : {}),
      exitCode: result.exitCode,
      command: result.command.display,
      durationMs: result.durationMs,
    };
  }

  if (result.outcome !== 'success' && result.outcome !== 'findings') {
    // Exit 2/3/4 with a *payload* rather than an error document. Nothing in the CLI
    // does this today; if something starts to, the shape is not what those codes mean
    // and the app says so instead of rendering it as data.
    return {
      ok: false,
      kind: 'contract-breach',
      message: `${result.command.display} exited ${result.exitCode} but emitted a success payload rather than an error document`,
      exitCode: result.exitCode,
      command: result.command.display,
      durationMs: result.durationMs,
    };
  }

  const validated = validate(result.document.body);
  if (typeof validated === 'string') {
    return {
      ok: false,
      kind: 'contract-breach',
      message: `${result.command.display} returned a document this app cannot read: ${validated}`,
      exitCode: result.exitCode,
      command: result.command.display,
      durationMs: result.durationMs,
    };
  }

  // A succeeding command's stderr is carried, not discarded: see `OperationResult.notice`
  // in `shared/api.ts` for the case that forced it (`bind` outside a git repository warns
  // that nothing was added to an ignore file, and the payload cannot say so). Spread
  // conditionally so the key is absent rather than `''` when there was nothing to say.
  const notice = (result.stderr ?? '').trim();
  return {
    ok: true,
    outcome: result.outcome,
    data: validated,
    command: result.command.display,
    durationMs: result.durationMs,
    ...(notice === '' ? {} : { notice }),
  };
}

/**
 * The one door to `invokeDevteam`, and the one place the allow-list is enforced.
 *
 * Exported so a test can hand it an argv no operation builds and assert that nothing is
 * spawned. Every operation below goes through it; a new one that does not would be
 * bypassing the boundary, which is the defect this function exists to make impossible.
 */
export async function run<T>(
  context: CliContext,
  args: readonly string[],
  validate: (body: Record<string, unknown>) => T | string,
  secretStdin?: string,
  redactAlso?: readonly string[],
  redactOnFailure?: readonly string[],
): Promise<OperationResult<T>> {
  const problem = argvProblem(args);
  if (problem !== null) {
    return {
      ok: false,
      kind: 'refused',
      message: `this app refused to run it: ${problem}`,
      hint: 'Add the command to `COMMAND_SHAPES` deliberately, or fix the caller.',
      exitCode: null,
      command: `devteam ${args.join(' ')}`,
      durationMs: 0,
    };
  }
  // The caller's own `timeoutMs` wins; otherwise a write gets the long deadline and a read
  // keeps `invokeDevteam`'s default.
  const timeoutMs =
    context.timeoutMs ??
    (isToolsInstallArgv(args)
      ? TOOLS_INSTALL_TIMEOUT_MS
      : isStoreAccessArgv(args)
        ? STORE_ACCESS_TIMEOUT_MS
        : isGatedArgv(args)
          ? GATED_TIMEOUT_MS
          : undefined);
  // Protect the actual execution, not the earlier async context lookup. A context can
  // have been resolved before the updater reserved exclusivity. Finite read calls also
  // drain because replacing the CLI may replace modules they have not imported yet.
  const release = context.enterMutation?.(args[0] === 'workflow' && args[1] === 'answer');
  if (context.enterMutation !== undefined && release === null) {
    return { ok: false, kind: 'refused', message: 'An integrated update is applying.', exitCode: null, command: `devteam ${args.join(' ')}`, durationMs: 0 };
  }
  try {
    return toOperationResult(
      await invokeDevteam({
        ...context,
        args,
        ...(timeoutMs !== undefined ? { timeoutMs } : {}),
        // For this one call only; a `CliContext` is reused and may be logged.
        ...(secretStdin !== undefined ? { secretStdin } : {}),
        ...(redactAlso !== undefined && redactAlso.length > 0 ? { redactAlso } : {}),
        ...(redactOnFailure !== undefined && redactOnFailure.length > 0 ? { redactOnFailure } : {}),
      }),
      validate,
    );
  } finally { release?.(); }
}

/**
 * The shape of a version a project may be pinned to: the same one the CLI's `update.REF_RE`
 * accepts. The CLI joins a pin onto its versions directory, so an unchecked string such as
 * `../x` or `/abs` would point a project's hooks at arbitrary content. A version is
 * `vX.Y.Z` with an optional pre-release or build suffix and nothing else — no separators,
 * no leading dash, no whitespace.
 */
const PIN_RE = /^v?\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.-]+)?$/;

/** Why `version` is not a pinnable version, or `null` when it is. */
export function pinProblem(version: string): string | null {
  return PIN_RE.test(version) ? null : `\`${version}\` is not a version (expected vX.Y.Z)`;
}

/** `--path <the app's own working directory>`, for the commands that accept it. */
function projectPathFlag(context: CliContext): readonly string[] {
  return ['--path', context.cwd];
}

// ── list ──────────────────────────────────────────────────────────────────────

/** Each key keeps only a value of the type the table can honestly render; anything else is `null`. */
function parseListPreferences(raw: Record<string, unknown>): NonNullable<ProjectRecord['preferences']> {
  const flag = (value: unknown): boolean | null => (typeof value === 'boolean' ? value : null);
  const muted = raw['suppress_notifications'];
  return {
    auto_update: flag(raw['auto_update']),
    worktree_active: flag(raw['worktree_active']),
    suppress_notifications: Array.isArray(muted)
      ? muted.filter((item): item is string => typeof item === 'string')
      : flag(muted),
  };
}

export function listProjects(context: CliContext): Promise<OperationResult<ProjectList>> {
  return run(context, ['list'], (body) => {
    if (!Array.isArray(body['projects'])) return 'no `projects` array';
    const projects: ProjectRecord[] = [];
    for (const raw of body['projects']) {
      if (!isRecord(raw)) return 'a project entry is not an object';
      if (typeof raw['project_id'] !== 'string' || typeof raw['path'] !== 'string') {
        return 'a project entry has no string `project_id` and `path`';
      }
      projects.push({
        project_id: raw['project_id'],
        path: raw['path'],
        providers: asStringArray(raw['providers']),
        mode: asNullableString(raw['mode']),
        pin: asNullableString(raw['pin']),
        resolves_to: asNullableString(raw['resolves_to']),
        // `=== true` turned an absent or non-boolean key into an affirmative `false`, and
        // the UI rendered that as a red `missing` badge beside a path that exists. Silence
        // is reported as silence; see `ProjectRecord.path_exists`.
        path_exists: typeof raw['path_exists'] === 'boolean' ? raw['path_exists'] : null,
        layout: typeof raw['layout'] === 'number' ? raw['layout'] : null,
        upgrade_available: typeof raw['upgrade_available'] === 'boolean' ? raw['upgrade_available'] : null,
        ...(isRecord(raw['preferences']) ? { preferences: parseListPreferences(raw['preferences']) } : {}),
      });
    }
    return { current: asNullableString(body['current']), projects };
  });
}

// ── catalog ───────────────────────────────────────────────────────────────────

export function catalogSummary(context: CliContext): Promise<OperationResult<CatalogSummary>> {
  return run(context, ['catalog', ...projectPathFlag(context)], (body) => {
    const counts = asCounts(body['counts']);
    if (typeof counts === 'string') return `\`counts\`: ${counts}`;
    const malformed = asCounts(body['malformed']);
    if (typeof malformed === 'string') return `\`malformed\`: ${malformed}`;
    return {
      version: asNullableString(body['version']),
      project_id: asNullableString(body['project_id']),
      counts,
      malformed,
    };
  });
}

export function catalogListing(context: CliContext, kind: CatalogKind): Promise<OperationResult<CatalogListing>> {
  if (!CATALOG_KINDS.includes(kind)) {
    // Not reachable from a well-behaved renderer; kept because "the renderer cannot ask
    // for an arbitrary command" has to hold even when the renderer is misbehaving.
    return Promise.resolve<OperationResult<CatalogListing>>({
      ok: false,
      kind: 'refused',
      message: `unknown catalog kind: ${String(kind)}`,
      exitCode: null,
      command: 'devteam catalog',
      durationMs: 0,
    });
  }
  return run(context, ['catalog', kind, ...projectPathFlag(context)], (body) => {
    const rows = body[kind];
    if (!Array.isArray(rows)) return `no \`${kind}\` array`;
    const entries: CatalogEntry[] = [];
    for (const raw of rows) {
      if (!isRecord(raw)) return `a ${kind} entry is not an object`;
      if (typeof raw['name'] !== 'string') return `a ${kind} entry has no string \`name\``;
      entries.push(asEntry(raw, raw['name']));
    }
    return {
      kind,
      version: asNullableString(body['version']),
      project_id: asNullableString(body['project_id']),
      count: typeof body['count'] === 'number' ? body['count'] : entries.length,
      entries,
    };
  });
}

/**
 * One catalog entry by name.
 *
 * A name beginning with `-` is refused rather than passed on. No shell is involved, so
 * there is no injection here — but `argparse` would read `--json` or `--path` as a flag,
 * and a renderer that could choose a flag could choose one this app never meant to send.
 * Refusing the shape is cheaper than reasoning about which flags are harmless.
 */
export function catalogEntry(context: CliContext, name: string): Promise<OperationResult<CatalogDetail>> {
  const problem = validateEntryName(name);
  if (problem !== null) {
    return Promise.resolve<OperationResult<CatalogDetail>>({
      ok: false,
      kind: 'refused',
      message: problem,
      exitCode: null,
      command: 'devteam catalog show',
      durationMs: 0,
    });
  }
  // The trimmed name, not the raw one: `validateEntryName` judged `name.trim()`, so a
  // name with trailing whitespace was validated in one form and spawned in another.
  return run(context, ['catalog', 'show', name.trim(), ...projectPathFlag(context)], (body) => {
    if (typeof body['name'] !== 'string') return 'no string `name`';
    if (typeof body['kind'] !== 'string') return 'no string `kind`';
    return {
      ...asEntry(body, body['name']),
      kind: body['kind'],
      body: typeof body['body'] === 'string' ? body['body'] : '',
      project_id: asNullableString(body['project_id']),
    };
  });
}

export function validateEntryName(name: unknown): string | null {
  if (typeof name !== 'string') return 'a catalog entry name must be a string';
  const trimmed = name.trim();
  if (trimmed === '') return 'a catalog entry name cannot be empty';
  if (trimmed.startsWith('-')) return 'a catalog entry name cannot begin with "-"; it would be read as a flag';
  if (trimmed.length > 200) return 'a catalog entry name cannot be longer than 200 characters';
  return null;
}

// ── doctor ────────────────────────────────────────────────────────────────────

/**
 * `devteam doctor --machine` (ADR-0030): git, Python and the providers, each finding with the
 * `fix` that repairs it and whether that fix is `auto_fixable`. A finding with neither key is
 * read as "no fix known, not safe to run", so an older CLI degrades to the plain report.
 */
export function doctorMachine(context: CliContext): Promise<OperationResult<DoctorReport>> {
  return run(context, ['doctor', '--machine'], (body) => parseDoctor(body, true));
}

/**
 * `devteam doctor <path>` for one bound project — the app's Health check button (ADR-0078).
 * `path` is one `main/ipc.ts` resolved from a `project_id`. Besides the diagnosis, the CLI
 * stamps `last_health_check`, which is what stops the `health_check.never` notification.
 */
export function projectDoctor(context: CliContext, path: string): Promise<OperationResult<DoctorReport>> {
  return run(context, ['doctor', path], (body) => parseDoctor(body, false));
}

function parseDoctor(body: Record<string, unknown>, machine: boolean): DoctorReport | string {
  if (typeof body['status'] !== 'string') return 'no string `status`';
  if (!Array.isArray(body['findings'])) return 'no `findings` array';
  if (!machine && !Array.isArray(body['actions'])) return 'no `actions` array';
  const findings: DoctorFinding[] = [];
  for (const raw of body['findings']) {
    if (!isRecord(raw)) return 'a finding is not an object';
    findings.push({
      level: typeof raw['level'] === 'string' ? raw['level'] : 'unknown',
      category: typeof raw['category'] === 'string' ? raw['category'] : 'unknown',
      message: typeof raw['message'] === 'string' ? raw['message'] : '',
      ...(typeof raw['hint'] === 'string' ? { hint: raw['hint'] } : {}),
      ...(machine
        ? {
            fix: typeof raw['fix'] === 'string' && raw['fix'].trim() !== '' ? raw['fix'] : null,
            // Only a literal `true` counts: anything else is shown, never run.
            auto_fixable: raw['auto_fixable'] === true,
          }
        : {}),
    });
  }
  const actions = Array.isArray(body['actions']) ? body['actions'] : [];
  return {
    status: body['status'],
    findings,
    // `actions` is a list of things doctor *did*. Rendered as text; shape is not pinned
    // per-item by the contract test, so anything non-string is stringified rather than
    // dropped — a repair the app silently hid would be worse than an ugly line.
    actions: actions.map((entry) => (typeof entry === 'string' ? entry : JSON.stringify(entry))),
  };
}

// ── write actions ────────────────────────────────────────────────────────────
//
// Every function below takes an already-resolved target — a `path` `main/ipc.ts`
// offered or resolved from a `project_id` against `list`, never a bare renderer
// string. That resolution, and the closed-union validation of `BindRequest`, are the
// main process's job; this file only builds the argv and reads the answer back.

/** What `bindProject` accepts beyond the target path, mirroring `BindRequest` minus `path`. */
export interface BindOptions {
  readonly providers?: readonly BindProvider[];
  readonly mode?: BindMode;
  readonly pin?: string | null;
}

export function bindProject(
  context: CliContext,
  path: string,
  options: BindOptions = {},
): Promise<OperationResult<BindReport>> {
  const args: string[] = ['bind', path, '--no-tools'];
  for (const provider of options.providers ?? []) {
    args.push('--provider', provider);
  }
  if (options.mode !== undefined) args.push('--mode', options.mode);
  // `null` and `undefined` both mean "no pin at bind time" — `bind` has no `--release`
  // of its own the way `pin` does, so there is nothing an explicit `null` could mean
  // beyond omitting the flag.
  if (typeof options.pin === 'string') args.push('--pin', options.pin);
  return run(context, args, asBindReport);
}

const TOOL_STATUSES: readonly ToolStatus[] = Object.freeze(['present', 'installed', 'skipped', 'failed', 'missing']);

/** `tools install --json` and `tools list --json`, which share one document (ADR-0060). */
export function asToolsReport(body: Record<string, unknown>): ToolsReport | string {
  if (!Array.isArray(body['tools'])) return 'no `tools` array';
  const tools: ToolRecord[] = [];
  for (const raw of body['tools']) {
    if (!isRecord(raw)) return 'a tool entry is not an object';
    if (typeof raw['name'] !== 'string') return 'a tool entry has no string `name`';
    const status = raw['status'];
    if (typeof status !== 'string' || !TOOL_STATUSES.includes(status as ToolStatus)) {
      return `tool \`${raw['name']}\` has an unknown \`status\``;
    }
    tools.push({
      name: raw['name'],
      version: asNullableString(raw['version']),
      purpose: asNullableString(raw['purpose']) ?? '',
      status: status as ToolStatus,
      method: asNullableString(raw['method']),
      path: asNullableString(raw['path']),
      reason: asNullableString(raw['reason']),
    });
  }
  return {
    bin_dir: asNullableString(body['bin_dir']),
    platform: asNullableString(body['platform']),
    skipped_all: asNullableString(body['skipped_all']),
    on_path: typeof body['on_path'] === 'boolean' ? body['on_path'] : null,
    tools,
  };
}

/**
 * Installs every missing helper tool (ADR-0060). Runs apart from `bindProject` with its own long
 * deadline; the CLI reports a failed tool in the payload and exits 0, so a tool that could not be
 * installed is data here, not a failed operation.
 */
export function installTools(context: CliContext): Promise<OperationResult<ToolsReport>> {
  return run(context, ['tools', 'install'], asToolsReport);
}

/** What `store gc --apply --json` removed and kept (ADR-0076). */
export interface StoreGcReport {
  readonly removed: readonly string[];
  readonly kept: readonly string[];
}

export function asStoreGcReport(body: Record<string, unknown>): StoreGcReport | string {
  if (!Array.isArray(body['removed'])) return 'no `removed` array';
  if (!Array.isArray(body['kept'])) return 'no `kept` array';
  return { removed: asStringArray(body['removed']), kept: asStringArray(body['kept']) };
}

/** Removes the core versions no project uses (ADR-0076). The CLI decides which ones. */
export function collectOldVersions(context: CliContext): Promise<OperationResult<StoreGcReport>> {
  return run(context, ['store', 'gc', '--apply'], asStoreGcReport);
}

const STORE_ACCESS_STATES: readonly StoreAccessState[] = ['granted', 'already-readable', 'repaired', 'not-applicable', 'missing', 'unreadable', 'unverified', 'failed', 'not-set-up'];

/** The CLI's sentence as plain bounded text: line breaks stay, any other control or format character goes. */
function accessText(value: unknown): string | null {
  if (typeof value !== 'string') return null;
  const plain = value.replace(/[^\P{Cc}\n]|\p{Cf}/gu, ' ').trim().slice(0, 2_000);
  return plain === '' ? null : plain;
}

/** How many problems of one list the app keeps, above what the CLI sends. */
const STORE_ACCESS_PROBLEM_LIMIT = 40;

/** The `problems` and `problem_count` of the core or of `tool_folders`. Absent or odd entries are left out, never a refusal. */
function accessProblems(source: unknown): { readonly problems: readonly StoreAccessProblem[]; readonly count: number } {
  if (!isRecord(source)) return { problems: [], count: 0 };
  const listed = Array.isArray(source['problems']) ? (source['problems'] as unknown[]).slice(0, STORE_ACCESS_PROBLEM_LIMIT) : [];
  const problems: StoreAccessProblem[] = [];
  for (const entry of listed) {
    if (!isRecord(entry) || typeof entry['path'] !== 'string' || typeof entry['reason'] !== 'string') continue;
    const path = entry['path'].replace(/[\p{Cc}\p{Cf}]/gu, ' ').trim().slice(0, 500);
    if (path !== '') problems.push({ path, reason: entry['reason'].slice(0, 64) });
  }
  const count = source['problem_count'];
  return { problems, count: typeof count === 'number' && Number.isInteger(count) && count > problems.length ? count : problems.length };
}

export function asStoreAccessReport(body: Record<string, unknown>): StoreAccessReport | string {
  const state = STORE_ACCESS_STATES.find((known) => known === body['state']);
  if (state === undefined) return 'no known `state`';
  if (typeof body['changed'] !== 'boolean') return 'no boolean `changed`';
  for (const key of ['detail', 'fix'] as const) {
    if (body[key] !== null && typeof body[key] !== 'string') return `\`${key}\` is neither a string nor null`;
  }
  const core = accessProblems(body);
  const tools = accessProblems(body['tool_folders']);
  return {
    state,
    changed: body['changed'],
    detail: accessText(body['detail']),
    fix: accessText(body['fix']),
    problems: [...core.problems, ...tools.problems],
    problemCount: core.count + tools.count,
  };
}

/** Restores Codex's read access to devteam's folders. The argv is fixed: nothing about it comes from a caller. */
export function repairStoreAccess(context: CliContext): Promise<OperationResult<StoreAccessReport>> {
  return run(context, ['store', 'access', '--repair'], asStoreAccessReport);
}

/**
 * A version's ordering key: the numeric core, then whether it is a release (a release sorts
 * after its own pre-releases: `2.51.0` > `2.51.0-dev.2`). `null` for anything else.
 *
 * Pre-releases of one core compare by their trailing number only (`-rc.1` < `-dev.2`). Only
 * `current` can be a pre-release — `/releases/latest` never answers with one — so that limit
 * never decides whether the banner shows.
 */
function versionKey(version: string): readonly number[] | null {
  const match = /^v?(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z.-]+))?(?:\+[0-9A-Za-z.-]+)?$/.exec(version.trim());
  if (match === null) return null;
  const core = [Number(match[1]), Number(match[2]), Number(match[3])];
  if (match[4] === undefined) return [...core, 1, 0];
  const lastNumber = /(\d+)$/.exec(match[4]);
  return [...core, 0, lastNumber === null ? 0 : Number(lastNumber[1])];
}

/** Whether `latest` is a newer version than `current`. Unreadable versions are never newer. */
export function isNewerVersion(latest: string, current: string | null): boolean {
  const next = versionKey(latest);
  if (next === null) return false;
  if (current === null) return true;
  const now = versionKey(current);
  if (now === null) return false;
  for (let index = 0; index < next.length; index += 1) {
    const a = next[index] as number;
    const b = now[index] as number;
    if (a !== b) return a > b;
  }
  return false;
}

export function asUpdateCheck(body: Record<string, unknown>): UpdateCheck | string {
  if (typeof body['latest_version'] !== 'string') return 'no string `latest_version`';
  const current = typeof body['current'] === 'string' && body['current'] !== '' ? body['current'] : null;
  return { latest_version: body['latest_version'], current, available: isNewerVersion(body['latest_version'], current) };
}

export function asUpdateReport(body: Record<string, unknown>): UpdateReport | string {
  if (typeof body['version'] !== 'string') return 'no string `version`';
  const problems = Array.isArray(body['problems']) ? body['problems'] : [];
  const integrity = isRecord(body['integrity']) ? body['integrity'] : null;
  return {
    version: body['version'],
    // `null` when the CLI did not say; only a literal `true` counts as verified.
    integrityVerified: integrity === null ? null : integrity['verified'] === true,
    synced: typeof body['synced'] === 'number' ? body['synced'] : 0,
    problems: problems.filter(isRecord).map((problem) => ({
      project_id: typeof problem['project_id'] === 'string' ? problem['project_id'] : '',
      error: typeof problem['error'] === 'string' ? problem['error'] : '',
    })),
  };
}

/** `update --check` (ADR-0078): the newest release against the active core. Reaches GitHub. */
export function checkForUpdate(context: CliContext): Promise<OperationResult<UpdateCheck>> {
  return run(context, ['update', '--check'], asUpdateCheck);
}

/** `update` (ADR-0078): installs and activates the newest release, then syncs every unpinned project. */
export function applyUpdate(context: CliContext): Promise<OperationResult<UpdateReport>> {
  return run(context, ['update'], asUpdateReport);
}

/** Which helper tools are present on this machine. Read-only. */
export function listTools(context: CliContext): Promise<OperationResult<ToolsReport>> {
  return run(context, ['tools', 'list'], asToolsReport);
}

/**
 * `projectId` goes straight to `--project-id`: `bind_module.unbind` resolves that flag
 * itself, so unlike `pin`/`upgrade` this needs no path resolved first. `main/ipc.ts`
 * still confirms the id against `list` before calling this, so nothing is spawned for
 * an id the registry does not know.
 */
export function unbindProject(context: CliContext, projectId: string): Promise<OperationResult<UnbindReport>> {
  return run(context, ['unbind', '--project-id', projectId], asUnbindReport);
}

/** Same reasoning as `unbindProject`: `sync --project-id` needs no path. */
export function syncProject(context: CliContext, projectId: string): Promise<OperationResult<BindReport>> {
  return run(context, ['sync', '--project-id', projectId], asBindReport);
}

export function syncAllProjects(context: CliContext): Promise<OperationResult<SyncAllReport>> {
  return run(context, ['sync', '--all'], asSyncAllReport);
}

/**
 * `path` is the project's resolved location, not its id — `cmd_pin` has no
 * `--project-id`. `version === null` is `pin --release`; it must never become `pin ''`,
 * which `cmd_pin` would read as "no version and no --release" and refuse.
 */
export function setPin(context: CliContext, path: string, version: string | null): Promise<OperationResult<PinReport>> {
  if (version !== null) {
    const problem = pinProblem(version);
    if (problem !== null) {
      return Promise.resolve({
        ok: false,
        kind: 'refused',
        message: `this app refused to run it: ${problem}`,
        exitCode: null,
        command: 'devteam pin',
        durationMs: 0,
      });
    }
  }
  const args = version === null ? ['pin', '--path', path, '--release'] : ['pin', version, '--path', path];
  return run(context, args, asPinReport);
}

/** `path` is resolved the same way as `setPin`'s — `upgrade` takes only a path. */
export function planUpgrade(context: CliContext, path: string): Promise<OperationResult<UpgradePlan>> {
  return run(context, ['upgrade', path], asUpgradePlan);
}

export function applyUpgrade(context: CliContext, path: string): Promise<OperationResult<UpgradeReport>> {
  return run(context, ['upgrade', path, '--apply'], asUpgradeReport);
}

/**
 * `devteam migrate`, for a directory the picker offered (as `bindProject`). The plan and
 * the apply take the same options, so what the user reviewed is what runs. The apply
 * always passes `--untrack`: the app's migration ends with the old paths out of git's
 * index, ready for the user's own commit — see `MigrationReport`.
 */
function migrateArgs(path: string, options: MigrateOptions): string[] {
  const args: string[] = ['migrate', path];
  for (const provider of options.providers ?? []) args.push('--provider', provider);
  if (options.mode !== undefined) args.push('--mode', options.mode);
  return args;
}

export type MigrateOptions = Pick<BindOptions, 'providers' | 'mode'>;

export function planMigration(
  context: CliContext,
  path: string,
  options: MigrateOptions = {},
): Promise<OperationResult<MigrationPlan>> {
  return run(context, migrateArgs(path, options), asMigrationPlan);
}

export function applyMigration(
  context: CliContext,
  path: string,
  options: MigrateOptions = {},
): Promise<OperationResult<MigrationReport>> {
  return run(context, [...migrateArgs(path, options), '--apply', '--untrack'], asMigrationReport);
}

// ── preferences ─────────────────────────────────────────────────────────────────
//
// `path` is resolved by `main/ipc.ts` from a `project_id`, as for `setPin`. Writes are
// always `--scope project`; see the `COMMAND_SHAPES` comment for why never `global`.

export function prefsList(context: CliContext, path: string): Promise<OperationResult<ProjectPreferences>> {
  return run(context, ['prefs', 'list', '--path', path], asProjectPreferences);
}

export function prefsSet(
  context: CliContext,
  path: string,
  key: string,
  value: PreferenceValue,
): Promise<OperationResult<PreferenceWrite>> {
  const problem = preferenceArgumentProblem(key, value);
  if (problem !== null) return Promise.resolve(refusedPreference('set', problem));
  return run(
    context,
    ['prefs', 'set', key, serializePreference(value), '--scope', 'project', '--path', path],
    asPreferenceWrite,
  );
}

export function prefsUnset(context: CliContext, path: string, key: string): Promise<OperationResult<PreferenceWrite>> {
  const problem = preferenceArgumentProblem(key, null);
  if (problem !== null) return Promise.resolve(refusedPreference('unset', problem));
  return run(context, ['prefs', 'unset', key, '--scope', 'project', '--path', path], asPreferenceWrite);
}

/**
 * The string `prefs set` parses back into `value`. `_coerce` in `prefs.py` reads `null`
 * (and the empty string) as `None` and `true`/`false` as booleans before it looks at the
 * default's type, so those spellings are the contract rather than a convenience.
 */
export function serializePreference(value: PreferenceValue): string {
  if (value === null) return 'null';
  if (typeof value === 'boolean') return value ? 'true' : 'false';
  return String(value);
}

/**
 * Why this key/value may not reach an argv, or `null`. A value is refused when `_coerce`
 * would read it as something else (`''` becomes `None`, `"true"` becomes a boolean) or
 * when `argparse` would read it as a flag.
 */
export function preferenceArgumentProblem(key: unknown, value: unknown): string | null {
  if (typeof key !== 'string' || !/^[a-z][a-z0-9_]{0,63}$/.test(key)) {
    return 'a preference key must be lowercase letters, digits and underscores';
  }
  if (value === null || typeof value === 'boolean') return null;
  if (typeof value === 'number') {
    return Number.isFinite(value) && value >= 0 ? null : 'a numeric preference must be a finite, non-negative number';
  }
  if (typeof value !== 'string') return 'a preference value must be a string, number, boolean or null';
  return textProblem(value);
}

function refusedPreference(verb: 'set' | 'unset', message: string): OperationResult<never> {
  return { ok: false, kind: 'refused', message, exitCode: null, command: `devteam prefs ${verb}`, durationMs: 0 };
}

/** `prefs list --json`. */
export function asProjectPreferences(body: Record<string, unknown>): ProjectPreferences | string {
  if (!isRecord(body['values'])) return 'no `values` object';
  if (!isRecord(body['origin'])) return 'no `origin` object';
  if (typeof body['version'] !== 'string') return 'no string `version`';
  const origin: Record<string, string> = {};
  for (const [key, layer] of Object.entries(body['origin'])) {
    if (typeof layer === 'string') origin[key] = layer;
  }
  return {
    project_id: asNullableString(body['project_id']),
    version: body['version'],
    values: { ...body['values'] },
    origin,
    unknown: asStringArray(body['unknown']),
  };
}

/** `prefs set --json` and `prefs unset --json`, which share `key`, `scope` and `file`. */
export function asPreferenceWrite(body: Record<string, unknown>): PreferenceWrite | string {
  if (typeof body['key'] !== 'string') return 'no string `key`';
  if (typeof body['scope'] !== 'string') return 'no string `scope`';
  return {
    key: body['key'],
    scope: body['scope'],
    ...(typeof body['removed'] === 'boolean' ? { removed: body['removed'] } : {}),
  };
}

// ── plugins (ADR-0019) ───────────────────────────────────────────────────────────────
//
// `path` is resolved by `main/ipc.ts` from a `project_id`, as for `prefsList`. `name`,
// `key` and `actionId` are checked there against the project's own `plugin list` answer;
// the shape checks here are the second line, so an operand that would read as a flag or
// that no manifest could declare never reaches an argv.

/**
 * `plugin list` runs the status script of every enabled plugin in turn, each allowed up to
 * 30 s by the CLI. A fixed 60 s gave up under three slow plugins; the plugin count is
 * not known before the list answers, so this is a flat ceiling: 15 s of overhead plus six
 * slow status scripts, past any realistic install.
 */
export const PLUGIN_LIST_TIMEOUT_MS = 180_000;
/** `plugin enable` may run a `config` action to seed the settings (`seeded: true`). */
export const PLUGIN_ENABLE_TIMEOUT_MS = 120_000;
/** The longest a manifest may declare (the CLI's own cap), and what an action with no declared timeout gets. */
export const PLUGIN_RUN_MAX_SECONDS = 3600;
/** Added to the action's own timeout so the CLI's deadline trips, and reports, before ours. */
export const PLUGIN_RUN_MARGIN_SECONDS = 30;

function refusedPlugin(command: string, message: string): OperationResult<never> {
  return { ok: false, kind: 'refused', message, exitCode: null, command: `devteam ${command}`, durationMs: 0 };
}

export function pluginNameProblem(name: unknown): string | null {
  return typeof name === 'string' && PLUGIN_NAME.test(name) ? null : 'a plugin name is lowercase letters, digits and dashes';
}

export function asPluginReconciliation(raw: unknown): PluginReconciliation | string {
  if (!isRecord(raw) || !Array.isArray(raw['applied']) || !Array.isArray(raw['unsupported']) || !Array.isArray(raw['failed'])) return 'missing plugin reconciliation result';
  const applied: PluginReconciliation['applied'][number][] = [];
  const unsupported: PluginReconciliation['unsupported'][number][] = [];
  const failed: PluginReconciliation['failed'][number][] = [];
  for (const item of raw['applied']) {
    if (!isRecord(item) || typeof item['project_id'] !== 'string' || typeof item['path'] !== 'string' || !Array.isArray(item['plugins'])) return 'invalid applied project';
    applied.push({ project_id: item['project_id'], path: item['path'], plugins: asStringArray(item['plugins']) });
  }
  for (const item of raw['unsupported']) {
    if (!isRecord(item) || typeof item['project_id'] !== 'string' || typeof item['path'] !== 'string' || typeof item['reason'] !== 'string') return 'invalid unsupported project';
    unsupported.push({ project_id: item['project_id'], path: item['path'], reason: item['reason'] });
  }
  for (const item of raw['failed']) {
    if (!isRecord(item) || typeof item['project_id'] !== 'string' || typeof item['error'] !== 'string') return 'invalid failed project';
    failed.push({ project_id: item['project_id'], path: asNullableString(item['path']) ?? item['project_id'], error: item['error'] });
  }
  return { applied, unsupported, failed };
}

export function asGlobalPluginList(body: Record<string, unknown>): GlobalPluginList | string {
  const list = asPluginList(body);
  if (typeof list === 'string') return list;
  if (body['scope'] !== 'global' || list.plugins.some((plugin) => plugin.scope !== 'global')) return 'invalid global plugin scope';
  return { ...list, scope: 'global', legacy_project_settings: typeof body['legacy_project_settings'] === 'number' ? body['legacy_project_settings'] : 0 };
}

export function globalPluginList(context: CliContext): Promise<OperationResult<GlobalPluginList>> {
  return run({ ...context, timeoutMs: PLUGIN_LIST_TIMEOUT_MS }, ['plugin', 'global', 'list'], asGlobalPluginList);
}

export function globalPluginToggle(context: CliContext, name: string, enabled: boolean): Promise<OperationResult<GlobalPluginToggleReport>> {
  const command = enabled ? 'enable' : 'disable';
  const problem = pluginNameProblem(name);
  if (problem !== null) return Promise.resolve(refusedPlugin(`plugin global ${command}`, problem));
  return run({ ...context, timeoutMs: PLUGIN_ENABLE_TIMEOUT_MS }, ['plugin', 'global', command, name], (body) => {
    const report = asPluginToggle(body);
    if (typeof report === 'string') return report;
    const reconciliation = asPluginReconciliation(body['reconciliation']);
    return typeof reconciliation === 'string' ? reconciliation : { ...report, reconciliation };
  });
}

export function globalPluginInstall(context: CliContext, name: string): Promise<OperationResult<PluginInstallReport>> {
  const problem = pluginNameProblem(name);
  if (problem !== null) return Promise.resolve(refusedPlugin('plugin global install', problem));
  return run({ ...context, timeoutMs: PLUGIN_ENABLE_TIMEOUT_MS }, ['plugin', 'global', 'install', name], asPluginInstall);
}

export function globalPluginConfig(context: CliContext, name: string, key: string, value: string | null): Promise<OperationResult<PluginConfigWrite>> {
  const command = value === null ? 'unset' : 'set';
  const problem = pluginNameProblem(name) ?? pluginKeyProblem(key) ?? (value === null ? null : pluginArgumentProblem(value));
  if (problem !== null) return Promise.resolve(refusedPlugin(`plugin global config ${command}`, problem));
  const args = ['plugin', 'global', 'config', command, name, key, ...(value === null ? [] : [value])];
  return run({ ...context, timeoutMs: PLUGIN_ENABLE_TIMEOUT_MS }, args, (body) => {
    const report = asPluginConfigWrite(body);
    if (typeof report === 'string') return report;
    const reconciliation = asPluginReconciliation(body['reconciliation']);
    return typeof reconciliation === 'string' ? reconciliation : { ...report, reconciliation };
  });
}

export function pluginListArgs(path: string): readonly string[] {
  return ['plugin', 'list', '--path', path];
}

export function pluginList(context: CliContext, path: string): Promise<OperationResult<PluginList>> {
  return run({ ...context, timeoutMs: PLUGIN_LIST_TIMEOUT_MS }, pluginListArgs(path), asPluginList);
}

export function pluginEnable(context: CliContext, path: string, name: string): Promise<OperationResult<PluginToggleReport>> {
  const problem = pluginNameProblem(name);
  if (problem !== null) return Promise.resolve(refusedPlugin('plugin enable', problem));
  return run({ ...context, timeoutMs: PLUGIN_ENABLE_TIMEOUT_MS }, ['plugin', 'enable', name, '--path', path], asPluginToggle);
}

export function pluginDisable(context: CliContext, path: string, name: string): Promise<OperationResult<PluginToggleReport>> {
  const problem = pluginNameProblem(name);
  if (problem !== null) return Promise.resolve(refusedPlugin('plugin disable', problem));
  return run(context, ['plugin', 'disable', name, '--path', path], asPluginToggle);
}

export function pluginInstall(context: CliContext, path: string, name: string, requirement?: string): Promise<OperationResult<PluginInstallReport>> {
  const problem = pluginNameProblem(name);
  if (problem !== null) return Promise.resolve(refusedPlugin('plugin install', problem));
  const args = ['plugin', 'install', name];
  if (requirement !== undefined) args.push('--requirement', requirement);
  args.push('--path', path);
  return run({ ...context, timeoutMs: PLUGIN_ENABLE_TIMEOUT_MS }, args, asPluginInstall);
}

/** `value` is already the CLI's spelling — see `serializePluginValue`. */
export function pluginConfigSet(
  context: CliContext,
  path: string,
  name: string,
  key: string,
  value: string,
): Promise<OperationResult<PluginConfigWrite>> {
  const problem = pluginNameProblem(name) ?? pluginKeyProblem(key) ?? pluginArgumentProblem(value);
  if (problem !== null) return Promise.resolve(refusedPlugin('plugin config set', problem));
  return run(context, ['plugin', 'config', 'set', name, key, value, '--path', path], asPluginConfigWrite);
}

export function pluginConfigUnset(
  context: CliContext,
  path: string,
  name: string,
  key: string,
): Promise<OperationResult<PluginConfigWrite>> {
  const problem = pluginNameProblem(name) ?? pluginKeyProblem(key);
  if (problem !== null) return Promise.resolve(refusedPlugin('plugin config unset', problem));
  return run(context, ['plugin', 'config', 'unset', name, key, '--path', path], asPluginConfigWrite);
}

/**
 * `timeoutSeconds` is the action's own `timeout_seconds` from the last `plugin list`, or
 * `null` when the CLI did not send one. Either way the deadline is capped, so a hostile
 * or malformed number cannot hold a process open for longer than the manifest maximum.
 */
export function pluginRun(
  context: CliContext,
  path: string,
  name: string,
  actionId: string,
  timeoutSeconds: number | null,
): Promise<OperationResult<PluginRunResult>> {
  const problem =
    pluginNameProblem(name) ?? (PLUGIN_ACTION_ID.test(actionId) ? null : 'an action id is lowercase letters, digits, dashes and underscores');
  if (problem !== null) return Promise.resolve(refusedPlugin('plugin run', problem));
  return run(
    { ...context, timeoutMs: pluginRunTimeoutMs(timeoutSeconds), cancelOnQuit: true },
    ['plugin', 'run', name, actionId, '--path', path],
    asPluginRunResult,
  );
}

export function pluginRunTimeoutMs(timeoutSeconds: number | null): number {
  const declared =
    timeoutSeconds !== null && Number.isFinite(timeoutSeconds) && timeoutSeconds > 0
      ? Math.min(timeoutSeconds, PLUGIN_RUN_MAX_SECONDS)
      : PLUGIN_RUN_MAX_SECONDS;
  return (declared + PLUGIN_RUN_MARGIN_SECONDS) * 1000;
}

function pluginKeyProblem(key: unknown): string | null {
  return typeof key === 'string' && PLUGIN_CONFIG_KEY.test(key) ? null : 'a config key is letters, digits and underscores';
}

/** `argparse` would read a value beginning with `-` as a flag, and `''` is not a value. */
function pluginArgumentProblem(value: unknown): string | null {
  if (typeof value !== 'string' || value === '') return 'a config value must be a non-empty string';
  if (value.startsWith('-')) return 'a config value cannot begin with "-"; it would be read as a flag';
  return null;
}

// ── plugin payload validation ───────────────────────────────────────────────────────

const PLUGIN_ACTION_OUTPUTS = ['config', 'json', 'log'];

function asPluginConfigField(raw: unknown): PluginConfigField | string {
  if (!isRecord(raw)) return 'a `config_fields` entry is not an object';
  if (typeof raw['key'] !== 'string') return 'a `config_fields` entry has no string `key`';
  if (typeof raw['type'] !== 'string') return `\`config_fields.${raw['key']}\` has no string \`type\``;
  const options: { value: string; label: string }[] = [];
  if (Array.isArray(raw['options'])) {
    for (const option of raw['options']) {
      if (isRecord(option) && typeof option['value'] === 'string') {
        options.push({ value: option['value'], label: typeof option['label'] === 'string' ? option['label'] : option['value'] });
      }
    }
  }
  return {
    key: raw['key'],
    type: raw['type'],
    label: typeof raw['label'] === 'string' ? raw['label'] : raw['key'],
    help: nonEmpty(asNullableString(raw['help'])),
    required: raw['required'] === true,
    default: raw['default'] ?? null,
    placeholder: asNullableString(raw['placeholder']),
    options,
    min: typeof raw['min'] === 'number' ? raw['min'] : null,
    max: typeof raw['max'] === 'number' ? raw['max'] : null,
    // Only on the two text-like types; an unknown value leaves the field free text.
    picker:
      (raw['type'] === 'string' || raw['type'] === 'string_list') && (raw['picker'] === 'directory' || raw['picker'] === 'file')
        ? raw['picker']
        : null,
  };
}

function asPluginAction(raw: unknown): PluginAction | string {
  if (!isRecord(raw)) return 'an `actions` entry is not an object';
  if (typeof raw['id'] !== 'string') return 'an `actions` entry has no string `id`';
  const output = typeof raw['output'] === 'string' ? raw['output'] : 'log';
  return {
    id: raw['id'],
    label: typeof raw['label'] === 'string' ? raw['label'] : raw['id'],
    help: asNullableString(raw['help']),
    // An output kind a newer CLI adds is kept, and shown as a log: that is the only way to
    // render an unfamiliar answer without inventing a meaning for it.
    output: PLUGIN_ACTION_OUTPUTS.includes(output) ? output : 'log',
    requires_enabled: raw['requires_enabled'] === true,
    writes: raw['writes'] === true,
    timeout_seconds: typeof raw['timeout_seconds'] === 'number' ? raw['timeout_seconds'] : null,
  };
}

/** A fact is display text; a number or boolean the script printed is still shown, an object is not guessed at. */
function asFactValue(value: unknown): string {
  if (typeof value === 'string') return value;
  if (typeof value === 'number' || typeof value === 'boolean') return String(value);
  return '';
}

function asPluginStatus(raw: unknown): PluginStatus | null {
  if (!isRecord(raw) || typeof raw['summary'] !== 'string') return null;
  const facts: PluginStatusFact[] = [];
  if (Array.isArray(raw['facts'])) {
    for (const fact of raw['facts']) {
      if (isRecord(fact) && typeof fact['label'] === 'string') {
        const tone = fact['tone'];
        facts.push({
          label: fact['label'],
          value: asFactValue(fact['value']),
          tone: tone === 'positive' || tone === 'warning' || tone === 'neutral' ? tone : null,
        });
      }
    }
  }
  return { summary: raw['summary'], facts };
}

function asPluginCatalogMetadata(raw: Record<string, unknown>): Pick<PluginView, 'category' | 'tags' | 'links' | 'compatibility' | 'install'> {
  const category = isRecord(raw['category']) && typeof raw['category']['id'] === 'string' && typeof raw['category']['label'] === 'string'
    ? { id: raw['category']['id'], label: raw['category']['label'] }
    : null;
  const tags = asStringArray(raw['tags']);
  const links: NonNullable<PluginView['links']> = Array.isArray(raw['links'])
    ? raw['links'].flatMap((link) => {
        if (!isRecord(link) || typeof link['label'] !== 'string' || typeof link['url'] !== 'string') return [];
        const kind = link['kind'];
        if (kind !== 'repository' && kind !== 'documentation' && kind !== 'reference') return [];
        return [{ kind, label: link['label'], url: link['url'] }];
      })
    : [];
  const compatibility: NonNullable<PluginView['compatibility']> = Array.isArray(raw['compatibility'])
    ? raw['compatibility'].flatMap((entry) => {
        if (!isRecord(entry) || typeof entry['note'] !== 'string') return [];
        const provider = entry['provider'];
        const mode = entry['mode'];
        if ((provider !== 'claude' && provider !== 'codex' && provider !== 'opencode') || (mode !== 'native' && mode !== 'mcp' && mode !== 'instructions')) return [];
        return [{ provider, mode, note: entry['note'] }];
      })
    : [];
  const install = isRecord(raw['install']) && typeof raw['install']['tool'] === 'string' && typeof raw['install']['label'] === 'string' && typeof raw['install']['help'] === 'string'
    ? { tool: raw['install']['tool'], label: raw['install']['label'], help: raw['install']['help'] }
    : null;
  return { category, tags, links, compatibility, install };
}

/** One `PluginView`: `plugin show`, and each entry of `plugin list`'s `plugins`. */
export function asPluginView(raw: unknown): PluginView | string {
  if (!isRecord(raw)) return 'a plugin entry is not an object';
  const name = raw['name'];
  if (typeof name !== 'string' || !PLUGIN_NAME.test(name)) return 'a plugin entry has no valid string `name`';
  for (const key of ['enabled', 'ready', 'configured'] as const) {
    if (typeof raw[key] !== 'boolean') return `plugin \`${name}\` has no boolean \`${key}\``;
  }
  if (!Array.isArray(raw['config_fields'])) return `plugin \`${name}\` has no \`config_fields\` array`;
  if (!Array.isArray(raw['actions'])) return `plugin \`${name}\` has no \`actions\` array`;
  if (raw['config'] !== undefined && !isRecord(raw['config'])) return `plugin \`${name}\` has a \`config\` that is not an object`;

  const config_fields: PluginConfigField[] = [];
  for (const entry of raw['config_fields']) {
    const field = asPluginConfigField(entry);
    if (typeof field === 'string') return `plugin \`${name}\`: ${field}`;
    config_fields.push(field);
  }
  const actions: PluginAction[] = [];
  for (const entry of raw['actions']) {
    const action = asPluginAction(entry);
    if (typeof action === 'string') return `plugin \`${name}\`: ${action}`;
    actions.push(action);
  }
  const requirements: PluginRequirement[] = [];
  if (Array.isArray(raw['requirements'])) {
    for (const entry of raw['requirements']) {
      if (!isRecord(entry) || typeof entry['binary'] !== 'string') return `plugin \`${name}\`: a requirement has no string \`binary\``;
      requirements.push({
        binary: entry['binary'],
        // A requirement the CLI did not say was found is treated as missing: the safe
        // direction, since it only ever withholds a switch.
        found: entry['found'] === true,
        install_hint: asNullableString(entry['install_hint']),
        managed_tool: asNullableString(entry['managed_tool']),
      });
    }
  }
  return {
    name,
    title: typeof raw['title'] === 'string' ? raw['title'] : name,
    description: typeof raw['description'] === 'string' ? raw['description'] : '',
    homepage: asNullableString(raw['homepage']),
    scope: typeof raw['scope'] === 'string' ? raw['scope'] : 'project',
    ...asPluginCatalogMetadata(raw),
    enabled: raw['enabled'] as boolean,
    source: typeof raw['source'] === 'string' ? raw['source'] : 'none',
    settings_file: typeof raw['settings_file'] === 'string' ? raw['settings_file'] : `.dev-team-agents/plugin-settings/${name}.json`,
    requirements,
    ready: raw['ready'] as boolean,
    configured: raw['configured'] as boolean,
    config_fields,
    config: isRecord(raw['config']) ? { ...raw['config'] } : {},
    unknown_config: asStringArray(raw['unknown_config']),
    actions,
    hooks: asStringArray(raw['hooks']),
    status: asPluginStatus(raw['status']),
  };
}

/** `plugin list --json`. */
export function asPluginList(body: Record<string, unknown>): PluginList | string {
  if (!Array.isArray(body['plugins'])) return 'no `plugins` array';
  const plugins: PluginView[] = [];
  for (const raw of body['plugins']) {
    const view = asPluginView(raw);
    if (typeof view === 'string') return view;
    plugins.push(view);
  }
  return { project_id: asNullableString(body['project_id']), plugins, invalid: asInvalidPlugins(body['invalid']) };
}

/** Additive field: absent, or an entry of the wrong shape, is dropped rather than failing the list. */
function asInvalidPlugins(value: unknown): InvalidPlugin[] {
  if (!Array.isArray(value)) return [];
  const invalid: InvalidPlugin[] = [];
  for (const raw of value) {
    if (!isRecord(raw) || typeof raw['name_or_dir'] !== 'string') continue;
    invalid.push({
      name_or_dir: raw['name_or_dir'],
      problem: typeof raw['problem'] === 'string' ? raw['problem'] : 'unknown problem',
    });
  }
  return invalid;
}

/** `plugin enable --json` and `plugin disable --json`. */
export function asPluginToggle(body: Record<string, unknown>): PluginToggleReport | string {
  const plugin = asPluginView(body['plugin']);
  if (typeof plugin === 'string') return `\`plugin\`: ${plugin}`;
  if (typeof body['changed'] !== 'boolean') return 'no boolean `changed`';
  return { plugin, changed: body['changed'], seeded: body['seeded'] === true };
}

function asPluginConfigOutcome(raw: unknown): PluginConfigOutcome | string {
  if (!isRecord(raw) || !Array.isArray(raw['problems'])) return 'no `problems` array';
  const problems: PluginConfigProblem[] = [];
  for (const item of raw['problems']) {
    if (!isRecord(item) || typeof item['file'] !== 'string' || typeof item['error'] !== 'string') return 'a problem without string `file` and `error`';
    problems.push({ file: item['file'], error: item['error'] });
  }
  return { problems };
}

export function asPluginInstall(body: Record<string, unknown>): PluginInstallReport | string {
  const plugin = asPluginView(body['plugin']);
  if (typeof plugin === 'string') return `\`plugin\`: ${plugin}`;
  if (!isRecord(body['installation'])) return 'no installation object';
  const installation = asToolsReport(body['installation']);
  if (typeof installation === 'string') return `\`installation\`: ${installation}`;
  const configuration: { mcp?: PluginConfigOutcome; instructions?: PluginConfigOutcome } = {};
  for (const key of ['mcp', 'instructions'] as const) {
    if (body[key] === undefined) continue;
    const outcome = asPluginConfigOutcome(body[key]);
    if (typeof outcome === 'string') return `\`${key}\`: ${outcome}`;
    configuration[key] = outcome;
  }
  return { plugin, installation, ...configuration };
}

/** `plugin config set --json` and `plugin config unset --json`. */
export function asPluginConfigWrite(body: Record<string, unknown>): PluginConfigWrite | string {
  const plugin = asPluginView(body['plugin']);
  if (typeof plugin === 'string') return `\`plugin\`: ${plugin}`;
  if (typeof body['key'] !== 'string') return 'no string `key`';
  return { plugin, key: body['key'], ...(typeof body['removed'] === 'boolean' ? { removed: body['removed'] } : {}) };
}

/** `plugin run --json`. */
export function asPluginRunResult(body: Record<string, unknown>): PluginRunResult | string {
  if (typeof body['plugin'] !== 'string') return 'no string `plugin`';
  if (typeof body['action'] !== 'string') return 'no string `action`';
  if (typeof body['ok'] !== 'boolean') return 'no boolean `ok`';
  if (typeof body['exit_code'] !== 'number') return 'no numeric `exit_code`';
  if (typeof body['duration_ms'] !== 'number') return 'no numeric `duration_ms`';
  const output = body['output'];
  if (output !== null && output !== undefined && !isRecord(output)) return '`output` is neither an object nor null';
  return {
    plugin: body['plugin'],
    action: body['action'],
    ok: body['ok'],
    exit_code: body['exit_code'],
    duration_ms: body['duration_ms'],
    output: isRecord(output) ? { ...output } : null,
    log_tail: typeof body['log_tail'] === 'string' ? body['log_tail'] : '',
  };
}

// ── integrations (ADR-0023) ──────────────────────────────────────────────────────────

/**
 * A read-only network call is bounded by the CLI's own 20 s total HTTP deadline; this is the margin
 * around it. Gated commands (connect, test) take `run`'s long write deadline instead.
 */
export const INTEGRATION_NETWORK_TIMEOUT_MS = 45_000;
export const INTEGRATION_NAME = /^[a-z][a-z0-9-]{0,31}$/;
export const INTEGRATION_KEY = /^[A-Za-z][A-Za-z0-9_]{0,63}$/;
export const INTEGRATION_KIND = INTEGRATION_NAME;
export const INTEGRATION_MAX_FIELDS = 32;
export const INTEGRATION_MAX_VALUE = 2048;
export const INTEGRATION_MAX_TOKEN = 4096;

function refusedIntegration(command: string, message: string): OperationResult<never> {
  return { ok: false, kind: 'refused', message, exitCode: null, command: `devteam ${command}`, durationMs: 0 };
}

export function integrationNameProblem(name: unknown): string | null {
  return typeof name === 'string' && INTEGRATION_NAME.test(name)
    ? null
    : 'an integration name is lowercase letters, digits and dashes';
}

function integrationKindProblem(kind: unknown): string | null {
  return typeof kind === 'string' && INTEGRATION_KIND.test(kind) ? null : 'a resource kind is lowercase letters, digits and dashes';
}

function integrationKeyProblem(key: unknown): string | null {
  return typeof key === 'string' && INTEGRATION_KEY.test(key) ? null : 'a field key is letters, digits and underscores';
}

/** A config value: a non-empty string that `argparse` will not read as a flag, free of control characters. */
function integrationValueProblem(value: unknown): string | null {
  if (typeof value !== 'string' || value === '') return 'a field value must be a non-empty string';
  if (value.startsWith('-')) return 'a field value cannot begin with "-"; it would be read as a flag';
  if (value.length > INTEGRATION_MAX_VALUE) return `a field value is at most ${INTEGRATION_MAX_VALUE} characters`;
  // eslint-disable-next-line no-control-regex
  if (/[\u0000-\u001f\u007f]/.test(value)) return 'a field value cannot contain control characters';
  return null;
}

/** `--path <project>` when a project was resolved, otherwise the app's own neutral directory. */
function integrationPath(context: CliContext, path: string | null): readonly string[] {
  return path === null ? projectPathFlag(context) : ['--path', path];
}

/** Why `fields` cannot become `--field key=value` pairs, or `null`. Exported for `main/ipc.ts`. */
export function integrationFieldsProblem(fields: unknown): string | null {
  if (!isRecord(fields) || Array.isArray(fields)) return 'fields must be an object of strings';
  const entries = Object.entries(fields);
  if (entries.length > INTEGRATION_MAX_FIELDS) return `at most ${INTEGRATION_MAX_FIELDS} fields can be sent at once`;
  for (const [key, value] of entries) {
    const problem = integrationKeyProblem(key);
    if (problem !== null) return problem;
    if (typeof value !== 'string') return `\`${key}\` must be a string`;
    if (value.length > INTEGRATION_MAX_VALUE) return `\`${key}\` is longer than ${INTEGRATION_MAX_VALUE} characters`;
    // eslint-disable-next-line no-control-regex
    if (/[\u0000-\u001f\u007f]/.test(value)) return `\`${key}\` cannot contain control characters`;
  }
  return null;
}

/** Why `token` cannot be sent on stdin, or `null`. `null` and `''` both mean "keep the stored token". */
export function integrationTokenProblem(token: unknown): string | null {
  if (token === null || token === undefined) return null;
  if (typeof token !== 'string') return 'a token is a string';
  if (token.length > INTEGRATION_MAX_TOKEN) return `a token is at most ${INTEGRATION_MAX_TOKEN} characters`;
  // eslint-disable-next-line no-control-regex
  if (/[\r\n\u0000]/.test(token)) return 'a token cannot contain a line break';
  return null;
}

// ── local credentials file (ADR-0024) ────────────────────────────────────────────────

export const CREDENTIALS_HASH = /^[0-9a-f]{64}$/;
export const CREDENTIALS_MAX_OPS = 64;
export const CREDENTIALS_MAX_POINTER = 512;
export const CREDENTIALS_MAX_STDIN = 256 * 1024;

function refusedCredentials(command: string, message: string): OperationResult<never> {
  return { ok: false, kind: 'refused', message, exitCode: null, command: `devteam ${command}`, durationMs: 0 };
}

/** Why `pointer` is not a JSON pointer this app sends to the CLI, or `null`. */
export function credentialsPointerProblem(pointer: unknown): string | null {
  if (typeof pointer !== 'string' || !pointer.startsWith('/') || pointer.length > CREDENTIALS_MAX_POINTER) {
    return 'a pointer is a JSON pointer starting with "/"';
  }
  // eslint-disable-next-line no-control-regex
  if (/[\u0000-\u001f\u007f]/.test(pointer)) return 'a pointer cannot contain control characters';
  return null;
}

/** Why `ops` cannot be sent to `cred local patch`, or `null`. Exported for `main/ipc.ts`. */
export function credentialsOpsProblem(ops: unknown): string | null {
  if (!Array.isArray(ops)) return 'ops must be an array';
  if (ops.length === 0) return 'ops must not be empty';
  if (ops.length > CREDENTIALS_MAX_OPS) return `at most ${CREDENTIALS_MAX_OPS} edits can be sent at once`;
  for (const entry of ops) {
    if (!isRecord(entry)) return 'an edit is not an object';
    const { op, pointer } = entry;
    if (op !== 'set' && op !== 'set-secret' && op !== 'unset' && op !== 'move' && op !== 'copy' && op !== 'reorder') {
      return 'an edit\'s op is `set`, `set-secret`, `unset`, `move`, `copy` or `reorder`';
    }
    if (op === 'reorder' && !('before' in entry)) return 'a `reorder` edit needs `before`';
    const before = op === 'reorder' && entry['before'] !== null ? [entry['before']] : [];
    const pointers = op === 'move' || op === 'copy' ? [pointer, entry['from']] : [pointer, ...before];
    for (const candidate of pointers) {
      const problem = credentialsPointerProblem(candidate);
      if (problem !== null) return problem;
    }
    if (op === 'set' && (!('value' in entry) || entry['value'] === undefined)) return 'a `set` edit needs a value';
    if (op === 'set-secret' && (typeof entry['value'] !== 'string' || entry['value'] === '')) {
      return 'a `set-secret` edit needs a non-empty text value';
    }
    if (op === 'set-secret') {
      const text = entry['value'] as string;
      if (Buffer.byteLength(text, 'utf8') > CREDENTIALS_MAX_SECRET_BYTES) return `a secret holds at most ${CREDENTIALS_MAX_SECRET_BYTES} bytes`;
      if (/[\n\r\0]/.test(text)) return 'a secret cannot contain a line break or NUL';
    }
    if (op !== 'set' && op !== 'set-secret' && 'value' in entry) return `\`${op}\` takes no value`;
  }
  return null;
}

/** Narrowing form of {@link credentialsOpsProblem}, for callers holding untrusted input. */
export function isCredentialsOps(ops: unknown): ops is readonly CredentialsPatchOp[] {
  return credentialsOpsProblem(ops) === null;
}

/** The ops rebuilt from validated input, carrying only the keys each op defines. */
function normalizeOps(ops: readonly CredentialsPatchOp[]): CredentialsPatchOp[] {
  return ops.map((entry) =>
    entry.op === 'set'
      ? { op: 'set', pointer: entry.pointer, value: entry.value }
      : entry.op === 'set-secret'
        ? { op: 'set-secret', pointer: entry.pointer, value: entry.value }
        : entry.op === 'move' || entry.op === 'copy'
          ? { op: entry.op, from: entry.from, pointer: entry.pointer }
          : entry.op === 'reorder'
            ? { op: 'reorder', pointer: entry.pointer, before: entry.before }
            : { op: 'unset', pointer: entry.pointer },
  );
}

/**
 * Every string value a set of ops writes, at any depth. Redacted from a failed call's output:
 * which fields are secret is the CLI's default-deny decision (ADR-0024), so the app does not
 * keep a second, narrower list of secret names.
 */
export function secretValuesOf(ops: readonly CredentialsPatchOp[]): string[] {
  const found = new Set<string>();
  const collect = (value: unknown): void => {
    if (typeof value === 'string') {
      if (value !== '') found.add(value);
    } else if (Array.isArray(value)) value.forEach(collect);
    else if (isRecord(value)) Object.values(value).forEach(collect);
  };
  for (const entry of ops) if (entry.op === 'set' || entry.op === 'set-secret') collect(entry.value);
  return [...found];
}

/** The values a patch stores outside the file: the CLI never echoes them, on success or failure. */
function typedSecretsOf(ops: readonly CredentialsPatchOp[]): string[] {
  return [...new Set(ops.flatMap((entry) => (entry.op === 'set-secret' ? [entry.value] : [])))];
}

/** `cred local show|init|patch --json`. */
export function asCredentialsLocalView(body: Record<string, unknown>): CredentialsLocalView | string {
  if (typeof body['path'] !== 'string') return 'no string `path`';
  if (typeof body['exists'] !== 'boolean') return 'no boolean `exists`';
  if (typeof body['valid'] !== 'boolean') return 'no boolean `valid`';
  const rawError = body['error'];
  let error: CredentialsLocalView['error'] = null;
  if (rawError !== null && rawError !== undefined) {
    if (!isRecord(rawError) || typeof rawError['message'] !== 'string') return '`error` is neither null nor {message,line,column}';
    error = {
      message: rawError['message'],
      line: typeof rawError['line'] === 'number' ? rawError['line'] : null,
      column: typeof rawError['column'] === 'number' ? rawError['column'] : null,
    };
  }
  const data = body['data'];
  if (data !== null && data !== undefined && (!isRecord(data) || Array.isArray(data))) return '`data` is neither an object nor null';
  return {
    path: body['path'],
    exists: body['exists'],
    valid: body['valid'],
    error,
    hash: asNullableString(body['hash']),
    data: isRecord(data) ? { ...data } : null,
  };
}

export function credentialsLocalShow(context: CliContext, path: string): Promise<OperationResult<CredentialsLocalView>> {
  return run(context, ['cred', 'local', 'show', '--path', path], asCredentialsLocalView);
}

/** `cred local copy-value --json`: the raw text of one hidden value (ADR-0046). */
function asCredentialsCopiedValue(body: Record<string, unknown>): { readonly value: string } | string {
  return typeof body['value'] === 'string' ? { value: body['value'] } : 'no string `value`';
}

/**
 * The raw value of one hidden field, for the main process to put on the clipboard (ADR-0046).
 * Never forward the success to the renderer. A failure is rebuilt from the CLI's own error
 * text only: a breach or timeout keeps a fixed message, because its detail can quote stdout.
 */
export async function credentialsLocalCopyValue(
  context: CliContext,
  path: string,
  pointer: string,
  expectHash: string,
): Promise<OperationResult<{ readonly value: string }>> {
  const problem =
    (typeof expectHash === 'string' && CREDENTIALS_HASH.test(expectHash) ? null : 'the expected hash is 64 hex characters') ??
    credentialsPointerProblem(pointer);
  if (problem !== null) return refusedCredentials('cred local copy-value', problem);
  const result = await run(
    context,
    ['cred', 'local', 'copy-value', '--path', path, '--pointer', pointer, '--expect-hash', expectHash],
    asCredentialsCopiedValue,
  );
  if (result.ok || result.kind === 'usage' || result.kind === 'conflict' || result.kind === 'environment' || result.kind === 'refused') {
    return result;
  }
  return {
    ok: false,
    kind: result.kind,
    message: 'The value could not be read.',
    exitCode: result.exitCode,
    command: result.command,
    durationMs: result.durationMs,
  };
}

/** An existing file is refused with `details.reason: 'exists'`, which the CLI itself sets. */
export function credentialsLocalInit(context: CliContext, path: string): Promise<OperationResult<CredentialsLocalView>> {
  return run(context, ['cred', 'local', 'init', '--path', path], asCredentialsLocalView);
}

/** `ops` travel as JSON on stdin; no value ever reaches argv or `command.display`. */
export async function credentialsLocalPatch(
  context: CliContext,
  path: string,
  expectHash: string,
  ops: readonly CredentialsPatchOp[],
): Promise<OperationResult<CredentialsLocalView>> {
  const problem =
    (typeof expectHash === 'string' && CREDENTIALS_HASH.test(expectHash) ? null : 'the expected hash is 64 hex characters') ??
    credentialsOpsProblem(ops);
  if (problem !== null) return refusedCredentials('cred local patch', problem);
  const normalized = normalizeOps(ops);
  let payload: string;
  try {
    payload = JSON.stringify(normalized);
  } catch {
    return refusedCredentials('cred local patch', 'the edits cannot be serialized');
  }
  if (Buffer.byteLength(payload, 'utf8') > CREDENTIALS_MAX_STDIN) return refusedCredentials('cred local patch', 'the edits are too large');
  const result = await run(
    context,
    ['cred', 'local', 'patch', '--path', path, '--expect-hash', expectHash],
    asCredentialsLocalView,
    payload,
    typedSecretsOf(normalized),
    // On success the CLI's own default-deny view is what the screen draws (ADR-0024).
    secretValuesOf(normalized),
  );
  // Exit 0 followed by a document this app cannot read: the write happened, the answer did not
  // arrive. Said apart so the UI reloads instead of presenting a failed save.
  if (!result.ok && result.kind === 'contract-breach' && result.exitCode === 0 && result.reason === undefined) {
    return { ...result, reason: CREDENTIALS_SAVED_UNREADABLE };
  }
  return result;
}

/**
 * `cred local secure --json` (ADR-0053 § 5). The CLI's answer names pointers and whether each sits
 * under `$production`; a value is never in it. Read from `secrets`, the key the CLI documents.
 */
export function asCredentialsSecureReport(body: Record<string, unknown>): CredentialsSecureReport | string {
  if (typeof body['path'] !== 'string') return 'no string `path`';
  const listed = body['secrets'];
  if (!Array.isArray(listed)) return 'no array `secrets`';
  const secrets: CredentialsPlaintextSecret[] = [];
  for (const entry of listed) {
    if (!isRecord(entry) || typeof entry['pointer'] !== 'string') return 'a `secrets` entry has no string `pointer`';
    secrets.push({ pointer: entry['pointer'], production: entry['production'] === true });
  }
  if (typeof body['hash'] !== 'string') return 'no string `hash`';
  return { path: body['path'], secrets, hash: body['hash'] };
}

/** Lists every plaintext secret in the file and changes nothing. */
export function credentialsLocalSecureList(context: CliContext, path: string): Promise<OperationResult<CredentialsSecureReport>> {
  return run(context, ['cred', 'local', 'secure', '--path', path], asCredentialsSecureReport);
}

/**
 * Moves plaintext secrets into the secret store: all of them, or only those at `pointers`. Only
 * ever reached after the user confirmed the listing. Nothing here carries a value.
 */
export function credentialsLocalSecureApply(
  context: CliContext,
  path: string,
  pointers: readonly string[],
): Promise<OperationResult<CredentialsSecureReport>> {
  if (pointers.length === 0) return Promise.resolve(refusedCredentials('cred local secure', 'name the secrets to move'));
  if (pointers.length > CREDENTIALS_MAX_SECURE_POINTERS) {
    return Promise.resolve(refusedCredentials('cred local secure', `at most ${CREDENTIALS_MAX_SECURE_POINTERS} secrets can be moved at once`));
  }
  for (const pointer of pointers) {
    const problem = credentialsPointerProblem(pointer);
    if (problem !== null) return Promise.resolve(refusedCredentials('cred local secure', problem));
  }
  return run(
    context,
    ['cred', 'local', 'secure', '--path', path, '--apply', ...pointers.flatMap((pointer) => ['--pointer', pointer])],
    asCredentialsSecureReport,
  );
}

export function integrationList(context: CliContext, path: string | null): Promise<OperationResult<IntegrationList>> {
  return run(context, ['integration', 'list', ...integrationPath(context, path)], asIntegrationList);
}

export function integrationShow(
  context: CliContext,
  path: string | null,
  name: string,
): Promise<OperationResult<{ readonly integration: IntegrationView }>> {
  const problem = integrationNameProblem(name);
  if (problem !== null) return Promise.resolve(refusedIntegration('integration show', problem));
  return run(context, ['integration', 'show', name, ...integrationPath(context, path)], asIntegrationOnly);
}

/**
 * `token` goes to the child's stdin for this one call. `null` or `''` sends nothing: the child's
 * stdin is then `ignore` (/dev/null), which the CLI reads as empty and answers by keeping the
 * stored token — the same as an explicitly empty stdin.
 */
export function integrationConnect(
  context: CliContext,
  path: string | null,
  name: string,
  fields: Readonly<Record<string, string>>,
  token: string | null,
): Promise<OperationResult<IntegrationConnectReport>> {
  const problem = integrationNameProblem(name) ?? integrationFieldsProblem(fields) ?? integrationTokenProblem(token);
  if (problem !== null) return Promise.resolve(refusedIntegration('integration connect', problem));
  const argv = ['integration', 'connect', name];
  for (const [key, value] of Object.entries(fields)) argv.push('--field', `${key}=${value}`);
  argv.push(...integrationPath(context, path));
  return run(
    context,
    argv,
    asIntegrationTestReport,
    token === null || token === '' ? undefined : token,
  );
}

export function integrationTest(
  context: CliContext,
  path: string | null,
  name: string,
): Promise<OperationResult<IntegrationTestReport>> {
  const problem = integrationNameProblem(name);
  if (problem !== null) return Promise.resolve(refusedIntegration('integration test', problem));
  return run(
    context,
    ['integration', 'test', name, ...integrationPath(context, path)],
    asIntegrationTestReport,
  );
}

export function integrationDisconnect(
  context: CliContext,
  name: string,
  keepToken: boolean,
): Promise<OperationResult<IntegrationDisconnectReport>> {
  const problem = integrationNameProblem(name);
  if (problem !== null) return Promise.resolve(refusedIntegration('integration disconnect', problem));
  return run(
    context,
    ['integration', 'disconnect', name, ...(keepToken ? ['--keep-token'] : [])],
    asIntegrationDisconnect,
  );
}

export function integrationConfigSet(
  context: CliContext,
  path: string | null,
  name: string,
  key: string,
  value: string,
): Promise<OperationResult<IntegrationConfigWrite>> {
  const problem = integrationNameProblem(name) ?? integrationKeyProblem(key) ?? integrationValueProblem(value);
  if (problem !== null) return Promise.resolve(refusedIntegration('integration config set', problem));
  return run(
    context,
    ['integration', 'config', 'set', name, key, value, ...integrationPath(context, path)],
    asIntegrationConfigWrite,
  );
}

export function integrationConfigUnset(
  context: CliContext,
  path: string | null,
  name: string,
  key: string,
): Promise<OperationResult<IntegrationConfigWrite>> {
  const problem = integrationNameProblem(name) ?? integrationKeyProblem(key);
  if (problem !== null) return Promise.resolve(refusedIntegration('integration config unset', problem));
  return run(
    context,
    ['integration', 'config', 'unset', name, key, ...integrationPath(context, path)],
    asIntegrationConfigWrite,
  );
}

export function integrationPrepare(
  context: CliContext,
  path: string | null,
  name: string,
  key: string,
  value: string,
): Promise<OperationResult<IntegrationPrepareReport>> {
  const problem = path === null ? 'a registered project is required' : integrationNameProblem(name) ?? integrationKeyProblem(key) ?? integrationValueProblem(value);
  if (problem !== null) return Promise.resolve(refusedIntegration('integration prepare', problem));
  return run(
    context,
    ['integration', 'prepare', name, key, value, ...integrationPath(context, path)],
    asIntegrationPrepareReport,
  );
}

export function integrationResources(
  context: CliContext,
  path: string | null,
  name: string,
  kind: string,
): Promise<OperationResult<IntegrationResources>> {
  const problem = integrationNameProblem(name) ?? integrationKindProblem(kind);
  if (problem !== null) return Promise.resolve(refusedIntegration('integration resources', problem));
  return run(
    { ...context, timeoutMs: INTEGRATION_NETWORK_TIMEOUT_MS },
    ['integration', 'resources', name, kind, ...integrationPath(context, path)],
    asIntegrationResources,
  );
}

// ── integration payload validation ──────────────────────────────────────────────────

function asStringRecord(value: unknown): Record<string, string> {
  const out: Record<string, string> = {};
  if (!isRecord(value)) return out;
  for (const [key, entry] of Object.entries(value)) {
    if (typeof entry === 'string') out[key] = entry;
  }
  return out;
}

function nonEmpty(value: string | null): string | null {
  return value === null || value === '' ? null : value;
}

function asIntegrationField(raw: unknown): IntegrationField | string {
  if (!isRecord(raw)) return 'a `fields` entry is not an object';
  if (typeof raw['key'] !== 'string') return 'a `fields` entry has no string `key`';
  if (raw['scope'] !== 'account' && raw['scope'] !== 'project') return `\`fields.${raw['key']}\` has no valid \`scope\``;
  if (typeof raw['type'] !== 'string') return `\`fields.${raw['key']}\` has no string \`type\``;
  const options: { value: string; label: string }[] = [];
  if (Array.isArray(raw['options'])) {
    for (const option of raw['options']) {
      if (isRecord(option) && typeof option['value'] === 'string') {
        options.push({ value: option['value'], label: typeof option['label'] === 'string' ? option['label'] : option['value'] });
      }
    }
  }
  const when = raw['visible_when'];
  return {
    key: raw['key'],
    scope: raw['scope'],
    type: raw['type'],
    label: typeof raw['label'] === 'string' ? raw['label'] : raw['key'],
    help: nonEmpty(asNullableString(raw['help'])),
    required: raw['required'] === true,
    default: asNullableString(raw['default']),
    placeholder: asNullableString(raw['placeholder']),
    options,
    resource: asNullableString(raw['resource']),
    visible_when:
      isRecord(when) && typeof when['key'] === 'string' && typeof when['equals'] === 'string'
        ? { key: when['key'], equals: when['equals'] }
        : null,
    binds_token: raw['binds_token'] === true,
    ...(typeof raw['prepare'] === 'boolean' ? { prepare: raw['prepare'] } : {}),
  };
}

function asIntegrationFacts(value: unknown): IntegrationFact[] {
  const facts: IntegrationFact[] = [];
  if (!Array.isArray(value)) return facts;
  for (const fact of value) {
    if (isRecord(fact) && typeof fact['label'] === 'string') {
      const tone = fact['tone'];
      facts.push({
        label: fact['label'],
        value: asFactValue(fact['value']),
        tone: tone === 'positive' || tone === 'warning' || tone === 'neutral' ? tone : null,
      });
    }
  }
  return facts;
}

function asIntegrationStatus(raw: unknown): IntegrationStatus {
  if (!isRecord(raw) || typeof raw['state'] !== 'string') {
    return { state: 'unknown', checked_at: null, summary: '', facts: [] };
  }
  return {
    state: raw['state'],
    checked_at: asNullableString(raw['checked_at']),
    summary: typeof raw['summary'] === 'string' ? raw['summary'] : '',
    facts: asIntegrationFacts(raw['facts']),
  };
}

/** One `IntegrationView`: `integration show`, and each entry of `integration list`'s `integrations`. */
export function asIntegrationView(raw: unknown): IntegrationView | string {
  if (!isRecord(raw)) return 'an integration entry is not an object';
  const name = raw['name'];
  if (typeof name !== 'string' || !INTEGRATION_NAME.test(name)) return 'an integration entry has no valid string `name`';
  for (const key of ['connected', 'project_configured'] as const) {
    if (typeof raw[key] !== 'boolean') return `integration \`${name}\` has no boolean \`${key}\``;
  }
  if (!Array.isArray(raw['fields'])) return `integration \`${name}\` has no \`fields\` array`;
  const auth = raw['auth'];
  if (!isRecord(auth) || typeof auth['has_token'] !== 'boolean') return `integration \`${name}\` has no \`auth\` with a boolean \`has_token\``;
  const fields: IntegrationField[] = [];
  for (const entry of raw['fields']) {
    const field = asIntegrationField(entry);
    if (typeof field === 'string') return `integration \`${name}\`: ${field}`;
    fields.push(field);
  }
  return {
    name,
    title: typeof raw['title'] === 'string' ? raw['title'] : name,
    description: typeof raw['description'] === 'string' ? raw['description'] : '',
    homepage: asNullableString(raw['homepage']),
    auth: {
      kind: typeof auth['kind'] === 'string' ? auth['kind'] : 'token',
      label: typeof auth['label'] === 'string' ? auth['label'] : 'Token',
      help: nonEmpty(asNullableString(auth['help'])),
      has_token: auth['has_token'],
      stale: auth['stale'] === true,
      backend: asNullableString(auth['backend']),
    },
    fields,
    account: asStringRecord(raw['account']),
    project: isRecord(raw['project']) ? asStringRecord(raw['project']) : null,
    project_problem: nonEmpty(asNullableString(raw['project_problem'])),
    detected: asStringRecord(raw['detected']),
    connected: raw['connected'] as boolean,
    project_configured: raw['project_configured'] as boolean,
    status: asIntegrationStatus(raw['status']),
  };
}

/** `integration list --json`. */
export function asIntegrationList(body: Record<string, unknown>): IntegrationList | string {
  if (!Array.isArray(body['integrations'])) return 'no `integrations` array';
  const integrations: IntegrationView[] = [];
  for (const raw of body['integrations']) {
    const view = asIntegrationView(raw);
    if (typeof view === 'string') return view;
    integrations.push(view);
  }
  return { project_id: asNullableString(body['project_id']), integrations };
}

/** `integration show --json`. */
export function asIntegrationOnly(body: Record<string, unknown>): { readonly integration: IntegrationView } | string {
  const integration = asIntegrationView(body['integration']);
  if (typeof integration === 'string') return `\`integration\`: ${integration}`;
  return { integration };
}

function asIntegrationTestResult(raw: unknown): IntegrationTestResult | string {
  if (!isRecord(raw)) return '`test` is not an object';
  if (typeof raw['ok'] !== 'boolean') return '`test` has no boolean `ok`';
  if (typeof raw['state'] !== 'string') return '`test` has no string `state`';
  return {
    ok: raw['ok'],
    state: raw['state'],
    summary: typeof raw['summary'] === 'string' ? raw['summary'] : '',
    facts: asIntegrationFacts(raw['facts']),
    checked_at: asNullableString(raw['checked_at']),
  };
}

/** `integration connect --json` and `integration test --json`: the same document. */
export function asIntegrationTestReport(body: Record<string, unknown>): IntegrationTestReport | string {
  const integration = asIntegrationView(body['integration']);
  if (typeof integration === 'string') return `\`integration\`: ${integration}`;
  const test = asIntegrationTestResult(body['test']);
  if (typeof test === 'string') return test;
  return { integration, test, warning: nonEmpty(asNullableString(body['warning'])) };
}

/** `integration disconnect --json`. */
export function asIntegrationDisconnect(body: Record<string, unknown>): IntegrationDisconnectReport | string {
  const integration = asIntegrationView(body['integration']);
  if (typeof integration === 'string') return `\`integration\`: ${integration}`;
  if (typeof body['changed'] !== 'boolean') return 'no boolean `changed`';
  return { integration, changed: body['changed'] };
}

/** `integration config set --json` and `integration config unset --json`. */
export function asIntegrationConfigWrite(body: Record<string, unknown>): IntegrationConfigWrite | string {
  const integration = asIntegrationView(body['integration']);
  if (typeof integration === 'string') return `\`integration\`: ${integration}`;
  if (typeof body['key'] !== 'string') return 'no string `key`';
  return { integration, key: body['key'], ...(typeof body['removed'] === 'boolean' ? { removed: body['removed'] } : {}) };
}

/** `integration prepare --json`. */
export function asIntegrationPrepareReport(body: Record<string, unknown>): IntegrationPrepareReport | string {
  const integration = asIntegrationView(body['integration']);
  if (typeof integration === 'string') return `\`integration\`: ${integration}`;
  const preparation = body['preparation'];
  if (!isRecord(preparation)) return 'no `preparation` object';
  if (typeof preparation['repository'] !== 'string') return 'no string `preparation.repository`';
  if (preparation['default_branch'] !== null && typeof preparation['default_branch'] !== 'string') {
    return 'no nullable string `preparation.default_branch`';
  }
  if (preparation['active_branch'] !== null && typeof preparation['active_branch'] !== 'string') {
    return 'no nullable string `preparation.active_branch`';
  }
  if (!Array.isArray(preparation['phases'])) return 'no `preparation.phases` array';
  const phases: IntegrationPreparationPhase[] = [];
  for (const phase of preparation['phases']) {
    if (!isRecord(phase) || typeof phase['id'] !== 'string' || typeof phase['message'] !== 'string') {
      return 'an invalid `preparation.phases` entry';
    }
    if (phase['status'] !== 'done' && phase['status'] !== 'skipped') return 'an invalid `preparation.phases.status`';
    phases.push({ id: phase['id'], status: phase['status'], message: phase['message'] });
  }
  return { integration, preparation: { repository: preparation['repository'], default_branch: preparation['default_branch'], active_branch: preparation['active_branch'], phases } };
}

/** `integration resources --json`. */
export function asIntegrationResources(body: Record<string, unknown>): IntegrationResources | string {
  if (!Array.isArray(body['items'])) return 'no `items` array';
  const items: { value: string; label: string; kind?: string }[] = [];
  for (const raw of body['items']) {
    if (!isRecord(raw) || typeof raw['value'] !== 'string') return 'an `items` entry has no string `value`';
    items.push({
      value: raw['value'],
      label: typeof raw['label'] === 'string' ? raw['label'] : raw['value'],
      ...(typeof raw['kind'] === 'string' ? { kind: raw['kind'] } : {}),
    });
  }
  return { items, truncated: body['truncated'] === true };
}

// ── write-action payload validation ─────────────────────────────────────────────
//
// Exported, unlike `asCounts`/`asEntry` above: `test/operations.test.ts` exercises each
// of these against the real payload shapes captured from the CLI, independent of
// spawning anything, the way `validateEntryName` is already tested directly.

/**
 * `bind --json` and single-project `sync --json`. Shared because the two commands
 * answer with the same document — `sync` adds `worktrees`, which is why it is read as
 * optional here rather than the two call sites keeping separate near-identical readers.
 */
export function asBindReport(body: Record<string, unknown>): BindReport | string {
  if (typeof body['path'] !== 'string') return 'no string `path`';
  if (typeof body['project_id'] !== 'string') return 'no string `project_id`';
  if (typeof body['version'] !== 'string') return 'no string `version`';
  if (typeof body['mode'] !== 'string') return 'no string `mode`';
  if (!Array.isArray(body['providers'])) return 'no `providers` array';
  if (typeof body['artifacts'] !== 'number') return 'no numeric `artifacts`';
  if (typeof body['identity_created'] !== 'boolean') return 'no boolean `identity_created`';
  if (typeof body['gitignore'] !== 'string') return 'no string `gitignore`';
  if (typeof body['git_exclude'] !== 'string') return 'no string `git_exclude`';
  if (!Array.isArray(body['retired'])) return 'no `retired` array';
  if (!Array.isArray(body['merged_project_files'])) return 'no `merged_project_files` array';

  let pruned: BindReport['pruned'];
  const prunedRaw = body['pruned'];
  if (prunedRaw !== undefined) {
    if (!isRecord(prunedRaw) || !Array.isArray(prunedRaw['unlinked']) || !Array.isArray(prunedRaw['quarantined'])) {
      return '`pruned` is present but not `{unlinked: [], quarantined: []}`';
    }
    pruned = { unlinked: asStringArray(prunedRaw['unlinked']), quarantined: prunedRaw['quarantined'] };
  }

  let preferencesImport: BindReport['preferences_import'];
  const importRaw = body['preferences_import'];
  if (importRaw !== undefined) {
    const parsed = importRaw === null ? null : asPreferencesImport(importRaw);
    if (typeof parsed === 'string') return `\`preferences_import\`: ${parsed}`;
    preferencesImport = parsed;
  }

  let worktrees: BindReport['worktrees'];
  const worktreesRaw = body['worktrees'];
  if (worktreesRaw !== undefined) {
    if (!Array.isArray(worktreesRaw)) return '`worktrees` is present but not an array';
    worktrees = worktreesRaw;
  }

  return {
    path: body['path'],
    project_id: body['project_id'],
    version: body['version'],
    mode: body['mode'],
    providers: asStringArray(body['providers']),
    artifacts: body['artifacts'],
    identity_created: body['identity_created'],
    gitignore: body['gitignore'],
    git_exclude: body['git_exclude'],
    pin: asNullableString(body['pin']),
    fallback_reason: asNullableString(body['fallback_reason']),
    retired: body['retired'],
    merged_project_files: asStringArray(body['merged_project_files']),
    ...(pruned !== undefined ? { pruned } : {}),
    ...(worktrees !== undefined ? { worktrees } : {}),
    ...(preferencesImport !== undefined ? { preferences_import: preferencesImport } : {}),
  };
}

/** `preferences_import` inside a bind or sync report. */
export function asPreferencesImport(raw: unknown): PreferencesImport | string {
  if (!isRecord(raw)) return 'not an object';
  if (typeof raw['source'] !== 'string') return 'no string `source`';
  for (const key of ['imported', 'unchanged', 'conflicts', 'ignored'] as const) {
    if (!Array.isArray(raw[key])) return `no \`${key}\` array`;
  }
  const ignored = (raw['ignored'] as unknown[]).flatMap((entry) =>
    isRecord(entry) && typeof entry['key'] === 'string'
      ? [{ key: entry['key'], reason: typeof entry['reason'] === 'string' ? entry['reason'] : 'unknown' }]
      : [],
  );
  return {
    source: raw['source'],
    imported: asStringArray(raw['imported']),
    unchanged: asStringArray(raw['unchanged']),
    conflicts: asStringArray(raw['conflicts']),
    ignored,
    quarantined: asNullableString(raw['quarantined']),
    problem: asNullableString(raw['problem']),
  };
}

/** `sync --all --json`. */
export function asSyncAllReport(body: Record<string, unknown>): SyncAllReport | string {
  const syncedRaw = body['synced'];
  if (!Array.isArray(syncedRaw)) return 'no `synced` array';
  const synced: BindReport[] = [];
  for (const raw of syncedRaw) {
    if (!isRecord(raw)) return 'a `synced` entry is not an object';
    const report = asBindReport(raw);
    if (typeof report === 'string') return `a \`synced\` entry: ${report}`;
    synced.push(report);
  }
  if (!Array.isArray(body['problems'])) return 'no `problems` array';
  return { synced, problems: body['problems'] };
}

/** `unbind --json`. */
export function asUnbindReport(body: Record<string, unknown>): UnbindReport | string {
  if (typeof body['path'] !== 'string') return 'no string `path`';
  if (typeof body['project_id'] !== 'string') return 'no string `project_id`';
  if (!Array.isArray(body['unlinked'])) return 'no `unlinked` array';
  if (!Array.isArray(body['quarantined'])) return 'no `quarantined` array';
  if (!Array.isArray(body['kept'])) return 'no `kept` array';
  if (!Array.isArray(body['problems'])) return 'no `problems` array';
  const quarantined = body['quarantined'].map((entry) =>
    isRecord(entry) && typeof entry['to'] === 'string' ? { to: entry['to'] } : {},
  );
  return {
    path: body['path'],
    project_id: body['project_id'],
    unlinked: asStringArray(body['unlinked']),
    quarantined,
    kept: asStringArray(body['kept']),
    problems: body['problems'],
  };
}

/** `pin <version> --json` and `pin --release --json`. */
export function asPinReport(body: Record<string, unknown>): PinReport | string {
  if (typeof body['project_id'] !== 'string') return 'no string `project_id`';
  if (typeof body['path'] !== 'string') return 'no string `path`';
  return { project_id: body['project_id'], path: body['path'], pin: asNullableString(body['pin']) };
}

/** `upgrade --json` without `--apply` — a preview; nothing was written. */
function asMoves(raw: unknown): MigrationMove[] | null {
  if (!Array.isArray(raw)) return null;
  const moves: MigrationMove[] = [];
  for (const item of raw) {
    if (typeof item !== 'object' || item === null) return null;
    const record = item as Record<string, unknown>;
    if (typeof record['from'] !== 'string' || typeof record['to'] !== 'string') return null;
    moves.push({ from: record['from'], to: record['to'] });
  }
  return moves;
}

export function asMigrationPlan(body: Record<string, unknown>): MigrationPlan | string {
  if (typeof body['path'] !== 'string') return 'no string `path`';
  if (typeof body['layout'] !== 'string') return 'no string `layout`';
  if (typeof body['install_dir'] !== 'string') return 'no string `install_dir`';
  if (typeof body['mode'] !== 'string') return 'no string `mode`';
  if (typeof body['adopts_identity'] !== 'boolean') return 'no boolean `adopts_identity`';
  for (const key of ['providers', 'actions', 'context_paths_added', 'git_tracked', 'git_tracked_artifacts', 'preserved']) {
    if (!Array.isArray(body[key])) return `no \`${key}\` array`;
  }
  const moves = asMoves(body['memory_moves']);
  if (moves === null) return 'no well-formed `memory_moves` array';
  return {
    path: body['path'],
    layout: body['layout'],
    install_dir: body['install_dir'],
    providers: asStringArray(body['providers']),
    mode: body['mode'],
    actions: asStringArray(body['actions']),
    adopts_identity: body['adopts_identity'],
    memory_moves: moves,
    context_paths_added: asStringArray(body['context_paths_added']),
    git_tracked: asStringArray(body['git_tracked']),
    git_tracked_artifacts: asStringArray(body['git_tracked_artifacts']),
    preserved: asStringArray(body['preserved']),
  };
}

export function asMigrationReport(body: Record<string, unknown>): MigrationReport | string {
  for (const key of ['path', 'layout', 'project_id', 'version', 'mode']) {
    if (typeof body[key] !== 'string') return `no string \`${key}\``;
  }
  if (typeof body['adopted_identity'] !== 'boolean') return 'no boolean `adopted_identity`';
  for (const key of ['providers', 'context_paths_added', 'retired_links', 'git_tracked', 'git_tracked_artifacts', 'untracked', 'unrecognised']) {
    if (!Array.isArray(body[key])) return `no \`${key}\` array`;
  }
  const memory = asMoves(body['memory_moved']);
  if (memory === null) return 'no well-formed `memory_moved` array';
  const quarantined = asMoves(body['quarantined']);
  if (quarantined === null) return 'no well-formed `quarantined` array';
  const quarantineDir = body['quarantine_dir'];
  if (quarantineDir !== null && typeof quarantineDir !== 'string') return '`quarantine_dir` is neither a string nor null';
  const problem = body['untrack_problem'];
  if (problem !== null && typeof problem !== 'string') return '`untrack_problem` is neither a string nor null';
  return {
    path: body['path'] as string,
    layout: body['layout'] as string,
    project_id: body['project_id'] as string,
    version: body['version'] as string,
    mode: body['mode'] as string,
    providers: asStringArray(body['providers']),
    adopted_identity: body['adopted_identity'],
    memory_moved: memory,
    context_paths_added: asStringArray(body['context_paths_added']),
    quarantined,
    quarantine_dir: quarantineDir,
    retired_links: asStringArray(body['retired_links']),
    git_tracked: asStringArray(body['git_tracked']),
    git_tracked_artifacts: asStringArray(body['git_tracked_artifacts']),
    untracked: asStringArray(body['untracked']),
    untrack_problem: problem,
    unrecognised: asStringArray(body['unrecognised']),
  };
}

export function asUpgradePlan(body: Record<string, unknown>): UpgradePlan | string {
  if (typeof body['path'] !== 'string') return 'no string `path`';
  if (typeof body['project_id'] !== 'string') return 'no string `project_id`';
  if (typeof body['from_layout'] !== 'number') return 'no numeric `from_layout`';
  if (typeof body['to_layout'] !== 'number') return 'no numeric `to_layout`';
  if (typeof body['files'] !== 'number') return 'no numeric `files`';
  if (typeof body['source'] !== 'string') return 'no string `source`';
  if (typeof body['destination'] !== 'string') return 'no string `destination`';
  if (typeof body['state_destination'] !== 'string') return 'no string `state_destination`';
  if (!Array.isArray(body['machine_local'])) return 'no `machine_local` array';
  if (!Array.isArray(body['retained'])) return 'no `retained` array';
  if (!Array.isArray(body['collisions'])) return 'no `collisions` array';
  if (!Array.isArray(body['git_tracked'])) return 'no `git_tracked` array';
  if (!Array.isArray(body['actions'])) return 'no `actions` array';
  return {
    path: body['path'],
    project_id: body['project_id'],
    from_layout: body['from_layout'],
    to_layout: body['to_layout'],
    files: body['files'],
    source: body['source'],
    destination: body['destination'],
    state_destination: body['state_destination'],
    machine_local: asStringArray(body['machine_local']),
    retained: asStringArray(body['retained']),
    collisions: asStringArray(body['collisions']),
    git_tracked: asStringArray(body['git_tracked']),
    actions: asStringArray(body['actions']),
  };
}

/** `upgrade --apply --json`. */
export function asUpgradeReport(body: Record<string, unknown>): UpgradeReport | string {
  if (typeof body['path'] !== 'string') return 'no string `path`';
  if (typeof body['project_id'] !== 'string') return 'no string `project_id`';
  if (typeof body['from_layout'] !== 'number') return 'no numeric `from_layout`';
  if (typeof body['to_layout'] !== 'number') return 'no numeric `to_layout`';
  if (typeof body['copied'] !== 'number') return 'no numeric `copied`';
  if (!Array.isArray(body['retained'])) return 'no `retained` array';
  if (typeof body['destination'] !== 'string') return 'no string `destination`';
  if (typeof body['state_destination'] !== 'string') return 'no string `state_destination`';
  if (typeof body['state_pointer'] !== 'string') return 'no string `state_pointer`';
  if (typeof body['memory_pointer'] !== 'string') return 'no string `memory_pointer`';
  if (!Array.isArray(body['git_tracked'])) return 'no `git_tracked` array';
  return {
    path: body['path'],
    project_id: body['project_id'],
    from_layout: body['from_layout'],
    to_layout: body['to_layout'],
    copied: body['copied'],
    retained: asStringArray(body['retained']),
    destination: body['destination'],
    state_destination: body['state_destination'],
    quarantined: asNullableString(body['quarantined']),
    state_pointer: body['state_pointer'],
    memory_pointer: body['memory_pointer'],
    git_tracked: asStringArray(body['git_tracked']),
  };
}

// ── global skills ─────────────────────────────────────────────────────────────
//
// The user-level skill directories of Claude Code, Codex and opencode, through
// `devteam skills`. `list` and `show` only read; `install` and `remove` are in
// `GATED_COMMANDS`. The main process (`main/ipc.ts`) chooses the install source through
// its own picker and resolves a removal against `skills list` before any of this runs.

export function listSkills(context: CliContext, provider: SkillProviderFilter): Promise<OperationResult<SkillList>> {
  return run(context, ['skills', 'list', '--provider', provider], asSkillList);
}

/** `root` is always passed: without it the CLI answers exit 2 for a name in several roots. */
export function showSkill(context: CliContext, name: string, root: string): Promise<OperationResult<SkillDetail>> {
  const problem = skillTargetProblem(name, root);
  if (problem !== null) return Promise.resolve(refusedSkill('show', problem));
  return run(context, ['skills', 'show', name.trim(), '--root', root], asSkillDetail);
}

export interface SkillInstallOptions {
  readonly providers: readonly SkillProvider[];
  readonly replace: boolean;
  readonly link: boolean;
}

export function installSkill(
  context: CliContext,
  source: string,
  options: SkillInstallOptions,
): Promise<OperationResult<SkillInstallReport>> {
  const args: string[] = ['skills', 'install', '--source', source];
  for (const provider of options.providers) args.push('--provider', provider);
  if (options.replace) args.push('--replace');
  if (options.link) args.push('--link');
  return run(context, args, asSkillInstallReport);
}

export function removeSkill(context: CliContext, name: string, root: string): Promise<OperationResult<SkillRemoveReport>> {
  const problem = skillTargetProblem(name, root);
  if (problem !== null) return Promise.resolve(refusedSkill('remove', problem));
  return run(context, ['skills', 'remove', name.trim(), '--root', root], asSkillRemoveReport);
}

/** Why this name/root pair may not reach an argv. `argparse` would read a leading `-` as a flag. */
export function skillTargetProblem(name: unknown, root: unknown): string | null {
  const nameProblem = validateEntryName(name);
  if (nameProblem !== null) return nameProblem.replace('catalog entry', 'skill');
  // A bare directory name, never something a path join could resolve outside the root.
  // The CLI refuses these too; this keeps `showSkill`/`removeSkill` safe on their own.
  const trimmed = (name as string).trim();
  if (trimmed.startsWith('.') || /[/\\\0]/.test(trimmed) || /^[A-Za-z]:/.test(trimmed)) {
    return 'a skill name must be a bare directory name: no ".", "..", path separators or drive letters';
  }
  if (typeof root !== 'string' || !/^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$/.test(root)) {
    return 'a skill root id must be letters, digits, dots, dashes and underscores';
  }
  return null;
}

function refusedSkill(verb: 'show' | 'remove', message: string): OperationResult<never> {
  return { ok: false, kind: 'refused', message, exitCode: null, command: `devteam skills ${verb}`, durationMs: 0 };
}

function asSkillRecord(raw: Record<string, unknown>): SkillRecord | string {
  if (typeof raw['name'] !== 'string') return 'a skill has no string `name`';
  if (typeof raw['root'] !== 'string') return 'a skill has no string `root`';
  if (typeof raw['path'] !== 'string') return 'a skill has no string `path`';
  if (typeof raw['managed'] !== 'boolean') return 'a skill has no boolean `managed`';
  if (raw['status'] !== 'ok' && raw['status'] !== 'malformed') return 'a skill has no `status` of ok or malformed';
  return {
    name: raw['name'],
    description: asNullableString(raw['description']),
    root: raw['root'],
    root_path: asNullableString(raw['root_path']),
    path: raw['path'],
    providers: asStringArray(raw['providers']),
    is_symlink: raw['is_symlink'] === true,
    link_target: asNullableString(raw['link_target']),
    managed: raw['managed'],
    status: raw['status'],
    error: asNullableString(raw['error']),
  };
}

/** `skills list --json`. */
export function asSkillList(body: Record<string, unknown>): SkillList | string {
  if (!Array.isArray(body['roots'])) return 'no `roots` array';
  if (!Array.isArray(body['skills'])) return 'no `skills` array';
  const roots: SkillList['roots'][number][] = [];
  for (const raw of body['roots']) {
    if (!isRecord(raw)) return 'a root is not an object';
    if (typeof raw['id'] !== 'string' || typeof raw['path'] !== 'string') return 'a root has no string `id` and `path`';
    roots.push({
      id: raw['id'],
      path: raw['path'],
      // Not `=== true`: an absent flag is not the claim that the directory is absent.
      exists: raw['exists'] !== false,
      providers: asStringArray(raw['providers']),
      install_target_for: asStringArray(raw['install_target_for']),
    });
  }
  const skills: SkillRecord[] = [];
  for (const raw of body['skills']) {
    if (!isRecord(raw)) return 'a skill entry is not an object';
    const record = asSkillRecord(raw);
    if (typeof record === 'string') return record;
    skills.push(record);
  }
  return { provider: typeof body['provider'] === 'string' ? body['provider'] : 'all', roots, skills };
}

/** `skills show --json`. */
export function asSkillDetail(body: Record<string, unknown>): SkillDetail | string {
  const record = asSkillRecord(body);
  if (typeof record === 'string') return record;
  return {
    ...record,
    body: typeof body['body'] === 'string' ? body['body'] : null,
    files: asStringArray(body['files']),
    files_truncated: body['files_truncated'] === true,
  };
}

/** `skills install --json`. */
export function asSkillInstallReport(body: Record<string, unknown>): SkillInstallReport | string {
  if (typeof body['name'] !== 'string') return 'no string `name`';
  if (!Array.isArray(body['installed'])) return 'no `installed` array';
  const installed: SkillInstallReport['installed'][number][] = [];
  for (const raw of body['installed']) {
    if (!isRecord(raw)) return 'an `installed` entry is not an object';
    if (typeof raw['root'] !== 'string' || typeof raw['path'] !== 'string') {
      return 'an `installed` entry has no string `root` and `path`';
    }
    installed.push({
      root: raw['root'],
      path: raw['path'],
      providers: asStringArray(raw['providers']),
      replaced: raw['replaced'] === true,
      quarantined_to: asNullableString(raw['quarantined_to']),
    });
  }
  return {
    name: body['name'],
    description: asNullableString(body['description']),
    source: asNullableString(body['source']),
    linked: body['linked'] === true,
    source_kind: body['source_kind'] === 'archive' || body['source_kind'] === 'file' ? body['source_kind'] : 'folder',
    installed,
    also_present: Array.isArray(body['also_present'])
      ? body['also_present'].flatMap((raw) =>
          isRecord(raw) && typeof raw['root'] === 'string' && typeof raw['path'] === 'string'
            ? [{ root: raw['root'], path: raw['path'] }]
            : [],
        )
      : [],
  };
}

/** `skills remove --json`. */
export function asSkillRemoveReport(body: Record<string, unknown>): SkillRemoveReport | string {
  if (typeof body['name'] !== 'string') return 'no string `name`';
  if (typeof body['root'] !== 'string') return 'no string `root`';
  if (typeof body['path'] !== 'string') return 'no string `path`';
  if (body['action'] !== 'unlinked' && body['action'] !== 'quarantined') return 'no `action` of unlinked or quarantined';
  return {
    name: body['name'],
    root: body['root'],
    path: body['path'],
    providers: asStringArray(body['providers']),
    action: body['action'],
    quarantined_to: asNullableString(body['quarantined_to']),
    link_target: asNullableString(body['link_target']),
  };
}

// ── helpers ───────────────────────────────────────────────────────────────────

function isRecord(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value);
}

function asNullableString(value: unknown): string | null {
  return typeof value === 'string' ? value : null;
}

function asStringArray(value: unknown): string[] {
  return Array.isArray(value) ? value.filter((entry): entry is string => typeof entry === 'string') : [];
}

function asCounts(value: unknown): CatalogSummary['counts'] | string {
  if (!isRecord(value)) return 'not an object';
  for (const key of ['agents', 'skills', 'commands'] as const) {
    if (typeof value[key] !== 'number') return `no numeric \`${key}\``;
  }
  return {
    agents: value['agents'] as number,
    skills: value['skills'] as number,
    commands: value['commands'] as number,
  };
}

function asEntry(raw: Record<string, unknown>, name: string): CatalogEntry {
  return {
    name,
    description: asNullableString(raw['description']),
    path: asNullableString(raw['path']),
    version: asNullableString(raw['version']),
    ...('tier' in raw ? { tier: asNullableString(raw['tier']) } : {}),
    ...('model' in raw ? { model: asNullableString(raw['model']) } : {}),
    ...('category' in raw ? { category: asNullableString(raw['category']) } : {}),
    ...(raw['featured'] === true ? { featured: true } : {}),
    ...(Array.isArray(raw['related']) ? { related: asStringArray(raw['related']) } : {}),
    // `catalog.py` → `_malformed()` sets both. Carried so the row can say *which* entry
    // the summary's `malformed` count is counting.
    ...(raw['malformed'] === true ? { malformed: true } : {}),
    ...('error' in raw ? { error: asNullableString(raw['error']) } : {}),
  };
}

// ── notifications ─────────────────────────────────────────────────────────────

/**
 * The shape `notify.sh` writes the id in: `<epoch>-<pid>-<random>`. Checked before an
 * id reaches argv — it came off a stream a hook wrote, and a hook is not the app.
 */
export const NOTIFICATION_ID = /^[0-9]{1,12}-[0-9]{1,10}-[0-9]{1,20}$/;

export const NOTIFICATION_LEVELS: readonly NotificationLevel[] = Object.freeze(['info', 'warning', 'critical']);

export function asNotification(raw: unknown): QueuedNotification | string {
  if (!isRecord(raw)) return 'a notification that is not an object';
  const id = raw['id'];
  if (typeof id !== 'string' || !NOTIFICATION_ID.test(id)) return 'a notification with no well-formed `id`';
  const level = raw['level'];
  if (typeof level !== 'string' || !(NOTIFICATION_LEVELS as readonly string[]).includes(level)) {
    return `notification ${id} has an unknown \`level\``;
  }
  const message = raw['message'];
  if (typeof message !== 'string' || message.trim() === '') return `notification ${id} has no \`message\``;
  const ts = raw['ts'];
  if (typeof ts !== 'number') return `notification ${id} has no numeric \`ts\``;
  return {
    id,
    level: level as NotificationLevel,
    code: typeof raw['code'] === 'string' ? raw['code'] : '',
    message,
    ts,
    projectId: typeof raw['project_id'] === 'string' ? raw['project_id'] : '',
    sessionId: typeof raw['session_id'] === 'string' ? raw['session_id'] : '',
    expiresAt: typeof raw['expires_at'] === 'number' ? raw['expires_at'] : 0,
    seen: raw['seen'] === true,
    ...(typeof raw['run_id'] === 'string' ? { runId: raw['run_id'] } : {}),
    ...(typeof raw['branch'] === 'string' ? { branch: raw['branch'] } : {}),
  };
}

export function listNotifications(context: CliContext): Promise<OperationResult<readonly QueuedNotification[]>> {
  return run(context, ['notifications', 'list'], (body) => {
    if (!Array.isArray(body['notifications'])) return 'no `notifications` array';
    const items: QueuedNotification[] = [];
    for (const raw of body['notifications']) {
      const parsed = asNotification(raw);
      // One malformed record is dropped, not fatal: the CLI already skips malformed
      // queue lines, so this is a second net rather than a reason to show nothing.
      if (typeof parsed !== 'string') items.push(parsed);
    }
    return items;
  });
}

export function ackNotification(context: CliContext, id: string): Promise<OperationResult<{ readonly acknowledged: readonly string[] }>> {
  if (!NOTIFICATION_ID.test(id)) {
    return Promise.resolve({
      ok: false,
      kind: 'refused',
      message: `this app refused to acknowledge \`${id.slice(0, 40)}\`: not a notification id`,
      hint: 'Notification ids come from `devteam notifications watch`; this one did not.',
      exitCode: null,
      command: 'devteam notifications ack',
      durationMs: 0,
    });
  }
  return run(context, ['notifications', 'ack', id], (body) => ({ acknowledged: asStringArray(body['acknowledged']) }));
}

export type WatchEvent =
  | { readonly event: 'notification'; readonly notification: QueuedNotification }
  | { readonly event: 'ready'; readonly projects: number }
  | { readonly event: 'heartbeat' }
  | { readonly event: 'end'; readonly reason: string }
  /**
   * The stream failed: the CLI's error document, as one line. The exit code follows as
   * the process ends; this carries the words that explain it.
   */
  | { readonly event: 'error'; readonly message: string; readonly hint: string | null; readonly exitCode: number | null };

/** A line the stream sent, as a typed event — or why it is not one. */
export function asWatchEvent(raw: Record<string, unknown>): WatchEvent | string {
  switch (raw['event']) {
    case 'notification': {
      const parsed = asNotification(raw['notification']);
      return typeof parsed === 'string' ? parsed : { event: 'notification', notification: parsed };
    }
    case 'ready':
      return { event: 'ready', projects: typeof raw['projects'] === 'number' ? raw['projects'] : 0 };
    case 'heartbeat':
      return { event: 'heartbeat' };
    case 'end':
      return { event: 'end', reason: typeof raw['reason'] === 'string' ? raw['reason'] : 'unknown' };
    case 'error':
      return {
        event: 'error',
        message: typeof raw['error'] === 'string' ? raw['error'] : 'the notification stream failed',
        hint: typeof raw['hint'] === 'string' ? raw['hint'] : null,
        exitCode: typeof raw['exit_code'] === 'number' ? raw['exit_code'] : null,
      };
    default:
      return `an event the app does not know: ${JSON.stringify(raw['event'])}`;
  }
}

/**
 * Start `devteam notifications watch`, through the same allow-list `run()` enforces.
 *
 * Returns `null` when the argv is refused — which only a mis-edit of `COMMAND_SHAPES`
 * could cause, and which the caller reports rather than retries.
 */
export function watchNotifications(
  context: CliContext,
  handlers: {
    readonly onEvent: (event: WatchEvent) => void;
    readonly onInvalid: (detail: string) => void;
    /** A session dropped from a delivered snapshot; falls back to `onInvalid` when absent. */
    readonly onDropped?: (detail: string) => void;
    readonly onEnd: (end: StreamEnd) => void;
  },
  spawnStream: typeof streamDevteam = streamDevteam,
): StreamHandle | null {
  const args = ['notifications', 'watch'];
  if (argvProblem(args) !== null) return null;
  return spawnStream({
    binary: context.binary,
    cwd: context.cwd,
    ...(context.env !== undefined ? { env: context.env } : {}),
    ...(context.declarationFile !== undefined ? { declarationFile: context.declarationFile } : {}),
    args,
    onEvent: (raw) => {
      const event = asWatchEvent(raw);
      if (typeof event === 'string') handlers.onInvalid(event);
      else handlers.onEvent(event);
    },
    onEnd: handlers.onEnd,
  });
}

// ── the task board ────────────────────────────────────────────────────────────

const BOARD_COLUMNS: readonly BoardColumn[] = ['todo', 'in_progress', 'in_review', 'pr_created', 'done'];
const REVIEW_STATES: readonly BoardReviewState[] = ['pending', 'findings', 'unread'];
/** The board column a provider status maps to when the CLI's own `column` is one this app does not know. */
const COLUMN_FOR_STATUS: Readonly<Record<string, BoardColumn>> = {
  pending: 'todo',
  in_progress: 'in_progress',
  completed: 'done',
  cancelled: 'done',
};
const SESSION_STATUSES: readonly BoardSessionStatus[] = ['active', 'idle', 'ended'];
const MAX_TASK_TEXT = 2_000;
const MAX_ID = 512;
/** A session title past this is not a title anyone typed; it is dropped, not cut. */
const MAX_SESSION_TITLE = 512;
/** A worktree path from the CLI: relative to the checkout, or absolute; no real path is longer. */
const MAX_PATH = 4_096;
const MAX_TASKS_PER_SESSION = 2_000;
/**
 * One shell operand exactly as python's `shlex.quote` (the CLI's own quoting) writes it: a
 * bare run of `[\w@%+=:,./-]`, or single-quoted segments, where an embedded quote is the
 * escape `'"'"'`. Control characters are refused everywhere. Anything else — an unquoted
 * `;`, `&`, `$`, a space, a backtick — is not one token and fails the whole command, so a
 * session's `resume_command` is accepted only when every hostile id or path in it is quoted.
 */
const SHELL_TOKEN = String.raw`(?:[\w@%+=:,./-]+|(?:'[^'\u0000-\u001f\u007f]*'|"'")+)`;
/**
 * The Windows form of the path operand: one PowerShell single-quoted literal, where an
 * embedded quote is `''`. PowerShell also treats the typographic quotes U+2018..U+201B as
 * quote characters, and the CLI doubles only the ASCII one, so a path holding one would
 * close the literal early: it is refused rather than shown.
 */
const POWERSHELL_LITERAL = String.raw`'(?:[^'\u2018-\u201b\u0000-\u001f\u007f]|'')*'`;
const RESUME_PROVIDER = String.raw`(?:claude --resume|codex resume|opencode --session) ${SHELL_TOKEN}`;
/**
 * A resume command is one line the user pastes into a terminal; anything else is not shown.
 * Two shapes, both the CLI's own: POSIX `cd <token> && <resume>`, and Windows
 * `Set-Location -LiteralPath '<path>'; <resume>`.
 */
export const RESUME_COMMAND = new RegExp(
  String.raw`^(?:cd ${SHELL_TOKEN} && |Set-Location -LiteralPath ${POWERSHELL_LITERAL}; )${RESUME_PROVIDER}$`,
);

function finiteNumber(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null;
}

function nonNegative(value: unknown): number | null {
  const n = finiteNumber(value);
  return n !== null && n >= 0 ? n : null;
}

function boundedString(value: unknown, max: number): string | null {
  return typeof value === 'string' && value.length > 0 && value.length <= max ? value : null;
}

function asBoardCounts(value: unknown): BoardCounts | string {
  if (!isRecord(value)) return 'no `counts` object';
  const todo = nonNegative(value['todo']);
  const inProgress = nonNegative(value['in_progress']);
  const done = nonNegative(value['done']);
  const total = nonNegative(value['total']);
  if (todo === null || inProgress === null || done === null || total === null) {
    return '`counts` needs non-negative numeric todo, in_progress, done and total';
  }
  // An absent or malformed `in_review` is derived from what the other columns leave of the total,
  // so the bar, the figures and the total agree; an older CLI (no review column) derives 0.
  // `pr_created` is absent from an older CLI and derives 0, so it never absorbs another column's tasks.
  const prCreated = nonNegative(value['pr_created']) ?? 0;
  const inReview = nonNegative(value['in_review']) ?? Math.max(0, total - todo - inProgress - prCreated - done);
  return { todo, in_progress: inProgress, in_review: inReview, pr_created: prCreated, done, total };
}

const MAX_LINK_URL = 2_048;
const MAX_PRS_PER_SESSION = 20;
const MAX_REFS_PER_TASK = 50;
const MAX_LINK_HOSTS = 50;
const BASE_PATH = /^(\/[A-Za-z0-9._~-]+)*$/;
const LINK_KINDS: readonly BoardLinkKind[] = ['github_pr', 'github_issue', 'gitlab_mr', 'jira'];

/**
 * A PR/MR mark, or null when malformed. The URL is kept as the CLI sent it and is never trusted
 * here: the main process re-validates it against the project's `link_hosts` before any open.
 */
function asBoardPr(raw: unknown): BoardTaskPr | null {
  if (!isRecord(raw)) return null;
  const kind = raw['kind'];
  const state = raw['state'];
  const number = raw['number'];
  const url = boundedString(raw['url'], MAX_LINK_URL);
  if (kind !== 'pr' && kind !== 'mr') return null;
  if (state !== 'open' && state !== 'merged') return null;
  if (typeof number !== 'number' || !Number.isSafeInteger(number) || number < 1 || url === null) return null;
  return { kind, number, url, state };
}

function asBoardSessionPrs(raw: unknown): readonly BoardSessionPr[] {
  if (!Array.isArray(raw)) return [];
  const prs: BoardSessionPr[] = [];
  for (const entry of raw.slice(0, MAX_PRS_PER_SESSION)) {
    const pr = asBoardPr(entry);
    if (pr !== null) prs.push({ ...pr, head: isRecord(entry) ? boundedString(entry['head'], MAX_ID) : null });
  }
  return prs;
}

function asBoardRefs(raw: unknown): readonly BoardRef[] {
  if (!Array.isArray(raw)) return [];
  const refs: BoardRef[] = [];
  for (const entry of raw.slice(0, MAX_REFS_PER_TASK)) {
    if (!isRecord(entry)) continue;
    const system = entry['system'];
    const key = boundedString(entry['key'], 256);
    const url = boundedString(entry['url'], MAX_LINK_URL);
    if ((system !== 'jira' && system !== 'github') || key === null || url === null) continue;
    refs.push({ system, key, url });
  }
  return refs;
}

function asBoardLinkHosts(raw: unknown): readonly BoardLinkHost[] {
  if (!Array.isArray(raw)) return [];
  const hosts: BoardLinkHost[] = [];
  for (const entry of raw.slice(0, MAX_LINK_HOSTS)) {
    if (!isRecord(entry)) continue;
    const host = boundedString(entry['host'], 253);
    if (host === null || !Array.isArray(entry['kinds'])) continue;
    const kinds = entry['kinds'].filter((k): k is BoardLinkKind => (LINK_KINDS as readonly unknown[]).includes(k));
    if (kinds.length === 0) continue;
    const basePath = entry['base_path'];
    if (!kinds.includes('jira') || basePath === undefined || basePath === null || basePath === '') {
      hosts.push({ host: host.toLowerCase(), kinds });
      continue;
    }
    // A malformed context path drops the entry: guessing one would widen what a link may look like.
    if (typeof basePath !== 'string' || !BASE_PATH.test(basePath) || basePath.length > 200) continue;
    if (basePath.split('/').some((segment) => segment === '.' || segment === '..')) continue;
    hosts.push({ host: host.toLowerCase(), kinds, base_path: basePath });
  }
  return hosts;
}

/**
 * A review window, or null when absent or malformed. A state this app does not know (a newer
 * CLI) is kept as `unknown`, which claims nothing, instead of guessing what it meant.
 */
function asBoardReview(value: unknown): BoardReview | null {
  if (!isRecord(value)) return null;
  const state = value['state'];
  if (typeof state !== 'string') return null;
  const since = nonNegative(value['since']);
  if (since === null) return null;
  if (!(REVIEW_STATES as readonly string[]).includes(state)) return { state: 'unknown', findings: null, since };
  const raw = value['findings'];
  let findings: number | null = null;
  if (raw !== undefined && raw !== null) {
    if (typeof raw !== 'number' || !Number.isInteger(raw) || raw < 0) return null;
    findings = raw;
  }
  return { state: state as BoardReviewState, findings, since };
}

function boardColumnOf(column: unknown, status: unknown): BoardColumn | null {
  if (typeof column === 'string' && (BOARD_COLUMNS as readonly string[]).includes(column)) return column as BoardColumn;
  return typeof status === 'string' ? (COLUMN_FOR_STATUS[status] ?? null) : null;
}

/** `null` for a task this app cannot draw honestly; the caller drops it. */
export function asBoardTask(raw: unknown): BoardTask | null {
  if (!isRecord(raw)) return null;
  const key = boundedString(raw['key'], MAX_ID);
  const rawColumn = raw['column'];
  const createdAt = nonNegative(raw['created_at']);
  const statusSince = nonNegative(raw['status_since']);
  if (key === null || createdAt === null || statusSince === null) return null;
  // An unknown column (a newer CLI) falls back to the column its provider status implies; only when
  // neither is known is the card dropped, and the kanban says so from the session's counts.
  const column = boardColumnOf(rawColumn, raw['status']);
  if (column === null) return null;
  const content = typeof raw['content'] === 'string' ? raw['content'].slice(0, MAX_TASK_TEXT) : '';
  const durations: Record<string, number> = {};
  if (isRecord(raw['durations'])) {
    for (const [status, seconds] of Object.entries(raw['durations'])) {
      const n = nonNegative(seconds);
      if (n !== null) durations[status] = n;
    }
  }
  let review = asBoardReview(raw['review']);
  // A task the CLI puts in review always has a window; when it is missing or malformed there is no
  // evidence about the result, so the card is in review with no claim about it.
  if (review === null && column === 'in_review') review = { state: 'unknown', findings: null, since: statusSince };
  return {
    key,
    content,
    owner: typeof raw['owner'] === 'string' ? raw['owner'].slice(0, MAX_ID) : 'main',
    agent_type: asNullableString(raw['agent_type']),
    status: typeof raw['status'] === 'string' ? raw['status'] : column,
    column,
    created_at: createdAt,
    status_since: statusSince,
    completed_at: nonNegative(raw['completed_at']),
    durations,
    stale: raw['stale'] === true,
    abandoned: raw['abandoned'] === true,
    kind: raw['kind'] === 'agent' || raw['kind'] === 'direct' ? raw['kind'] : 'todo',
    failed: raw['failed'] === true,
    interrupted: raw['interrupted'] === true,
    review,
    worktree: asBoardWorktree(raw['worktree']),
    turns: asBoardTurns(raw['turns']),
    pr: asBoardPr(raw['pr']),
    refs: asBoardRefs(raw['refs']),
  };
}

const MAX_TURNS = 20;
const MAX_TURN_TEXT = 100;

/** The newest `MAX_TURNS` well-formed turns, oldest first; malformed entries are dropped. */
function asBoardTurns(raw: unknown): BoardTurn[] {
  if (!Array.isArray(raw)) return [];
  const turns: BoardTurn[] = [];
  for (const entry of raw) {
    if (!isRecord(entry) || typeof entry['text'] !== 'string') continue;
    const at = nonNegative(entry['at']);
    if (at === null) continue;
    turns.push({ text: entry['text'].slice(0, MAX_TURN_TEXT), at });
  }
  return turns.slice(-MAX_TURNS);
}

/** Null for anything but `{path: non-empty string, branch?: string}`; text is bounded. */
function asBoardWorktree(raw: unknown): BoardWorktree | null {
  if (!isRecord(raw)) return null;
  const path = boundedString(raw['path'], MAX_PATH);
  if (path === null || path === '') return null;
  const branch = boundedString(raw['branch'], MAX_ID);
  return { path, branch: branch === '' ? null : branch };
}

/** Reports a session the parser had to drop, naming it and the field that failed. */
type BoardNote = (detail: string) => void;

const UNKNOWN_PROVIDER = 'unknown';

function asBoardSession(raw: unknown, note?: BoardNote, projectId?: string): BoardSession | null {
  const at = projectId === undefined ? '' : ` of project ${projectId}`;
  if (!isRecord(raw)) {
    note?.(`dropped a session${at}: not an object`);
    return null;
  }
  const sessionId = boundedString(raw['session_id'], MAX_ID);
  if (sessionId === null) {
    note?.(`dropped a session${at}: no \`session_id\``);
    return null;
  }
  // A missing or empty provider is a cosmetic gap, not a reason to lose the session and its cards.
  const rawProvider = boundedString(raw['provider'], 64);
  const provider = rawProvider === null || rawProvider === '' ? UNKNOWN_PROVIDER : rawProvider;
  const status = raw['status'];
  const counts = asBoardCounts(raw['counts']);
  if (typeof counts === 'string') {
    note?.(`dropped session ${sessionId}${at}: invalid counts (${counts})`);
    return null;
  }
  if (typeof status !== 'string' || !(SESSION_STATUSES as readonly string[]).includes(status)) {
    note?.(`dropped session ${sessionId}${at}: unknown status ${JSON.stringify(status)}`);
    return null;
  }
  const resume = raw['resume_command'];
  // A card that cannot be drawn is dropped, but the CLI's `counts` are kept as sent; the kanban
  // reports the difference (`counts.total` minus the cards kept) rather than hiding it.
  const tasks: BoardTask[] = [];
  if (Array.isArray(raw['tasks'])) {
    for (const entry of raw['tasks'].slice(0, MAX_TASKS_PER_SESSION)) {
      const task = asBoardTask(entry);
      if (task !== null) tasks.push(task);
    }
  }
  return {
    session_id: sessionId,
    title: boundedString(raw['title'], MAX_SESSION_TITLE),
    provider,
    branch: asNullableString(raw['branch']),
    cwd: typeof raw['cwd'] === 'string' ? raw['cwd'] : '',
    status: status as BoardSessionStatus,
    created_at: nonNegative(raw['created_at']) ?? 0,
    last_activity_at: nonNegative(raw['last_activity_at']) ?? 0,
    ended_at: nonNegative(raw['ended_at']),
    resume_command: typeof resume === 'string' && resume.length <= 4_096 && RESUME_COMMAND.test(resume) ? resume : null,
    counts,
    prs: asBoardSessionPrs(raw['prs']),
    tasks,
  };
}

/** A project document from `tasks list` or a `snapshot` event, or why it is unusable. */
export function asBoardProject(raw: unknown, note?: BoardNote): BoardProject | string {
  if (!isRecord(raw)) return 'a project that is not an object';
  const projectId = boundedString(raw['project_id'], MAX_ID);
  if (projectId === null) return 'a project with no `project_id`';
  const root = typeof raw['root'] === 'string' ? raw['root'] : '';
  const counts = asBoardCounts(raw['counts']);
  if (typeof counts === 'string') return `project ${projectId}: ${counts}`;
  const sessionsTotal = nonNegative(raw['sessions_total']);
  const sessionsActive = nonNegative(raw['sessions_active']);
  if (sessionsTotal === null || sessionsActive === null) return `project ${projectId} has no numeric sessions_total / sessions_active`;
  if (!Array.isArray(raw['sessions'])) return `project ${projectId} has no sessions array`;
  const asOf = nonNegative(raw['as_of']);
  const sessions: BoardSession[] = [];
  // The tasks of a session dropped whole stay in the CLI's project counts; the app tallies them
  // so the kanban can say they are not shown. App-derived: the CLI never emits this key.
  let droppedTasks = 0;
  for (const entry of raw['sessions']) {
    const session = asBoardSession(entry, note, projectId);
    if (session !== null) sessions.push(session);
    else if (isRecord(entry) && isRecord(entry['counts'])) droppedTasks += nonNegative(entry['counts']['total']) ?? 0;
  }
  return {
    project_id: projectId,
    root,
    providers: asStringArray(raw['providers']),
    sessions_total: sessionsTotal,
    sessions_active: sessionsActive,
    counts,
    stale: nonNegative(raw['stale']) ?? 0,
    abandoned: nonNegative(raw['abandoned']) ?? 0,
    with_findings: nonNegative(raw['with_findings']) ?? 0,
    ...(asOf === null ? {} : { as_of: asOf }),
    last_activity_at: nonNegative(raw['last_activity_at']) ?? 0,
    link_hosts: asBoardLinkHosts(raw['link_hosts']),
    sessions,
    ...(droppedTasks > 0 ? { droppedTasks } : {}),
  };
}

/** `tasks list --json`: every project that has at least one task. A bad project is dropped. */
export function asBoardList(body: Record<string, unknown>): { readonly projects: readonly BoardProject[] } | string {
  if (!Array.isArray(body['projects'])) return 'no `projects` array';
  const projects: BoardProject[] = [];
  for (const raw of body['projects']) {
    const parsed = asBoardProject(raw);
    if (typeof parsed !== 'string') projects.push(parsed);
  }
  return { projects };
}

/** Seconds a stale threshold may take on the argv: a positive integer, bounded. */
function secondsArgument(seconds: number): string | null {
  return Number.isInteger(seconds) && seconds >= 1 && seconds <= 7 * 24 * 3600 ? String(seconds) : null;
}

export function listTasks(
  context: CliContext,
  options: { readonly staleAfterSeconds: number },
): Promise<OperationResult<{ readonly projects: readonly BoardProject[] }>> {
  const stale = secondsArgument(options.staleAfterSeconds);
  return run(context, ['tasks', 'list', ...(stale === null ? [] : ['--stale-after', stale])], asBoardList);
}

export type TaskWatchEvent =
  | { readonly event: 'snapshot'; readonly project: BoardProject }
  | { readonly event: 'removed'; readonly projectId: string }
  | { readonly event: 'ready' }
  | { readonly event: 'heartbeat' }
  | { readonly event: 'end'; readonly reason: string }
  | { readonly event: 'error'; readonly message: string; readonly hint: string | null; readonly exitCode: number | null };

export function asTaskWatchEvent(raw: Record<string, unknown>, note?: BoardNote): TaskWatchEvent | string {
  switch (raw['event']) {
    case 'snapshot': {
      const project = raw['project'];
      if (isRecord(project) && project['removed'] === true) {
        const id = boundedString(project['project_id'], MAX_ID);
        return id === null ? 'a removal with no `project_id`' : { event: 'removed', projectId: id };
      }
      const parsed = asBoardProject(project, note);
      return typeof parsed === 'string' ? parsed : { event: 'snapshot', project: parsed };
    }
    case 'ready':
      return { event: 'ready' };
    case 'heartbeat':
      return { event: 'heartbeat' };
    case 'end':
      return { event: 'end', reason: typeof raw['reason'] === 'string' ? raw['reason'] : 'unknown' };
    case 'error':
      return {
        event: 'error',
        message: typeof raw['error'] === 'string' ? raw['error'] : 'the task stream failed',
        hint: typeof raw['hint'] === 'string' ? raw['hint'] : null,
        exitCode: typeof raw['exit_code'] === 'number' ? raw['exit_code'] : null,
      };
    default:
      return `an event the app does not know: ${JSON.stringify(raw['event'])}`;
  }
}

/** `watchTasks` refused its own argv: a bug in the app, distinct from "no CLI was found". */
export class TaskStreamRefused extends Error {
  constructor(readonly problem: string) {
    super(`the task stream was refused by the argument allow-list: ${problem}`);
    this.name = 'TaskStreamRefused';
  }
}

/** Start `devteam tasks watch`, through the same allow-list `run()` enforces. Throws `TaskStreamRefused` on a bad argv. */
export function watchTasks(
  context: CliContext,
  options: { readonly staleAfterSeconds: number },
  handlers: {
    readonly onEvent: (event: TaskWatchEvent) => void;
    readonly onInvalid: (detail: string) => void;
    /** A session dropped from a delivered snapshot; falls back to `onInvalid` when absent. */
    readonly onDropped?: (detail: string) => void;
    readonly onEnd: (end: StreamEnd) => void;
  },
  spawnStream: typeof streamDevteam = streamDevteam,
): StreamHandle {
  const stale = secondsArgument(options.staleAfterSeconds);
  const args = ['tasks', 'watch', ...(stale === null ? [] : ['--stale-after', stale])];
  const problem = argvProblem(args);
  if (problem !== null) throw new TaskStreamRefused(problem);
  return spawnStream({
    binary: context.binary,
    cwd: context.cwd,
    ...(context.env !== undefined ? { env: context.env } : {}),
    ...(context.declarationFile !== undefined ? { declarationFile: context.declarationFile } : {}),
    args,
    onEvent: (raw) => {
      const event = asTaskWatchEvent(raw, handlers.onDropped ?? handlers.onInvalid);
      if (typeof event === 'string') handlers.onInvalid(event);
      else handlers.onEvent(event);
    },
    onEnd: handlers.onEnd,
  });
}

// ── the canvas: `tasks graph` ─────────────────────────────────────────────────

export const MAX_GRAPH_GROUPS = 2_000;
export const MAX_GRAPH_NODES = 5_000;
export const MAX_GRAPH_EDGES = 10_000;
const MAX_GRAPH_NOTICES = 50;
const MAX_GRAPH_TODOS = 100;
const MAX_GRAPH_FINDINGS = 100;
const MAX_GRAPH_LABEL = 512;
const MAX_GRAPH_DESCRIPTION = 100;
const MAX_GRAPH_LAST_OUTPUT = 140;
const MAX_GRAPH_PROMPT_EXCERPT = 140;
const MAX_GRAPH_FINDING_TITLE = 180;
const MAX_GRAPH_FINDING_LOCATION = 160;
const GRAPH_GROUP_KINDS: readonly GraphGroupKind[] = ['session', 'turn'];
const GRAPH_NODE_KINDS: readonly GraphNodeKind[] = ['main', 'agent', 'review', 'builtin'];
const GRAPH_EDGE_KINDS: readonly GraphEdgeKind[] = ['spawn', 'produced', 'reviewed'];
const GRAPH_PROMPT_ORIGINS: readonly GraphPromptOrigin[] = ['user', 'model', 'unknown'];
const GRAPH_FINDING_SEVERITIES: readonly GraphFindingSeverity[] = ['BLOCKING', 'SUGGESTION', 'NITPICK', 'QUESTION'];
const GRAPH_FINDING_DISPOSITIONS: readonly GraphFindingDisposition[] = ['open', 'resolved', 'deferred', 'not_done', 'unknown'];
const GRAPH_NODE_STATUSES: readonly GraphNodeStatus[] = ['running', 'idle', 'completed', 'failed', 'interrupted'];

/**
 * Invisible characters that can disguise text: Unicode tag characters, variation selectors,
 * zero-width characters and bidirectional controls. They are dropped, not replaced.
 */
function graphInvisible(code: number): boolean {
  return (
    (code >= 0xe0000 && code <= 0xe007f) ||
    (code >= 0xfe00 && code <= 0xfe0f) ||
    (code >= 0x200b && code <= 0x200f) ||
    (code >= 0x202a && code <= 0x202e) ||
    (code >= 0x2060 && code <= 0x2069) ||
    code === 0xfeff ||
    code === 0x061c ||
    code === 0x180e
  );
}

/** Line breaks and other control characters: each becomes a space. */
function graphBreaking(code: number): boolean {
  return code < 0x20 || (code >= 0x7f && code <= 0x9f) || code === 0x2028 || code === 0x2029;
}

/** One line, bounded: a control character (a newline the CLI missed) becomes a space. */
function graphLine(value: unknown, max: number): string | null {
  if (typeof value !== 'string') return null;
  const chars: string[] = [];
  for (const ch of value) {
    const code = ch.codePointAt(0) ?? 0;
    if (graphInvisible(code)) continue;
    chars.push(graphBreaking(code) ? ' ' : ch);
  }
  const line = chars.join('').trim();
  return line === '' ? null : [...line].slice(0, max).join('');
}

function graphCount(value: unknown): number {
  return nonNegative(value) ?? 0;
}

function asCost(raw: unknown): CostEstimate | undefined {
  if (!isRecord(raw)) return undefined;
  const state = raw['state'];
  const basis = raw['basis'];
  if ((state !== 'known' && state !== 'partial' && state !== 'unknown') || (basis !== 'snapshot' && basis !== 'legacy_current_catalog' && basis !== 'unavailable')) return undefined;
  const known = raw['known_usd'];
  return {
    known_usd: typeof known === 'string' && /^\d+(?:\.\d+)?$/.test(known) ? known : null,
    state,
    priced_tokens: raw['priced_tokens'] === null ? null : graphCount(raw['priced_tokens']), total_tokens: raw['total_tokens'] === null ? null : graphCount(raw['total_tokens']), basis,
    source: boundedString(raw['source'], 256), as_of: boundedString(raw['as_of'], 64),
  };
}

function asModelCosts(raw: unknown): ModelCost[] {
  if (!Array.isArray(raw)) return [];
  return raw.slice(0, 50).flatMap((value) => {
    if (!isRecord(value)) return [];
    const cost = asCost(value);
    const provider = boundedString(value['provider'], 64);
    const model = boundedString(value['model'], 128);
    if (cost === undefined || provider === null || model === null) return [];
    const calls = value['calls'];
    const valid = typeof calls === 'number' && Number.isInteger(calls) && calls >= 0;
    return [{ ...cost, provider, model, calls: valid ? calls : undefined }];
  });
}

function asGraphTodos(raw: unknown): GraphTodo[] {
  if (!Array.isArray(raw)) return [];
  const todos: GraphTodo[] = [];
  for (const entry of raw.slice(0, MAX_GRAPH_TODOS)) {
    if (!isRecord(entry)) continue;
    const key = boundedString(entry['key'], MAX_ID);
    if (key === null) continue;
    // A status the record lacks is said as `unknown`, never guessed as pending or done.
    const status = boundedString(entry['status'], 64) ?? 'unknown';
    todos.push({ key, content: graphLine(entry['content'], MAX_TASK_TEXT) ?? '', status });
  }
  return todos;
}

function asGraphFindingDetails(raw: unknown): GraphFindingDetail[] {
  if (!Array.isArray(raw)) return [];
  const details: GraphFindingDetail[] = [];
  const seen = new Set<string>();
  for (const entry of raw.slice(0, MAX_GRAPH_FINDINGS)) {
    if (!isRecord(entry)) continue;
    const id = boundedString(entry['id'], MAX_ID);
    const severity = entry['severity'];
    const disposition = entry['disposition'];
    const title = graphLine(entry['title'], MAX_GRAPH_FINDING_TITLE);
    if (id === null || seen.has(id) || title === null || typeof severity !== 'string' || !(GRAPH_FINDING_SEVERITIES as readonly string[]).includes(severity)) continue;
    seen.add(id);
    details.push({
      id,
      severity: severity as GraphFindingSeverity,
      disposition: typeof disposition === 'string' && (GRAPH_FINDING_DISPOSITIONS as readonly string[]).includes(disposition) ? disposition as GraphFindingDisposition : 'unknown',
      title,
      location: graphLine(entry['location'], MAX_GRAPH_FINDING_LOCATION),
    });
  }
  return details;
}

/** A group, or null when it has no id or a kind this app does not know (it frames nothing honestly). */
function asGraphGroup(raw: unknown): GraphGroup | null {
  if (!isRecord(raw)) return null;
  const id = boundedString(raw['id'], MAX_ID);
  const kind = raw['kind'];
  if (id === null || typeof kind !== 'string' || !(GRAPH_GROUP_KINDS as readonly string[]).includes(kind)) return null;
  const status = raw['status'];
  return {
    id,
    kind: kind as GraphGroupKind,
    parent: boundedString(raw['parent'], MAX_ID),
    label: graphLine(raw['label'], MAX_GRAPH_LABEL) ?? id,
    provider: boundedString(raw['provider'], 64),
    status: typeof status === 'string' && (SESSION_STATUSES as readonly string[]).includes(status) ? (status as BoardSessionStatus) : null,
    branch: boundedString(raw['branch'], MAX_ID),
    command: boundedString(raw['command'], MAX_ID),
    at: nonNegative(raw['at']),
    prompt_excerpt: graphLine(raw['prompt_excerpt'], MAX_GRAPH_PROMPT_EXCERPT),
    prompt_origin:
      typeof raw['prompt_origin'] === 'string' && (GRAPH_PROMPT_ORIGINS as readonly string[]).includes(raw['prompt_origin'])
        ? (raw['prompt_origin'] as GraphPromptOrigin)
        : 'unknown',
    started_at: nonNegative(raw['started_at']),
    ended_at: nonNegative(raw['ended_at']),
    prs: asBoardSessionPrs(raw['prs']),
    tokens: graphCount(raw['tokens']),
    usage_complete: raw['usage_complete'] === true,
    session_id: boundedString(raw['session_id'], MAX_ID),
    cost: asCost(raw['cost']),
  };
}

/**
 * A node, or null without an id or a group. An unknown kind (a newer CLI) is drawn as a generic
 * `builtin` box rather than dropped, so its children keep their parent; an unknown status is null.
 */
function asGraphNode(raw: unknown): GraphNode | null {
  if (!isRecord(raw)) return null;
  const id = boundedString(raw['id'], MAX_ID);
  const group = boundedString(raw['group'], MAX_ID);
  if (id === null || group === null) return null;
  const kind = raw['kind'];
  const status = raw['status'];
  const findings = raw['findings'];
  return {
    id,
    kind: typeof kind === 'string' && (GRAPH_NODE_KINDS as readonly string[]).includes(kind) ? (kind as GraphNodeKind) : 'builtin',
    group,
    label: graphLine(raw['label'], MAX_GRAPH_LABEL),
    agent: boundedString(raw['agent'], MAX_ID),
    description: graphLine(raw['description'], MAX_GRAPH_DESCRIPTION),
    persona: raw['persona'] === 'orchestrator' ? 'orchestrator' : null,
    status: typeof status === 'string' && (GRAPH_NODE_STATUSES as readonly string[]).includes(status) ? (status as GraphNodeStatus) : null,
    model: boundedString(raw['model'], 128),
    started_at: nonNegative(raw['started_at']),
    ended_at: nonNegative(raw['ended_at']),
    duration_s: graphCount(raw['duration_s']),
    tokens: graphCount(raw['tokens']),
    subtree_tokens: graphCount(raw['subtree_tokens']),
    usage_complete: raw['usage_complete'] === true,
    findings: typeof findings === 'number' && Number.isSafeInteger(findings) && findings >= 0 ? findings : null,
    finding_details: asGraphFindingDetails(raw['finding_details']),
    background: raw['background'] === true,
    last_output: graphLine(raw['last_output'], MAX_GRAPH_LAST_OUTPUT),
    task_key: boundedString(raw['task_key'], MAX_ID),
    worktree: asBoardWorktree(raw['worktree']),
    pr: asBoardPr(raw['pr']),
    todos: asGraphTodos(raw['todos']),
    session_id: boundedString(raw['session_id'], MAX_ID),
    record_id: boundedString(raw['record_id'], MAX_ID),
    spawn_id: boundedString(raw['spawn_id'], MAX_ID),
    cost: asCost(raw['cost']),
    subtree_cost: asCost(raw['subtree_cost']),
    model_costs: asModelCosts(raw['model_costs']),
  };
}

function asGraphEdge(raw: unknown): GraphEdge | null {
  if (!isRecord(raw)) return null;
  const from = boundedString(raw['from'], MAX_ID);
  const to = boundedString(raw['to'], MAX_ID);
  const kind = raw['kind'];
  if (from === null || to === null || typeof kind !== 'string' || !(GRAPH_EDGE_KINDS as readonly string[]).includes(kind)) return null;
  return { id: boundedString(raw['id'], MAX_ID) ?? `e:${from}>${to}`, from, to, kind: kind as GraphEdgeKind };
}

/** Parse each entry, dropping malformed ones and duplicate ids; `cap` marks the graph truncated. */
function graphItems<T extends { readonly id: string }>(
  raw: unknown,
  cap: number,
  parse: (entry: unknown) => T | null,
  keep: (item: T) => boolean,
): { readonly items: T[]; readonly capped: boolean } {
  if (!Array.isArray(raw)) return { items: [], capped: false };
  const items: T[] = [];
  const seen = new Set<string>();
  for (const entry of raw.slice(0, cap)) {
    const item = parse(entry);
    if (item === null || seen.has(item.id) || !keep(item)) continue;
    seen.add(item.id);
    items.push(item);
  }
  return { items, capped: raw.length > cap };
}

/**
 * `tasks graph --json`, schema 1. Never throws and drops what it cannot draw: a group with an
 * unknown kind, a node whose group is missing, an edge whose ends are missing. Groups whose
 * parent was dropped are kept as roots. Only a document without a `project_id` is refused.
 */
export function asTaskGraph(body: Record<string, unknown>): TaskGraph | string {
  const projectId = boundedString(body['project_id'], MAX_ID);
  if (projectId === null) return 'no `project_id`';
  const groups = graphItems(body['groups'], MAX_GRAPH_GROUPS, asGraphGroup, () => true);
  const groupIds = new Set(groups.items.map((group) => group.id));
  const rootedGroups = groups.items.map((group) =>
    group.parent !== null && !groupIds.has(group.parent) ? { ...group, parent: null } : group,
  );
  const nodes = graphItems(body['nodes'], MAX_GRAPH_NODES, asGraphNode, (node) => groupIds.has(node.group));
  const nodeIds = new Set(nodes.items.map((node) => node.id));
  const edges = graphItems(body['edges'], MAX_GRAPH_EDGES, asGraphEdge, (edge) => nodeIds.has(edge.from) && nodeIds.has(edge.to));
  const notices = Array.isArray(body['notices'])
    ? body['notices']
        .map((notice) => boundedString(notice, MAX_ID))
        .filter((notice): notice is string => notice !== null)
        .slice(0, MAX_GRAPH_NOTICES)
    : [];
  const schema = nonNegative(body['schema']);
  return {
    schema: schema === null ? 1 : Math.floor(schema),
    project_id: projectId,
    as_of: graphCount(body['as_of']),
    truncated: body['truncated'] === true || groups.capped || nodes.capped || edges.capped,
    notices,
    groups: rootedGroups,
    nodes: nodes.items,
    edges: edges.items,
  };
}

/** `devteam tasks graph --project <id> [--since <epoch>]`. A graph for another project is refused. */
export function taskGraph(
  context: CliContext,
  options: { readonly projectId: string; readonly sinceSeconds?: number },
): Promise<OperationResult<TaskGraph>> {
  const { projectId, sinceSeconds } = options;
  const since =
    sinceSeconds !== undefined && Number.isSafeInteger(sinceSeconds) && sinceSeconds >= 0 ? ['--since', String(sinceSeconds)] : [];
  return run(context, ['tasks', 'graph', '--project', projectId, ...since], (body) => {
    const graph = asTaskGraph(body);
    if (typeof graph === 'string') return graph;
    return graph.project_id === projectId ? graph : `a graph for project ${graph.project_id}, not ${projectId}`;
  });
}

/** Project metrics are an additive insights projection; old CLIs omit it and are handled by IPC. */
export function projectMetrics(context: CliContext, projectId: string, range?: { readonly from: string; readonly to: string }): Promise<OperationResult<ProjectMetrics>> {
  const dates = range === undefined ? [] : ['--trend-from', range.from, '--trend-to', range.to];
  return run(context, ['insights', 'report', '--project', projectId, ...dates], (body) => {
    return asProjectMetrics(body);
  });
}
