/**
 * The app's own settings file: `cliPath`, and now `projectNames`.
 *
 * `cliPath` is the first step of the resolution order in `cli/resolve.ts` — the user's
 * explicit answer to "which `devteam`?". `projectNames` is a different kind of field
 * entirely: nobody hand-edits it, and it is this app's own write, not the user's. Both
 * still belong here rather than in a second file, because there is exactly one file this
 * app owns on this machine — see `BindRequest.name` in `shared/api.ts` for why the name
 * cannot live anywhere the CLI would touch. Preferences remain the CLI's business
 * (`devteam prefs`, resolved into `.dev-team-agents/resolved/preferences.json`); a second
 * store for them here would be the drift ADR-0011 forbids.
 *
 * `cliPath` stays read-only in this slice: a user sets it by hand, or uses
 * `DEVTEAM_CLI_PATH`. `writeProjectName` is the one write this file gets, and it always
 * reads the current file first and keeps `cliPath` exactly as found — naming a project
 * must never be the thing that silently drops a hand-edited CLI path.
 */

import { readFile } from 'node:fs/promises';
import { join } from 'node:path';

import { replaceFile } from '../cli/replaceFile.js';
import { BOARD_SETTING_BOUNDS, type BoardSettings } from '../shared/api.js';
import { APP_LANGUAGE_CHOICES, createTranslator, type AppLanguageChoice, type Translate } from '../shared/i18n/index.js';
import { DEFAULT_NAVIGATION_STATE, normalizeNavigationState, type NavigationState } from '../shared/navigationState.js';
import { isEmptyFolders, normalizeProjectFolders, NO_FOLDERS, type ProjectFolders } from '../shared/projectFolders.js';
import { derivedProjectIconColor, isProjectIconColor, type ProjectIconColor } from '../shared/projectIcons.js';

export const SETTINGS_FILE_NAME = 'settings.json';

const NO_NAMES: Readonly<Record<string, string>> = Object.freeze({});
const NO_COLORS: Readonly<Record<string, ProjectIconColor>> = Object.freeze({});

export interface AppSettings {
  readonly cliPath: string | undefined;
  /** Where the file was looked for, so the UI can tell the user what to edit. */
  readonly path: string;
  /** Set when a file exists but could not be used. Reported, never silently ignored. */
  readonly problem: string | undefined;
  /**
   * This app's own names for bound projects, keyed by `project_id`.
   *
   * Read independently of `cliPath` and `problem` below: a malformed `cliPath` value must
   * not blank out otherwise-valid names, and a malformed `projectNames` value must not
   * manufacture a `problem` the user would try to fix by hand. Nobody edits this key
   * directly, so a malformed entry is this app's own past bug, not something to surface —
   * it degrades to "no names" instead.
   */
  readonly projectNames: Readonly<Record<string, string>>;
  /**
   * The user's choice to start this app at login (phase 2). Only the choice: whether the
   * OS actually registered it is read live from `app.getLoginItemSettings()`, because on an
   * unsigned macOS build the two can differ and the UI must say so.
   */
  readonly openAtLogin: boolean;
  /** The task board's thresholds (ADR-0018). App-local: never a `preferences.json` key. */
  readonly board: BoardSettings;
  /**
   * The Projects screen's folders (ADR-0021). App-local, like `projectNames`, and read the
   * same forgiving way: `normalizeProjectFolders` salvages what it can and never turns a
   * malformed value into a `problem`.
   */
  readonly projectFolders: ProjectFolders;
  /**
   * Whether the first-run wizard has been finished (ADR-0030). App-local and never a framework
   * preference: it says what this app has shown this user, not how the framework behaves.
   */
  readonly onboardingCompleted: boolean;
  /** The interface language the user picked; anything unusable reads as auto and is never a problem. */
  readonly appLanguage: AppLanguageChoice;
  /** App-local update consent. A missing value from an existing install means no. */
  readonly automaticUpdates: boolean;
  /** Each project's icon color (ADR-0124), kept after an unbind. Unusable entries are dropped. */
  readonly projectIconColors: Readonly<Record<string, ProjectIconColor>>;
  /** The workspace tabs (ADR-0124), always normalized. */
  readonly navigation: NavigationState;
}

