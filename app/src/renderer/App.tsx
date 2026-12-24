import { Suspense, useCallback, useEffect, useRef, useState, type ComponentProps, type ReactNode } from 'react';
import { CircleAlert, ExternalLink, Lock, ShieldAlert } from 'lucide-react';

import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Slot } from './git/Slot.js';
import { useAppLanguage, useT } from './i18n/LanguageProvider.js';
import { Hint } from '@/components/ui/tooltip';
import { Toaster } from '@/components/ui/sonner';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { Board } from './screens/Board.js';
import { Integrations } from './screens/Integrations.js';
import { GlobalPlugins } from './screens/GlobalPlugins.js';
import { Projects } from './screens/Projects.js';
import { RunsProvider } from './runs/RunsProvider.js';
import { RunDock, RunLiveRegion, RunSegment, RunsToaster } from './runs/RunSurface.js';
import { RunsScreen } from './runs/RunsScreen.js';
import { placeOfTab, tabOfPlace } from './runs/tabPlaces.js';
import { Settings } from './screens/Settings.js';
import { NavMenu, focusActivePanel, type NavMenuItem } from './NavMenu.js';
import { NotificationBell } from './NotificationBell.js';
import { UpdateBanner } from './UpdateBanner.js';
import { AccountGate } from './account/AccountGate.js';
import { AccountMenu } from './account/AccountMenu.js';
import { AccountProvider, useAccount } from './account/AccountContext.js';
import { ProfilePage } from './account/ProfilePage.js';
import { ShellInfoProvider } from './account/ShellInfo.js';
import { ErrorBoundary, lazyScreen } from './ErrorBoundary.js';
import { Loading, LoadingScreen } from './Problem.js';
import { InstallCliButton } from './InstallCliButton.js';
import { Onboarding } from './onboarding/Onboarding.js';
import { shouldRun } from './onboarding/steps.js';
import { isPrerelease } from '../shared/appVersion.js';
import { hostPlatformFrom } from '../shared/directoryPaths.js';
// From derived/, never from the brand source beside it: Vite emits whatever it is handed,
// and the 2400px source put 224 kB of bundle into a 20px image. Regenerate with
// `bash build/make-icon.sh`. Imported rather than referenced from `public/` so a missing
// asset is a build error — over `file://` a wrong path is a silent 404.
import wordmarkLight from './logo/derived/wordmark-light-720.png';
import wordmarkDark from './logo/derived/wordmark-dark-720.png';
import lockupLight from './logo/derived/horizontal-light-720.png';
import lockupDark from './logo/derived/horizontal-dark-720.png';
import type { Translate } from '../shared/i18n/index.js';
import type {
  AppIntent,
  BuildInfo,
  CliResolution,
  EnvironmentReport,
  HandshakeView,
  OperationResult,
} from '../shared/api.js';

// Split into their own chunks: neither tab is mounted until it is opened.
const Catalog = lazyScreen(() => import('./screens/Catalog.js').then((module) => module.Catalog));
const Skills = lazyScreen(() => import('./screens/Skills.js').then((module) => module.Skills));

/**
 * The shell: which CLI was resolved, what the compatibility handshake said, and the
 * screens.
 *
 * The header carries the brand, the menu, the bell and the account. The versions — this
 * app's and the harness's, which Projects compares against — and whether a CLI was found at
 * all sit in the status bar at the bottom, except on the Board, which uses the height and
 * shows them at the foot of the header menu instead. "Which `devteam` is this?" —
 * path, source, contract, write actions — is answered in full in the platform's native
 * About window (ADR-0011) — see `main/about.ts`.
 */
