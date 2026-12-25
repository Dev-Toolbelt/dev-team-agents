/**
 * The navigation around every signed-in screen (ADR-0124): the sidebar, the tab strip and the pages
 * of the tabs. It guards closing and switching, closes the tabs of unbound projects and routes what
 * a notification asked for.
 */
import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react';

import { useAccount } from '../account/AccountContext.js';
import { BoardFeedProvider } from '../boardFeed.js';
import { useT } from '../i18n/LanguageProvider.js';
import { MAIN_AREA_CLASS } from '../mainAreaClass.js';
import { NotificationBell } from '../NotificationBell.js';
import { RunsProvider, useRuns } from '../runs/RunsProvider.js';
import { ProjectHealthChecks } from '../screens/ProjectHealthCheck.js';
import type { ProjectsCommand } from '../screens/Projects.js';
import type { WorkspaceStatus } from '../screens/ProjectWorkspace.js';
import { toastInfo } from '../toasts.js';
import type { AppIntent, EnvironmentReport } from '../../shared/api.js';
import { hostPlatformFrom } from '../../shared/directoryPaths.js';
import type { NavigationTab, SectionId } from '../../shared/navigationState.js';
import { LeaveTabDialog, type LeaveRequest } from './LeaveTabDialog.js';
import { ProjectMenu } from './ProjectMenu.js';
import { useProjectEntries } from './ProjectPicker.js';
import { ProjectsDirectoryProvider, useProjectsDirectory, useUnnamedProject } from './ProjectsDirectory.js';
import { ProjectSwitcher } from './ProjectSwitcher.js';
import { Sidebar } from './Sidebar.js';
import { stripTabId, TabStrip } from './TabStrip.js';
import { useSidebarCollapse } from './useSidebarCollapse.js';
import { useTabShortcuts } from './useTabShortcuts.js';
import { useWorkspace } from './WorkspaceProvider.js';
import { AllProjectsTab, ProjectTab, workspacePanelId, type WorkspaceShared } from './WorkspaceTab.js';
import { activeTab } from './workspaceTabs.js';

/** A notification, the tray or the bell asked for a project. A new `nonce` asks again. */
export interface ProjectRequest {
  readonly projectId: string;
  readonly healthCheck: boolean;
  readonly nonce: number;
}

export interface WorkspaceShellProps {
  readonly environment: EnvironmentReport | null;
  /** Drawn above the page on every section. */
  readonly banners?: ReactNode;
  readonly request: ProjectRequest | null;
  readonly onRequestTaken: () => void;
  readonly onOpenProject: (projectId: string) => void;
  readonly onIntent: (intent: AppIntent) => void;
}

/** The run center wired to the workspace: a run's "place" is the tab and section on show. */
export function WorkspaceRuns({ onOpenProject, children }: { onOpenProject: (projectId: string) => void; children: ReactNode }) {
  const workspace = useWorkspace();
  const { state } = workspace;
  return (
    <RunsProvider
      place={{ tabId: state.activeTabId, section: activeTab(state)?.section ?? state.allProjectsSection }}
      onNavigate={(place) => {
        workspace.focus(place.tabId);
        workspace.setSection(place.tabId, place.section);
      }}
      onOpenProject={onOpenProject}
    >
      {children}
    </RunsProvider>
  );
}

export function WorkspaceShell(props: WorkspaceShellProps) {
  return (
    <ProjectsDirectoryProvider>
      <BoardFeedProvider>
        <ProjectHealthChecks>
          <Shell {...props} />
        </ProjectHealthChecks>
      </BoardFeedProvider>
    </ProjectsDirectoryProvider>
  );
}

const modalOpen = () => document.querySelector('[data-slot="dialog-content"]') !== null;

type Guard =
  | { readonly kind: 'close'; readonly tabId: string }
  | { readonly kind: 'switch'; readonly tabId: string; readonly projectId: string };

