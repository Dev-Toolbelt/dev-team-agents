/**
 * Shared fixtures and a typed fake `window.devteam` for the renderer test suite.
 *
 * These are render tests, not invocation tests: nothing here spawns a process or touches
 * a real store (that layer is already covered by `invoke.test.ts`, `operations.test.ts`,
 * `ipc.test.ts` and `real-cli.test.ts`). Every bridge method is a `vi.fn()` a test wires
 * up to answer with a fixture, so a screen can be mounted against exactly the payload
 * shape a test wants to assert on.
 */
import { vi } from 'vitest';
import type { IntegratedUpdateSnapshot, UpdateBridge } from '../../src/shared/update.js';

import type {
  AuthProfile,
  AuthState,
  BindReport,
  BoardFeed,
  BoardSettings,
  BuildInfo,
  CliResolution,
  AppNotification,
  BackgroundSettings,
  DevteamBridge,
  NotificationFeed,
  DetectReport,
  DoctorReport,
  EnvironmentReport,
  StartReport,
  HandshakeView,
  OperationResult,
  PluginConfigChange,
  PluginConfigField,
  PluginList,
  PluginRunResult,
  PluginView,
  PreferenceChange,
  ProjectPreferencesView,
  ProblemKind,
  ProjectRecord,
  UnbindReport,
  MigrationPlan,
  MigrationReport,
  UpgradePlan,
  UpgradeReport,
  CredentialsLocalView,
  WorkflowDefinition,
  WorkflowSnapshot,
  WorkflowStepState,
} from '../../src/shared/api.js';
import { DEFAULT_NAVIGATION_STATE } from '../../src/shared/navigationState.js';

/** A successful `OperationResult`, `notice` omitted unless given — matches the real shape. */
export function ok<T>(data: T, extra: { notice?: string; outcome?: 'success' | 'findings' } = {}): OperationResult<T> {
  return {
    ok: true,
    outcome: extra.outcome ?? 'success',
    data,
    command: 'devteam test',
    durationMs: 1,
    ...(extra.notice !== undefined ? { notice: extra.notice } : {}),
  };
}

/** A failed `OperationResult`, `hint` omitted unless given. */
export function fail(
  message: string,
  extra: { kind?: ProblemKind; hint?: string; exitCode?: number | null; reason?: string; details?: Record<string, unknown> } = {},
): Extract<OperationResult<never>, { ok: false }> {
  return {
    ok: false,
    kind: extra.kind ?? 'environment',
    message,
    exitCode: extra.exitCode ?? 1,
    command: 'devteam test',
    durationMs: 1,
    ...(extra.hint !== undefined ? { hint: extra.hint } : {}),
    ...(extra.reason !== undefined ? { reason: extra.reason } : {}),
    ...(extra.details !== undefined ? { details: extra.details } : {}),
  };
}

export function project(overrides: Partial<ProjectRecord> = {}): ProjectRecord {
  return {
    project_id: 'proj-1',
    path: '/repo/project-1',
    providers: ['claude'],
    mode: 'link',
    pin: null,
    resolves_to: '2.48.0',
    path_exists: true,
    layout: 1,
    upgrade_available: true,
    ...overrides,
  };
}

export function environment(overrides: Partial<EnvironmentReport> = {}): EnvironmentReport {
  return {
    declaration: { state: 'written', path: '/app/schemas.json' },
    settings: { path: '/app/settings.json', problem: null, cliPathConfigured: true },
    workingDirectory: '/repo/project-1',
    withheld: [],
    ...overrides,
  };
}

export function buildInfo(overrides: Partial<BuildInfo> = {}): BuildInfo {
  return {
    appVersion: '1.0.0',
    electronVersion: '30.0.0',
    packaged: false,
    codeSigned: false,
    hasWriteActions: false,
    mutatingCommandsRun: [],
    ...overrides,
  };
}

/** The `found: true` branch — the ordinary case a fake bridge should answer with. */
export function cliResolutionFound(overrides: {
  readonly cli?: Partial<Extract<CliResolution, { found: true }>['cli']>;
  readonly rejected?: CliResolution['rejected'];
} = {}): CliResolution {
  return {
    found: true,
    rejected: overrides.rejected ?? [],
    cli: {
      path: '/opt/homebrew/bin/devteam',
      source: 'path',
      sourceDetail: 'PATH',
      storeVersion: '2.48.0',
      cliVersion: null,
      jsonContract: 1,
      minAppVersion: null,
      storeSchemas: {},
      ...overrides.cli,
    },
  };
}

/** The `found: false` branch, for a test that needs the no-CLI state. */
export function cliResolutionNotFound(overrides: Partial<Extract<CliResolution, { found: false }>> = {}): CliResolution {
  return {
    found: false,
    rejected: [],
    searchedCount: 3,
    searchedBySource: [],
    remedy: ['Install the CLI: `brew install dev-toolbelt/devteam/devteam`.'],
    ...overrides,
  };
}

export function handshakeView(overrides: Partial<Extract<HandshakeView, { state: 'answered' }>> = {}): HandshakeView {
  return {
    state: 'answered',
    mayWrite: true,
    jsonContract: 1,
    minAppVersion: null,
    storeSchemas: {},
    clientSchemas: {},
    unsupported: {},
    summary: 'compatible',
    ...overrides,
  };
}

