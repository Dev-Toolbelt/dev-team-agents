import { withMutationReservation } from './mutationGate.js';
/**
 * The IPC handlers: one per named operation in `shared/api.ts`.
 *
 * Every `devteam` invocation in this app goes through here, in the main process. The
 * renderer supplies at most a catalog kind, an entry name, or — for the write actions —
 * a `project_id` and, for `bind` only, a path this same process already handed back
 * through `chooseProjectDirectory`. Never a command, and never a path for anything but
 * `bind`: every other write action resolves its target from `project_id` against this
 * session's own `list` answer (`resolveProject`), so an id the registry does not know is
 * refused before an argv is built at all.
 *
 * The resolution and the handshake are cached for the session: resolution spawns a
 * `version` probe per candidate and the handshake is a second spawn, and re-running both
 * on every screen change would make the app slower for no new information. `refresh()`
 * exists for the case that matters — the user installed the CLI, or upgraded the store,
 * while the app was open — and is what the retry button calls.
 */

import { realpath } from 'node:fs/promises';
import { basename, isAbsolute, join, relative, sep } from 'node:path';

import { dialog, ipcMain, shell, type NativeImage } from 'electron';

import { currentMainTranslator } from './mainTranslator.js';
import type { Translate } from '../shared/i18n/index.js';

import { DECLARATION_FILE_NAME, performHandshakeCall, writeDeclarationFile } from '../cli/declaration.js';
import {
  applyUpgrade,
  applyMigration,
  planMigration,
  type MigrateOptions,
  bindProject,
  installTools,
  catalogEntry,
  catalogListing,
  catalogSummary,
  doctorMachine,
  repairStoreAccess,
  projectDoctor,
  checkForUpdate,
  applyUpdate,
  installSkill,
  credentialsLocalCopyValue,
  credentialsLocalInit,
  credentialsLocalPatch,
  credentialsLocalSecureApply,
  credentialsLocalSecureList,
  credentialsLocalShow,
  credentialsOpsProblem,
  credentialsPointerProblem,
  isCredentialsOps,
  CREDENTIALS_HASH,
  integrationConfigSet,
  integrationConfigUnset,
  integrationPrepare,
  integrationConnect,
  integrationDisconnect,
  integrationFieldsProblem,
  integrationList,
  integrationResources,
  integrationTest,
  integrationTokenProblem,
  listProjects,
  listSkills,
  pinProblem,
  planUpgrade,
  globalPluginList,
  globalPluginInstall,
  globalPluginToggle,
  globalPluginConfig,
  pluginConfigSet,
  pluginConfigUnset,
  pluginDisable,
  pluginEnable,
  pluginInstall,
  pluginList,
  pluginRun,
  preferenceArgumentProblem,
  prefsList,
  prefsSet,
  prefsUnset,
  removeSkill,
  setPin,
  showSkill,
  skillTargetProblem,
  syncAllProjects,
  syncProject,
  unbindProject,
  GATED_COMMANDS,
  type CliContext,
} from '../cli/operations.js';
import { resolveDevteam, type Resolution } from '../cli/resolve.js';
import { detect, start } from '../cli/onboardingOperations.js';
import { registerAccountIpc } from './accountIpc.js';
import { registerDockerIpc } from './dockerIpc.js';
import { registerProjectFolderIpc } from './projectFolderIpc.js';
import { registerGitIpc } from './gitIpc.js';
import {
  PLUGIN_ACTION_ID,
  PLUGIN_CONFIG_KEY,
  PLUGIN_NAME,
  isEditable,
  pluginValueProblem,
  serializePluginValue,
} from '../shared/pluginRules.js';
import { CONSENT_KEYS, PREFERENCE_RULES, valueProblem } from '../shared/preferenceRules.js';
import { trustedHandler, type RendererTarget } from './security.js';
import { clearProjectName, readSettings, writeOnboardingCompleted, writeProjectFolders, writeProjectName, type AppSettings } from './settings.js';
import { launchArgvProblem } from './firstTaskLauncher.js';
import { settle } from './accessDenied.js';
import { projectFolderFor } from './projectDirectory.js';
import { projectFoldersProblem, sanitizeProjectFolders, type ProjectFolders, type ProjectFoldersAnswer } from '../shared/projectFolders.js';
import { PROVIDERS } from '../shared/providers.js';
import { CODE_SIGNED, HAS_WRITE_ACTIONS } from './build-info.js';
import type { SecretClipboard } from './secretClipboard.js';
import {
  type CliInstallResult,
  CHANNELS,
  CREDENTIALS_CLIPBOARD_CLEAR_SECONDS,
  projectNameProblem,
  type RenameProjectAnswer,
  type BindMode,
  type BindProvider,
  type BindReport,
  type BuildInfo,
  type CatalogKind,
  type CliResolution,
  type DeclarationState,
  type DirectoryChoice,
  type DetectReport,
  type DoctorReport,
  type StoreAccessReport,
  type UpdateCheck,
  type UpdateReport,
  type EnvironmentReport,
  type FirstTaskLaunch,
  type LaunchFirstTaskAnswer,
  type MachineFixAnswer,
  type OnboardingState,
  type ProjectType,
  type StartReport,
  type ToolsReport,
  PROJECT_TYPES,
  type HandshakeView,
  type OperationResult,
  type PinReport,
  type IntegrationConfigWrite,
  type IntegrationPrepareReport,
  type IntegrationConnectReport,
  type IntegrationDisconnectReport,
  CREDENTIALS_MAX_SECURE_POINTERS,
  type CredentialsLocalView,
  type CredentialsSecureReport,
  type CredentialsSecretCopied,
  type IntegrationList,
  type IntegrationResources,
  type IntegrationTestReport,
  type PluginConfigChange,
  type PluginConfigField,
  type PluginConfigUpdateReport,
  type PluginConfigValue,
  type PluginList,
  type PluginInstallReport,
  type PluginRunResult,
  type PluginToggleReport,
  type PluginView,
  type PreferenceChange,
  type PreferenceUpdateReport,
  type PreferenceValue,
  type ProjectPathPick,
  type ProjectPreferencesView,
  type SkillDetail,
  type SkillInstallAnswer,
  type SkillList,
  type SkillProvider,
  type SkillProviderFilter,
  type SkillRemoveReport,
  type SyncAllReport,
  type UnbindReport,
  type MigrationPlan,
  type MigrationReport,
  type UpgradePlan,
  type UpgradeReport,
} from '../shared/api.js';

/** The closed unions `BindRequest` promises. A type is a compile-time claim and this is
 *  a process boundary — the renderer is not trusted to have sent a member of either
 *  union just because the type says it did, the same argument `catalogListing`'s handler
 *  already makes for `CatalogKind`. */
const BIND_PROVIDERS: readonly BindProvider[] = PROVIDERS;
const BIND_MODES: readonly BindMode[] = ['auto', 'link', 'copy', 'vendored'];

const SKILL_PROVIDERS: readonly SkillProvider[] = PROVIDERS;
const SKILL_FILTERS: readonly SkillProviderFilter[] = ['all', ...SKILL_PROVIDERS];

/** The extensions `skills install` accepts as an archive. */
const SKILL_ARCHIVE_EXTENSIONS = ['zip', 'skill'];

/**
 * One native picker for every kind of source. macOS lets a single dialog select a file or
 * a folder. Windows and Linux cannot: Electron shows a folder picker when both are asked
 * for, which would hide archives. There the picker selects files only, and the skill's own
 * `SKILL.md` stands for its folder.
 */
function skillPickerOptions(platform: NodeJS.Platform): Electron.OpenDialogOptions {
  return {
    title: tx('dialog.app.skillPicker'),
    properties: platform === 'darwin' ? ['openFile', 'openDirectory'] : ['openFile'],
    filters: [{ name: 'Skill (folder, SKILL.md, .zip, .skill)', extensions: [...SKILL_ARCHIVE_EXTENSIONS, 'md'] }],
  };
}

/**
 * What a picked path is, from its name alone. An archive by extension; a `.md` file goes
 * to the CLI **as the file**, because only the CLI can tell a skill's own folder (the
 * `SKILL.md`'s folder carries the skill's name) from a `SKILL.md` lying loose in, say,
 * Downloads — which must install that one file, never the whole folder around it.
 * Anything else was a folder. Exported for direct testing.
 */
export function classifySkillPick(path: string): { readonly path: string; readonly kind: 'folder' | 'archive' | 'file' } {
  const lower = path.toLowerCase();
  if (SKILL_ARCHIVE_EXTENSIONS.some((ext) => lower.endsWith(`.${ext}`))) return { path, kind: 'archive' };
  if (lower.endsWith('.md')) return { path, kind: 'file' };
  return { path, kind: 'folder' };
}

/**
 * An `installSkill` request, rebuilt from `unknown`, or why it was refused. Exported for
 * direct testing. The renderer names a *kind* of source, never a path: the picker runs in
 * this process and the path it returns never crosses back as an input.
 */
export function validateSkillInstallRequest(request: unknown):
  | { readonly source: 'pick' | 'previous'; readonly providers: readonly SkillProvider[]; readonly replace: boolean; readonly link: boolean }
  | string {
  if (request === null || typeof request !== 'object') return 'an install request must be an object';
  const raw = request as Record<string, unknown>;
  const source = raw['source'];
  if (source !== 'pick' && source !== 'previous') {
    return '`source` must be pick or previous';
  }
  if (!Array.isArray(raw['providers']) || raw['providers'].length === 0) return 'choose at least one provider';
  const providers: SkillProvider[] = [];
  for (const entry of raw['providers']) {
    if (!SKILL_PROVIDERS.includes(entry as SkillProvider)) return `\`${String(entry)}\` is not a provider this app knows`;
    if (!providers.includes(entry as SkillProvider)) providers.push(entry as SkillProvider);
  }
  if (typeof raw['replace'] !== 'boolean' || typeof raw['link'] !== 'boolean') {
    return '`replace` and `link` must be booleans';
  }
  return { source, providers, replace: raw['replace'], link: raw['link'] };
}

/** `validateBindRequest`'s accepted shape: `BindRequest` with `path` proven offered. */
interface ValidatedBindRequest {
  readonly path: string;
  readonly providers?: readonly BindProvider[];
  readonly mode?: BindMode;
  readonly pin?: string | null;
  readonly name?: string;
}

/**
 * Validate a `bindProject` argument against the offered-directory set and the closed
 * unions, or say why it was refused.
 *
 * Exported for direct testing: this is the one function standing between "the renderer
 * can ask for any argv" and the security property `chooseProjectDirectory`'s doc comment
 * promises. It does not know whether `path` is *also* a bound project already; only that
 * this session's main process handed it back once.
 */
