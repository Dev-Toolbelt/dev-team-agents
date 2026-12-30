/**
 * The IPC surface, and the view models that cross it.
 *
 * Type-only, so it is safe to import from the main process, the preload script and the
 * renderer alike. Nothing here imports `electron` or `node:*`.
 *
 * The surface is a fixed list of **named operations**. There is deliberately no
 * `run(command)` channel: the app's security posture is that the renderer cannot ask
 * for an arbitrary process, and a generic escape hatch would hand back exactly the
 * capability `sandbox: true` and `contextIsolation: true` were set to remove. Adding a
 * command means adding a named operation here and a handler in `main/ipc.ts`.
 */

import type { NavigationState, NavigationStateAnswer } from './navigationState.js';
import type { ProjectFolders, ProjectFoldersAnswer } from './projectFolders.js';
import type { ProjectIconAnswer, ProjectIconChoice, ProjectIcons } from './projectIcons.js';
import type { Provider } from './providers.js';
import type { FileOpenMode } from './fileKinds.js';
import type { AuthGateMode, AuthProvider } from './accountRules.js';
import type { UpdateBridge } from './update.js';
import { createTranslator, type AppLanguageChoice, type Translate, type UiLanguage } from './i18n/index.js';

export type { ProjectFolders, ProjectFoldersAnswer, AuthGateMode, AuthProvider };
export type { NavigationState, NavigationStateAnswer, ProjectIconAnswer, ProjectIconChoice, ProjectIcons };

export type ProblemKind =
  | 'usage'
  | 'environment'
  | 'conflict'
  /**
   * The command ran and reported a finding as an **error document** (exit 1 with
   * `error` rather than a payload). It has its own kind because the alternative was a
   * ternary that fell through to `'environment'`, which titled a finding "The
   * environment is not ready" — data preserved, label wrong.
   */
  | 'findings'
  /** The app refused to run something: an argv outside its allow-list, or a gated
   *  command it cannot declare for. Never a verdict about the CLI. */
  | 'refused'
  | 'contract-breach'
  | 'unavailable'
  | 'timeout';

/**
 * One operation's result. `findings` is a **success** carrying data: `devteam doctor`
 * exits 1 with a complete report, and a UI that treated that as an error would show
 * nothing on the screen whose entire purpose is to show it.
 */
export type OperationResult<T> =
  | {
      readonly ok: true;
      readonly outcome: 'success' | 'findings';
      readonly data: T;
      readonly command: string;
      readonly durationMs: number;
      /**
       * What the command wrote to **stderr while succeeding**, when it wrote anything.
       *
       * Not diagnostics for a log: the CLI uses stderr to tell the user something the
       * payload does not carry. `devteam bind` in a directory that is not a git repository
       * exits 0 with a complete document and says on stderr that the bind artifacts were
       * added to no ignore file — which means they can be committed by accident, and the
       * JSON has no field for it. Without this the app would render a clean success and
       * drop the one sentence the user needed.
       *
       * Absent when stderr was empty, so a UI can test for it rather than for `''`.
       */
      readonly notice?: string;
    }
  | {
      readonly ok: false;
      readonly kind: ProblemKind;
      readonly message: string;
      readonly hint?: string;
      /**
       * `details.reason` from the CLI's error document, when it gave one — a machine-readable
       * cause that tells two refusals with the same exit code apart. `skills install` answers
       * exit 4 both for "a skill of that name exists" (`exists`, which `--replace` resolves)
       * and for "that skill is managed by dev-team-agents" (`managed`, which nothing does).
       */
      readonly reason?: string;
      /** The rest of the error document's `details`, when it had any (e.g. `cause`, `volumes`). */
      readonly details?: Readonly<Record<string, unknown>>;
      readonly exitCode: number | null;
      readonly command: string;
      readonly durationMs: number;
    };

// ── resolution ────────────────────────────────────────────────────────────────

/**
 * Which step of the resolution order produced a candidate. `homebrew` and `winget` are
 * the same step — "a known per-platform channel location" — kept apart because the badge
 * that names it should say which channel rather than "a known location". `installer` is
 * step 4: the devteam installers' own directory (ADR-0028).
 */
export type CliSource = 'configured' | 'path' | 'homebrew' | 'winget' | 'installer';

export interface CliIdentity {
  readonly path: string;
  readonly source: CliSource;
  readonly sourceDetail: string;
  readonly storeVersion: string | null;
  readonly cliVersion: string | null;
  readonly jsonContract: number | null;
  readonly minAppVersion: string | null;
  readonly storeSchemas: Readonly<Record<string, number>>;
}

export interface RejectedCli {
  readonly path: string;
  readonly source: CliSource;
  readonly reason: string;
}

/** One resolution step's tally — see `resolve.ts`'s `SearchedLocation`. */
export interface SearchedLocation {
  readonly source: CliSource;
  readonly label: string;
  readonly count: number;
}

export type CliResolution =
  | { readonly found: true; readonly cli: CliIdentity; readonly rejected: readonly RejectedCli[] }
  | {
      readonly found: false;
      readonly rejected: readonly RejectedCli[];
      readonly searchedCount: number;
      /**
       * `searched`, grouped by resolution step (configured path, PATH, this platform's
       * channel location). ADR-0015 § 5 says the screen "shows which locations it
       * tried"; a bare count does not name them, and dozens of individual `PATH`
       * entries with nothing there would drown a report that listed every one.
       */
      readonly searchedBySource: readonly SearchedLocation[];
      readonly remedy: readonly string[];
    };

// ── the compat handshake ──────────────────────────────────────────────────────

export interface UnsupportedShape {
  readonly store: number;
  readonly client: number | null;
}

export type HandshakeView =
  | {
      readonly state: 'answered';
      readonly mayWrite: boolean;
      readonly jsonContract: number | null;
      readonly minAppVersion: string | null;
      readonly storeSchemas: Readonly<Record<string, number>>;
      readonly clientSchemas: Readonly<Record<string, number>>;
      readonly unsupported: Readonly<Record<string, UnsupportedShape>>;
      readonly summary: string;
    }
  | { readonly state: 'unknown'; readonly summary: string; readonly detail: string };

// ── screen payloads ──────────────────────────────────────────────────────────

/** `list --json` → `projects[]`. Keys pinned by `AppFacingKeySetContractTest`. */
export interface ProjectRecord {
  readonly project_id: string;
  readonly path: string;
  readonly providers: readonly string[];
  readonly mode: string | null;
  readonly pin: string | null;
  readonly resolves_to: string | null;
  /**
   * Whether the project's directory is still there — **`null` when the CLI did not say**.
   *
   * Three states, not two. `=== true` collapsed an absent or non-boolean key into
   * `false`, which the UI then rendered as a red `missing` badge beside a path that
   * exists: a missing key became an affirmative false claim. ADR-0015's own unmitigated
   * risk is "a bound project shown unbound leads the user to a destructive action in the
   * terminal", and this is that shape. Silence is reported as silence.
   */
  readonly path_exists: boolean | null;
  /**
   * The project's memory layout and whether `devteam upgrade` has anything to move —
   * **`null` when the CLI did not say** (an older CLI, a missing or unreadable
   * `project.json`). Only an affirmative `false` disables Upgrade; silence keeps it.
   */
  readonly layout: number | null;
  readonly upgrade_available: boolean | null;
  /**
   * Resolved values from `list --json`, most of which the Projects table shows as badges.
   * Absent entirely on a CLI that predates the field, and each key is `null` when the CLI
   * could not resolve it — either way the UI renders a neutral dash, never "Off". Silence is
   * silence, as with `path_exists`.
   *
   * `auto_update` is kept so the row mirrors the CLI's shape, and is read, but the table has
   * no column for it: the key does nothing in a bound project (ADR-0071).
   *
   * `suppress_notifications` is `true`/`false` or the list of muted notification types;
   * suppressing is the *negative* reading, so `true` is "Off" and `false` or `[]` is "On".
   */
  readonly preferences?: {
    readonly auto_update: boolean | null;
    readonly worktree_active: boolean | null;
    readonly suppress_notifications: boolean | readonly string[] | null;
  };
}

export interface ProjectList {
  readonly current: string | null;
  readonly projects: readonly ProjectRecord[];
}

export interface CatalogCounts {
  readonly agents: number;
  readonly skills: number;
  readonly commands: number;
}

export interface CatalogSummary {
  readonly version: string | null;
  readonly project_id: string | null;
  readonly counts: CatalogCounts;
  readonly malformed: CatalogCounts;
}

export type CatalogKind = 'agents' | 'skills' | 'commands';

/** The union of the three record shapes; `tier`/`model`/`category` are kind-specific. */
export interface CatalogEntry {
  readonly name: string;
  readonly description: string | null;
  readonly path: string | null;
  readonly version: string | null;
  readonly tier?: string | null;
  readonly model?: string | null;
  readonly category?: string | null;
  /** ADR-0030 section 5: one of the five commands a new user is shown. Absent means not featured. */
  readonly featured?: boolean;
  /** Commands suggested after this one has been used (commands only). */
  readonly related?: readonly string[];
  /**
   * `catalog.py` → `_malformed()`: the file was found and could not be read as its kind.
   * Its `name` is a best-effort fallback from the path, and `error` says why. Carried
   * because the summary's `malformed` counts say *how many* and only the per-kind rows
   * can say *which* — a count with no row is a number the user cannot act on.
   */
  readonly malformed?: boolean;
  readonly error?: string | null;
}

export interface CatalogListing {
  readonly kind: CatalogKind;
  readonly version: string | null;
  readonly project_id: string | null;
  readonly count: number;
  readonly entries: readonly CatalogEntry[];
}

export interface CatalogDetail extends CatalogEntry {
  readonly kind: string;
  readonly body: string;
  readonly project_id: string | null;
}

export interface DoctorFinding {
  readonly level: string;
  readonly category: string;
  readonly message: string;
  readonly hint?: string;
  /** `doctor --machine`: the command that repairs this finding, or `null` when none is known. */
  readonly fix?: string | null;
  /** `doctor --machine`: whether the fix is safe to run after one click. Anything else is shown, never run. */
  readonly auto_fixable?: boolean;
}

export interface DoctorReport {
  readonly status: string;
  readonly findings: readonly DoctorFinding[];
  readonly actions: readonly string[];
}

/** `devteam update --check`: the newest release, and what this machine runs now. */
export interface UpdateCheck {
  /** The newest release's version, without the `v`. */
  readonly latest_version: string;
  /** The active core version, or `null` when none is active yet. */
  readonly current: string | null;
  /** Whether `latest_version` is newer than `current`: the update banner shows only then. */
  readonly available: boolean;
}

/** `devteam update`: what was installed and activated, and the projects that failed to sync. */
export interface UpdateReport {
  readonly version: string;
  /** Whether the archive's sha256 was checked against a published digest; `null` when the CLI did not say. */
  readonly integrityVerified: boolean | null;
  readonly synced: number;
  readonly problems: readonly { readonly project_id: string; readonly error: string }[];
}

/**
 * What a notification click asks the window to do beyond showing it (ADR-0078). Decided in
 * the main process from the notification's `code`; the renderer never names a command.
 */
export type AppIntent =
  | { readonly kind: 'update' }
  | { readonly kind: 'health-check'; readonly projectId: ProjectId };

/** An `AppIntent` read back from IPC, or `null` for anything that is not exactly one. */
export function asAppIntent(raw: unknown): AppIntent | null {
  if (typeof raw !== 'object' || raw === null) return null;
  const record = raw as Record<string, unknown>;
  if (record['kind'] === 'update') return { kind: 'update' };
  if (record['kind'] === 'health-check' && typeof record['projectId'] === 'string' && record['projectId'] !== '') {
    return { kind: 'health-check', projectId: record['projectId'] };
  }
  return null;
}

// ── write actions ────────────────────────────────────────────────────────────

/**
 * Where a mutating command's target came from.
 *
 * **Every write action names its target by `project_id`, never by path**, and the main
 * process resolves that id against the registry's own `list` answer before it builds an
 * argv. That is the whole security argument for this surface: an id the registry does not
 * know is refused in the main process, so the renderer cannot aim `unbind` at a directory
 * of its choosing. A path-taking parameter would have handed it exactly that.
 *
 * `bind` is the one command with no existing project to name, and it is handled the other
 * way round — see `DirectoryChoice`.
 */
export type ProjectId = string;

/**
 * The result of asking the OS for a directory.
 *
 * The renderer cannot type a path into `bind`. It calls `chooseProjectDirectory()`, the
 * **main process** opens the native picker, and the path the user picked is recorded in a
 * set of directories this session has offered. `bindProject` then refuses any path that is
 * not in that set.
 *
 * Two steps rather than one — a `bind()` that opened its own dialog would be safe too —
 * because the UI has to show what was chosen and let the user pick providers and a mode
 * before anything is written. The offered-set is what keeps the two-step safe: the
 * renderer is handed a path it may echo back and nothing else.
 */
export type DirectoryChoice =
  | { readonly chosen: true; readonly path: string }
  /** The user dismissed the picker. Not an error, and the UI says nothing about it. */
  | { readonly chosen: false };

export type BindProvider = Provider;
export type BindMode = 'auto' | 'link' | 'copy' | 'vendored';

/** Whether a value read from outside the app is one of the four bind modes. */
export function isBindMode(value: unknown): value is BindMode {
  return value === 'auto' || value === 'link' || value === 'copy' || value === 'vendored';
}

/** The outcome of `renameProject`. */
export type RenameProjectAnswer = { readonly ok: true } | { readonly ok: false; readonly message: string };

/** Longest name `renameProject` accepts. */
export const PROJECT_NAME_MAX_LENGTH = 120;

/**
 * Why `name` cannot be a project's name, or `null` when it can. Shared so the renderer
 * disables Save on exactly the condition the main process would refuse.
 */
export function projectNameProblem(name: string, t: Translate = createTranslator('en')): string | null {
  const trimmed = name.trim();
  if (trimmed === '') return t('projects.name.empty');
  if (trimmed.length > PROJECT_NAME_MAX_LENGTH) return t('projects.name.tooLong', { max: PROJECT_NAME_MAX_LENGTH });
  // eslint-disable-next-line no-control-regex
  if (/[\u0000-\u001f\u007f-\u009f]/.test(trimmed)) return t('projects.name.controlCharacters');
  return null;
}

/**
 * What `bind` is asked to do. `path` must be one the main process offered through
 * `chooseProjectDirectory`; every other field is optional and omitted rather than
 * defaulted here, so the CLI's own defaults stay the single source of truth.
 */
export interface BindRequest {
  readonly path: string;
  readonly providers?: readonly BindProvider[];
  readonly mode?: BindMode;
  readonly pin?: string | null;
  /**
   * A human name for this project — **the app's own record, never the CLI's.**
   *
   * `devteam bind` has no `--name`, and `project.json` has no `name` field: the
   * framework identifies a project by `project_id`, a UUID chosen so identity survives a
   * re-clone, a move and a machine change. This never reaches the CLI's argv; the main
   * process stores it after a successful bind and it is read back through
   * `projectNames()`. It can be changed later with `renameProject`.
   *
   * The consequence is worth stating rather than discovering: a name set here lives in
   * this app's `settings.json` on this machine only. It does not travel with the
   * project, another client does not see it, and clearing the app's data loses it.
   * Making it portable means adding a field to the committed `project.json` and a flag
   * to `bind` — a change to the framework's public surface, which a UI affordance is not
   * on its own a reason to make.
   */
  readonly name?: string;
}

/**
 * `bind --json` and single-project `sync --json`, which answer with the same document —
 * `sync` adds `worktrees`, which is why it is optional here rather than two near-identical
 * interfaces. Keys observed against the real CLI at store version 2.48.0 and pinned by
 * `app/test/real-cli.test.ts`.
 */
export interface BindReport {
  readonly path: string;
  readonly project_id: string;
  readonly version: string;
  readonly mode: string;
  readonly providers: readonly string[];
  readonly artifacts: number;
  readonly identity_created: boolean;
  readonly gitignore: string;
  readonly git_exclude: string;
  readonly pin: string | null;
  readonly fallback_reason: string | null;
  readonly retired: readonly unknown[];
  /**
   * Files the CLI merged into the project's own committed config. It prints "commit these
   * yourself", and the UI has to repeat that: a bind that silently leaves a dirty working
   * tree is a bind the user discovers from `git status` days later.
   */
  readonly merged_project_files: readonly string[];
  /** Bind artifacts git still tracks; ignoring them has no effect until they are untracked. Absent from an older CLI. */
  readonly tracked_artifacts?: readonly string[];
  readonly pruned?: { readonly unlinked: readonly string[]; readonly quarantined: readonly unknown[] };
  readonly worktrees?: readonly unknown[];
  /**
   * What `bind`/`sync` adopted from a v2 `user-data/preferences.json`. Absent from a CLI that
   * predates the import, `null` when there was no such file.
   */
  readonly preferences_import?: PreferencesImport | null;
}

/**
 * `prefs.import_legacy` in the CLI: the v2 file's keys, sorted by what happened to them. The
 * file is moved to the store's quarantine only once every imported key has been read back.
 */
export interface PreferencesImport {
  readonly source: string;
  readonly imported: readonly string[];
  readonly unchanged: readonly string[];
  /** The project layer already held a different value, and kept it. */
  readonly conflicts: readonly string[];
  readonly ignored: readonly { readonly key: string; readonly reason: string }[];
  readonly quarantined: string | null;
  /** Why the file was left in place, when it was. */
  readonly problem: string | null;
}

/** `sync --all --json`. One entry per project, plus the ones that failed. */
export interface SyncAllReport {
  readonly synced: readonly BindReport[];
  readonly problems: readonly unknown[];
}

/**
 * `unbind --json`. `unlinked` is long — 159 entries on a claude-only bind — and the UI
 * shows its length rather than the list; `quarantined` is the one the user must read,
 * because it names where their files went.
 */
export interface UnbindReport {
  readonly path: string;
  readonly project_id: string;
  readonly unlinked: readonly string[];
  readonly quarantined: readonly { readonly to?: string }[];
  readonly kept: readonly string[];
  readonly problems: readonly unknown[];
}

/** `pin <version> --json` and `pin --release --json`. */
export interface PinReport {
  readonly project_id: string;
  readonly path: string;
  readonly pin: string | null;
}

/**
 * `upgrade --json` without `--apply`: reads only, and says so in its own first line.
 *
 * The preview is not a courtesy. `upgrade` moves a project's memory into the store and
 * quarantines what it moved; the plan is the only place the user can see `collisions` and
 * `git_tracked` before any of it happens, and the UI refuses to offer `--apply` until the
 * plan has been fetched.
 */
export interface UpgradePlan {
  readonly path: string;
  readonly project_id: string;
  readonly from_layout: number;
  readonly to_layout: number;
  readonly files: number;
  readonly source: string;
  readonly destination: string;
  readonly state_destination: string;
  readonly machine_local: readonly string[];
  readonly retained: readonly string[];
  readonly collisions: readonly string[];
  readonly git_tracked: readonly string[];
  readonly actions: readonly string[];
}

/** `upgrade --apply --json`. */
export interface UpgradeReport {
  readonly path: string;
  readonly project_id: string;
  readonly from_layout: number;
  readonly to_layout: number;
  readonly copied: number;
  readonly retained: readonly string[];
  readonly destination: string;
  readonly state_destination: string;
  readonly quarantined: string | null;
  readonly state_pointer: string;
  readonly memory_pointer: string;
  readonly git_tracked: readonly string[];
}

/**
 * A v2 install converted to a bind, from the bind dialog (`devteam migrate`).
 *
 * The same provenance as `BindRequest` — the path must be one the main process handed
 * back through the directory picker — and the same options, minus `pin`. `name` is the
 * app's own record, stored after a successful apply exactly as for a bind.
 */
export type MigrateRequest = Omit<BindRequest, 'pin'>;

/** A move the migration makes inside the project: memory, kept rather than quarantined. */
export interface MigrationMove {
  readonly from: string;
  readonly to: string;
}

/**
 * `migrate --json` without `--apply`: what converting the v2 install would do.
 *
 * `layout` names the v2 shape — `root` (vendored at `.dev-team-agents/`) or `pre-root`
 * (at `.claude/dev-team-agents/`, before v2.1.0). The bind dialog fetches this as soon as
 * a directory is chosen: a plan means "this is a v2 install"; exit 2 means it is not, and
 * the ordinary bind applies.
 */
export interface MigrationPlan {
  readonly path: string;
  readonly layout: string;
  readonly install_dir: string;
  readonly providers: readonly string[];
  readonly mode: string;
  readonly actions: readonly string[];
  readonly adopts_identity: boolean;
  readonly memory_moves: readonly MigrationMove[];
  readonly context_paths_added: readonly string[];
  readonly git_tracked: readonly string[];
  readonly git_tracked_artifacts: readonly string[];
  readonly preserved: readonly string[];
}

/**
 * `migrate --apply --untrack --json`. `untracked` is what left git's index (the files stay
 * on disk, nothing is committed); `untrack_problem` says why nothing did, when that is
 * the case — the migration itself still succeeded.
 */
export interface MigrationReport {
  readonly path: string;
  readonly layout: string;
  readonly project_id: string;
  readonly version: string;
  readonly mode: string;
  readonly providers: readonly string[];
  readonly adopted_identity: boolean;
  readonly memory_moved: readonly MigrationMove[];
  readonly context_paths_added: readonly string[];
  readonly quarantined: readonly MigrationMove[];
  readonly quarantine_dir: string | null;
  readonly retired_links: readonly string[];
  readonly git_tracked: readonly string[];
  readonly git_tracked_artifacts: readonly string[];
  readonly untracked: readonly string[];
  readonly untrack_problem: string | null;
  readonly unrecognised: readonly string[];
}

// ── preferences ─────────────────────────────────────────────────────────────