export function bindReport(overrides: Partial<BindReport> = {}): BindReport {
  return {
    path: '/repo/project-2',
    project_id: 'proj-2',
    version: '2.48.0',
    mode: 'link',
    providers: ['claude'],
    artifacts: 12,
    identity_created: true,
    gitignore: 'updated',
    git_exclude: 'updated',
    pin: null,
    fallback_reason: null,
    retired: [],
    merged_project_files: [],
    ...overrides,
  };
}

export function unbindReport(overrides: Partial<UnbindReport> = {}): UnbindReport {
  return {
    path: '/repo/project-1',
    project_id: 'proj-1',
    unlinked: Array.from({ length: 159 }, (_, index) => `file-${index}`),
    quarantined: [],
    kept: [],
    problems: [],
    ...overrides,
  };
}

export function upgradePlan(overrides: Partial<UpgradePlan> = {}): UpgradePlan {
  return {
    path: '/repo/project-1',
    project_id: 'proj-1',
    from_layout: 1,
    to_layout: 2,
    files: 3,
    source: '.dev-team-agents/user-data',
    destination: '/store/data/projects/proj-1',
    state_destination: '/store/data/machines/m1/projects/proj-1',
    machine_local: [],
    retained: [],
    collisions: [],
    git_tracked: [],
    actions: ['move session-summary.md'],
    ...overrides,
  };
}

export function upgradeReport(overrides: Partial<UpgradeReport> = {}): UpgradeReport {
  return {
    path: '/repo/project-1',
    project_id: 'proj-1',
    from_layout: 1,
    to_layout: 2,
    copied: 3,
    retained: [],
    destination: '/store/data/projects/proj-1',
    state_destination: '/store/data/machines/m1/projects/proj-1',
    quarantined: null,
    state_pointer: '/repo/project-1/.dev-team-agents/memory-dir',
    memory_pointer: '/repo/project-1/.dev-team-agents/memory-dir',
    git_tracked: [],
    ...overrides,
  };
}

export function migrationPlan(overrides: Partial<MigrationPlan> = {}): MigrationPlan {
  return {
    path: '/chosen/dir',
    layout: 'pre-root',
    install_dir: '.claude/dev-team-agents',
    providers: ['claude'],
    mode: 'link',
    actions: ['move .claude/dev-team-agents/agents into the data-store quarantine', 'bind providers: claude (mode=link)'],
    adopts_identity: false,
    memory_moves: [{ from: '.claude/user-data', to: '.dev-team-agents/user-data' }],
    context_paths_added: ['.claude/docs'],
    git_tracked: ['.claude/dev-team-agents/agents', '.claude/user-data'],
    git_tracked_artifacts: ['.claude/agents/dev-team'],
    preserved: ['user-data', 'project.json'],
    ...overrides,
  };
}

export function migrationReport(overrides: Partial<MigrationReport> = {}): MigrationReport {
  return {
    path: '/chosen/dir',
    layout: 'pre-root',
    project_id: 'proj-new',
    version: '2.48.0',
    mode: 'link',
    providers: ['claude'],
    adopted_identity: false,
    memory_moved: [{ from: '.claude/user-data', to: '.dev-team-agents/user-data' }],
    context_paths_added: ['.claude/docs'],
    quarantined: [{ from: '.claude/dev-team-agents/agents', to: '/store/data/quarantine/x/agents' }],
    quarantine_dir: '/store/data/quarantine/x',
    retired_links: [],
    git_tracked: ['.claude/dev-team-agents/agents', '.claude/user-data'],
    git_tracked_artifacts: ['.claude/agents/dev-team'],
    untracked: ['.claude/agents/dev-team', '.claude/dev-team-agents/agents', '.claude/user-data'],
    untrack_problem: null,
    unrecognised: [],
    ...overrides,
  };
}

/** What `migrate` answers for a directory with no v2 install: exit 2, and the bind proceeds. */
export function notV2(): Extract<OperationResult<never>, { ok: false }> {
  return fail('/chosen/dir has no vendored v2 install to migrate', { kind: 'usage', exitCode: 2 });
}

export function detectReport(overrides: Partial<DetectReport> = {}): DetectReport {
  return {
    path: '/work/my-app',
    providers: {
      installed: [{ name: 'claude', binary: '/usr/local/bin/claude', version: '2.1.0', usable: true }],
      in_project: [],
      suggested: 'claude',
    },
    stack: { primary: 'node', all: ['node'], signals: ['package.json'] },
    project_type: { suggested: 'maintenance', confidence: 'high', reasons: ['has a git history'] },
    first_task: {
      kind: 'audit',
      target: 'src',
      label: 'Audit this module',
      read_only: true,
      launch: { provider: 'claude', argv: ['claude', '--permission-mode', 'plan', '/devteam:audit src --report-only'] },
    },
    ...overrides,
  };
}

export function startReport(overrides: Partial<StartReport> = {}): StartReport {
  const detect = overrides.detect ?? detectReport();
  return {
    bound: true,
    project_id: 'proj-new',
    detect,
    featured_commands: ['plan', 'fix', 'review', 'commit', 'pr'],
    first_task: detect.first_task,
    ...overrides,
  };
}

export function doctorReport(overrides: Partial<DoctorReport> = {}): DoctorReport {
  return {
    status: 'ok',
    findings: [],
    actions: [],
    ...overrides,
  };
}

/**
 * `prefs list --json` for one project, shaped like the real CLI's answer at 2.48.0, plus the
 * `inherited` cascade the main process adds. Only `language` differs from its inherited value.
 */
