/**
 * The contextBridge. Compiled to CommonJS, which is not optional: a sandboxed preload is
 * loaded as CommonJS, and `sandbox: true` is not negotiable. `tsconfig.node.json` emits
 * CommonJS for the whole node side for that reason.
 *
 * **Named operations only.** There is no `invoke(channel, ...args)` and no
 * `run(command)`. A generic bridge would hand the renderer the ability to ask the main
 * process for an arbitrary command, which is precisely the capability the rest of the
 * security posture exists to remove — `sandbox: true` would then be decoration. Each
 * function below maps to one channel with one shape, and adding a capability means
 * editing this file, which is the review point.
 *
 * Nothing else is exposed: no `require`, no `process`, no paths, no filesystem.
 */

import { contextBridge, ipcRenderer } from 'electron';

import {
  CHANNELS,
  asAppIntent,
  type AppIntent,
  type AppLanguageState,
  type AuthProvider,
  type BindRequest,
  type ProjectFolders,
  type NavigationState,
  type BoardFeed,
  type BoardSettings,
  type OpenTaskLinkRequest,
  type CatalogKind,
  type CredentialsPatchOp,
  type MigrateRequest,
  type DevteamBridge,
  type DockerMapRequest,
  type DockerOutputMessage,
  type GitCleanupSelection,
  type GitDiffTarget,
  type GitLogRequest,
  type GitPrState,
  type PluginConfigChange,
  type PluginFieldPicker,
  type NotificationFeed,
  type PreferenceChange,
  type ProjectId,
  type SkillInstallRequest,
  type SkillProviderFilter,
  type SkillRemoveRequest,
  type StartRequest,
  type TaskGraphResult,
  type TaskGraphUpdate,
  type ToolClarifyActivity,
  type ToolClarifyAnswers,
  type ToolClarifyRequest,
  type ToolPreflightRequest,
  type ToolRequest,
  type WorkflowEventMessage,
  type WorkflowHistoryQuery,
  type WorkflowPreflightRequest,
  type WorkflowQueueEntry,
  type WorkflowRequest,
  type WorkflowRunRef,
  type KeepAwakeAnswer,
} from '../shared/api.js';
import type { FileOpenMode } from '../shared/fileKinds.js';
import { ABOUT_CHANNELS } from '../shared/about.js';
import { UPDATE_CHANNELS, type IntegratedUpdateSnapshot, type UpdateBridge } from '../shared/update.js';

function updateBridge(): UpdateBridge {
  return { updateSnapshot: () => ipcRenderer.invoke(UPDATE_CHANNELS.snapshot), checkForIntegratedUpdate: () => ipcRenderer.invoke(UPDATE_CHANNELS.check), startIntegratedUpdate: () => ipcRenderer.invoke(UPDATE_CHANNELS.start), retryIntegratedUpdate: () => ipcRenderer.invoke(UPDATE_CHANNELS.retry), setAutomaticUpdates: (enabled) => ipcRenderer.invoke(UPDATE_CHANNELS.setAutomatic, enabled), onIntegratedUpdateChanged: (listener) => { const handler = (_event: Electron.IpcRendererEvent, snapshot: IntegratedUpdateSnapshot) => listener(snapshot); ipcRenderer.on(UPDATE_CHANNELS.changed, handler); return () => ipcRenderer.removeListener(UPDATE_CHANNELS.changed, handler); } };
}

function migrateRequest(request: MigrateRequest): Record<string, unknown> {
  return {
    path: String(request.path),
    ...(request.providers !== undefined ? { providers: [...request.providers] } : {}),
    ...(request.mode !== undefined ? { mode: request.mode } : {}),
    ...(request.name !== undefined ? { name: String(request.name) } : {}),
  };
}

/** A renderer value as a string, or null when it is not one; main refuses null where text is required. */
const text = (value: unknown): string | null => (typeof value === 'string' ? value : null);

/** A workflow request rebuilt into plain data; main refuses anything that is not the documented shape. */
function workflowRequest(request: WorkflowRequest | WorkflowPreflightRequest): Record<string, unknown> {
  const inputs: Record<string, string[]> = {};
  for (const [key, ids] of Object.entries(request.inputs)) inputs[String(key)] = [...ids].map(String);
  const options: Record<string, string> = {};
  for (const [key, value] of Object.entries(request.options ?? {})) options[String(key)] = String(value);
  return {
    workflow: String(request.workflow),
    path: String(request.path),
    // `null` on a preflight asked before a tool is chosen; main accepts it only there.
    provider: request.provider === null ? null : String(request.provider),
    repository: String(request.repository),
    visibility: String(request.visibility),
    mode: String(request.mode),
    inputs,
    options,
    ...(request.label !== undefined ? { label: String(request.label) } : {}),
  };
}

/** The pre-run answers copied field by field: a field the bridge does not name never reaches main. */
function clarifyAnswers(answers: ToolClarifyAnswers): Record<string, unknown> {
  return {
    round: Number(answers.round),
    items: answers.items.map((item) => ({
      id: String(item.id),
      step: String(item.step),
      question: String(item.question),
      recommended: item.recommended === null ? null : String(item.recommended),
      answer: item.answer === null ? null : String(item.answer),
    })),
  };
}