/** A value `prefs set` can store. Lists exist in the schema but cannot be written by the CLI. */
export type PreferenceValue = string | number | boolean | null;

/**
 * Which layer of the cascade a value came from (ADR-0008). `consent-withheld` is the CLI's
 * word for a consent key nobody opted into: the value is `false` whatever the default says.
 * Kept as `string` rather than a closed union so a layer a newer CLI adds is shown, not
 * rejected.
 */
export type PreferenceOrigin = 'defaults' | 'global' | 'project' | 'consent-withheld' | (string & {});

/** `prefs list --path <project> --json`. */
export interface ProjectPreferences {
  readonly project_id: string | null;
  readonly version: string;
  readonly values: Readonly<Record<string, unknown>>;
  readonly origin: Readonly<Record<string, PreferenceOrigin>>;
  /** Keys set in a layer that the version's defaults do not declare — shown, never edited. */
  readonly unknown: readonly string[];
}

/**
 * What the settings screen reads: the project's cascade, plus the cascade **without** the
 * project layer — the value each key would fall back to if its project value were removed.
 * `inherited` is `null` when it could not be read; the screen then cannot say what a reset
 * leads to and says so.
 */
export interface ProjectPreferencesView extends ProjectPreferences {
  readonly inherited: Readonly<Record<string, unknown>> | null;
}

/** `prefs set --json` / `prefs unset --json`. */
export interface PreferenceWrite {
  readonly key: string;
  readonly scope: string;
  readonly removed?: boolean;
}

/** One pending edit. `unset` drops the key from the project layer so the one below applies. */
export type PreferenceChange =
  | { readonly key: string; readonly action: 'set'; readonly value: PreferenceValue }
  | { readonly key: string; readonly action: 'unset' };

/**
 * The outcome of applying a batch of changes, **in order, stopping at the first failure**.
 * `applied` is what was actually written, so a partial save is stated rather than hidden.
 */
export interface PreferenceUpdateReport {
  readonly applied: readonly PreferenceChange[];
  readonly failed: {
    readonly change: PreferenceChange;
    readonly problem: Extract<OperationResult<never>, { ok: false }>;
  } | null;
}

// ── plugins ──────────────────────────────────────────────────────────────────

/**
 * What a plugin's config field holds. `string_list` is the only structured one; the CLI takes
 * it as a JSON array string, which `shared/pluginRules.ts` builds.
 */
export type PluginConfigValue = string | number | boolean | readonly string[];

/** The field types ADR-0019 § 1 defines. A type a newer CLI adds is carried as a plain string. */
export type PluginConfigType = 'boolean' | 'string' | 'integer' | 'string_list' | 'enum' | (string & {});

/** One entry of a manifest's `config`, as `plugin list` returns it. */
export interface PluginConfigField {
  readonly key: string;
  readonly type: PluginConfigType;
  readonly label: string;
  readonly help: string | null;
  readonly required: boolean;
  readonly default: unknown;
  readonly placeholder: string | null;
  /** `enum` only. */
  readonly options: readonly { readonly value: string; readonly label: string }[];
  /** `integer` only; `null` when the manifest sets no bound. */
  readonly min: number | null;
  readonly max: number | null;
  /**
   * `string` / `string_list` only. When set the value is chosen with the OS picker rather
   * than typed; `null` when the manifest declares none (or a CLI that predates the key).
   */
  readonly picker: PluginFieldPicker | null;
}

/** What a picker chooses. Anything else a newer CLI sends is dropped, the field stays free text. */
export type PluginFieldPicker = 'directory' | 'file';

export interface PluginRequirement {
  readonly binary: string;
  readonly found: boolean;
  readonly install_hint: string | null;
  /** Pinned tool name when this declared requirement can be installed by devteam. */
  readonly managed_tool?: string | null;
}

export type PluginActionOutput = 'config' | 'json' | 'log' | (string & {});

export interface PluginAction {
  readonly id: string;
  readonly label: string;
  readonly help: string | null;
  readonly output: PluginActionOutput;
  readonly requires_enabled: boolean;
  readonly writes: boolean;
  /** Not in ADR-0019's `PluginView` shape; read when the CLI sends it, so a long action gets its full budget. */
  readonly timeout_seconds: number | null;
}

/** How a status fact's value should read; absent (`null`) on a CLI that predates it. */
export type PluginFactTone = 'positive' | 'warning' | 'neutral';

export interface PluginStatusFact {
  readonly label: string;
  readonly value: string;
  readonly tone: PluginFactTone | null;
}

export interface PluginStatus {
  readonly summary: string;
  readonly facts: readonly PluginStatusFact[];
}

/** `plugin list` → `plugins[]`, and `plugin show`. */
export interface PluginView {
  readonly name: string;
  readonly title: string;
  readonly description: string;
  readonly homepage: string | null;
  /** Manifest scope. Older cores omit it, which preserves ADR-0019's project default. */
  readonly scope?: 'project' | 'global' | (string & {});
  /** Optional manifest catalog metadata. Older cores omit these fields. */
  readonly category?: { readonly id: string; readonly label: string } | null;
  readonly tags?: readonly string[];
  readonly links?: readonly { readonly kind: 'repository' | 'documentation' | 'reference'; readonly label: string; readonly url: string }[];
  readonly compatibility?: readonly { readonly provider: Provider; readonly mode: 'native' | 'mcp' | 'instructions'; readonly note: string }[];
  readonly install?: { readonly tool: string; readonly label: string; readonly help: string } | null;
  readonly enabled: boolean;
  readonly source: 'settings' | 'legacy' | 'none' | (string & {});
  readonly settings_file: string;
  readonly requirements: readonly PluginRequirement[];
  readonly ready: boolean;
  readonly configured: boolean;
  readonly config_fields: readonly PluginConfigField[];
  readonly config: Readonly<Record<string, unknown>>;
  readonly unknown_config: readonly string[];
  readonly actions: readonly PluginAction[];
  readonly hooks: readonly string[];
  readonly status: PluginStatus | null;
}

/** A provider configuration file the CLI could not finish; `error` is its own reason, shown as received. */
export interface PluginConfigProblem {
  readonly file: string;
  readonly error: string;
}

export interface PluginConfigOutcome {
  readonly problems: readonly PluginConfigProblem[];
}

export interface PluginInstallReport {
  readonly plugin: PluginView;
  readonly installation: ToolsReport;
  /** MCP server configuration (ADR-0075). Absent from older cores and from `plugin global install`. */
  readonly mcp?: PluginConfigOutcome;
  /** `CLAUDE.md` / `AGENTS.md` instruction blocks (ADR-0083). Absent like `mcp`. */
  readonly instructions?: PluginConfigOutcome;
}

/** `pickProjectPath`: dismissed, chosen (relative POSIX path), or refused with a reason. */
export type ProjectPathPick =
  | { readonly picked: true; readonly path: string }
  | { readonly picked: false; readonly refused?: undefined }
  | { readonly picked: false; readonly refused: string };

/** `plugin list --json`. */
export interface PluginList {
  readonly project_id: string | null;
  readonly plugins: readonly PluginView[];
  /** Plugin directories whose manifest the CLI rejected and skipped. Absent from the payload → empty. */
  readonly invalid: readonly InvalidPlugin[];
}

/** `plugin global list --json`. */
export interface GlobalPluginList extends PluginList {
  readonly scope: 'global';
  /** Older project-local settings detected without being migrated or widened. */
  readonly legacy_project_settings: number;
}

export interface PluginReconciliation {
  readonly applied: readonly { readonly project_id: string; readonly path: string; readonly plugins: readonly string[] }[];
  readonly unsupported: readonly { readonly project_id: string; readonly path: string; readonly reason: string }[];
  readonly failed: readonly { readonly project_id: string; readonly path: string; readonly error: string }[];
}

export interface InvalidPlugin {
  readonly name_or_dir: string;
  readonly problem: string;
}

/** `plugin enable --json` and `plugin disable --json`; `seeded` is always `false` for a disable. */
export interface PluginToggleReport {
  readonly plugin: PluginView;
  readonly changed: boolean;
  readonly seeded: boolean;
}

/** `plugin global enable/disable --json`. */
export interface GlobalPluginToggleReport extends PluginToggleReport {
  readonly reconciliation: PluginReconciliation | null;
}

/** `plugin config set --json` and `plugin config unset --json`. */
export interface PluginConfigWrite {
  readonly reconciliation?: PluginReconciliation;
  readonly plugin: PluginView;
  readonly key: string;
  readonly removed?: boolean;
}

/** `plugin run --json`. A script that exits non-zero is `ok: false` here, not a CLI error. */
export interface PluginRunResult {
  readonly plugin: string;
  readonly action: string;
  readonly ok: boolean;
  readonly exit_code: number;
  readonly duration_ms: number;
  readonly output: Readonly<Record<string, unknown>> | null;
  readonly log_tail: string;
}

/** One pending edit of a plugin's config. `unset` drops the key so the manifest default applies. */
export type PluginConfigChange =
  | { readonly key: string; readonly action: 'set'; readonly value: PluginConfigValue }
  | { readonly key: string; readonly action: 'unset' };

/** Like `PreferenceUpdateReport`: applied in order, stopped at the first failure. */
export interface PluginConfigUpdateReport {
  readonly applied: readonly PluginConfigChange[];
  readonly failed: {
    readonly change: PluginConfigChange;
    readonly problem: Extract<OperationResult<never>, { ok: false }>;
  } | null;
  /** Present for global edits after the CLI reconciles bound projects. */
  readonly reconciliation?: PluginReconciliation | null;
}

// ── integrations ─────────────────────────────────────────────────────────────

export type IntegrationFieldScope = 'account' | 'project';
export type IntegrationFieldType = 'string' | 'enum' | (string & {});
export type IntegrationStatusState =
  | 'not_connected'
  | 'connected'
  | 'invalid_token'
  | 'rate_limited'
  | 'unreachable'
  | 'unknown'
  | (string & {});
export type IntegrationFactTone = 'positive' | 'warning' | 'neutral';

/** One field an integration declares; `scope` decides where a write lands (account store or project binding). */
export interface IntegrationField {
  readonly key: string;
  readonly scope: IntegrationFieldScope;
  readonly type: IntegrationFieldType;
  readonly label: string;
  readonly help: string | null;
  readonly required: boolean;
  readonly default: string | null;
  readonly placeholder: string | null;
  /** Present for `type: "enum"`; empty otherwise. */
  readonly options: readonly { readonly value: string; readonly label: string }[];
  /** Name of a `resources` kind that can fill this field (a picker), or `null`. */
  readonly resource: string | null;
  readonly visible_when: { readonly key: string; readonly equals: string } | null;
  /**
   * The stored token is bound to this field's origin: changing it leaves the token stale, so
   * a save that changes it must carry a new token. `false` from a CLI that predates the key.
   */
  readonly binds_token: boolean;
  /** This project field asks the CLI to prepare the local checkout before persisting it; absent means `false`. */
  readonly prepare?: boolean;
}

export interface IntegrationFact {
  readonly label: string;
  readonly value: string;
  readonly tone: IntegrationFactTone | null;
}

/** The last test result of one integration; `checked_at` is `null` while it was never tested. */
export interface IntegrationStatus {
  readonly state: IntegrationStatusState;
  readonly checked_at: string | null;
  readonly summary: string;
  readonly facts: readonly IntegrationFact[];
}

/** Alias kept for callers that name the state rather than the record. */
export type IntegrationState = IntegrationStatusState;

/** `integration list`'s `integrations[]`, and `integration show`. The token value is never part of it. */
export interface IntegrationView {
  readonly name: string;
  readonly title: string;
  readonly description: string;
  readonly homepage: string | null;
  readonly auth: {
    readonly kind: string;
    readonly label: string;
    readonly help: string | null;
    readonly has_token: boolean;
    /** A token is stored but the account's base URL origin changed since; it must be re-entered. */
    readonly stale: boolean;
    readonly backend: string | null;
  };
  readonly fields: readonly IntegrationField[];
  readonly account: Readonly<Record<string, string>>;
  /** `null` when no bound project was resolved. */
  readonly project: Readonly<Record<string, string>> | null;
  /** Why the committed project binding could not be read (it then reads as unset), or `null`. */
  readonly project_problem: string | null;
  /** Values inferred without the user (e.g. a repository from `git remote`). Empty when none. */
  readonly detected: Readonly<Record<string, string>>;
  readonly connected: boolean;
  readonly project_configured: boolean;
  readonly status: IntegrationStatus;
}

/** `test` inside a connect/test report. */
export interface IntegrationTestResult {
  readonly ok: boolean;
  readonly state: IntegrationStatusState;
  readonly summary: string;
  readonly facts: readonly IntegrationFact[];
  readonly checked_at: string | null;
}

/** `integration list --json`. */
export interface IntegrationList {
  readonly project_id: string | null;
  readonly integrations: readonly IntegrationView[];
}

/** `integration connect --json`. */
export interface IntegrationConnectReport {
  readonly integration: IntegrationView;
  readonly test: IntegrationTestResult;
  /** Set when the new token went to the unencrypted fallback store; `null` otherwise. */
  readonly warning: string | null;
}

/** `integration test --json`. A failed test is `test.ok: false`, not an error. */
export interface IntegrationTestReport {
  readonly integration: IntegrationView;
  readonly test: IntegrationTestResult;
  /** Only `connect` sets it; always `null` for `test`. */
  readonly warning: string | null;
}

/** `integration disconnect --json`. */
export interface IntegrationDisconnectReport {
  readonly integration: IntegrationView;
  readonly changed: boolean;
}

/** `integration config set --json` and `integration config unset --json`. */
export interface IntegrationConfigWrite {
  readonly integration: IntegrationView;
  readonly key: string;
  readonly removed?: boolean;
}

/** One bounded step the CLI completed while preparing a project integration value. */
export interface IntegrationPreparationPhase {
  readonly id: string;
  readonly status: 'done' | 'skipped';
  readonly message: string;
}

/** The local Git state established by `integration prepare`. */
export interface IntegrationPreparation {
  readonly repository: string;
  readonly default_branch: string | null;
  readonly active_branch: string | null;
  readonly phases: readonly IntegrationPreparationPhase[];
}

/** `integration prepare --json`. */
export interface IntegrationPrepareReport {
  readonly integration: IntegrationView;
  readonly preparation: IntegrationPreparation;
}

/** `integration resources --json`. */
export interface IntegrationResources {
  /** `kind` is set where the listing tells its items apart (GitHub `owners`: `user` or `organization`). */
  readonly items: readonly { readonly value: string; readonly label: string; readonly kind?: string }[];
  readonly truncated: boolean;
}

// ── local credentials file (ADR-0024) ────────────────────────────────────────

/** A secret leaf in `CredentialsLocalView.data`: the value is never sent, only whether one is stored. */
export interface CredentialsSecretLeaf {
  readonly secret: true;
  readonly set: boolean;
}

/** Where a parse failure sits in the file on disk (1-based, as the CLI reports it). */
export interface CredentialsLocalParseError {
  readonly message: string;
  readonly line: number | null;
  readonly column: number | null;
}

/** `cred local show`, `cred local init` and `cred local patch`: one view of the file. */
export interface CredentialsLocalView {
  readonly path: string;
  readonly exists: boolean;
  readonly valid: boolean;
  readonly error: CredentialsLocalParseError | null;
  /** A machine-keyed token of the raw bytes, `null` when the file does not exist. Pass it back as `expectHash`. */
  readonly hash: string | null;
  /**
   * The parsed file, free-form. A value listed in its object's `$secrets`, or one whose name or
   * content looks secret, is replaced by a `CredentialsSecretLeaf`; `null` unless `valid`.
   */
  readonly data: Readonly<Record<string, unknown>> | null;
}

/** What `cred local show` puts in place of a hidden value. `marked`: listed in `$secrets`, not just secret-looking. */
export interface CredentialsSecretLeaf {
  readonly secret: true;
  readonly set: boolean;
  readonly marked: boolean;
  /**
   * Where the value lives (ADR-0053): a backend name (`keychain`, `dpapi`, `insecure`), `op` or
   * `bw` for a password-manager reference, `invalid` for a malformed `$ref`, `null` for a
   * plaintext value in the file. Absent from a CLI that predates ADR-0053, which the screen
   * reads as "unknown", never as plaintext.
   */
  readonly stored?: string | null;
}

/** `stored` of a leaf the working copy shows for a `set-secret` not saved yet. */
export const CREDENTIALS_STORED_PENDING = 'pending';

/** The reserved keys of the local credentials file (ADR-0024); every other key is the user's own. */
export const CREDENTIALS_SECRETS_KEY = '$secrets';
export const CREDENTIALS_PRODUCTION_KEY = '$production';

/**
 * One edit for `cred local patch`; pointers are RFC 6901. `set` needs `value`; `move` needs `from`
 * and refuses an existing destination, so a hidden value can be renamed without the app holding it.
 */
export type CredentialsPatchOp =
  | { readonly op: 'set'; readonly pointer: string; readonly value: unknown }
  /** ADR-0053: the CLI moves `value` into the OS secret store and writes a `{"$ref"}` leaf in its place. */
  | { readonly op: 'set-secret'; readonly pointer: string; readonly value: string }
  | { readonly op: 'unset'; readonly pointer: string }
  | { readonly op: 'move'; readonly from: string; readonly pointer: string }
  /** Duplicates a group under a new key of an object; each secret the CLI stored for it gets its own new reference. */
  | { readonly op: 'copy'; readonly from: string; readonly pointer: string }
  /** Moves `pointer` right before its sibling `before`, or to the end of its parent when `null`. */
  | { readonly op: 'reorder'; readonly pointer: string; readonly before: string | null };

/** `details.reason` of a `patch` refused because a plaintext secret was set inside `$production` (ADR-0053 § 4). */
export const CREDENTIALS_PLAINTEXT_IN_PRODUCTION = 'plaintext-in-production';
/** `details.reason` of a `set-secret` refused because only the `insecure` backend exists, inside `$production` (§ 6). */
export const CREDENTIALS_INSECURE_IN_PRODUCTION = 'insecure-backend-in-production';

/** One plaintext secret `cred local secure` found (ADR-0053 § 5). The value is never part of it. */
export interface CredentialsPlaintextSecret {
  readonly pointer: string;
  readonly production: boolean;
}

/** `cred local secure`: what it found, or, with `--apply`, what it moved. */
export interface CredentialsSecureReport {
  readonly path: string;
  readonly secrets: readonly CredentialsPlaintextSecret[];
  /** The file's hash, in a listing and after `--apply` alike; never null. */
  readonly hash: string;
}

/** Most pointers one `credentialsLocalSecureApply` may name; a larger listing is secured in rounds. */
export const CREDENTIALS_MAX_SECURE_POINTERS = 256;
/** The most bytes (UTF-8) a secret value may hold: the keychain cap (ADR-0010). */
export const CREDENTIALS_MAX_SECRET_BYTES = 3072;

/** How long a copied secret stays on the clipboard before the app clears it (ADR-0046). */
export const CREDENTIALS_CLIPBOARD_CLEAR_SECONDS = 30;

/** `credentialsLocalCopySecret`: the value went to the clipboard; the renderer never receives it. */
export interface CredentialsSecretCopied {
  readonly clearsInSeconds: number;
}

/** `reason` on a refused `credentialsLocalPatch` when the file changed since it was read (exit 4). */
export const CREDENTIALS_HASH_CONFLICT = 'hash-conflict';
/** `reason` on a refused `credentialsLocalInit` when the file already exists (exit 4). */
export const CREDENTIALS_ALREADY_EXISTS = 'exists';
/** `reason` on a failed `credentialsLocalPatch` when the CLI exited 0 but its answer was unreadable: the save happened. */
export const CREDENTIALS_SAVED_UNREADABLE = 'saved-unreadable';

// ── the bridge ───────────────────────────────────────────────────────────────

/** Static facts about the build, so the UI can be honest about what it is. */
export interface BuildInfo {
  readonly appVersion: string;
  readonly electronVersion: string;
  readonly packaged: boolean;
  /**
   * False in every build this repository can currently produce. No Apple Developer ID
   * exists (ADR-0011's amendment: the app is "blocked on signing credentials the
   * repository owner holds"), so the UI states the unsigned state rather than letting a
   * `.dmg` look shippable.
   */
  readonly codeSigned: boolean;
  /**
   * Whether this build exposes any write action at all.
   *
   * It used to be the literal type `true`, and the field was named for the claim rather
   * than the question — so the type system itself would have had to be edited to admit a
   * write action, which is exactly what happened. It is now a boolean, and it is `false`
   * in this build: the project lifecycle (bind, unbind, sync, pin, upgrade) is reachable
   * from the UI. Kept rather than deleted, because a build that offers nothing but reads
   * is a state the UI should still be able to state plainly.
   */
  readonly hasWriteActions: boolean;
  /**
   * Commands the app runs that the framework classifies as **mutating**. Surfaced so
   * "read-only" is not a claim the UI makes that the classification tables contradict —
   * and now, with write actions wired, so the About surface can enumerate exactly what
   * this build can change without anyone reading `operations.ts` to find out.
   */
  readonly mutatingCommandsRun: readonly string[];
}

// ── the app's own preconditions ───────────────────────────────────────────────

/**
 * Whether the schema declaration file behind `DEVTEAM_CLIENT_SCHEMAS` could be written.
 *
 * ADR-0014's gate binds a client that declares; a client that declares nothing runs
 * **ungated**. So a failed write is not a cosmetic problem — it silently removes the
 * protection the app opted into, and it is reachable from a read-only `userData` volume
 * rather than only from a refactor. It therefore has a state the UI reads, and the app
 * withholds its one mutating command while that state is `failed`.
 */
export type DeclarationState =
  | { readonly state: 'written'; readonly path: string }
  | { readonly state: 'failed'; readonly path: string; readonly detail: string };