export function App() {
  const t = useT();
  const appLanguage = useAppLanguage();
  const [build, setBuild] = useState<BuildInfo | null>(null);
  const [resolution, setResolution] = useState<CliResolution | null>(null);
  const [environment, setEnvironment] = useState<EnvironmentReport | null>(null);
  const [handshake, setHandshake] = useState<OperationResult<HandshakeView> | null>(null);
  const [busy, setBusy] = useState(true);
  // First run (ADR-0030): shown until the wizard is finished or the person already has a project.
  // `completed: true` is the safe default, so a failed read never blocks the app behind a wizard.
  const [onboardingDone, setOnboardingDone] = useState(true);
  const [hasProjects, setHasProjects] = useState(false);
  // A startup call that rejects (IPC down, main process gone) is shown with a retry rather
  // than left as an endless "Looking for a devteam CLI…".
  const [loadError, setLoadError] = useState<string | null>(null);
  const loadErrorRef = useRef<HTMLDivElement>(null);
  const [tab, setTabState] = useState('projects');
  const pluginsVisited = useRef(false);
  if (tab === 'plugins') pluginsVisited.current = true;
  // The tab the person left last, so a screen that is a way in from another one can lead back to it.
  const [previousTab, setPreviousTab] = useState<string | null>(null);
  const tabRef = useRef('projects');
  // The Board hides the tab strip, so a tab that held focus is gone from the page by now.
  useEffect(() => {
    if (tab === 'board') focusActivePanel();
  }, [tab]);
  const setTab = useCallback((next: string) => {
    if (tabRef.current !== next) {
      setPreviousTab(tabRef.current);
      tabRef.current = next;
    }
    setTabState(next);
  }, []);
  // The Account screen is a page of its own over the tabs, which stay mounted underneath.
  const [profileOpen, setProfileOpen] = useState(false);
  const [profileGroup, setProfileGroup] = useState<string | undefined>(undefined);
  const accountButton = useRef<HTMLButtonElement>(null);
  const closeProfile = useCallback(() => {
    setProfileOpen(false);
    setProfileGroup(undefined);
  }, []);
  function openAccount(group?: string) {
    setProfileGroup(group);
    setProfileOpen(true);
  }
  // Bumped whenever an account-level integration write succeeds, so each project's
  // Integrations tab (kept mounted) reloads its account readout.
  const [integrationsNonce, setIntegrationsNonce] = useState(0);
  const onAccountChanged = useCallback(() => setIntegrationsNonce((n) => n + 1), []);
  const [openRequest, setOpenRequest] = useState<{ projectId: string; nonce: number; healthCheck?: boolean } | null>(null);
  // Bumped by a click on `update.available` (ADR-0078): the update banner checks again and takes focus.
  const [updateNonce, setUpdateNonce] = useState(0);

  // A run's project link or Library action: the project's own screen, on the Projects tab.
  const openProjectFromRuns = useCallback(
    (projectId: string) => {
      setOpenRequest({ projectId, nonce: Date.now() });
      setTab('projects');
    },
    [setTab],
  );

  async function finishOnboarding() {
    try {
      await window.devteam.completeOnboarding();
    } catch {
      // The flag is a convenience; the tabs open either way.
    }
    setOnboardingDone(true);
    setTab('projects');
  }

  // Bumped by `load()` and `recheckProjects`: an older answer never overwrites a newer one.
  const projectsGeneration = useRef(0);
  // Set when the project list was refused at start-up (the CLI's account gate), so it is asked
  // again once the account is usable: the app mounts nothing before that.
  const listRefused = useRef(false);

  // `list` is behind the CLI's account gate: before sign-in it fails, and that failure was read
  // as "no projects" and kept a returning user in the wizard. Ask again once the account is usable.
  const recheckProjects = useCallback(async () => {
    const mine = ++projectsGeneration.current;
    const listing = await window.devteam.listProjects().catch(() => null);
    if (mine !== projectsGeneration.current) return;
    if (listing === null || !listing.ok || listing.data.projects.length === 0) return;
    setHasProjects(true);
    void window.devteam.completeOnboarding().catch(() => undefined);
  }, []);

  function openProject(projectId: string, healthCheck = false) {
    setTab('projects');
    setOpenRequest((previous) => ({ projectId, nonce: (previous?.nonce ?? 0) + 1, ...(healthCheck ? { healthCheck } : {}) }));
  }

  /** A notification asked for an action (ADR-0078): the update banner, or a project's health check. */
  function openIntent(intent: AppIntent) {
    if (intent.kind === 'update') setUpdateNonce((previous) => previous + 1);
    else openProject(intent.projectId, true);
  }

  // A native notification (or the tray) was clicked; the main process already showed the
  // window. Subscribe first, then take what a click asked for before this window could
  // hear it — the handshake that keeps a click on a fresh window from being lost.
  useEffect(() => {
    const unsubscribe = window.devteam.onOpenProject(openProject);
    window.devteam
      .takePendingProject()
      .then((projectId) => {
        if (projectId !== null) openProject(projectId);
      })
      .catch(() => undefined);
    return unsubscribe;
  }, []);

  // The same handshake for a click that carries an action.
  useEffect(() => {
    const unsubscribe = window.devteam.onAppIntent(openIntent);
    window.devteam
      .takePendingIntent()
      .then((intent) => {
        if (intent !== null) openIntent(intent);
      })
      .catch(() => undefined);
    return unsubscribe;
  }, []);

  // The start-up checks screen is replaced by the failure: move focus to it.
  useEffect(() => {
    if (!busy && loadError !== null) loadErrorRef.current?.focus();
  }, [busy, loadError]);

  async function load() {
    setBusy(true);
    setLoadError(null);
    const mine = ++projectsGeneration.current;
    try {
      const [info, resolved] = await Promise.all([window.devteam.buildInfo(), window.devteam.resolveCli()]);
      setBuild(info);
      setResolution(resolved);
      const [state, projects] = await Promise.all([
        window.devteam.onboardingState().catch(() => ({ completed: true })),
        resolved.found ? window.devteam.listProjects().catch(() => null) : Promise.resolve(null),
      ]);
      const found = projects !== null && projects.ok && projects.data.projects.length > 0;
      listRefused.current = resolved.found && (projects === null || !projects.ok);
      if (mine === projectsGeneration.current) {
        setOnboardingDone(state.completed);
        setHasProjects(found);
      }
      // A returning user who predates the wizard has no flag; record it while the list answers,
      // so a later refused `list` (an expired session) cannot put them back in the wizard.
      if (found && !state.completed) void window.devteam.completeOnboarding().catch(() => undefined);
      // After `resolveCli`, which re-reads the settings file and re-attempts the declaration.
      setEnvironment(await window.devteam.environment());
      // The handshake is only meaningful once a CLI exists to ask.
      setHandshake(resolved.found ? await window.devteam.handshake() : null);
    } catch (error) {
      setLoadError(String(error));
    } finally {
      setBusy(false);
    }
  }

  useEffect(() => {
    void load();
  }, []);

  // Which of the main area's screens is showing — decided once, so the header menu and the
  // main area cannot disagree about whether the tabs are there.
  const onboarding = shouldRun({ completed: onboardingDone, hasProjects });
  const screen: 'loading' | 'load-error' | 'onboarding' | 'no-cli' | 'tabs' = busy
    ? 'loading'
    : loadError !== null
      ? 'load-error'
      : onboarding
        ? 'onboarding'
        : resolution === null || !resolution.found
          ? 'no-cli'
          : 'tabs';

  const profileShown = profileOpen && screen === 'tabs';
  // Leaving the tabs screen (a reload, no CLI) closes the Account page.
  useEffect(() => {
    if (profileOpen && screen !== 'tabs') closeProfile();
  }, [profileOpen, screen, closeProfile]);
  // Back from the Account page puts the focus on the avatar that opened it.
  const wasProfileShown = useRef(false);
  useEffect(() => {
    if (wasProfileShown.current && !profileShown) accountButton.current?.focus();
    wasProfileShown.current = profileShown;
  }, [profileShown]);
  const cliFound = !busy && resolution !== null && resolution.found;

  // The Account page replaces the whole frame (header, tabs, status bar), which stays mounted
  // underneath: a project's unsaved edits live in it.
  const frame = (
    <div className={`flex h-full flex-col ${profileShown ? 'hidden' : ''}`}>
      <header className="app-drag border-b bg-card/60 px-6 pt-8 pb-4">
        <div className="no-drag flex flex-wrap items-center gap-x-3 gap-y-1">
          {/* The menu is first, left of the logo, so it is the first stop of the Tab order. Its
              slot keeps its width while the menu is absent (first run, no CLI), so the logo
              does not jump. */}
          <div className="flex size-9 shrink-0 items-center justify-center self-center" data-slot="nav-menu-slot">
            {screen === 'tabs' ? (
              <NavMenu
                items={menuItems(t, appLanguage.enabled)}
                current={tab}
                onSelect={setTab}
                footer={
                  <>
                    {build !== null ? <AppVersion version={build.appVersion} /> : null}
                    <CliLine resolution={resolution} busy={busy} onRetry={() => void load()} hideHarness={false} interactive={false} />
                  </>
                }
              />
            ) : null}
          </div>
          {/* The lockup with the slogan cropped off, not the symbol and not the full
              composition. The guide warns against the slogan at a size that hurts its
              legibility, which is why this row carried the symbol alone before —
              removing the slogan is what makes the lockup usable here at all. The crop
              is measured, not eyeballed; `build/make-icon.sh` records the alpha bands it
              was taken from. Height only, so the ratio is never distorted.

              Two images rather than one `<picture>`, because the dark variant needs a
              style the light one must not have. The brand pack has no transparent
              white-letter horizontal lockup — the guide's *negativa* is white letters and
              orange on a **solid black** field — and a black rectangle on this header's
              oklch(0.185) background reads as a pasted box. `mix-blend-screen` makes that
              black composite away to nothing while leaving the white and the orange
              intact, so the sanctioned asset is used unmodified rather than a new
              treatment being invented for it. Screen on the light variant would wash it
              out, so it is applied to this one only — which a shared `<img>` could not do.

              The name lives in the heading as text: with only one image visible per
              scheme, an `alt` on either would leave the other scheme's heading unnamed. */}
          <h1 className="self-center">
            <span className="sr-only">dev-team-agents</span>
            <img src={wordmarkLight} alt="" aria-hidden="true" className="h-9 w-auto dark:hidden" />
            <img
              src={wordmarkDark}
              alt=""
              aria-hidden="true"
              className="hidden h-9 w-auto mix-blend-screen dark:block"
            />
          </h1>
          <div className="ml-auto flex items-center gap-2 self-center">
            {/* Notification text and the account are for an entitled account only. */}
            {screen === 'tabs' ? (
              <Unlocked>
                <NotificationBell onOpenProject={openProject} onIntent={openIntent} onOpenSettings={() => openAccount('account-prefs')} />
                <AccountMenu triggerRef={accountButton} onOpen={() => openAccount()} />
              </Unlocked>
            ) : null}
          </div>
        </div>
      </header>

      {/* `relative` makes this the containing block of anything absolutely positioned inside
          (every `sr-only` text): without it they were placed against the page and stretched
          the body into a second scrollbar. `min-h-0` keeps the flex child inside the window. */}
      <main className="relative flex min-h-0 flex-1 flex-col overflow-auto px-6 py-5">
        {build !== null && !build.codeSigned && build.packaged && hostPlatform() !== 'win32' ? <UnsignedBuildNotice /> : null}

        {/* Above the no-CLI branch on purpose: a malformed settings file is one reason the
            search found nothing, and the user needs both facts on the same screen. */}
        <EnvironmentBanner environment={environment} busy={busy} />

        {screen === 'tabs' ? <UpdateBanner environment={environment} checkNonce={updateNonce} /> : null}

        {screen === 'loading' ? (
          <Loading what={t('shell.loading.firstRun')} />
        ) : screen === 'load-error' ? (
          <Alert ref={loadErrorRef} tabIndex={-1} variant="destructive" className="outline-hidden">
            <CircleAlert />
            <AlertTitle>{t('shell.app.loadErrorTitle')}</AlertTitle>
            <AlertDescription>
              <p>{t('shell.ipc.unreachable', { error: loadError ?? '' })}</p>
              <Button variant="outline" size="sm" onClick={() => void load()}>
                {t('shell.common.tryAgain')}
              </Button>
            </AlertDescription>
          </Alert>
        ) : screen === 'onboarding' ? (
          <Onboarding
            cliFound={resolution !== null && resolution.found}
            onRetry={() => void load()}
            onFinished={() => void finishOnboarding()}
          />
        ) : screen === 'no-cli' ? (
          <NoCli resolution={resolution} onRetry={() => void load()} />
        ) : (
          <>
            <HandshakeBanner handshake={handshake} />
            <Tabs value={tab} onValueChange={setTab} className="flex flex-1 flex-col">
              {tab === 'board' ? null : (
                <TabsList>
                  <TabsTrigger value="projects">{t('shell.tab.projects')}</TabsTrigger>
                  <TabsTrigger value="board">{t('shell.tab.board')}</TabsTrigger>
                  <TabsTrigger value="runs">{t('runs.tab.label')}</TabsTrigger>
                  <TabsTrigger value="integrations">{t('shell.tab.integrations')}</TabsTrigger>
                  <TabsTrigger value="plugins">{t('shell.tab.plugins')}</TabsTrigger>
                </TabsList>
              )}
              {/* Kept mounted while another tab is shown: the project settings screen lives
                  inside this tab, and unmounting it would silently drop unsaved edits. */}
              <TabsContent value="projects" forceMount className="pt-4 data-[state=inactive]:hidden">
                <ErrorBoundary label={t('shell.screen.projects')} resetKey={tab}>
                  <Projects
                    environment={environment}
                    active={tab === 'projects'}
                    openRequest={openRequest}
                    onOpenIntegrations={() => setTab('integrations')}
                    integrationsNonce={integrationsNonce}
                  />
                </ErrorBoundary>
              </TabsContent>
              {/* Kept mounted so the live feed keeps streaming; leaving the tab still returns
                  it to the overview (see `Board`). */}
              <TabsContent
                value="board"
                forceMount
                aria-label={t('shell.tab.board')}
                className="pt-4 data-[state=active]:flex data-[state=active]:flex-1 data-[state=active]:flex-col data-[state=inactive]:hidden"
              >
                <Board
                  active={tab === 'board'}
                  backTo={tabLabel(t, previousTab ?? 'projects')}
                  onBack={() => setTab(previousTab !== null && previousTab !== 'board' ? previousTab : 'projects')}
                />
              </TabsContent>
              {/* Catalog, Global Skills and Settings have no trigger in the strip: the header
                  menu selects them through the same `tab` state. Each panel is
                  named here, since Radix would label it by a trigger that does not exist. */}
              <TabsContent value="catalog" aria-label={t('shell.tab.catalog')} className="pt-4">
                <ErrorBoundary label={t('shell.screen.catalog')}>
                  <Suspense fallback={<LoadingScreen what={t('shell.loading.catalog')} />}>
                    <Catalog />
                  </Suspense>
                </ErrorBoundary>
              </TabsContent>
              <TabsContent value="skills" aria-label={t('shell.tab.skills')} className="pt-4">
                <ErrorBoundary label={t('shell.screen.skills')}>
                  <Suspense fallback={<LoadingScreen what={t('shell.loading.skills')} />}>
                    <Skills environment={environment} />
                  </Suspense>
                </ErrorBoundary>
              </TabsContent>
              <TabsContent value="settings" aria-label={t('shell.tab.settings')} className="pt-4">
                <ErrorBoundary label={t('shell.screen.settings')}>
                  <Settings />
                </ErrorBoundary>
              </TabsContent>
              {/* Kept mounted: a run's detail and the history filters stay as they were while another tab is shown. */}
              <TabsContent value="runs" forceMount className="pt-4 data-[state=inactive]:hidden">
                <ErrorBoundary label={t('runs.tab.label')}>
                  <RunsScreen active={tab === 'runs'} />
                </ErrorBoundary>
              </TabsContent>
              {/* Kept mounted: a typed token or an edited account field is a draft. */}
              <TabsContent value="integrations" forceMount className="pt-4 data-[state=inactive]:hidden">
                <ErrorBoundary label={t('shell.screen.integrations')}>
                  <Integrations environment={environment} active={tab === 'integrations'} onAccountChanged={onAccountChanged} />
                </ErrorBoundary>
              </TabsContent>
              <TabsContent value="plugins" forceMount className="pt-4 data-[state=inactive]:hidden">
                <ErrorBoundary label={t('shell.screen.plugins')}>
                  {pluginsVisited.current ? <GlobalPlugins environment={environment} active={tab === 'plugins'} /> : null}
                </ErrorBoundary>
              </TabsContent>
            </Tabs>
          </>
        )}
      </main>
      <RunLiveRegion />
      {screen === 'tabs' ? <RunDock floatingPill={tab === 'board'} /> : null}
      {screen === 'tabs' && tab === 'board' ? <RunSegment floating /> : null}
      {screen === 'tabs' && tab === 'board' ? null : (
        <StatusBar
          build={build}
          resolution={resolution}
          busy={busy}
          onRetry={() => void load()}
          hideHarness={screen === 'onboarding'}
        />
      )}
    </div>
  );

  return (
    // ADR-0029, as amended: accounts are mandatory, and the app shows nothing of itself until
    // the account is signed in and entitled, whatever the CLI's `gate_mode`. The provider asks
    // the CLI (`auth check`) once a CLI is known to exist; with none there is no account to ask
    // about, and the "no CLI" screen stays reachable.
    <AccountProvider enabled={cliFound}>
      <ShellInfoProvider build={build} resolution={resolution}>
        <CloseProfileWhenLocked onLocked={closeProfile} />
        <AccountGate enabled={cliFound}>
          {/* Inside the gate and behind a found CLI: nothing of the run center mounts, or asks the CLI anything, before the account is let through. */}
          <RunsGate enabled={cliFound} place={placeOfTab(tab)} onNavigate={(place) => setTab(tabOfPlace(place))} onOpenProject={openProjectFromRuns}>
            <RecheckOnEntitled refused={listRefused} recheck={recheckProjects} />
            {frame}
            {profileShown ? (
              <ProfilePage backTo={tabLabel(t, tab)} onBack={closeProfile} group={profileGroup} />
            ) : null}
            {/* Write results land here, outside every layout — see `toasts.tsx`. */}
            <RunsToaster />
          </RunsGate>
        </AccountGate>
        {/* The sign-in and blocked screens have no run center, so they get the plain toaster. */}
        <GateToaster cliFound={cliFound} />
      </ShellInfoProvider>
    </AccountProvider>
  );
}