/** A tool request rebuilt into plain data; a repository, visibility or mode is never carried. */
function toolRequest(request: (ToolRequest | ToolPreflightRequest | ToolClarifyRequest) & Partial<Pick<ToolRequest, 'label' | 'queueIfBusy'>>): Record<string, unknown> {
  const inputs: Record<string, string[]> = {};
  for (const [key, ids] of Object.entries(request.inputs)) inputs[String(key)] = [...ids].map(String);
  const options: Record<string, string> = {};
  for (const [key, value] of Object.entries(request.options ?? {})) options[String(key)] = String(value);
  return {
    workflow: String(request.workflow),
    destination: String(request.destination),
    path: request.path === undefined ? null : String(request.path),
    provider: request.provider === null ? null : String(request.provider),
    inputs,
    options,
    ...(request.label !== undefined ? { label: String(request.label) } : {}),
    ...(request.queueIfBusy === true ? { queueIfBusy: true } : {}),
    ...('checkId' in request ? { checkId: String(request.checkId) } : {}),
    ...('answers' in request && request.answers !== undefined ? { answers: clarifyAnswers(request.answers) } : {}),
  };
}

/** A history query copied field by field: a field the bridge does not name never reaches main. */
function historyQuery(query: WorkflowHistoryQuery): Record<string, unknown> {
  return {
    ...(query.workflows !== undefined ? { workflows: [...query.workflows].map(String) } : {}),
    ...(query.kind !== undefined ? { kind: String(query.kind) } : {}),
    ...(query.projectIds !== undefined ? { projectIds: [...query.projectIds].map(String) } : {}),
    ...(query.noProject === true ? { noProject: true } : {}),
    ...(query.statuses !== undefined ? { statuses: [...query.statuses].map(String) } : {}),
    ...(query.since !== undefined ? { since: Number(query.since) } : {}),
    ...(query.until !== undefined ? { until: Number(query.until) } : {}),
    ...(query.query !== undefined ? { query: String(query.query) } : {}),
    ...(query.limit !== undefined ? { limit: Number(query.limit) } : {}),
    ...(query.cursor !== undefined ? { cursor: String(query.cursor) } : {}),
  };
}

/** A past run's reference copied field by field. */
function runRef(ref: WorkflowRunRef): Record<string, unknown> {
  return { path: String(ref.path), workflow: String(ref.workflow), runId: String(ref.runId) };
}

/** The optional trailing workflow name: a string passes, anything else is sent as null. */
const workflowName = (value: unknown): string | null => (typeof value === 'string' ? value : null);