/** The app's own preconditions, each one visible rather than silently degraded. */
export interface EnvironmentReport {
  readonly declaration: DeclarationState;
  readonly settings: {
    readonly path: string;
    /** Set when the file exists and could not be used; the CLI search then ran without it. */
    readonly problem: string | null;
    readonly cliPathConfigured: boolean;
  };
  /**
   * The directory every invocation is given, as `cwd` and — where the command takes one —
   * as an explicit `--path`. Never inherited: the child's cwd used to be the main
   * process's, so `catalog` answered with a different `project_id` depending on where the
   * app was launched from.
   */
  readonly workingDirectory: string;
  /**
   * Commands the app is refusing right now, and why. Empty in the ordinary case.
   *
   * **`command` is the CLI's own subcommand words, space-joined** — `bind`, `unbind`,
   * `sync`, `pin`, `upgrade`, `doctor`, and `store gc` for a two-word leaf. Not a channel
   * name, not a UI label, not a prefixed identifier. Pinned here because it is the one
   * field both sides of this contract have to agree on without a type to enforce it: the
   * renderer decides whether an action is available by matching this string against the
   * command that action would run, and a mismatch silently re-enables a withheld button.
   * `BuildInfo.mutatingCommandsRun` uses the same spelling for the same reason.
   */
  readonly withheld: readonly { readonly command: string; readonly reason: string }[];
}

// ── global skills ─────────────────────────────────────────────────────────────

/** The providers whose user-level skill directories `devteam skills` manages. */
export type SkillProvider = Provider;
export type SkillProviderFilter = SkillProvider | 'all';

/**
 * One global skill directory. `id` is data, not an enum: the CLI decides which roots exist
 * (today `claude`, `agents`, `codex`, `opencode`) and this app only echoes it back to name
 * a skill's location. `path` is display text; it is never sent back to the main process.
 */
export interface SkillRoot {
  readonly id: string;
  readonly path: string;
  readonly exists: boolean;
  readonly providers: readonly string[];
  readonly install_target_for: readonly string[];
}

/** One skill found in one root. The same name in two roots is two records. */
export interface SkillRecord {
  readonly name: string;
  readonly description: string | null;
  readonly root: string;
  readonly root_path: string | null;
  readonly path: string;
  readonly providers: readonly string[];
  readonly is_symlink: boolean;
  readonly link_target: string | null;
  /** Owned by dev-team-agents itself: the CLI refuses to remove or replace it (exit 4). */
  readonly managed: boolean;
  readonly status: 'ok' | 'malformed';
  readonly error: string | null;
}

export interface SkillList {
  readonly provider: string;
  readonly roots: readonly SkillRoot[];
  readonly skills: readonly SkillRecord[];
}

/** `skills show`: the record plus what the directory holds. `body` is text, never markup. */
export interface SkillDetail extends SkillRecord {
  readonly body: string | null;
  readonly files: readonly string[];
  readonly files_truncated: boolean;
}

/**
 * Where an install's source comes from. Never a path: `pick` opens the main process's one
 * native picker (folder, `SKILL.md` or archive), and `previous` reuses what it last returned.
 */
export type SkillSourceChoice = 'pick' | 'previous';

export interface SkillInstallRequest {
  readonly source: SkillSourceChoice;
  readonly providers: readonly SkillProvider[];
  readonly replace: boolean;
  /** Symlink instead of copy. Only meaningful for a folder; refused for an archive. */
  readonly link: boolean;
}

export interface SkillInstalledTo {
  readonly root: string;
  readonly path: string;
  readonly providers: readonly string[];
  readonly replaced: boolean;
  readonly quarantined_to: string | null;
}

export interface SkillInstallReport {
  readonly name: string;
  readonly description: string | null;
  readonly source: string | null;
  readonly linked: boolean;
  /** `file`: a loose `.md` became the skill's `SKILL.md`, and nothing beside it was copied. */
  readonly source_kind: 'folder' | 'archive' | 'file';
  readonly installed: readonly SkillInstalledTo[];
  /** Other roots a target's providers also read that already hold a skill of this name. */
  readonly also_present: readonly { readonly root: string; readonly path: string }[];
}

/**
 * The answer to an install: either the user dismissed the picker (nothing ran), or the CLI
 * ran and `result` says how it went. `source` is display text for what the user picked; a
 * retry names `'previous'` rather than sending it back.
 */
export type SkillInstallAnswer =
  | { readonly picked: false }
  | { readonly picked: true; readonly source: string; readonly result: OperationResult<SkillInstallReport> };

/** A skill is named by name and root id, both of which the main process checks against `skills list`. */
export interface SkillRemoveRequest {
  readonly name: string;
  readonly root: string;
}

export interface SkillRemoveReport {
  readonly name: string;
  readonly root: string;
  readonly path: string;
  readonly providers: readonly string[];
  readonly action: 'unlinked' | 'quarantined';
  readonly quarantined_to: string | null;
  /** Where an unlinked symlink pointed — the only record of it, since a link is not quarantined. */
  readonly link_target: string | null;
}

/** What "Install the CLI" did (ADR-0028). Windows only; `unsupported` everywhere else. */
export interface CliInstallResult {
  /** `manual`: the app cannot install it here (macOS without Homebrew); `command` is what to run. */
  readonly outcome: 'installed' | 'cancelled' | 'failed' | 'checksum-mismatch' | 'no-release' | 'unsupported' | 'manual';
  readonly message: string;
  /** A command line the user can copy, when the app could not run it itself. */
  readonly command?: string;
  /** The release the installer came from, once one was chosen. */
  readonly version?: string;
}

// ── helper tools (ADR-0060) ───────────────────────────────────────────────────

/** `present`/`installed`/`skipped`/`failed` come from `tools install`; `present`/`missing` from `tools list`. */
export type ToolStatus = 'present' | 'installed' | 'skipped' | 'failed' | 'missing';

export interface ToolRecord {
  readonly name: string;
  readonly version: string | null;
  readonly purpose: string;
  readonly status: ToolStatus;
  readonly method: string | null;
  readonly path: string | null;
  /** Why a tool was skipped or failed. */
  readonly reason: string | null;
}

/** `tools install --json` and `tools list --json`. A failed tool is data here: the CLI exits 0. */
export interface ToolsReport {
  readonly bin_dir: string | null;
  readonly platform: string | null;
  /** Why nothing was attempted (`DEVTEAM_SKIP_TOOLS=1`, another install running), else `null`. */
  readonly skipped_all: string | null;
  readonly on_path: boolean | null;
  readonly tools: readonly ToolRecord[];
}

// ── first-run onboarding (ADR-0030) ──────────────────────────────────────────

export interface DetectedProvider {
  readonly name: string;
  readonly binary: string;
  readonly version: string | null;
  /** Answered `--version`. False for a broken install: listed, never suggested. */
  readonly usable: boolean;
  /** Why a tool with `usable: false` does not start. Absent from an older CLI; `unknown` is a code this app does not know. */
  readonly reason?: ProviderReason | null;
  /** Whether it can run unattended workflows on this machine. Absent from an older CLI: it can. */
  readonly headless?: boolean;
  /** Why `headless` is false. Absent from an older CLI; `unknown` is a code this app does not know. */
  readonly headless_why?: HeadlessWhy | null;
  /** A one-time setup this tool needs before workflows run, only where it applies and `headless` is true. Absent from an older CLI; `unknown` is a code this app does not know. */
  readonly headless_note?: HeadlessNote | null;
  /** The command a person runs for `headless_note`, as the CLI wrote it. Shown, never run. */
  readonly headless_note_command?: string | null;
}

export const PROVIDER_REASONS = ['unsupported-launcher', 'not-started', 'timeout', 'failed'] as const;
export type ProviderReason = (typeof PROVIDER_REASONS)[number] | 'unknown';
export const HEADLESS_WHYS = ['does-not-start', 'sandbox-unavailable', 'no-bounded-shell', 'unsupported'] as const;
export type HeadlessWhy = (typeof HEADLESS_WHYS)[number] | 'unknown';
export const HEADLESS_NOTES = ['sandbox-setup'] as const;
export type HeadlessNote = (typeof HEADLESS_NOTES)[number] | 'unknown';

export interface ProviderDetection {
  readonly installed: readonly DetectedProvider[];
  readonly in_project: readonly string[];
  readonly suggested: string | null;
}

export interface StackDetection {
  readonly primary: string | null;
  readonly all: readonly string[];
  readonly signals: readonly string[];
}

export type ProjectType = 'new' | 'unfinished' | 'maintenance';
export const PROJECT_TYPES: readonly ProjectType[] = Object.freeze(['new', 'unfinished', 'maintenance']);

export interface ProjectTypeSuggestion {
  readonly suggested: ProjectType;
  readonly confidence: 'high' | 'low';
  readonly reasons: readonly string[];
}

/** How to open a provider on the first task. Read-only is enforced by the provider's own flags. */
export interface FirstTaskLaunch {
  readonly provider: string;
  readonly argv: readonly string[];
}

export interface FirstTask {
  readonly kind: 'audit' | 'review';
  readonly target: string;
  readonly label: string;
  readonly read_only: true;
  /** `null` for a provider with no read-only mode: the app offers the command to copy and runs nothing. */
  readonly launch: FirstTaskLaunch | null;
}

export interface DetectReport {
  readonly path: string;
  readonly providers: ProviderDetection;
  readonly stack: StackDetection;
  readonly project_type: ProjectTypeSuggestion;
  readonly first_task: FirstTask | null;
}

export interface StartReport {
  readonly bound: boolean;
  readonly project_id: string;
  readonly detect: DetectReport;
  readonly featured_commands: readonly string[];
  readonly first_task: FirstTask | null;
}

/** What the first-run screen asks `devteam start` to do. `path` must be one the folder picker offered. */
export interface StartRequest {
  readonly path: string;
  readonly provider?: Provider;
  readonly type?: ProjectType;
}

export type MachineFixAnswer =
  | { readonly ran: true; readonly succeeded: boolean; readonly message: string }
  | { readonly ran: false; readonly message: string };

export type LaunchFirstTaskAnswer =
  | { readonly launched: true }
  /** Not started: the reason. The screen offers the command to copy instead. */
  | { readonly launched: false; readonly message: string };

/** The first-run flag. App-local (`settings.json`), never a framework preference. */
export interface OnboardingState {
  readonly completed: boolean;
}

// ── local Docker (ADR-0081) ───────────────────────────────────────────────────

export type DockerEngineReason = 'not_installed' | 'daemon_down' | 'permission_denied' | 'timeout';
export type DockerHealth = 'healthy' | 'unhealthy' | 'starting';

/** `engine` of every `devteam docker` body. */
export interface DockerEngine {
  readonly available: boolean;
  readonly reason: DockerEngineReason | null;
  readonly product: string | null;
  readonly context: string | null;
  readonly endpoint: string | null;
  readonly remote: boolean;
  readonly server_version: string | null;
  readonly compose_version: string | null;
}

export interface DockerPort {
  readonly host_ip: string | null;
  /** Every host IP merged into this entry, IPv4 first; `host_ip` is the first. One entry per published port. */
  readonly host_ips: readonly string[];
  readonly host_port: number;
  readonly container_port: number;
  readonly protocol: string;
  readonly all_interfaces: boolean;
  /** `http://localhost:<host_port>` for a TCP port, else `null`. Never a non-loopback host. */
  readonly url: string | null;
}

export interface DockerService {
  readonly service: string;
  readonly container: string;
  readonly state: string;
  readonly health: DockerHealth | null;
  readonly ports: readonly DockerPort[];
  readonly started_at: string | null;
  readonly uptime_seconds: number | null;
}

export interface DockerStack {
  readonly project: string;
  readonly working_dir: string;
  /** The worktree path, or `null` for this checkout's own stack. */
  readonly worktree: string | null;
  readonly isolated: boolean;
  readonly orphan: boolean;
  readonly shared_name: boolean;
  /** The compose files the stack was started from; empty when none is known (Up and Down are then disabled). */
  readonly config_files: readonly string[];
  readonly services: readonly DockerService[];
}

/** `docker status --orphans --json`. */
export interface DockerStatus {
  readonly engine: DockerEngine;
  readonly stacks: readonly DockerStack[];
  readonly orphans: readonly DockerStack[];
  /** Sanitized by the CLI; shown as given. */
  readonly warnings: readonly string[];
}

/** The slice of `docker project --json` the tab reads. */
export interface DockerProject {
  readonly has_compose: boolean;
  /**
   * Where the compose files come from (ADR-0085); `null` when the CLI predates the mapping, which is also how the app
   * knows it cannot offer one.
   */
  readonly files_source: DockerFilesSource | null;
  /** Relative paths of the mapped files (`project.json`). */
  readonly mapped_files: readonly string[];
  /** Why a mapping is unusable (`files_source === 'invalid'`); sanitized by the CLI. */
  readonly mapping_error: string | null;
  /** Relative paths of the compose files that can be mapped: the root's own files first, then those found in subfolders. */
  readonly candidates: readonly string[];
  /** Relative paths of the discovery files in use (the mapped or the root file, plus a root override or worktree file); `[]` when none. */
  readonly files_in_use: readonly string[];
  /** The compose file at the project root, or `null`. A valid mapping wins over it. */
  readonly root_file: string | null;
}

export type DockerFilesSource = 'root' | 'mapped' | 'invalid' | 'none';

/** What `devteam:docker-map` asks for: these relative files, or no mapping at all. */
export type DockerMapRequest = { readonly files: readonly string[] } | { readonly clear: true };

/** `docker map --apply --json`. `committed` is always false: the user commits `project.json`. */
export interface DockerMapBody {
  readonly project_file: string;
  readonly cleared: boolean;
  readonly files_source: DockerFilesSource | null;
  readonly mapped_files: readonly string[];
  readonly config_files: readonly string[];
}

/**
 * `docker:status`: `project` is the main process's cached `docker project` read of this checkout. It is read when the tab asks
 * (`refreshProject`), not on every poll, and is `null` when it could not be read.
 */
export interface DockerStatusAnswer {
  readonly status: DockerStatus;
  readonly project: DockerProject | null;
}

/** A byte field is `null` when the mode did not measure it: shown as "Not measured", never as zero. */
export interface DockerUsageProject {
  readonly containers_bytes: number | null;
  readonly images_bytes: number | null;
  readonly volumes_bytes: number | null;
  readonly volumes_count: number | null;
  readonly reclaimable_bytes: number | null;
}

export interface DockerUsage {
  readonly engine: DockerEngine;
  /** The app never asks for `full`; `fast` leaves volume sizes, build cache and reclaimable unmeasured. */
  readonly mode: 'fast' | 'full';
  readonly projects: readonly DockerUsageProject[];
  readonly unattributed: {
    readonly containers_bytes: number | null;
    readonly images_bytes: number | null;
    readonly volumes_bytes: number | null;
    readonly build_cache_bytes: number | null;
  };
  readonly totals: {
    readonly containers_bytes: number | null;
    readonly images_bytes: number | null;
    readonly volumes_bytes: number | null;
    readonly build_cache_bytes: number | null;
    readonly reclaimable_bytes: number | null;
  };
}

/** `docker logs --json`. `lines` are untrusted text: render them as plain text only. */
export interface DockerLogs {
  readonly engine: DockerEngine;
  readonly project: string | null;
  readonly service: string;
  readonly tail: number;
  readonly tail_capped: boolean;
  readonly errors_only: boolean;
  readonly lines: readonly string[];
  readonly truncated: boolean;
  readonly redactions: number;
}

export interface DockerFailure {
  readonly project: string;
  readonly kind: string;
  readonly name: string;
  readonly reason: string;
}

export interface DockerStopBody {
  readonly engine: DockerEngine;
  readonly stopped: readonly { readonly project: string; readonly services: number }[];
  readonly failed: readonly DockerFailure[];
  readonly volumes_kept: boolean;
  readonly nothing_running: boolean;
  /** Stacks left alone, with the CLI's reason (`files_changed`: the compose files differ from the ones the stack started with). */
  readonly skipped?: readonly { readonly project: string; readonly reason: string }[];
}

export interface DockerCleanBody {
  readonly engine: DockerEngine;
  readonly applied: boolean;
  readonly volumes: boolean;
  readonly orphans: readonly {
    readonly project: string;
    readonly worktree: string | null;
    readonly containers: readonly string[];
    readonly networks: readonly string[];
    readonly volumes: readonly string[];
  }[];
  readonly removed: readonly {
    readonly project: string;
    readonly containers: readonly string[];
    readonly networks: readonly string[];
    readonly volumes: readonly string[];
  }[];
  readonly skipped: readonly { readonly project: string; readonly reason: string }[];
  readonly failed: readonly DockerFailure[];
}

/** One risky setting the `up` preview found, as the CLI names it. */
export interface DockerUpRisk {
  /** `null` for a risk of the whole project (e.g. `reuses_volumes`). */
  readonly service: string | null;
  readonly flag: string;
  readonly detail: string | null;
}

/** `docker up [--apply] --json`: the preview (`applied: false`) the native dialog is built from, and the result after apply. */
export interface DockerUpBody {
  readonly engine: DockerEngine;
  readonly applied: boolean;
  readonly project: string | null;
  readonly new_stack: boolean;
  readonly working_dir: string | null;
  readonly worktree: string | null;
  readonly config_files: readonly string[];
  readonly services: readonly { readonly service: string; readonly state: string | null }[];
  readonly risks: readonly DockerUpRisk[];
  /** The preview's digest of the resolved compose configuration; the apply must send it back. `null` on an older CLI. */
  readonly config_digest: string | null;
  /** Local files the compose files include or extend, absolute paths. */
  readonly included_files: readonly string[];
  readonly started: readonly string[];
  readonly failed: readonly DockerFailure[];
  /** Output lines the streamed run emitted, and the lines it counted without emitting; absent for a CLI that does not stream. */
  readonly output_lines?: number;
  readonly output_dropped?: number;
}

/** `docker down --json`. */
export interface DockerDownBody {
  readonly engine: DockerEngine;
  readonly project: string;
  readonly working_dir: string | null;
  readonly worktree: string | null;
  readonly config_files: readonly string[];
  readonly stopped: readonly string[];
  readonly failed: readonly DockerFailure[];
  readonly volumes_kept: boolean;
  /** See `DockerUpBody`. */
  readonly output_lines?: number;
  readonly output_dropped?: number;
}

/** One line of `docker compose` output pushed on `devteam:docker-output` while an Up or Down runs. Plain text: never HTML. */
export interface DockerOutputMessage {
  readonly projectId: string;
  /** The id the renderer sent with the Up or Down, so a late line of an earlier run is not shown under a later one. */
  readonly operationId: string;
  readonly line: string;
}

/** What `docker:up` and `docker:down` accept as `operationId`: a UUID, as `crypto.randomUUID()` makes one. */
export const DOCKER_OPERATION_ID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/** What `docker:stop`, `docker:cleanOrphans`, `docker:up` and `docker:down` resolve to inside an `OperationResult`: a dismissed native dialog is not a failure. */
export type DockerActionAnswer<T> = { readonly outcome: 'cancelled' } | { readonly outcome: 'done'; readonly body: T };

/** `docker:openPort`: `ok: false` carries the main process's reason for refusing. */
export type DockerOpenPortAnswer = { readonly ok: true } | { readonly ok: false; readonly message: string };

// ── per-project Git tab (read-only; docs/development/git-integration-app-tab.md) ─────────────────

/** One entry of `git worktrees`. `dirty_count`/`ahead`/`behind` are `null` when the worktree was not checked (cap) or has no upstream. */
export interface GitWorktree {
  readonly path: string;
  readonly display_path: string;
  readonly main: boolean;
  readonly branch: string | null;
  /** The checked-out commit, or `null` for an unborn branch. */
  readonly head: string | null;
  readonly detached: boolean;
  readonly locked: boolean;
  readonly locked_reason: string | null;
  readonly prunable: boolean;
  readonly prunable_reason: string | null;
  readonly devteam_task: boolean;
  readonly dirty_count: number | null;
  readonly ahead: number | null;
  readonly behind: number | null;
  readonly upstream: string | null;
}

/** `git worktrees --json`. `reason` is set when `available` is false (`git_missing`, `not_a_repository`, `timeout`, …). */
export interface GitWorktrees {
  readonly available: boolean;
  readonly reason: string | null;
  readonly common_dir: string;
  readonly worktree_root: string;
  readonly worktrees: readonly GitWorktree[];
  readonly truncated: boolean;
}

/** `M`, `A`, `D`, `R`, `C`, `T`, `U` or `?`; the CLI's single-letter change code. */
export type GitChangeLetter = string;

/** A changed file in `git status` or `git commit`. `additions`/`deletions` are `null` when git gave no count (binary, untracked, conflicted). */
export interface GitFileChange {
  readonly path: string;
  readonly orig_path: string | null;
  readonly change: GitChangeLetter;
  readonly additions: number | null;
  readonly deletions: number | null;
  readonly binary: boolean;
}

export type GitOperation = 'merge' | 'rebase' | 'cherry-pick' | 'revert' | 'bisect';

/** `git status --json`. */
export interface GitStatus {
  readonly available: boolean;
  readonly reason: string | null;
  readonly worktree: string;
  /** `sha` is `null` before the first commit. */
  readonly head: { readonly branch: string | null; readonly sha: string | null; readonly detached: boolean };
  /** `ahead`/`behind` are `null` when git gave no count (the upstream is gone). */
  readonly upstream: { readonly name: string; readonly ahead: number | null; readonly behind: number | null } | null;
  readonly operation: GitOperation | null;
  readonly staged: readonly GitFileChange[];
  readonly unstaged: readonly GitFileChange[];
  readonly untracked: readonly GitFileChange[];
  readonly conflicted: readonly GitFileChange[];
  readonly truncated: boolean;
}

