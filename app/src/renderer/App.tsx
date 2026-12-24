import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react';
import { CircleAlert, ExternalLink, Lock, ShieldAlert } from 'lucide-react';

import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import { Slot } from './git/Slot.js';
import { useT } from './i18n/LanguageProvider.js';
import { Toaster } from '@/components/ui/sonner';
import { StatusBar } from './navigation/StatusBar.js';
import { useWorkspace, WorkspaceProvider } from './navigation/WorkspaceProvider.js';
import { WorkspaceRuns, WorkspaceShell, type ProjectRequest } from './navigation/WorkspaceShell.js';
import { RunDock, RunLiveRegion, RunsToaster } from './runs/RunSurface.js';
import { UpdateBanner } from './UpdateBanner.js';
import { AccountGate } from './account/AccountGate.js';
import { AccountProvider, useAccount } from './account/AccountContext.js';
import { ShellInfoProvider } from './account/ShellInfo.js';
import { Loading } from './Problem.js';
import { InstallCliButton } from './InstallCliButton.js';
import { Onboarding } from './onboarding/Onboarding.js';
import { shouldRun } from './onboarding/steps.js';
import { hostPlatformFrom } from '../shared/directoryPaths.js';
// From derived/, never from the brand source beside it: Vite emits whatever it is handed,
// and the 2400px source put 224 kB of bundle into a 20px image. Regenerate with
// `bash build/make-icon.sh`. Imported rather than referenced from `public/` so a missing
// asset is a build error — over `file://` a wrong path is a silent 404.
import wordmarkLight from './logo/derived/wordmark-light-720.png';
import wordmarkDark from './logo/derived/wordmark-dark-720.png';
import lockupLight from './logo/derived/horizontal-light-720.png';
import lockupDark from './logo/derived/horizontal-dark-720.png';
import type {
  AppIntent,
  BuildInfo,
  CliResolution,
  EnvironmentReport,
  HandshakeView,
  OperationResult,
} from '../shared/api.js';

/**
 * The shell: which CLI was resolved, what the compatibility handshake said, and the
 * screens.
 *
 * A signed-in window draws the workspace navigation (ADR-0124); the other screens keep a plain
 * header. The versions — this app's and the harness's, which Projects compares against — and
 * whether a CLI was found at all sit in the status bar at the bottom. "Which `devteam` is this?" —
 * path, source, contract, write actions — is answered in full in the platform's native
 * About window (ADR-0011) — see `main/about.ts`.
 */
