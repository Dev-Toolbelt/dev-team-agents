// @vitest-environment jsdom
/** "Resume a workflow…": the picker of registered projects, the run screen's title, and the intake name saved after the bind. */
import "./setup.js";
import "@testing-library/jest-dom/vitest";
import { cleanup, configure, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ResumePicker } from "../../src/renderer/newProject/ResumePicker.js";

import { RunsShell } from "./runsSupport.js";
import type { WorkflowEventMessage, WorkflowRunRow } from "../../src/shared/api.js";
import { environment, fail, fakeBridge, installBridge, ok, workflowDefinition, workflowSnapshot, workflowStep } from "./support.js";
import { fillIntake, intakeBridge, ready, render, RunScreen } from "./newProjectSupport.js";

configure({ asyncUtilTimeout: 4000 });

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const row = (overrides: Partial<WorkflowRunRow>): WorkflowRunRow => ({
  project_id: "p1",
  path: "/work/site",
  workflow: "static-site",
  run_id: "r1",
  status: "failed",
  resumable: true,
  steps_done: 1,
  steps_total: 3,
  started_at: 1,
  finished_at: 2,
  ...overrides,
});

describe("the resume picker", () => {
  const definitions = [workflowDefinition()];

  it("lists only the runs the CLI says can resume, by the project's name, and opens the one picked", async () => {
    const user = userEvent.setup();
    installBridge(
      fakeBridge({
        workflowRuns: vi.fn(() =>
          Promise.resolve(
            ok({
              runs: [
                row({ project_id: "p1", path: "/work/bazar" }),
                row({ project_id: "p2", path: "/work/done", status: "completed", resumable: false, steps_done: 3 }),
                // Recorded by an earlier, shorter version of the workflow.
                row({ project_id: "p3", path: "/work/old", status: "completed", steps_done: 2, steps_total: 2 }),
              ],
            }),
          ),
        ),
      }),
    );
    const onOpen = vi.fn(() => Promise.resolve());
    render(
      <ResumePicker
        definitions={definitions}
        nameOf={(path, id) => (id === "p1" ? "Bazar do Kildim" : path.split("/").pop() ?? path)}
        onBack={vi.fn()}
        onOpen={onOpen}
      />,
    );

    const bazar = await screen.findByRole("button", { name: "Bazar do Kildim" });
    // The name is the button's name; the path and the progress are its description.
    expect(bazar).toHaveAccessibleDescription(/\/work\/bazar.*Static site · 1 of 3 steps done/);
    expect(screen.queryByRole("button", { name: "done" })).toBeNull();
    const old = screen.getByRole("button", { name: "old" });
    expect(old).toHaveTextContent("2 of 3 steps done");
    expect(old).toHaveTextContent(/earlier version of this workflow/);
    expect(bazar).not.toHaveTextContent(/earlier version/);

    await user.click(bazar);
    expect(onOpen).toHaveBeenCalledWith("/work/bazar");
    // Not `disabled` while it opens, so focus stays on the row.
    expect(bazar).not.toBeDisabled();
  });

  it("says so when the picked run could not be opened", async () => {
    const user = userEvent.setup();
    installBridge(fakeBridge({ workflowRuns: vi.fn(() => Promise.resolve(ok({ runs: [row({})] }))) }));
    render(
      <ResumePicker
        definitions={definitions}
        nameOf={() => "site"}
        onBack={vi.fn()}
        onOpen={vi.fn(() => Promise.reject(new Error("bridge gone")))}
      />,
    );
    await user.click(await screen.findByRole("button", { name: "site" }));
    expect(await screen.findByText(/bridge gone/)).toBeInTheDocument();
  });

  it("says when nothing can resume, and shows a failed list as a problem", async () => {
    installBridge(fakeBridge({ workflowRuns: vi.fn(() => Promise.resolve(ok({ runs: [row({ resumable: false })] }))) }));
    const { unmount } = render(<ResumePicker definitions={definitions} nameOf={(path) => path} onBack={vi.fn()} onOpen={vi.fn()} />);
    expect(await screen.findByText("No registered project has a workflow to resume.")).toBeInTheDocument();
    unmount();

    installBridge(fakeBridge({ workflowRuns: vi.fn(() => Promise.resolve(fail("the store is locked"))) }));
    render(<ResumePicker definitions={definitions} nameOf={(path) => path} onBack={vi.fn()} onOpen={vi.fn()} />);
    expect(await screen.findByText(/the store is locked/)).toBeInTheDocument();
  });
});

describe("the run screen's title", () => {
  it("is the run's name, with the project's name in its facts", () => {
    installBridge(fakeBridge());
    render(<RunScreen snapshot={workflowSnapshot()} definition={workflowDefinition()} projectName="Bazar do Kildim" onBack={vi.fn()} onResumed={vi.fn()} />);
    expect(screen.getByRole("heading", { level: 2, name: "Static site" })).toBeInTheDocument();
    expect(screen.getByText("Project:").closest("div")).toHaveTextContent("Bazar do Kildim");
  });
});