export interface GitLocalBranch {
  readonly name: string;
  readonly sha: string;
  readonly subject: string;
  readonly committed_at: string | null;
  readonly upstream: string | null;
  readonly ahead: number | null;
  readonly behind: number | null;
  readonly gone: boolean;
  /** The worktree that has this branch checked out, or `null`. */
  readonly worktree: string | null;
}

export interface GitRemoteBranch {
  readonly remote: string;
  readonly name: string;
  readonly sha: string;
  readonly subject: string;
  readonly committed_at: string | null;
}

/** `git branches --json`. `current` is relative to the selected worktree. */
export interface GitBranches {
  /** `false` with a `reason` (`timeout`, `git_too_old`, …) when git could not be read; the lists are then empty. */
  readonly available: boolean;
  readonly reason: string | null;
  readonly current: string | null;
  readonly detached: boolean;
  readonly default_remote_head: string | null;
  readonly local: readonly GitLocalBranch[];
  readonly remote: readonly GitRemoteBranch[];
  readonly fetched_at: string | null;
  readonly truncated: boolean;
}

export interface GitCommitSummary {
  readonly sha: string;
  readonly short: string;
  readonly parents: readonly string[];
  readonly author_name: string;
  readonly authored_at: string;
  readonly committed_at: string;
  readonly subject: string;
}

/**
 * `git log --json`: one page, anchored to `tip`. `tip` is `null` for an unborn branch (`commits` is then
 * empty) and for an unavailable view (`available: false`, `reason` says why).
 */
export interface GitLogPage {
  readonly available: boolean;
  readonly reason: string | null;
  readonly ref: string | null;
  readonly tip: string | null;
  readonly query: string | null;
  readonly commits: readonly GitCommitSummary[];
  readonly next_skip: number | null;
  readonly scanned: number;
  readonly has_more: boolean;
}

/** `git commit --json`. When `available` is false, `sha` is `''` and the lists are empty. */
export interface GitCommitDetail {
  readonly available: boolean;
  readonly reason: string | null;
  readonly sha: string;
  readonly short: string;
  readonly parents: readonly string[];
  readonly author_name: string;
  readonly authored_at: string;
  readonly committer_name: string;
  readonly committed_at: string;
  readonly message: string;
  readonly compared_to: 'parent' | 'first_parent' | 'root';
  readonly files: readonly GitFileChange[];
  readonly truncated: boolean;
}

/** `git diff --json`. `text` is untrusted: render it as plain text only. When `available` is false, `path` and `text` are `''`. */
export interface GitDiff {
  readonly available: boolean;
  readonly reason: string | null;
  readonly path: string;
  readonly orig_path: string | null;
  readonly binary: boolean;
  readonly untracked: boolean;
  readonly text: string;
  readonly lines: number;
  readonly truncated: boolean;
}

export type GitDiffTarget =
  | { readonly kind: 'commit'; readonly sha: string }
  | { readonly kind: 'staged' }
  | { readonly kind: 'unstaged' };

/** What `git:log` takes. `ref` omitted means the worktree's HEAD; `tip` omitted starts a new listing. */
export interface GitLogRequest {
  readonly ref?: string;
  readonly tip?: string;
  readonly skip: number;
  readonly query?: string;
}

export type GitPrState = 'open' | 'closed' | 'merged' | 'all';

export interface GitPr {
  readonly number: number;
  readonly title: string;
  readonly author: string | null;
  readonly state: string;
  readonly draft: boolean;
  readonly head: string | null;
  readonly base: string | null;
  readonly created_at: string | null;
  readonly updated_at: string | null;
  readonly url: string;
  /** The description, sanitized and capped by the CLI; `''` when absent or when the CLI predates it. Plain text or Markdown, never HTML to trust. */
  readonly body: string;
}

/** `git prs --json`. `source` is `null` when no source could answer; `reason` then says why. */
export interface GitPrs {
  readonly available: boolean;
  readonly source: 'integration' | 'gh' | null;
  readonly reason: string | null;
  /** `<owner>/<name>`. */
  readonly repository: string | null;
  /** The `origin` host (`gitlab.com`), when the remote has one; names the host when it is not GitHub. */
  readonly host: string | null;
  readonly prs: readonly GitPr[];
  readonly truncated: boolean;
}

/** `git:openPr`: `ok: false` carries the main process's reason for refusing. */
export type GitOpenPrAnswer = { readonly ok: true } | { readonly ok: false; readonly message: string };

// ── branch and worktree cleanup (ADR-0084) ────────────────────────────────────

export interface GitCleanupBranch {
  readonly name: string;
  readonly sha: string;
  readonly committed_at: string | null;
  readonly reason: 'merged' | 'pr_merged';
  readonly pr: number | null;
  /** The linked worktree this branch is checked out in; it is deleted only if that worktree is removed in the same apply. Absent from an older CLI. */
  readonly worktree?: string | null;
}

export interface GitCleanupWorktree {
  readonly path: string;
  readonly display_path: string;
  readonly branch: string | null;
  readonly reason: 'prunable' | 'stale';
  readonly pr: number | null;
  /** True when removing the worktree leaves its branch in place. Absent from an older CLI: false. */
  readonly keeps_branch: boolean;
  /** Up to 10 ignored files that are deleted with the worktree. Absent from an older CLI. */
  readonly ignored_files?: readonly string[];
  readonly ignored_count?: number;
  readonly ignored_truncated?: boolean;
  /** Nested git repositories inside the worktree that are deleted with it (up to 10). */
  readonly ignored_nested_repos?: readonly string[];
}

/** Why a linked worktree is, or is not, ready for cleanup (`worktree_status[]` of the cleanup preview). */
export interface GitCleanupWorktreeStatus {
  readonly path: string;
  readonly display_path: string;
  readonly branch: string | null;
  readonly merged: 'merged' | 'pr_merged' | null;
  readonly pr: number | null;
  readonly eligible: boolean;
  readonly reason: string | null;
  readonly detail: string | null;
}

export interface GitCleanupRemoteBranch {
  readonly name: string;
  readonly sha: string;
  readonly pr: number | null;
  readonly deletable: boolean;
  readonly reason: string | null;
}

/** `integration` is false when the remote section is read-only; `reason` then says why. */
export interface GitCleanupRemote {
  readonly integration: boolean;
  readonly reason: string | null;
  readonly repository: string | null;
  readonly branches: readonly GitCleanupRemoteBranch[];
}

/** Something the preview found and will not touch, with the CLI's reason. */
export interface GitCleanupSkipped {
  readonly kind: 'branch' | 'worktree';
  readonly name: string;
  readonly reason: string;
  readonly detail: string | null;
}

export interface GitCleanupResult {
  readonly kind: 'branch' | 'worktree' | 'remote';
  readonly name: string;
  readonly status: 'done' | 'skipped' | 'failed';
  readonly reason: string | null;
  readonly detail: string | null;
}

/** `git cleanup --json` (the preview, `applied: false`) and `git cleanup --apply --json` (`applied: true`, with `results`). */
export interface GitCleanup {
  readonly available: boolean;
  readonly reason: string | null;
  readonly applied: boolean;
  readonly default_branch: string | null;
  /** Names exactly this preview; the apply must send it back. */
  readonly digest: string;
  readonly branches: readonly GitCleanupBranch[];
  readonly worktrees: readonly GitCleanupWorktree[];
  /** One entry per linked worktree. Absent from an older CLI: no badges are drawn. */
  readonly worktree_status?: readonly GitCleanupWorktreeStatus[];
  readonly remote: GitCleanupRemote;
  readonly skipped: readonly GitCleanupSkipped[];
  /** Branches older than `old_days` with unmerged work: counted for information, never offered. */
  readonly unmerged_old: number;
  readonly docker: { readonly checked: boolean; readonly reason: string | null };
  readonly idle_days: number;
  readonly old_days: number;
  readonly results: readonly GitCleanupResult[];
  readonly counts: { readonly done: number; readonly skipped: number; readonly failed: number };
}

/** `git:cleanupPreview`: `supported: false` is a CLI that does not know the command, so the app draws no cleanup control. */
export type GitCleanupPreviewAnswer = { readonly supported: false } | { readonly supported: true; readonly cleanup: GitCleanup };

/** What the dialog selected; main re-checks every entry against the last preview of the project. */
export interface GitCleanupSelection {
  readonly digest: string;
  readonly branches: readonly string[];
  readonly worktrees: readonly string[];
  readonly remote: readonly string[];
}

export interface DevteamBridge {
  readonly integratedUpdate: UpdateBridge;
  readonly keepAwakeState: () => Promise<KeepAwakeState>;
  readonly setKeepAwake: (enabled: boolean) => Promise<KeepAwakeAnswer>;
  readonly buildInfo: () => Promise<BuildInfo>;
  readonly environment: () => Promise<EnvironmentReport>;
  readonly resolveCli: () => Promise<CliResolution>;
  /** Downloads, checks and runs the newest CLI installer, then re-resolves. Windows only. */
  readonly installCli: () => Promise<CliInstallResult>;
  readonly handshake: () => Promise<OperationResult<HandshakeView>>;
  readonly listProjects: () => Promise<OperationResult<ProjectList>>;
  readonly catalogSummary: () => Promise<OperationResult<CatalogSummary>>;
  readonly catalogListing: (kind: CatalogKind) => Promise<OperationResult<CatalogListing>>;
  readonly catalogEntry: (name: string) => Promise<OperationResult<CatalogDetail>>;
  /**
   * `store access --repair`: gives Codex's sandbox read access to devteam's folders. Takes nothing; only run after the
   * user confirmed. Concurrent calls, from any window, share the one run.
   */
  readonly storeAccessRepair: () => Promise<OperationResult<StoreAccessReport>>;
  /** `doctor --machine`: git, Python and the providers, each finding with its fix. */
  readonly doctorMachine: () => Promise<OperationResult<DoctorReport>>;
  /** Runs the fix of finding `index` of the last `doctorMachine` answer, only when that finding is auto-fixable. */
  readonly runMachineFix: (index: number) => Promise<MachineFixAnswer>;
  /** `doctor <path>` for one bound project, resolved from its id; it also stamps `last_health_check` (ADR-0078). */
  readonly projectHealthCheck: (projectId: ProjectId) => Promise<OperationResult<DoctorReport>>;
  /** `update --check`: whether a newer release than the active core exists. Reaches GitHub. */
  readonly checkForUpdate: () => Promise<OperationResult<UpdateCheck>>;
  /** `update`: installs the newest release, activates it and syncs every unpinned project. */
  readonly applyUpdate: () => Promise<OperationResult<UpdateReport>>;
  /** What is in the folder. `path` must be one `chooseProjectDirectory` handed back. */
  readonly detectProject: (path: string) => Promise<OperationResult<DetectReport>>;
  /** Sets the folder up and says what to do first. Same path rule as `detectProject`. */
  readonly startProject: (request: StartRequest) => Promise<OperationResult<StartReport>>;
  /** Opens the provider in the user's terminal on the first task last reported for `path`. */
  readonly launchFirstTask: (path: string) => Promise<LaunchFirstTaskAnswer>;
  /**
   * Installs the missing helper tools (ADR-0060). A separate step from bind and start, which
   * skip tools: it can take minutes, so the caller runs it after a bind has already succeeded.
   */
  readonly installTools: () => Promise<OperationResult<ToolsReport>>;
  /** The app language as the main process holds it, read before a window's first render. */
  readonly appLanguage: () => Promise<AppLanguageState>;
  /** Saves the App language. Refused while the launch lock is on; the change event follows a success. */
  readonly setAppLanguage: (choice: AppLanguageChoice) => Promise<AppLanguageAnswer>;
  readonly onAppLanguageChanged: (listener: (state: AppLanguageState) => void) => () => void;
  readonly onboardingState: () => Promise<OnboardingState>;
  readonly completeOnboarding: () => Promise<OnboardingState>;
  /**
   * The app's own names for bound projects, keyed by `project_id`. Spawns nothing.
   *
   * Read-only and app-local (see `BindRequest.name`). A project with no stored name is
   * absent from this map rather than present with a placeholder, so the caller decides
   * the fallback — which is the directory's own basename, so **no row ever renders a
   * bare UUID**, including for a project bound from the terminal and never named here.
   */
  readonly projectNames: () => Promise<Readonly<Record<string, string>>>;
  /**
   * Set (a string) or reset (`null`, back to the directory's basename) this app's name for
   * a bound project. App-local like `BindRequest.name`: spawns no command that mutates
   * the store, so it is not gated by the CLI's write gate. The main process validates the
   * name with `projectNameProblem` and the project id against the registry.
   */
  readonly renameProject: (projectId: string, name: string | null) => Promise<RenameProjectAnswer>;
  /**
   * The Projects screen's folders (ADR-0021). Spawns nothing; app-local, like
   * `projectNames`. See `shared/projectFolders.ts` for the model.
   */
  readonly projectFolders: () => Promise<ProjectFolders>;
  /**
   * Replace the whole folder state. The main process validates it with
   * `projectFoldersProblem` and writes nothing when it is refused. Spawns nothing — this is
   * the app's own file, so it is not gated by the CLI's write gate.
   */
  readonly saveProjectFolders: (folders: ProjectFolders) => Promise<ProjectFoldersAnswer>;
  /**
   * The icons of the given projects (ADR-0124), a color being drawn and kept for one that has
   * none. A project missing from the answer is shown with `derivedProjectIconColor`.
   */
  readonly projectIcons: (projectIds: readonly ProjectId[]) => Promise<ProjectIcons>;
  /** Opens the native image picker in the main process and stores the chosen image. */
  readonly chooseProjectIcon: (projectId: ProjectId) => Promise<ProjectIconChoice>;
  /** Stores a dropped file, sent as its bytes: the renderer never names a path. */
  readonly setProjectIcon: (projectId: ProjectId, bytes: Uint8Array) => Promise<ProjectIconAnswer>;
  /** Removes the image and keeps the color. */
  readonly removeProjectIcon: (projectId: ProjectId) => Promise<ProjectIconAnswer>;
  /** The persisted workspace tabs (ADR-0124), already normalized. */
  readonly navigationState: () => Promise<NavigationState>;
  /** Replaces the whole state. The main process writes it normalized. */
  readonly saveNavigationState: (state: NavigationState) => Promise<NavigationStateAnswer>;

  // Write actions. Each one spawns a command in `compat.MUTATING`, so each one is
  // refused at exit 4 by the framework's own gate whenever the store is ahead of this
  // app's declaration — the app does not decide that, it declares and is told.
  /** Opens the native directory picker in the main process. Spawns nothing. */
  readonly chooseProjectDirectory: () => Promise<DirectoryChoice>;
  readonly bindProject: (request: BindRequest) => Promise<OperationResult<BindReport>>;
  readonly unbindProject: (projectId: ProjectId) => Promise<OperationResult<UnbindReport>>;
  readonly syncProject: (projectId: ProjectId) => Promise<OperationResult<BindReport>>;
  readonly syncAllProjects: () => Promise<OperationResult<SyncAllReport>>;
  /** `version: null` releases the pin, which is `pin --release`, not `pin ""`. */
  readonly setPin: (
    projectId: ProjectId,
    version: string | null,
  ) => Promise<OperationResult<PinReport>>;
  readonly planUpgrade: (projectId: ProjectId) => Promise<OperationResult<UpgradePlan>>;
  readonly applyUpgrade: (projectId: ProjectId) => Promise<OperationResult<UpgradeReport>>;
  /** `migrate <path>` — the plan for a v2 install in a directory the picker offered. Writes nothing. */
  readonly planMigration: (request: MigrateRequest) => Promise<OperationResult<MigrationPlan>>;
  /** `migrate <path> --apply --untrack`. Quarantines the v2 tree, binds, and untracks what the plan listed. */
  readonly applyMigration: (request: MigrateRequest) => Promise<OperationResult<MigrationReport>>;
  /** `prefs list` for one project. Read-only. */
  readonly projectPreferences: (projectId: ProjectId) => Promise<OperationResult<ProjectPreferencesView>>;
  /**
   * Writes a batch into the **project** layer only — `prefs set/unset --scope project`.
   * Every key must be one `prefs list` returned for that project, and every value must pass
   * `valueProblem` in `shared/preferenceRules.ts`; the main process checks both. Turning a
   * consent key on asks the user in a native dialog the renderer cannot answer for them.
   */
  readonly updateProjectPreferences: (
    projectId: ProjectId,
    changes: readonly PreferenceChange[],
  ) => Promise<OperationResult<PreferenceUpdateReport>>;