/** The run center exists only once there is a CLI to ask; without one its consumers take their inert fallback. */
function RunsGate({ enabled, children, ...props }: { enabled: boolean; children: ReactNode } & ComponentProps<typeof RunsProvider>) {
  return enabled ? <RunsProvider {...props}>{children}</RunsProvider> : <>{children}</>;
}

/** The toaster for the screens the gate shows instead of the app; the entitled app has `RunsToaster`. */
function GateToaster({ cliFound }: { cliFound: boolean }) {
  const { view } = useAccount();
  return !cliFound || view.kind === 'entitled' ? null : <Toaster position="bottom-right" richColors />;
}

/** Children only for an entitled account: notification text and the account button never show before that. */
function Unlocked({ children }: { children: ReactNode }) {
  const { view } = useAccount();
  return view.kind === 'entitled' ? <>{children}</> : null;
}

/** The Account page does not outlive the gate: a sign-out, a deletion or a lock lands on the tabs next time. */
function CloseProfileWhenLocked({ onLocked }: { onLocked: () => void }) {
  const { view } = useAccount();
  useEffect(() => {
    if (view.kind !== 'entitled') onLocked();
  }, [view.kind, onLocked]);
  return null;
}

/** Mounts when the gate lets the app through: asks again for a project list the CLI refused before sign-in. */
function RecheckOnEntitled({ refused, recheck }: { refused: { current: boolean }; recheck: () => Promise<void> }) {
  useEffect(() => {
    if (!refused.current) return;
    refused.current = false;
    void recheck();
  }, [refused, recheck]);
  return null;
}

