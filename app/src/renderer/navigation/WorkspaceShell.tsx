/**
 * The navigation around every signed-in screen (ADR-0124): the sidebar, the tab strip and the pages
 * of the tabs. It guards closing and switching, closes the tabs of unbound projects and routes what
 * a notification asked for.
 */
import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react';

import { useAccount } from '../account/AccountContext.js';
import { BoardFeedProvider, useBoardFeed } from '../boardFeed.js';
import { useT } from '../i18n/LanguageProvider.js';
import { MAIN_AREA_CLASS } from '../mainAreaClass.js';
import { NotificationBell } from '../NotificationBell.js';
import { RunsProvider, useRuns } from '../runs/RunsProvider.js';
import { ProjectHealthChecks } from '../screens/ProjectHealthCheck.js';
import type { ProjectsCommand } from '../screens/Projects.js';
import { toastInfo } from '../toasts.js';
import type { AppIntent, EnvironmentReport } from '../../shared/api.js';
import { hostPlatformFrom } from '../../shared/directoryPaths.js';
import { isGlobalSection, isProjectSection, type NavigationTab, type SectionId } from '../../shared/navigationState.js';
import { LeaveTabDialog, type LeaveRequest } from './LeaveTabDialog.js';
import { ProjectMenu } from './ProjectMenu.js';
import { useProjectEntries } from './ProjectPicker.js';
import { ProjectsDirectoryProvider, useProjectsDirectory, useUnnamedProject } from './ProjectsDirectory.js';
import { ProjectSwitcher } from './ProjectSwitcher.js';
import { Sidebar } from './Sidebar.js';
import { stripTabId, TabStrip, type TaskTabInfo } from './TabStrip.js';
import { useSidebarCollapse } from './useSidebarCollapse.js';
import { useTabShortcuts } from './useTabShortcuts.js';
import { useWorkspace } from './WorkspaceProvider.js';
import { AllProjectsTab, ProjectTab, SectionTab, TaskTab, workspacePanelId, type TabStatus, type WorkspaceShared } from './WorkspaceTab.js';
import { sectionById } from './sections.js';
import { activeTab, otherTabs } from './workspaceTabs.js';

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
      place={{ tabId: state.activeTabId, section: activeTab(state)?.section ?? 'projects' }}
      taskTabs={{ open: workspace.openTask, setSection: workspace.setTaskSection, close: workspace.close }}
      onNavigate={(place) => {
        // An intake's or a run's own tab, whatever section it counts under.
        if (workspace.read().tabs.some((each) => each.id === place.tabId && 'task' in each && each.task === true)) {
          workspace.focus(place.tabId);
          return;
        }
        // A global section is found by its id, not by the tab the place was taken in.
        if (isGlobalSection(place.section)) {
          workspace.openSection(place.section, place.opening === true);
          return;
        }
        workspace.focus(place.tabId);
        if (place.tabId !== null) workspace.setSection(place.tabId, place.section);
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
  | { readonly kind: 'close' | 'reload' | 'closeOthers' | 'replace'; readonly tabId: string }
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
  const section: SectionId = tab?.section ?? 'projects';
  const { refresh: refreshBoard } = useBoardFeed();
  const onMac = hostPlatformFrom(typeof navigator === 'undefined' ? undefined : navigator.platform) === 'darwin';

  const [statuses, setStatuses] = useState<Readonly<Record<string, TabStatus>>>({});
  const onStatusChange = useCallback((tabId: string, status: TabStatus) => setStatuses((each) => ({ ...each, [tabId]: status })), []);
  const forgetStatus = (tabId: string) => setStatuses((each) => Object.fromEntries(Object.entries(each).filter(([id]) => id !== tabId)));
  const needsAsking = (tabId: string) => {
    const status = statuses[tabId];
    return status !== undefined && (status.unsavedTotal > 0 || status.runningTotal > 0);
  };

  // A run's tab holds nothing that closing it loses: what its intake reported goes with the intake.
  useEffect(() => {
    const stale = Object.keys(statuses).filter((id) => runs.pages[id]?.kind === 'run');
    stale.forEach(forgetStatus);
  }, [runs.pages, statuses]);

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
    const shown = activeTab(workspace.read());
    if (isGlobalSection(next)) {
      workspace.openSection(next, true);
    } else if (!isProjectSection(next)) workspace.focus(null);
    else if (shown !== null) workspace.setSection(shown.id, next);
  }

  function openAccountPreferences() {
    setAccountGroup('account-prefs');
    workspace.openSection('account');
  }

  function openIntegrations() {
    workspace.openSection('globalIntegrations');
  }

  function openOnProjects(kind: ProjectsCommand['kind']) {
    workspace.focus(null);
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
    forgetStatus(tabId);
    workspace.retarget(tabId, projectId);
  }

  function ask(next: Guard) {
    heldBeforeGuard.current = document.activeElement as HTMLElement | null;
    setGuard(next);
  }

  function requestClose(tabId: string) {
    if (needsAsking(tabId)) ask({ kind: 'close', tabId });
    else closeNow(tabId);
  }

  const [generations, setGenerations] = useState<Readonly<Record<string, number>>>({});

  /** Mounts the tab's sections again and reads the data they share again. */
  function reloadNow(tabId: string) {
    forgetStatus(tabId);
    setGenerations((each) => ({ ...each, [tabId]: (each[tabId] ?? 0) + 1 }));
    directory.reload();
    void refreshBoard();
  }

  function requestReload(tabId: string) {
    if (needsAsking(tabId)) ask({ kind: 'reload', tabId });
    else reloadNow(tabId);
  }

  function closeOthersNow(tabId: string) {
    for (const each of otherTabs(workspace.read(), tabId)) {
      runs.dropTab(each.id);
      forgetStatus(each.id);
    }
    workspace.closeOthers(tabId);
  }

  function requestCloseOthers(tabId: string) {
    if (otherTabs(workspace.read(), tabId).some((each) => needsAsking(each.id))) ask({ kind: 'closeOthers', tabId });
    else closeOthersNow(tabId);
  }

  function pickProject(projectId: string) {
    if (tab === null || tab.projectId === null) {
      workspace.openOrFocus(projectId);
      return;
    }
    if (projectId === tab.projectId) return;
    if (needsAsking(tab.id)) ask({ kind: 'switch', tabId: tab.id, projectId });
    else switchNow(tab.id, projectId);
  }

  function confirmGuard() {
    if (guard === null) return;
    setGuard(null);
    if (guard.kind === 'replace') {
      forgetStatus(guard.tabId);
      runs.confirmReplace();
      focusAfterGuard.current = () => document.getElementById(stripTabId(guard.tabId));
      return;
    }
    if (guard.kind === 'switch') {
      switchNow(guard.tabId, guard.projectId);
      focusAfterGuard.current = switcherButton;
      return;
    }
    if (guard.kind !== 'close') {
      if (guard.kind === 'reload') reloadNow(guard.tabId);
      else closeOthersNow(guard.tabId);
      focusAfterGuard.current = () => document.getElementById(stripTabId(guard.tabId));
      return;
    }
    const before = workspace.read();
    const index = before.tabs.findIndex((each) => each.id === guard.tabId);
    closeNow(guard.tabId);
    const after = workspace.read();
    const target = before.activeTabId === guard.tabId ? after.activeTabId : (after.tabs[index]?.id ?? after.tabs[index - 1]?.id ?? null);
    focusAfterGuard.current = () => document.getElementById(stripTabId(target));
  }

  // Run again reached an open intake that holds work. With another question on screen the request is
  // dropped and the form kept: swapping the dialog would put a different action under the pointer.
  useEffect(() => {
    const request = runs.replaceRequest;
    if (request === null) return;
    if (guard === null) ask({ kind: 'replace', tabId: request.tabId });
    else if (guard.kind !== 'replace' || guard.tabId !== request.tabId) runs.cancelReplace();
  }, [runs.replaceRequest]);

  // A start that resolved, or a queued run that took the tab, can leave the dialog with nothing to ask about.
  useEffect(() => {
    if (guard === null) return;
    const moot =
      guard.kind === 'replace'
        ? runs.replaceRequest?.tabId !== guard.tabId
        : guard.kind === 'close'
          ? !state.tabs.some((each) => each.id === guard.tabId) || !needsAsking(guard.tabId)
          : guard.kind === 'closeOthers' && !otherTabs(state, guard.tabId).some((each) => needsAsking(each.id));
    if (!moot) return;
    // The guarded tab if it is still there, else the one on show: both are in the strip.
    focusAfterGuard.current = () =>
      (guard.kind === 'replace' ? null : document.getElementById(stripTabId(guard.tabId))) ?? document.getElementById(stripTabId(workspace.read().activeTabId));
    setGuard(null);
  }, [guard, statuses, state.tabs, runs.replaceRequest]);

  function cancelGuard() {
    if (guard?.kind === 'replace') runs.cancelReplace();
    if (guard?.kind === 'switch') focusAfterGuard.current = switcherButton;
    else if (guard !== null) {
      // The dialog has no trigger to give the focus back to.
      const held = heldBeforeGuard.current;
      // What held it may sit in a tab that is no longer on show.
      focusAfterGuard.current = () =>
        held !== null && held !== document.body && held.isConnected && held.closest('[hidden]') === null
          ? held
          : document.getElementById(stripTabId(guard.tabId));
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
      // A pinned tab is closed from its menu only.
      if (activeTabId === null || tabs.find((each) => each.id === activeTabId)?.pinned === true) return;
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
  const tasks = Object.fromEntries(
    Object.entries(runs.pages).map(([tabId, page]) => {
      const tool = runs.tools !== null && runs.tools.ok ? runs.tools.data.workflows.find((each) => each.name === (page.kind === 'run' ? page.workflow : page.view.workflow)) : undefined;
      const workflow = page.kind === 'run' ? page.workflow : page.view.workflow;
      const fallback = tool?.title ?? (page.kind === 'intake' && page.view.kind === 'intake' ? t('runs.site.title') : t('runs.unnamed'));
      const task: TaskTabInfo = {
        label: (page.kind === 'run' ? page.label : null) ?? fallback,
        tool: (tool !== undefined || (page.kind === 'intake' && page.view.kind === 'tool-intake')) && workflow !== null ? workflow : null,
        status: page.kind === 'run' ? page.status : null,
      };
      return [tabId, task];
    }),
  );
  const nameOfTab = (each: NavigationTab) =>
    each.projectId !== null
      ? (entries.find((entry) => entry.id === each.projectId)?.name ?? directory.projectNames[each.projectId] ?? unnamed)
      : (tasks[each.id]?.label ?? t(sectionById(each.section).labelKey));
  const guarded = guard === null ? undefined : state.tabs.find((each) => each.id === guard.tabId);
  const leaving = guard === null || guarded === undefined ? [] : guard.kind === 'closeOthers' ? otherTabs(state, guard.tabId) : [guarded];
  const leaveRequest: LeaveRequest | null =
    guard === null || guarded === undefined
      ? null
      : {
          kind: guard.kind,
          name: guard.kind === 'closeOthers' ? '' : nameOfTab(guarded),
          unsaved: leaving.reduce((sum, each) => sum + (statuses[each.id]?.unsavedTotal ?? 0), 0),
          running: leaving.reduce((sum, each) => sum + (statuses[each.id]?.intake === undefined ? (statuses[each.id]?.runningTotal ?? 0) : 0), 0),
          checking: leaving.some((each) => statuses[each.id]?.intake?.busy === 'check'),
          starting: leaving.some((each) => statuses[each.id]?.intake?.busy === 'start'),
          form: guard.kind !== 'closeOthers' && statuses[guard.tabId]?.intake !== undefined,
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
  const record = tab === null || tab.projectId === null ? undefined : directory.projects?.find((each) => each.project_id === tab.projectId);
  const unsavedTabIds = new Set(state.tabs.filter((each) => (statuses[each.id]?.unsavedTotal ?? 0) > 0).map((each) => each.id));
  const bell = useRef<HTMLDivElement>(null);
  const { collapsed, setCollapsed } = useSidebarCollapse(tab, state.sidebarCollapsed, workspace.setSidebarCollapsed);

  return (
    <div className="flex min-h-0 flex-1">
      <Sidebar
        scope={tab === null || tab.projectId === null ? 'all' : 'project'}
        current={section}
        onSelect={showSection}
        collapsed={collapsed}
        onCollapsedChange={setCollapsed}
        windowButtons={onMac}
        {...(tab !== null && tab.projectId !== null ? { unsaved: statuses[tab.id]?.unsaved ?? {} } : {})}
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
          tasks={tasks}
          panelId={(tabId) => (visited.has(tabId) ? workspacePanelId(tabId) : undefined)}
          onSelect={workspace.focus}
          onClose={requestClose}
          onMove={workspace.move}
          onOpenProject={workspace.open}
          menu={{
            onNewTabBeside: workspace.openBeside,
            onReload: requestReload,
            onDuplicate: workspace.duplicate,
            onSetPinned: workspace.setPinned,
            onCloseOthers: requestCloseOthers,
          }}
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
          {state.tabs.map((each) => {
            if (!visited.has(each.id)) return null;
            const shown = each.id === state.activeTabId;
            if ('task' in each && each.task === true) {
              return <TaskTab key={each.id} tabId={each.id} active={shown} shared={shared} onStatusChange={onStatusChange} />;
            }
            return each.projectId === null ? (
              <SectionTab key={each.id} tab={each} active={shown} shared={shared} onStatusChange={onStatusChange} />
            ) : (
              <ProjectTab
                // Keyed by project and reload: a tab that changes project, or reloads, starts over.
                key={`${each.id}:${each.projectId}:${generations[each.id] ?? 0}`}
                tab={each}
                active={shown}
                shared={shared}
                onStatusChange={onStatusChange}
              />
            );
          })}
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