  /** `plugin list` for one project. Read-only; runs the status script of each enabled plugin. */
  readonly projectPlugins: (projectId: ProjectId) => Promise<OperationResult<PluginList>>;
  /** Lists global-scope manifests from the store's current core. */
  readonly globalPlugins?: () => Promise<OperationResult<GlobalPluginList>>;
  /** Opens a manifest link only after main re-reads the project plugin and validates its HTTPS destination. */
  readonly openPluginLink?: (projectId: ProjectId, name: string, url: string) => Promise<OperationResult<Record<string, never>>>;
  readonly openGlobalPluginLink?: (name: string, url: string) => Promise<OperationResult<Record<string, never>>>;
  readonly installPlugin?: (projectId: ProjectId, name: string, requirement?: string) => Promise<OperationResult<PluginInstallReport>>;
  readonly installGlobalPlugin?: (name: string) => Promise<OperationResult<PluginInstallReport>>;
  /**
   * `plugin enable` / `plugin disable`. Changes a **committed** file in the project. The
   * plugin `name` must be one this project's own `plugin list` answer returned.
   */
  readonly setPluginEnabled: (
    projectId: ProjectId,
    name: string,
    enabled: boolean,
  ) => Promise<OperationResult<PluginToggleReport>>;
  readonly setGlobalPluginEnabled?: (name: string, enabled: boolean) => Promise<OperationResult<GlobalPluginToggleReport>>;
  /**
   * `plugin config set/unset`, applied in order and stopped at the first failure. Every key
   * must be a `config_fields` entry of that plugin in the project's own `plugin list`
   * answer, and every value must pass `pluginValueProblem` for that field's type.
   */
  readonly updatePluginConfig: (
    projectId: ProjectId,
    name: string,
    changes: readonly PluginConfigChange[],
  ) => Promise<OperationResult<PluginConfigUpdateReport>>;
  readonly updateGlobalPluginConfig?: (name: string, changes: readonly PluginConfigChange[]) => Promise<OperationResult<PluginConfigUpdateReport>>;
  /**
   * `plugin run`. `name` and `actionId` are checked against the project's own `plugin list`
   * answer before anything is spawned; an `output: "config"` action proposes values and
   * writes nothing.
   */
  readonly runPluginAction: (
    projectId: ProjectId,
    name: string,
    actionId: string,
  ) => Promise<OperationResult<PluginRunResult>>;
  /**
   * Opens the OS picker at the project's root for a field that declares a `picker` and
   * answers with a **project-relative** path only. The renderer never holds an absolute
   * path; main refuses a choice outside the project (symlinks resolved), the root itself,
   * and anything under `.git` / `.dev-team-agents`. Spawns nothing.
   */
  readonly pickProjectPath: (projectId: ProjectId, picker: PluginFieldPicker) => Promise<ProjectPathPick>;
  /**
   * The account (ADR-0029). Every operation is a named `devteam auth` command run by the main
   * process; the CLI owns the session, so **no token ever reaches the renderer**. A code or a
   * password is forwarded over the child's stdin for that one call — never argv, never logged,
   * never returned, never kept in main beyond it.
   *
   * `authCheck` answers `ok: true` with `entitled: false` when the account is not entitled
   * (the CLI exits 1 or 3 with the same document), so a blocked account is data, not an error.
   */
  readonly authStatus: () => Promise<OperationResult<AuthState>>;
  readonly authCheck: () => Promise<OperationResult<AuthState>>;
  /** The CLI opens the system browser and waits (up to five minutes) for the loopback callback. */
  readonly authLoginOAuth: (provider: AuthProvider) => Promise<OperationResult<AuthState>>;
  readonly authOtpStart: (email: string, name: string | null) => Promise<OperationResult<AuthSent>>;
  readonly authOtpVerify: (email: string, code: string) => Promise<OperationResult<AuthState>>;
  readonly authPasswordSignIn: (email: string, password: string) => Promise<OperationResult<AuthState>>;
  /**
   * Password sign-up is one CLI process that reads the password, sends the code, then reads
   * the code. Start holds that process (main keeps at most one) and Finish completes it;
   * Cancel ends it. An early refusal (a password outside the policy, no network) is the
   * Start result itself.
   */
  readonly authPasswordSignUpStart: (
    email: string,
    password: string,
    name: string | null,
  ) => Promise<OperationResult<AuthSignUpPending>>;
  readonly authPasswordSignUpFinish: (code: string) => Promise<OperationResult<AuthState>>;
  readonly authPasswordSignUpCancel: () => Promise<void>;
  /** End a browser sign-in or link that is still waiting for the person. */
  readonly authCancelOAuth: () => Promise<void>;
  readonly authPasswordResetStart: (email: string) => Promise<OperationResult<AuthSent>>;
  readonly authPasswordResetFinish: (email: string, code: string, newPassword: string) => Promise<OperationResult<AuthState>>;
  readonly authPasswordChange: (current: string, next: string) => Promise<OperationResult<AuthPasswordChanged>>;
  readonly authProfileGet: () => Promise<OperationResult<AuthProfile>>;
  /** The signed-in account's picture as a `data:` URL; never rejects, `src: null` means initials. */
  readonly authAvatar: () => Promise<AuthAvatarImage>;
  readonly authProfileUpdate: (name: string) => Promise<OperationResult<AuthDisplayName>>;
  readonly authEmailChangeStart: (newEmail: string) => Promise<OperationResult<AuthSent>>;
  /** `codeCurrent: null` skips the second code (the one sent to the old address). */
  readonly authEmailChangeConfirm: (
    newEmail: string,
    codeNew: string,
    codeCurrent: string | null,
  ) => Promise<OperationResult<AuthEmailChanged>>;
  readonly authIdentityLink: (provider: AuthProvider) => Promise<OperationResult<AuthIdentityLinked>>;
  readonly authIdentityUnlink: (provider: AuthProvider) => Promise<OperationResult<AuthIdentityUnlinked>>;
  readonly authDeleteStart: () => Promise<OperationResult<AuthSent>>;
  readonly authDeleteConfirm: (code: string) => Promise<OperationResult<AuthDeleted>>;
  readonly authLogout: () => Promise<OperationResult<AuthLoggedOut>>;
  /**
   * Integrations (ADR-0023). Every operation is a named CLI command; `projectId` is resolved to a
   * registered project path in the main process, `null` meaning no project. The token travels
   * to the CLI over stdin only and is never returned, logged or stored by this app.
   */
  readonly integrationList: (projectId: ProjectId | null) => Promise<OperationResult<IntegrationList>>;
  /** `token: null` (or empty) keeps an existing token; `fields` are account-scope values only. */
  readonly integrationConnect: (
    name: string,
    fields: Readonly<Record<string, string>>,
    token: string | null,
    projectId: ProjectId | null,
  ) => Promise<OperationResult<IntegrationConnectReport>>;
  readonly integrationTest: (name: string, projectId: ProjectId | null) => Promise<OperationResult<IntegrationTestReport>>;
  readonly integrationDisconnect: (name: string, keepToken: boolean) => Promise<OperationResult<IntegrationDisconnectReport>>;
  readonly integrationConfigSet: (
    name: string,
    key: string,
    value: string,
    projectId: ProjectId | null,
  ) => Promise<OperationResult<IntegrationConfigWrite>>;
  readonly integrationConfigUnset: (
    name: string,
    key: string,
    projectId: ProjectId | null,
  ) => Promise<OperationResult<IntegrationConfigWrite>>;
  readonly integrationPrepare?: (
    name: string,
    key: string,
    value: string,
    projectId: ProjectId | null,
  ) => Promise<OperationResult<IntegrationPrepareReport>>;
  readonly integrationResources: (
    name: string,
    kind: string,
    projectId: ProjectId | null,
  ) => Promise<OperationResult<IntegrationResources>>;
  /**
   * The project's local credentials file (ADR-0024). Secret values never come back: a secret
   * leaf is `{secret: true, set}`. `credentialsLocalPatch` sends `ops` over stdin and is
   * refused with `reason: 'hash-conflict'` (kind `conflict`) when the file changed on disk
   * since `expectHash` was read; `credentialsLocalInit` is refused with `reason: 'exists'`.
   */
  readonly credentialsLocalShow: (projectId: ProjectId) => Promise<OperationResult<CredentialsLocalView>>;
  readonly credentialsLocalInit: (projectId: ProjectId) => Promise<OperationResult<CredentialsLocalView>>;
  readonly credentialsLocalPatch: (
    projectId: ProjectId,
    expectHash: string,
    ops: readonly CredentialsPatchOp[],
  ) => Promise<OperationResult<CredentialsLocalView>>;
  /**
   * ADR-0053 § 5. `credentialsLocalSecureList` names every plaintext secret and changes nothing;
   * `credentialsLocalSecureApply` moves them (all, or those at `pointers`) into the secret store.
   * Neither carries a value.
   */
  readonly credentialsLocalSecureList: (projectId: ProjectId) => Promise<OperationResult<CredentialsSecureReport>>;
  readonly credentialsLocalSecureApply: (
    projectId: ProjectId,
    pointers: readonly string[],
  ) => Promise<OperationResult<CredentialsSecureReport>>;
  /**
   * Copy one hidden value to the clipboard (ADR-0046). The main process reads it through the CLI
   * and writes the clipboard itself; the answer carries no value. The clipboard is cleared after
   * `clearsInSeconds` unless it changed meanwhile. Refused like a patch on a stale `expectHash`.
   */
  readonly credentialsLocalCopySecret: (
    projectId: ProjectId,
    expectHash: string,
    pointer: string,
  ) => Promise<OperationResult<CredentialsSecretCopied>>;
  // Notifications. The main process owns the stream (`devteam notifications watch`) and
  // shows each one natively, so they arrive with the window closed; the renderer only
  // reads the feed for the bell. Spawns nothing from the renderer's side.
  readonly notificationFeed: () => Promise<NotificationFeed>;
  /** The bell was opened: the unread count returns to zero. App-local; spawns nothing. */
  readonly markNotificationsRead: () => Promise<NotificationFeed>;
  /** Stop showing native notifications for this app session; the bell still fills. */
  readonly setNotificationsPaused: (paused: boolean) => Promise<NotificationFeed>;
  /** Called with the feed whenever it changes. Returns the unsubscribe. */
  readonly onNotificationFeed: (listener: (feed: NotificationFeed) => void) => () => void;
  /** A notification (or the tray) asked to show a project. Returns the unsubscribe. */
  readonly onOpenProject: (listener: (projectId: ProjectId) => void) => () => void;
  /**
   * Call once `onOpenProject` is subscribed: returns the project a click asked for before
   * the renderer was listening (a fresh window loads after the click), and from then on
   * the main process pushes instead of holding.
   */
  readonly takePendingProject: () => Promise<ProjectId | null>;
  /** A notification asked for an action: the update banner, or a project's health check. Returns the unsubscribe. */
  readonly onAppIntent: (listener: (intent: AppIntent) => void) => () => void;
  /** The `takePendingProject` handshake for intents: what a click asked for before the renderer listened. */
  readonly takePendingIntent: () => Promise<AppIntent | null>;

  // Running in the background (phase 2). App-level, not a project preference.
  readonly backgroundSettings: () => Promise<BackgroundSettings>;
  /** Opt in or out of starting at login. Reports what the OS actually recorded. */
  readonly setOpenAtLogin: (enabled: boolean) => Promise<BackgroundSettings>;

  /** `skills list` for a provider filter. Read-only. */
  readonly listSkills: (provider: SkillProviderFilter) => Promise<OperationResult<SkillList>>;
  /** `skills show`. Read-only; `root` comes from a listed record. */
  readonly showSkill: (name: string, root: string) => Promise<OperationResult<SkillDetail>>;
  /**
   * `skills install`. The native picker opens in the main process **inside this call**, and
   * the chosen path goes to the CLI from there; the renderer receives the result only.
   */
  readonly installSkill: (request: SkillInstallRequest) => Promise<SkillInstallAnswer>;
  /** `skills remove`. A directory is moved to quarantine, a symlink is unlinked; nothing is deleted. */
  readonly removeSkill: (request: SkillRemoveRequest) => Promise<OperationResult<SkillRemoveReport>>;
  // The task board. The main process owns `devteam tasks watch` and keeps the latest
  // snapshot per project; the renderer reads it and hears every change.
  readonly taskBoard: () => Promise<BoardFeed>;
  /** One `tasks list`, replacing the snapshots — for a manual refresh. */
  readonly refreshTaskBoard: () => Promise<BoardFeed>;
  /** Called with the feed whenever it changes. Returns the unsubscribe. */
  readonly onTaskBoard: (listener: (feed: BoardFeed) => void) => () => void;
  readonly boardSettings: () => Promise<BoardSettings>;
  readonly setBoardSettings: (settings: BoardSettings) => Promise<BoardSettingsAnswer>;
  /** Open the app's download page through the About window's link channel; main resolves and validates the URL. */
  readonly openReleasesPage: () => Promise<void>;
  /** Open one validated PR/MR or issue link in the OS browser; the renderer sends ids, never a URL. */
  readonly openTaskLink: (request: OpenTaskLinkRequest) => Promise<OpenTaskLinkAnswer>;
  /** Open a bound project's folder in the OS file manager; the renderer sends the id, main resolves the path. */
  readonly openProjectFolder: (projectId: string) => Promise<WorkflowActionAnswer>;
  // The canvas. The main process runs `devteam tasks graph` for a project on demand, and keeps
  // re-running it while the renderer is subscribed (on a board change, debounced, plus a poll).
  /** The project's latest graph; runs the command when nothing is cached yet. */
  readonly taskGraph: (projectId: ProjectId) => Promise<TaskGraphResult>;
  /** Published-rate token and activity aggregates for a project. */
  readonly projectMetrics: (projectId: ProjectId, range?: ProjectMetricRange) => Promise<OperationResult<ProjectMetrics>>;
  /** Subscribe to one project's graph; `listener` hears every new result. Returns the unsubscribe. */
  readonly onTaskGraph: (projectId: ProjectId, listener: (result: TaskGraphResult) => void) => () => void;

  // Project workflows (ADR-0073). The CLI owns the workflow and its steps; the main process owns
  // the one `devteam workflow run` child per project folder and keeps the run's latest state, so a
  // screen that mounts late asks `workflowSnapshot` and then listens with `onWorkflowEvent`. The
  // renderer never names a path: a folder, and each client file, is chosen in a main-process
  // dialog and referred to afterwards by the path or id main handed back.
  /** `workflow list`: every workflow with its steps and the inputs it asks for. */
  readonly workflowList: (kind?: WorkflowKind) => Promise<OperationResult<WorkflowList>>;
  /** Opens the native folder picker, which may create a folder. Spawns nothing. */
  readonly chooseWorkflowFolder: () => Promise<DirectoryChoice>;
  /** Opens a multi-select file dialog filtered to the input's extensions. Spawns nothing. */
  readonly chooseWorkflowInputs: (workflow: string, key: string) => Promise<WorkflowInputChoice>;
  /** A thumbnail of a file `chooseWorkflowInputs` returned in this session, rendered by the main process. Spawns nothing. */
  readonly workflowInputPreview: (id: string) => Promise<WorkflowInputPreview>;
  /**
   * Opens a file `chooseWorkflowInputs` returned: `preview` in the app's own preview window (an
   * image, an audio file or a PDF), `system` with the operating system's default program.
   */
  readonly openWorkflowInput: (id: string, mode: FileOpenMode) => Promise<WorkflowActionAnswer>;
  /**
   * Makes a project this app lists as bound usable by the tool flow (ADR-0092): main looks the id up
   * in the CLI's project list and accepts that folder, so the renderer names an id and never a path.
   * The answer carries the folder main accepted.
   */
  readonly offerWorkflowProject: (projectId: string) => Promise<OperationResult<{ readonly path: string }>>;
  /**
   * `detect` for a folder `chooseWorkflowFolder` returned: the AI tools found on this machine. `null`
   * asks for the tools alone, for a standalone tool run that has no folder yet (ADR-0092).
   */
  readonly workflowDetect: (projectPath: string | null) => Promise<OperationResult<DetectReport>>;
  /** `workflow preflight`: what stops Start from being enabled, with the fix for each. May be asked before the form is complete. */
  readonly workflowPreflight: (request: WorkflowPreflightRequest) => Promise<OperationResult<WorkflowPreflight>>;
  /** Starts the run and returns its first snapshot; refused while that folder already has a run. */
  readonly workflowStart: (request: WorkflowRequest) => Promise<WorkflowStartAnswer>;
  /** `workflow preflight` for a standalone tool (ADR-0092): no repository, visibility or mode. */
  readonly toolPreflight: (request: ToolPreflightRequest) => Promise<OperationResult<WorkflowPreflight>>;
  /**
   * Starts a tool's run; `request.workflow` must be a name `workflowList('tool')` returned. A
   * `standalone` start answers once the CLI has created the run folder: the snapshot's `projectPath`
   * is that folder, which every later call on the run names.
   */
  readonly toolStart: (request: ToolRequest) => Promise<WorkflowStartAnswer>;
  /**
   * The tool's pre-run check (ADR-0120): a read-only session that asks what the tool would otherwise stop on.
   * Resolves when the CLI's `clarify-end` line arrives. Answered `failed` without spawning anything when the CLI does
   * not offer `clarify` in `workflowList`'s `features`. At most a few checks run at once.
   */
  readonly toolClarify: (request: ToolClarifyRequest) => Promise<ToolClarifyOutcome>;
  /** Stops a running check: writes `cancel` and closes its stream; its `toolClarify` then resolves `cancelled`. A no-op for an unknown id. */
  readonly toolClarifyCancel: (checkId: string) => Promise<void>;
  /** The latest activity line of every running check. Returns the unsubscribe. */
  readonly onToolClarifyActivity: (listener: (activity: ToolClarifyActivity) => void) => () => void;
  /**
   * Saves a finished standalone run's results (ADR-0092): always a zip, chosen in a save
   * dialog that starts in the Downloads folder, named `<tool>-<run>.zip`.
   * `projectPath` must be a run folder `toolStart` answered with; the chosen path never comes back.
   */
  readonly saveToolResults: (projectPath: string, workflow: string) => Promise<WorkflowSaveAnswer>;
  /** One text file of a run's whole log, composed by main. `runId` is absent for a run that never started. */
  readonly saveRunLog: (projectPath: string, workflow?: string, runId?: string) => Promise<WorkflowSaveAnswer>;
  /** The same for a pre-run check, or a start that never named a run, that main still holds: the `logId` it answered. */
  readonly saveCheckLog: (checkId: string) => Promise<WorkflowSaveAnswer>;
  /** Reveals a run folder `toolStart` answered with in the file manager. */
  readonly revealToolFolder: (projectPath: string) => Promise<WorkflowActionAnswer>;
  /**
   * Continues the folder's last run at the first step that is not done. With `runId`, the run the user
   * picked: refused when a newer run has replaced it as the folder's last one.
   */
  readonly workflowResume: (projectPath: string, workflow?: string, runId?: string) => Promise<WorkflowStartAnswer>;
  /**
   * Closes the run's stream after writing `cancel`; the CLI ends it as `stdin-closed`. On a run paused on an approval it
   * releases the project instead, so the next queued run starts. A no-op otherwise.
   */
  readonly workflowStop: (projectPath: string) => Promise<WorkflowActionAnswer>;
  /** `workflow answer`: records the choice at an approval step. The caller then resumes the run with `workflowResume`. */
  readonly workflowAnswer: (projectPath: string, step: string, choice: string, notes: string) => Promise<WorkflowActionAnswer>;
  /** The latest state of the folder's run in this session, or `null` when none ran. */
  readonly workflowSnapshot: (projectPath: string) => Promise<WorkflowSnapshot | null>;
  /** `workflow status`: the stored record of the folder's last run, across app launches. With `runId`, that run's kept record (`--run`). */
  readonly workflowStatus: (projectPath: string, workflow?: string, runId?: string) => Promise<OperationResult<WorkflowStatus>>;
  /** `workflow history`: the machine's runs, filtered and paged by the CLI. Each entry's folder becomes one the calls on a past run accept. */
  readonly workflowHistory: (query: WorkflowHistoryQuery) => Promise<OperationResult<WorkflowHistory>>;
  /** `workflow outputs`: what a listed project's runs left, grouped by workflow. */
  readonly workflowOutputs: (projectPath: string) => Promise<OperationResult<WorkflowOutputs>>;
  /**
   * Registers a file `workflowOutputs` listed for this project (its `path`, relative to the project) under an id for
   * `openWorkflowOutput`. Refused unless the file's real path is a regular file inside the project folder.
   */
  readonly workflowOutputFile: (projectPath: string, path: string) => Promise<WorkflowOutputFileAnswer>;
  /** Opens a file `workflowOutputFile` returned, like every other file card: `preview` in the app's window, `system` for other kinds. */
  readonly openWorkflowOutput: (id: string, mode: FileOpenMode) => Promise<WorkflowActionAnswer>;
  /** A thumbnail of an image output of the project, by its listed `path`. Spawns nothing visible; `{ ok: false }` for anything else. */
  readonly workflowOutputPreview: (projectPath: string, path: string) => Promise<WorkflowInputPreview>;
  /** Shows a listed output, file or folder (a `step: null` item included), in the file manager. */
  readonly revealWorkflowOutput: (projectPath: string, path: string) => Promise<WorkflowActionAnswer>;
  /** What holds a listed project: a run this app supervises, or one it does not. */
  readonly workflowBusy: (projectPath: string) => Promise<WorkflowBusy>;
  /** The inputs, options and AI tool of a past tool run, the files registered under new ids for the intake to prefill. Never starts anything. */
  readonly workflowRunAgainInputs: (ref: WorkflowRunRef) => Promise<WorkflowRunAgainAnswer>;
  /** The queue as it is now; later changes arrive on `onWorkflowQueue`. */
  readonly workflowQueueList: () => Promise<readonly WorkflowQueueEntry[]>;
  /** Removes a `queued` or `not-started` entry. An unknown id answers `{ ok: false }`. */
  readonly workflowQueueRemove: (id: string) => Promise<WorkflowActionAnswer>;
  /** Runs the checks again for a `not-started` entry: starts it, queues it again at the end of its project's line, or keeps it with the new reason. */
  readonly workflowQueueRetry: (id: string) => Promise<WorkflowActionAnswer>;
  /** The whole queue, after every change. */
  readonly onWorkflowQueue: (listener: (entries: readonly WorkflowQueueEntry[]) => void) => () => void;
  /** `workflow status --all`: the registered projects that hold a run, each folder offered for the workflow calls. */
  readonly workflowRuns: () => Promise<OperationResult<WorkflowRunRows>>;
  /** `workflow artifact`: the documents a step produced. */
  readonly workflowArtifact: (projectPath: string, step: string, workflow?: string, runId?: string) => Promise<OperationResult<WorkflowArtifacts>>;
  /** Shows one artifact in the OS file manager. */
  readonly revealWorkflowArtifact: (projectPath: string, step: string, key: string, workflow?: string, runId?: string) => Promise<WorkflowActionAnswer>;
  /**
   * Previews one `.html` artifact in a sandboxed window of this app with no network (label it
   * "Preview", not "Open in browser"). A Markdown artifact is refused; it is shown, copied or revealed instead.
   */
  readonly openWorkflowArtifact: (projectPath: string, step: string, key: string, workflow?: string, runId?: string) => Promise<WorkflowActionAnswer>;
  /** Puts one artifact's text on the clipboard. */
  readonly copyWorkflowArtifact: (projectPath: string, step: string, key: string, workflow?: string) => Promise<WorkflowActionAnswer>;
  /**
   * A thumbnail of one image in a directory artifact (a logo kit), rendered by the main process from
   * a path the CLI named for that step. `{ ok: false }` for anything it will not render. Never a path.
   */
  readonly workflowArtifactPreview: (projectPath: string, step: string, key: string, file: string, workflow?: string, runId?: string) => Promise<WorkflowInputPreview>;
  /** Saves one file of a directory artifact where the user chooses in a system save dialog; the chosen path never comes back. */
  readonly saveWorkflowArtifactFile: (projectPath: string, step: string, key: string, file: string, workflow?: string) => Promise<WorkflowSaveAnswer>;
  /** Saves a directory artifact as one .zip where the user chooses in a system save dialog; the chosen path never comes back. */
  readonly saveWorkflowArtifactZip: (projectPath: string, step: string, key: string, workflow?: string) => Promise<WorkflowSaveAnswer>;
  /** Called with every event of every run, in order, until unsubscribed. */
  readonly onWorkflowEvent: (listener: (message: WorkflowEventMessage) => void) => () => void;

  // Local Docker (ADR-0081). The renderer names a registered project id; the main process resolves its
  // folder, runs the `devteam docker` leaf, asks for confirmation in native dialogs, and starts a stack only through `dockerUp` after one.
  /**
   * `docker status --orphans`, plus the main process's cached `docker project` read. `refreshProject` reads it again (when the tab
   * opens, after a map save, after each Up or Down); a poll leaves it out. Read-only.
   */
  readonly dockerStatus: (projectId: ProjectId, refreshProject?: boolean) => Promise<OperationResult<DockerStatusAnswer>>;
  /** `docker usage`. Read-only. */
  readonly dockerUsage: (projectId: ProjectId) => Promise<OperationResult<DockerUsage>>;
  /** `docker logs <service>`; `service` must be one of this checkout's services from the last status, `tail` is clamped to 1-2000. */
  readonly dockerLogs: (projectId: ProjectId, service: string, tail: number, errorsOnly: boolean) => Promise<OperationResult<DockerLogs>>;
  /** Stops this checkout's stacks after a native confirmation; volumes are kept. */
  readonly dockerStop: (projectId: ProjectId) => Promise<OperationResult<DockerActionAnswer<DockerStopBody>>>;
  /** Removes orphan stacks after native confirmations; `wantVolumes` only adds a second confirmation. */
  readonly dockerCleanOrphans: (projectId: ProjectId, wantVolumes: boolean) => Promise<OperationResult<DockerActionAnswer<DockerCleanBody>>>;
  /**
   * `docker up`: `stackProject` is `null` (this checkout's own stack, or a new one) or a stack of the last status. Main runs the
   * preview, asks in a native dialog listing the folder, compose files, services and risks, then applies the previewed name.
   */
  readonly dockerUp: (projectId: ProjectId, stackProject: string | null, operationId: string) => Promise<OperationResult<DockerActionAnswer<DockerUpBody>>>;
  /**
   * `docker down` for one stack of the last status, after a native dialog naming it. Volumes and images are kept. Like `dockerUp`,
   * the compose output is pushed on `onDockerOutput` under the `operationId` the renderer made (a UUID); the call resolves with the result.
   */
  readonly dockerDown: (projectId: ProjectId, stackProject: string, operationId: string) => Promise<OperationResult<DockerActionAnswer<DockerDownBody>>>;
  /** Called with every output line of the Up or Down this window started, in order, until unsubscribed. */
  readonly onDockerOutput: (listener: (message: DockerOutputMessage) => void) => () => void;
  /** Opens `http://localhost:<hostPort>` of a port in the last status, in the OS browser; anything else is refused. */
  readonly dockerOpenPort: (projectId: ProjectId, service: string, hostPort: number) => Promise<DockerOpenPortAnswer>;
  /** `docker map --apply`: relative compose paths (ADR-0085) or `{ clear: true }`. Edits `.dev-team-agents/project.json`, which the user commits. */
  readonly dockerMap: (projectId: ProjectId, request: DockerMapRequest) => Promise<OperationResult<DockerMapBody>>;