function tabLabel(t: Translate, tab: string): string {
  switch (tab) {
    case 'board':
      return t('shell.tab.board');
    case 'runs':
      return t('runs.tab.label');
    case 'integrations':
      return t('shell.tab.integrations');
    case 'plugins':
      return t('shell.tab.plugins');
    case 'catalog':
      return t('shell.tab.catalog');
    case 'skills':
      return t('shell.tab.skills');
    case 'settings':
      return t('shell.tab.settings');
    default:
      return t('shell.tab.projects');
  }
}

/** The header menu: the three tabbed screens, which the Board has no strip for, then the screens that have no tab. */
function menuItems(t: Translate, settingsShown: boolean): NavMenuItem[] {
  return [
    { value: 'projects', label: t('shell.tab.projects'), tab: true },
    { value: 'board', label: t('shell.tab.board'), tab: true },
    { value: 'runs', label: t('runs.tab.label'), tab: true },
    { value: 'integrations', label: t('shell.tab.integrations'), tab: true },
    { value: 'plugins', label: t('shell.tab.plugins'), tab: true },
    { value: 'catalog', label: t('shell.tab.catalog') },
    { value: 'skills', label: t('shell.tab.skills') },
    // Only while the launch lock is off: the screen holds nothing else yet (S12).
    ...(settingsShown ? [{ value: 'settings', label: t('shell.tab.settings') }] : []),
  ];
}