export function validateBindRequest(
  request: unknown,
  offered: ReadonlySet<string>,
): ValidatedBindRequest | string {
  if (request === null || typeof request !== 'object') return 'a bind request must be an object';
  const raw = request as Record<string, unknown>;
  if (typeof raw['path'] !== 'string') return 'a bind request must name a string `path`';
  const path = raw['path'];
  if (!offered.has(path)) {
    return 'this app never offered that directory; call chooseProjectDirectory first';
  }

  let providers: BindProvider[] | undefined;
  if (raw['providers'] !== undefined) {
    if (!Array.isArray(raw['providers'])) return '`providers` must be an array';
    providers = [];
    for (const entry of raw['providers']) {
      if (!BIND_PROVIDERS.includes(entry as BindProvider)) {
        return `\`${String(entry)}\` is not a provider this app knows`;
      }
      providers.push(entry as BindProvider);
    }
  }

  let mode: BindMode | undefined;
  const rawMode = raw['mode'];
  if (rawMode !== undefined) {
    if (!BIND_MODES.includes(rawMode as BindMode)) {
      return `\`${JSON.stringify(rawMode)}\` is not a bind mode this app knows`;
    }
    mode = rawMode as BindMode;
  }

  let pin: string | null | undefined;
  const rawPin = raw['pin'];
  if (rawPin !== undefined) {
    if (rawPin !== null && typeof rawPin !== 'string') return '`pin` must be a string or null';
    if (rawPin !== null) {
      const problem = pinProblem(rawPin);
      if (problem !== null) return problem;
    }
    pin = rawPin;
  }

  // `name` never reaches the CLI's argv — see `BindRequest.name`'s doc comment in
  // `shared/api.ts`. It is validated here like every other field this boundary is not
  // trusted to have sent honestly, and stored by the caller only after `bindProject`
  // itself has succeeded.
  let name: string | undefined;
  const rawName = raw['name'];
  if (rawName !== undefined) {
    if (typeof rawName !== 'string') return '`name` must be a string';
    name = rawName;
  }

  return {
    path,
    ...(providers !== undefined ? { providers } : {}),
    ...(mode !== undefined ? { mode } : {}),
    ...(pin !== undefined ? { pin } : {}),
    ...(name !== undefined ? { name } : {}),
  };
}

export interface IpcDependencies {
  readonly userDataDir: string;
  readonly appVersion: string;
  readonly electronVersion: string;
  readonly packaged: boolean;
  /** Who may call any channel below; see `trustedHandler` in `security.ts`. */
  readonly trustedRenderer: Pick<RendererTarget, 'indexUrl' | 'devServerOrigin'>;
  /** Told every time the renderer re-resolves the CLI — the About panel shows the answer. */
  readonly onResolved?: (resolution: CliResolution) => void;
  /** The icon native dialogs show; `null` (or absent) leaves the platform's default. */
  readonly dialogIcon?: NativeImage | null;
  /** "Install the CLI" (ADR-0028, `cliInstaller.ts`); absent means the action is unsupported. */
  readonly installCli?: () => Promise<CliInstallResult>;
  /** Runs a machine-prerequisite fix (`machineFix.ts`); absent means fixes are unsupported. */
  readonly runFix?: (fix: string, cliPath: string | null) => Promise<MachineFixAnswer>;
  /** Opens the first task in the user's terminal (`firstTaskLauncher.ts`); absent means unsupported. */
  readonly launchTerminal?: (cwd: string, argv: readonly string[]) => Promise<LaunchFirstTaskAnswer>;
  /** Where a copied credentials secret goes (`secretClipboard.ts`); absent means copying is unsupported. */
  readonly secretClipboard?: SecretClipboard;
  /** Main-owned updater lease: no unrelated mutating command may start during a swap. */
  readonly mutationBlocked?: () => boolean;
  /** Acquires a normal-operation token until its returned release is called. */
  readonly enterMutation?: (continuation?: boolean) => (() => void) | null;
}

/** The translator of the language resolved now: each message below is built when it is refused. */
const tx: Translate = (key, vars) => currentMainTranslator()(key, vars);

function noCli(): OperationResult<never> {
  return {
    ok: false,
    kind: 'unavailable',
    message: tx('dialog.cliMissing'),
    hint: tx('dialog.cliMissingHint'),
    exitCode: null,
    command: 'devteam',
    durationMs: 0,
  };
}

/**
 * The problem returned instead of running a mutating command the app cannot declare for.
 *
 * ADR-0014's gate binds a client that declares itself, so with no declaration file every
 * call runs **ungated** — and any of this build's `compat.MUTATING` commands (`doctor`,
 * and now `bind`/`unbind`/`sync`/`pin`/`upgrade`) would run against a store the framework
 * never checked this build against. The app refuses instead. The refusal is the explicit
 * state; the silent downgrade was the defect.
 */
function undeclaredRefusal(command: string, detail: string): OperationResult<never> {
  return {
    ok: false,
    kind: 'refused',
    message: tx('dialog.app.undeclared', { command }),
    hint: tx('dialog.app.undeclaredHint', { detail }),
    exitCode: null,
    command: `devteam ${command}`,
    durationMs: 0,
  };
}

/**
 * What the rest of the main process needs from the IPC layer, so nothing resolves the CLI
 * or writes the declaration a second time: the notification center runs `watch` and
 * `notifications ack` with exactly the binary, working directory and declaration every
 * channel below uses.
 */
export interface IpcHandle {
  readonly context: () => Promise<CliContext | null>;
  /** `context()` for a command in `compat.MUTATING`, or `null` when it must not run ungated. */
  readonly gatedContext: (command: string) => Promise<CliContext | null>;
  /** The app's name for a project, else its directory's basename — never the UUID. */
  readonly projectName: (projectId: string) => Promise<string>;
  readonly refreshCli: () => Promise<CliContext | null>;
  readonly applyCoreUpdate: () => Promise<OperationResult<UpdateReport>>;
  readonly cliIdentity: () => Promise<{ readonly cliVersion: string | null; readonly storeVersion: string | null; readonly source: 'configured' | 'path' | 'homebrew' | 'winget' | 'installer' } | null>;
}

/** Folders a plugin path setting must never point into: version control and the harness's own state. */
const FORBIDDEN_PROJECT_DIRS = ['.git', '.dev-team-agents'];

/**
 * Turn the picker's absolute answer into a project-relative POSIX path, or say why not.
 * Both sides go through `realpath`, so a symlink inside the project that leads out of it
 * is judged by where it lands, and only the relative path ever leaves the main process.
 */
export async function projectRelativeChoice(realRoot: string, chosen: string): Promise<ProjectPathPick> {
  const real = await realpath(chosen).catch(() => null);
  if (real === null) return { picked: false, refused: tx('dialog.app.locationUnreadable') };
  const rel = relative(realRoot, real);
  if (rel === '') return { picked: false, refused: tx('dialog.app.locationIsRoot') };
  if (rel === '..' || rel.startsWith(`..${sep}`) || isAbsolute(rel)) {
    return { picked: false, refused: tx('dialog.app.locationOutside') };
  }
  const parts = rel.split(sep);
  if (parts.some((part) => FORBIDDEN_PROJECT_DIRS.includes(part))) {
    return { picked: false, refused: tx('dialog.app.locationForbidden') };
  }
  return { picked: true, path: parts.join('/') };
}