  // Per-project Git tab. Every call is a read: no channel can cause a git write. The renderer names a project id
  // and values the main process re-validates against the last bodies it returned (worktree, ref, sha, path, query).
  /** `git worktrees`. Also the list `gitStatus`/`gitBranches`/`gitLog` accept a worktree path from. */
  readonly gitWorktrees: (projectId: ProjectId) => Promise<OperationResult<GitWorktrees>>;
  /** `git status` of a worktree listed by the last `gitWorktrees`. */
  readonly gitStatus: (projectId: ProjectId, worktree: string) => Promise<OperationResult<GitStatus>>;
  /** `git branches` relative to a listed worktree. */
  readonly gitBranches: (projectId: ProjectId, worktree: string) => Promise<OperationResult<GitBranches>>;
  /** `git log`: `request.ref` must be a branch of the last `gitBranches`; `request.query` is 1-200 characters. */
  readonly gitLog: (projectId: ProjectId, worktree: string, request: GitLogRequest) => Promise<OperationResult<GitLogPage>>;
  /** `git commit` of a 40- or 64-character hex sha. */
  readonly gitCommit: (projectId: ProjectId, sha: string) => Promise<OperationResult<GitCommitDetail>>;
  /** `git diff` of one file; `path` must be in the file list of that commit or of the last status. */
  readonly gitDiff: (projectId: ProjectId, worktree: string, target: GitDiffTarget, path: string) => Promise<OperationResult<GitDiff>>;
  /** `git prs`. */
  readonly gitPrs: (projectId: ProjectId, state: GitPrState) => Promise<OperationResult<GitPrs>>;
  /** Opens the pull request with this number from the last `gitPrs`, in the OS browser; anything else is refused. */
  readonly gitOpenPr: (projectId: ProjectId, number: number) => Promise<GitOpenPrAnswer>;
  /** `git cleanup` (preview, deletes nothing). Its body is what `gitCleanupApply` is checked against. */
  readonly gitCleanupPreview: (projectId: ProjectId) => Promise<OperationResult<GitCleanupPreviewAnswer>>;
  /**
   * `git cleanup --apply`: only the digest and the names and paths of this project's last preview, from a focused window.
   * Deletes local branches, linked worktrees and, through the GitHub integration, merged remote branches.
   */
  readonly gitCleanupApply: (projectId: ProjectId, selection: GitCleanupSelection) => Promise<OperationResult<GitCleanup>>;
}

export type NotificationLevel = 'info' | 'warning' | 'critical';

/** A record from `devteam notifications list|watch`, camel-cased at the boundary. */
export interface QueuedNotification {
  readonly id: string;
  readonly level: NotificationLevel;
  /** Stable identifier the hook chose, e.g. `context.critical`. */
  readonly code: string;
  /** Already in the user's language — the hook rendered it. */
  readonly message: string;
  /** Epoch seconds. */
  readonly ts: number;
  readonly projectId: ProjectId;
  readonly sessionId: string;
  /** Epoch seconds; 0 = never expires. */
  readonly expiresAt: number;
  readonly seen: boolean;
  /** The autopilot run a `autopilot.finished` notification reports; absent on every other code. */
  readonly runId?: string;
  /** The branch of that run; absent on every other code. */
  readonly branch?: string;
}

export interface AppNotification extends QueuedNotification {
  /** The app's name for the project, or its directory's basename — never the UUID. */
  readonly projectName: string;
}

export type NotificationStreamStatus =
  /** No CLI resolved yet, or the stream is being started. */
  | 'starting'
  /** `ready` arrived; every new notification is shown as it lands. */
  | 'live'
  /** The stream ended unexpectedly; it restarts after a backoff. */
  | 'retrying'
  /** It cannot run at all — no CLI, or the store needs a migration first. */
  | 'unavailable';

export interface NotificationFeed {
  readonly status: NotificationStreamStatus;
  /** Why the status is not `live`, in plain language; null when it is. */
  readonly detail: string | null;
  /** Newest first, capped. Everything received this app session, shown or not. */
  readonly items: readonly AppNotification[];
  /** Received since the bell was last opened. */
  readonly unread: number;
  readonly paused: boolean;
}

/** What `app.getLoginItemSettings()` reports, reduced to what the UI must say. */
export type LoginItemStatus =
  | 'enabled'
  | 'disabled'
  /** macOS 13+: registered, but the user must approve it in System Settings. */
  | 'requires-approval'
  /** macOS 13+: the OS did not record it — typical of an unsigned build. */
  | 'not-registered'
  /** Development build: `electron .` has no bundle to register. */
  | 'unsupported';

export interface BackgroundSettings {
  /** What the user chose. */
  readonly openAtLogin: boolean;
  /** What the OS says, which is what the UI shows — never the choice alone. */
  readonly loginItemStatus: LoginItemStatus;
  readonly detail: string | null;
}

// ── the task board (ADR-0018) ─────────────────────────────────────────────────

export type BoardColumn = 'todo' | 'in_progress' | 'in_review' | 'pr_created' | 'done';
/** `unknown`: the CLI sent no review state this app knows; the card claims nothing about the result. */
export type BoardReviewState = 'pending' | 'findings' | 'unread' | 'unknown';
export type BoardSessionStatus = 'active' | 'idle' | 'ended';

export interface BoardCounts {
  readonly todo: number;
  readonly in_progress: number;
  /** Tasks in the review window; 0 when an older CLI does not emit the field. */
  readonly in_review: number;
  /** Finished tasks whose pull/merge request is open; 0 when an older CLI does not emit the field. */
  readonly pr_created: number;
  readonly done: number;
  readonly total: number;
}

export type BoardPrKind = 'pr' | 'mr';
export type BoardPrState = 'open' | 'merged';

/** The pull request (`pr`) or merge request (`mr`) a task shipped in. `url` is the CLI's rebuilt, validated URL. */
export interface BoardTaskPr {
  readonly kind: BoardPrKind;
  readonly number: number;
  readonly url: string;
  readonly state: BoardPrState;
}

/** A pull/merge request of a session, for its chip. */
export interface BoardSessionPr extends BoardTaskPr {
  readonly head: string | null;
}

export type BoardRefSystem = 'jira' | 'github';

/** An issue the task refers to: `PROJ-12` (Jira) or `owner/repo#45` (GitHub). */
export interface BoardRef {
  readonly system: BoardRefSystem;
  readonly key: string;
  readonly url: string;
}

/** What a link host may be used for; the CLI decides, and the app re-checks every link against it. */
export type BoardLinkKind = 'github_pr' | 'github_issue' | 'gitlab_mr' | 'jira';

export interface BoardLinkHost {
  readonly host: string;
  readonly kinds: readonly BoardLinkKind[];
  /** Jira Server context path (`/jira`); absent means the host root. Never set on GitHub or GitLab entries. */
  readonly base_path?: string;
}

/** A task's review window; `findings` is null until a result is read. `since` is epoch seconds. */
export interface BoardReview {
  readonly state: BoardReviewState;
  readonly findings: number | null;
  readonly since: number;
}

export type BoardTaskKind = 'agent' | 'todo' | 'direct';

/** One turn of a `direct` task: an excerpt of the prompt that triggered the work. */
export interface BoardTurn {
  /** At most 100 characters, secret-redacted by the CLI; empty when the prompt was not captured. */
  readonly text: string;
  /** Epoch seconds. */
  readonly at: number;
}

/** One task, as `devteam tasks list|watch --json` derives it. Epoch fields are seconds. */
export interface BoardTask {
  readonly key: string;
  readonly content: string;
  readonly owner: string;
  readonly agent_type: string | null;
  readonly status: string;
  readonly column: BoardColumn;
  readonly created_at: number;
  /** When the task entered its current status; "time in column" is `now - status_since`. */
  readonly status_since: number;
  readonly completed_at: number | null;
  /** Seconds spent per status (`pending`, `in_progress`, `completed`, ...). */
  readonly durations: Readonly<Record<string, number>>;
  readonly stale: boolean;
  readonly abandoned: boolean;
  /**
   * `agent` for a spawned sub-agent run, `direct` for the one card of work the main session did
   * itself, `todo` otherwise (and for a CLI that predates the field or sends an unknown kind).
   */
  readonly kind: BoardTaskKind;
  /** An agent task whose run failed; false for a CLI that predates the field. */
  readonly failed: boolean;
  /**
   * An agent task cut off before it finished (Esc, a timeout, a thrown `task`); false for a CLI
   * that predates the field. It is not a success: the card says so next to where Failed would sit.
   */
  readonly interrupted: boolean;
  /** Null when the task is not in review (and for a CLI that predates the review window). */
  readonly review: BoardReview | null;
  /**
   * The linked worktree the task was started in; null in the main checkout (and for a CLI that
   * predates the field).
   */
  readonly worktree: BoardWorktree | null;
  /** The prompts behind a `direct` task, oldest first (at most 20); empty for other kinds and older CLIs. */
  readonly turns: readonly BoardTurn[];
  /** The PR/MR the task is a member of; null when none (and for a CLI that predates the field). */
  readonly pr: BoardTaskPr | null;
  /** Issue-tracker references; empty when none (and for a CLI that predates the field). */
  readonly refs: readonly BoardRef[];
}

export interface BoardWorktree {
  /** Relative to the main checkout when it lives under it (`.worktrees/feat/x`), else absolute. */
  readonly path: string;
  readonly branch: string | null;
}

export interface BoardSession {
  readonly session_id: string;
  /** The title the provider shows for the session; `null` when it has none or the CLI predates it. */
  readonly title: string | null;
  /** `claude`, `codex` or `opencode` today; kept open so a new provider degrades to a generic icon. */
  readonly provider: string;
  readonly branch: string | null;
  readonly cwd: string;
  readonly status: BoardSessionStatus;
  readonly created_at: number;
  readonly last_activity_at: number;
  readonly ended_at: number | null;
  /** A single-line shell command the CLI composed; `null` when the shape did not validate. */
  readonly resume_command: string | null;
  readonly counts: BoardCounts;
  /** Empty for a CLI that predates the field. */
  readonly prs: readonly BoardSessionPr[];
  readonly tasks: readonly BoardTask[];
}

export interface BoardProject {
  readonly project_id: ProjectId;
  readonly root: string;
  readonly providers: readonly string[];
  readonly sessions_total: number;
  readonly sessions_active: number;
  readonly counts: BoardCounts;
  readonly stale: number;
  readonly abandoned: number;
  /** Tasks in review with findings; 0 from an older CLI. */
  readonly with_findings: number;
  /** Epoch seconds the CLI computed this view at; absent from an older CLI. Live figures grow from it. */
  readonly as_of?: number;
  readonly last_activity_at: number;
  /** Hosts this project's links may point at, per kind; empty from an older CLI (no link opens). */
  readonly link_hosts: readonly BoardLinkHost[];
  readonly sessions: readonly BoardSession[];
  /** App-derived, not from the CLI: tasks of sessions the parser dropped whole; absent when none. */
  readonly droppedTasks?: number;
}

export type BoardStreamStatus = 'starting' | 'live' | 'retrying' | 'unavailable';

/** What the main process keeps and pushes: the latest snapshot of every project with tasks. */
export interface BoardFeed {
  readonly status: BoardStreamStatus;
  /** Why the status is not `live`, in plain language; null when it is. */
  readonly detail: string | null;
  /** Newest activity first. Only projects with at least one task are ever here. */
  readonly projects: readonly BoardProject[];
  /** Set only on the answer to a manual refresh whose one-shot `list` failed; never pushed or stored. */
  readonly refreshError?: string;
}

// ── the canvas: the task graph (`devteam tasks graph`, schema 1) ─────────────

export type GraphGroupKind = 'session' | 'turn';
export type GraphNodeKind = 'main' | 'agent' | 'review' | 'builtin';
export type GraphEdgeKind = 'spawn' | 'produced' | 'reviewed';
/** `idle`: only a main node, for a session that is open but doing nothing. */
export type GraphNodeStatus = 'running' | 'idle' | 'completed' | 'failed' | 'interrupted';
export type GraphPromptOrigin = 'user' | 'model' | 'unknown';
export type GraphFindingSeverity = 'BLOCKING' | 'SUGGESTION' | 'NITPICK' | 'QUESTION';
export type GraphFindingDisposition = 'open' | 'resolved' | 'deferred' | 'not_done' | 'unknown';

export interface GraphTodo { readonly key: string; readonly content: string; readonly status: string; }
export interface GraphFindingDetail {
  readonly id: string;
  readonly severity: GraphFindingSeverity;
  readonly disposition: GraphFindingDisposition;
  readonly title: string;
  readonly location: string | null;
}

export interface GraphGroup {
  readonly id: string; readonly kind: GraphGroupKind; readonly parent: string | null; readonly label: string;
  readonly provider: string | null; readonly status: BoardSessionStatus | null; readonly branch: string | null;
  readonly command: string | null; readonly at: number | null;
  /** Redacted and bounded by the CLI; never a full prompt. */
  readonly prompt_excerpt: string | null; readonly prompt_origin: GraphPromptOrigin;
  readonly started_at: number | null; readonly ended_at: number | null;
  readonly prs: readonly BoardSessionPr[]; readonly tokens: number; readonly usage_complete: boolean;
  /** The top session this frame belongs to; null from a CLI that predates the field. */
  readonly session_id: string | null;
  /** An estimate from published model rates; absent rather than zero when it cannot be priced. */
  readonly cost?: CostEstimate | undefined;
}

export interface GraphNode {
  readonly id: string; readonly kind: GraphNodeKind; readonly group: string; readonly label: string | null;
  readonly agent: string | null; readonly description: string | null; readonly persona: 'orchestrator' | null;
  readonly status: GraphNodeStatus | null; readonly model: string | null;
  readonly started_at: number | null; readonly ended_at: number | null; readonly duration_s: number;
  readonly tokens: number; readonly subtree_tokens: number; readonly usage_complete: boolean;
  readonly findings: number | null; readonly background: boolean; readonly last_output: string | null;
  /** Structured review findings when the provider supplied them; absent details are never inferred. */
  readonly finding_details: readonly GraphFindingDetail[];
  readonly task_key: string | null; readonly worktree: BoardWorktree | null; readonly pr: BoardTaskPr | null;
  readonly todos: readonly GraphTodo[];
  /** The top session the node is drawn in; null from a CLI that predates the field. */
  readonly session_id: string | null;
  /**
   * The board record `task_key` belongs to: the top session, or a child session (opencode) / child
   * thread (Codex) folded into it. Links and "Show on board" resolve against this, never the frame.
   */
  readonly record_id: string | null;
  /** The provider's spawn id (`tool_use_id` / `callID`); null for the main node and id-less board tasks. */
  readonly spawn_id: string | null;
  readonly cost?: CostEstimate | undefined;
  /** The node plus all descendants; main nodes have no own activity cost. */
  readonly subtree_cost?: CostEstimate | undefined;
  readonly model_costs?: readonly ModelCost[] | undefined;
}

export type CostState = 'known' | 'partial' | 'unknown';
export interface CostEstimate {
  readonly known_usd: string | null;
  readonly state: CostState;
  readonly priced_tokens: number | null;
  readonly total_tokens: number | null;
  readonly basis: 'snapshot' | 'legacy_current_catalog' | 'unavailable';
  readonly source: string | null;
  readonly as_of: string | null;
}
export interface ModelCost extends CostEstimate {
  readonly provider: string;
  readonly model: string;
  /** How many usage segments were merged into this entry; absent from older CLIs. */
  readonly calls?: number | undefined;
}
export interface ProjectMetricCoverage { readonly priced: number; readonly total: number; readonly percent: number | null; }
export interface ProjectMetricTrend extends CostEstimate { readonly label: string; readonly tokens: number | null; readonly activities: number; }
export interface ProjectMetricTrendPeriod { readonly from: string; readonly to: string; readonly granularity: 'day' | 'month' | 'year'; readonly timezone: 'UTC'; }
export interface ProjectMetricRange { readonly from: string; readonly to: string; }
export interface ProjectMetricCostRow extends CostEstimate {
  readonly id: string; readonly label: string; readonly status: string; readonly tokens: number | null; readonly agent?: string | null;
}
export interface ProjectMetricDistribution extends CostEstimate {
  readonly name: string; readonly tokens: number | null; readonly activities: number; readonly sessions: number;
  readonly average_tokens_completed: number | null; readonly average_cost_completed: CostEstimate;
  readonly pricing_coverage: ProjectMetricCoverage;
}
export interface ProjectMetrics {
  readonly as_of: string | null;
  readonly history_started_at: string | null;
  readonly summary: { readonly average_tokens_completed: number | null; readonly average_cost_completed: CostEstimate; readonly average_cost_denominator: number; readonly average_token_denominator: number; readonly total_tokens: number | null; readonly total_cost: CostEstimate; readonly completed_activities: number; readonly all_activities: number; };
  readonly coverage: { readonly usage: ProjectMetricCoverage; readonly pricing: ProjectMetricCoverage };
  readonly trend: readonly ProjectMetricTrend[];
  readonly trend_period: ProjectMetricTrendPeriod | null;
  readonly status_costs: readonly ProjectMetricCostRow[];
  readonly providers: readonly ProjectMetricDistribution[];
  readonly models: readonly ProjectMetricDistribution[];
  readonly top_completed: readonly ProjectMetricCostRow[];
  readonly top_completed_excluded: number;
  readonly agents: readonly ProjectMetricDistribution[];
  readonly devteam_agents: readonly ProjectMetricDistribution[] | null;
  readonly percentiles: { readonly p50_tokens: number | null; readonly p90_tokens: number | null; readonly p50_cost: CostEstimate; readonly p90_cost: CostEstimate; readonly denominator: number; };
  readonly cache_savings: CostEstimate & { readonly saved_usd: string | null; readonly cached_tokens: number | null; };
  readonly pricing: { readonly source: string | null; readonly as_of: string | null; readonly basis: string | null; };
  readonly trace_coverage: { readonly included: number; readonly excluded: number; readonly size_limit: number; };
}

export type ProjectMetricsResult =
  | { readonly ok: true; readonly metrics: ProjectMetrics }
  | { readonly ok: false; readonly reason: 'unsupported' | 'unavailable' | 'error'; readonly detail: string | null };

export interface GraphEdge { readonly id: string; readonly from: string; readonly to: string; readonly kind: GraphEdgeKind; }

export interface TaskGraph {
  readonly schema: number; readonly project_id: ProjectId; readonly as_of: number; readonly truncated: boolean;
  readonly notices: readonly string[]; readonly groups: readonly GraphGroup[];
  readonly nodes: readonly GraphNode[]; readonly edges: readonly GraphEdge[];
}

export type TaskGraphResult =
  | { readonly ok: true; readonly graph: TaskGraph }
  | { readonly ok: false; readonly reason: 'unsupported' | 'unavailable' | 'error'; readonly detail: string | null };

/** Main → renderer push: one project's latest graph result. */
export interface TaskGraphUpdate {
  readonly projectId: ProjectId;
  readonly result: TaskGraphResult;
}

/**
 * A request to open one link of the board. Ids only, never a URL: the main process looks the
 * link up in its own latest snapshot and validates it before the OS browser sees it.
 */
export interface OpenTaskLinkRequest {
  readonly project_id: string;
  readonly session_id: string;
  /** `null` for a link on a session chip (`type: 'pr'` indexes `session.prs`). */
  readonly task_key: string | null;
  /**
   * `pr`: the task's own PR/MR (index 0) or a session PR; `ref`: `task.refs[index]`. `expect` is
   * the number (`"12"`) or key (`"PROJ-3"`, `"o/r#4"`) the badge showed: a snapshot that moved
   * between render and click resolves to another link, and that one is refused, never opened.
   */
  readonly link: { readonly type: 'pr' | 'ref'; readonly index: number; readonly expect: string };
}

export type OpenTaskLinkAnswer = { readonly ok: true } | { readonly ok: false; readonly message: string };

/** App-local (`settings.json`); never a `preferences.json` key. */
export interface BoardSettings {
  /** An in-progress task older than this, in a live session, is flagged stale. */
  readonly staleAfterMinutes: number;
  /**
   * Done tasks, ended sessions and finished canvas turns are hidden this many hours after they
   * finished (hidden, never deleted). Stored under `boardDoneRetentionHours`; the earlier
   * `boardDoneRetentionDays` key is no longer read, so every install starts at the 24-hour default.
   */
  readonly doneRetentionHours: number;
  /** A "Direct work" card left in To Do (a turn that only read) is hidden after this long idle. */
  readonly directTodoTtlHours: number;
}

export type BoardSettingsAnswer =
  | { readonly ok: true; readonly settings: BoardSettings }
  | { readonly ok: false; readonly message: string };

/** The bounds `boardSettings` enforces; shared so the form and the main process agree. */
export const BOARD_SETTING_BOUNDS = {
  staleAfterMinutes: { min: 5, max: 1440, fallback: 60 },
  doneRetentionHours: { min: 1, max: 8760, fallback: 24 },
  directTodoTtlHours: { min: 1, max: 720, fallback: 24 },
} as const;

// ── account (ADR-0029) ───────────────────────────────────────────────────────

/** `entitlement.status` of the `auth` documents. Anything else is read as `invalid`. */
export type EntitlementStatus =
  | 'active'
  | 'trial'
  | 'trial_expired'
  | 'banned'
  | 'needs_online_check'
  | 'signed_out'
  | 'invalid';