export const DEFAULT_BOARD_SETTINGS: BoardSettings = Object.freeze({
  staleAfterMinutes: BOARD_SETTING_BOUNDS.staleAfterMinutes.fallback,
  doneRetentionHours: BOARD_SETTING_BOUNDS.doneRetentionHours.fallback,
  directTodoTtlHours: BOARD_SETTING_BOUNDS.directTodoTtlHours.fallback,
});

function clampSetting(value: unknown, bounds: { readonly min: number; readonly max: number; readonly fallback: number }): number {
  if (typeof value !== 'number' || !Number.isFinite(value)) return bounds.fallback;
  return Math.min(bounds.max, Math.max(bounds.min, Math.round(value)));
}

/** Read-side normalisation: a missing, malformed or out-of-range value never blocks the app. */
export function readBoardSettings(record: Record<string, unknown>): BoardSettings {
  return {
    staleAfterMinutes: clampSetting(record['boardStaleAfterMinutes'], BOARD_SETTING_BOUNDS.staleAfterMinutes),
    doneRetentionHours: clampSetting(record['boardDoneRetentionHours'], BOARD_SETTING_BOUNDS.doneRetentionHours),
    directTodoTtlHours: clampSetting(record['boardDirectTodoTtlHours'], BOARD_SETTING_BOUNDS.directTodoTtlHours),
  };
}

/**
 * Write-side check: a value outside the bounds is refused with a sentence, not clamped —
 * the user typed it, and silently storing a different number would be a lie.
 */
export function boardSettingsProblem(value: unknown, t: Translate = createTranslator('en')): string | null {
  if (value === null || typeof value !== 'object' || Array.isArray(value)) return t('dialog.board.settings.notObject');
  const record = value as Record<string, unknown>;
  const checks = [
    ['staleAfterMinutes', 'dialog.board.settings.staleLabel', BOARD_SETTING_BOUNDS.staleAfterMinutes],
    ['doneRetentionHours', 'dialog.board.settings.doneLabel', BOARD_SETTING_BOUNDS.doneRetentionHours],
    ['directTodoTtlHours', 'dialog.board.settings.todoLabel', BOARD_SETTING_BOUNDS.directTodoTtlHours],
  ] as const;
  for (const [key, labelKey, bounds] of checks) {
    const n = record[key];
    const label = t(labelKey);
    if (typeof n !== 'number' || !Number.isInteger(n)) return t('dialog.board.settings.wholeNumber', { label });
    if (n < bounds.min || n > bounds.max) return t('dialog.board.settings.between', { label, min: bounds.min, max: bounds.max });
  }
  return null;
}

/** `NO_NAMES` when `value` is not a plain object; otherwise every string-valued,
 *  non-blank entry, trimmed. Anything else in the map is silently dropped. */
function readProjectNames(value: unknown): Readonly<Record<string, string>> {
  if (value === null || typeof value !== 'object' || Array.isArray(value)) return NO_NAMES;
  const out: Record<string, string> = {};
  for (const [projectId, name] of Object.entries(value as Record<string, unknown>)) {
    if (typeof name === 'string' && name.trim() !== '') out[projectId] = name.trim();
  }
  return out;
}

function readAppLanguage(value: unknown): AppLanguageChoice {
  return APP_LANGUAGE_CHOICES.find((choice) => choice === value) ?? 'auto';
}

/** What is read from a file that is absent or cannot be used. */
function withoutSettings(path: string, problem: string | undefined): AppSettings {
  return {
    cliPath: undefined,
    path,
    problem,
    projectNames: NO_NAMES,
    openAtLogin: false,
    board: DEFAULT_BOARD_SETTINGS,
    projectFolders: NO_FOLDERS,
    onboardingCompleted: false,
    appLanguage: 'auto',
    automaticUpdates: false,
    projectIconColors: NO_COLORS,
    navigation: DEFAULT_NAVIGATION_STATE,
  };
}

function readProjectIconColors(value: unknown): Readonly<Record<string, ProjectIconColor>> {
  if (value === null || typeof value !== 'object' || Array.isArray(value)) return NO_COLORS;
  return Object.fromEntries(
    Object.entries(value as Record<string, unknown>).filter((entry): entry is [string, ProjectIconColor] => isProjectIconColor(entry[1])),
  );
}