/**
 * The status bar fixed to the bottom of every screen: this app's version and the harness's,
 * or why the harness version is not known yet.
 */
function StatusBar({
  build,
  resolution,
  busy,
  onRetry,
  hideHarness,
}: {
  build: BuildInfo | null;
  resolution: CliResolution | null;
  busy: boolean;
  onRetry: () => void;
  hideHarness: boolean;
}) {
  return (
    // A top-level <footer>, outside any sectioning element, so it is the page's `contentinfo`.
    <footer className="flex shrink-0 items-center gap-4 border-t bg-card/60 px-6 py-1.5">
      {build !== null ? <AppVersion version={build.appVersion} /> : null}
      <CliLine resolution={resolution} busy={busy} onRetry={onRetry} hideHarness={hideHarness} />
      <RunSegment />
    </footer>
  );
}

/**
 * This app's own version, beside the harness's — two different things, both named so the
 * status bar never shows a bare number. A pre-release (see `isPrerelease`) carries a "beta"
 * badge: the build is for testing, and the badge goes away on its own at the first
 * stable version.
 */
function AppVersion({ version }: { version: string }) {
  const t = useT();
  return (
    <span className="flex items-center gap-1.5 text-xs text-muted-foreground">
      {t('shell.status.app', { version })}
      {isPrerelease(version) ? (
        <Hint content={t('shell.status.betaHint')}>
          <Badge className="bg-warning text-warning-foreground">
            {t('shell.status.beta')}
          </Badge>
        </Hint>
      ) : null}
    </span>
  );
}

