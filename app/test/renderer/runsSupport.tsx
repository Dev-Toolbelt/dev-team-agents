/** A stand-in for the app shell's run wiring: the provider, the Projects and Runs tabs and the intake and run tabs. */
import { useState, type ReactNode } from "react";
import { ProjectsDirectoryProvider } from "../../src/renderer/navigation/ProjectsDirectory.js";
import { TaskPage } from "../../src/renderer/navigation/TaskPage.js";
import { TabScope } from "../../src/renderer/navigation/tabScope.js";
import { RunsProvider, useRuns, type ShellPlace } from "../../src/renderer/runs/RunsProvider.js";
import { RunsScreen } from "../../src/renderer/runs/RunsScreen.js";
import { Projects } from "../../src/renderer/screens/Projects.js";
import type { EnvironmentReport } from "../../src/shared/api.js";
import type { SectionId } from "../../src/shared/navigationState.js";

/** A place among these shells' sections; an intake's or a run's tab has an id of its own. */
export const placeOfSection = (section: string): ShellPlace => ({ tabId: null, section: section as SectionId });

export const onTaskTab = (place: ShellPlace): boolean => place.tabId?.startsWith("task-") === true;

/** The intake and run tabs as the shell keeps them: every one mounted, only the one on show visible. */
export function TaskPages({ place }: { place: ShellPlace }) {
  const { pages } = useRuns();
  return Object.keys(pages).map((tabId) => (
    <div key={tabId} data-testid={`task-page-${pages[tabId]?.kind}`} hidden={place.tabId !== tabId}>
      <TabScope tabId={tabId}>
        <TaskPage tabId={tabId} />
      </TabScope>
    </div>
  ));
}

export function RunsShell({ environment, initialTab = "projects", children }: { environment: EnvironmentReport | null; initialTab?: string; children?: ReactNode }) {
  const [place, setPlace] = useState(() => placeOfSection(initialTab));
  const tab = place.section;
  const projects = tab === "projects" && !onTaskTab(place);
  return (
    <RunsProvider place={place} onNavigate={setPlace}>
      {/* One directory for the screens and the tabs, as in the app: a name typed at intake is kept in it. */}
      <ProjectsDirectoryProvider>
      <p data-testid="current-tab">{tab}</p>
      <div hidden={!projects}>
        <Projects environment={environment} active={projects} />
      </div>
      {tab === "runs" && !onTaskTab(place) ? <RunsScreen active /> : null}
      <TaskPages place={place} />
      {children}
      </ProjectsDirectoryProvider>
    </RunsProvider>
  );
}