/** Projects, a run started from intake with `name`, and a way to finish its project step. */
async function startNamedRun(options: {
  name: string;
  lists: readonly (readonly unknown[])[];
  rename: (id: string, name: string | null) => Promise<{ readonly ok: true } | { readonly ok: false; readonly message: string }>;
}) {
  const user = userEvent.setup();
  let push: (message: WorkflowEventMessage) => void = () => undefined;
  const listProjects = vi.fn();
  for (const projects of options.lists) listProjects.mockResolvedValueOnce(ok({ current: "2.48.0", projects }));
  listProjects.mockResolvedValue(ok({ current: "2.48.0", projects: options.lists.at(-1) ?? [] }));
  const renameProject = vi.fn(options.rename);
  const started = workflowSnapshot({
    steps: [workflowStep({ id: "project", title: "Project setup", status: "running", started_at: 1 })],
  });
  const bridge = intakeBridge(ready);
  Object.assign(bridge, {
    listProjects,
    renameProject,
    workflowList: vi.fn((kind?: 'project' | 'tool') => Promise.resolve(ok({ workflows: kind === 'tool' ? [] : [workflowDefinition()] }))),
    workflowStart: vi.fn(() => Promise.resolve({ started: true as const, snapshot: started })),
    workflowSnapshot: vi.fn(() => Promise.resolve(started)),
    onWorkflowEvent: vi.fn((listener: (message: WorkflowEventMessage) => void) => {
      push = listener;
      return () => undefined;
    }),
  });
  installBridge(bridge);
  render(<RunsShell environment={environment()} />);
  const menu = (await screen.findAllByRole("button", { name: "New project" })).find(
    (button) => button.getAttribute("aria-haspopup") === "menu",
  )!;
  await waitFor(() => expect(menu).toBeEnabled());
  await user.click(menu);
  await user.click(await screen.findByRole("menuitem", { name: "Static site" }));
  await screen.findByRole("button", { name: "Choose folder…" });
  await fillIntake(user);
  await user.type(screen.getByRole("textbox", { name: "Project name" }), options.name);
  const start = screen.getByRole("button", { name: "Start" });
  await waitFor(() => expect(start).toBeEnabled());
  await user.click(start);
  await screen.findByRole("heading", { level: 2, name: "Static site" });
  const finishProjectStep = () =>
    push({
      projectPath: "/work/site",
      event: { event: "step", step: "project", status: "done", started_at: 1, finished_at: 2, message: null },
    });
  return { listProjects, renameProject, finishProjectStep };
}

const listedSite = {
  project_id: "p-new",
  path: "/work/site",
  path_exists: true,
  mode: "link" as const,
  layout: 2,
  pin: null,
  providers: ["claude"],
  resolves_to: "2.48.0",
  upgrade_available: false,
  preferences: {},
};