function CliLine({
  resolution,
  busy,
  onRetry,
  hideHarness,
  interactive = true,
}: {
  resolution: CliResolution | null;
  busy: boolean;
  onRetry: () => void;
  /** The first run shows no harness version: an internal version number means nothing there (ADR-0030 section 3). */
  hideHarness: boolean;
  /** False inside a menu, where a button could not be reached by keyboard: the retry is left out. */
  interactive?: boolean;
}) {
  const t = useT();
  if (busy || resolution === null) {
    return <span className="text-xs text-muted-foreground">{t('shell.status.looking')}</span>;
  }
  if (!resolution.found) {
    return (
      <span className="flex items-center gap-2 text-xs text-destructive">
        <CircleAlert className="size-3.5" aria-hidden="true" />
        {t('shell.status.noCli')}
        {interactive ? (
          <Button variant="link" size="sm" className="h-auto p-0 text-xs" onClick={onRetry}>
            {t('shell.common.lookAgain')}
          </Button>
        ) : null}
      </span>
    );
  }
  if (hideHarness) return null;
  return (
    <span className="text-xs text-muted-foreground">
      {t('shell.status.harness', { version: resolution.cli.storeVersion ?? t('shell.status.notInstalled') })}
    </span>
  );
}

/**
 * The app's own preconditions, when one of them is not met.
 *
 * Both states here used to be invisible. The declaration write was caught with a comment
 * claiming "the UI can see it" — no field of any view model carried it, so a failed write
 * meant every call ran undeclared and the one mutating command ran **ungated**. And
 * `readSettings` returns a `problem` documented as "Reported, never silently ignored" that
 * nothing read, so a malformed `settings.json` produced the no-CLI screen with no
 * explanation of why the path the user had set was ignored.
 *
 * Renders nothing when both are fine: a banner that is always there is one nobody reads.
 */