export function projectPreferences(overrides: Partial<ProjectPreferencesView> = {}): ProjectPreferencesView {
  const base = {
    project_id: 'proj-1',
    version: '2.48.0',
    values: {
      language: 'en',
      auto_update: false,
      telemetry: false,
      update_check_interval_hours: 24,
      model_max_tokens: 200000,
      context_window_percent_warning: 55,
      context_window_percent_limit: 65,
      session_no_commit_turns: 8,
      session_summary_max_days: 30,
      session_summary_max_entries: 30,
      docs_stale_after_days: 30,
      auto_learn_before_commit: true,
      worktree_active: false,
      worktree_base_branch: null,
      worktree_path: '.worktrees',
      worktree_commit_action: 'ask',
      worktree_docker_isolate: true,
      suppress_notifications: false,
      review_gate_mode: 'auto',
      qa_browser: null,
      ci_cd_detected: null,
      recall_active: true,
      check_active: true,
      repair_hints_active: true,
      branch_overlap_active: true,
      orchestrator_default: true,
    },
    origin: {
      language: 'project',
      auto_update: 'consent-withheld',
      telemetry: 'consent-withheld',
      update_check_interval_hours: 'defaults',
      model_max_tokens: 'global',
      context_window_percent_warning: 'defaults',
      context_window_percent_limit: 'defaults',
      session_no_commit_turns: 'defaults',
      session_summary_max_days: 'defaults',
      session_summary_max_entries: 'defaults',
      docs_stale_after_days: 'defaults',
      auto_learn_before_commit: 'defaults',
      worktree_active: 'project',
      worktree_base_branch: 'defaults',
      worktree_path: 'defaults',
      worktree_commit_action: 'defaults',
      worktree_docker_isolate: 'defaults',
      suppress_notifications: 'defaults',
      review_gate_mode: 'defaults',
      qa_browser: 'defaults',
      ci_cd_detected: 'defaults',
      recall_active: 'defaults',
      check_active: 'defaults',
      repair_hints_active: 'defaults',
      branch_overlap_active: 'defaults',
      orchestrator_default: 'defaults',
    },
    unknown: [],
  };
  return { ...base, inherited: { ...base.values, language: 'pt-BR' }, ...overrides };
}

export function pluginField(overrides: Partial<PluginConfigField> = {}): PluginConfigField {
  return {
    key: 'targetPaths',
    type: 'string_list',
    label: 'Source paths',
    help: 'Directories, relative to the project root, that go into the graph.',
    required: true,
    default: [],
    placeholder: 'src',
    options: [],
    min: null,
    max: null,
    picker: null,
    ...overrides,
  };
}

/** A `PluginView` shaped like ADR-0019 § 3, with a sample indexing plugin as the default. */
export function pluginView(overrides: Partial<PluginView> = {}): PluginView {
  return {
    name: 'indexer',
    title: 'Indexer',
    description: 'Builds an index of the codebase.',
    homepage: null,
    enabled: false,
    source: 'none',
    settings_file: '.dev-team-agents/plugin-settings/indexer.json',
    requirements: [{ binary: 'indexer', found: true, install_hint: '/devteam:install indexer' }],
    ready: true,
    configured: false,
    config_fields: [
      pluginField(),
      pluginField({ key: 'auto_refresh', type: 'boolean', label: 'Refresh at session end', help: null, required: false, default: false, placeholder: null }),
    ],
    config: { targetPaths: [], auto_refresh: false },
    unknown_config: [],
    actions: [
      { id: 'detect', label: 'Detect paths', help: 'Propose source paths.', output: 'config', requires_enabled: false, writes: false, timeout_seconds: 60 },
      { id: 'rebuild', label: 'Rebuild graph', help: 'Rebuild now.', output: 'log', requires_enabled: true, writes: true, timeout_seconds: 1800 },
    ],
    hooks: ['stop'],
    status: null,
    ...overrides,
  };
}

export function pluginList(
  plugins: readonly PluginView[] = [pluginView()],
  invalid: PluginList['invalid'] = [],
): PluginList {
  return { project_id: 'proj-1', plugins, invalid };
}

export function runResult(overrides: Partial<PluginRunResult> = {}): PluginRunResult {
  return { plugin: 'indexer', action: 'detect', ok: true, exit_code: 0, duration_ms: 420, output: null, log_tail: '', ...overrides };
}

/** `auth check` for an entitled, signed-in account — what most screens' tests want underneath them. */
export function authState(overrides: Partial<AuthState> = {}): AuthState {
  return {
    signed_in: true,
    account: { id: 'acc-1', email: 'ana.souza@example.com', display_name: 'Ana Souza', provider: 'email' },
    entitled: true,
    entitlement: { status: 'active', reason: null, features: [], trial_ends_at: null, expires_at: null },
    online_ok: true,
    secret_backend_insecure: false,
    warnings: [],
    gate_mode: 'warn',
    ...overrides,
  };
}

/** A blocked account: signed in, not entitled, for `status`. */
export function blockedState(status: AuthState['entitlement']['status'], overrides: Partial<AuthState> = {}): AuthState {
  return authState({
    entitled: false,
    entitlement: { status, reason: null, features: [], trial_ends_at: null, expires_at: null },
    ...overrides,
  });
}

/** No session at all. */
export function signedOutState(overrides: Partial<AuthState> = {}): AuthState {
  return authState({
    signed_in: false,
    account: null,
    entitled: false,
    entitlement: { status: 'signed_out', reason: null, features: [], trial_ends_at: null, expires_at: null },
    ...overrides,
  });
}