describe("the name typed at intake", () => {
  // Before the bind there is no id to keep it under, so the run's Project fact has to show it from memory
  // (RunsProvider's directory holds listed projects only, so it shows the folder's name today).
  it("is shown in the run's Project fact before the folder is in the list", async () => {
    await startNamedRun({ name: "Bazar", lists: [[]], rename: () => Promise.resolve({ ok: true }) });
    expect(screen.getByText("Project:").closest("div")).toHaveTextContent("Bazar");
  });

  it("says so, and drops the name, when the folder is not in the list after one reload", async () => {
    const { listProjects, renameProject, finishProjectStep } = await startNamedRun({
      name: "Bazar",
      lists: [[], []],
      rename: () => Promise.resolve({ ok: true }),
    });
    finishProjectStep();
    expect(await screen.findByText(/did not show up in the list/)).toBeInTheDocument();
    expect(listProjects).toHaveBeenCalledTimes(2);
    expect(renameProject).not.toHaveBeenCalled();
    await screen.findByRole("heading", { level: 2, name: "Static site" });
  });

  it("says so, and drops the name, when the save is refused", async () => {
    const { renameProject, finishProjectStep } = await startNamedRun({
      name: "Bazar",
      lists: [[], [listedSite]],
      rename: () => Promise.resolve({ ok: false, message: "Settings are read-only." }),
    });
    finishProjectStep();
    expect(await screen.findByText(/Settings are read-only\./)).toBeInTheDocument();
    expect(renameProject).toHaveBeenCalledTimes(1);
    await screen.findByRole("heading", { level: 2, name: "Static site" });
  });

  it("is saved under the project's id once the run's project step is done", async () => {
    const user = userEvent.setup();
    let push: (message: WorkflowEventMessage) => void = () => undefined;
    const listed = {
      project_id: "p-new",
      path: "/work/site/",
      path_exists: true,
      mode: "link" as const,
      layout: 2,
      pin: null,
      providers: ["claude"],
      resolves_to: "2.48.0",
      upgrade_available: false,
      preferences: {},
    };
    const listProjects = vi
      .fn()
      .mockResolvedValueOnce(ok({ current: "2.48.0", projects: [] }))
      .mockResolvedValue(ok({ current: "2.48.0", projects: [listed] }));
    // Like the main process: what is saved is what a later `projectNames()` answers.
    const names: Record<string, string> = {};
    const renameProject = vi.fn((id: string, name: string | null) => {
      if (name !== null) names[id] = name;
      return Promise.resolve({ ok: true as const });
    });
    const started = workflowSnapshot({
      steps: [workflowStep({ id: "project", title: "Project setup", status: "running", started_at: 1 })],
    });
    const bridge = intakeBridge(ready);
    Object.assign(bridge, {
      listProjects,
      renameProject,
      projectNames: vi.fn(() => Promise.resolve({ ...names })),
      workflowList: vi.fn((kind?: 'project' | 'tool') => Promise.resolve(ok({ workflows: kind === 'tool' ? [] : [workflowDefinition()] }))),
      workflowStart: vi.fn(() => Promise.resolve({ started: true as const, snapshot: started })),
      workflowSnapshot: vi.fn(() => Promise.resolve(started)),
      onWorkflowEvent: vi.fn((listener: (message: WorkflowEventMessage) => void) => {
        push = listener;
        return () => undefined;
      }),
    });
    installBridge(bridge);
    render(<RunsShell environment={environment()} />);

    const menu = (await screen.findAllByRole("button", { name: "New project" })).find(
      (button) => button.getAttribute("aria-haspopup") === "menu",
    )!;
    await waitFor(() => expect(menu).toBeEnabled());
    await user.click(menu);
    await user.click(await screen.findByRole("menuitem", { name: "Static site" }));
    // The flow is its own chunk: wait for it to load before filling it in.
    await screen.findByRole("button", { name: "Choose folder…" });
    await fillIntake(user);
    await user.type(screen.getByRole("textbox", { name: "Project name" }), "Bazar do Kildim");
    const start = screen.getByRole("button", { name: "Start" });
    await waitFor(() => expect(start).toBeEnabled());
    await user.click(start);

    await screen.findByRole("heading", { level: 2, name: "Static site" });
    expect(renameProject).not.toHaveBeenCalled();
    push({
      projectPath: "/work/site",
      event: { event: "step", step: "project", status: "done", started_at: 1, finished_at: 2, message: null },
    });
    await waitFor(() => expect(renameProject).toHaveBeenCalledWith("p-new", "Bazar do Kildim"));
    expect(renameProject).toHaveBeenCalledTimes(1);
  });

  it("is never saved for a resumed run, which carries none", async () => {
    const user = userEvent.setup();
    let push: (message: WorkflowEventMessage) => void = () => undefined;
    const listProjects = vi
      .fn()
      .mockResolvedValueOnce(ok({ current: "2.48.0", projects: [] }))
      .mockResolvedValue(
        ok({
          current: "2.48.0",
          projects: [
            {
              project_id: "p-new",
              path: "/work/site",
              path_exists: true,
              mode: "link",
              layout: 2,
              pin: null,
              providers: ["claude"],
              resolves_to: "2.48.0",
              upgrade_available: false,
              preferences: {},
            },
          ],
        }),
      );
    const renameProject = vi.fn(() => Promise.resolve({ ok: true as const }));
    const started = workflowSnapshot({
      steps: [workflowStep({ id: "project", title: "Project setup", status: "running", started_at: 1 })],
    });
    installBridge(
      fakeBridge({
        listProjects,
        renameProject,
        workflowList: vi.fn((kind?: 'project' | 'tool') => Promise.resolve(ok({ workflows: kind === 'tool' ? [] : [workflowDefinition()] }))),
        workflowRuns: vi.fn(() => Promise.resolve(ok({ runs: [row({ path: "/work/site", project_id: "p-old" })] }))),
        workflowSnapshot: vi.fn(() => Promise.resolve(started)),
        onWorkflowEvent: vi.fn((listener: (message: WorkflowEventMessage) => void) => {
          push = listener;
          return () => undefined;
        }),
      }),
    );
    render(<RunsShell environment={environment()} />);

    // Open a run the way the picker does, then let the project step finish.
    const menu = (await screen.findAllByRole("button", { name: "New project" })).find(
      (button) => button.getAttribute("aria-haspopup") === "menu",
    )!;
    await waitFor(() => expect(menu).toBeEnabled());
    await user.click(menu);
    await user.click(await screen.findByRole("menuitem", { name: "Resume a workflow…" }));
    await user.click(await screen.findByRole("button", { name: "site" }));
    await screen.findByRole("heading", { level: 2, name: "Static site" });
    push({
      projectPath: "/work/site",
      event: { event: "step", step: "project", status: "done", started_at: 1, finished_at: 2, message: null },
    });
    // A resumed run carries no typed name: nothing is renamed, and no list is asked for an id.
    await waitFor(() => expect(screen.getByText("Step 1 of 1: Project setup")).toBeInTheDocument());
    expect(renameProject).not.toHaveBeenCalled();
    expect(listProjects).toHaveBeenCalledTimes(1);
  });
});