function EnvironmentBanner({ environment, busy }: { environment: EnvironmentReport | null; busy: boolean }) {
  const t = useT();
  if (environment === null) return null;
  const declarationFailed = environment.declaration.state === 'failed';
  const settingsProblem = environment.settings.problem;
  if (!declarationFailed && settingsProblem === null) return null;

  return (
    <Alert variant="destructive" className="mb-4">
      <ShieldAlert />
      <AlertTitle>
        {declarationFailed && settingsProblem !== null
          ? t('shell.env.titleBoth')
          : declarationFailed
            ? t('shell.env.titleDeclaration')
            : t('shell.env.titleSettings')}
      </AlertTitle>
      <AlertDescription>
        {environment.declaration.state === 'failed' ? (
          <>
            <p>
              <Slot
                text={t('shell.env.declFailed')}
                slots={{
                  path: <code className="font-mono">{environment.declaration.path}</code>,
                  detail: environment.declaration.detail,
                }}
              />
            </p>
            <p>
              {t('shell.env.gateExplain')}{' '}
              {environment.withheld.length > 0
                ? t('shell.env.refusing', {
                    commands: environment.withheld.map((entry) => `\`devteam ${entry.command}\``).join(', '),
                  })
                : null}
            </p>
          </>
        ) : null}
        {settingsProblem !== null ? (
          <p>
            <Slot
              text={t('shell.env.settingsProblem')}
              slots={{
                path: <code className="font-mono">{environment.settings.path}</code>,
                problem: settingsProblem,
                without: <em>{t('shell.env.without')}</em>,
                cliPath: <code className="font-mono">cliPath</code>,
              }}
            />
          </p>
        ) : null}
        {busy ? null : (
          <p className="text-muted-foreground">
            <Slot
              text={t('shell.env.workingDir')}
              slots={{ dir: <code className="font-mono">{environment.workingDirectory}</code> }}
            />
          </p>
        )}
      </AlertDescription>
    </Alert>
  );
}