export interface AuthEntitlement {
  readonly status: EntitlementStatus;
  readonly reason: string | null;
  readonly features: readonly string[];
  /** Unix seconds, or `null`. */
  readonly trial_ends_at: number | null;
  readonly expires_at: number | null;
}

export interface AuthAccount {
  readonly id: string;
  readonly email: string | null;
  readonly display_name: string | null;
  readonly provider: string | null;
}

/**
 * `auth status`, `auth check` and every sign-in's document. **No token is part of it** and the
 * app never asks for one: the session belongs to the CLI.
 */
export interface AuthState {
  readonly signed_in: boolean;
  readonly account: AuthAccount | null;
  readonly entitled: boolean;
  readonly entitlement: AuthEntitlement;
  /** `false` while the last online check did not succeed; the cached licence was used. */
  readonly online_ok: boolean | null;
  readonly secret_backend_insecure: boolean;
  readonly warnings: readonly string[];
  readonly gate_mode: AuthGateMode;
}

/** `auth otp start`, `auth password reset --send-code`, `auth delete --send-code`. */
export interface AuthSent {
  readonly sent: boolean;
}

export interface AuthIdentity {
  readonly id: string | null;
  readonly provider: string;
  readonly email: string | null;
}

/** `auth profile show`. */
/** Where an account's picture comes from; `initials` means there is none. */
export type AuthAvatarSource = 'google' | 'github' | 'initials';

/**
 * What `auth profile avatar show` answers: the CLI's cache folder and the file in it, which only
 * main ever reads. Both are paths, so neither ever crosses to the renderer.
 */
export interface AuthAvatarAnswer {
  readonly source: AuthAvatarSource;
  readonly path: string | null;
  readonly root: string | null;
  readonly updated_at: string | null;
}

/**
 * The picture the screens show: a `data:image/png` URL main made from the CLI's cached file
 * (a centred 256 px square), or `null` when there is none, in which case initials are shown.
 */
export interface AuthAvatarImage {
  readonly src: string | null;
  readonly source: AuthAvatarSource;
}

export interface AuthProfile {
  readonly id: string;
  readonly email: string | null;
  readonly display_name: string | null;
  readonly signup_method: string | null;
  readonly identities: readonly AuthIdentity[];
  /** An address an email change is waiting on, or `null`. */
  readonly pending_email: string | null;
}

export interface AuthDisplayName {
  readonly display_name: string;
}

export interface AuthEmailChanged {
  readonly confirmed: boolean;
  readonly email: string | null;
}

export interface AuthPasswordChanged {
  readonly changed: boolean;
  readonly other_sessions_revoked: boolean;
}

export interface AuthIdentityLinked {
  readonly linked: string;
  readonly identities: readonly AuthIdentity[];
}

export interface AuthIdentityUnlinked {
  readonly unlinked: string;
}

export interface AuthDeleted {
  readonly deleted: boolean;
}

export interface AuthLoggedOut {
  readonly signed_in: boolean;
  /** `false` when the server could not be reached to revoke the session; it was removed here. */
  readonly server_revoked: boolean | null;
}

/** The password sign-up is waiting for the emailed code, which {@link DevteamBridge.authPasswordSignUpFinish} sends. */
export interface AuthSignUpPending {
  readonly pending: true;
}

// ── project workflows (ADR-0073) ─────────────────────────────────────────────

/** One step of a workflow definition, as `workflow list` reports it. */
export interface WorkflowStepDefinition {
  readonly id: string;
  readonly title: string;
  /** Display text only (ADR-0073), never a stored estimate. `null` when the definition gives none. */
  readonly approx_minutes: number | null;
  /** `builtin` for a step the CLI runs itself, `command` for one a provider runs; others are shown as given. */
  readonly kind: string;
  /** `true` for a step the pre-run check reads (ADR-0120). Absent when the CLI does not list it. */
  readonly clarify?: boolean;
}

/** One kind of client file a workflow asks for. */
export interface WorkflowInputDefinition {
  readonly key: string;
  readonly label: string;
  /** Fewest files the workflow needs for this key; `0` means optional. */
  readonly min: number;
  /** Lowercase, without the dot. */
  readonly extensions: readonly string[];
}

/** One value an option may take. The label is the CLI's own text, shown as text. */
export interface WorkflowOptionChoice {
  readonly value: string;
  readonly label: string;
}

/** A choice the workflow asks before it runs (ADR-0086), sent as `--option key=value`. */
export interface WorkflowOptionDefinition {
  readonly key: string;
  readonly label: string;
  readonly default: string;
  readonly choices: readonly WorkflowOptionChoice[];
}

/** Whether a workflow creates a project (`project`) or runs standalone in a bound folder (`tool`, ADR-0092). */
export type WorkflowKind = 'project' | 'tool';

export interface WorkflowDefinition {
  readonly name: string;
  /** Absent from a CLI that predates ADR-0092; the parser fills it, so a reader may rely on it. */
  readonly kind?: WorkflowKind;
  readonly title: string;
  readonly description: string | null;
  readonly steps: readonly WorkflowStepDefinition[];
  readonly inputs: readonly WorkflowInputDefinition[];
  /** Absent from a CLI that predates ADR-0086; the parser always fills it, so a reader may rely on it. */
  readonly options: readonly WorkflowOptionDefinition[];
}

export interface WorkflowList {
  readonly workflows: readonly WorkflowDefinition[];
  /**
   * What the CLI can do beyond the first workflow contract (`history`, `outputs`, `run-ref`, `label`, `origin`,
   * `stop-cause`). A CLI that predates the key reads as `[]`; an unknown value is ignored by readers (ADR-0094).
   */
  readonly features?: readonly string[];
}

export interface WorkflowCheck {
  readonly id: string;
  readonly ok: boolean;
  readonly message: string;
  /** What fixes a failed check: an instruction, or numbered steps one per line, shown as text. `null` when there is none. */
  readonly fix: string | null;
  /** A command the person runs in a terminal as part of that fix, offered with a copy button. Absent or `null` for most checks. */
  readonly command?: string | null;
  /** A stable code for why a check failed (`unbound`, `no-git`, `provider-unbound`). Absent from an older CLI. */
  readonly reason?: string;
}

/** `workflow preflight`. Start is enabled only when `ready`. */
export interface WorkflowPreflight {
  readonly ready: boolean;
  readonly checks: readonly WorkflowCheck[];
}

export type WorkflowVisibility = 'private' | 'public';

/**
 * What the intake screen sends to preflight and to start. `path` is a folder
 * `chooseWorkflowFolder` handed back; each id in `inputs` is one `chooseWorkflowInputs`
 * returned. Main resolves them to paths; none of them crosses the bridge.
 */
export interface WorkflowRequest {
  readonly workflow: string;
  readonly path: string;
  readonly provider: Provider;
  /** `owner/name` on GitHub. */
  readonly repository: string;
  readonly visibility: WorkflowVisibility;
  /** How the framework is bound into the new project; the CLI's own default is `auto`. */
  readonly mode: BindMode;
  /** Input key to the file ids chosen for it. */
  readonly inputs: Readonly<Record<string, readonly string[]>>;
  /** Option key to the chosen value, one entry per option the definition lists. */
  readonly options: Readonly<Record<string, string>>;
  /** The run's label with the repeated-label suffix already applied: 1 to 80 characters, no control characters. Absent: the CLI's default. */
  readonly label?: string;
}

/**
 * What preflight is asked with. It may come before the form is complete, so that each part of the
 * screen can show its own check: no tool yet is `null`, no usable repository yet is `''`.
 */
export type WorkflowPreflightRequest = Omit<WorkflowRequest, 'provider' | 'repository'> & {
  readonly provider: Provider | null;
  readonly repository: string;
};

/** Where a tool's results are written: a project folder, or a run folder the CLI creates (ADR-0092). */
export type ToolDestination = 'project' | 'standalone';

/**
 * What the tool intake sends to preflight and to start (ADR-0092). For `project`, `path` is a
 * folder `chooseWorkflowFolder` or `offerWorkflowProject` handed back; for `standalone` it is
 * never read, the CLI creates the run folder. Each id in `inputs` is one `chooseWorkflowInputs`
 * returned. A tool has no repository, visibility or bind mode.
 */
export interface ToolRequest {
  readonly workflow: string;
  readonly destination: ToolDestination;
  readonly path?: string;
  readonly provider: Provider;
  readonly inputs: Readonly<Record<string, readonly string[]>>;
  readonly options: Readonly<Record<string, string>>;
  /** The run's label with the repeated-label suffix already applied: 1 to 80 characters, no control characters. Absent: the CLI's default. */
  readonly label?: string;
  /** In a project only: when the project is busy and nothing else stops the run, queue it instead of refusing (ADR-0094). */
  readonly queueIfBusy?: boolean;
  /** The pre-run check's answers (ADR-0120). Absent: the run starts as it always did. Main writes them to a temporary file for the CLI. */
  readonly answers?: ToolClarifyAnswers;
}

/** A tool preflight may come before the provider is chosen, which is `null`. */
export type ToolPreflightRequest = Omit<ToolRequest, 'provider' | 'answers'> & {
  readonly provider: Provider | null;
};

/** One question of a tool's pre-run check with the user's answer, as the CLI's answers file keeps it (ADR-0120, schema 1). */
export interface ToolClarifyItem {
  /** `<step-id>.<local-id>`. */
  readonly id: string;
  readonly step: string;
  readonly question: string;
  readonly recommended: string | null;
  /**
   * The user's text; empty when left empty, which takes the recommendation (or none) and is never asked again. `null` only
   * on a run started at the cap (**Run anyway**) for a question the user left open, which the CLI records as `cap-reached`.
   */
  readonly answer: string | null;
}

/** Every question asked so far and the number of checks already run (0 to the cap). */
export interface ToolClarifyAnswers {
  readonly round: number;
  readonly items: readonly ToolClarifyItem[];
}

/** One question a check returned, numbered within its round. */
export interface ToolClarifyQuestion {
  readonly n: number;
  readonly id: string;
  readonly step: string;
  readonly text: string;
  readonly recommended: string | null;
}

/**
 * What the intake asks `toolClarify` with: the same shape as a start, plus the check's own name (so a cancel
 * names it) and the earlier answers. A check never carries a label or a queue request.
 */
export type ToolClarifyRequest = Omit<ToolRequest, 'label' | 'queueIfBusy'> & {
  readonly checkId: string;
};

/** How a check came out. `failed` covers a refusal, a provider failure, a missing sign-in and a result that did not validate. */
export type ToolClarifyOutcome =
  | { readonly status: 'clear'; readonly round: number }
  | { readonly status: 'questions' | 'cap-reached'; readonly round: number; readonly questions: readonly ToolClarifyQuestion[] }
  /** `answer` is the session's own explanation: untrusted, bounded, one line, shown as text. */
  | { readonly status: 'failed'; readonly message: string; readonly signin: string | null; readonly answer?: string; readonly repair?: RepairKind; readonly logId?: string }
  | { readonly status: 'cancelled' };

/** The latest line of work a running check reported; the CLI's own text, shown as text. */
export interface ToolClarifyActivity {
  readonly checkId: string;
  readonly message: string;
}

/** One client file the user chose. The path stays in the main process. */
export interface WorkflowInputFile {
  readonly id: string;
  readonly name: string;
  /** Bytes. */
  readonly size: number;
}

/**
 * A small preview of one chosen client file, as a `data:image/png;base64,` URL the CSP allows.
 * `ok: false` for an id main did not hand out, a file that is gone or changed, a kind of file with
 * no preview, or a result over the size cap. Never carries a path or a name.
 */
export type WorkflowInputPreview = { readonly ok: true; readonly dataUrl: string } | { readonly ok: false };

export type WorkflowInputChoice =
  | {
      readonly chosen: true;
      readonly files: readonly WorkflowInputFile[];
      /** One sentence per file that was not accepted (wrong extension, not a file, over a cap). */
      readonly refused: readonly string[];
    }
  /** The dialog was dismissed, or the request was refused (`message` says why). */
  | { readonly chosen: false; readonly message?: string };

/** Caps `chooseWorkflowInputs` and the start request enforce. Shared so the screen can say them. */
export const WORKFLOW_INPUT_LIMITS = {
  /** Files in one choice, and files across one request. */
  maxFiles: 20,
  /** Bytes across one choice, and across one request. */
  maxTotalBytes: 100 * 1024 * 1024,
} as const;

/** The one repair a failed outcome may offer (`devteam store access --repair`). Any other value is ignored. */
export type RepairKind = 'store-access';

/** `repair` as read from the CLI: the known value, else nothing. */
export function repairKind(value: unknown): RepairKind | undefined {
  return value === 'store-access' ? value : undefined;
}

export type StoreAccessState = 'granted' | 'already-readable' | 'repaired' | 'not-applicable' | 'missing' | 'unreadable' | 'unverified' | 'failed' | 'not-set-up';

/** A folder or file `store access` could not give access to. `reason` is the CLI's code; new ones may appear. */
export interface StoreAccessProblem {
  readonly path: string;
  readonly reason: string;
}

/** `devteam store access --repair`. `detail` and `fix` are the CLI's own text, shown as text. */
export interface StoreAccessReport {
  readonly state: StoreAccessState;
  readonly changed: boolean;
  readonly detail: string | null;
  readonly fix: string | null;
  /** The core's problems, then the tool folders'; the CLI lists only some of them. */
  readonly problems: readonly StoreAccessProblem[];
  /** How many there are in all, listed or not. */
  readonly problemCount: number;
}

export type WorkflowStepStatus = 'pending' | 'running' | 'done' | 'failed' | 'needs-input' | 'interrupted';
export type WorkflowSubstepStatus = 'running' | 'done' | 'failed' | 'skipped';
export type WorkflowActivityLevel = 'info' | 'warn' | 'error';
/**
 * Why a run ended. `stdin-closed` is a stop the user asked for. A run whose child died without
 * writing `end` is reported as `failed`, with `problem` saying why.
 */
export type WorkflowEndReason = 'completed' | 'failed' | 'needs-input' | 'stdin-closed';
/** Who started a run: this app, or the CLI (ADR-0094). */
export type WorkflowOrigin = 'app' | 'cli';
/** The line main wrote on the child's stdin before closing it: the user stopped the run, or the app is quitting. */
export type WorkflowStopCause = 'cancel' | 'app-quit';

/** One layout the person may approve (ADR-0086). Label and thesis are plain text, never HTML or Markdown. */
export interface WorkflowApprovalChoice {
  readonly id: string;
  readonly label: string;
  readonly thesis: string;
}

/** The document the person can open to compare the choices: an artifact of some step. */
export interface WorkflowApprovalPreview {
  readonly step: string;
  readonly key: string;
}

/** The decision an `approval` step is waiting for. */
export interface WorkflowApproval {
  readonly step: string;
  readonly choices: readonly WorkflowApprovalChoice[];
  /** Absent when the CLI names no document to open. */
  readonly preview?: WorkflowApprovalPreview;
}

/** Longest note `workflow answer` accepts. */
export const WORKFLOW_NOTES_MAX = 2000;

export interface WorkflowStepSummary {
  readonly id: string;
  readonly title: string;
  readonly approx_minutes: number | null;
  readonly status: WorkflowStepStatus;
}

/** A finding as the doctor reports it, and whether the run repaired it. */
export interface WorkflowFinding {
  readonly level: string;
  readonly category: string;
  readonly message: string;
  readonly hint: string | null;
  readonly fixed: boolean;
}

/** `run`, `step`, `substep`, `finding`, `activity` and `end` lines of the stream, parsed. */
export type WorkflowEvent =
  | {
      readonly event: 'run';
      readonly workflow: string;
      readonly run_id: string;
      readonly steps: readonly WorkflowStepSummary[];
      /** A tool run (ADR-0092): where it writes, and the real path of that folder. Absent from a project run. */
      readonly destination?: ToolDestination;
      readonly path?: string;
      /** The run's label and who started it (ADR-0094); absent from a CLI that predates them. */
      readonly label?: string;
      readonly origin?: WorkflowOrigin;
    }
  | {
      readonly event: 'step';
      readonly step: string;
      readonly status: WorkflowStepStatus;
      /** Epoch seconds, or `null` when the step has not started or finished. */
      readonly started_at: number | null;
      readonly finished_at: number | null;
      readonly message: string | null;
      readonly repair?: RepairKind;
    }
  | {
      readonly event: 'substep';
      readonly step: string;
      readonly id: string;
      readonly title: string;
      readonly status: WorkflowSubstepStatus;
      readonly message: string | null;
    }
  | { readonly event: 'finding'; readonly step: string; readonly finding: WorkflowFinding }
  | {
      readonly event: 'approval';
      readonly step: string;
      readonly choices: readonly WorkflowApprovalChoice[];
      readonly preview?: WorkflowApprovalPreview;
    }
  | {
      readonly event: 'activity';
      /** `null` for a message about the run as a whole (preparing the folder, a warning at start). */
      readonly step: string | null;
      readonly message: string;
      readonly level: WorkflowActivityLevel;
      /** More than the line says: the command behind a shell line, or a file's full path. Text, redacted by the CLI. */
      readonly detail?: string;
      /** Set by the main process: the entry's number in the run's activity log. */
      readonly seq?: number;
    }
  | {
      readonly event: 'end';
      readonly reason: WorkflowEndReason;
      readonly failed_step: string | null;
      /** A tool run only: the paths it wrote, relative to the project (uncommitted) or, for a standalone run, to its run folder. */
      readonly written?: readonly string[];
      /** Only on an `end` main composed because the child died without writing one. */
      readonly problem?: string;
      readonly repair?: RepairKind;
      /** Which stop line the CLI read on stdin, when one stopped the run (ADR-0094). Absent from a CLI that predates it. */
      readonly stop_cause?: WorkflowStopCause | null;
    };

/** One event of one folder's run, as pushed to the renderer. */
export interface WorkflowEventMessage {
  readonly projectPath: string;
  readonly event: WorkflowEvent;
}

export interface WorkflowSubstepState {
  readonly id: string;
  readonly title: string;
  readonly status: WorkflowSubstepStatus;
  readonly message: string | null;
}

export interface WorkflowStepState extends WorkflowStepSummary {
  /** Set when the step's failure can be repaired from the app. */
  readonly repair?: RepairKind;
  readonly started_at: number | null;
  readonly finished_at: number | null;
  readonly message: string | null;
  readonly substeps: readonly WorkflowSubstepState[];
  readonly findings: readonly WorkflowFinding[];
}

export interface WorkflowActivityEntry {
  /** Increases by one per entry for the whole run, so a renderer can tell which it already has. */
  readonly seq: number;
  /** `null` for a message about the run as a whole. */
  readonly step: string | null;
  readonly message: string;
  readonly level: WorkflowActivityLevel;
  /** What the line opens when clicked; absent when the line already says everything. */
  readonly detail?: string;
}

/**
 * The latest state of one folder's run, kept by the main process for the session. A screen that
 * mounts mid-run reads it with `workflowSnapshot`, then applies `onWorkflowEvent` messages; an
 * `activity` event carries the `seq` of its entry, so one already in the snapshot is skipped.
 */
export interface WorkflowSnapshot {
  readonly projectPath: string;
  /** `null` until the stream's first line arrives. */
  readonly workflow: string | null;
  readonly run_id: string | null;
  /** A tool run only (ADR-0092), from the `run` line; absent for a project workflow. */
  readonly destination?: ToolDestination;
  /** The run's label and origin: the app's own at start, then the `run` line's (ADR-0094). */
  readonly label?: string;
  readonly origin?: WorkflowOrigin;
  /** `starting` is the time before the first `run` line. */
  readonly state: 'starting' | 'running' | 'ended';
  readonly steps: readonly WorkflowStepState[];
  /** The newest entries only; older ones are dropped past a cap. */
  readonly activity: readonly WorkflowActivityEntry[];
  /** `null` while running. */
  readonly end: {
    readonly reason: WorkflowEndReason;
    readonly failed_step: string | null;
    /** A tool run only: the paths it wrote, relative to the project (uncommitted) or, for a standalone run, to its run folder. */
    readonly written?: readonly string[];
    readonly repair?: RepairKind;
    /** The stop line behind a `stdin-closed` end: from the CLI, else what main itself wrote. */
    readonly stop_cause?: WorkflowStopCause | null;
  } | null;
  /** The decision the run stopped at, or absent / `null` when it waits for none. */
  readonly approval?: WorkflowApproval | null;
  /** Why the run ended without the CLI saying so (it could not start, or died); otherwise `null`. */
  readonly problem: string | null;
}

export type WorkflowStartAnswer =
  | { readonly started: true; readonly snapshot: WorkflowSnapshot }
  /** The project was busy and the request asked to wait: nothing ran, the entry is in the queue (ADR-0094). */
  | { readonly started: false; readonly queued: true; readonly entry: WorkflowQueueEntry }
  /** `logId` names the log main kept of a start that never named a run (`saveCheckLog`). */
  | { readonly started: false; readonly queued?: undefined; readonly message: string; readonly logId?: string };

export type WorkflowActionAnswer = { readonly ok: true } | { readonly ok: false; readonly message: string };

/** One step as the stored run record keeps it. */
export interface WorkflowRecordStep {
  readonly id: string;
  readonly status: WorkflowStepStatus;
  readonly started_at: number | null;
  readonly finished_at: number | null;
  readonly message: string | null;
  readonly repair?: RepairKind;
  /** On an approval step: what the person may choose from. */
  readonly choices?: readonly WorkflowApprovalChoice[];
  readonly preview?: WorkflowApprovalPreview;
  /** What the step reported while it ran (activity, substeps, findings), kept by the record; empty when it kept none. */
  readonly events: readonly WorkflowEvent[];
}