const bridge: DevteamBridge = {
  integratedUpdate: updateBridge(),
  keepAwakeState: () => ipcRenderer.invoke(CHANNELS.keepAwakeState),
  setKeepAwake: (enabled: boolean): Promise<KeepAwakeAnswer> => ipcRenderer.invoke(CHANNELS.setKeepAwake, { enabled }),
  buildInfo: () => ipcRenderer.invoke(CHANNELS.buildInfo),
  environment: () => ipcRenderer.invoke(CHANNELS.environment),
  resolveCli: () => ipcRenderer.invoke(CHANNELS.resolveCli),
  installCli: () => ipcRenderer.invoke(CHANNELS.installCli),
  handshake: () => ipcRenderer.invoke(CHANNELS.handshake),
  listProjects: () => ipcRenderer.invoke(CHANNELS.listProjects),
  projectNames: () => ipcRenderer.invoke(CHANNELS.projectNames),
  renameProject: (projectId: string, name: string | null) => ipcRenderer.invoke(CHANNELS.renameProject, projectId, name),
  projectFolders: () => ipcRenderer.invoke(CHANNELS.projectFolders),
  // Rebuilt into plain JSON rather than passed through; the main process validates it again.
  saveProjectFolders: (folders: ProjectFolders) =>
    ipcRenderer.invoke(CHANNELS.saveProjectFolders, JSON.parse(JSON.stringify(folders)) as unknown),
  projectIcons: (projectIds: readonly ProjectId[]) => ipcRenderer.invoke(CHANNELS.projectIcons, projectIds.map(String)),
  chooseProjectIcon: (projectId: ProjectId) => ipcRenderer.invoke(CHANNELS.chooseProjectIcon, projectId),
  // The bytes go as they are: structured clone carries a `Uint8Array`, a JSON round trip would not.
  setProjectIcon: (projectId: ProjectId, bytes: Uint8Array) => ipcRenderer.invoke(CHANNELS.setProjectIcon, projectId, bytes),
  removeProjectIcon: (projectId: ProjectId) => ipcRenderer.invoke(CHANNELS.removeProjectIcon, projectId),
  navigationState: () => ipcRenderer.invoke(CHANNELS.navigationState),
  saveNavigationState: (state: NavigationState) =>
    ipcRenderer.invoke(CHANNELS.saveNavigationState, JSON.parse(JSON.stringify(state)) as unknown),
  catalogSummary: () => ipcRenderer.invoke(CHANNELS.catalogSummary),
  // The argument is coerced to a string here and validated again in the main process.
  // The renderer is not trusted to have sent a member of the union just because the type
  // says it did — a type is a compile-time claim and this is a process boundary.
  catalogListing: (kind: CatalogKind) => ipcRenderer.invoke(CHANNELS.catalogListing, String(kind)),
  catalogEntry: (name: string) => ipcRenderer.invoke(CHANNELS.catalogEntry, String(name)),

  // First run (ADR-0030). A fix is named by index and a launch by folder: the command each
  // runs is the one main kept from the CLI's own answer, so nothing a command is made of
  // crosses this bridge.
  doctorMachine: () => ipcRenderer.invoke(CHANNELS.doctorMachine),
  storeAccessRepair: () => ipcRenderer.invoke(CHANNELS.storeAccessRepair),
  runMachineFix: (index: number) => ipcRenderer.invoke(CHANNELS.runMachineFix, Number(index)),
  projectHealthCheck: (projectId: ProjectId) => ipcRenderer.invoke(CHANNELS.projectHealthCheck, String(projectId)),
  checkForUpdate: () => ipcRenderer.invoke(CHANNELS.checkForUpdate),
  applyUpdate: () => ipcRenderer.invoke(CHANNELS.applyUpdate),
  detectProject: (path: string) => ipcRenderer.invoke(CHANNELS.detectProject, String(path)),
  startProject: (request: StartRequest) =>
    ipcRenderer.invoke(CHANNELS.startProject, {
      path: String(request.path),
      ...(request.provider !== undefined ? { provider: String(request.provider) } : {}),
      ...(request.type !== undefined ? { type: String(request.type) } : {}),
    }),
  launchFirstTask: (path: string) => ipcRenderer.invoke(CHANNELS.launchFirstTask, String(path)),
  installTools: () => ipcRenderer.invoke(CHANNELS.installTools),
  appLanguage: () => ipcRenderer.invoke(CHANNELS.appLanguage),
  setAppLanguage: (choice) => ipcRenderer.invoke(CHANNELS.setAppLanguage, { choice }),
  onAppLanguageChanged: (listener) => {
    const handler = (_event: unknown, state: AppLanguageState): void => listener(state);
    ipcRenderer.on(CHANNELS.appLanguageChanged, handler);
    return () => {
      ipcRenderer.removeListener(CHANNELS.appLanguageChanged, handler);
    };
  },
  onboardingState: () => ipcRenderer.invoke(CHANNELS.onboardingState),
  completeOnboarding: () => ipcRenderer.invoke(CHANNELS.completeOnboarding),

  // Write actions. Every argument is rebuilt into a plain, minimal object here rather
  // than passed through — the main process validates it again regardless (see
  // `main/ipc.ts` -> `validateBindRequest`), but this is the same boundary discipline as
  // `catalogListing` above: nothing the renderer handed this function crosses the bridge
  // unexamined, including a `BindRequest` it built itself.
  chooseProjectDirectory: () => ipcRenderer.invoke(CHANNELS.chooseProjectDirectory),
  bindProject: (request: BindRequest) =>
    ipcRenderer.invoke(CHANNELS.bindProject, {
      path: String(request.path),
      ...(request.providers !== undefined ? { providers: [...request.providers] } : {}),
      ...(request.mode !== undefined ? { mode: request.mode } : {}),
      ...(request.pin !== undefined ? { pin: request.pin } : {}),
      ...(request.name !== undefined ? { name: String(request.name) } : {}),
    }),
  unbindProject: (projectId: ProjectId) => ipcRenderer.invoke(CHANNELS.unbindProject, String(projectId)),
  syncProject: (projectId: ProjectId) => ipcRenderer.invoke(CHANNELS.syncProject, String(projectId)),
  syncAllProjects: () => ipcRenderer.invoke(CHANNELS.syncAllProjects),
  // `version: null` is a release, and must reach the main process as `null` — never
  // coerced to the string `"null"` or to `""`, either of which `setPin` in
  // `cli/operations.ts` would build into an argv `pin --release` does not mean.
  setPin: (projectId: ProjectId, version: string | null) =>
    ipcRenderer.invoke(CHANNELS.setPin, String(projectId), version === null ? null : String(version)),
  planUpgrade: (projectId: ProjectId) => ipcRenderer.invoke(CHANNELS.planUpgrade, String(projectId)),
  applyUpgrade: (projectId: ProjectId) => ipcRenderer.invoke(CHANNELS.applyUpgrade, String(projectId)),
  // Rebuilt like `bindProject`'s request, and validated by the same `validateBindRequest`.
  planMigration: (request: MigrateRequest) => ipcRenderer.invoke(CHANNELS.planMigration, migrateRequest(request)),
  applyMigration: (request: MigrateRequest) => ipcRenderer.invoke(CHANNELS.applyMigration, migrateRequest(request)),
  projectPreferences: (projectId: ProjectId) => ipcRenderer.invoke(CHANNELS.projectPreferences, String(projectId)),
  // Rebuilt into plain objects, like `bindProject`'s request; `main/ipc.ts` validates each
  // change again against the project's own `prefs list` answer.
  updateProjectPreferences: (projectId: ProjectId, changes: readonly PreferenceChange[]) =>
    ipcRenderer.invoke(
      CHANNELS.updateProjectPreferences,
      String(projectId),
      changes.map((change) =>
        change.action === 'unset'
          ? { key: String(change.key), action: 'unset' }
          : { key: String(change.key), action: 'set', value: change.value },
      ),
    ),

  // Plugins (ADR-0019). Names and ids are coerced to strings and the change list is rebuilt
  // into plain objects, as above; `main/ipc.ts` validates each against the project's own
  // `plugin list` answer regardless.
  globalPlugins: () => ipcRenderer.invoke(CHANNELS.globalPlugins),
  openGlobalPluginLink: (name: string, url: string) => ipcRenderer.invoke(CHANNELS.openGlobalPluginLink, name, url),
  installGlobalPlugin: (name: string) => ipcRenderer.invoke(CHANNELS.installGlobalPlugin, name),
  setGlobalPluginEnabled: (name: string, enabled: boolean) => ipcRenderer.invoke(CHANNELS.setGlobalPluginEnabled, name, enabled),
  updateGlobalPluginConfig: (name: string, changes: readonly PluginConfigChange[]) => ipcRenderer.invoke(CHANNELS.updateGlobalPluginConfig, name, changes),
  projectPlugins: (projectId: ProjectId) => ipcRenderer.invoke(CHANNELS.projectPlugins, String(projectId)),
  openPluginLink: (projectId: ProjectId, name: string, url: string) =>
    ipcRenderer.invoke(CHANNELS.openPluginLink, String(projectId), String(name), String(url)),
  installPlugin: (projectId: ProjectId, name: string, requirement?: string) => ipcRenderer.invoke(CHANNELS.installPlugin, String(projectId), String(name), requirement === undefined ? undefined : String(requirement)),
  setPluginEnabled: (projectId: ProjectId, name: string, enabled: boolean) =>
    ipcRenderer.invoke(CHANNELS.setPluginEnabled, String(projectId), String(name), enabled === true),
  updatePluginConfig: (projectId: ProjectId, name: string, changes: readonly PluginConfigChange[]) =>
    ipcRenderer.invoke(
      CHANNELS.updatePluginConfig,
      String(projectId),
      String(name),
      changes.map((change) =>
        change.action === 'unset'
          ? { key: String(change.key), action: 'unset' }
          : {
              key: String(change.key),
              action: 'set',
              value: Array.isArray(change.value) ? [...(change.value as readonly string[])] : change.value,
            },
      ),
    ),
  runPluginAction: (projectId: ProjectId, name: string, actionId: string) =>
    ipcRenderer.invoke(CHANNELS.runPluginAction, String(projectId), String(name), String(actionId)),
  // Integrations (ADR-0023). Everything is coerced to a string (or boolean / null) here; the token
  // is passed straight through to main, which forwards it over stdin and validates every value.
  integrationList: (projectId: ProjectId | null) =>
    ipcRenderer.invoke(CHANNELS.integrationList, projectId === null ? null : String(projectId)),
  integrationConnect: (
    name: string,
    fields: Readonly<Record<string, string>>,
    token: string | null,
    projectId: ProjectId | null,
  ) =>
    ipcRenderer.invoke(
      CHANNELS.integrationConnect,
      String(name),
      Object.fromEntries(Object.entries(fields).map(([key, value]) => [String(key), String(value)])),
      token === null ? null : String(token),
      projectId === null ? null : String(projectId),
    ),
  integrationTest: (name: string, projectId: ProjectId | null) =>
    ipcRenderer.invoke(CHANNELS.integrationTest, String(name), projectId === null ? null : String(projectId)),
  integrationDisconnect: (name: string, keepToken: boolean) =>
    ipcRenderer.invoke(CHANNELS.integrationDisconnect, String(name), keepToken === true),
  integrationConfigSet: (name: string, key: string, value: string, projectId: ProjectId | null) =>
    ipcRenderer.invoke(
      CHANNELS.integrationConfigSet,
      String(name),
      String(key),
      String(value),
      projectId === null ? null : String(projectId),
    ),
  integrationConfigUnset: (name: string, key: string, projectId: ProjectId | null) =>
    ipcRenderer.invoke(CHANNELS.integrationConfigUnset, String(name), String(key), projectId === null ? null : String(projectId)),
  integrationPrepare: (name: string, key: string, value: string, projectId: ProjectId | null) =>
    ipcRenderer.invoke(CHANNELS.integrationPrepare, String(name), String(key), String(value), projectId === null ? null : String(projectId)),
  integrationResources: (name: string, kind: string, projectId: ProjectId | null) =>
    ipcRenderer.invoke(
      CHANNELS.integrationResources,
      String(name),
      String(kind),
      projectId === null ? null : String(projectId),
    ),
  // Local credentials file (ADR-0024). Ops are copied to plain data here; main validates and
  // forwards them over stdin.
  credentialsLocalShow: (projectId: ProjectId) => ipcRenderer.invoke(CHANNELS.credentialsLocalShow, String(projectId)),
  credentialsLocalInit: (projectId: ProjectId) => ipcRenderer.invoke(CHANNELS.credentialsLocalInit, String(projectId)),
  credentialsLocalSecureList: (projectId: ProjectId) => ipcRenderer.invoke(CHANNELS.credentialsLocalSecureList, String(projectId)),
  credentialsLocalSecureApply: (projectId: ProjectId, pointers: readonly string[]) =>
    ipcRenderer.invoke(CHANNELS.credentialsLocalSecureApply, String(projectId), pointers.map(String)),
  credentialsLocalCopySecret: (projectId: ProjectId, expectHash: string, pointer: string) =>
    ipcRenderer.invoke(CHANNELS.credentialsLocalCopySecret, String(projectId), String(expectHash), String(pointer)),
  credentialsLocalPatch: (projectId: ProjectId, expectHash: string, ops: readonly CredentialsPatchOp[]) =>
    ipcRenderer.invoke(
      CHANNELS.credentialsLocalPatch,
      String(projectId),
      String(expectHash),
      ops.map((entry) => ({
        op: entry.op,
        pointer: String(entry.pointer),
        ...(entry.op === 'move' || entry.op === 'copy' ? { from: String(entry.from) } : {}),
        ...(entry.op === 'reorder' ? { before: entry.before === null ? null : String(entry.before) } : {}),
        ...('value' in entry ? { value: entry.value } : {}),
      })),
    ),
  // The account (ADR-0029). A value that is not a string becomes null here (never the text
  // "undefined", which would pass as a display name) and main refuses it. A code or password
  // is passed straight through to a single call, which forwards it to the CLI's stdin; this
  // bridge keeps none of it.
  authStatus: () => ipcRenderer.invoke(CHANNELS.authStatus),
  authCheck: () => ipcRenderer.invoke(CHANNELS.authCheck),
  authLoginOAuth: (provider: AuthProvider) => ipcRenderer.invoke(CHANNELS.authLoginOAuth, text(provider)),
  authOtpStart: (email: string, name: string | null) =>
    ipcRenderer.invoke(CHANNELS.authOtpStart, text(email), text(name)),
  authOtpVerify: (email: string, code: string) => ipcRenderer.invoke(CHANNELS.authOtpVerify, text(email), text(code)),
  authPasswordSignIn: (email: string, password: string) =>
    ipcRenderer.invoke(CHANNELS.authPasswordSignIn, text(email), text(password)),
  authPasswordSignUpStart: (email: string, password: string, name: string | null) =>
    ipcRenderer.invoke(CHANNELS.authPasswordSignUpStart, text(email), text(password), text(name)),
  authPasswordSignUpFinish: (code: string) => ipcRenderer.invoke(CHANNELS.authPasswordSignUpFinish, text(code)),
  authPasswordSignUpCancel: () => ipcRenderer.invoke(CHANNELS.authPasswordSignUpCancel),
  authPasswordResetStart: (email: string) => ipcRenderer.invoke(CHANNELS.authPasswordResetStart, text(email)),
  authPasswordResetFinish: (email: string, code: string, newPassword: string) =>
    ipcRenderer.invoke(CHANNELS.authPasswordResetFinish, text(email), text(code), text(newPassword)),
  authPasswordChange: (current: string, next: string) =>
    ipcRenderer.invoke(CHANNELS.authPasswordChange, text(current), text(next)),
  authProfileGet: () => ipcRenderer.invoke(CHANNELS.authProfileGet),
  authAvatar: () => ipcRenderer.invoke(CHANNELS.authAvatar),
  authProfileUpdate: (name: string) => ipcRenderer.invoke(CHANNELS.authProfileUpdate, text(name)),
  authEmailChangeStart: (newEmail: string) => ipcRenderer.invoke(CHANNELS.authEmailChangeStart, text(newEmail)),
  authEmailChangeConfirm: (newEmail: string, codeNew: string, codeCurrent: string | null) =>
    ipcRenderer.invoke(
      CHANNELS.authEmailChangeConfirm,
      text(newEmail),
      text(codeNew),
      text(codeCurrent),
    ),
  authIdentityLink: (provider: AuthProvider) => ipcRenderer.invoke(CHANNELS.authIdentityLink, text(provider)),
  authIdentityUnlink: (provider: AuthProvider) => ipcRenderer.invoke(CHANNELS.authIdentityUnlink, text(provider)),
  authDeleteStart: () => ipcRenderer.invoke(CHANNELS.authDeleteStart),
  authDeleteConfirm: (code: string) => ipcRenderer.invoke(CHANNELS.authDeleteConfirm, text(code)),
  authLogout: () => ipcRenderer.invoke(CHANNELS.authLogout),
  authCancelOAuth: () => ipcRenderer.invoke(CHANNELS.authCancelOAuth),
  pickProjectPath: (projectId: ProjectId, picker: PluginFieldPicker) =>
    ipcRenderer.invoke(CHANNELS.pickProjectPath, String(projectId), String(picker)),
  notificationFeed: () => ipcRenderer.invoke(CHANNELS.notificationFeed),
  markNotificationsRead: () => ipcRenderer.invoke(CHANNELS.markNotificationsRead),
  setNotificationsPaused: (paused: boolean) => ipcRenderer.invoke(CHANNELS.setNotificationsPaused, paused === true),
  // Subscriptions hand the listener the payload only — never Electron's `event`, whose
  // `sender` is a handle into the main process the renderer has no business holding.
  onNotificationFeed: (listener: (feed: NotificationFeed) => void) => {
    const handler = (_event: unknown, feed: NotificationFeed): void => listener(feed);
    ipcRenderer.on(CHANNELS.notificationFeedChanged, handler);
    return () => {
      ipcRenderer.removeListener(CHANNELS.notificationFeedChanged, handler);
    };
  },
  onOpenProject: (listener: (projectId: ProjectId) => void) => {
    const handler = (_event: unknown, projectId: unknown): void => {
      if (typeof projectId === 'string') listener(projectId);
    };
    ipcRenderer.on(CHANNELS.openProject, handler);
    return () => {
      ipcRenderer.removeListener(CHANNELS.openProject, handler);
    };
  },
  takePendingProject: () => ipcRenderer.invoke(CHANNELS.takePendingProject),
  onAppIntent: (listener: (intent: AppIntent) => void) => {
    const handler = (_event: unknown, intent: unknown): void => {
      const parsed = asAppIntent(intent);
      if (parsed !== null) listener(parsed);
    };
    ipcRenderer.on(CHANNELS.appIntent, handler);
    return () => {
      ipcRenderer.removeListener(CHANNELS.appIntent, handler);
    };
  },
  takePendingIntent: async () => asAppIntent(await ipcRenderer.invoke(CHANNELS.takePendingIntent)),
  backgroundSettings: () => ipcRenderer.invoke(CHANNELS.backgroundSettings),
  setOpenAtLogin: (enabled: boolean) => ipcRenderer.invoke(CHANNELS.setOpenAtLogin, enabled === true),
  // Global skills. Requests are rebuilt into plain objects; the install request names a
  // *kind* of source, and the picker that yields the path opens in the main process.
  listSkills: (provider: SkillProviderFilter) => ipcRenderer.invoke(CHANNELS.listSkills, String(provider)),
  showSkill: (name: string, root: string) => ipcRenderer.invoke(CHANNELS.showSkill, String(name), String(root)),
  installSkill: (request: SkillInstallRequest) =>
    ipcRenderer.invoke(CHANNELS.installSkill, {
      source: String(request.source),
      providers: [...request.providers].map(String),
      replace: request.replace === true,
      link: request.link === true,
    }),
  removeSkill: (request: SkillRemoveRequest) =>
    ipcRenderer.invoke(CHANNELS.removeSkill, { name: String(request.name), root: String(request.root) }),

  // The task board. Requests are rebuilt into plain objects; the main process validates
  // them again, and copies only text the CLI itself sent.
  taskBoard: () => ipcRenderer.invoke(CHANNELS.taskBoard),
  refreshTaskBoard: () => ipcRenderer.invoke(CHANNELS.refreshTaskBoard),
  onTaskBoard: (listener: (feed: BoardFeed) => void) => {
    const handler = (_event: unknown, feed: BoardFeed): void => listener(feed);
    ipcRenderer.on(CHANNELS.taskBoardChanged, handler);
    return () => {
      ipcRenderer.removeListener(CHANNELS.taskBoardChanged, handler);
    };
  },
  boardSettings: () => ipcRenderer.invoke(CHANNELS.boardSettings),
  setBoardSettings: (settings: BoardSettings) =>
    ipcRenderer.invoke(CHANNELS.setBoardSettings, {
      staleAfterMinutes: Number(settings.staleAfterMinutes),
      doneRetentionHours: Number(settings.doneRetentionHours),
      directTodoTtlHours: Number(settings.directTodoTtlHours),
    }),
  openProjectFolder: (projectId: string) => ipcRenderer.invoke(CHANNELS.openProjectFolder, text(projectId)),
  openReleasesPage: () => ipcRenderer.invoke(ABOUT_CHANNELS.openLink, 'release'),
  openTaskLink: (request: OpenTaskLinkRequest) =>
    ipcRenderer.invoke(CHANNELS.openTaskLink, {
      project_id: String(request.project_id),
      session_id: String(request.session_id),
      task_key: request.task_key === null ? null : String(request.task_key),
      link: { type: request.link.type, index: Number(request.link.index), expect: String(request.link.expect) },
    }),

  // The canvas. A subscription tells the main process to keep this project's graph fresh;
  // every push names its project, and only that project's listener hears it.
  taskGraph: (projectId: ProjectId) => ipcRenderer.invoke(CHANNELS.taskGraph, String(projectId)),
  projectMetrics: (projectId: ProjectId, range?: { readonly from: string; readonly to: string }) => ipcRenderer.invoke(CHANNELS.projectMetrics, { projectId: String(projectId), range }),
  onTaskGraph: (projectId: ProjectId, listener: (result: TaskGraphResult) => void) => {
    const id = String(projectId);
    const handler = (_event: unknown, update: TaskGraphUpdate): void => {
      if (update.projectId === id) listener(update.result);
    };
    ipcRenderer.on(CHANNELS.taskGraphChanged, handler);
    ipcRenderer.invoke(CHANNELS.taskGraphSubscribe, id).then(
      (accepted: unknown) => {
        if (accepted !== true) console.warn(`devteam: the canvas subscription for ${id} was refused; the graph will not refresh on its own`);
      },
      (error: unknown) => console.warn(`devteam: the canvas subscription for ${id} failed: ${String(error)}`),
    );
    let active = true;
    return () => {
      if (!active) return;
      active = false;
      ipcRenderer.removeListener(CHANNELS.taskGraphChanged, handler);
      ipcRenderer.invoke(CHANNELS.taskGraphUnsubscribe, id).catch((error: unknown) => {
        console.warn(`devteam: the canvas unsubscribe for ${id} failed: ${String(error)}`);
      });
    };
  },

  // Project workflows (ADR-0073). A folder and a client file are chosen in a main-process dialog
  // and named afterwards by what main handed back; a request is rebuilt into plain data here and
  // validated again in the main process.
  workflowList: (kind?: 'project' | 'tool') => ipcRenderer.invoke(CHANNELS.workflowList, kind === 'tool' ? 'tool' : null),
  chooseWorkflowFolder: () => ipcRenderer.invoke(CHANNELS.chooseWorkflowFolder),
  offerWorkflowProject: (projectId: string) => ipcRenderer.invoke(CHANNELS.offerWorkflowProject, text(projectId)),
  chooseWorkflowInputs: (workflow: string, key: string) => ipcRenderer.invoke(CHANNELS.chooseWorkflowInputs, text(workflow), text(key)),
  workflowInputPreview: (id: string) => ipcRenderer.invoke(CHANNELS.workflowInputPreview, text(id)),
  openWorkflowInput: (id: string, mode: FileOpenMode) => ipcRenderer.invoke(CHANNELS.openWorkflowInput, text(id), text(mode)),
  workflowDetect: (projectPath: string | null) => ipcRenderer.invoke(CHANNELS.workflowDetect, text(projectPath)),
  workflowPreflight: (request: WorkflowPreflightRequest) => ipcRenderer.invoke(CHANNELS.workflowPreflight, workflowRequest(request)),
  workflowStart: (request: WorkflowRequest) => ipcRenderer.invoke(CHANNELS.workflowStart, workflowRequest(request)),
  toolPreflight: (request: ToolPreflightRequest) => ipcRenderer.invoke(CHANNELS.toolPreflight, toolRequest(request)),
  toolStart: (request: ToolRequest) => ipcRenderer.invoke(CHANNELS.toolStart, toolRequest(request)),
  toolClarify: (request: ToolClarifyRequest) => ipcRenderer.invoke(CHANNELS.toolClarify, toolRequest(request)),
  toolClarifyCancel: (checkId: string) => ipcRenderer.invoke(CHANNELS.toolClarifyCancel, String(checkId)),
  onToolClarifyActivity: (listener: (activity: ToolClarifyActivity) => void) => {
    const handler = (_event: unknown, activity: ToolClarifyActivity): void => listener(activity);
    ipcRenderer.on(CHANNELS.toolClarifyActivity, handler);
    return () => {
      ipcRenderer.removeListener(CHANNELS.toolClarifyActivity, handler);
    };
  },
  saveToolResults: (projectPath: string, workflow: string) =>
    ipcRenderer.invoke(CHANNELS.saveToolResults, text(projectPath), text(workflow)),
  saveRunLog: (projectPath: string, workflow?: string, runId?: string) =>
    ipcRenderer.invoke(CHANNELS.saveRunLog, text(projectPath), workflowName(workflow), workflowName(runId)),
  saveCheckLog: (checkId: string) => ipcRenderer.invoke(CHANNELS.saveCheckLog, text(checkId)),
  revealToolFolder: (projectPath: string) => ipcRenderer.invoke(CHANNELS.revealToolFolder, text(projectPath)),
  // A run id that is not text is sent as an empty one, which main refuses: dropping it would resume whatever run is current.
  workflowResume: (projectPath: string, workflow?: string, runId?: string) =>
    ipcRenderer.invoke(CHANNELS.workflowResume, text(projectPath), workflowName(workflow), runId === undefined ? null : (text(runId) ?? '')),
  workflowStop: (projectPath: string) => ipcRenderer.invoke(CHANNELS.workflowStop, text(projectPath)),
  workflowAnswer: (projectPath: string, step: string, choice: string, notes: string) =>
    ipcRenderer.invoke(CHANNELS.workflowAnswer, text(projectPath), text(step), text(choice), text(notes)),
  workflowSnapshot: (projectPath: string) => ipcRenderer.invoke(CHANNELS.workflowSnapshot, text(projectPath)),
  workflowStatus: (projectPath: string, workflow?: string, runId?: string) =>
    ipcRenderer.invoke(CHANNELS.workflowStatus, text(projectPath), workflowName(workflow), workflowName(runId)),
  workflowRuns: () => ipcRenderer.invoke(CHANNELS.workflowRuns),
  workflowHistory: (query: WorkflowHistoryQuery) => ipcRenderer.invoke(CHANNELS.workflowHistory, historyQuery(query)),
  workflowOutputs: (projectPath: string) => ipcRenderer.invoke(CHANNELS.workflowOutputs, text(projectPath)),
  workflowBusy: (projectPath: string) => ipcRenderer.invoke(CHANNELS.workflowBusy, text(projectPath)),
  workflowOutputFile: (projectPath: string, path: string) => ipcRenderer.invoke(CHANNELS.workflowOutputFile, text(projectPath), text(path)),
  openWorkflowOutput: (id: string, mode: FileOpenMode) => ipcRenderer.invoke(CHANNELS.openWorkflowOutput, text(id), text(mode)),
  workflowOutputPreview: (projectPath: string, path: string) => ipcRenderer.invoke(CHANNELS.workflowOutputPreview, text(projectPath), text(path)),
  revealWorkflowOutput: (projectPath: string, path: string) => ipcRenderer.invoke(CHANNELS.revealWorkflowOutput, text(projectPath), text(path)),
  workflowRunAgainInputs: (ref: WorkflowRunRef) => ipcRenderer.invoke(CHANNELS.workflowRunAgainInputs, runRef(ref)),
  workflowQueueList: () => ipcRenderer.invoke(CHANNELS.workflowQueueList),
  workflowQueueRemove: (id: string) => ipcRenderer.invoke(CHANNELS.workflowQueueRemove, text(id)),
  workflowQueueRetry: (id: string) => ipcRenderer.invoke(CHANNELS.workflowQueueRetry, text(id)),
  workflowArtifact: (projectPath: string, step: string, workflow?: string, runId?: string) =>
    ipcRenderer.invoke(CHANNELS.workflowArtifact, text(projectPath), text(step), workflowName(workflow), workflowName(runId)),
  revealWorkflowArtifact: (projectPath: string, step: string, key: string, workflow?: string, runId?: string) =>
    ipcRenderer.invoke(CHANNELS.revealWorkflowArtifact, text(projectPath), text(step), text(key), workflowName(workflow), workflowName(runId)),
  openWorkflowArtifact: (projectPath: string, step: string, key: string, workflow?: string, runId?: string) =>
    ipcRenderer.invoke(CHANNELS.openWorkflowArtifact, text(projectPath), text(step), text(key), workflowName(workflow), workflowName(runId)),
  copyWorkflowArtifact: (projectPath: string, step: string, key: string, workflow?: string) =>
    ipcRenderer.invoke(CHANNELS.copyWorkflowArtifact, text(projectPath), text(step), text(key), workflowName(workflow)),
  workflowArtifactPreview: (projectPath: string, step: string, key: string, file: string, workflow?: string, runId?: string) =>
    ipcRenderer.invoke(CHANNELS.workflowArtifactPreview, text(projectPath), text(step), text(key), text(file), workflowName(workflow), workflowName(runId)),
  saveWorkflowArtifactFile: (projectPath: string, step: string, key: string, file: string, workflow?: string) =>
    ipcRenderer.invoke(CHANNELS.saveWorkflowArtifactFile, text(projectPath), text(step), text(key), text(file), workflowName(workflow)),
  saveWorkflowArtifactZip: (projectPath: string, step: string, key: string, workflow?: string) =>
    ipcRenderer.invoke(CHANNELS.saveWorkflowArtifactZip, text(projectPath), text(step), text(key), workflowName(workflow)),
  // Local Docker (ADR-0081). Ids and names are coerced here; `main/dockerIpc.ts` re-checks all of them.
  dockerStatus: (projectId: ProjectId, refreshProject?: boolean) =>
    ipcRenderer.invoke(CHANNELS.dockerStatus, String(projectId), refreshProject === true),
  dockerUsage: (projectId: ProjectId) => ipcRenderer.invoke(CHANNELS.dockerUsage, String(projectId)),
  dockerLogs: (projectId: ProjectId, service: string, tail: number, errorsOnly: boolean) =>
    ipcRenderer.invoke(CHANNELS.dockerLogs, String(projectId), String(service), Number(tail), errorsOnly === true),
  dockerStop: (projectId: ProjectId) => ipcRenderer.invoke(CHANNELS.dockerStop, String(projectId)),
  dockerCleanOrphans: (projectId: ProjectId, wantVolumes: boolean) =>
    ipcRenderer.invoke(CHANNELS.dockerCleanOrphans, String(projectId), wantVolumes === true),
  dockerUp: (projectId: ProjectId, stackProject: string | null, operationId: string) =>
    ipcRenderer.invoke(CHANNELS.dockerUp, String(projectId), stackProject === null ? null : String(stackProject), String(operationId)),
  dockerDown: (projectId: ProjectId, stackProject: string, operationId: string) =>
    ipcRenderer.invoke(CHANNELS.dockerDown, String(projectId), String(stackProject), String(operationId)),
  onDockerOutput: (listener: (message: DockerOutputMessage) => void) => {
    const handler = (_event: unknown, message: DockerOutputMessage): void => listener(message);
    ipcRenderer.on(CHANNELS.dockerOutput, handler);
    return () => {
      ipcRenderer.removeListener(CHANNELS.dockerOutput, handler);
    };
  },
  dockerOpenPort: (projectId: ProjectId, service: string, hostPort: number) =>
    ipcRenderer.invoke(CHANNELS.dockerOpenPort, String(projectId), String(service), Number(hostPort)),
  dockerMap: (projectId: ProjectId, request: DockerMapRequest) =>
    ipcRenderer.invoke(CHANNELS.dockerMap, String(projectId), 'clear' in request ? { clear: true } : { files: request.files.map(String) }),
  // Per-project Git tab (read-only). Arguments are coerced here; `main/gitIpc.ts` re-validates every one.
  gitWorktrees: (projectId: ProjectId) => ipcRenderer.invoke(CHANNELS.gitWorktrees, String(projectId)),
  gitStatus: (projectId: ProjectId, worktree: string) => ipcRenderer.invoke(CHANNELS.gitStatus, String(projectId), String(worktree)),
  gitBranches: (projectId: ProjectId, worktree: string) => ipcRenderer.invoke(CHANNELS.gitBranches, String(projectId), String(worktree)),
  gitLog: (projectId: ProjectId, worktree: string, request: GitLogRequest) =>
    ipcRenderer.invoke(CHANNELS.gitLog, String(projectId), String(worktree), {
      ...(request.ref !== undefined ? { ref: String(request.ref) } : {}),
      ...(request.tip !== undefined ? { tip: String(request.tip) } : {}),
      skip: Number(request.skip),
      ...(request.query !== undefined ? { query: String(request.query) } : {}),
    }),
  gitCommit: (projectId: ProjectId, sha: string) => ipcRenderer.invoke(CHANNELS.gitCommit, String(projectId), String(sha)),
  gitDiff: (projectId: ProjectId, worktree: string, target: GitDiffTarget, path: string) =>
    ipcRenderer.invoke(
      CHANNELS.gitDiff,
      String(projectId),
      String(worktree),
      target.kind === 'commit' ? { kind: 'commit', sha: String(target.sha) } : { kind: target.kind === 'staged' ? 'staged' : 'unstaged' },
      String(path),
    ),
  gitPrs: (projectId: ProjectId, state: GitPrState) => ipcRenderer.invoke(CHANNELS.gitPrs, String(projectId), String(state)),
  gitOpenPr: (projectId: ProjectId, number: number) => ipcRenderer.invoke(CHANNELS.gitOpenPr, String(projectId), Number(number)),
  gitCleanupPreview: (projectId: ProjectId) => ipcRenderer.invoke(CHANNELS.gitCleanupPreview, String(projectId)),
  gitCleanupApply: (projectId: ProjectId, selection: GitCleanupSelection) =>
    ipcRenderer.invoke(CHANNELS.gitCleanupApply, String(projectId), {
      digest: String(selection.digest),
      branches: selection.branches.map(String),
      worktrees: selection.worktrees.map(String),
      remote: selection.remote.map(String),
    }),
  onWorkflowEvent: (listener: (message: WorkflowEventMessage) => void) => {
    const handler = (_event: unknown, message: WorkflowEventMessage): void => listener(message);
    ipcRenderer.on(CHANNELS.workflowEvent, handler);
    return () => {
      ipcRenderer.removeListener(CHANNELS.workflowEvent, handler);
    };
  },
  onWorkflowQueue: (listener: (entries: readonly WorkflowQueueEntry[]) => void) => {
    const handler = (_event: unknown, entries: readonly WorkflowQueueEntry[]): void => listener(entries);
    ipcRenderer.on(CHANNELS.workflowQueue, handler);
    return () => {
      ipcRenderer.removeListener(CHANNELS.workflowQueue, handler);
    };
  },
};

contextBridge.exposeInMainWorld('devteam', bridge);
