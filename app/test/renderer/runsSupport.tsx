/** A stand-in for the app shell's run wiring: the provider, the Projects tab and the Runs tab, switched the way App.tsx does. */
import { useState, type ReactNode } from "react";
import { RunsProvider } from "../../src/renderer/runs/RunsProvider.js";
import { RunsScreen } from "../../src/renderer/runs/RunsScreen.js";
import { Projects } from "../../src/renderer/screens/Projects.js";
import type { EnvironmentReport } from "../../src/shared/api.js";

export function RunsShell({ environment, initialTab = "projects", children }: { environment: EnvironmentReport | null; initialTab?: string; children?: ReactNode }) {
  const [tab, setTab] = useState(initialTab);
  return (
    <RunsProvider tab={tab} onNavigate={setTab}>
      <p data-testid="current-tab">{tab}</p>
      <div hidden={tab !== "projects"}>
        <Projects environment={environment} active={tab === "projects"} />
      </div>
      {tab === "runs" ? <RunsScreen active /> : null}
      {children}
    </RunsProvider>
  );
}