export async function readSettings(userDataDir: string): Promise<AppSettings> {
  const path = join(userDataDir, SETTINGS_FILE_NAME);
  let raw: string;
  try {
    raw = await readFile(path, 'utf8');
  } catch (error) {
    const code = (error as NodeJS.ErrnoException).code;
    return withoutSettings(path, code === 'ENOENT' ? undefined : `could not be read: ${String(error)}`);
  }
  let parsed: unknown;
  try {
    parsed = JSON.parse(raw);
  } catch (error) {
    return withoutSettings(path, `is not valid JSON: ${String(error)}`);
  }
  if (parsed === null || typeof parsed !== 'object' || Array.isArray(parsed)) {
    return withoutSettings(path, 'is not a JSON object');
  }
  const record = parsed as Record<string, unknown>;
  // Read independently of the `cliPath` checks below, so a bad `cliPath` never costs the
  // caller its (possibly perfectly valid) project names.
  const projectNames = readProjectNames(record['projectNames']);
  // Anything but a literal `true` is "not chosen": starting at login is opt-in.
  const openAtLogin = record['openAtLogin'] === true;
  const board = readBoardSettings(record);
  const projectFolders = normalizeProjectFolders(record['projectFolders']);
  // Same rule as `openAtLogin`: only a literal `true` is "done", so a damaged value runs the wizard again.
  const onboardingCompleted = record['onboardingCompleted'] === true;

  const appLanguage = readAppLanguage(record['appLanguage']);
  const automaticUpdates = record['automaticUpdates'] === true;

  const projectIconColors = readProjectIconColors(record['projectIcons']);
  const navigation = normalizeNavigationState(record['navigation']);
  const rest = { path, projectNames, openAtLogin, board, projectFolders, onboardingCompleted, appLanguage, automaticUpdates, projectIconColors, navigation };

  const value = record['cliPath'];
  if (value === undefined) return { ...rest, cliPath: undefined, problem: undefined };
  if (typeof value !== 'string' || value.trim() === '') {
    return { ...rest, cliPath: undefined, problem: '`cliPath` is not a non-empty string' };
  }
  return { ...rest, cliPath: value.trim(), problem: undefined };
}

/**
 * Store this app's own name for a bound project, keyed by `project_id`.
 *
 * Called only after `bindProject` in `main/ipc.ts` has already succeeded — a bind that
 * fails must not leave a name behind, and this function has no way to know whether the
 * bind it is being called for succeeded, so that ordering is entirely the caller's job.
 *
 * A blank name (after trimming) is treated as "nothing to store" and this is a no-op:
 * `projectNames()`'s own doc comment promises an absent entry falls back to the
 * directory's basename, and writing `""` would defeat that by giving every reader a name
 * to render instead of letting them fall back.
 *
 * Written through `cli/replaceFile.ts`, as `writeDeclarationFile` is: a temp file in the
 * same directory renamed into place, so a pre-planted symlink at `path` is replaced
 * rather than written through.
 */
export async function writeProjectName(userDataDir: string, projectId: string, name: string): Promise<void> {
  const trimmed = name.trim();
  if (trimmed === '') return;

  await writeSettings(userDataDir, (current) => ({ projectNames: { ...current.projectNames, [projectId]: trimmed } }));
}

/**
 * Forget this app's name for a project, so it falls back to the directory's basename.
 * A no-op write when there is no stored name.
 */
export async function clearProjectName(userDataDir: string, projectId: string): Promise<void> {
  await writeSettings(userDataDir, (current) => {
    if (!Object.hasOwn(current.projectNames, projectId)) return {};
    return { projectNames: Object.fromEntries(Object.entries(current.projectNames).filter(([id]) => id !== projectId)) };
  });
}

/** Record the user's start-at-login choice. The OS registration is `index.ts`'s job. */
export async function writeOpenAtLogin(userDataDir: string, enabled: boolean): Promise<void> {
  await writeSettings(userDataDir, () => ({ openAtLogin: enabled }));
}

