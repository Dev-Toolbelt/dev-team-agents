// @vitest-environment jsdom
/** Tools feature gap-fill: the Projects entry point, checks, client files, the run screen and Run again (ADR-0092). */
import "./setup.js";
import "@testing-library/jest-dom/vitest";
import { cleanup, configure, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { RunScreen } from "../../src/renderer/newProject/RunScreen.js";
import { Projects } from "../../src/renderer/screens/Projects.js";
import { ToolIntakeScreen } from "../../src/renderer/tools/ToolIntakeScreen.js";
import type { WorkflowDefinition, WorkflowPreflight, WorkflowSnapshot } from "../../src/shared/api.js";
import { detectReport, environment, fakeBridge, installBridge, ok, workflowDefinition, workflowSnapshot, workflowStep } from "./support.js";
import { render } from "./newProjectSupport.js";

configure({ asyncUtilTimeout: 4000 });

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const TOOLS: Record<string, { title: string; input: { key: string; label: string; min: number } }> = {
  "logo-kit": { title: "Logo Kit", input: { key: "logo-reference", label: "Logo references", min: 1 } },
  "seo-guide": { title: "SEO guide", input: { key: "briefing", label: "Briefing files", min: 1 } },
  "design-system": { title: "Design system", input: { key: "brand-image", label: "Brand image", min: 1 } },
};

const tool = (name = "logo-kit", overrides: Partial<WorkflowDefinition> = {}): WorkflowDefinition => {
  const entry = TOOLS[name]!;
  return workflowDefinition({
    name,
    kind: "tool",
    title: entry.title,
    steps: [{ id: name, title: entry.title, approx_minutes: 3, kind: "command" }],
    inputs: [{ ...entry.input, extensions: ["png", "svg"] }],
    ...overrides,
  });
};

const passing: WorkflowPreflight = { ready: true, checks: [{ id: "workspace", ok: true, message: "ok", fix: null }] };
const blocked = (id: string, message: string, fix: string): WorkflowPreflight => ({ ready: false, checks: [{ id, ok: false, message, fix }] });

function intakeBridge(preflight: WorkflowPreflight, extra: Parameters<typeof fakeBridge>[0] = {}) {
  let counter = 0;
  return fakeBridge({
    workflowDetect: vi.fn(() => Promise.resolve(ok(detectReport()))),
    chooseWorkflowInputs: vi.fn(() => {
      counter += 1;
      return Promise.resolve({ chosen: true as const, files: [{ id: `f${counter}`, name: `file${counter}.png`, size: 10 }], refused: [] });
    }),
    toolPreflight: vi.fn(() => Promise.resolve(ok(preflight))),
    chooseWorkflowFolder: vi.fn(() => Promise.resolve({ chosen: true as const, path: "/elsewhere/site" })),
    toolStart: vi.fn(() => Promise.resolve({ started: false as const, message: "not stubbed" })),
    ...extra,
  });
}

const bound = [{ id: "p1", path: "/work/acme", name: "Acme" }];
const intake = (definition: WorkflowDefinition, props: Partial<Parameters<typeof ToolIntakeScreen>[0]> = {}) => (
  <ToolIntakeScreen definition={definition} bound={bound} onBack={vi.fn()} onStarted={vi.fn()} {...props} />
);
const addFile = async (user: ReturnType<typeof userEvent.setup>, label: string) => {
  const region = screen.getByRole("region", { name: new RegExp(label) });
  await user.click(within(region).getByRole("button", { name: /Add files/ }));
};

describe("the Tools button on the Projects screen", () => {
  const listBridge = () =>
    fakeBridge({
      listProjects: vi.fn(() => Promise.resolve(ok({ current: "2.48.0", projects: [] }))),
      workflowList: vi.fn((kind?: string) =>
        Promise.resolve(ok({ workflows: kind === "tool" ? Object.keys(TOOLS).map((name) => tool(name)) : [workflowDefinition()] })),
      ),
    });

  // [spec:app-tools#S1]
  it("sits immediately left of New project, lists the three tools, and keeps them out of the New project menu", async () => {
    const user = userEvent.setup();
    installBridge(listBridge());
    render(<Projects environment={environment()} />);

    const toolsButton = (await screen.findAllByRole("button", { name: "Tools" }))[0]!;
    await waitFor(() => expect(toolsButton).not.toHaveAttribute("aria-disabled", "true"));
    const newProject = screen.getAllByRole("button", { name: "New project" }).find((button) => button.getAttribute("aria-haspopup") === "menu")!;
    // The Tools trigger is the New project trigger's previous sibling in document order.
    const buttons = screen.getAllByRole("button");
    expect(buttons.indexOf(newProject) - buttons.indexOf(toolsButton)).toBe(1);

    await user.click(toolsButton);
    for (const entry of Object.values(TOOLS)) expect(await screen.findByRole("menuitem", { name: new RegExp(entry.title) })).toBeInTheDocument();
    await user.keyboard("{Escape}");

    await user.click(newProject);
    expect(await screen.findByRole("menuitem", { name: "Static site" })).toBeInTheDocument();
    for (const entry of Object.values(TOOLS)) expect(screen.queryByRole("menuitem", { name: new RegExp(entry.title) })).not.toBeInTheDocument();
  });

  // [spec:app-tools#S6] [spec:app-tools#S20]
  it("follows a started tool run to its run screen, and Run again from a failed one reopens a standalone intake", async () => {
    const user = userEvent.setup();
    const stopped = workflowSnapshot({
      projectPath: "/runs/1",
      workflow: "logo-kit",
      destination: "standalone",
      steps: [workflowStep({ id: "logo-kit", title: "Logo kit", status: "failed" })],
      state: "ended",
      end: { reason: "failed", failed_step: "logo-kit" },
    });
    const list = listBridge();
    const bridge = intakeBridge(passing, {
        listProjects: list.listProjects,
        workflowList: list.workflowList,
        toolStart: vi.fn(() => Promise.resolve({ started: true as const, snapshot: stopped })),
        workflowSnapshot: vi.fn(() => Promise.resolve(stopped)),
        workflowDetect: vi.fn(() =>
          Promise.resolve(
            ok(
              detectReport({
                providers: {
                  installed: [
                    { name: "claude", binary: "/bin/claude", version: "2", usable: true },
                    { name: "codex", binary: "/bin/codex", version: "1", usable: true },
                  ],
                  in_project: [],
                  suggested: "claude",
                },
              }),
            ),
          ),
        ),
    });
    installBridge(bridge);
    render(<Projects environment={environment()} />);

    const toolsButton = (await screen.findAllByRole("button", { name: "Tools" }))[0]!;
    await waitFor(() => expect(toolsButton).not.toHaveAttribute("aria-disabled", "true"));
    await user.click(toolsButton);
    await user.click(await screen.findByRole("menuitem", { name: /Logo Kit/ }));
    await user.click(await screen.findByRole("button", { name: /More settings/ }));
    await user.click(await screen.findByRole("radio", { name: /codex/i }));
    await waitFor(() => expect(screen.getByRole("radio", { name: /codex/i })).toBeChecked());
    await addFile(user, "Logo references");
    await waitFor(() => expect(screen.getByRole("button", { name: "Start" })).toBeEnabled());
    await user.click(screen.getByRole("button", { name: "Start" }));

    expect(bridge.toolStart).toHaveBeenCalledWith(expect.objectContaining({ destination: "standalone", provider: "codex" }));
    await user.click(await screen.findByRole("button", { name: "Run again" }));
    const settings = await screen.findByRole("button", { name: /More settings/ });
    // The earlier run's AI tool is preselected again, and the destination is still no project.
    await waitFor(() => expect(settings).toHaveTextContent(/No project.*codex/i));
    await user.click(settings);
    expect(screen.getByRole("radio", { name: "No project, just download" })).toBeChecked();
    expect(screen.getByRole("radio", { name: /codex/i })).toBeChecked();
    expect(screen.queryByRole("button", { name: /Resume/ })).not.toBeInTheDocument();
  });
});

describe("the intake checks", () => {
  // [spec:app-tools#S3]
  it("shows a folder that is not a bound project with how to bind it, and keeps Start off", async () => {
    const user = userEvent.setup();
    const bridge = intakeBridge(blocked("folder", "This folder is not a bound project.", "Bind it first from the Projects screen."));
    installBridge(bridge);
    render(intake(tool()));
    await user.click(screen.getByRole("button", { name: /More settings/ }));
    await user.click(screen.getByRole("radio", { name: "In a project" }));
    await user.click(screen.getByRole("button", { name: /Choose folder|Choose a folder/ }));
    expect(await screen.findByText("This folder is not a bound project.")).toBeInTheDocument();
    expect(screen.getByText(/Bind it first/)).toBeInTheDocument();
    await addFile(user, "Logo references");
    expect(screen.getByRole("button", { name: "Start" })).toBeDisabled();
    expect(bridge.toolPreflight).toHaveBeenLastCalledWith(expect.objectContaining({ destination: "project", path: "/elsewhere/site" }));
  });

  // [spec:app-tools#S4]
  it.each([
    ["provider-auth", "claude is not signed in.", "Run claude and sign in."],
    ["provider-bound", "claude is not set up in this project.", "Bind the project for claude."],
  ])("shows the %s problem with its fix and keeps Start off", async (id, message, fix) => {
    const user = userEvent.setup();
    installBridge(intakeBridge(blocked(id, message, fix)));
    render(intake(tool()));
    await addFile(user, "Logo references");
    expect(await screen.findByText(message)).toBeInTheDocument();
    expect(screen.getByText(fix)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Start" })).toBeDisabled();
  });

  // [spec:app-tools#S9]
  it("says a run is in progress in the project and keeps Start off", async () => {
    const user = userEvent.setup();
    installBridge(intakeBridge(blocked("idle", "A run is in progress in this project.", "Wait for it to end.")));
    render(intake(tool(), { initialPath: "/work/acme" }));
    await addFile(user, "Logo references");
    expect(await screen.findByText("A run is in progress in this project.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Start" })).toBeDisabled();
  });
});

describe("the client files of each tool", () => {
  // [spec:app-tools#S5]
  it.each(Object.keys(TOOLS))("%s asks for its own files and enables Start only once the minimum is added", async (name) => {
    const user = userEvent.setup();
    const bridge = intakeBridge(passing);
    installBridge(bridge);
    const { input, title } = TOOLS[name]!;
    render(intake(tool(name, { inputs: [{ ...input, min: 2, extensions: ["png"] }] })));
    expect(screen.getByRole("heading", { name: new RegExp(title) })).toBeInTheDocument();
    const start = screen.getByRole("button", { name: "Start" });
    await addFile(user, input.label);
    expect(bridge.chooseWorkflowInputs).toHaveBeenLastCalledWith(name, input.key);
    await screen.findByText("file1.png");
    expect(start).toBeDisabled();
    await addFile(user, input.label);
    await screen.findByText("file2.png");
    await waitFor(() => expect(start).toBeEnabled());
  });
});

describe("the run screen of a tool", () => {
  const definition = tool();
  const running = (overrides: Partial<WorkflowSnapshot> = {}) =>
    workflowSnapshot({
      projectPath: "/runs/1",
      workflow: "logo-kit",
      destination: "standalone",
      steps: [workflowStep({ id: "logo-kit", title: "Logo kit", status: "running", started_at: 100 })],
      ...overrides,
    });
  const view = (snapshot: WorkflowSnapshot) => <RunScreen snapshot={snapshot} definition={definition} projectName="1" onBack={vi.fn()} onResumed={vi.fn()} />;

  // [spec:app-tools#S6]
  it("shows the running step and stops the tool only after the confirmation", async () => {
    const user = userEvent.setup();
    const bridge = fakeBridge({ workflowArtifact: vi.fn(() => Promise.resolve(ok({ artifacts: [] }))) });
    installBridge(bridge);
    render(view(running()));
    expect(screen.getByText("Logo kit")).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent(/Logo kit/);
    await user.click(screen.getByRole("button", { name: "Stop" }));
    expect(bridge.workflowStop).not.toHaveBeenCalled();
    await user.click(await screen.findByRole("button", { name: "Stop tool" }));
    expect(bridge.workflowStop).toHaveBeenCalledWith("/runs/1");
  });

  // [spec:app-tools#S7]
  it("asks for a project run's step documents under the tool's own name, and lists its files as written", async () => {
    installBridge(fakeBridge({ workflowArtifact: vi.fn(() => Promise.resolve(ok({ artifacts: [] }))) }));
    const bridge = fakeBridge({ workflowArtifact: vi.fn(() => Promise.resolve(ok({ artifacts: [] }))) });
    installBridge(bridge);
    render(
      view(
        running({
          projectPath: "/work/acme",
          destination: "project",
          steps: [workflowStep({ id: "logo-kit", title: "Logo kit", status: "done", started_at: 1, finished_at: 4 })],
          state: "ended",
          end: { reason: "completed", failed_step: null, written: ["brand/logo.svg"] },
        }),
      ),
    );
    await waitFor(() => expect(bridge.workflowArtifact).toHaveBeenCalledWith("/work/acme", "logo-kit", "logo-kit"));
    expect(screen.getByText("brand/logo.svg")).toBeInTheDocument();
    expect(screen.getByText("Files written, not committed")).toBeInTheDocument();
  });

  // [spec:app-tools#S20]
  it("offers Run again and no Resume for a failed standalone run, with no results to save", () => {
    installBridge(fakeBridge({ workflowArtifact: vi.fn(() => Promise.resolve(ok({ artifacts: [] }))) }));
    render(
      <RunScreen
        snapshot={running({ state: "ended", end: { reason: "failed", failed_step: "logo-kit" } })}
        definition={definition}
        projectName="1"
        onBack={vi.fn()}
        onResumed={vi.fn()}
        onRunAgain={vi.fn()}
      />,
    );
    expect(screen.getByRole("button", { name: "Run again" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Resume/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Download .zip" })).not.toBeInTheDocument();
  });
});