export function registerIpc(deps: IpcDependencies): IpcHandle {
  // The one door to `ipcMain.handle`: every channel in this file goes through it, so a new
  // handler cannot forget the sender check by being written the plain way.
  const handle = (channel: string, listener: Parameters<typeof trustedHandler>[1]): void =>
    ipcMain.handle(channel, trustedHandler(deps.trustedRenderer, (...args) => withMutationReservation(deps.enterMutation, () => listener(...args))));

  let resolution: Resolution | null = null;
  let declaration: DeclarationState | null = null;
  let settings: AppSettings | null = null;
  /**
   * The resolution in flight, shared by every caller that arrives while it runs. Caching
   * only the finished result let the renderer's first burst of channels (environment,
   * handshake, list…) each start their own probe of every candidate CLI.
   */
  let resolving: Promise<Resolution> | null = null;
  /**
   * Bumped by every reset. A read or probe that started before a reset finishes against
   * the old settings and the old CLI, so it may answer its own callers but must not fill
   * the cache the reset just emptied.
   */
  let generation = 0;
  let handshake: OperationResult<HandshakeView> | null = null;

  /**
   * The directory every child is given, as `cwd` and as `--path`.
   *
   * The app's own user-data directory, chosen because it is the one directory the app owns,
   * it always exists, and it is not a bound project — so the project answer is the same on
   * every launch. Nothing used to set `cwd` at all, so the child inherited the main
   * process's: `app/` under `npm start`, `/` for a Finder launch, and a different
   * `project_id` from each.
   */
  const workingDirectory = deps.userDataDir;

  async function ensureSettings(): Promise<AppSettings> {
    if (settings !== null) return settings;
    const started = generation;
    const read = await readSettings(deps.userDataDir);
    if (started === generation) settings = read;
    return read;
  }

  async function ensureResolution(): Promise<Resolution> {
    if (resolution !== null) return resolution;
    if (resolving !== null) return resolving;
    const started = generation;
    const attempt = (async (): Promise<Resolution> => {
      try {
        const current = await ensureSettings();
        const resolved = await resolveDevteam({ configuredPath: current.cliPath });
        if (started === generation) resolution = resolved;
        return resolved;
      } finally {
        if (started === generation) resolving = null;
      }
    })();
    resolving = attempt;
    return attempt;
  }

  /** Write the declaration once, and remember whether it worked either way. */
  async function ensureDeclaration(): Promise<DeclarationState> {
    if (declaration !== null) return declaration;
    try {
      declaration = { state: 'written', path: await writeDeclarationFile(deps.userDataDir) };
    } catch (error) {
      // Not silent, and not merely "reported on the compat screen": the state is a field
      // the `environment` channel returns, the header renders it, and the gated command
      // is withheld while it holds. Leaving `declarationFile` null and calling that
      // visibility was the defect — no field of any view model carried it.
      declaration = {
        state: 'failed',
        path: join(deps.userDataDir, DECLARATION_FILE_NAME),
        detail: String(error),
      };
    }
    return declaration;
  }

  async function context(): Promise<CliContext | null> {
    const resolved = await ensureResolution();
    if (!resolved.found) return null;
    const declared = await ensureDeclaration();
    return {
      binary: resolved.cli.path,
      cwd: workingDirectory,
      ...(deps.enterMutation !== undefined ? { enterMutation: deps.enterMutation } : {}),
      ...(declared.state === 'written' ? { declarationFile: declared.path } : {}),
    };
  }

  /**
   * Directories `chooseProjectDirectory` has handed back this session. `bindProject`
   * refuses any path that is not in it — see that channel's doc comment in
   * `shared/api.ts`. Session-lifetime and in memory only: there is nothing to persist,
   * and persisting it would only widen the window in which a stale offer is honoured.
   */
  const offeredDirectories = new Set<string>();

  /**
   * A context for a `compat.MUTATING` command, or the problem to return instead.
   *
   * Every gated command needs the same two checks context() does not make on its own —
   * a resolvable CLI, and a declaration that was actually written — so this is the one
   * place both are made, rather than each handler repeating that pre-write-action shape
   * by hand.
   */
  async function gatedContext(
    command: string,
    allowUpdateLease = false,
  ): Promise<{ readonly ready: true; readonly ctx: CliContext } | { readonly ready: false; readonly problem: OperationResult<never> }> {
    if (!allowUpdateLease && command !== 'workflow answer' && deps.mutationBlocked?.() === true) return { ready: false, problem: undeclaredRefusal(command, 'an integrated update is applying') };
    const ctx = await context();
    if (!allowUpdateLease && command !== 'workflow answer' && deps.mutationBlocked?.() === true) return { ready: false, problem: undeclaredRefusal(command, 'an integrated update is applying') };
    if (ctx === null) return { ready: false, problem: noCli() };
    if (ctx.declarationFile === undefined) {
      const declared = await ensureDeclaration();
      return {
        ready: false,
        problem: undeclaredRefusal(command, declared.state === 'failed' ? declared.detail : 'no declaration was written'),
      };
    }
    return { ready: true, ctx };
  }

  /**
   * Resolve a `project_id` the renderer named into the path this session's own `list`
   * answer says it lives at — never the renderer's own claim. An id `list` does not
   * return is refused here, before any write-action argv is built; see `GATED_COMMANDS`'s
   * doc comment for why this is the security property the whole write surface rests on.
   * `bind` is the one write action with no existing project to resolve, and is handled
   * the other way round, through `offeredDirectories` above.
   */
  async function resolveProject(projectId: string): Promise<{ readonly path: string } | OperationResult<never>> {
    const ctx = await context();
    if (ctx === null) return noCli();
    const listing = await listProjects(ctx);
    if (!listing.ok) return listing;
    const found = listing.data.projects.find((project) => project.project_id === projectId);
    if (found === undefined) {
      return {
        ok: false,
        kind: 'refused',
        message: tx('dialog.app.projectUnknown', { project: projectId }),
        exitCode: null,
        command: 'devteam list',
        durationMs: 0,
      };
    }
    return { path: found.path };
  }

  /** A write channel was called with an argument that does not even typecheck as sent. */
  /** A request refused before anything was spawned, carrying the validator's own reason. */
  function refusedRequest(command: string, message: string): OperationResult<never> {
    return { ok: false, kind: 'refused', message, exitCode: null, command: `devteam ${command}`, durationMs: 0 };
  }

  function migrateOptions(validated: ValidatedBindRequest): MigrateOptions {
    return {
      ...(validated.providers !== undefined ? { providers: validated.providers } : {}),
      ...(validated.mode !== undefined ? { mode: validated.mode } : {}),
    };
  }

  function refusedBadArgument(command: string): OperationResult<never> {
    return {
      ok: false,
      kind: 'refused',
      message: tx('dialog.argumentRefused', { command: `devteam ${command}` }),
      exitCode: null,
      command: `devteam ${command}`,
      durationMs: 0,
    };
  }

  function toCliResolution(resolved: Resolution): CliResolution {
    if (resolved.found) {
      return {
        found: true,
        cli: {
          path: resolved.cli.path,
          source: resolved.cli.source,
          sourceDetail: resolved.cli.sourceDetail,
          storeVersion: resolved.cli.storeVersion,
          cliVersion: resolved.cli.cliVersion,
          jsonContract: resolved.cli.compat.jsonContract,
          minAppVersion: resolved.cli.compat.minAppVersion,
          storeSchemas: resolved.cli.compat.storeSchemas,
        },
        rejected: resolved.rejected,
      };
    }
    return {
      found: false,
      rejected: resolved.rejected,
      searchedCount: resolved.searched.length,
      searchedBySource: resolved.searchedBySource,
      remedy: resolved.remedy,
    };
  }

  handle(CHANNELS.buildInfo, (): BuildInfo => ({
    appVersion: deps.appVersion,
    electronVersion: deps.electronVersion,
    packaged: deps.packaged,
    codeSigned: CODE_SIGNED,
    hasWriteActions: HAS_WRITE_ACTIONS,
    // Derived from the same table `run()` enforces, not restated — a command added to
    // `GATED_COMMANDS` without a corresponding handler below would still show up here
    // honestly; one added to a hardcoded list here could silently claim a capability
    // the app does not actually have a handler for.
    mutatingCommandsRun: GATED_COMMANDS.map((command) => command.join(' ')),
  }));

  handle(CHANNELS.environment, async (): Promise<EnvironmentReport> => {
    const declared = await ensureDeclaration();
    const current = await ensureSettings();
    return {
      declaration: declared,
      settings: {
        path: current.path,
        problem: current.problem ?? null,
        cliPathConfigured: current.cliPath !== undefined,
      },
      workingDirectory,
      withheld:
        declared.state === 'failed'
          ? GATED_COMMANDS.map((command) => ({
              command: command.join(' '),
              reason: 'it can change the store and no schema declaration could be written',
            }))
          : [],
    };
  });

  handle(CHANNELS.resolveCli, async (): Promise<CliResolution> => {
    // A call to this channel is the user asking again, so it re-resolves. Everything
    // downstream is invalidated with it — a different CLI is a different verdict. The
    // settings file and the declaration are re-read too: a user who is retrying has
    // usually just edited one of them, and reusing a cached failure would hide the fix.
    generation += 1;
    resolution = null;
    resolving = null;
    handshake = null;
    settings = null;
    declaration = null;
    const resolved = toCliResolution(await ensureResolution());
    deps.onResolved?.(resolved);
    return resolved;
  });

  // The renderer calls `resolveCli` afterwards, which is the reset: a CLI that did not
  // exist a moment ago invalidates everything the empty resolution cached.
  // One install at a time: a second call (another window, a repeated click) joins the one
  // running rather than opening a second wizard.
  let installing: Promise<CliInstallResult> | null = null;
  handle(CHANNELS.installCli, async (): Promise<CliInstallResult> => {
    if (installing !== null) return installing;
    if (deps.installCli === undefined) return { outcome: 'unsupported', message: tx('dialog.app.cliInstallUnsupported') };
    const release = deps.enterMutation?.();
    if ((deps.enterMutation !== undefined && release === null) || (deps.enterMutation === undefined && deps.mutationBlocked?.() === true)) return { outcome: 'unsupported', message: tx('dialog.app.cliInstallUnsupported') };
    installing = Promise.resolve().then(() => deps.installCli!()).finally(() => {
      release?.();
      installing = null;
    });
    return installing;
  });

  handle(CHANNELS.handshake, async (): Promise<OperationResult<HandshakeView>> => {
    if (handshake !== null) return handshake;
    const ctx = await context();
    if (ctx === null) return noCli();
    // The real argument vector and the real duration. They were fabricated as
    // `'devteam compat --json'` and `0`, which the UI then rendered as fact.
    const started = generation;
    const call = await performHandshakeCall({ binary: ctx.binary, cwd: ctx.cwd });
    const verdict: OperationResult<HandshakeView> = {
      ok: true,
      outcome: 'success',
      data: call.view,
      command: call.command,
      durationMs: call.durationMs,
    };
    // A `resolveCli` reset while this call ran means it answered for the previous CLI:
    // return it to its caller, but do not let it stand as the new CLI's verdict.
    if (started === generation) handshake = verdict;
    return verdict;
  });

  handle(CHANNELS.listProjects, async () => {
    const ctx = await context();
    return ctx === null ? noCli() : listProjects(ctx);
  });

  // Spawns nothing — reads this app's own settings file. See `BindRequest.name`'s
  // comment above for why this channel is not in `CHANNELS`.
  handle(CHANNELS.projectNames, async (): Promise<Readonly<Record<string, string>>> => {
    const current = await ensureSettings();
    return current.projectNames;
  });

  // Spawns no mutating command — the name is this app's own record, like `bind`'s `name`.
  // The project id is checked against the registry so a stray id cannot grow the file.
  handle(CHANNELS.renameProject, async (_event, rawId: unknown, rawName: unknown): Promise<RenameProjectAnswer> => {
    if (typeof rawId !== 'string' || rawId === '' || rawId.length > 128) return { ok: false, message: tx('dialog.app.projectUnidentified') };
    if (rawName !== null) {
      if (typeof rawName !== 'string') return { ok: false, message: tx('dialog.app.nameNotText') };
      const problem = projectNameProblem(rawName, currentMainTranslator());
      if (problem !== null) return { ok: false, message: problem };
    }
    const known = await listPaths();
    if (known === null) return { ok: false, message: tx('dialog.app.projectListUnreadable') };
    if (!known.has(rawId)) return { ok: false, message: tx('dialog.app.projectNotBound') };
    try {
      if (rawName === null) await clearProjectName(deps.userDataDir, rawId);
      else await writeProjectName(deps.userDataDir, rawId, rawName);
    } catch (error) {
      return { ok: false, message: tx('dialog.app.nameNotSaved', { reason: error instanceof Error ? error.message : String(error) }) };
    } finally {
      settings = null;
    }
    return { ok: true };
  });

  // Spawns nothing — the folders are this app's own record (ADR-0021).
  handle(CHANNELS.projectFolders, async (): Promise<ProjectFolders> => {
    const current = await ensureSettings();
    return current.projectFolders;
  });

  handle(CHANNELS.saveProjectFolders, async (_event, raw: unknown): Promise<ProjectFoldersAnswer> => {
    const problem = projectFoldersProblem(raw);
    if (problem !== null) return { ok: false, message: tx('dialog.app.foldersRefused', { problem }) };
    // Written from a rebuilt copy, never from the renderer's own object: the check above
    // proves the shape, and this makes sure the shape is all that gets stored.
    const folders = sanitizeProjectFolders(raw as ProjectFolders);
    try {
      await writeProjectFolders(deps.userDataDir, folders);
    } catch (error) {
      return { ok: false, message: tx('dialog.app.foldersNotSaved', { reason: error instanceof Error ? error.message : String(error) }) };
    } finally {
      // Stale either way: a failed write may still have been preceded by a successful read.
      settings = null;
    }
    return { ok: true, folders };
  });

  handle(CHANNELS.catalogSummary, async () => {
    const ctx = await context();
    return ctx === null ? noCli() : catalogSummary(ctx);
  });

  handle(CHANNELS.catalogListing, async (_event, kind: unknown) => {
    const ctx = await context();
    if (ctx === null) return noCli();
    // The renderer names a kind, not a command. An unrecognised one is refused here
    // rather than forwarded, so nothing the renderer sends can become an argv entry
    // that was not on this list.
    if (kind !== 'agents' && kind !== 'skills' && kind !== 'commands') {
      return {
        ok: false,
        kind: 'refused',
        message: tx('dialog.app.unknownCatalogKind', { kind: String(kind) }),
        exitCode: null,
        command: 'devteam catalog',
        durationMs: 0,
      };
    }
    return catalogListing(ctx, kind satisfies CatalogKind);
  });

  handle(CHANNELS.catalogEntry, async (_event, name: unknown) => {
    const ctx = await context();
    if (ctx === null) return noCli();
    return catalogEntry(ctx, typeof name === 'string' ? name : '');
  });

  // ── first run (ADR-0030) ────────────────────────────────────────────────────

  /**
   * What the last `doctorMachine` answer offered as a fix, by finding index: the one place a
   * fix command lives. The renderer names an index and never sends a command, so nothing it
   * sends can become a process.
   */
  let machineFixes: readonly { readonly fix: string | null; readonly autoFixable: boolean }[] = [];

  /**
   * The first task the last `detectProject` / `startProject` reported for each folder this
   * session offered. `launchFirstTask` runs the launch kept here, never an argv the renderer
   * could have edited, and `start` (which carries the chosen provider) replaces `detect`'s.
   */
  const firstTasks = new Map<string, FirstTaskLaunch | null>();

  /** The repair in flight: one at a time whichever window asks, and every asker gets its outcome. */
  let repairing: Promise<OperationResult<StoreAccessReport>> | null = null;
  // Takes no argument: the argv is fixed, and anything the renderer sends is ignored.
  handle(CHANNELS.storeAccessRepair, (): Promise<OperationResult<StoreAccessReport>> => {
    repairing ??= (async (): Promise<OperationResult<StoreAccessReport>> => {
      const gated = await gatedContext('store access');
      return gated.ready ? repairStoreAccess(gated.ctx) : gated.problem;
    })().finally(() => {
      repairing = null;
    });
    return repairing;
  });

  handle(CHANNELS.doctorMachine, async (): Promise<OperationResult<DoctorReport>> => {
    const gated = await gatedContext('doctor');
    if (!gated.ready) return gated.problem;
    const result = await doctorMachine(gated.ctx);
    machineFixes = result.ok
      ? result.data.findings.map((finding) => ({ fix: finding.fix ?? null, autoFixable: finding.auto_fixable === true }))
      : [];
    return result;
  });

  // ── health check and update (ADR-0078) ─────────────────────────────────────

  handle(CHANNELS.projectHealthCheck, async (_event, projectId: unknown): Promise<OperationResult<DoctorReport>> => {
    if (typeof projectId !== 'string') return refusedBadArgument('doctor');
    const resolved = await resolveProject(projectId);
    if (!('path' in resolved)) return resolved;
    const gated = await gatedContext('doctor');
    if (!gated.ready) return gated.problem;
    return projectDoctor(gated.ctx, resolved.path);
  });

  handle(CHANNELS.checkForUpdate, async (): Promise<OperationResult<UpdateCheck>> => {
    const gated = await gatedContext('update');
    if (!gated.ready) return gated.problem;
    return checkForUpdate(gated.ctx);
  });

  handle(CHANNELS.applyUpdate, (): Promise<OperationResult<UpdateReport>> => Promise.resolve(refusedPreferences(tx('dialog.app.cliInstallUnsupported'))));

  handle(CHANNELS.runMachineFix, async (_event, index: unknown): Promise<MachineFixAnswer> => {
    if (typeof index !== 'number' || !Number.isInteger(index)) return { ran: false, message: tx('dialog.app.fixNotOffered') };
    const entry = machineFixes[index];
    if (entry === undefined || entry.fix === null || !entry.autoFixable) {
      return { ran: false, message: tx('dialog.app.fixNotOffered') };
    }
    if (deps.runFix === undefined) return { ran: false, message: tx('dialog.app.fixUnavailable') };
    const release = deps.enterMutation?.();
    if (deps.mutationBlocked?.() === true || (deps.enterMutation !== undefined && release === null)) return { ran: false, message: tx('dialog.app.fixUnavailable') };
    try {
      const resolved = await ensureResolution();
      if (deps.mutationBlocked?.() === true) return { ran: false, message: tx('dialog.app.fixUnavailable') };
      return await deps.runFix(entry.fix, resolved.found ? resolved.cli.path : null);
    } finally { release?.(); }
  });

  handle(CHANNELS.detectProject, async (_event, path: unknown): Promise<OperationResult<DetectReport>> => {
    if (typeof path !== 'string' || !offeredDirectories.has(path)) {
      return refusedRequest('detect', 'this app never offered that directory; call chooseProjectDirectory first');
    }
    const ctx = await context();
    if (ctx === null) return noCli();
    const result = await detect(ctx, path);
    if (result.ok) firstTasks.set(path, result.data.first_task?.launch ?? null);
    return result;
  });

  handle(CHANNELS.startProject, async (_event, request: unknown): Promise<OperationResult<StartReport>> => {
    if (request === null || typeof request !== 'object') return refusedRequest('start', 'a start request must be an object');
    const raw = request as Record<string, unknown>;
    const path = raw['path'];
    if (typeof path !== 'string' || !offeredDirectories.has(path)) {
      return refusedRequest('start', 'this app never offered that directory; call chooseProjectDirectory first');
    }
    let provider: BindProvider | undefined;
    if (raw['provider'] !== undefined) {
      if (!PROVIDERS.includes(raw['provider'] as BindProvider)) return refusedRequest('start', 'that is not a provider this app knows');
      provider = raw['provider'] as BindProvider;
    }
    let type: ProjectType | undefined;
    if (raw['type'] !== undefined) {
      if (!PROJECT_TYPES.includes(raw['type'] as ProjectType)) return refusedRequest('start', 'that is not a project type');
      type = raw['type'] as ProjectType;
    }
    const gated = await gatedContext('start');
    if (!gated.ready) return gated.problem;
    const result = await start(gated.ctx, path, {
      ...(provider !== undefined ? { provider } : {}),
      ...(type !== undefined ? { type } : {}),
    });
    if (result.ok) firstTasks.set(path, result.data.first_task?.launch ?? null);
    return result;
  });

  handle(CHANNELS.launchFirstTask, async (_event, path: unknown): Promise<LaunchFirstTaskAnswer> => {
    if (typeof path !== 'string' || !offeredDirectories.has(path)) {
      return { launched: false, message: tx('dialog.app.folderNotOffered') };
    }
    const launch = firstTasks.get(path);
    if (launch === undefined || launch === null) {
      return { launched: false, message: tx('dialog.app.noReadOnly') };
    }
    const problem = launchArgvProblem(launch.argv, tx);
    if (problem !== null) return { launched: false, message: problem };
    if (deps.launchTerminal === undefined) return { launched: false, message: tx('dialog.app.noTerminal') };
    return deps.launchTerminal(path, launch.argv);
  });

  // ADR-0060. Takes no argument: it installs every missing helper tool, never a named one. Apart
  // from bind and start (which pass `--no-tools`) so its long deadline never holds a bind open.
  handle(CHANNELS.installTools, async (): Promise<OperationResult<ToolsReport>> => {
    const gated = await gatedContext('tools install');
    if (!gated.ready) return gated.problem;
    return installTools(gated.ctx);
  });

  handle(CHANNELS.onboardingState, async (): Promise<OnboardingState> => {
    const current = await ensureSettings();
    return { completed: current.onboardingCompleted };
  });

  handle(CHANNELS.completeOnboarding, async (): Promise<OnboardingState> => {
    try {
      await writeOnboardingCompleted(deps.userDataDir);
    } catch {
      // The flag is a convenience: a failed write means the wizard may show again, which is
      // better than blocking the user on their own settings file.
    } finally {
      settings = null;
    }
    return { completed: true };
  });

  // ── write actions ────────────────────────────────────────────────────────────

  handle(CHANNELS.chooseProjectDirectory, async (): Promise<DirectoryChoice> => {
    const result = await dialog.showOpenDialog({ properties: ['openDirectory'] });
    const picked = result.filePaths[0];
    if (result.canceled || picked === undefined) return { chosen: false };
    const path = projectFolderFor(picked);
    offeredDirectories.add(path);
    return { chosen: true, path };
  });

  handle(CHANNELS.bindProject, async (_event, request: unknown): Promise<OperationResult<BindReport>> => {
    const validated = validateBindRequest(request, offeredDirectories);
    if (typeof validated === 'string') {
      return {
        ok: false,
        kind: 'refused',
        message: validated,
        exitCode: null,
        command: 'devteam bind',
        durationMs: 0,
      };
    }
    const gated = await gatedContext('bind');
    if (!gated.ready) return gated.problem;
    const result = await bindProject(gated.ctx, validated.path, {
      ...(validated.providers !== undefined ? { providers: validated.providers } : {}),
      ...(validated.mode !== undefined ? { mode: validated.mode } : {}),
      ...(validated.pin !== undefined ? { pin: validated.pin } : {}),
    });
    if (result.ok && validated.name !== undefined) {
      try {
        await writeProjectName(deps.userDataDir, result.data.project_id, validated.name);
        // The cached copy `ensureSettings()` holds is now stale; drop it so the next
        // `projectNames()` call sees the name that was just written rather than the
        // snapshot read before this bind ran.
        settings = null;
      } catch {
        // Best-effort: this app's own local convenience record, not the framework's
        // write. A bind that succeeded must be reported as succeeded even when naming it
        // afterward failed — see `BindRequest.name`'s doc comment in `shared/api.ts`.
      }
    }
    return result;
  });

  // `migrate` has `bind`'s provenance rule, and the same validator: its target is a
  // directory with no registry entry yet, so there is no `project_id` to resolve — the
  // path must be one this process handed back through the picker. `pin` is refused by the
  // validator's caller below rather than silently dropped: migrate takes no `--pin`.
  const validateMigrateRequest = (request: unknown): ValidatedBindRequest | string => {
    if (typeof request === 'object' && request !== null && 'pin' in request) return '`pin` is not a migrate option';
    return validateBindRequest(request, offeredDirectories);
  };

  handle(CHANNELS.planMigration, async (_event, request: unknown): Promise<OperationResult<MigrationPlan>> => {
    const validated = validateMigrateRequest(request);
    if (typeof validated === 'string') return refusedRequest('migrate', validated);
    const gated = await gatedContext('migrate');
    if (!gated.ready) return gated.problem;
    return planMigration(gated.ctx, validated.path, migrateOptions(validated));
  });

  handle(CHANNELS.applyMigration, async (_event, request: unknown): Promise<OperationResult<MigrationReport>> => {
    const validated = validateMigrateRequest(request);
    if (typeof validated === 'string') return refusedRequest('migrate', validated);
    const gated = await gatedContext('migrate');
    if (!gated.ready) return gated.problem;
    const result = await applyMigration(gated.ctx, validated.path, migrateOptions(validated));
    if (result.ok && validated.name !== undefined) {
      try {
        await writeProjectName(deps.userDataDir, result.data.project_id, validated.name);
        settings = null; // see the same line in the bindProject handler
      } catch {
        // Best-effort, exactly as for a bind: the migration succeeded either way.
      }
    }
    return result;
  });

  handle(CHANNELS.unbindProject, async (_event, projectId: unknown): Promise<OperationResult<UnbindReport>> => {
    if (typeof projectId !== 'string') return refusedBadArgument('unbind');
    const resolved = await resolveProject(projectId);
    if (!('path' in resolved)) return resolved;
    const gated = await gatedContext('unbind');
    if (!gated.ready) return gated.problem;
    return unbindProject(gated.ctx, projectId);
  });

  handle(CHANNELS.syncProject, async (_event, projectId: unknown): Promise<OperationResult<BindReport>> => {
    if (typeof projectId !== 'string') return refusedBadArgument('sync');
    const resolved = await resolveProject(projectId);
    if (!('path' in resolved)) return resolved;
    const gated = await gatedContext('sync');
    if (!gated.ready) return gated.problem;
    return syncProject(gated.ctx, projectId);
  });

  handle(CHANNELS.syncAllProjects, async (): Promise<OperationResult<SyncAllReport>> => {
    const gated = await gatedContext('sync');
    if (!gated.ready) return gated.problem;
    return syncAllProjects(gated.ctx);
  });

  handle(
    CHANNELS.setPin,
    async (_event, projectId: unknown, version: unknown): Promise<OperationResult<PinReport>> => {
      if (typeof projectId !== 'string') return refusedBadArgument('pin');
      // `null` is a release; anything else must be a non-empty string — never the empty
      // string `setPin(id, null)` must not become. See `setPin`'s own doc comment.
      if (version !== null && typeof version !== 'string') return refusedBadArgument('pin');
      if (version !== null && pinProblem(version) !== null) return refusedBadArgument('pin');
      const resolved = await resolveProject(projectId);
      if (!('path' in resolved)) return resolved;
      const gated = await gatedContext('pin');
      if (!gated.ready) return gated.problem;
      return setPin(gated.ctx, resolved.path, version);
    },
  );

  handle(CHANNELS.planUpgrade, async (_event, projectId: unknown): Promise<OperationResult<UpgradePlan>> => {
    if (typeof projectId !== 'string') return refusedBadArgument('upgrade');
    const resolved = await resolveProject(projectId);
    if (!('path' in resolved)) return resolved;
    const gated = await gatedContext('upgrade');
    if (!gated.ready) return gated.problem;
    return planUpgrade(gated.ctx, resolved.path);
  });

  handle(CHANNELS.applyUpgrade, async (_event, projectId: unknown): Promise<OperationResult<UpgradeReport>> => {
    if (typeof projectId !== 'string') return refusedBadArgument('upgrade');
    const resolved = await resolveProject(projectId);
    if (!('path' in resolved)) return resolved;
    const gated = await gatedContext('upgrade');
    if (!gated.ready) return gated.problem;
    return applyUpgrade(gated.ctx, resolved.path);
  });

  handle(
    CHANNELS.projectPreferences,
    async (_event, projectId: unknown): Promise<OperationResult<ProjectPreferencesView>> => {
      if (typeof projectId !== 'string') return refusedBadArgument('prefs list');
      const resolved = await resolveProject(projectId);
      if (!('path' in resolved)) return resolved;
      const ctx = await context();
      if (ctx === null) return noCli();
      const current = await prefsList(ctx, resolved.path);
      if (!current.ok) return current;
      // The app's own working directory is its `userData`, never a project, so `prefs list`
      // there is the cascade minus any project layer — what a reset falls back to. Trusted
      // only when the CLI confirms it resolved no project; otherwise it is reported unknown.
      const base = await prefsList(ctx, workingDirectory);
      const inherited = base.ok && base.data.project_id === null ? base.data.values : null;
      return { ...current, data: { ...current.data, inherited } };
    },
  );

  // ── global skills ──────────────────────────────────────────────────────────

  handle(CHANNELS.listSkills, async (_event, provider: unknown): Promise<OperationResult<SkillList>> => {
    const ctx = await context();
    if (ctx === null) return noCli();
    if (!SKILL_FILTERS.includes(provider as SkillProviderFilter)) return refusedBadArgument('skills list');
    return listSkills(ctx, provider as SkillProviderFilter);
  });

  handle(
    CHANNELS.showSkill,
    async (_event, name: unknown, root: unknown): Promise<OperationResult<SkillDetail>> => {
      const ctx = await context();
      if (ctx === null) return noCli();
      if (typeof name !== 'string' || typeof root !== 'string') return refusedBadArgument('skills show');
      return showSkill(ctx, name, root);
    },
  );

  /**
   * The last source the picker returned this session, held here and never handed to the
   * renderer as something it can send back — a retry names `previous`, and this process
   * supplies the path. That is how "retry with replace" works without the renderer ever
   * holding a path it could substitute.
   */
  let lastSkillSource: { readonly path: string; readonly kind: 'folder' | 'archive' | 'file' } | null = null;

  handle(CHANNELS.installSkill, async (_event, request: unknown): Promise<SkillInstallAnswer> => {
    const refused = (message: string): SkillInstallAnswer => ({
      picked: true,
      source: '',
      result: {
        ok: false,
        kind: 'refused',
        message,
        exitCode: null,
        command: 'devteam skills install',
        durationMs: 0,
      },
    });
    const validated = validateSkillInstallRequest(request);
    if (typeof validated === 'string') return refused(tx('dialog.app.refusedWith', { command: 'devteam skills install', reason: validated }));
    // Gate before the picker: a withheld action must not open a dialog and then fail.
    const gated = await gatedContext('skills install');
    if (!gated.ready) return { picked: true, source: '', result: gated.problem };

    let chosen: { readonly path: string; readonly kind: 'folder' | 'archive' | 'file' };
    if (validated.source === 'previous') {
      if (lastSkillSource === null) return refused(tx('dialog.app.noPreviousSource'));
      chosen = lastSkillSource;
    } else {
      const picked = await dialog.showOpenDialog(skillPickerOptions(process.platform));
      const path = picked.filePaths[0];
      if (picked.canceled || path === undefined) return { picked: false };
      chosen = classifySkillPick(path);
      lastSkillSource = chosen;
    }
    if (chosen.kind === 'archive' && validated.link) {
      return refused(tx('dialog.app.refusedWith', { command: 'devteam skills install', reason: tx('dialog.app.skillLinkFolder') }));
    }
    const result = await installSkill(gated.ctx, chosen.path, {
      providers: validated.providers,
      replace: validated.replace,
      link: validated.link,
    });
    return { picked: true, source: chosen.path, result };
  });

  handle(
    CHANNELS.removeSkill,
    async (_event, request: unknown): Promise<OperationResult<SkillRemoveReport>> => {
      if (request === null || typeof request !== 'object') return refusedBadArgument('skills remove');
      const { name, root } = request as { name?: unknown; root?: unknown };
      const problem = skillTargetProblem(name, root);
      if (problem !== null || typeof name !== 'string' || typeof root !== 'string') {
        return refusedBadArgument('skills remove');
      }
      const ctx = await context();
      if (ctx === null) return noCli();
      // The target must be a skill this session's own `skills list` returns, and not a
      // managed one — the CLI refuses that at exit 4, but a refusal before the argv is built
      // is the same posture `resolveProject` takes for the project lifecycle.
      const listing = await listSkills(ctx, 'all');
      if (!listing.ok) return listing;
      const found = listing.data.skills.find((skill) => skill.name === name.trim() && skill.root === root);
      if (found === undefined) {
        return {
          ok: false,
          kind: 'refused',
          message: tx('dialog.app.notSkillInRoot', { name, root }),
          exitCode: null,
          command: 'devteam skills list',
          durationMs: 0,
        };
      }
      if (found.managed) {
        return {
          ok: false,
          kind: 'refused',
          message: tx('dialog.app.skillManaged', { name }),
          exitCode: null,
          command: 'devteam skills remove',
          durationMs: 0,
        };
      }
      const gated = await gatedContext('skills remove');
      if (!gated.ready) return gated.problem;
      return removeSkill(gated.ctx, name, root);
    },
  );

  /**
   * A batch of project-layer writes, applied in order and stopped at the first failure.
   *
   * Each key is checked against **this project's own `prefs list` answer** before anything
   * is written, so the renderer cannot aim `prefs set` at a key the framework does not
   * declare — an unknown key would otherwise be written and carried forever as `unknown`.
   * The scope is fixed to `project` in `cli/operations.ts`; there is no way to reach the
   * global layer through this channel.
   */
  handle(
    CHANNELS.updateProjectPreferences,
    async (_event, projectId: unknown, changes: unknown): Promise<OperationResult<PreferenceUpdateReport>> => {
      if (typeof projectId !== 'string') return refusedBadArgument('prefs set');
      const parsed = parsePreferenceChanges(changes);
      if (typeof parsed === 'string') {
        return refusedPreferences(tx('dialog.app.refusedWith', { command: 'devteam prefs set', reason: parsed }));
      }
      const resolved = await resolveProject(projectId);
      if (!('path' in resolved)) return resolved;
      const gated = await gatedContext('prefs set');
      if (!gated.ready) return gated.problem;

      const listing = await prefsList(gated.ctx, resolved.path);
      if (!listing.ok) return listing;
      const known = new Set(Object.keys(listing.data.values).filter((key) => !listing.data.unknown.includes(key)));
      const stranger = parsed.find((change) => !known.has(change.key));
      if (stranger !== undefined) {
        return refusedPreferences(
          tx('dialog.app.strangerKey', { key: stranger.key, version: String(listing.data.version) }),
        );
      }

      const consenting = parsed.filter(
        (change) => change.action === 'set' && CONSENT_KEYS.has(change.key) && change.value === true,
      );
      if (consenting.length > 0 && !(await confirmConsent(consenting.map((change) => change.key), deps.dialogIcon ?? null))) {
        return refusedPreferences(tx('dialog.app.consentUnconfirmed'));
      }

      const started = Date.now();
      const applied: PreferenceChange[] = [];
      for (const change of parsed) {
        const result =
          change.action === 'unset'
            ? await prefsUnset(gated.ctx, resolved.path, change.key)
            : await prefsSet(gated.ctx, resolved.path, change.key, change.value);
        if (!result.ok) {
          return {
            ok: true,
            outcome: 'success',
            data: { applied, failed: { change, problem: result } },
            command: result.command,
            durationMs: Date.now() - started,
          };
        }
        applied.push(change);
      }
      return {
        ok: true,
        outcome: 'success',
        data: { applied, failed: null },
        command: 'devteam prefs set --scope project',
        durationMs: Date.now() - started,
      };
    },
  );

  // ── plugins (ADR-0019) ─────────────────────────────────────────────────────────────
  //
  // Every plugin write first re-reads **this project's own `plugin list`** and checks the
  // plugin, the action and each config key against it: the renderer names things, this
  // process decides whether they exist. The set of runnable things changes only with a
  // core release, and `plugin run` never receives anything but two identifiers.

  /** The plugin `name` in this project's own list, or the problem to return instead. */
  async function findPlugin(
    ctx: CliContext,
    path: string | null,
    name: string,
    command: string,
  ): Promise<{ readonly plugin: PluginView } | OperationResult<never>> {
    const listing = await (path === null ? globalPluginList(ctx) : pluginList(ctx, path));
    if (!listing.ok) return listing;
    const plugin = listing.data.plugins.find((entry) => entry.name === name);
    if (plugin === undefined) return refusedPlugin(command, tx('dialog.app.notPlugin', { name }));
    return { plugin };
  }

  function pluginLinkProblem(value: unknown): string | null {
    const invalid = tx('dialog.app.pluginLinkInvalid');
    if (typeof value !== 'string' || value.length === 0 || value.length > 2_048) return invalid;
    let parsed: URL;
    try { parsed = new URL(value); } catch { return invalid; }
    if (parsed.protocol !== 'https:' || parsed.username !== '' || parsed.password !== '' || parsed.port !== '' || parsed.search !== '') return invalid;
    const host = parsed.hostname.toLowerCase();
    if (host === 'localhost' || host.endsWith('.localhost') || host === 'metadata.google.internal' || /^\d{1,3}(\.\d{1,3}){3}$/.test(host) || host.includes(':')) return invalid;
    if (!/^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$/.test(host)) return invalid;
    return value === `https://${host}${parsed.pathname}${parsed.hash}` ? null : invalid;
  }

  handle(CHANNELS.globalPlugins, async () => {
    const ctx = await context();
    return ctx === null ? noCli() : globalPluginList(ctx);
  });

  handle(CHANNELS.openGlobalPluginLink, async (_event, name: unknown, url: unknown) => {
    if (typeof name !== 'string' || !PLUGIN_NAME.test(name)) return refusedBadArgument('plugin global link');
    const problem = pluginLinkProblem(url);
    if (problem !== null) return refusedRequest('plugin global link', problem);
    const ctx = await context();
    if (ctx === null) return noCli();
    const found = await findPlugin(ctx, null, name, 'plugin global link');
    if (!('plugin' in found)) return found;
    const links = [...(found.plugin.links ?? []).map((link) => link.url), found.plugin.homepage];
    if (!links.includes(url as string)) return refusedRequest('plugin global link', 'the URL is not declared by this plugin');
    await shell.openExternal(url as string, { activate: true });
    return { ok: true, outcome: 'success', data: {}, command: 'devteam plugin global link', durationMs: 0 };
  });

  handle(CHANNELS.installGlobalPlugin, async (_event, name: unknown) => {
    if (typeof name !== 'string' || !PLUGIN_NAME.test(name)) return refusedBadArgument('plugin global install');
    const gated = await gatedContext('plugin global install');
    if (!gated.ready) return gated.problem;
    const found = await findPlugin(gated.ctx, null, name, 'plugin global install');
    if (!('plugin' in found)) return found;
    if (found.plugin.install == null) return refusedRequest('plugin global install', 'this plugin has no managed installer');
    return globalPluginInstall(gated.ctx, name);
  });

  handle(CHANNELS.setGlobalPluginEnabled, async (_event, name: unknown, enabled: unknown) => {
    const command = enabled === false ? 'plugin global disable' : 'plugin global enable';
    if (typeof name !== 'string' || !PLUGIN_NAME.test(name) || typeof enabled !== 'boolean') return refusedBadArgument(command);
    const gated = await gatedContext(command);
    if (!gated.ready) return gated.problem;
    const found = await findPlugin(gated.ctx, null, name, command);
    if (!('plugin' in found)) return found;
    return globalPluginToggle(gated.ctx, name, enabled);
  });

  handle(CHANNELS.updateGlobalPluginConfig, async (_event, name: unknown, changes: unknown): Promise<OperationResult<PluginConfigUpdateReport>> => {
    if (typeof name !== 'string' || !PLUGIN_NAME.test(name)) return refusedBadArgument('plugin global config set');
    const parsed = parsePluginConfigChanges(changes);
    if (typeof parsed === 'string') return refusedPlugin('plugin global config set', parsed);
    const gated = await gatedContext('plugin global config set');
    if (!gated.ready) return gated.problem;
    if (parsed.some((change) => change.action === 'unset')) {
      const unsetGate = await gatedContext('plugin global config unset');
      if (!unsetGate.ready) return unsetGate.problem;
    }
    const found = await findPlugin(gated.ctx, null, name, 'plugin global config set');
    if (!('plugin' in found)) return found;
    const fields = new Map(found.plugin.config_fields.map((field) => [field.key, field]));
    for (const change of parsed) {
      const field = fields.get(change.key);
      if (field === undefined || !isEditable(field)) return refusedPlugin('plugin global config set', 'unknown or uneditable config field');
      if (change.action === 'set') {
        const problem = pluginValueProblem(field, change.value, tx);
        if (problem !== null) return refusedPlugin('plugin global config set', problem);
      }
    }
    const started = Date.now();
    const applied: PluginConfigChange[] = [];
    let reconciliation: PluginConfigUpdateReport['reconciliation'];
    for (const change of parsed) {
      const field = fields.get(change.key) as PluginConfigField;
      const result = await globalPluginConfig(gated.ctx, name, change.key, change.action === 'unset' ? null : serializePluginValue(field, change.value));
      if (!result.ok) return { ok: true, outcome: 'success', data: { applied, failed: { change, problem: result }, ...(reconciliation ? { reconciliation } : {}) }, command: result.command, durationMs: Date.now() - started };
      reconciliation = result.data.reconciliation;
      applied.push(change);
    }
    return { ok: true, outcome: 'success', data: { applied, failed: null, ...(reconciliation ? { reconciliation } : {}) }, command: 'devteam plugin global config set', durationMs: Date.now() - started };
  });

  handle(CHANNELS.projectPlugins, async (_event, projectId: unknown): Promise<OperationResult<PluginList>> => {
    if (typeof projectId !== 'string') return refusedBadArgument('plugin list');
    const resolved = await resolveProject(projectId);
    if (!('path' in resolved)) return resolved;
    const ctx = await context();
    if (ctx === null) return noCli();
    return pluginList(ctx, resolved.path);
  });

  handle(CHANNELS.openPluginLink, async (_event, projectId: unknown, name: unknown, url: unknown): Promise<OperationResult<Record<string, never>>> => {
    if (typeof projectId !== 'string' || typeof name !== 'string') return refusedBadArgument('plugin link');
    const problem = pluginLinkProblem(url);
    if (problem !== null) return refusedRequest('plugin link', problem);
    const resolved = await resolveProject(projectId);
    if (!('path' in resolved)) return resolved;
    const ctx = await context();
    if (ctx === null) return noCli();
    const found = await findPlugin(ctx, resolved.path, name, 'plugin link');
    if (!('plugin' in found)) return found;
    const links = [...(found.plugin.links ?? []).map((link) => link.url), found.plugin.homepage].filter((link): link is string => link !== null);
    if (!links.includes(url as string)) return refusedRequest('plugin link', 'the URL is not declared by this plugin');
    await shell.openExternal(url as string, { activate: true });
    return { ok: true, outcome: 'success', data: {}, command: 'devteam plugin link', durationMs: 0 };
  });

  handle(CHANNELS.installPlugin, async (_event, projectId: unknown, name: unknown, requirement: unknown): Promise<OperationResult<PluginInstallReport>> => {
    if (typeof projectId !== 'string' || typeof name !== 'string' || !PLUGIN_NAME.test(name) || (requirement !== undefined && typeof requirement !== 'string')) return refusedBadArgument('plugin install');
    const resolved = await resolveProject(projectId);
    if (!('path' in resolved)) return resolved;
    const gated = await gatedContext('plugin install');
    if (!gated.ready) return gated.problem;
    const found = await findPlugin(gated.ctx, resolved.path, name, 'plugin install');
    if (!('plugin' in found)) return found;
    if (typeof requirement === 'string') {
      const declared = found.plugin.requirements.find((entry) => entry.binary === requirement);
      if (declared === undefined || declared.managed_tool === null || declared.managed_tool === undefined) return refusedRequest('plugin install', 'this requirement has no managed installer');
      return pluginInstall(gated.ctx, resolved.path, name, requirement);
    }
    if (found.plugin.install === null || found.plugin.install === undefined) return refusedRequest('plugin install', 'this plugin has no managed installer');
    return pluginInstall(gated.ctx, resolved.path, name);
  });

  handle(
    CHANNELS.setPluginEnabled,
    async (_event, projectId: unknown, name: unknown, enabled: unknown): Promise<OperationResult<PluginToggleReport>> => {
      const command = enabled === false ? 'plugin disable' : 'plugin enable';
      if (typeof projectId !== 'string' || typeof name !== 'string' || typeof enabled !== 'boolean') {
        return refusedBadArgument(command);
      }
      if (!PLUGIN_NAME.test(name)) return refusedPlugin(command, 'a plugin name is lowercase letters, digits and dashes');
      const resolved = await resolveProject(projectId);
      if (!('path' in resolved)) return resolved;
      const gated = await gatedContext(command);
      if (!gated.ready) return gated.problem;
      const found = await findPlugin(gated.ctx, resolved.path, name, command);
      if (!('plugin' in found)) return found;
      return enabled ? pluginEnable(gated.ctx, resolved.path, name) : pluginDisable(gated.ctx, resolved.path, name);
    },
  );

  handle(
    CHANNELS.updatePluginConfig,
    async (
      _event,
      projectId: unknown,
      name: unknown,
      changes: unknown,
    ): Promise<OperationResult<PluginConfigUpdateReport>> => {
      if (typeof projectId !== 'string' || typeof name !== 'string') return refusedBadArgument('plugin config set');
      const parsed = parsePluginConfigChanges(changes);
      if (typeof parsed === 'string') return refusedPlugin('plugin config set', tx('dialog.app.refusedWith', { command: 'devteam plugin config set', reason: parsed }));
      const resolved = await resolveProject(projectId);
      if (!('path' in resolved)) return resolved;
      const gated = await gatedContext('plugin config set');
      if (!gated.ready) return gated.problem;
      const found = await findPlugin(gated.ctx, resolved.path, name, 'plugin config set');
      if (!('plugin' in found)) return found;

      const fields = new Map<string, PluginConfigField>(found.plugin.config_fields.map((field) => [field.key, field]));
      for (const change of parsed) {
        const field = fields.get(change.key);
        if (field === undefined) {
          return refusedPlugin('plugin config set', tx('dialog.app.pluginUnknownKey', { key: change.key, name }));
        }
        if (!isEditable(field)) {
          return refusedPlugin('plugin config set', tx('dialog.app.pluginCannotEdit', { key: change.key, type: String(field.type) }));
        }
        if (change.action === 'set') {
          const problem = pluginValueProblem(field, change.value, tx);
          if (problem !== null) return refusedPlugin('plugin config set', `\`${change.key}\`: ${problem}`);
        }
      }

      const started = Date.now();
      const applied: PluginConfigChange[] = [];
      for (const change of parsed) {
        const field = fields.get(change.key) as PluginConfigField;
        const result =
          change.action === 'unset'
            ? await pluginConfigUnset(gated.ctx, resolved.path, name, change.key)
            : await pluginConfigSet(gated.ctx, resolved.path, name, change.key, serializePluginValue(field, change.value));
        if (!result.ok) {
          return {
            ok: true,
            outcome: 'success',
            data: { applied, failed: { change, problem: result } },
            command: result.command,
            durationMs: Date.now() - started,
          };
        }
        applied.push(change);
      }
      return {
        ok: true,
        outcome: 'success',
        data: { applied, failed: null },
        command: 'devteam plugin config set',
        durationMs: Date.now() - started,
      };
    },
  );

  // ── integrations (ADR-0023) ────────────────────────────────────────────────────────
  //
  // Account-level connections to an external API. The renderer names an integration and a
  // key; the CLI owns the descriptors and rejects anything it does not declare. `projectId`
  // is optional: `null` means no project, a string is resolved against the registry exactly
  // as the plugin handlers do. The token is forwarded over stdin to one invocation and is
  // never logged, returned, or kept in this process.

  /** `null` for "no project", a registered project's path for an id, or the refusal to return. */
  async function integrationProject(projectId: unknown): Promise<{ readonly path: string | null } | OperationResult<never>> {
    if (projectId === null) return { path: null };
    if (typeof projectId !== 'string') return refusedBadArgument('integration');
    return resolveProject(projectId);
  }

  handle(CHANNELS.integrationList, async (_event, projectId: unknown): Promise<OperationResult<IntegrationList>> => {
    const resolved = await integrationProject(projectId);
    if (!('path' in resolved)) return resolved;
    const ctx = await context();
    if (ctx === null) return noCli();
    return integrationList(ctx, resolved.path);
  });

  handle(
    CHANNELS.integrationConnect,
    async (
      _event,
      name: unknown,
      fields: unknown,
      token: unknown,
      projectId: unknown,
    ): Promise<OperationResult<IntegrationConnectReport>> => {
      if (typeof name !== 'string') return refusedBadArgument('integration connect');
      const problem = integrationFieldsProblem(fields) ?? integrationTokenProblem(token);
      if (problem !== null) return refusedRequest('integration connect', tx('dialog.app.refusedWith', { command: 'devteam integration connect', reason: problem }));
      const resolved = await integrationProject(projectId);
      if (!('path' in resolved)) return resolved;
      const gated = await gatedContext('integration connect');
      if (!gated.ready) return gated.problem;
      return integrationConnect(
        gated.ctx,
        resolved.path,
        name,
        fields as Readonly<Record<string, string>>,
        typeof token === 'string' ? token : null,
      );
    },
  );

  handle(
    CHANNELS.integrationTest,
    async (_event, name: unknown, projectId: unknown): Promise<OperationResult<IntegrationTestReport>> => {
      if (typeof name !== 'string') return refusedBadArgument('integration test');
      const resolved = await integrationProject(projectId);
      if (!('path' in resolved)) return resolved;
      const gated = await gatedContext('integration test');
      if (!gated.ready) return gated.problem;
      return integrationTest(gated.ctx, resolved.path, name);
    },
  );

  handle(
    CHANNELS.integrationDisconnect,
    async (_event, name: unknown, keepToken: unknown): Promise<OperationResult<IntegrationDisconnectReport>> => {
      if (typeof name !== 'string' || typeof keepToken !== 'boolean') return refusedBadArgument('integration disconnect');
      const gated = await gatedContext('integration disconnect');
      if (!gated.ready) return gated.problem;
      return integrationDisconnect(gated.ctx, name, keepToken);
    },
  );

  handle(
    CHANNELS.integrationConfigSet,
    async (
      _event,
      name: unknown,
      key: unknown,
      value: unknown,
      projectId: unknown,
    ): Promise<OperationResult<IntegrationConfigWrite>> => {
      if (typeof name !== 'string' || typeof key !== 'string' || typeof value !== 'string') {
        return refusedBadArgument('integration config set');
      }
      const resolved = await integrationProject(projectId);
      if (!('path' in resolved)) return resolved;
      const gated = await gatedContext('integration config set');
      if (!gated.ready) return gated.problem;
      return integrationConfigSet(gated.ctx, resolved.path, name, key, value);
    },
  );

  handle(
    CHANNELS.integrationConfigUnset,
    async (_event, name: unknown, key: unknown, projectId: unknown): Promise<OperationResult<IntegrationConfigWrite>> => {
      if (typeof name !== 'string' || typeof key !== 'string') return refusedBadArgument('integration config unset');
      const resolved = await integrationProject(projectId);
      if (!('path' in resolved)) return resolved;
      const gated = await gatedContext('integration config unset');
      if (!gated.ready) return gated.problem;
      return integrationConfigUnset(gated.ctx, resolved.path, name, key);
    },
  );

  handle(
    CHANNELS.integrationPrepare,
    async (_event, name: unknown, key: unknown, value: unknown, projectId: unknown): Promise<OperationResult<IntegrationPrepareReport>> => {
      if (typeof name !== 'string' || typeof key !== 'string' || typeof value !== 'string' || typeof projectId !== 'string') {
        return refusedBadArgument('integration prepare');
      }
      const resolved = await integrationProject(projectId);
      if (!('path' in resolved)) return resolved;
      const gated = await gatedContext('integration prepare');
      if (!gated.ready) return gated.problem;
      return integrationPrepare(gated.ctx, resolved.path, name, key, value);
    },
  );

  handle(
    CHANNELS.integrationResources,
    async (_event, name: unknown, kind: unknown, projectId: unknown): Promise<OperationResult<IntegrationResources>> => {
      if (typeof name !== 'string' || typeof kind !== 'string') return refusedBadArgument('integration resources');
      const resolved = await integrationProject(projectId);
      if (!('path' in resolved)) return resolved;
      const ctx = await context();
      if (ctx === null) return noCli();
      return integrationResources(ctx, resolved.path, name, kind);
    },
  );

  // ── local credentials file (ADR-0024) ──────────────────────────────────────────────
  //
  // The project is named by id and resolved against the registry; the renderer never supplies
  // a path. Edits travel to the CLI over stdin and the response carries no secret value.

  handle(CHANNELS.credentialsLocalShow, async (_event, projectId: unknown): Promise<OperationResult<CredentialsLocalView>> => {
    if (typeof projectId !== 'string') return refusedBadArgument('cred local show');
    const resolved = await resolveProject(projectId);
    if (!('path' in resolved)) return resolved;
    const ctx = await context();
    if (ctx === null) return noCli();
    return credentialsLocalShow(ctx, resolved.path);
  });

  handle(CHANNELS.credentialsLocalInit, async (_event, projectId: unknown): Promise<OperationResult<CredentialsLocalView>> => {
    if (typeof projectId !== 'string') return refusedBadArgument('cred local init');
    const resolved = await resolveProject(projectId);
    if (!('path' in resolved)) return resolved;
    const gated = await gatedContext('cred local init');
    if (!gated.ready) return gated.problem;
    return credentialsLocalInit(gated.ctx, resolved.path);
  });

  handle(
    CHANNELS.credentialsLocalPatch,
    async (_event, projectId: unknown, expectHash: unknown, ops: unknown): Promise<OperationResult<CredentialsLocalView>> => {
      if (typeof projectId !== 'string') return refusedBadArgument('cred local patch');
      if (typeof expectHash !== 'string' || !CREDENTIALS_HASH.test(expectHash)) {
        return refusedRequest('cred local patch', tx('dialog.app.refusedWith', { command: 'devteam cred local patch', reason: tx('dialog.app.credHash') }));
      }
      if (!isCredentialsOps(ops)) {
        return refusedRequest('cred local patch', tx('dialog.app.refusedWith', { command: 'devteam cred local patch', reason: credentialsOpsProblem(ops) ?? tx('dialog.app.credInvalidEdits') }));
      }
      const resolved = await resolveProject(projectId);
      if (!('path' in resolved)) return resolved;
      const gated = await gatedContext('cred local patch');
      if (!gated.ready) return gated.problem;
      return credentialsLocalPatch(gated.ctx, resolved.path, expectHash, ops);
    },
  );

  // ADR-0053 § 5. Listing and applying are one CLI leaf, gated as a whole; neither answer
  // carries a value. Applying is only ever sent after the screen's confirmation.
  handle(CHANNELS.credentialsLocalSecureList, async (_event, projectId: unknown): Promise<OperationResult<CredentialsSecureReport>> => {
    if (typeof projectId !== 'string') return refusedBadArgument('cred local secure');
    const resolved = await resolveProject(projectId);
    if (!('path' in resolved)) return resolved;
    const gated = await gatedContext('cred local secure');
    if (!gated.ready) return gated.problem;
    return credentialsLocalSecureList(gated.ctx, resolved.path);
  });

  handle(
    CHANNELS.credentialsLocalSecureApply,
    async (_event, projectId: unknown, pointers: unknown): Promise<OperationResult<CredentialsSecureReport>> => {
      if (typeof projectId !== 'string') return refusedBadArgument('cred local secure');
      if (!Array.isArray(pointers) || pointers.length === 0 || pointers.length > CREDENTIALS_MAX_SECURE_POINTERS || pointers.some((pointer) => credentialsPointerProblem(pointer) !== null)) {
        return refusedRequest('cred local secure', tx('dialog.app.refusedWith', { command: 'devteam cred local secure', reason: tx('dialog.app.credPointers') }));
      }
      const resolved = await resolveProject(projectId);
      if (!('path' in resolved)) return resolved;
      const gated = await gatedContext('cred local secure');
      if (!gated.ready) return gated.problem;
      return credentialsLocalSecureApply(gated.ctx, resolved.path, pointers as string[]);
    },
  );

  // ADR-0046: the one handler that reads a secret. The value goes from the CLI to the
  // clipboard here and is dropped; the renderer gets only how long until it is cleared.
  handle(
    CHANNELS.credentialsLocalCopySecret,
    async (_event, projectId: unknown, expectHash: unknown, pointer: unknown): Promise<OperationResult<CredentialsSecretCopied>> => {
      if (typeof projectId !== 'string') return refusedBadArgument('cred local copy-value');
      if (typeof expectHash !== 'string' || !CREDENTIALS_HASH.test(expectHash) || typeof pointer !== 'string') {
        return refusedRequest('cred local copy-value', tx('dialog.app.refusedWith', { command: 'devteam cred local copy-value', reason: tx('dialog.app.credInvalidRequest') }));
      }
      const clipboard = deps.secretClipboard;
      if (clipboard === undefined) return refusedRequest('cred local copy-value', tx('dialog.app.noCopySecrets'));
      const resolved = await resolveProject(projectId);
      if (!('path' in resolved)) return resolved;
      const ctx = await context();
      if (ctx === null) return noCli();
      const result = await credentialsLocalCopyValue(ctx, resolved.path, pointer, expectHash);
      if (!result.ok) return result;
      try {
        await clipboard.copy(result.data.value);
      } catch {
        return refusedRequest('cred local copy-value', tx('dialog.app.clipboardRefused'));
      }
      // Built field by field: nothing else from the CLI's answer (its stderr `notice`) goes back.
      return {
        ok: true,
        outcome: result.outcome,
        data: { clearsInSeconds: CREDENTIALS_CLIPBOARD_CLEAR_SECONDS },
        command: result.command,
        durationMs: result.durationMs,
      };
    },
  );

  handle(CHANNELS.pickProjectPath, async (_event, projectId: unknown, picker: unknown): Promise<ProjectPathPick> => {
    if (typeof projectId !== 'string' || (picker !== 'directory' && picker !== 'file')) {
      return { picked: false, refused: tx('dialog.app.pickerRequest') };
    }
    const resolved = await resolveProject(projectId);
    if (!('path' in resolved)) {
      return { picked: false, refused: resolved.ok ? tx('dialog.app.projectUnresolved') : resolved.message };
    }
    const { value: root, denied } = await settle(realpath(resolved.path));
    if (root === null) return { picked: false, refused: tx(denied ? 'dialog.folderDenied' : 'dialog.folderNotOnDisk') };
    const dir = picker === 'directory';
    const chosen = await dialog.showOpenDialog({
      title: dir ? tx('dialog.app.chooseDirectory') : tx('dialog.app.chooseFile'),
      defaultPath: root,
      properties: dir ? ['openDirectory', 'dontAddToRecent'] : ['openFile', 'dontAddToRecent'],
    });
    const path = chosen.filePaths[0];
    if (chosen.canceled || path === undefined) return { picked: false };
    return projectRelativeChoice(root, path);
  });

  handle(
    CHANNELS.runPluginAction,
    async (_event, projectId: unknown, name: unknown, actionId: unknown): Promise<OperationResult<PluginRunResult>> => {
      if (typeof projectId !== 'string' || typeof name !== 'string' || typeof actionId !== 'string') {
        return refusedBadArgument('plugin run');
      }
      if (!PLUGIN_NAME.test(name) || !PLUGIN_ACTION_ID.test(actionId)) {
        return refusedPlugin('plugin run', 'a plugin name or action id has a shape no manifest can declare');
      }
      const resolved = await resolveProject(projectId);
      if (!('path' in resolved)) return resolved;
      const gated = await gatedContext('plugin run');
      if (!gated.ready) return gated.problem;
      const found = await findPlugin(gated.ctx, resolved.path, name, 'plugin run');
      if (!('plugin' in found)) return found;
      const action = found.plugin.actions.find((entry) => entry.id === actionId);
      if (action === undefined) return refusedPlugin('plugin run', tx('dialog.app.pluginNoAction', { name, action: actionId }));
      return pluginRun(gated.ctx, resolved.path, name, actionId, action.timeout_seconds);
    },
  );
  // Paths from `list`, kept for a minute: a burst of notifications must not start one
  // `devteam list` each just to name the project in a banner title.
  //
  // The **promise** is cached, set before the first await: caching the result after it
  // arrived let every call in a burst miss together and each start its own `list`. Only
  // a successful listing is kept — a failed one would have named every project "a bound
  // project" for the whole minute.
  let pathsCache: { at: number; paths: Promise<Map<string, string>> } | null = null;
  async function listPaths(): Promise<Map<string, string> | null> {
    try {
      const ctx = await context();
      const listed = ctx === null ? null : await listProjects(ctx);
      if (listed === null || !listed.ok) return null;
      return new Map(listed.data.projects.map((project) => [project.project_id, project.path] as const));
    } catch {
      return null; // Same as a failed listing: the caller falls back.
    }
  }
  function projectPaths(): Promise<Map<string, string>> {
    if (pathsCache !== null && Date.now() - pathsCache.at < 60_000) return pathsCache.paths;
    const entry: { at: number; paths: Promise<Map<string, string>> } = { at: Date.now(), paths: Promise.resolve(new Map<string, string>()) };
    entry.paths = listPaths().then((paths) => {
      if (paths !== null) return paths;
      if (pathsCache === entry) pathsCache = null;
      return new Map<string, string>();
    });
    pathsCache = entry;
    return entry.paths;
  }

  // ADR-0029: the account. Read-only `auth` commands, so `context()` and never `gatedContext`.
  registerAccountIpc({ handle, context });

  // ADR-0081: the per-project Docker tab. Folders come from `resolveProject`, confirmations are native dialogs.
  registerDockerIpc({ handle, context, resolveProject, dialogIcon: deps.dialogIcon });
  // The per-project Git tab: reads, plus the cleanup apply behind a native dialog. Folders come from `resolveProject`; every other argument is re-checked against the last bodies.
  registerGitIpc({ handle, context, resolveProject, dialogIcon: deps.dialogIcon });
  // Opens (or, for an application bundle, reveals) a bound project's own folder; main resolves it from the id.
  registerProjectFolderIpc({ handle, resolveProject });

  return {
    context,
    gatedContext: async (command) => {
      const gated = await gatedContext(command);
      return gated.ready ? gated.ctx : null;
    },
    projectName: async (projectId) => {
      const names = (await readSettings(deps.userDataDir)).projectNames;
      const named = names[projectId];
      if (named !== undefined) return named;
      const path = (await projectPaths()).get(projectId);
      return path !== undefined ? basename(path) : tx('dialog.app.boundProject');
    },
    refreshCli: async () => {
      generation += 1;
      resolution = null;
      resolving = null;
      handshake = null;
      return context();
    },
    applyCoreUpdate: async () => {
      const gated = await gatedContext('update', true);
      if (!gated.ready) return gated.problem;
      // This one update is the exclusive coordinator's own operation. Normal contexts
      // retain their execution guard, including contexts resolved before the lease.
      const { enterMutation, ...exclusiveContext } = gated.ctx;
      void enterMutation;
      return applyUpdate(exclusiveContext);
    },
    cliIdentity: async () => {
      const resolved = await ensureResolution();
      return resolved.found ? { cliVersion: resolved.cli.cliVersion, storeVersion: resolved.cli.storeVersion, source: resolved.cli.source } : null;
    },
  };
}