export function App() {
  const t = useT();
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
  // A project a notification, the bell or a run link asked for, until the workspace takes it.
  const [projectRequest, setProjectRequest] = useState<ProjectRequest | null>(null);
  const projectRequests = useRef(0);
  const takeProjectRequest = useCallback(() => setProjectRequest(null), []);
  // Bumped by a click on `update.available` (ADR-0078): the update banner checks again and takes focus.
  const [updateNonce, setUpdateNonce] = useState(0);

  async function finishOnboarding() {
    try {
      await window.devteam.completeOnboarding();
    } catch {
      // The flag is a convenience; the tabs open either way.
    }
    setOnboardingDone(true);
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
    projectRequests.current += 1;
    setProjectRequest({ projectId, healthCheck, nonce: projectRequests.current });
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

  const cliFound = !busy && resolution !== null && resolution.found;

  const notices = (
    <>
      {build !== null && !build.codeSigned && build.packaged && hostPlatform() !== 'win32' ? <UnsignedBuildNotice /> : null}

      {/* Above the no-CLI branch on purpose: a malformed settings file is one reason the
          search found nothing, and the user needs both facts on the same screen. */}
      <EnvironmentBanner environment={environment} busy={busy} />
    </>
  );

  // The header of the screens that have no navigation: the signed-in ones draw their own.
  const entry = (
    <>
      <header className="app-drag border-b bg-card/60 px-6 pt-8 pb-4">
        <div className="no-drag flex flex-wrap items-center gap-x-3 gap-y-1">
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
        </div>
      </header>

      {/* `relative` makes this the containing block of anything absolutely positioned inside
          (every `sr-only` text): without it they were placed against the page and stretched
          the body into a second scrollbar. `min-h-0` keeps the flex child inside the window. */}
      <main className="relative flex min-h-0 flex-1 flex-col overflow-auto px-6 py-5">
        {notices}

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
        ) : (
          <NoCli resolution={resolution} onRetry={() => void load()} />
        )}
      </main>
    </>
  );

  const frame = (
    <div className="flex h-full flex-col">
      {screen === 'tabs' ? (
        <WorkspaceShell
          environment={environment}
          banners={
            <>
              {notices}
              <UpdateBanner environment={environment} checkNonce={updateNonce} />
              <HandshakeBanner handshake={handshake} />
            </>
          }
          request={projectRequest}
          onRequestTaken={takeProjectRequest}
          onOpenProject={openProject}
          onIntent={openIntent}
        />
      ) : (
        entry
      )}
      <RunLiveRegion />
      {screen === 'tabs' ? <RunDock /> : null}
      <StatusBar
        build={build}
        resolution={resolution}
        busy={busy}
        onRetry={() => void load()}
        hideHarness={screen === 'onboarding'}
      />
    </div>
  );

  return (
    // ADR-0029, as amended: accounts are mandatory, and the app shows nothing of itself until
    // the account is signed in and entitled, whatever the CLI's `gate_mode`. The provider asks
    // the CLI (`auth check`) once a CLI is known to exist; with none there is no account to ask
    // about, and the "no CLI" screen stays reachable.
    <AccountProvider enabled={cliFound}>
      <ShellInfoProvider build={build} resolution={resolution}>
        {/* Above the gate, so the open tabs outlive a lock or a reload. */}
        <WorkspaceProvider>
          <LeaveAccountWhenLocked />
          <AccountGate enabled={cliFound}>
            {/* Inside the gate and behind a found CLI: nothing of the run center mounts, or asks the CLI anything, before the account is let through. */}
            <RunsGate enabled={cliFound} onOpenProject={openProject}>
              <RecheckOnEntitled refused={listRefused} recheck={recheckProjects} />
              {frame}
              {/* Write results land here, outside every layout — see `toasts.tsx`. */}
              <RunsToaster />
            </RunsGate>
          </AccountGate>
        </WorkspaceProvider>
        {/* The sign-in and blocked screens have no run center, so they get the plain toaster. */}
        <GateToaster cliFound={cliFound} />
      </ShellInfoProvider>
    </AccountProvider>
  );
}

/** The run center exists only once there is a CLI to ask; without one its consumers take their inert fallback. */
function RunsGate({ enabled, onOpenProject, children }: { enabled: boolean; onOpenProject: (projectId: string) => void; children: ReactNode }) {
  return enabled ? <WorkspaceRuns onOpenProject={onOpenProject}>{children}</WorkspaceRuns> : <>{children}</>;
}

/** The toaster for the screens the gate shows instead of the app; the entitled app has `RunsToaster`. */
function GateToaster({ cliFound }: { cliFound: boolean }) {
  const { view } = useAccount();
  return !cliFound || view.kind === 'entitled' ? null : <Toaster position="bottom-right" richColors />;
}

/** The Account section does not outlive the gate: a sign-out, a deletion or a lock lands elsewhere next time. */
function LeaveAccountWhenLocked() {
  const { view } = useAccount();
  const { leaveAccount } = useWorkspace();
  // A check still pending, or one that failed before the app ever opened, locked nothing: leaving
  // then would drop a restored Account section on every start.
  const wasEntitled = useRef(false);
  useEffect(() => {
    if (view.kind === 'entitled') wasEntitled.current = true;
    else if (view.kind === 'blocked' || (view.kind === 'unknown' && wasEntitled.current)) leaveAccount();
  }, [view.kind, leaveAccount]);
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