function NoCli({ resolution, onRetry }: { resolution: CliResolution | null; onRetry: () => void }) {
  const t = useT();
  const rejected = resolution !== null && !resolution.found ? resolution.rejected : [];
  const remedy = resolution !== null && !resolution.found ? resolution.remedy : [];
  const searched = resolution !== null && !resolution.found ? resolution.searchedCount : 0;
  const bySource = resolution !== null && !resolution.found ? resolution.searchedBySource : [];

  return (
    <div className="space-y-6">
      {/* Above the alert, not inside it: a brand lockup in a destructive red box reads as
          marketing at the moment the user wants a problem solved. This is the one surface
          with the vertical room the horizontal composition needs — the brand guide warns
          against the slogan at sizes that hurt its legibility, which is why the header
          carries the symbol alone instead. The dark variant is the guide's *negativa*
          (letters to white, orange kept) rather than the mono white, chosen by
          prefers-color-scheme because the app follows the OS and has no theme toggle.
          `alt=""` because the header already names the app; two labels read twice. */}
      <picture>
        <source srcSet={lockupDark} media="(prefers-color-scheme: dark)" />
        <img src={lockupLight} alt="" aria-hidden="true" className="h-20 w-auto" />
      </picture>
      <Alert variant="destructive">
        <CircleAlert />
        <AlertTitle>{t('shell.noCli.title')}</AlertTitle>
        <AlertDescription>
          <p>
            <Slot text={t('shell.noCli.intro')} slots={{ devteam: <code className="font-mono">devteam</code> }} />{' '}
            {t(searched === 1 ? 'shell.noCli.checkedOne' : 'shell.noCli.checkedMany', { count: searched })}
            {bySource.length > 0 ? ':' : '.'}
          </p>
          {bySource.length > 0 ? (
            <ul className="list-inside list-disc font-mono text-xs">
              {bySource.map((entry) => (
                <li key={entry.source}>
                  {entry.label}: {entry.count}
                </li>
              ))}
            </ul>
          ) : null}
          {rejected.length > 0 ? (
            <ul className="list-inside list-disc font-mono text-xs">
              {rejected.map((entry) => (
                <li key={entry.path}>
                  {entry.path} — {entry.reason}
                </li>
              ))}
            </ul>
          ) : null}
          <ul className="list-inside list-disc">
            {remedy.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
          <div className="flex flex-wrap items-center gap-2">
            {hostPlatform() === 'win32' || hostPlatform() === 'darwin' ? <InstallCliButton onInstalled={onRetry} /> : null}
            <Button variant="outline" size="sm" onClick={onRetry}>
              {t('shell.common.lookAgain')}
            </Button>
          </div>
        </AlertDescription>
      </Alert>
    </div>
  );
}

/**
 * The handshake verdict, in plain language.
 *
 * Shown on every screen, not hidden behind a settings pane: ADR-0011's rule is that an
 * app which does not understand the store "degrades to read-only and says so", and a
 * verdict the user has to go looking for is not one the app said.
 */
function HandshakeBanner({ handshake }: { handshake: OperationResult<HandshakeView> | null }) {
  const t = useT();
  if (handshake === null) return null;
  if (!handshake.ok) {
    return (
      <Alert variant="destructive" className="mb-4">
        <CircleAlert />
        <AlertTitle>{t('shell.handshake.failedTitle')}</AlertTitle>
        <AlertDescription>
          <p>{handshake.message}</p>
          <p className="text-muted-foreground">{t('shell.handshake.failedHint')}</p>
        </AlertDescription>
      </Alert>
    );
  }

  const view = handshake.data;

  if (view.state === 'unknown') {
    return (
      <Alert variant="destructive" className="mb-4">
        <CircleAlert />
        <AlertTitle>{t('shell.handshake.unknownTitle')}</AlertTitle>
        <AlertDescription>
          <p>{view.summary}</p>
          <p className="text-muted-foreground">{view.detail}</p>
        </AlertDescription>
      </Alert>
    );
  }

  if (!view.mayWrite) {
    // `view.summary` already names every unsupported shape with both versions — see
    // `declaration.ts`'s `interpret()` — so this used to rebuild the identical list a
    // second time underneath it. One rendering of the same facts, not a scan-then-read
    // pair: the summary sentence is already parenthetical and per-shape.
    return (
      <Alert variant="destructive" className="mb-4">
        <Lock />
        <AlertTitle>{t('shell.handshake.readOnlyTitle')}</AlertTitle>
        <AlertDescription>
          <p>{view.summary}</p>
          <p className="text-muted-foreground">{t('shell.handshake.readOnlyBody')}</p>
          <DownloadAppButton />
        </AlertDescription>
      </Alert>
    );
  }

  // Compatible: nothing to say. Only a problem earns a banner.
  return null;
}

function DownloadAppButton() {
  const t = useT();
  const [failed, setFailed] = useState(false);
  function open() {
    setFailed(false);
    window.devteam.openReleasesPage().catch(() => setFailed(true));
  }
  return (
    <>
      <Button variant="outline" size="sm" className="mt-1" onClick={open}>
        <ExternalLink aria-hidden="true" />
        {t('shell.handshake.downloadApp')}
      </Button>
      {failed ? <p role="status">{t('shell.handshake.downloadAppFailed')}</p> : null}
    </>
  );
}

/** Read at render time, not module load, so a test can set the platform per case. */
function hostPlatform() {
  return hostPlatformFrom(typeof navigator === 'undefined' ? undefined : navigator.platform);
}

/**
 * The unsigned-build warning stays on macOS, where signing also affects app behavior such as
 * native notifications and login-item registration. The text sits in one `<p>` because
 * `AlertDescription` is a grid — loose text and `<code>` siblings each became a row of their own.
 */
function UnsignedBuildNotice() {
  const t = useT();
  return (
    <Alert variant="destructive" className="mb-4">
      <ShieldAlert />
      <AlertTitle>{t('shell.unsigned.macTitle')}</AlertTitle>
      <AlertDescription>
        <p>
          <Slot
            text={t('shell.unsigned.macBody')}
            slots={{
              codesign: <code className="font-mono">codesign</code>,
              notarytool: <code className="font-mono">notarytool</code>,
              file: <code className="font-mono">.dmg</code>,
            }}
          />
        </p>
      </AlertDescription>
    </Alert>
  );
}