/** The stored record of a folder's last run. Holds no token and no file content. */
export interface WorkflowRunRecord {
  readonly workflow: string;
  readonly run_id: string;
  readonly provider: string | null;
  readonly repository: string | null;
  readonly visibility: WorkflowVisibility | null;
  /** The bind mode the run used; `null` when the record predates the field or names an unknown one. */
  readonly mode: BindMode | null;
  /** The options the run started with; empty for a record that predates them. */
  readonly options: Readonly<Record<string, string>>;
  /** The decision recorded for each approval step, by step id. */
  readonly answers: Readonly<Record<string, WorkflowRecordedAnswer>>;
  readonly steps: readonly WorkflowRecordStep[];
  /** Whether `workflow run --resume` continues this run: not finished, or recorded by an older version of the workflow. */
  readonly resumable: boolean;
  /** Set when the CLI sent no `resumable` (an older one): `resumable` is then `false` without meaning it. */
  readonly resumableUnreported?: true;
  /** ADR-0094. `label` and `origin` are `null` / absent from a record written before them. */
  readonly label?: string | null;
  readonly origin?: WorkflowOrigin;
  readonly stop_cause?: WorkflowStopCause | null;
  /** `status --run` only: input key to the copies intake made, relative to the folder. */
  readonly inputs?: Readonly<Record<string, readonly string[]>>;
  /** `status --run` only: the directory of those copies, relative to the folder. Absent from a CLI that predates it: the inputs are then unavailable. */
  readonly inputs_dir?: string;
  /** A tool run: the paths it wrote. */
  readonly written?: readonly string[];
  /** A tool run with a pre-run check (ADR-0120). Absent from a CLI that predates it. */
  readonly clarification?: WorkflowRecordedClarification | null;
}

/** What the pre-run check settled before a run, as the run record keeps it (ADR-0120). */
export interface WorkflowRecordedClarification {
  readonly rounds: number;
  readonly outcome: 'clear' | 'cap-reached' | 'skipped';
  readonly items: readonly {
    readonly id: string;
    readonly question: string;
    /** The user's text, or `null` when the item took its recommendation or none. */
    readonly answer: string | null;
    readonly source: 'answered' | 'recommendation' | 'none';
    /** The recommendation the question had, or `null`; absent from a CLI that predates the field. */
    readonly recommended?: string | null;
  }[];
}

/** One registered project that holds a run record (`workflow status --all`). */
export interface WorkflowRunRow {
  readonly project_id: string;
  readonly path: string;
  readonly workflow: string | null;
  readonly run_id: string | null;
  readonly status: string | null;
  readonly resumable: boolean;
  readonly steps_done: number;
  readonly steps_total: number;
  readonly started_at: number | null;
  readonly finished_at: number | null;
}

/** `workflow status --all`. */
export interface WorkflowRunRows {
  readonly runs: readonly WorkflowRunRow[];
}

/** What `workflow answer` stored for an approval step. */
export interface WorkflowRecordedAnswer {
  readonly choice: string;
  readonly label: string;
  readonly thesis: string;
  readonly notes: string;
  readonly answered_at: number | null;
}

/** `workflow status`: `run` is `null` when the folder never ran one. */
export interface WorkflowStatus {
  readonly run: WorkflowRunRecord | null;
}

/** One document a finished step produced. */
export interface WorkflowArtifact {
  readonly key: string;
  readonly path: string;
  readonly kind: string;
  /** The text, when the CLI included it (text under its size cap); `null` otherwise. */
  readonly content: string | null;
  /** The files of a directory artifact, when the CLI listed them; absent for any other artifact. */
  readonly files?: readonly WorkflowArtifactFile[];
  /** `true` when the CLI cut `files` short. */
  readonly truncated?: boolean;
}

/** One file inside a directory artifact. `path` is relative to the project folder. */
export interface WorkflowArtifactFile {
  /** The file's name inside the directory; never holds a path separator. */
  readonly name: string;
  readonly path: string;
  /** `image`, `markdown` or `file`. */
  readonly kind: string;
  readonly size: number;
}

/** What saving an artifact file or archive came to. `cancelled` is the user closing the dialog; it is not an error. */
export type WorkflowSaveAnswer =
  | { readonly saved: true }
  | { readonly saved: false; readonly cancelled: boolean; readonly message?: string };

export interface WorkflowArtifacts {
  readonly artifacts: readonly WorkflowArtifact[];
}

// ── run center: history, queue, outputs (ADR-0094) ───────────────────────────

/** What the CLI's history folds a run into. The app maps `needs-input` and the rest to its own words. */
export type WorkflowHistoryStatus = 'running' | 'completed' | 'failed' | 'cancelled' | 'interrupted' | 'needs-input';

/** The filters of `workflow history`, validated in main against the CLI's limits. A cursor is the previous page's `next_cursor`. */
export interface WorkflowHistoryQuery {
  readonly workflows?: readonly string[];
  readonly kind?: WorkflowKind;
  readonly projectIds?: readonly string[];
  /** Also keep the runs that belong to no project (a standalone run folder). */
  readonly noProject?: boolean;
  readonly statuses?: readonly WorkflowHistoryStatus[];
  /** Epoch seconds: `started_at` in `[since, until)`. */
  readonly since?: number;
  readonly until?: number;
  /** 1 to 80 characters, matched against the label. */
  readonly query?: string;
  /** 1 to 200; the CLI's default is 50. */
  readonly limit?: number;
  readonly cursor?: string;
}

/** Limits `workflowHistory` enforces; shared so a screen can say them. */
export const WORKFLOW_HISTORY_LIMITS = { queryMax: 80, limitMax: 200, cursorMax: 200 } as const;

/** One run of `workflow history`. */
export interface WorkflowHistoryEntry {
  readonly run_id: string;
  readonly workflow: string;
  readonly kind: WorkflowKind;
  /** `null` for a project workflow. */
  readonly destination: ToolDestination | null;
  readonly path: string;
  /** `null` for a run folder. */
  readonly project_id: string | null;
  readonly provider: string | null;
  readonly label: string | null;
  readonly origin: WorkflowOrigin;
  readonly started_at: number;
  readonly finished_at: number | null;
  readonly status: WorkflowHistoryStatus;
  readonly failed_step: string | null;
  readonly waiting_on: 'approval' | 'decision' | null;
  readonly stop_cause: WorkflowStopCause | null;
  readonly written_count: number;
  readonly resumable: boolean;
  readonly folder_exists: boolean;
  readonly workspace: boolean;
}

/** `workflow history`: one page, the total behind the filters and the unfiltered facets. */
export interface WorkflowHistory {
  readonly runs: readonly WorkflowHistoryEntry[];
  readonly next_cursor: string | null;
  readonly total: number;
  readonly facets: {
    readonly projects: readonly { readonly project_id: string; readonly path: string }[];
    readonly standalone: boolean;
  };
}

/** A past run named for the calls that read it. `path` is a listed project, a run folder of this session or a history path. */
export interface WorkflowRunRef {
  readonly path: string;
  readonly workflow: string;
  readonly runId: string;
}

/** One client file of a run, as the run-again intake prefills it. `id` is `null` when the file is gone. */
export interface WorkflowRunAgainFile {
  readonly key: string;
  readonly name: string;
  readonly id: string | null;
  readonly missing: boolean;
}

export type WorkflowRunAgainAnswer =
  | {
      readonly ok: true;
      readonly workflow: string;
      readonly destination: ToolDestination;
      readonly projectId: string | null;
      readonly provider: Provider | null;
      readonly options: Readonly<Record<string, string>>;
      readonly files: readonly WorkflowRunAgainFile[];
      /** The earlier run's pre-run questions with their answers (`answer` empty when it had none), for the intake to prefill (ADR-0120). */
      readonly clarification?: readonly ToolClarifyItem[];
    }
  | { readonly ok: false; readonly message: string };

/** What holds a project: the label of the run the app supervises, or `external` for a run it does not. */
export type WorkflowBusy = { readonly busy: false } | { readonly busy: true; readonly label: string | null; readonly external: boolean };

/** A run waiting for its project (ADR-0094). It never reached the CLI. */
export interface WorkflowQueueEntry {
  /** Random and opaque. */
  readonly id: string;
  readonly workflow: string;
  readonly projectPath: string;
  readonly projectId: string;
  readonly label: string;
  readonly provider: Provider;
  /** Milliseconds since the epoch. */
  readonly enqueuedAt: number;
  /** 1-based among the project's `queued` entries; `0` for a `not-started` one. */
  readonly position: number;
  readonly state: 'queued' | 'not-started';
  /** What the entry waits for; `null` for a `not-started` entry. */
  readonly blocker: { readonly label: string | null; readonly external: boolean } | null;
  /** Why a `not-started` entry did not start: the failing check and its message. */
  readonly problem: { readonly check: string; readonly message: string } | null;
}

/** One document or folder a project's runs left, as the project library lists it. */
export interface WorkflowOutputItem {
  /** `null` for a tool file no artifact of the definition names. */
  readonly step: string | null;
  readonly key: string;
  readonly title: string;
  /** Relative to the project folder. */
  readonly path: string;
  readonly type: 'file' | 'folder';
  readonly kind: 'image' | 'html' | 'text' | 'pdf' | 'other';
  readonly exists: boolean;
}

export interface WorkflowOutputGroup {
  readonly workflow: string;
  readonly kind: WorkflowKind;
  readonly title: string;
  readonly run_id: string | null;
  readonly finished_at: number | null;
  readonly items: readonly WorkflowOutputItem[];
}

/** A file of the project library, registered under an id the file opener takes (`openWorkflowOutput`). */
export type WorkflowOutputFileAnswer =
  | { readonly ok: true; readonly id: string; readonly name: string }
  | { readonly ok: false; readonly message: string };

/** `workflow outputs` for a bound project. */
export interface WorkflowOutputs {
  readonly groups: readonly WorkflowOutputGroup[];
  /** Items counted, the missing ones included. */
  readonly count: number;
}

/** The app language as the main process holds it (app-language-setting contract). */
export interface AppLanguageState {
  readonly choice: AppLanguageChoice;
  readonly resolved: UiLanguage;
  /** The first preferred system language, or an empty string when the system lists none. */
  readonly systemLanguage: string;
  /** The system locale, for regional formats and never for the translator. */
  readonly regionalLocale: string;
  /** The build-time launch lock. */
  readonly enabled: boolean;
}

export type AppLanguageAnswer =
  | { readonly ok: true; readonly state: AppLanguageState }
  | { readonly ok: false; readonly message: string };

export type KeepAwakePlatform = 'darwin' | 'win32' | 'other';

export interface KeepAwakeState {
  readonly active: boolean;
  readonly supported: boolean;
  readonly platform: KeepAwakePlatform;
}

export type KeepAwakeAnswer =
  | { readonly ok: true; readonly state: KeepAwakeState }
  | { readonly ok: false; readonly message: string; readonly state: KeepAwakeState | null };

/** The channel names, shared so main and preload cannot disagree about a string. */
export const CHANNELS = {
  buildInfo: 'devteam:build-info',
  environment: 'devteam:environment',
  resolveCli: 'devteam:resolve-cli',
  installCli: 'devteam:install-cli',
  handshake: 'devteam:handshake',
  listProjects: 'devteam:list-projects',
  catalogSummary: 'devteam:catalog-summary',
  catalogListing: 'devteam:catalog-listing',
  catalogEntry: 'devteam:catalog-entry',
  doctorMachine: 'devteam:doctor-machine',
  storeAccessRepair: 'devteam:store-access-repair',
  projectHealthCheck: 'devteam:project-health-check',
  checkForUpdate: 'devteam:check-for-update',
  applyUpdate: 'devteam:apply-update',
  runMachineFix: 'devteam:run-machine-fix',
  detectProject: 'devteam:detect-project',
  startProject: 'devteam:start-project',
  launchFirstTask: 'devteam:launch-first-task',
  installTools: 'devteam:install-tools',
  appLanguage: 'devteam:app-language',
  setAppLanguage: 'devteam:set-app-language',
  appLanguageChanged: 'devteam:app-language-changed',
  keepAwakeState: 'devteam:keep-awake-state',
  setKeepAwake: 'devteam:set-keep-awake',
  onboardingState: 'devteam:onboarding-state',
  completeOnboarding: 'devteam:complete-onboarding',
  projectNames: 'devteam:project-names',
  renameProject: 'devteam:rename-project',
  projectFolders: 'devteam:project-folders',
  saveProjectFolders: 'devteam:save-project-folders',
  projectIcons: 'devteam:project-icons',
  chooseProjectIcon: 'devteam:choose-project-icon',
  setProjectIcon: 'devteam:set-project-icon',
  removeProjectIcon: 'devteam:remove-project-icon',
  navigationState: 'devteam:navigation-state',
  saveNavigationState: 'devteam:save-navigation-state',
  chooseProjectDirectory: 'devteam:choose-project-directory',
  bindProject: 'devteam:bind-project',
  unbindProject: 'devteam:unbind-project',
  syncProject: 'devteam:sync-project',
  syncAllProjects: 'devteam:sync-all-projects',
  setPin: 'devteam:set-pin',
  planUpgrade: 'devteam:plan-upgrade',
  applyUpgrade: 'devteam:apply-upgrade',
  planMigration: 'devteam:plan-migration',
  applyMigration: 'devteam:apply-migration',
  projectPreferences: 'devteam:project-preferences',
  updateProjectPreferences: 'devteam:update-project-preferences',
  projectPlugins: 'devteam:project-plugins',
  globalPlugins: 'devteam:global-plugins',
  openPluginLink: 'devteam:open-plugin-link',
  openGlobalPluginLink: 'devteam:open-global-plugin-link',
  installPlugin: 'devteam:install-plugin',
  installGlobalPlugin: 'devteam:install-global-plugin',
  setPluginEnabled: 'devteam:set-plugin-enabled',
  setGlobalPluginEnabled: 'devteam:set-global-plugin-enabled',
  updatePluginConfig: 'devteam:update-plugin-config',
  updateGlobalPluginConfig: 'devteam:update-global-plugin-config',
  runPluginAction: 'devteam:run-plugin-action',
  pickProjectPath: 'devteam:pick-project-path',
  integrationList: 'devteam:integration-list',
  integrationConnect: 'devteam:integration-connect',
  integrationTest: 'devteam:integration-test',
  integrationDisconnect: 'devteam:integration-disconnect',
  integrationConfigSet: 'devteam:integration-config-set',
  integrationConfigUnset: 'devteam:integration-config-unset',
  integrationPrepare: 'devteam:integration-prepare',
  integrationResources: 'devteam:integration-resources',
  authStatus: 'devteam:auth-status',
  authCheck: 'devteam:auth-check',
  authLoginOAuth: 'devteam:auth-login-oauth',
  authOtpStart: 'devteam:auth-otp-start',
  authOtpVerify: 'devteam:auth-otp-verify',
  authPasswordSignIn: 'devteam:auth-password-sign-in',
  authPasswordSignUpStart: 'devteam:auth-password-sign-up-start',
  authPasswordSignUpFinish: 'devteam:auth-password-sign-up-finish',
  authPasswordSignUpCancel: 'devteam:auth-password-sign-up-cancel',
  authCancelOAuth: 'devteam:auth-cancel-oauth',
  authPasswordResetStart: 'devteam:auth-password-reset-start',
  authPasswordResetFinish: 'devteam:auth-password-reset-finish',
  authPasswordChange: 'devteam:auth-password-change',
  authProfileGet: 'devteam:auth-profile-get',
  authAvatar: 'devteam:auth-avatar',
  authProfileUpdate: 'devteam:auth-profile-update',
  authEmailChangeStart: 'devteam:auth-email-change-start',
  authEmailChangeConfirm: 'devteam:auth-email-change-confirm',
  authIdentityLink: 'devteam:auth-identity-link',
  authIdentityUnlink: 'devteam:auth-identity-unlink',
  authDeleteStart: 'devteam:auth-delete-start',
  authDeleteConfirm: 'devteam:auth-delete-confirm',
  authLogout: 'devteam:auth-logout',
  credentialsLocalShow: 'devteam:credentials-local-show',
  credentialsLocalInit: 'devteam:credentials-local-init',
  credentialsLocalPatch: 'devteam:credentials-local-patch',
  credentialsLocalCopySecret: 'devteam:credentials-local-copy-secret',
  credentialsLocalSecureList: 'devteam:credentials-local-secure-list',
  credentialsLocalSecureApply: 'devteam:credentials-local-secure-apply',
  notificationFeed: 'devteam:notification-feed',
  markNotificationsRead: 'devteam:mark-notifications-read',
  setNotificationsPaused: 'devteam:set-notifications-paused',
  /** Main → renderer push. */
  notificationFeedChanged: 'devteam:notification-feed-changed',
  /** Main → renderer push. */
  openProject: 'devteam:open-project',
  takePendingProject: 'devteam:take-pending-project',
  /** Main → renderer push of an `AppIntent`. */
  appIntent: 'devteam:app-intent',
  takePendingIntent: 'devteam:take-pending-intent',
  backgroundSettings: 'devteam:background-settings',
  setOpenAtLogin: 'devteam:set-open-at-login',
  listSkills: 'devteam:list-skills',
  showSkill: 'devteam:show-skill',
  installSkill: 'devteam:install-skill',
  removeSkill: 'devteam:remove-skill',
  taskBoard: 'devteam:task-board',
  refreshTaskBoard: 'devteam:refresh-task-board',
  /** Main → renderer push. */
  taskBoardChanged: 'devteam:task-board-changed',
  boardSettings: 'devteam:board-settings',
  setBoardSettings: 'devteam:set-board-settings',
  openTaskLink: 'devteam:open-task-link',
  openProjectFolder: 'devteam:open-project-folder',
  taskGraph: 'devteam:task-graph',
  projectMetrics: 'devteam:project-metrics',
  taskGraphSubscribe: 'devteam:task-graph-subscribe',
  taskGraphUnsubscribe: 'devteam:task-graph-unsubscribe',
  /** Main → renderer push of a `TaskGraphUpdate`. */
  taskGraphChanged: 'devteam:task-graph-changed',
  workflowList: 'devteam:workflow-list',
  chooseWorkflowFolder: 'devteam:choose-workflow-folder',
  offerWorkflowProject: 'devteam:offer-workflow-project',
  chooseWorkflowInputs: 'devteam:choose-workflow-inputs',
  workflowInputPreview: 'devteam:workflow-input-preview',
  openWorkflowInput: 'devteam:workflow-input-open',
  workflowDetect: 'devteam:workflow-detect',
  workflowPreflight: 'devteam:workflow-preflight',
  workflowStart: 'devteam:workflow-start',
  toolPreflight: 'devteam:tool-preflight',
  toolStart: 'devteam:tool-start',
  toolClarify: 'devteam:tool-clarify',
  toolClarifyCancel: 'devteam:tool-clarify-cancel',
  /** Main to renderer push of a `ToolClarifyActivity`. */
  toolClarifyActivity: 'devteam:tool-clarify-activity',
  saveToolResults: 'devteam:save-tool-results',
  revealToolFolder: 'devteam:reveal-tool-folder',
  workflowResume: 'devteam:workflow-resume',
  workflowStop: 'devteam:workflow-stop',
  workflowAnswer: 'devteam:workflow-answer',
  workflowSnapshot: 'devteam:workflow-snapshot',
  workflowStatus: 'devteam:workflow-status',
  saveRunLog: 'devteam:save-run-log',
  saveCheckLog: 'devteam:save-check-log',
  workflowRuns: 'devteam:workflow-runs',
  workflowHistory: 'devteam:workflow-history',
  workflowOutputs: 'devteam:workflow-outputs',
  workflowBusy: 'devteam:workflow-busy',
  workflowOutputFile: 'devteam:workflow-output-file',
  openWorkflowOutput: 'devteam:workflow-output-open',
  workflowOutputPreview: 'devteam:workflow-output-preview',
  revealWorkflowOutput: 'devteam:workflow-output-reveal',
  workflowRunAgainInputs: 'devteam:workflow-run-again-inputs',
  workflowQueueList: 'devteam:workflow-queue-list',
  workflowQueueRemove: 'devteam:workflow-queue-remove',
  workflowQueueRetry: 'devteam:workflow-queue-retry',
  /** Main to renderer push of the whole run queue. */
  workflowQueue: 'devteam:workflow-queue',
  workflowArtifact: 'devteam:workflow-artifact',
  revealWorkflowArtifact: 'devteam:reveal-workflow-artifact',
  openWorkflowArtifact: 'devteam:open-workflow-artifact',
  copyWorkflowArtifact: 'devteam:copy-workflow-artifact',
  workflowArtifactPreview: 'devteam:workflow-artifact-preview',
  saveWorkflowArtifactFile: 'devteam:save-workflow-artifact-file',
  saveWorkflowArtifactZip: 'devteam:save-workflow-artifact-zip',
  /** Main → renderer push of a `WorkflowEventMessage`. */
  workflowEvent: 'devteam:workflow-event',
  dockerStatus: 'devteam:docker-status',
  dockerUsage: 'devteam:docker-usage',
  dockerLogs: 'devteam:docker-logs',
  dockerStop: 'devteam:docker-stop',
  dockerCleanOrphans: 'devteam:docker-clean-orphans',
  dockerUp: 'devteam:docker-up',
  dockerDown: 'devteam:docker-down',
  dockerOpenPort: 'devteam:docker-open-port',
  dockerMap: 'devteam:docker-map',
  dockerOutput: 'devteam:docker-output',
  gitWorktrees: 'git:worktrees',
  gitStatus: 'git:status',
  gitBranches: 'git:branches',
  gitLog: 'git:log',
  gitCommit: 'git:commit',
  gitDiff: 'git:diff',
  gitPrs: 'git:prs',
  gitOpenPr: 'git:openPr',
  gitCleanupPreview: 'git:cleanupPreview',
  gitCleanupApply: 'git:cleanupApply',
} as const;
