/**
 * One project's tab inside the real shell, for the tests of its sections: the workspace, the run
 * center and the navigation are the app's own, wired as App.tsx wires them.
 */
import { screen, within } from '@testing-library/react';
import { render } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useState, type ReactNode } from 'react';
import { vi } from 'vitest';

import { AccountProvider } from '../../src/renderer/account/AccountContext.js';
import { WorkspaceProvider } from '../../src/renderer/navigation/WorkspaceProvider.js';
import { WorkspaceRuns, WorkspaceShell, type ProjectRequest } from '../../src/renderer/navigation/WorkspaceShell.js';
import { RunsToaster } from '../../src/renderer/runs/RunSurface.js';
import type { EnvironmentReport, ProjectRecord } from '../../src/shared/api.js';
import { DEFAULT_NAVIGATION_STATE, type GlobalSectionId, type NavigationState, type ProjectSectionId } from '../../src/shared/navigationState.js';
import { environment as environmentReport, fakeBridge, installBridge, ok, project as projectRecord } from './support.js';

export const TAB_ID = 'tab-1';

export function Shell({
  environment,
  initialState,
  request = null,
  extra = null,
}: {
  environment: EnvironmentReport;
  initialState?: NavigationState;
  request?: ProjectRequest | null;
  /** What the app draws beside the shell and a test needs, the run panel among it. */
  extra?: ReactNode;
}) {
  const [asked, setAsked] = useState<ProjectRequest | null>(request);
  const [seen, setSeen] = useState<ProjectRequest | null>(request);
  if (request !== seen) {
    setSeen(request);
    setAsked(request);
  }
  return (
    <AccountProvider enabled>
      <WorkspaceProvider {...(initialState !== undefined ? { initialState } : {})}>
        <WorkspaceRuns onOpenProject={(projectId) => setAsked({ projectId, healthCheck: false, nonce: Date.now() })}>
          <WorkspaceShell
            environment={environment}
            request={asked}
            onRequestTaken={() => setAsked(null)}
            onOpenProject={(projectId) => setAsked({ projectId, healthCheck: false, nonce: Date.now() })}
            onIntent={() => undefined}
          />
          <RunsToaster />
          {extra}
        </WorkspaceRuns>
      </WorkspaceProvider>
    </AccountProvider>
  );
}

export function projectState(section: ProjectSectionId, projectId = 'proj-1'): NavigationState {
  return {
    ...DEFAULT_NAVIGATION_STATE,
    tabs: [{ id: TAB_ID, projectId, section, boardView: 'board' }],
    activeTabId: TAB_ID,
  };
}

/** A global section's own tab, on show, after a tab of the project when one is given. */
export function sectionState(section: GlobalSectionId, projectId?: string): NavigationState {
  const project = projectId === undefined ? [] : projectState('metrics', projectId).tabs;
  return {
    ...DEFAULT_NAVIGATION_STATE,
    tabs: [...project, { id: `section-${section}`, projectId: null, section, boardView: 'board' }],
    activeTabId: `section-${section}`,
  };
}

/** Renders the shell with `project`'s tab on show in `section`. */
export function renderProject({
  section = 'preferences',
  overrides = {},
  environment = environmentReport(),
  project = projectRecord(),
  wrap = (children) => children,
}: {
  section?: ProjectSectionId;
  overrides?: Parameters<typeof fakeBridge>[0];
  environment?: EnvironmentReport;
  project?: ProjectRecord;
  wrap?: (children: ReactNode) => ReactNode;
} = {}) {
  const bridge = fakeBridge({
    listProjects: vi.fn(() => Promise.resolve(ok({ current: '2.48.0', projects: [project] }))),
    ...overrides,
  });
  installBridge(bridge);
  const view = render(<>{wrap(<Shell environment={environment} initialState={projectState(section, project.project_id)} />)}</>);
  return { bridge, view, user: userEvent.setup() };
}

/** A sidebar item, by its label; an unsaved count after the label does not stop the match. */
export function sectionButton(name: string): HTMLElement {
  const sidebar = screen.getByRole('navigation', { name: 'Sections' });
  return within(sidebar).getByRole('button', { name: new RegExp(`^${name}($|,)`) });
}

/** The close button of the project tab: pointer only, so it is hidden from assistive tech. */
export function closeButton(name = 'project-1'): HTMLElement {
  const found = document.querySelector<HTMLElement>(`[role="presentation"] > button[aria-label^="Close ${name}"]`);
  if (found === null) throw new Error(`no close button for ${name}`);
  return found;
}

/** The workspace tab strip, apart from the tabs a screen has of its own. */
export function tabStrip(): HTMLElement {
  return screen.getByRole('tablist', { name: 'Open projects' });
}

/** For asserting presence or absence: null when the tab is not there. */
export function projectTab(name = 'project-1'): HTMLElement | null {
  return screen.queryByRole('tab', { name: new RegExp(`^${name}`) });
}

/** For acting on the tab: throws when absent, where `user.click(null)` would click <body> without failing. */
export function projectTabButton(name = 'project-1'): HTMLElement {
  return screen.getByRole('tab', { name: new RegExp(`^${name}`) });
}