/** Record the Projects screen's folders. The caller validates with `projectFoldersProblem` first. */
export async function writeProjectFolders(userDataDir: string, projectFolders: ProjectFolders): Promise<void> {
  await writeSettings(userDataDir, () => ({ projectFolders }));
}

/** Record that the first-run wizard was finished. */
export async function writeOnboardingCompleted(userDataDir: string): Promise<void> {
  await writeSettings(userDataDir, () => ({ onboardingCompleted: true }));
}

/** Record the interface language choice. The caller validates the value first. */
export async function writeAppLanguage(userDataDir: string, appLanguage: AppLanguageChoice): Promise<void> {
  await writeSettings(userDataDir, () => ({ appLanguage }));
}

/** Store explicit App-local consent without touching harness preferences. */
export async function writeAutomaticUpdates(userDataDir: string, automaticUpdates: boolean): Promise<void> {
  await writeSettings(userDataDir, () => ({ automaticUpdates }));
}

/** Record the board's thresholds. The caller validates with `boardSettingsProblem` first. */
export async function writeBoardSettings(userDataDir: string, board: BoardSettings): Promise<void> {
  await writeSettings(userDataDir, () => ({ board }));
}

/**
 * The icon color of every given project, drawing and keeping one for a project that has none.
 * The draw happens inside the write chain, so two concurrent reads cannot draw twice. When the
 * file cannot be written, a color that was not stored falls back to the one derived from the
 * id, which is the same on every read. Never rejects. The caller checks the ids first.
 */
export async function assignProjectIconColors(
  userDataDir: string,
  projectIds: readonly string[],
  draw: () => ProjectIconColor,
): Promise<Readonly<Record<string, ProjectIconColor>>> {
  const pick = (colors: Readonly<Record<string, ProjectIconColor>>): Record<string, ProjectIconColor> =>
    Object.fromEntries(
      projectIds.map((id) => [id, Object.hasOwn(colors, id) ? (colors[id] as ProjectIconColor) : derivedProjectIconColor(id)]),
    );
  const stored = (await readSettings(userDataDir)).projectIconColors;
  if (projectIds.every((id) => Object.hasOwn(stored, id))) return pick(stored);

  let next = stored;
  try {
    await writeSettings(userDataDir, (current) => {
      const drawn = projectIds.filter((id) => !Object.hasOwn(current.projectIconColors, id)).map((id) => [id, draw()] as const);
      next = { ...current.projectIconColors, ...Object.fromEntries(drawn) };
      return drawn.length === 0 ? {} : { projectIconColors: next };
    });
  } catch {
    // Not stored, so not shown: a random color nobody kept would change on the next read.
    return pick((await readSettings(userDataDir)).projectIconColors);
  }
  return pick(next);
}

/** Record the workspace tabs. The caller passes `normalizeNavigationState`'s result. */
export async function writeNavigationState(userDataDir: string, navigation: NavigationState): Promise<void> {
  await writeSettings(userDataDir, () => ({ navigation }));
}

/**
 * Every write, one after another. The read-modify-write below is not atomic on its own:
 * two concurrent callers (a bind naming a project while the user flips start-at-login)
 * would both read the same file and the second rename would erase the first's field.
 * A module-level chain rather than a lock file because this process is the file's only
 * writer; the single-instance lock in `index.ts` is what makes that true.
 */
let writeChain: Promise<unknown> = Promise.resolve();
let unfinishedWrites = 0;

/** Whether a settings write is still on its way to disk. */
export function hasPendingSettingsWrites(): boolean {
  return unfinishedWrites > 0;
}

/**
 * Resolves when the writes queued so far are done, or after `timeoutMs`. Quitting waits on it:
 * the workspace tabs flush as the window goes away, and the process would otherwise end first.
 */
export async function settleSettingsWrites(timeoutMs: number): Promise<void> {
  let timer: NodeJS.Timeout | undefined;
  await Promise.race([writeChain, new Promise<void>((resolve) => { timer = setTimeout(resolve, timeoutMs); })]);
  clearTimeout(timer);
}