/**
 * The user's own yes, asked in a native dialog the renderer cannot draw or answer. Consent
 * keys default to off until someone opts in; without this, anything able to call the bridge
 * could opt in silently — `telemetry` decides whether usage events leave the machine.
 * `auto_update`, the CLI's other consent key, is never written from here at all: it does
 * nothing in a bound project (ADR-0071) and `PREFERENCE_RULES` marks it `readonly`.
 */
async function confirmConsent(keys: readonly string[], icon: NativeImage | null): Promise<boolean> {
  const labels = keys.map((key) => (key === 'telemetry' ? tx('dialog.app.consentTelemetry') : key));
  const names = labels.reduce((first, second) => tx('dialog.app.consentJoin', { first, second }));
  const { response } = await dialog.showMessageBox({
    ...(icon !== null ? { icon } : {}),
    type: 'question',
    buttons: [tx('dialog.app.consentTurnOn'), tx('dialog.cancel')],
    defaultId: 1,
    cancelId: 1,
    message: tx('dialog.app.consentMessage', { names }),
    detail: tx('dialog.app.consentDetail'),
  });
  return response === 0;
}

function refusedPreferences(message: string): OperationResult<never> {
  return { ok: false, kind: 'refused', message, exitCode: null, command: 'devteam prefs set', durationMs: 0 };
}

