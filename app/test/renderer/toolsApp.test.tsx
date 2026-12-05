// @vitest-environment jsdom
/** The Tools menu, the tool intake and the end of a tool run (ADR-0092). */
import "./setup.js";
import "@testing-library/jest-dom/vitest";
import { cleanup, configure, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { RunScreen } from "../../src/renderer/newProject/RunScreen.js";
import { LanguageProvider } from "../../src/renderer/i18n/LanguageProvider.js";
import { ToolIntakeScreen } from "../../src/renderer/tools/ToolIntakeScreen.js";
import { ToolsMenu } from "../../src/renderer/tools/ToolsMenu.js";
import type { AppLanguageState, DevteamBridge, ToolRequest, WorkflowDefinition, WorkflowPreflight, WorkflowStartAnswer } from "../../src/shared/api.js";
import { deferred, detectReport, fail, fakeBridge, installBridge, ok, workflowDefinition, workflowSnapshot } from "./support.js";
import { render } from "./newProjectSupport.js";

configure({ asyncUtilTimeout: 4000 });

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const tool = (overrides: Partial<WorkflowDefinition> = {}): WorkflowDefinition =>
  workflowDefinition({
    name: "logo-kit",
    kind: "tool",
    title: "Logo Kit",
    steps: [{ id: "logo-kit", title: "Logo kit", approx_minutes: 3, kind: "command" }],
    inputs: [{ key: "logo-reference", label: "Logo references", min: 1, extensions: ["png", "svg"] }],
    ...overrides,
  });

const names = ["logo-kit", "seo-guide", "design-system"].map((name) => tool({ name, title: { "logo-kit": "Logo Kit", "seo-guide": "SEO guide", "design-system": "Design system" }[name]! }));

const passing: WorkflowPreflight = { ready: true, checks: [{ id: "workspace", ok: true, message: "The results folder is writable.", fix: null }] };
const workspaceFailed: WorkflowPreflight = {
  ready: false,
  checks: [{ id: "workspace", ok: false, message: "The results folder is not writable.", fix: "Check the permissions of the data folder." }],
};

function intakeBridge(preflight: WorkflowPreflight, extra: Partial<DevteamBridge> = {}) {
  return fakeBridge({
    workflowDetect: vi.fn(() => Promise.resolve(ok(detectReport()))),
    chooseWorkflowInputs: vi.fn(() => Promise.resolve({ chosen: true as const, files: [{ id: "f1", name: "mark.png", size: 2048 }], refused: [] })),
    toolPreflight: vi.fn(() => Promise.resolve(ok(preflight))),
    offerWorkflowProject: vi.fn(() => Promise.resolve(ok({ path: "/work/acme" }))),
    toolStart: vi.fn<(request: ToolRequest) => Promise<WorkflowStartAnswer>>(() => Promise.resolve({ started: true, snapshot: workflowSnapshot({ projectPath: "/runs/1", workflow: "logo-kit", destination: "standalone" }) })),
    ...extra,
  });
}

const bound = [{ id: "p1", path: "/work/acme", name: "Acme" }];

describe("the Tools menu", () => {
  it("lists the three tools, each with a one-line hint, and picks by name", async () => {
    const user = userEvent.setup();
    const onPick = vi.fn();
    render(<ToolsMenu list={ok({ workflows: names })} onPick={onPick} />);
    await user.click(screen.getByRole("button", { name: "Tools" }));
    expect(await screen.findByRole("menuitem", { name: /Logo Kit.*Rebuild a logo as SVG/ })).toBeInTheDocument();
    expect(screen.getByRole("menuitem", { name: /SEO guide.*SEO plan for a site/ })).toBeInTheDocument();
    await user.click(screen.getByRole("menuitem", { name: /Design system.*design system from a brand image/ }));
    expect(onPick).toHaveBeenCalledWith("design-system");
  });

  it("[spec:app-tools#S2] does nothing and says why, by keyboard, while loading, after a failure and with no tools", async () => {
    const user = userEvent.setup();
    const onPick = vi.fn();
    const { rerender } = render(<ToolsMenu list={null} onPick={onPick} />);
    const loading = screen.getByRole("button", { name: /Loading the tools/ });
    expect(loading).toHaveAttribute("aria-disabled", "true");
    expect(loading).not.toBeDisabled();
    await user.tab();
    expect(loading).toHaveFocus();
    rerender(<ToolsMenu list={fail("no CLI")} onPick={onPick} />);
    expect(screen.getByRole("button", { name: /could not be loaded/ })).toHaveAttribute("aria-disabled", "true");
    rerender(<ToolsMenu list={ok({ workflows: [] })} onPick={onPick} />);
    await user.click(screen.getByRole("button", { name: /offers no tools/ }));
    expect(screen.queryByRole("menu")).not.toBeInTheDocument();
    expect(onPick).not.toHaveBeenCalled();
  });
});

describe("the tool intake", () => {
  const props = { definition: tool(), bound, onBack: vi.fn() };

  it("defaults to no project, asks no folder, and starts a standalone run once a file is added and the checks pass", async () => {
    const user = userEvent.setup();
    const bridge = intakeBridge(passing);
    installBridge(bridge);
    const onStarted = vi.fn();
    render(<ToolIntakeScreen {...props} onStarted={onStarted} />);

    expect(screen.getByRole("radio", { name: "No project — generate and download" })).toBeChecked();
    expect(screen.queryByLabelText("Project with bind")).not.toBeInTheDocument();
    // No helper paragraph under the Project or AI tool blocks.
    expect(screen.queryByText(/not committed/)).not.toBeInTheDocument();
    const start = screen.getByRole("button", { name: "Start" });
    expect(start).toBeDisabled();
    await waitFor(() => expect(bridge.workflowDetect).toHaveBeenCalledWith(null));

    const files = screen.getByRole("region", { name: "3. Logo references" });
    await user.click(within(files).getByRole("button", { name: "Add files…" }));
    await within(files).findByText("mark.png");
    await waitFor(() => expect(start).toBeEnabled());
    expect(bridge.toolPreflight).toHaveBeenLastCalledWith({
      workflow: "logo-kit",
      destination: "standalone",
      provider: "claude",
      inputs: { "logo-reference": ["f1"] },
      options: {},
    });
    await user.click(start);
    await waitFor(() => expect(onStarted).toHaveBeenCalled());
    const sent = vi.mocked(bridge.toolStart).mock.calls[0]![0];
    expect(sent).toEqual({ workflow: "logo-kit", destination: "standalone", provider: "claude", inputs: { "logo-reference": ["f1"] }, options: {} });
    expect(sent).not.toHaveProperty("path");
  });

  it("keeps Start off and shows the failed workspace check with its fix", async () => {
    const user = userEvent.setup();
    installBridge(intakeBridge(workspaceFailed));
    render(<ToolIntakeScreen {...props} onStarted={vi.fn()} />);
    const files = screen.getByRole("region", { name: "3. Logo references" });
    await user.click(within(files).getByRole("button", { name: "Add files…" }));
    expect(await screen.findByText("The results folder is not writable.")).toBeInTheDocument();
    expect(screen.getByText(/Check the permissions/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Start" })).toBeDisabled();
  });

  it("shows the project picker for In a project, offers the picked project, and sends its folder", async () => {
    const user = userEvent.setup();
    const bridge = intakeBridge({ ready: true, checks: [{ id: "folder", ok: true, message: "ok", fix: null }] });
    installBridge(bridge);
    render(<ToolIntakeScreen {...props} onStarted={vi.fn()} />);
    await user.click(screen.getByRole("radio", { name: "In a project" }));
    await user.selectOptions(screen.getByLabelText("Project with bind"), "/work/acme");
    expect(bridge.offerWorkflowProject).toHaveBeenCalledWith("p1");
    const files = screen.getByRole("region", { name: "3. Logo references" });
    await user.click(within(files).getByRole("button", { name: "Add files…" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Start" })).toBeEnabled());
    expect(bridge.toolPreflight).toHaveBeenLastCalledWith(expect.objectContaining({ destination: "project", path: "/work/acme" }));
    await user.click(screen.getByRole("button", { name: "Start" }));
    await waitFor(() => expect(bridge.toolStart).toHaveBeenCalledWith(expect.objectContaining({ destination: "project", path: "/work/acme" })));
  });

  it("asks for the AI tools again when the destination changes, with no folder and then with the project's", async () => {
    const user = userEvent.setup();
    const bridge = intakeBridge(passing);
    installBridge(bridge);
    render(<ToolIntakeScreen {...props} onStarted={vi.fn()} />);
    await waitFor(() => expect(bridge.workflowDetect).toHaveBeenCalledWith(null));
    await user.click(screen.getByRole("radio", { name: "In a project" }));
    await user.selectOptions(screen.getByLabelText("Project with bind"), "/work/acme");
    await waitFor(() => expect(bridge.workflowDetect).toHaveBeenLastCalledWith("/work/acme"));
    await user.click(screen.getByRole("radio", { name: "No project — generate and download" }));
    await waitFor(() => expect(bridge.workflowDetect).toHaveBeenLastCalledWith(null));
    expect(screen.getByRole("radio", { name: /claude/i })).toBeChecked();
  });

  it("waits for a project offer: the select is off while it is in flight, and an older answer never wins", async () => {
    const user = userEvent.setup();
    const first = deferred<ReturnType<typeof ok<{ path: string }>>>();
    const bridge = intakeBridge(passing, { offerWorkflowProject: vi.fn(() => first.promise) });
    installBridge(bridge);
    render(<ToolIntakeScreen {...props} bound={[...bound, { id: "p2", path: "/work/beta", name: "Beta" }]} onStarted={vi.fn()} />);
    await user.click(screen.getByRole("radio", { name: "In a project" }));
    const select = screen.getByLabelText("Project with bind");
    await user.selectOptions(select, "/work/acme");
    expect(select).toBeDisabled();
    first.resolve(ok({ path: "/work/acme" }));
    await waitFor(() => expect(select).toBeEnabled());
    expect(select).toHaveValue("/work/acme");
  });

  it("starts on In a project, with the project offered, when one is selected in the list", async () => {
    const bridge = intakeBridge(passing);
    installBridge(bridge);
    render(<ToolIntakeScreen {...props} initialProjectId="p1" onStarted={vi.fn()} />);
    expect(screen.getByRole("radio", { name: "In a project" })).toBeChecked();
    await waitFor(() => expect(bridge.offerWorkflowProject).toHaveBeenCalledWith("p1"));
    await waitFor(() => expect(screen.getByLabelText("Project with bind")).toHaveValue("/work/acme"));
  });
});

describe("the end of a tool run", () => {
  const finished = { state: "ended" as const, end: { reason: "completed" as const, failed_step: null, written: ["brand/logo.svg", "brand/palette.md"] } };
  const standalone = workflowSnapshot({ projectPath: "/runs/1", workflow: "logo-kit", destination: "standalone", ...finished });
  const view = (snapshot = standalone, extra: Partial<Parameters<typeof RunScreen>[0]> = {}) => (
    <RunScreen snapshot={snapshot} definition={tool()} projectName="1" onBack={vi.fn()} onResumed={vi.fn()} {...extra} />
  );
  const bridge = (save = { saved: true as const }) =>
    fakeBridge({
      workflowArtifact: vi.fn(() => Promise.resolve(ok({ artifacts: [] }))),
      saveToolResults: vi.fn(() => Promise.resolve(save)),
      revealToolFolder: vi.fn(() => Promise.resolve({ ok: true as const })),
    });

  it("[spec:app-tools#S15] lists the generated files with Download .zip and Reveal, with no Save to folder", async () => {
    const user = userEvent.setup();
    const fake = bridge();
    installBridge(fake);
    render(view());
    const region = screen.getByRole("region", { name: "Generated files" });
    expect(within(region).getByText("brand/logo.svg")).toBeInTheDocument();
    expect(screen.queryByText("Files written, not committed")).not.toBeInTheDocument();
    await user.click(within(region).getByRole("button", { name: "Download .zip" }));
    await user.click(within(region).getByRole("button", { name: "Reveal" }));
    expect(fake.saveToolResults).toHaveBeenCalledTimes(1);
    expect(fake.saveToolResults).toHaveBeenCalledWith("/runs/1", "logo-kit");
    expect(within(region).queryByRole("button", { name: /Save to folder/ })).not.toBeInTheDocument();
    expect(fake.revealToolFolder).toHaveBeenCalledWith("/runs/1");
  });

  it("says nothing when the save dialog was cancelled, and the reason when the save was refused", async () => {
    const user = userEvent.setup();
    const saveToolResults = vi
      .fn<() => Promise<{ saved: false; cancelled: boolean; message?: string }>>()
      .mockResolvedValueOnce({ saved: false, cancelled: true })
      .mockResolvedValueOnce({ saved: false, cancelled: false, message: "disk full" });
    const fake = { ...bridge(), saveToolResults };
    installBridge(fake);
    render(view());
    await user.click(screen.getByRole("button", { name: "Download .zip" }));
    await waitFor(() => expect(fake.saveToolResults).toHaveBeenCalledTimes(1));
    expect(screen.queryByText("The files were not saved")).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Download .zip" }));
    expect(await screen.findByText("The files were not saved")).toBeInTheDocument();
    expect(screen.getByText("disk full")).toBeInTheDocument();
  });

  it("keeps the project run's list as files written, not committed, with no download", () => {
    installBridge(bridge());
    render(view(workflowSnapshot({ projectPath: "/work/acme", workflow: "logo-kit", destination: "project", ...finished })));
    expect(screen.getByText("Files written, not committed")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Download .zip" })).not.toBeInTheDocument();
  });

  it("[spec:app-tools#S20] offers Run again, and no Resume, when a tool run failed", async () => {
    const user = userEvent.setup();
    installBridge(bridge());
    const onRunAgain = vi.fn();
    const failed = workflowSnapshot({ projectPath: "/runs/1", workflow: "logo-kit", destination: "standalone", state: "ended", end: { reason: "failed", failed_step: "logo-kit" } });
    render(view(failed, { onRunAgain }));
    expect(screen.queryByRole("button", { name: /Resume/ })).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Run again" }));
    expect(onRunAgain).toHaveBeenCalled();
    expect(screen.queryByRole("region", { name: "Generated files" })).not.toBeInTheDocument();
  });
});

describe("Portuguese", () => {
  const pt: AppLanguageState = { choice: "pt-BR", resolved: "pt-BR", systemLanguage: "pt-BR", regionalLocale: "pt-BR", enabled: true };
  const inPt = (ui: React.ReactElement) => render(<LanguageProvider initial={pt}>{ui}</LanguageProvider>);

  it("[spec:app-tools#S13] names the menu and its hints in Portuguese, with the tool names in English", async () => {
    const user = userEvent.setup();
    installBridge(fakeBridge());
    inPt(<ToolsMenu list={ok({ workflows: names })} onPick={vi.fn()} />);
    await user.click(screen.getByRole("button", { name: "Ferramentas" }));
    expect(await screen.findByRole("menuitem", { name: /Logo Kit.*Reconstrói um logo/ })).toBeInTheDocument();
    expect(screen.getByRole("menuitem", { name: /SEO guide/ })).toBeInTheDocument();
  });

  it("[spec:app-tools#S13] words the intake destination and the run end in Portuguese", () => {
    installBridge(intakeBridge(passing));
    inPt(<ToolIntakeScreen definition={tool()} bound={bound} onBack={vi.fn()} onStarted={vi.fn()} />);
    expect(screen.getByRole("radio", { name: "Sem projeto — gerar e baixar" })).toBeChecked();
    expect(screen.getByRole("radio", { name: "Em um projeto" })).toBeInTheDocument();
    expect(screen.getByText("Projeto (opcional)")).toBeInTheDocument();
    cleanup();
    installBridge(fakeBridge({ workflowArtifact: vi.fn(() => Promise.resolve(ok({ artifacts: [] }))) }));
    inPt(
      <RunScreen
        snapshot={workflowSnapshot({ projectPath: "/runs/1", workflow: "logo-kit", destination: "standalone", state: "ended", end: { reason: "completed", failed_step: null, written: ["a.svg"] } })}
        definition={tool()}
        projectName="1"
        onBack={vi.fn()}
        onResumed={vi.fn()}
      />,
    );
    expect(screen.getByRole("button", { name: "Baixar .zip" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Mostrar na pasta" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Salvar em uma pasta…" })).not.toBeInTheDocument();
  });
});