/**
 * The one writer, carrying every field forward.
 *
 * It used to be inlined in `writeProjectName`, rebuilding the file from `cliPath` and
 * `projectNames` alone — so the first field added beside them would have been erased by
 * the next bind. Re-reads rather than trusting an in-memory copy, which is what keeps a
 * concurrently hand-edited `cliPath` from being clobbered.
 *
 * **Refuses to write over a file it could not read.** A `settings.json` that is unreadable,
 * not JSON, or not an object was read as "no settings", and rebuilding from that would
 * replace whatever the user had — a hand-edited `cliPath` among it — with a file holding
 * one project name. The caller gets the reason instead; both callers already treat a failed
 * write as non-fatal.
 */
type SettingsPatch = Partial<
  Pick<
    AppSettings,
    'projectNames' | 'openAtLogin' | 'board' | 'projectFolders' | 'onboardingCompleted' | 'appLanguage' | 'automaticUpdates' | 'projectIconColors' | 'navigation'
  >
>;

function writeSettings(userDataDir: string, patchFrom: (current: AppSettings) => SettingsPatch): Promise<void> {
  const run = writeChain.then(() => writeSettingsNow(userDataDir, patchFrom));
  unfinishedWrites += 1;
  // The chain continues past a failure; the failure itself still reaches this caller.
  writeChain = run.catch(() => undefined).finally(() => { unfinishedWrites -= 1; });
  return run;
}

async function writeSettingsNow(userDataDir: string, patchFrom: (current: AppSettings) => SettingsPatch): Promise<void> {
  const path = join(userDataDir, SETTINGS_FILE_NAME);
  const current = await readSettings(userDataDir);
  if (current.problem !== undefined) {
    throw new Error(`${path} ${current.problem}; not overwriting it`);
  }
  const patch = patchFrom(current);
  // Start from the file as found so keys this build does not know survive the write.
  const payload = await readRawRecord(path);
  const setOrDrop = (key: string, keep: boolean, value: unknown): void => {
    if (keep) payload[key] = value;
    else delete payload[key];
  };
  setOrDrop('projectNames', true, patch.projectNames ?? current.projectNames);
  setOrDrop('openAtLogin', patch.openAtLogin ?? current.openAtLogin, true);
  // Only a departure from the default is written, so a file that never customised the
  // board stays exactly as it was.
  const board = patch.board ?? current.board;
  setOrDrop('boardStaleAfterMinutes', board.staleAfterMinutes !== DEFAULT_BOARD_SETTINGS.staleAfterMinutes, board.staleAfterMinutes);
  setOrDrop('boardDoneRetentionHours', board.doneRetentionHours !== DEFAULT_BOARD_SETTINGS.doneRetentionHours, board.doneRetentionHours);
  setOrDrop('boardDirectTodoTtlHours', board.directTodoTtlHours !== DEFAULT_BOARD_SETTINGS.directTodoTtlHours, board.directTodoTtlHours);
  const projectFolders = patch.projectFolders ?? current.projectFolders;
  setOrDrop('projectFolders', !isEmptyFolders(projectFolders), projectFolders);
  setOrDrop('onboardingCompleted', patch.onboardingCompleted ?? current.onboardingCompleted, true);
  const appLanguage = patch.appLanguage ?? current.appLanguage;
  setOrDrop('appLanguage', appLanguage !== 'auto', appLanguage);
  // Keep an explicit opt-out: a missing key means "not opted in", never consent.
  if (patch.automaticUpdates !== undefined) setOrDrop('automaticUpdates', true, patch.automaticUpdates);
  // Left as found unless this write changes them.
  if (patch.projectIconColors !== undefined) setOrDrop('projectIcons', true, patch.projectIconColors);
  if (patch.navigation !== undefined) setOrDrop('navigation', true, patch.navigation);

  await replaceFile(path, `${JSON.stringify(payload, null, 2)}\n`);
}

/** The file's top-level object as found, or empty when there is none. Only called once readSettings found no problem. */
async function readRawRecord(path: string): Promise<Record<string, unknown>> {
  let raw: string;
  try {
    raw = await readFile(path, 'utf8');
  } catch (error) {
    // Only a missing file means "nothing to carry forward"; any other failure must stop the write.
    if ((error as NodeJS.ErrnoException).code === 'ENOENT') return {};
    throw error;
  }
  return { ...(JSON.parse(raw) as Record<string, unknown>) };
}