/** The renderer's batch, rebuilt from `unknown`. At most one change per key, 64 in total. */
export function parsePreferenceChanges(raw: unknown): PreferenceChange[] | string {
  if (!Array.isArray(raw)) return 'the changes are not a list';
  if (raw.length === 0) return 'there is nothing to change';
  if (raw.length > 64) return 'too many changes in one batch';
  const seen = new Set<string>();
  const changes: PreferenceChange[] = [];
  for (const entry of raw) {
    if (entry === null || typeof entry !== 'object') return 'a change is not an object';
    const { key, action, value } = entry as { key?: unknown; action?: unknown; value?: unknown };
    if (action !== 'set' && action !== 'unset') return 'a change has no `set` or `unset` action';
    const problem = preferenceArgumentProblem(key, action === 'set' ? value : null);
    if (problem !== null) return problem;
    const name = key as string;
    const rule = PREFERENCE_RULES[name];
    if (rule === undefined || rule.kind === 'readonly') return `\`${name}\` is not a preference this app edits`;
    if (action === 'set') {
      const invalid = valueProblem(name, value as PreferenceValue, tx);
      if (invalid !== null) return invalid;
    }
    if (seen.has(name)) return `\`${name}\` appears twice in one batch`;
    seen.add(name);
    changes.push(
      action === 'unset' ? { key: name, action } : { key: name, action, value: value as PreferenceValue },
    );
  }
  return changes;
}