export function authProfile(overrides: Partial<AuthProfile> = {}): AuthProfile {
  return {
    id: 'acc-1',
    email: 'ana.souza@example.com',
    display_name: 'Ana Souza',
    signup_method: 'email',
    identities: [
      { id: 'i-1', provider: 'email', email: 'ana.souza@example.com' },
      { id: 'i-2', provider: 'google', email: 'ana.souza@example.com' },
    ],
    pending_email: null,
    ...overrides,
  };
}

/** A fake bridge with every method stubbed to a benign default; tests override per case. */
export function fakeBridge(overrides: Partial<DevteamBridge> = {}): DevteamBridge {
  const update: IntegratedUpdateSnapshot = {
    phase: 'current', automaticUpdates: false,
    versions: { app: { installed: '0.11.0', target: null }, cli: { installed: '1.0.0', target: null }, core: { installed: '1.0.0', target: null } },
    completed: [], progress: { kind: 'indeterminate' }, errorCode: null, retryable: false,
  };
  return {
    integratedUpdate: {
      updateSnapshot: vi.fn(() => Promise.resolve(update)),
      checkForIntegratedUpdate: vi.fn(() => Promise.resolve(update)),
      startIntegratedUpdate: vi.fn(() => Promise.resolve(update)),
      retryIntegratedUpdate: vi.fn(() => Promise.resolve(update)),
      setAutomaticUpdates: vi.fn((automaticUpdates: boolean) => Promise.resolve({ ...update, automaticUpdates })),
      onIntegratedUpdateChanged: vi.fn(() => () => undefined),
    } satisfies UpdateBridge,
    keepAwakeState: vi.fn(() => Promise.resolve({ active: false, supported: true, platform: 'darwin' as const })),
    setKeepAwake: vi.fn((enabled: boolean) => Promise.resolve({ ok: true as const, state: { active: enabled, supported: true, platform: 'darwin' as const } })),
    buildInfo: vi.fn(() => Promise.resolve(buildInfo())),
    environment: vi.fn(() => Promise.resolve(environment())),
    resolveCli: vi.fn(() => Promise.resolve(cliResolutionFound())),
    installCli: vi.fn(() => Promise.resolve({ outcome: 'unsupported' as const, message: 'unsupported' })),
    handshake: vi.fn(() => Promise.resolve(ok(handshakeView()))),
    listProjects: vi.fn(() => Promise.resolve(ok({ current: '2.48.0', projects: [] }))),
    projectNames: vi.fn(() => Promise.resolve({})),
    renameProject: vi.fn(() => Promise.resolve({ ok: true as const })),
    projectFolders: vi.fn(() => Promise.resolve({ folders: [], membership: {} })),
    saveProjectFolders: vi.fn((folders) => Promise.resolve({ ok: true as const, folders })),
    projectIcons: vi.fn(() => Promise.resolve({})),
    chooseProjectIcon: vi.fn(() => Promise.resolve({ ok: false as const, reason: 'cancelled' as const })),
    setProjectIcon: vi.fn(() => Promise.reject(new Error('setProjectIcon is not stubbed'))),
    removeProjectIcon: vi.fn(() => Promise.reject(new Error('removeProjectIcon is not stubbed'))),
    navigationState: vi.fn(() => Promise.resolve(DEFAULT_NAVIGATION_STATE)),
    saveNavigationState: vi.fn((state) => Promise.resolve({ ok: true as const, state })),
    catalogSummary: vi.fn(),
    catalogListing: vi.fn(),
    catalogEntry: vi.fn(),
    doctorMachine: vi.fn(() => Promise.resolve(ok(doctorReport()))),
    projectHealthCheck: vi.fn(() => Promise.resolve(ok({ status: 'ok', findings: [], actions: [] }))),
    storeAccessRepair: vi.fn(() => Promise.resolve(ok({ state: 'repaired' as const, changed: true, detail: null, fix: null, problems: [], problemCount: 0 }))),
    // No newer release by default, so the update banner stays out of every other screen's test.
    checkForUpdate: vi.fn(() => Promise.resolve(ok({ latest_version: '2.48.0', current: '2.48.0', available: false }))),
    applyUpdate: vi.fn(() => Promise.resolve(ok({ version: '2.48.0', integrityVerified: true, synced: 0, problems: [] }))),
    runMachineFix: vi.fn(() => Promise.resolve({ ran: false as const, message: 'not stubbed' })),
    detectProject: vi.fn(() => Promise.resolve(ok(detectReport()))),
    startProject: vi.fn(() => Promise.resolve(ok(startReport()))),
    launchFirstTask: vi.fn(() => Promise.resolve({ launched: true as const })),
    installTools: vi.fn(() => Promise.resolve(ok({ bin_dir: null, platform: null, skipped_all: null, on_path: null, tools: [] }))),
    // Completed by default: the existing screens' tests mount the tabbed app, not the wizard.
    // Enabled and English by default, as shipped; the S12 tests stub `enabled: false` themselves.
    appLanguage: vi.fn(() => Promise.resolve({ choice: 'auto' as const, resolved: 'en' as const, systemLanguage: 'en-US', regionalLocale: 'en-US', enabled: true })),
    setAppLanguage: vi.fn(() => Promise.resolve({ ok: false as const, message: 'not stubbed' })),
    onAppLanguageChanged: vi.fn(() => () => undefined),
    onboardingState: vi.fn(() => Promise.resolve({ completed: true })),
    completeOnboarding: vi.fn(() => Promise.resolve({ completed: true })),
    openReleasesPage: vi.fn(() => Promise.resolve()),
    chooseProjectDirectory: vi.fn(() => Promise.resolve(({ chosen: false }) as const)),
    bindProject: vi.fn(() => Promise.resolve(ok(bindReport()))),
    unbindProject: vi.fn(() => Promise.resolve(ok(unbindReport()))),
    syncProject: vi.fn(() => Promise.resolve(ok(bindReport()))),
    syncAllProjects: vi.fn(() => Promise.resolve(ok({ synced: [], problems: [] }))),
    setPin: vi.fn(() => Promise.resolve(ok({ project_id: 'proj-1', path: '/repo/project-1', pin: null }))),
    planUpgrade: vi.fn(() => Promise.resolve(ok(upgradePlan()))),
    applyUpgrade: vi.fn(() => Promise.resolve(ok(upgradeReport()))),
    planMigration: vi.fn(() => Promise.resolve(notV2())),
    applyMigration: vi.fn(() => Promise.resolve(ok(migrationReport()))),
    projectPreferences: vi.fn(() => Promise.resolve(ok(projectPreferences()))),
    updateProjectPreferences: vi.fn((_projectId: string, changes: readonly PreferenceChange[]) =>
      Promise.resolve(ok({ applied: [...changes], failed: null })),
    ),
    credentialsLocalShow: vi.fn(() => Promise.resolve(ok(credentialsView()))),
    credentialsLocalInit: vi.fn(() => Promise.resolve(ok(credentialsView()))),
    credentialsLocalPatch: vi.fn(() => Promise.resolve(ok(credentialsView()))),
    credentialsLocalSecureList: vi.fn(() => Promise.resolve(ok({ path: '/repo/project-1/.dev-team-agents/credentials.local.json', secrets: [], hash: 'hash-1' }))),
    credentialsLocalSecureApply: vi.fn(() => Promise.resolve(ok({ path: '/repo/project-1/.dev-team-agents/credentials.local.json', secrets: [], hash: 'hash-2' }))),
    credentialsLocalCopySecret: vi.fn(() => Promise.resolve(ok({ clearsInSeconds: 30 }))),
    projectPlugins: vi.fn(() => Promise.resolve(ok(pluginList()))),
    setPluginEnabled: vi.fn((_projectId: string, name: string, enabled: boolean) =>
      Promise.resolve(ok({ plugin: pluginView({ name, enabled }), changed: true, seeded: false })),
    ),
    updatePluginConfig: vi.fn((_projectId: string, _name: string, changes: readonly PluginConfigChange[]) =>
      Promise.resolve(ok({ applied: [...changes], failed: null })),
    ),
    authStatus: vi.fn(() => Promise.resolve(ok(authState()))),
    authCheck: vi.fn(() => Promise.resolve(ok(authState()))),
    authLoginOAuth: vi.fn(() => Promise.reject(new Error('authLoginOAuth is not stubbed'))),
    authOtpStart: vi.fn(() => Promise.reject(new Error('authOtpStart is not stubbed'))),
    authOtpVerify: vi.fn(() => Promise.reject(new Error('authOtpVerify is not stubbed'))),
    authPasswordSignIn: vi.fn(() => Promise.reject(new Error('authPasswordSignIn is not stubbed'))),
    authPasswordSignUpStart: vi.fn(() => Promise.reject(new Error('authPasswordSignUpStart is not stubbed'))),
    authPasswordSignUpFinish: vi.fn(() => Promise.reject(new Error('authPasswordSignUpFinish is not stubbed'))),
    authPasswordSignUpCancel: vi.fn(() => Promise.resolve()),
    authCancelOAuth: vi.fn(() => Promise.resolve()),
    authPasswordResetStart: vi.fn(() => Promise.reject(new Error('authPasswordResetStart is not stubbed'))),
    authPasswordResetFinish: vi.fn(() => Promise.reject(new Error('authPasswordResetFinish is not stubbed'))),
    authPasswordChange: vi.fn(() => Promise.reject(new Error('authPasswordChange is not stubbed'))),
    authProfileGet: vi.fn(() => Promise.resolve(ok(authProfile()))),
    authAvatar: vi.fn(() => Promise.resolve({ src: null, source: 'initials' as const })),
    authProfileUpdate: vi.fn(() => Promise.reject(new Error('authProfileUpdate is not stubbed'))),
    authEmailChangeStart: vi.fn(() => Promise.reject(new Error('authEmailChangeStart is not stubbed'))),
    authEmailChangeConfirm: vi.fn(() => Promise.reject(new Error('authEmailChangeConfirm is not stubbed'))),
    authIdentityLink: vi.fn(() => Promise.reject(new Error('authIdentityLink is not stubbed'))),
    authIdentityUnlink: vi.fn(() => Promise.reject(new Error('authIdentityUnlink is not stubbed'))),
    authDeleteStart: vi.fn(() => Promise.reject(new Error('authDeleteStart is not stubbed'))),
    authDeleteConfirm: vi.fn(() => Promise.reject(new Error('authDeleteConfirm is not stubbed'))),
    authLogout: vi.fn(() => Promise.reject(new Error('authLogout is not stubbed'))),
    integrationList: vi.fn(() => Promise.resolve(ok({ project_id: null, integrations: [] }))),
    integrationConnect: vi.fn(() => Promise.reject(new Error('integrationConnect is not stubbed'))),
    integrationTest: vi.fn(() => Promise.reject(new Error('integrationTest is not stubbed'))),
    integrationDisconnect: vi.fn(() => Promise.reject(new Error('integrationDisconnect is not stubbed'))),
    integrationConfigSet: vi.fn(() => Promise.reject(new Error('integrationConfigSet is not stubbed'))),
    integrationConfigUnset: vi.fn(() => Promise.reject(new Error('integrationConfigUnset is not stubbed'))),
    integrationPrepare: vi.fn(() => Promise.reject(new Error('integrationPrepare is not stubbed'))),
    integrationResources: vi.fn(() => Promise.resolve(ok({ items: [], truncated: false }))),
    runPluginAction: vi.fn(() => Promise.resolve(ok(runResult()))),
    pickProjectPath: vi.fn(() => Promise.resolve({ picked: false as const })),
    notificationFeed: vi.fn(() => Promise.resolve(notificationFeed())),
    markNotificationsRead: vi.fn(() => Promise.resolve(notificationFeed())),
    setNotificationsPaused: vi.fn((paused: boolean) => Promise.resolve(notificationFeed({ paused }))),
    onNotificationFeed: vi.fn(() => () => undefined),
    onOpenProject: vi.fn(() => () => undefined),
    takePendingProject: vi.fn(() => Promise.resolve(null)),
    onAppIntent: vi.fn(() => () => undefined),
    takePendingIntent: vi.fn(() => Promise.resolve(null)),
    backgroundSettings: vi.fn(() => Promise.resolve(backgroundSettings())),
    setOpenAtLogin: vi.fn((enabled: boolean) => Promise.resolve(backgroundSettings({ openAtLogin: enabled }))),
    listSkills: vi.fn(() => Promise.resolve(ok({ provider: 'all', roots: [], skills: [] }))),
    showSkill: vi.fn(),
    installSkill: vi.fn(() => Promise.resolve({ picked: false } as const)),
    removeSkill: vi.fn(),
    taskBoard: vi.fn(() => Promise.resolve(boardFeed())),
    refreshTaskBoard: vi.fn(() => Promise.resolve(boardFeed())),
    onTaskBoard: vi.fn(() => () => undefined),
    boardSettings: vi.fn(() => Promise.resolve(boardSettings())),
    setBoardSettings: vi.fn((settings: BoardSettings) => Promise.resolve({ ok: true, settings } as const)),
    openTaskLink: vi.fn(() => Promise.resolve({ ok: true } as const)),
    taskGraph: vi.fn(() => Promise.resolve({ ok: false, reason: 'unavailable', detail: null } as const)),
    projectMetrics: vi.fn(() => Promise.resolve(fail('metrics unavailable'))),
    onTaskGraph: vi.fn(() => () => undefined),
    workflowList: vi.fn(() => Promise.resolve(ok({ workflows: [] }))),
    chooseWorkflowFolder: vi.fn(() => Promise.resolve({ chosen: false } as const)),
    offerWorkflowProject: vi.fn(() => Promise.resolve(ok({ path: '/work/acme' }))),
    chooseWorkflowInputs: vi.fn(() => Promise.resolve({ chosen: false } as const)),
    workflowInputPreview: vi.fn(() => Promise.resolve({ ok: false } as const)),
    openProjectFolder: vi.fn(() => Promise.resolve({ ok: true } as const)),
    openWorkflowInput: vi.fn(() => Promise.resolve({ ok: true } as const)),
    workflowDetect: vi.fn(() => Promise.resolve(ok(detectReport()))),
    workflowPreflight: vi.fn(() => Promise.resolve(ok({ ready: true, checks: [] }))),
    workflowStart: vi.fn(() => Promise.resolve({ started: false, message: 'not stubbed' } as const)),
    toolPreflight: vi.fn(() => Promise.resolve(ok({ ready: true, checks: [] }))),
    toolStart: vi.fn(() => Promise.resolve({ started: false, message: 'not stubbed' } as const)),
    toolClarify: vi.fn(() => Promise.resolve({ status: 'clear', round: 1 } as const)),
    toolClarifyCancel: vi.fn(() => Promise.resolve()),
    onToolClarifyActivity: vi.fn(() => () => undefined),
    saveRunLog: vi.fn(() => Promise.resolve({ saved: true } as const)),
    saveCheckLog: vi.fn(() => Promise.resolve({ saved: true } as const)),
    saveToolResults: vi.fn(() => Promise.resolve({ saved: false, cancelled: true } as const)),
    revealToolFolder: vi.fn(() => Promise.resolve({ ok: true } as const)),
    workflowResume: vi.fn(() => Promise.resolve({ started: false, message: 'not stubbed' } as const)),
    workflowStop: vi.fn(() => Promise.resolve({ ok: true } as const)),
    workflowAnswer: vi.fn(() => Promise.resolve({ ok: true } as const)),
    workflowSnapshot: vi.fn(() => Promise.resolve(null)),
    workflowStatus: vi.fn(() => Promise.resolve(ok({ run: null }))),
    workflowRuns: vi.fn(() => Promise.resolve(ok({ runs: [] }))),
    workflowHistory: vi.fn(() => Promise.resolve(ok({ runs: [], next_cursor: null, total: 0, facets: { projects: [], standalone: false } }))),
    workflowOutputs: vi.fn(() => Promise.resolve(ok({ groups: [], count: 0 }))),
    workflowBusy: vi.fn(() => Promise.resolve({ busy: false as const })),
    workflowOutputFile: vi.fn(() => Promise.resolve({ ok: false as const, message: '' })),
    openWorkflowOutput: vi.fn(() => Promise.resolve({ ok: true as const })),
    workflowOutputPreview: vi.fn(() => Promise.resolve({ ok: false as const })),
    revealWorkflowOutput: vi.fn(() => Promise.resolve({ ok: true as const })),
    workflowRunAgainInputs: vi.fn(() => Promise.resolve({ ok: false as const, message: '' })),
    workflowQueueList: vi.fn(() => Promise.resolve([])),
    workflowQueueRemove: vi.fn(() => Promise.resolve({ ok: true as const })),
    workflowQueueRetry: vi.fn(() => Promise.resolve({ ok: true as const })),
    workflowArtifact: vi.fn(() => Promise.resolve(ok({ artifacts: [] }))),
    revealWorkflowArtifact: vi.fn(() => Promise.resolve({ ok: true } as const)),
    openWorkflowArtifact: vi.fn(() => Promise.resolve({ ok: true } as const)),
    copyWorkflowArtifact: vi.fn(() => Promise.resolve({ ok: true } as const)),
    workflowArtifactPreview: vi.fn(() => Promise.resolve({ ok: false } as const)),
    saveWorkflowArtifactFile: vi.fn(() => Promise.resolve({ saved: true } as const)),
    saveWorkflowArtifactZip: vi.fn(() => Promise.resolve({ saved: true } as const)),
    onWorkflowEvent: vi.fn(() => () => undefined),
    onWorkflowQueue: vi.fn(() => () => undefined),
    dockerStatus: vi.fn(() =>
      Promise.resolve(ok({ status: { engine: { available: true, reason: null, product: 'docker-desktop', context: 'desktop-linux', endpoint: null, remote: false, server_version: '27.3', compose_version: '2.29' }, stacks: [], orphans: [], warnings: [] }, project: { has_compose: true, files_source: 'root' as const, mapped_files: [], mapping_error: null, candidates: [], files_in_use: [], root_file: null } })),
    ),
    dockerUsage: vi.fn(() =>
      Promise.resolve(
        ok({
          engine: { available: true, reason: null, product: 'docker-desktop', context: 'desktop-linux', endpoint: null, remote: false, server_version: '27.3', compose_version: '2.29' },
          mode: 'fast' as const,
          projects: [],
          unattributed: { containers_bytes: 0, images_bytes: 0, volumes_bytes: 0, build_cache_bytes: 0 },
          totals: { containers_bytes: 0, images_bytes: 0, volumes_bytes: 0, build_cache_bytes: 0, reclaimable_bytes: 0 },
        }),
      ),
    ),
    dockerLogs: vi.fn(() =>
      Promise.resolve(
        ok({ engine: { available: true, reason: null, product: 'docker-desktop', context: 'desktop-linux', endpoint: null, remote: false, server_version: '27.3', compose_version: '2.29' }, project: null, service: 'web', tail: 200, tail_capped: false, errors_only: false, lines: [], truncated: false, redactions: 0 }),
      ),
    ),
    dockerStop: vi.fn(() => Promise.resolve(ok({ outcome: 'cancelled' as const }))),
    dockerCleanOrphans: vi.fn(() => Promise.resolve(ok({ outcome: 'cancelled' as const }))),
    dockerUp: vi.fn(() => Promise.resolve(ok({ outcome: 'cancelled' as const }))),
    dockerDown: vi.fn(() => Promise.resolve(ok({ outcome: 'cancelled' as const }))),
    dockerOpenPort: vi.fn(() => Promise.resolve({ ok: true } as const)),
    onDockerOutput: vi.fn(() => () => undefined),
    gitWorktrees: vi.fn(() =>
      Promise.resolve(ok({ available: true, reason: null, common_dir: '/p/.git', worktree_root: '/p/.worktrees', worktrees: [], truncated: false })),
    ),
    gitStatus: vi.fn(() =>
      Promise.resolve(
        ok({
          available: true,
          reason: null,
          worktree: '/p',
          head: { branch: 'main', sha: '0'.repeat(40), detached: false },
          upstream: null,
          operation: null,
          staged: [],
          unstaged: [],
          untracked: [],
          conflicted: [],
          truncated: false,
        }),
      ),
    ),
    gitBranches: vi.fn(() =>
      Promise.resolve(ok({ available: true, reason: null, current: 'main', detached: false, default_remote_head: null, local: [], remote: [], fetched_at: null, truncated: false })),
    ),
    gitLog: vi.fn(() => Promise.resolve(ok({ available: true, reason: null, ref: null, tip: '0'.repeat(40), query: null, commits: [], next_skip: null, scanned: 0, has_more: false }))),
    gitCommit: vi.fn(() =>
      Promise.resolve(
        ok({
          available: true,
          reason: null,
          sha: '0'.repeat(40),
          short: '0000000',
          parents: [],
          author_name: 'Test',
          authored_at: '2026-01-01T00:00:00Z',
          committer_name: 'Test',
          committed_at: '2026-01-01T00:00:00Z',
          message: '',
          compared_to: 'root' as const,
          files: [],
          truncated: false,
        }),
      ),
    ),
    gitDiff: vi.fn(() => Promise.resolve(ok({ available: true, reason: null, path: '', orig_path: null, binary: false, untracked: false, text: '', lines: 0, truncated: false }))),
    gitPrs: vi.fn(() => Promise.resolve(ok({ available: true, source: null, reason: null, repository: null, host: null, prs: [], truncated: false }))),
    gitOpenPr: vi.fn(() => Promise.resolve({ ok: true } as const)),
    gitCleanupPreview: vi.fn(() => Promise.resolve(ok({ supported: false } as const))),
    gitCleanupApply: vi.fn(() => Promise.resolve({ ok: false, kind: 'refused', message: 'not stubbed', exitCode: null, command: 'devteam git cleanup', durationMs: 0 } as const)),
    dockerMap: vi.fn(() => Promise.resolve({ ok: false, kind: 'refused', message: 'not stubbed', exitCode: null, command: 'devteam docker map', durationMs: 0 } as const)),
    ...overrides,
  };
}

