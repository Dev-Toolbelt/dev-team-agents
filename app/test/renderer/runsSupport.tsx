/** A stand-in for the app shell's run wiring: the provider, the Projects tab and the Runs tab, switched the way App.tsx does. */
import { useState, type ReactNode } from "react";
import { RunsProvider } from "../../src/renderer/runs/RunsProvider.js";
import { RunsScreen } from "../../src/renderer/runs/RunsScreen.js";
import { Projects } from "../../src/renderer/screens/Projects.js";
import type { EnvironmentReport } from "../../src/shared/api.js";
import type { SectionId } from "../../src/shared/navigationState.js";

/** These shells have only the All projects tab, so a place is one of its sections. */
export const placeOfSection = (section: string) => ({ tabId: null, section: section as SectionId });

export function RunsShell({ environment, initialTab = "projects", children }: { environment: EnvironmentReport | null; initialTab?: string; children?: ReactNode }) {
  const [tab, setTab] = useState(initialTab);
  return (
    <RunsProvider place={placeOfSection(tab)} onNavigate={(place) => setTab(place.section)}>
      <p data-testid="current-tab">{tab}</p>
      <div hidden={tab !== "projects"}>
        <Projects environment={environment} active={tab === "projects"} />
      </div>
      {tab === "runs" ? <RunsScreen active /> : null}
      {children}
    </RunsProvider>
  );
}