function refusedPlugin(command: string, message: string): OperationResult<never> {
  return { ok: false, kind: 'refused', message, exitCode: null, command: `devteam ${command}`, durationMs: 0 };
}

/**
 * The renderer's batch of plugin config edits, rebuilt from `unknown`. At most one change
 * per key, 64 in total. The values are only shape-checked here — whether a value suits its
 * field is decided against the field, after the plugin's own list has been read.
 */
export function parsePluginConfigChanges(raw: unknown): PluginConfigChange[] | string {
  if (!Array.isArray(raw)) return 'the changes are not a list';
  if (raw.length === 0) return 'there is nothing to change';
  if (raw.length > 64) return 'too many changes in one batch';
  const seen = new Set<string>();
  const changes: PluginConfigChange[] = [];
  for (const entry of raw as unknown[]) {
    if (entry === null || typeof entry !== 'object') return 'a change is not an object';
    const { key, action, value } = entry as { key?: unknown; action?: unknown; value?: unknown };
    if (action !== 'set' && action !== 'unset') return 'a change has no `set` or `unset` action';
    if (typeof key !== 'string' || !PLUGIN_CONFIG_KEY.test(key)) return 'a config key is letters, digits and underscores';
    if (seen.has(key)) return `\`${key}\` appears twice in one batch`;
    seen.add(key);
    changes.push(action === 'unset' ? { key, action } : { key, action, value: value as PluginConfigValue });
  }
  return changes;
}