export function boardFeed(overrides: Partial<BoardFeed> = {}): BoardFeed {
  return { status: 'live', detail: null, projects: [], ...overrides };
}

export function boardSettings(overrides: Partial<BoardSettings> = {}): BoardSettings {
  return { staleAfterMinutes: 60, doneRetentionHours: 24, directTodoTtlHours: 24, ...overrides };
}

export function notificationFeed(overrides: Partial<NotificationFeed> = {}): NotificationFeed {
  return { status: 'live', detail: null, items: [], unread: 0, paused: false, ...overrides };
}

export function appNotification(overrides: Partial<AppNotification> = {}): AppNotification {
  return {
    id: '1790000000-123-456',
    level: 'warning',
    code: 'context.warning',
    message: 'Context window approaching its limit (≈57%).',
    ts: Math.floor(Date.now() / 1000) - 30,
    projectId: 'proj-1',
    sessionId: 's1',
    expiresAt: 0,
    seen: false,
    projectName: 'Storefront',
    ...overrides,
  };
}

export function backgroundSettings(overrides: Partial<BackgroundSettings> = {}): BackgroundSettings {
  return { openAtLogin: false, loginItemStatus: 'disabled', detail: null, ...overrides };
}

/** Installs a fake bridge on `window.devteam`. `window.devteam` is `readonly` by its own
 * type contract (see `src/renderer/global.d.ts`) — enforced against the real preload, not
 * against a test replacing it, so this goes through `Object.defineProperty` rather than a
 * plain assignment. */
