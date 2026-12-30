// @vitest-environment jsdom
/** The Tools menu, the tool intake and the end of a tool run (ADR-0092). */
import "./setup.js";
import "@testing-library/jest-dom/vitest";
import { cleanup, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { LanguageProvider } from "../../src/renderer/i18n/LanguageProvider.js";
import { ToolIntakeScreen } from "../../src/renderer/tools/ToolIntakeScreen.js";
import { ToolsMenu } from "../../src/renderer/tools/ToolsMenu.js";
import type { AppLanguageState, DevteamBridge, ToolRequest, WorkflowDefinition, WorkflowPreflight, WorkflowStartAnswer } from "../../src/shared/api.js";
import { deferred, detectReport, fail, fakeBridge, installBridge, ok, workflowDefinition, workflowSnapshot } from "./support.js";
import { render, RunScreen } from "./newProjectSupport.js";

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

const openSettings = (user: ReturnType<typeof userEvent.setup>) => user.click(screen.getByRole("button", { name: /More settings/ }));

const bound = [{ id: "p1", path: "/work/acme", name: "Acme" }];

describe("the Tools menu", () => {
  it("[spec:app-run-center#S50] lists the three tools, each with a one-line hint, and picks by name", async () => {
    const user = userEvent.setup();
    const onPick = vi.fn();
    render(<ToolsMenu list={ok({ workflows: names })} onPick={onPick} />);
    await user.click(screen.getByRole("button", { name: "Tools" }));
    expect(await screen.findByRole("menuitem", { name: /Logo Kit.*Vector master, variants and a color board/ })).toBeInTheDocument();
    expect(screen.getByRole("menuitem", { name: /SEO guide.*Search intents, site structure/ })).toBeInTheDocument();
    await user.click(screen.getByRole("menuitem", { name: /Design system.*Tokens, palette and usage guide/ }));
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

const projectTrigger = () => screen.getByRole("button", { name: /^Project with bind/ });
async function pickProject(user: ReturnType<typeof userEvent.setup>, name: string | RegExp) {
  await user.click(projectTrigger());
  await user.click(screen.getByRole("option", { name }));
}
const shownNames = () => screen.queryAllByRole("option").map((option) => option.querySelector("span.block")?.textContent);

describe("the tool intake's project picker", () => {
  const several = [
    { id: "p-zulu", path: "/work/zulu", name: "zulu" },
    { id: "p-beta", path: "/work/beta", name: "Beta" },
    { id: "p-agua", path: "/clients/hidden-folder", name: "Água Viva" },
    { id: "p-one", path: "/north/shop", name: "Loja" },
    { id: "p-two", path: "/south/shop", name: "Loja" },
    { id: "p-ten", path: "/work/ten", name: "Projeto 10" },
    { id: "p-second", path: "/work/second", name: "Projeto 2" },
  ];
  async function open(projects: typeof several, extra: Partial<DevteamBridge> = {}) {
    const user = userEvent.setup();
    const bridge = intakeBridge(passing, extra);
    installBridge(bridge);
    render(<ToolIntakeScreen definition={tool()} bound={projects} onBack={vi.fn()} onStarted={vi.fn()} />);
    await openSettings(user);
    await user.click(screen.getByRole("radio", { name: "Dev Team Agents project" }));
    return { user, bridge };
  }

  it("lists names alone, in alphabetical order, telling equal names apart", async () => {
    const { user } = await open(several);
    expect(projectTrigger()).toHaveTextContent("Choose a project…");
    await user.click(projectTrigger());
    expect(shownNames()).toEqual(["Água Viva", "Beta", "Loja (north)", "Loja (south)", "Projeto 2", "Projeto 10", "zulu"]);
    expect(screen.queryByText("/clients/hidden-folder")).not.toBeInTheDocument();
    for (const option of screen.getAllByRole("option")) expect(option).not.toHaveAttribute("title");
  });

  it("names the picked project the same way in the folded summary and in the busy line", async () => {
    const { user } = await open(several, {
      offerWorkflowProject: vi.fn(() => Promise.resolve(ok({ path: "/south/shop" }))),
      toolPreflight: vi.fn(() => Promise.resolve(ok({ ready: false, checks: [{ id: "idle", ok: false, message: "A run is in progress.", fix: null }] }))),
      workflowBusy: vi.fn(() => Promise.resolve({ busy: true, label: "Design System", external: false })),
    });
    await pickProject(user, /Loja \(south\)/);
    await waitFor(() => expect(screen.getByRole("button", { name: /More settings/ })).toHaveTextContent("Loja (south)"));
    await user.click(screen.getByRole("button", { name: "Add files…" }));
    expect(await screen.findByText(/Project Loja \(south\) is busy with/)).toBeInTheDocument();
  });

  it("filters by the shown name without case or accents, never by the path, and says when nothing matches", async () => {
    const { user } = await open(several);
    await user.click(projectTrigger());
    const search = screen.getByRole("combobox", { name: "Search projects" });
    await user.type(search, "AGUA");
    expect(screen.getAllByRole("option")).toHaveLength(1);
    expect(screen.getByRole("option", { name: /Água Viva/ })).toBeInTheDocument();
    await user.clear(search);
    await user.type(search, "hidden");
    expect(screen.queryByRole("option")).not.toBeInTheDocument();
    expect(screen.getByText("No projects found")).toBeInTheDocument();
  });

  it("chooses with the keyboard, returns the focus to the trigger, and leaves it on Escape", async () => {
    const { user, bridge } = await open(several);
    projectTrigger().focus();
    await user.keyboard("{Enter}");
    await user.keyboard("{ArrowDown}{Enter}");
    expect(bridge.offerWorkflowProject).toHaveBeenCalledWith("p-beta");
    await waitFor(() => expect(projectTrigger()).toHaveFocus());
    await user.keyboard("{Enter}{Escape}");
    await waitFor(() => expect(projectTrigger()).toHaveFocus());
  });

  it("shows the folder's name for a chosen folder that is not listed", async () => {
    const { user } = await open(several, { chooseWorkflowFolder: vi.fn(() => Promise.resolve({ chosen: true as const, path: "/elsewhere/new-site" })) });
    await user.click(screen.getByRole("button", { name: "Choose folder…" }));
    await waitFor(() => expect(projectTrigger()).toHaveTextContent("new-site"));
    expect(screen.getByText("/elsewhere/new-site")).toBeInTheDocument();
  });

  it("opens on an empty list and says there is no project", async () => {
    const { user } = await open([]);
    await user.click(projectTrigger());
    expect(screen.queryByRole("option")).not.toBeInTheDocument();
    // Under the field and in the open list.
    expect(screen.getAllByText(/No project is bound in this app yet/)).toHaveLength(2);
  });
});

describe("the tool intake", () => {
  const props = { definition: tool(), bound, onBack: vi.fn() };

  it("[spec:app-run-center#S12][spec:app-run-center#S20] defaults to no project, asks no folder, and starts a standalone run once a file is added and the checks pass", async () => {
    const user = userEvent.setup();
    const bridge = intakeBridge(passing);
    installBridge(bridge);
    const onStarted = vi.fn();
    render(<ToolIntakeScreen {...props} onStarted={onStarted} />);

    await openSettings(user);
    expect(screen.getByRole("radio", { name: "No project, just download" })).toBeChecked();
    expect(screen.queryByLabelText(/Project with bind/)).not.toBeInTheDocument();
    // No helper paragraph under the Project or AI tool blocks.
    expect(screen.queryByText(/not committed/)).not.toBeInTheDocument();
    const start = screen.getByRole("button", { name: "Start" });
    expect(start).toBeDisabled();
    await waitFor(() => expect(bridge.workflowDetect).toHaveBeenCalledWith(null));

    const files = screen.getByRole("region", { name: "Logo references" });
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
    // The run's name defaults to the tool and the first file.
    expect(sent).toEqual({ workflow: "logo-kit", destination: "standalone", provider: "claude", inputs: { "logo-reference": ["f1"] }, options: {}, label: "Logo Kit · mark.png" });
    expect(sent).not.toHaveProperty("path");
  });

  it("[spec:app-tools#S3] puts the files first with no step numbers, then the privacy note, then the folded More settings", async () => {
    const user = userEvent.setup();
    installBridge(intakeBridge(passing));
    render(<ToolIntakeScreen {...props} onStarted={vi.fn()} />);
    const files = screen.getByRole("region", { name: "Logo references" });
    const trigger = screen.getByRole("button", { name: /More settings/ });
    expect(files.compareDocumentPosition(trigger) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(screen.getByText(/Add the client files and press Start\./)).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: /^\d\. / })).not.toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: /^\d+\./ })).not.toBeInTheDocument();
    expect(trigger).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByRole("radio", { name: "Dev Team Agents project" })).not.toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "AI tool", level: 3 })).not.toBeInTheDocument();
    // Summary: no project, and the detected tool.
    await waitFor(() => expect(trigger).toHaveTextContent(/No project.*Claude/));
    await user.click(trigger);
    expect(trigger).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByRole("heading", { name: "AI tool", level: 3 })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Project (optional)" })).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: "Dev Team Agents project" })).toBeInTheDocument();
  });

  it("[spec:app-tools#S3] opens the settings by itself when no AI tool is usable, and lets the reader close them", async () => {
    const user = userEvent.setup();
    const none = detectReport();
    installBridge(
      intakeBridge(passing, {
        workflowDetect: vi.fn(() => Promise.resolve(ok({ ...none, providers: { ...none.providers, installed: [], suggested: null } }))),
      }),
    );
    render(<ToolIntakeScreen {...props} onStarted={vi.fn()} />);
    const trigger = screen.getByRole("button", { name: /More settings/ });
    await waitFor(() => expect(trigger).toHaveAttribute("aria-expanded", "true"));
    expect(trigger).toHaveTextContent(/No AI tool/);
    expect(trigger).toHaveTextContent(/needs attention/);
    await user.click(trigger);
    expect(trigger).toHaveAttribute("aria-expanded", "false");
  });

  it("[spec:app-tools#S3] names the picked project in the summary of the folded settings", async () => {
    const user = userEvent.setup();
    installBridge(intakeBridge(passing));
    render(<ToolIntakeScreen {...props} onStarted={vi.fn()} />);
    const trigger = screen.getByRole("button", { name: /More settings/ });
    await openSettings(user);
    await user.click(screen.getByRole("radio", { name: "Dev Team Agents project" }));
    expect(trigger).toHaveTextContent(/Dev Team Agents project/);
    await pickProject(user, "Acme");
    await waitFor(() => expect(trigger).toHaveTextContent(/Acme/));
  });

  it("[spec:app-tools#S3] opens by itself on load when Dev Team Agents project has no project to wait for", () => {
    installBridge(intakeBridge(passing));
    render(<ToolIntakeScreen {...props} initialProjectId="nobody" onStarted={vi.fn()} />);
    expect(screen.getByRole("button", { name: /More settings/ })).toHaveAttribute("aria-expanded", "true");
  });

  it("does not open on load while detection is pending, and opens when it finds no AI tool", async () => {
    const pending = deferred<ReturnType<typeof ok<ReturnType<typeof detectReport>>>>();
    installBridge(intakeBridge(passing, { workflowDetect: vi.fn(() => pending.promise) }));
    render(<ToolIntakeScreen {...props} onStarted={vi.fn()} />);
    const trigger = screen.getByRole("button", { name: /More settings/ });
    expect(trigger).toHaveAttribute("aria-expanded", "false");
    const none = detectReport();
    pending.resolve(ok({ ...none, providers: { ...none.providers, installed: [], suggested: null } }));
    await waitFor(() => expect(trigger).toHaveAttribute("aria-expanded", "true"));
  });

  it("[spec:app-tools#S3] opens by itself when a block starts after the reader closed the settings, and again after closing them", async () => {
    const user = userEvent.setup();
    const preflight = vi.fn((request: { inputs: Record<string, readonly string[]> }) =>
      Promise.resolve(ok((request.inputs["logo-reference"]?.length ?? 0) > 0 ? workspaceFailed : passing)),
    );
    installBridge(intakeBridge(passing, { toolPreflight: preflight }));
    render(<ToolIntakeScreen {...props} onStarted={vi.fn()} />);
    const trigger = screen.getByRole("button", { name: /More settings/ });
    await user.click(trigger);
    await user.click(trigger);
    expect(trigger).toHaveAttribute("aria-expanded", "false");
    // Adding a file makes the workspace check fail: the closed section opens by itself.
    await user.click(within(screen.getByRole("region", { name: "Logo references" })).getByRole("button", { name: "Add files…" }));
    await waitFor(() => expect(trigger).toHaveAttribute("aria-expanded", "true"));
    expect(await screen.findByText("The results folder is not writable.")).toBeInTheDocument();
  });

  it("keeps the attention cue and says where to look once the reader closes a blocked settings panel", async () => {
    const user = userEvent.setup();
    const none = detectReport();
    installBridge(
      intakeBridge(passing, {
        workflowDetect: vi.fn(() => Promise.resolve(ok({ ...none, providers: { ...none.providers, installed: [], suggested: null } }))),
      }),
    );
    render(<ToolIntakeScreen {...props} onStarted={vi.fn()} />);
    const trigger = screen.getByRole("button", { name: /More settings/ });
    await waitFor(() => expect(trigger).toHaveAttribute("aria-expanded", "true"));
    expect(screen.getByText(/not ready yet/)).not.toHaveTextContent(/Open More settings/);
    await user.click(trigger);
    expect(trigger).toHaveAttribute("aria-expanded", "false");
    expect(trigger).toHaveTextContent(/More settings, needs attention: No project, No AI tool/);
    expect(screen.getByRole("button", { name: /More settings, needs attention/ })).toBe(trigger);
    expect(screen.getByText(/not ready yet/)).toHaveTextContent(/not ready yet\. Open More settings to fix it\./);
    expect(screen.getByRole("button", { name: "Start" })).toBeDisabled();
  });

  it("orders the files, then the privacy note, then the More settings trigger", () => {
    installBridge(intakeBridge(passing));
    render(<ToolIntakeScreen {...props} onStarted={vi.fn()} />);
    const files = screen.getByRole("region", { name: "Logo references" });
    const note = screen.getByText("These files are copied into the project and kept out of git.");
    const trigger = screen.getByRole("button", { name: /More settings/ });
    expect(files.compareDocumentPosition(note) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(note.compareDocumentPosition(trigger) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("keeps Start off and shows the failed workspace check with its fix", async () => {
    const user = userEvent.setup();
    installBridge(intakeBridge(workspaceFailed));
    render(<ToolIntakeScreen {...props} onStarted={vi.fn()} />);
    const files = screen.getByRole("region", { name: "Logo references" });
    await user.click(within(files).getByRole("button", { name: "Add files…" }));
    expect(await screen.findByText("The results folder is not writable.")).toBeInTheDocument();
    expect(screen.getByText(/Check the permissions/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Start" })).toBeDisabled();
  });

  it("shows the project picker for Dev Team Agents project, offers the picked project, and sends its folder", async () => {
    const user = userEvent.setup();
    const bridge = intakeBridge({ ready: true, checks: [{ id: "folder", ok: true, message: "ok", fix: null }] });
    installBridge(bridge);
    render(<ToolIntakeScreen {...props} onStarted={vi.fn()} />);
    await openSettings(user);
    await user.click(screen.getByRole("radio", { name: "Dev Team Agents project" }));
    await pickProject(user, "Acme");
    expect(bridge.offerWorkflowProject).toHaveBeenCalledWith("p1");
    const files = screen.getByRole("region", { name: "Logo references" });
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
    await openSettings(user);
    await user.click(screen.getByRole("radio", { name: "Dev Team Agents project" }));
    await pickProject(user, "Acme");
    await waitFor(() => expect(bridge.workflowDetect).toHaveBeenLastCalledWith("/work/acme"));
    await user.click(screen.getByRole("radio", { name: "No project, just download" }));
    await waitFor(() => expect(bridge.workflowDetect).toHaveBeenLastCalledWith(null));
    expect(screen.getByRole("radio", { name: /claude/i })).toBeChecked();
  });

  it("waits for a project offer: the select is off while it is in flight, and an older answer never wins", async () => {
    const user = userEvent.setup();
    const first = deferred<ReturnType<typeof ok<{ path: string }>>>();
    const bridge = intakeBridge(passing, { offerWorkflowProject: vi.fn(() => first.promise) });
    installBridge(bridge);
    render(<ToolIntakeScreen {...props} bound={[...bound, { id: "p2", path: "/work/beta", name: "Beta" }]} onStarted={vi.fn()} />);
    await openSettings(user);
    await user.click(screen.getByRole("radio", { name: "Dev Team Agents project" }));
    const trigger = projectTrigger();
    await pickProject(user, "Acme");
    expect(trigger).toBeDisabled();
    first.resolve(ok({ path: "/work/acme" }));
    await waitFor(() => expect(trigger).toBeEnabled());
    expect(trigger).toHaveTextContent("Acme");
    await waitFor(() => expect(trigger).toHaveFocus());
  });

  it("starts on Dev Team Agents project, with the project offered, when one is selected in the list", async () => {
    const bridge = intakeBridge(passing);
    installBridge(bridge);
    render(<ToolIntakeScreen {...props} initialProjectId="p1" onStarted={vi.fn()} />);
    const trigger = screen.getByRole("button", { name: /More settings/ });
    // The offer is a wait, not a block: the settings stay folded while it resolves and after.
    expect(trigger).toHaveAttribute("aria-expanded", "false");
    await openSettings(userEvent.setup());
    expect(screen.getByRole("radio", { name: "Dev Team Agents project" })).toBeChecked();
    await waitFor(() => expect(bridge.offerWorkflowProject).toHaveBeenCalledWith("p1"));
    await waitFor(() => expect(projectTrigger()).toHaveTextContent("Acme"));
    expect(trigger).toHaveAttribute("aria-expanded", "true");
    expect(trigger).toHaveTextContent(/Acme/);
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

  const withFiles = (save = { saved: true as const }) =>
    fakeBridge({
      ...bridge(save),
      workflowArtifact: vi.fn(() => Promise.resolve(ok({ artifacts: [{ key: "logo", path: "/runs/1/brand/logo.svg", kind: "image" as const, content: null }] }))),
    });

  it("[spec:app-tools#S15] lists the generated files as cards, with Download .zip and Show in folder, and no Save to folder", async () => {
    const user = userEvent.setup();
    const fake = withFiles();
    installBridge(fake);
    render(view());
    const region = await screen.findByRole("region", { name: /Files produced/ });
    expect(await within(region).findByText("logo.svg")).toBeInTheDocument();
    expect(within(region).getByText("Show in folder opens the run folder")).toBeInTheDocument();
    expect(screen.queryByText("Files written, not committed")).not.toBeInTheDocument();
    // The two actions are in the header, beside the run's other actions.
    await user.click(screen.getByRole("button", { name: "Download .zip" }));
    await user.click(screen.getByRole("button", { name: "Show in folder" }));
    expect(fake.saveToolResults).toHaveBeenCalledTimes(1);
    expect(fake.saveToolResults).toHaveBeenCalledWith("/runs/1", "logo-kit");
    expect(screen.queryByRole("button", { name: /Save to folder/ })).not.toBeInTheDocument();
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

  it("keeps the project run's files in the project folder, with no download", async () => {
    installBridge(withFiles());
    render(view(workflowSnapshot({ projectPath: "/work/acme", workflow: "logo-kit", destination: "project", ...finished })));
    expect(await screen.findByText("Show in folder opens the project folder")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Download .zip" })).not.toBeInTheDocument();
  });

  it("[spec:app-tools#S20] offers Run again, and no Resume, when a tool run failed", async () => {
    const user = userEvent.setup();
    installBridge(bridge());
    const onRunAgain = vi.fn();
    const failed = workflowSnapshot({ projectPath: "/runs/1", workflow: "logo-kit", destination: "standalone", state: "ended", end: { reason: "failed", failed_step: "logo-kit" } });
    render(view(failed, { onRunAgain }));
    expect(screen.queryByRole("button", { name: /Resume/ })).not.toBeInTheDocument();
    // The header and the failure notice both offer it.
    await user.click(screen.getAllByRole("button", { name: "Run again" })[0]!);
    expect(onRunAgain).toHaveBeenCalled();
    // A failed run says it wrote nothing, with no cards.
    expect(await screen.findByText("This run did not write any files.")).toBeInTheDocument();
    expect(within(screen.getByRole("region", { name: "Files produced" })).queryByRole("list")).not.toBeInTheDocument();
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
    expect(await screen.findByRole("menuitem", { name: /Logo Kit.*SVG vetorial, variações/ })).toBeInTheDocument();
    expect(screen.getByRole("menuitem", { name: /SEO guide/ })).toBeInTheDocument();
  });

  it("[spec:app-tools#S13] words the no-tool chip, the hint and the project chip in Portuguese", async () => {
    const none = detectReport();
    installBridge(
      intakeBridge(passing, {
        workflowDetect: vi.fn(() => Promise.resolve(ok({ ...none, providers: { ...none.providers, installed: [], suggested: null } }))),
      }),
    );
    const user = userEvent.setup();
    inPt(<ToolIntakeScreen definition={tool()} bound={bound} onBack={vi.fn()} onStarted={vi.fn()} />);
    const trigger = screen.getByRole("button", { name: /Mais configurações/ });
    await waitFor(() => expect(trigger).toHaveAttribute("aria-expanded", "true"));
    expect(trigger).toHaveTextContent(/Sem projeto/);
    expect(trigger).toHaveTextContent(/Sem ferramenta de IA/);
    expect(screen.getByRole("radio", { name: "Sem projeto, só baixar" })).toBeChecked();
    await user.click(screen.getByRole("radio", { name: "Projeto do Dev Team Agents" }));
    expect(trigger).toHaveTextContent(/Projeto do Dev Team Agents/);
    await user.click(trigger);
    expect(screen.getByText(/ainda não está|ainda não estão/)).toHaveTextContent(/Abra Mais configurações para corrigir\./);
  });

  it("[spec:app-tools#S13] [spec:app-run-center#S60] words the intake destination and the run end in Portuguese", async () => {
    const user = userEvent.setup();
    installBridge(intakeBridge(passing));
    inPt(<ToolIntakeScreen definition={tool()} bound={bound} onBack={vi.fn()} onStarted={vi.fn()} />);
    expect(screen.getByRole("button", { name: /Mais configurações/ })).toHaveAttribute("aria-expanded", "false");
    expect(screen.getByRole("button", { name: /Mais configurações/ })).toHaveTextContent(/Sem projeto/);
    await waitFor(() => expect(screen.getByRole("button", { name: /Mais configurações/ })).toHaveTextContent(/Claude/));
    await user.click(screen.getByRole("button", { name: /Mais configurações/ }));
    expect(screen.getByRole("radio", { name: "Sem projeto, só baixar" })).toBeChecked();
    expect(screen.getByRole("radio", { name: "Projeto do Dev Team Agents" })).toBeInTheDocument();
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