function Shell({ environment, banners, request, onRequestTaken, onOpenProject, onIntent }: WorkspaceShellProps) {
  const t = useT();
  const workspace = useWorkspace();
  const runs = useRuns();
  const directory = useProjectsDirectory();
  const entries = useProjectEntries();
  const { view } = useAccount();
  const { state } = workspace;
  const tab = activeTab(state);
  const section: SectionId = tab?.section ?? state.allProjectsSection;
  const onMac = hostPlatformFrom(typeof navigator === 'undefined' ? undefined : navigator.platform) === 'darwin';

  const [statuses, setStatuses] = useState<Readonly<Record<string, WorkspaceStatus>>>({});
  const onStatusChange = useCallback((tabId: string, status: WorkspaceStatus) => setStatuses((each) => ({ ...each, [tabId]: status })), []);
  const forgetStatus = (tabId: string) => setStatuses((each) => Object.fromEntries(Object.entries(each).filter(([id]) => id !== tabId)));
  const needsAsking = (tabId: string) => {
    const status = statuses[tabId];
    return status !== undefined && (status.unsavedTotal > 0 || status.runningTotal > 0);
  };

  // A tab's page mounts the first time the tab is on show, and goes when the tab does.
  const [visited, setVisited] = useState<ReadonlySet<string | null>>(() => new Set([state.activeTabId]));
  if (!visited.has(state.activeTabId)) setVisited(new Set(visited).add(state.activeTabId));

  const [integrationsNonce, setIntegrationsNonce] = useState(0);
  const onIntegrationsChanged = useCallback(() => setIntegrationsNonce((n) => n + 1), []);
  const [accountGroup, setAccountGroup] = useState<string | undefined>(undefined);
  const [command, setCommand] = useState<ProjectsCommand | null>(null);
  const commandNonce = useRef(0);

  function showSection(next: SectionId) {
    setAccountGroup(undefined);
    workspace.setSection(workspace.read().activeTabId, next);
  }

  function openAccountPreferences() {
    setAccountGroup('account-prefs');
    workspace.setSection(workspace.read().activeTabId, 'account');
  }

  function openIntegrations() {
    workspace.focus(null);
    workspace.setSection(null, 'globalIntegrations');
  }

  function openOnProjects(kind: ProjectsCommand['kind']) {
    workspace.focus(null);
    workspace.setSection(null, 'projects');
    commandNonce.current += 1;
    setCommand({ kind, nonce: commandNonce.current });
  }

  // Focus follows a page that changed under it, when what held it is gone or hidden.
  const shownBefore = useRef(`${state.activeTabId}:${section}`);
  useEffect(() => {
    const shown = `${state.activeTabId}:${section}`;
    if (shownBefore.current === shown) return;
    shownBefore.current = shown;
    const focused = document.activeElement;
    if (focused === null || focused === document.body || focused.closest('[hidden]') !== null) {
      document.getElementById(workspacePanelId(state.activeTabId))?.focus();
    }
  }, [state.activeTabId, section]);

  function openFromProjects(projectId: string) {
    const tabId = workspace.openOrFocus(projectId);
    if (tabId !== null) requestAnimationFrame(() => document.getElementById(stripTabId(tabId))?.focus());
  }

  // ── closing and switching ──────────────────────────────────────────────────

  const [guard, setGuard] = useState<Guard | null>(null);
  const focusAfterGuard = useRef<(() => HTMLElement | null) | null>(null);
  const heldBeforeGuard = useRef<HTMLElement | null>(null);
  const switcher = useRef<HTMLDivElement>(null);
  const switcherButton = () => switcher.current?.querySelector('button') ?? null;

  function closeNow(tabId: string) {
    runs.dropTab(tabId);
    forgetStatus(tabId);
    workspace.close(tabId);
  }

  function switchNow(tabId: string, projectId: string) {
    runs.closeDetail(tabId);
    forgetStatus(tabId);
    workspace.retarget(tabId, projectId);
  }

  function requestClose(tabId: string) {
    if (!needsAsking(tabId)) {
      closeNow(tabId);
      return;
    }
    heldBeforeGuard.current = document.activeElement as HTMLElement | null;
    setGuard({ kind: 'close', tabId });
  }

  function pickProject(projectId: string) {
    if (tab === null) {
      workspace.openOrFocus(projectId);
      return;
    }
    if (projectId === tab.projectId) return;
    if (needsAsking(tab.id)) setGuard({ kind: 'switch', tabId: tab.id, projectId });
    else switchNow(tab.id, projectId);
  }

  function confirmGuard() {
    if (guard === null) return;
    setGuard(null);
    if (guard.kind === 'switch') {
      switchNow(guard.tabId, guard.projectId);
      focusAfterGuard.current = switcherButton;
      return;
    }
    const before = workspace.read();
    const index = before.tabs.findIndex((each) => each.id === guard.tabId);
    closeNow(guard.tabId);
    const after = workspace.read();
    const target = before.activeTabId === guard.tabId ? after.activeTabId : (after.tabs[index]?.id ?? after.tabs[index - 1]?.id ?? null);
    focusAfterGuard.current = () => document.getElementById(stripTabId(target));
  }

  function cancelGuard() {
    if (guard?.kind === 'switch') focusAfterGuard.current = switcherButton;
    else if (guard?.kind === 'close') {
      // The dialog has no trigger to give the focus back to.
      const held = heldBeforeGuard.current;
      focusAfterGuard.current = () =>
        held !== null && held !== document.body && held.isConnected ? held : document.getElementById(stripTabId(guard.tabId));
    }
    setGuard(null);
  }

  // ── keyboard shortcuts ─────────────────────────────────────────────────────

  const newTabButton = useRef<HTMLButtonElement>(null);
  useTabShortcuts({
    onNewTab: () => {
      // A second press must not toggle the open list shut.
      if (newTabButton.current?.getAttribute('aria-expanded') !== 'true') newTabButton.current?.click();
    },
    onCloseTab: () => {
      const { tabs, activeTabId } = workspace.read();
      if (activeTabId === null) return;
      // Focus on the tab itself moves to its neighbor before the tab goes; anywhere else it stays,
      // or follows the page.
      const onItsTab = document.getElementById(stripTabId(activeTabId))?.parentElement?.contains(document.activeElement) === true;
      if (onItsTab && !needsAsking(activeTabId)) {
        const index = tabs.findIndex((each) => each.id === activeTabId);
        document.getElementById(stripTabId(tabs[index + 1]?.id ?? tabs[index - 1]?.id ?? null))?.focus();
      }
      requestClose(activeTabId);
    },
    onStepTab: (step) => {
      const { tabs, activeTabId } = workspace.read();
      const ids = [null, ...tabs.map((each) => each.id)];
      workspace.focus(ids[(ids.indexOf(activeTabId) + step + ids.length) % ids.length] ?? null);
    },
  });

  const unnamed = useUnnamedProject();
  const nameOfTab = (each: NavigationTab) => entries.find((entry) => entry.id === each.projectId)?.name ?? directory.projectNames[each.projectId] ?? unnamed;
  const guarded = guard === null ? undefined : state.tabs.find((each) => each.id === guard.tabId);
  const leaveRequest: LeaveRequest | null =
    guard === null || guarded === undefined
      ? null
      : {
          kind: guard.kind,
          name: nameOfTab(guarded),
          unsaved: statuses[guard.tabId]?.unsavedTotal ?? 0,
          running: statuses[guard.tabId]?.runningTotal ?? 0,
        };

  // ── projects that are no longer bound ──────────────────────────────────────

  const knownNames = useRef(new Map<string, string>());
  useEffect(() => {
    const listed = directory.projects;
    if (listed === null) return;
    for (const each of listed) knownNames.current.set(each.project_id, directory.nameOf(each.path, each.project_id));
    const { closed, closedActive } = workspace.prune(new Set(listed.map((each) => each.project_id)));
    if (closed.length === 0) return;
    for (const each of closed) {
      runs.dropTab(each.id);
      forgetStatus(each.id);
    }
    const projectId = closed[0]!.projectId;
    const name = closed.every((each) => each.projectId === projectId)
      ? (directory.projectNames[projectId] ?? knownNames.current.get(projectId))
      : undefined;
    toastInfo(
      name === undefined
        ? t('nav.unbound.tabs', { count: closed.length })
        : t('nav.unbound.named', { count: closed.length, name }),
      'tabs-unbound',
    );
    if (closedActive) {
      requestAnimationFrame(() => {
        if (document.activeElement === document.body) document.getElementById(stripTabId(null))?.focus();
      });
    }
  }, [directory.projects, state.tabs.length]);

  // ── what a notification asked for ──────────────────────────────────────────

  const [waiting, setWaiting] = useState<ProjectRequest | null>(null);
  const [healthCheck, setHealthCheck] = useState<{ readonly projectId: string; readonly nonce: number } | null>(null);
  const askedAt = useRef<unknown>(null);
  useEffect(() => {
    if (request === null) return;
    askedAt.current = null;
    setWaiting(request);
    onRequestTaken();
  }, [request?.nonce]);

  const answer = directory.list.phase === 'done' ? directory.list.result : null;
  const [dialogsClosed, setDialogsClosed] = useState(0);
  useEffect(() => {
    if (waiting === null || answer === null) return;
    // A modal draws over whichever tab is on show, so changing tabs under one would put one
    // project's dialog over another: the request waits for it to close.
    if (modalOpen()) {
      const observer = new MutationObserver(() => {
        if (!modalOpen()) setDialogsClosed((each) => each + 1);
      });
      observer.observe(document.body, { childList: true, subtree: true });
      return () => observer.disconnect();
    }
    // A project bound since the list was read is looked for once more; a failed list closes nothing.
    if (answer.ok && !answer.data.projects.some((each) => each.project_id === waiting.projectId)) {
      if (askedAt.current === null) {
        askedAt.current = answer;
        directory.reload();
      } else if (askedAt.current !== answer) {
        setWaiting(null);
      }
      return;
    }
    setWaiting(null);
    const tabId = workspace.openOrFocus(waiting.projectId);
    if (tabId !== null && waiting.healthCheck) setHealthCheck({ projectId: waiting.projectId, nonce: waiting.nonce });
    else setHealthCheck(null);
    return undefined;
  }, [waiting, answer, dialogsClosed]);

  // ── layout ─────────────────────────────────────────────────────────────────

  const shared: WorkspaceShared = {
    environment,
    integrationsNonce,
    onIntegrationsChanged,
    onOpenIntegrations: openIntegrations,
    accountGroup,
    dialogOpen: guard !== null,
  };
  const record = tab === null ? undefined : directory.projects?.find((each) => each.project_id === tab.projectId);
  const unsavedTabIds = new Set(state.tabs.filter((each) => (statuses[each.id]?.unsavedTotal ?? 0) > 0).map((each) => each.id));
  const bell = useRef<HTMLDivElement>(null);
  const { collapsed, setCollapsed } = useSidebarCollapse(tab, state.sidebarCollapsed, workspace.setSidebarCollapsed);

  return (
    <div className="flex min-h-0 flex-1">
      <Sidebar
        scope={tab === null ? 'all' : 'project'}
        current={section}
        onSelect={showSection}
        collapsed={collapsed}
        onCollapsedChange={setCollapsed}
        windowButtons={onMac}
        {...(tab !== null ? { unsaved: statuses[tab.id]?.unsaved ?? {} } : {})}
        switcher={
          <div ref={switcher}>
            <ProjectSwitcher
              projectId={tab?.projectId ?? null}
              collapsed={collapsed}
              onPick={pickProject}
              onPickAll={() => workspace.focus(null)}
              onNewProject={() => openOnProjects('new')}
              onBindProject={() => openOnProjects('bind')}
              menu={
                record !== undefined ? (
                  <ProjectMenu
                    project={record}
                    environment={environment}
                    healthCheckNonce={healthCheck?.projectId === record.project_id ? healthCheck.nonce : 0}
                    onHealthCheckConsumed={() => setHealthCheck(null)}
                    returnFocusTo={() => bell.current?.querySelector('button') ?? null}
                  />
                ) : null
              }
            />
          </div>
        }
      />
      <div className="flex min-w-0 flex-1 flex-col">
        <TabStrip
          tabs={state.tabs}
          activeTabId={state.activeTabId}
          unsavedTabIds={unsavedTabIds}
          panelId={(tabId) => (visited.has(tabId) ? workspacePanelId(tabId) : undefined)}
          onSelect={workspace.focus}
          onClose={requestClose}
          onMove={workspace.move}
          onOpenProject={workspace.open}
          newTabRef={newTabButton}
          onNewProject={() => openOnProjects('new')}
          onBindProject={() => openOnProjects('bind')}
          // The window buttons reach past the collapsed sidebar.
          {...(onMac && collapsed ? { className: 'pl-5' } : {})}
          bell={
            view.kind === 'entitled' ? (
              <div ref={bell}>
                <NotificationBell onOpenProject={onOpenProject} onIntent={onIntent} onOpenSettings={openAccountPreferences} />
              </div>
            ) : undefined
          }
        />
        <main className={MAIN_AREA_CLASS}>
          {banners}
          {visited.has(null) ? (
            <AllProjectsTab
              active={tab === null}
              shared={shared}
              command={command}
              onCommandTaken={() => setCommand(null)}
              onOpenProject={openFromProjects}
            />
          ) : null}
          {state.tabs.map((each) =>
            visited.has(each.id) ? (
              <ProjectTab
                // Keyed by project: a tab that changes project starts over.
                key={`${each.id}:${each.projectId}`}
                tab={each}
                active={each.id === state.activeTabId}
                shared={shared}
                onStatusChange={onStatusChange}
              />
            ) : null,
          )}
        </main>
      </div>
      <LeaveTabDialog
        request={leaveRequest}
        onCancel={cancelGuard}
        onConfirm={confirmGuard}
        onCloseAutoFocus={(event) => {
          const target = focusAfterGuard.current;
          focusAfterGuard.current = null;
          if (target === null) return;
          event.preventDefault();
          target()?.focus();
        }}
      />
    </div>
  );
}