export function installBridge(bridge: DevteamBridge): void {
  Object.defineProperty(window, 'devteam', { value: bridge, configurable: true, writable: true });
}

/** A promise a test settles by hand, for asserting on what a screen does *while* a call is in flight. */
export function deferred<T>(): {
  readonly promise: Promise<T>;
  readonly resolve: (value: T) => void;
  readonly reject: (reason: unknown) => void;
} {
  let resolve!: (value: T) => void;
  let reject!: (reason: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

export function credentialsView(overrides: Partial<CredentialsLocalView> = {}): CredentialsLocalView {
  return {
    path: '/repo/project-1/.dev-team-agents/credentials.local.json',
    exists: true,
    valid: true,
    error: null,
    hash: 'hash-1',
    data: {
      work_feedback_active: true,
      work_feedback_interval_minutes: 5,
      example: {
        staging: {
          url: 'https://staging.test',
          username: 'bot',
          password: { secret: true, set: false, marked: true },
          $secrets: ['password'],
        },
        production: {
          $production: true,
          url: 'https://prod.test',
          password: { secret: true, set: true, marked: true },
          token: { secret: true, set: true, marked: false },
          $secrets: ['password'],
          db: { host: 'db.prod.test' },
        },
      },
    },
    ...overrides,
  };
}

/** The static-site workflow as `workflow list` reports it: a built-in first step, then provider commands. */
export function workflowDefinition(overrides: Partial<WorkflowDefinition> = {}): WorkflowDefinition {
  return {
    name: 'static-site',
    title: 'Static site',
    description: null,
    steps: [
      { id: 'project', title: 'Project setup', approx_minutes: 2, kind: 'builtin' },
      { id: 'brief', title: 'Client briefing', approx_minutes: 8, kind: 'command' },
      { id: 'logo', title: 'Logo kit', approx_minutes: 10, kind: 'command' },
    ],
    inputs: [
      { key: 'briefing', label: 'Client briefing files', min: 1, extensions: ['pdf', 'docx', 'txt'] },
      { key: 'logo', label: 'Logo references', min: 0, extensions: ['png', 'svg'] },
    ],
    options: [],
    ...overrides,
  };
}

export function workflowStep(overrides: Partial<WorkflowStepState> = {}): WorkflowStepState {
  return {
    id: 'project',
    title: 'Project setup',
    approx_minutes: 2,
    status: 'pending',
    started_at: null,
    finished_at: null,
    message: null,
    substeps: [],
    findings: [],
    ...overrides,
  };
}

export function workflowSnapshot(overrides: Partial<WorkflowSnapshot> = {}): WorkflowSnapshot {
  return {
    projectPath: '/work/site',
    workflow: 'static-site',
    run_id: 'run-1',
    state: 'running',
    steps: [
      workflowStep({ id: 'project', title: 'Project setup', status: 'done', started_at: 100, finished_at: 160 }),
      workflowStep({ id: 'brief', title: 'Client briefing', approx_minutes: 8, status: 'running', started_at: 160 }),
      workflowStep({ id: 'logo', title: 'Logo kit', approx_minutes: 10 }),
    ],
    activity: [],
    end: null,
    problem: null,
    ...overrides,
  };
}
