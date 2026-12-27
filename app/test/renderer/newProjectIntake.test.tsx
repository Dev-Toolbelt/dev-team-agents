// @vitest-environment jsdom
/** The New project intake screen: the form, its preflight, the file cards and their previews. */
import "./setup.js";
import "@testing-library/jest-dom/vitest";
import { act, cleanup, configure, renderHook, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { setAppLanguageState } from "../../src/renderer/i18n/languageStore.js";
import { SectionTitle } from "../../src/renderer/newProject/SectionTitle.js";
import { IntakeScreen } from "../../src/renderer/newProject/IntakeScreen.js";
import { ProviderChoice } from "../../src/renderer/newProject/ProviderChoice.js";
import type { DetectedProvider, DetectReport, HeadlessWhy, ProviderReason } from "../../src/shared/api.js";
import { LanguageProvider } from "../../src/renderer/i18n/LanguageProvider.js";
import { PROVIDERS, type Provider } from "../../src/shared/providers.js";
import { usePreflight } from "../../src/renderer/newProject/usePreflight.js";
import type { WorkflowPreflight, WorkflowRequest } from "../../src/shared/api.js";
import { deferred, detectReport, fail, fakeBridge, installBridge, ok, workflowDefinition, workflowSnapshot } from "./support.js";
import { render, ready, githubMissing, intakeBridge, fillIntake, PNG, cardsBridge } from "./newProjectSupport.js";

configure({ asyncUtilTimeout: 4000 });

// Sizes follow the computer's regional format, so the tests that read one name theirs.
beforeEach(() => {
  setAppLanguageState({ choice: "auto", resolved: "en", systemLanguage: "en", regionalLocale: "en-US", enabled: true });
});

afterEach(() => {
  setAppLanguageState(null);
  cleanup();
  vi.restoreAllMocks();
});

describe("the intake screen", () => {
  const props = {
    definition: workflowDefinition(),
    onBack: vi.fn(),
    onStarted: vi.fn(),
  };

  it("keeps Start disabled until preflight says ready, then starts the run", async () => {
    const user = userEvent.setup();
    const bridge = intakeBridge(ready);
    installBridge(bridge);
    const onStarted = vi.fn();
    render(
      <IntakeScreen
        {...props}
        onStarted={onStarted}
        onOpenIntegrations={undefined}
      />,
    );

    const start = screen.getByRole("button", { name: "Start" });
    expect(start).toBeDisabled();
    await fillIntake(user);
    // Folder, tool (preselected), repository and the one minimum: the checks run and each
    // section says so in its own title. A check that passed is not listed anywhere.
    await waitFor(() =>
      expect(within(screen.getByRole("region", { name: "1. Project" })).getByText("ready")).toBeInTheDocument(),
    );
    expect(screen.queryByText(/Git identity is set\./)).not.toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: /Before you start/ })).not.toBeInTheDocument();
    await waitFor(() => expect(start).toBeEnabled());

    expect(bridge.workflowPreflight).toHaveBeenCalledWith({
      workflow: "static-site",
      path: "/work/site",
      provider: "claude",
      repository: "acme/site",
      visibility: "private",
      mode: "link",
      inputs: { briefing: ["f1"], logo: [] },
      options: {},
    });

    const snapshot = workflowSnapshot();
    vi.mocked(bridge.workflowStart).mockResolvedValue({
      started: true,
      snapshot,
    });
    await user.click(start);
    expect(bridge.workflowStart).toHaveBeenCalledTimes(1);
    expect(onStarted).toHaveBeenCalledWith(snapshot, '');
  });

  it("hands the typed project name to the caller, trimmed, and a blank one as none", async () => {
    const user = userEvent.setup();
    const bridge = intakeBridge(ready);
    installBridge(bridge);
    const onStarted = vi.fn();
    render(<IntakeScreen {...props} onStarted={onStarted} onOpenIntegrations={undefined} />);
    await fillIntake(user);
    const start = screen.getByRole("button", { name: "Start" });
    await waitFor(() => expect(start).toBeEnabled());

    const name = screen.getByRole("textbox", { name: "Project name" });
    expect(name).toHaveAttribute("placeholder", "site");
    await user.type(name, "  ");
    expect(start).toBeEnabled();
    await user.clear(name);
    await user.type(name, "  Bazar do Kildim  ");
    const snapshot = workflowSnapshot();
    vi.mocked(bridge.workflowStart).mockResolvedValue({ started: true, snapshot });
    await user.click(start);
    expect(onStarted).toHaveBeenCalledWith(snapshot, "Bazar do Kildim");
    // The name is the app's, never part of what the CLI is asked to run.
    expect(JSON.stringify(vi.mocked(bridge.workflowStart).mock.calls[0]?.[0])).not.toContain("Bazar");
  });

  it('shows what was refused, the privacy sentence and each file as a card, and no "What will run" section', async () => {
    const user = userEvent.setup();
    installBridge(intakeBridge(ready));
    render(<IntakeScreen {...props} onOpenIntegrations={undefined} />);
    await fillIntake(user);

    expect(
      screen.getByText("notes.exe: not an accepted type"),
    ).toBeInTheDocument();
    expect(
      screen.getByText(
        "These files are copied into the project and kept out of git.",
      ),
    ).toBeInTheDocument();
    expect(screen.queryByText("What will run")).not.toBeInTheDocument();
    expect(screen.queryByText(/about \d+ min/i)).not.toBeInTheDocument();
    expect(screen.getByText("2.0 KB")).toBeInTheDocument();
    expect(screen.getByText("PDF")).toBeInTheDocument();
    await user.click(
      screen.getByRole("button", { name: "Remove briefing.pdf" }),
    );
    expect(screen.queryByText("briefing.pdf")).not.toBeInTheDocument();
  });

  it("flags a malformed repository inline and keeps Private as the default", async () => {
    const user = userEvent.setup();
    installBridge(intakeBridge(ready));
    render(<IntakeScreen {...props} onOpenIntegrations={undefined} />);
    await user.type(await screen.findByLabelText("GitHub repository"), "not a repo");
    expect(screen.getByText(/Use the form owner\/name/)).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: "Private" })).toBeChecked();
  });

  it("shows a failed GitHub check with its fix and a way to Integrations, and Start stays off", async () => {
    const user = userEvent.setup();
    installBridge(intakeBridge(githubMissing));
    const onOpenIntegrations = vi.fn();
    render(<IntakeScreen {...props} onOpenIntegrations={onOpenIntegrations} />);
    await fillIntake(user);

    expect(
      await screen.findByText(/GitHub is not connected\./),
    ).toBeInTheDocument();
    expect(
      screen.getByText("Connect GitHub in Integrations."),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Start" })).toBeDisabled();
    await user.click(screen.getByRole("button", { name: "Open Integrations" }));
    expect(onOpenIntegrations).toHaveBeenCalledTimes(1);
  });

  it("never runs two preflights at once, and re-runs once for a change made meanwhile", async () => {
    const user = userEvent.setup();
    const first = deferred<ReturnType<typeof ok<WorkflowPreflight>>>();
    const bridge = intakeBridge(ready);
    vi.mocked(bridge.workflowPreflight).mockImplementationOnce(
      () => first.promise,
    );
    installBridge(bridge);
    render(<IntakeScreen {...props} onOpenIntegrations={undefined} />);
    await fillIntake(user);

    await waitFor(() =>
      expect(bridge.workflowPreflight).toHaveBeenCalledTimes(1),
    );
    await user.type(await screen.findByLabelText("GitHub repository"), "x");
    // The change waits out the debounce, but the first call has not returned: no second call yet.
    await new Promise((resolve) => setTimeout(resolve, 700));
    expect(bridge.workflowPreflight).toHaveBeenCalledTimes(1);
    first.resolve(ok(ready));
    await waitFor(() =>
      expect(bridge.workflowPreflight).toHaveBeenCalledTimes(2),
    );
    expect(
      vi.mocked(bridge.workflowPreflight).mock.calls[1]?.[0].repository,
    ).toBe("acme/sitex");
  });

  it("turns a refused start into a toast that stays", async () => {
    const user = userEvent.setup();
    const bridge = intakeBridge(ready);
    vi.mocked(bridge.workflowStart).mockResolvedValue({
      started: false,
      message: "a run is already going in this folder",
    });
    installBridge(bridge);
    render(<IntakeScreen {...props} onOpenIntegrations={undefined} />);
    await fillIntake(user);
    const start = screen.getByRole("button", { name: "Start" });
    await waitFor(() => expect(start).toBeEnabled());
    await user.click(start);
    expect(
      await screen.findByText("a run is already going in this folder"),
    ).toBeInTheDocument();
  });
});

describe("a failed look for AI tools", () => {
  it("offers Try again, which looks again without choosing the folder a second time", async () => {
    const user = userEvent.setup();
    const bridge = intakeBridge(ready);
    vi.mocked(bridge.workflowDetect).mockResolvedValueOnce(fail("the CLI did not answer"));
    installBridge(bridge);
    render(
      <IntakeScreen
        definition={workflowDefinition()}
        onBack={vi.fn()}
        onStarted={vi.fn()}
        onOpenIntegrations={undefined}
      />,
    );
    await user.click(screen.getByRole("button", { name: "Choose folder…" }));
    expect(await screen.findByText("the CLI did not answer")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(bridge.workflowDetect).toHaveBeenCalledTimes(2));
    await waitFor(() =>
      expect(screen.queryByText("the CLI did not answer")).not.toBeInTheDocument(),
    );
    expect(bridge.chooseWorkflowFolder).toHaveBeenCalledTimes(1);
  });
});

/** What the three describes below render the screen with. */
const props = {
  definition: workflowDefinition(),
  onBack: vi.fn(),
  onStarted: vi.fn(),
  onOpenIntegrations: undefined,
};

describe("sections that validate themselves", () => {
  const failing: WorkflowPreflight = {
    ready: false,
    checks: [
      { id: "folder", ok: true, message: "The folder is new.", fix: null },
      { id: "git", ok: true, message: "git is installed", fix: null },
      { id: "github", ok: false, message: "GitHub is not connected.", fix: "Connect GitHub in Integrations." },
      { id: "provider", ok: true, message: "claude can run workflows.", fix: null },
      { id: "input:briefing", ok: false, message: "briefing.pdf is larger than 25 MB", fix: "Choose a smaller file." },
    ],
  };

  it("shows a failed check inside its own section, with the fix, and lists no check that passed", async () => {
    const user = userEvent.setup();
    const bridge = intakeBridge(failing);
    installBridge(bridge);
    const onOpenIntegrations = vi.fn();
    render(<IntakeScreen {...props} onOpenIntegrations={onOpenIntegrations} />);
    await fillIntake(user);

    const project = screen.getByRole("region", { name: "1. Project" });
    expect(await within(project).findByText("GitHub is not connected.")).toBeInTheDocument();
    expect(within(project).getByText("Connect GitHub in Integrations.")).toBeInTheDocument();
    expect(within(project).getByText("needs attention")).toBeInTheDocument();
    await user.click(within(project).getByRole("button", { name: "Open Integrations" }));
    expect(onOpenIntegrations).toHaveBeenCalledTimes(1);

    const briefing = screen.getByRole("region", { name: "3. Client briefing files" });
    expect(within(briefing).getByText("briefing.pdf is larger than 25 MB")).toBeInTheDocument();
    expect(within(briefing).getByText("Choose a smaller file.")).toBeInTheDocument();
    // The briefing's problem is not repeated in the Project section, and the other way round.
    expect(within(project).queryByText(/larger than 25 MB/)).not.toBeInTheDocument();
    expect(within(briefing).queryByText("GitHub is not connected.")).not.toBeInTheDocument();

    const tool = screen.getByRole("region", { name: "2. AI tool and bind type" });
    expect(within(tool).getByText("ready")).toBeInTheDocument();
    expect(screen.queryByText("claude can run workflows.")).not.toBeInTheDocument();
    expect(screen.queryByText("git is installed")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Start" })).toBeDisabled();

    // Wait for the button first: the pending check's own call must not count as the click's.
    const recheck = await within(project).findByRole("button", { name: "Check again" });
    const before = vi.mocked(bridge.workflowPreflight).mock.calls.length;
    await user.click(recheck);
    await waitFor(() => expect(vi.mocked(bridge.workflowPreflight).mock.calls.length).toBeGreaterThan(before));
  });

  it("says in the AI tool section that the tool is not signed in, with the steps and the command to copy", async () => {
    const user = userEvent.setup();
    const signedOut: WorkflowPreflight = {
      ready: false,
      checks: [
        { id: "provider", ok: true, message: "claude can run workflows.", fix: null },
        {
          id: "provider-auth",
          ok: false,
          message: "Claude Code is not signed in on this machine.",
          fix: "1. Open a terminal.\n2. Run: claude auth login\n3. Come back here and press Check again.",
          command: "claude auth login",
        },
      ],
    };
    const bridge = intakeBridge(signedOut);
    installBridge(bridge);
    const writeText = vi.spyOn(navigator.clipboard, "writeText").mockResolvedValue();
    render(<IntakeScreen {...props} />);
    await fillIntake(user);

    const tool = screen.getByRole("region", { name: "2. AI tool and bind type" });
    expect(await within(tool).findByText("Claude Code is not signed in on this machine.")).toBeInTheDocument();
    expect(within(tool).getByText("needs attention")).toBeInTheDocument();
    // The steps keep their line breaks: one step per line.
    const steps = within(tool).getByText(/1\. Open a terminal\./);
    expect(steps.textContent).toBe("1. Open a terminal.\n2. Run: claude auth login\n3. Come back here and press Check again.");
    expect(steps).toHaveClass("whitespace-pre-line");
    expect(within(tool).getByLabelText("Command")).toHaveTextContent("claude auth login");
    await user.click(within(tool).getByRole("button", { name: "Copy command" }));
    expect(writeText).toHaveBeenCalledWith("claude auth login");
    // The sign-in problem belongs to the tool, not to the project.
    expect(within(screen.getByRole("region", { name: "1. Project" })).queryByText(/not signed in/)).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Start" })).toBeDisabled();

    // While the check for the last field filled in runs, the button reads "Checking…": wait for it to be the button again,
    // and only then count calls, so the pending check's own call is not taken for the click's.
    const recheck = await within(tool).findByRole("button", { name: "Check again" });
    const before = vi.mocked(bridge.workflowPreflight).mock.calls.length;
    await user.click(recheck);
    await waitFor(() => expect(vi.mocked(bridge.workflowPreflight).mock.calls.length).toBeGreaterThan(before));
  });

  it("runs the checks as soon as a folder is chosen, before the rest is filled in", async () => {
    const user = userEvent.setup();
    const bridge = intakeBridge(failing);
    installBridge(bridge);
    render(<IntakeScreen {...props} />);
    // An empty screen shows no mark and no problem: there is nothing to judge yet.
    expect(screen.queryByText("needs attention")).not.toBeInTheDocument();
    expect(screen.queryByText("ready")).not.toBeInTheDocument();
    expect(bridge.workflowPreflight).not.toHaveBeenCalled();

    await user.click(screen.getByRole("button", { name: "Choose folder…" }));
    const project = screen.getByRole("region", { name: "1. Project" });
    expect(await within(project).findByText("GitHub is not connected.")).toBeInTheDocument();
    expect(vi.mocked(bridge.workflowPreflight).mock.calls.at(-1)?.[0]).toMatchObject({ path: "/work/site", repository: "" });
    // No briefing file was added, so its failed check is not shown as a problem yet.
    expect(screen.queryByText(/larger than 25 MB/)).not.toBeInTheDocument();
  });

  it("lists above Start a failed check no section knows, and says in one line why Start is off", async () => {
    const user = userEvent.setup();
    const bridge = intakeBridge({
      ready: false,
      checks: [
        { id: "folder", ok: true, message: "The folder is new.", fix: null },
        { id: "dns", ok: false, message: "The domain is not registered.", fix: "Register it first." },
      ],
    });
    installBridge(bridge);
    render(<IntakeScreen {...props} />);
    // Before anything is filled in: three sections wait (the logo input is optional), in one line.
    expect(screen.getByText("3 items are not ready yet.")).toBeInTheDocument();

    await fillIntake(user);
    // The count follows the check that is still running for the last field filled in: wait for the settled answer.
    expect(await screen.findByText("1 item is not ready yet.")).toBeInTheDocument();
    expect(await screen.findByText("The domain is not registered.")).toBeInTheDocument();
    expect(screen.getByText("Register it first.")).toBeInTheDocument();
    for (const name of ["1. Project", "2. AI tool and bind type", "3. Client briefing files"]) {
      expect(within(screen.getByRole("region", { name })).queryByText("The domain is not registered.")).not.toBeInTheDocument();
    }
    expect(screen.getByRole("button", { name: "Start" })).toBeDisabled();
  });

  it("says so when the checks themselves could not run", async () => {
    const user = userEvent.setup();
    const bridge = intakeBridge(ready);
    vi.mocked(bridge.workflowPreflight).mockResolvedValue(fail("No `devteam` CLI was found on this host."));
    installBridge(bridge);
    render(<IntakeScreen {...props} />);
    await user.click(screen.getByRole("button", { name: "Choose folder…" }));
    expect(await screen.findByText(/No `devteam` CLI was found/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Start" })).toBeDisabled();
  });

  it("asks the workflow's own detect for the tools, never the bind flow's", async () => {
    const user = userEvent.setup();
    const bridge = intakeBridge(ready);
    installBridge(bridge);
    render(<IntakeScreen {...props} />);
    await user.click(screen.getByRole("button", { name: "Choose folder…" }));
    await waitFor(() => expect(bridge.workflowDetect).toHaveBeenCalledWith("/work/site"));
    expect(bridge.detectProject).not.toHaveBeenCalled();
  });
});

describe("the GitHub repository", () => {
  const owners = ok({
    items: [
      // Not in the order the picker shows: an organization comes first here.
      { value: "zeta", label: "zeta", kind: "organization" },
      { value: "octo", label: "octo", kind: "user" },
      { value: "Beta", label: "Beta", kind: "organization" },
      { value: "acme", label: "acme", kind: "organization" },
    ],
    truncated: false,
  });
  const created: WorkflowPreflight = {
    ready: true,
    checks: [{ id: "repository", ok: true, message: "acme/site will be created", fix: null }],
  };

  it("groups the personal account first and the organizations below it in alphabetical order, and sends owner/name once a name is typed", async () => {
    const user = userEvent.setup();
    const bridge = intakeBridge(created);
    vi.mocked(bridge.integrationResources).mockResolvedValue(owners);
    installBridge(bridge);
    render(<IntakeScreen {...props} />);

    const owner = await screen.findByRole("combobox", { name: "Account or organization" });
    expect(bridge.integrationResources).toHaveBeenCalledWith("github", "owners", null);
    const groups = within(owner).getAllByRole("group");
    expect(groups.map((group) => group.getAttribute("label"))).toEqual(["Personal", "Organizations"]);
    expect(groups.map((group) => within(group).getAllByRole("option").map((option) => option.textContent))).toEqual([
      ["octo"],
      ["acme", "Beta", "zeta"],
    ]);
    expect(owner).toHaveValue("octo");

    await user.click(screen.getByRole("button", { name: "Choose folder…" }));
    await user.selectOptions(owner, "acme");
    await user.type(screen.getByRole("textbox", { name: "Repository name" }), "site");
    await waitFor(() =>
      expect(vi.mocked(bridge.workflowPreflight).mock.calls.at(-1)?.[0]).toMatchObject({ repository: "acme/site" }),
    );
    // What the check found is said under the field: a new repository, or one that will be reused.
    expect(await screen.findByText("acme/site will be created")).toBeInTheDocument();
  });

  it("shows no Personal group when every account is an organization, and picks the first one alphabetically", async () => {
    const bridge = intakeBridge(created);
    vi.mocked(bridge.integrationResources).mockResolvedValue(
      ok({
        items: [
          { value: "zeta", label: "zeta", kind: "organization" },
          { value: "acme", label: "acme", kind: "organization" },
        ],
        truncated: false,
      }),
    );
    installBridge(bridge);
    render(<IntakeScreen {...props} />);
    const owner = await screen.findByRole("combobox", { name: "Account or organization" });
    expect(within(owner).getAllByRole("group").map((group) => group.getAttribute("label"))).toEqual(["Organizations"]);
    await waitFor(() => expect(owner).toHaveValue("acme"));
  });

  it("flags a name GitHub would refuse and sends no repository for it", async () => {
    const user = userEvent.setup();
    const bridge = intakeBridge(created);
    vi.mocked(bridge.integrationResources).mockResolvedValue(owners);
    installBridge(bridge);
    render(<IntakeScreen {...props} />);
    await screen.findByRole("combobox", { name: "Account or organization" });
    await user.click(screen.getByRole("button", { name: "Choose folder…" }));
    const name = screen.getByRole("textbox", { name: "Repository name" });
    await user.type(name, "my site!");
    expect(name).toBeInvalid();
    expect(screen.getByText("Use letters, digits, hyphens, dots and underscores.")).toBeInTheDocument();
    await waitFor(() => expect(bridge.workflowPreflight).toHaveBeenCalled());
    expect(vi.mocked(bridge.workflowPreflight).mock.calls.at(-1)?.[0]).toMatchObject({ repository: "" });
  });

  it("keeps a name typed while the accounts load, in the same field, and picks the personal account when they arrive", async () => {
    const user = userEvent.setup();
    const bridge = intakeBridge(created);
    const list = deferred<typeof owners>();
    vi.mocked(bridge.integrationResources).mockReturnValue(list.promise);
    installBridge(bridge);
    render(<IntakeScreen {...props} />);

    const name = screen.getByRole("textbox", { name: "Repository name" });
    expect(screen.getByRole("combobox", { name: "Account or organization" })).toBeDisabled();
    await user.click(screen.getByRole("button", { name: "Choose folder…" }));
    await user.type(name, "site");
    expect(name).toHaveFocus();

    await act(async () => {
      list.resolve(owners);
      await list.promise;
    });
    // The same input element is still there, with its text and the focus.
    expect(screen.getByRole("textbox", { name: "Repository name" })).toBe(name);
    expect(name).toHaveValue("site");
    expect(name).toHaveFocus();
    expect(screen.getByRole("combobox", { name: "Account or organization" })).toHaveValue("octo");
    await waitFor(() =>
      expect(vi.mocked(bridge.workflowPreflight).mock.calls.at(-1)?.[0]).toMatchObject({ repository: "octo/site" }),
    );
  });

  it("takes owner/name pasted into the name field when the owner is one of the accounts", async () => {
    const user = userEvent.setup();
    const bridge = intakeBridge(created);
    vi.mocked(bridge.integrationResources).mockResolvedValue(owners);
    installBridge(bridge);
    render(<IntakeScreen {...props} />);
    const owner = await screen.findByRole("combobox", { name: "Account or organization" });
    await waitFor(() => expect(owner).toHaveValue("octo"));
    await user.click(screen.getByRole("button", { name: "Choose folder…" }));
    const name = screen.getByRole("textbox", { name: "Repository name" });
    await user.click(name);
    await user.paste("acme/site");
    expect(owner).toHaveValue("acme");
    expect(name).toHaveValue("site");
  });

  it("falls back to typing owner/name when the accounts cannot be listed", async () => {
    const bridge = intakeBridge(ready);
    vi.mocked(bridge.integrationResources).mockResolvedValue(fail("GitHub is not connected"));
    installBridge(bridge);
    render(<IntakeScreen {...props} />);
    expect(await screen.findByText(/could not be listed, so type the repository as owner\/name/)).toBeInTheDocument();
    expect(screen.getByLabelText("GitHub repository")).toHaveAttribute("placeholder", "owner/name");
    expect(screen.queryByRole("combobox", { name: "Account or organization" })).not.toBeInTheDocument();
  });
});

describe("opening a chosen file", () => {
  it("[spec:app-run-center#S51] gives a document the icon of its kind, a thumbnail to an image only, and opens each from its card", async () => {
    const user = userEvent.setup();
    const preview = vi.fn<(id: string) => Promise<{ ok: true; dataUrl: string }>>(() => Promise.resolve({ ok: true, dataUrl: PNG }));
    const bridge = cardsBridge(preview);
    installBridge(bridge);
    render(<IntakeScreen {...props} />);

    const briefing = screen.getByRole("region", { name: "3. Client briefing files" });
    await user.click(within(briefing).getByRole("button", { name: "Add files…" }));
    const logos = screen.getByRole("region", { name: "4. Logo references" });
    await user.click(within(logos).getByRole("button", { name: "Add files…" }));

    await waitFor(() => expect(within(logos).getByRole("listitem")).toHaveAttribute("data-preview", "image"));
    // The PDF is never sent for a thumbnail: its card is the PDF icon.
    expect(within(briefing).getByRole("listitem")).toHaveAttribute("data-preview", "icon");
    expect(preview.mock.calls.map((call) => call[0])).toEqual(["img1"]);

    await user.click(within(logos).getByRole("button", { name: "Open logo.png" }));
    await user.click(within(briefing).getByRole("button", { name: "Open briefing.pdf" }));
    expect(vi.mocked(bridge.openWorkflowInput).mock.calls).toEqual([
      ["img1", "preview"],
      ["doc1", "preview"],
    ]);
  });
});

describe("usePreflight", () => {
  const request = (repository: string): WorkflowRequest => ({
    workflow: "static-site",
    path: "/work/site",
    provider: "claude",
    repository,
    visibility: "private",
    mode: "link",
    inputs: { briefing: ["f1"] },
    options: {},
  });

  it("does not call a request ready again, on returning to an earlier value, until the new check answers", async () => {
    const second = deferred<ReturnType<typeof ok<WorkflowPreflight>>>();
    const preflight = vi
      .fn()
      .mockResolvedValueOnce(ok(ready))
      .mockImplementationOnce(() => second.promise);
    installBridge(fakeBridge({ workflowPreflight: preflight }));
    const initial: { value: WorkflowRequest | null } = {
      value: request("acme/site"),
    };
    const { result, rerender } = renderHook(
      ({ value }: { value: WorkflowRequest | null }) => usePreflight(value),
      {
        initialProps: initial,
      },
    );
    await waitFor(() => expect(result.current.ready).toBe(true));

    rerender({ value: null });
    expect(result.current.ready).toBe(false);
    rerender({ value: request("acme/site") });
    expect(result.current.ready).toBe(false);
    expect(result.current.checking).toBe(true);
    await waitFor(() => expect(preflight).toHaveBeenCalledTimes(2));
    expect(result.current.ready).toBe(false);

    await act(async () => {
      second.resolve(ok(ready));
      await second.promise;
    });
    await waitFor(() => expect(result.current.ready).toBe(true));
  });

  it("drops the answer of a check that was in flight when recheck was pressed", async () => {
    const first = deferred<ReturnType<typeof ok<WorkflowPreflight>>>();
    const second = deferred<ReturnType<typeof ok<WorkflowPreflight>>>();
    const preflight = vi
      .fn()
      .mockImplementationOnce(() => first.promise)
      .mockImplementationOnce(() => second.promise);
    installBridge(fakeBridge({ workflowPreflight: preflight }));
    const { result } = renderHook(() => usePreflight(request("acme/site")));
    await waitFor(() => expect(preflight).toHaveBeenCalledTimes(1));

    act(() => result.current.recheck());
    await act(async () => {
      first.resolve(ok(ready));
      await first.promise;
    });
    // The first answer was asked for before the recheck: it must not land as current.
    await waitFor(() => expect(preflight).toHaveBeenCalledTimes(2));
    expect(result.current.ready).toBe(false);
    expect(result.current.checking).toBe(true);

    await act(async () => {
      second.resolve(ok(githubMissing));
      await second.promise;
    });
    await waitFor(() => expect(result.current.checking).toBe(false));
    expect(result.current.ready).toBe(false);
    expect(
      result.current.result?.ok && result.current.result.data.checks[0]?.id,
    ).toBe("github");
  });
});

describe("the file cards and numbered sections", () => {
  const props = {
    definition: workflowDefinition(),
    onBack: vi.fn(),
    onStarted: vi.fn(),
    onOpenIntegrations: undefined,
  };
  const logoSection = () =>
    screen.getByRole("region", { name: "4. Logo references" });

  it("numbers one sequence of four cards, in order, with real headings", () => {
    installBridge(fakeBridge());
    render(<IntakeScreen {...props} />);
    const numbered = screen
      .getAllByRole("heading", { name: /^\d\. / })
      .map((heading) => heading.textContent?.replace(/\s+/g, " ").trim());
    expect(numbered).toEqual([
      "1. Project",
      "2. AI tool and bind type",
      "3. Client briefing files",
      "4. Logo references",
    ]);
  });

  it("keeps the folder and the repository inside card 1 and the tool and bind type inside card 2", async () => {
    installBridge(fakeBridge());
    render(<IntakeScreen {...props} />);
    const project = screen.getByRole("region", { name: "1. Project" });
    expect(
      within(project).getByRole("button", { name: "Choose folder…" }),
    ).toBeInTheDocument();
    expect(
      await within(project).findByLabelText("GitHub repository"),
    ).toBeInTheDocument();
    expect(
      within(project).getByRole("radiogroup", { name: "Visibility" }),
    ).toBeInTheDocument();
    const tool = screen.getByRole("region", {
      name: "2. AI tool and bind type",
    });
    expect(
      within(tool).getByRole("radiogroup", { name: "Bind type" }),
    ).toBeInTheDocument();
    expect(
      within(tool).getByText(/Choose the folder first/),
    ).toBeInTheDocument();
  });

  it("pre-selects the recommended bind type, re-runs the checks when it changes and starts with it", async () => {
    const user = userEvent.setup();
    const bridge = intakeBridge(ready);
    installBridge(bridge);
    render(<IntakeScreen {...props} onOpenIntegrations={undefined} />);
    const group = screen.getByRole("radiogroup", { name: "Bind type" });
    expect(within(group).getAllByRole("radio")).toHaveLength(4);
    expect(
      within(group).getByRole("radio", { name: "Link (recommended)" }),
    ).toBeChecked();
    expect(
      within(group).getByText("Updates reach the project automatically."),
    ).toBeInTheDocument();

    await fillIntake(user);
    await waitFor(() =>
      expect(bridge.workflowPreflight).toHaveBeenCalledTimes(1),
    );
    expect(vi.mocked(bridge.workflowPreflight).mock.calls[0]?.[0].mode).toBe(
      "link",
    );
    await user.click(within(group).getByRole("radio", { name: "Copy" }));
    await waitFor(() =>
      expect(bridge.workflowPreflight).toHaveBeenCalledTimes(2),
    );
    expect(vi.mocked(bridge.workflowPreflight).mock.calls[1]?.[0].mode).toBe(
      "copy",
    );

    vi.mocked(bridge.workflowStart).mockResolvedValue({
      started: true,
      snapshot: workflowSnapshot(),
    });
    const start = screen.getByRole("button", { name: "Start" });
    await waitFor(() => expect(start).toBeEnabled());
    await user.click(start);
    expect(vi.mocked(bridge.workflowStart).mock.calls[0]?.[0].mode).toBe(
      "copy",
    );
  });

  it("numbers however many inputs the definition has", () => {
    installBridge(fakeBridge());
    const inputs = ["a", "b", "c", "d"].map((key) => ({
      key,
      label: `Input ${key}`,
      min: 0,
      extensions: ["pdf"],
    }));
    render(
      <IntakeScreen {...props} definition={workflowDefinition({ inputs })} />,
    );
    expect(
      screen.getByRole("heading", { name: "6. Input d" }),
    ).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: /^7\. / })).not.toBeInTheDocument();
  });

  it("shows a document as its type card with a label, the name, the size and Remove", async () => {
    const user = userEvent.setup();
    installBridge(
      fakeBridge({
        chooseWorkflowInputs: vi.fn(() =>
          Promise.resolve({
            chosen: true as const,
            files: [{ id: "d", name: "notes.docx", size: 3000 }],
            refused: [],
          }),
        ),
      }),
    );
    render(<IntakeScreen {...props} />);
    await user.click(
      within(
        screen.getByRole("region", { name: "3. Client briefing files" }),
      ).getByRole("button", { name: "Add files…" }),
    );

    const card = (await screen.findByText("notes.docx")).closest("li")!;
    expect(card).toHaveAttribute("data-preview", "icon");
    expect(within(card).getByText("Word")).toBeInTheDocument();
    expect(within(card).getByText("2.9 KB")).toBeInTheDocument();
    expect(within(card).getByText("notes.docx")).toHaveAttribute(
      "title",
      "notes.docx",
    );
    expect(
      within(card).getByRole("button", { name: "Remove notes.docx" }),
    ).toBeInTheDocument();
  });

  it("shows a skeleton while the preview loads, then the image", async () => {
    const user = userEvent.setup();
    const pending = deferred<{ ok: true; dataUrl: string }>();
    const bridge = cardsBridge(() => pending.promise);
    installBridge(bridge);
    render(<IntakeScreen {...props} />);
    await user.click(
      within(logoSection()).getByRole("button", { name: "Add files…" }),
    );

    const card = (await screen.findByText("logo.png")).closest("li")!;
    await waitFor(() =>
      expect(card).toHaveAttribute("data-preview", "loading"),
    );
    expect(card.querySelector("img")).toBeNull();
    await act(async () => {
      pending.resolve({ ok: true, dataUrl: PNG });
      await pending.promise;
    });
    await waitFor(() => expect(card).toHaveAttribute("data-preview", "image"));
    expect(card.querySelector("img")).toHaveAttribute("src", PNG);
    expect(card.querySelector("img")).toHaveAttribute("alt", "");
    expect(bridge.workflowInputPreview).toHaveBeenCalledTimes(1);
    expect(bridge.workflowInputPreview).toHaveBeenCalledWith("img1");
  });

  it("does not ask again when the screen re-renders", async () => {
    const user = userEvent.setup();
    const bridge = cardsBridge(() =>
      Promise.resolve({ ok: true as const, dataUrl: PNG }),
    );
    installBridge(bridge);
    render(<IntakeScreen {...props} />);
    await user.click(
      within(logoSection()).getByRole("button", { name: "Add files…" }),
    );
    await waitFor(() =>
      expect(document.querySelector('li[data-preview="image"]')).not.toBeNull(),
    );
    await user.type(await screen.findByLabelText("GitHub repository"), "acme/site");
    expect(bridge.workflowInputPreview).toHaveBeenCalledTimes(1);
  });

  it.each([
    ["an answer of ok: false", () => Promise.resolve({ ok: false as const })],
    ["a rejected call", () => Promise.reject(new Error("boom"))],
    [
      "a data URL that is not a PNG",
      () =>
        Promise.resolve({
          ok: true as const,
          dataUrl: "data:image/svg+xml;base64,PHN2Zz4=",
        }),
    ],
  ])("falls back to the type icon on %s", async (_name, answer) => {
    const user = userEvent.setup();
    installBridge(cardsBridge(answer));
    render(<IntakeScreen {...props} />);
    await user.click(
      within(logoSection()).getByRole("button", { name: "Add files…" }),
    );

    const card = (await screen.findByText("logo.png")).closest("li")!;
    await waitFor(() => expect(card).toHaveAttribute("data-preview", "icon"));
    expect(within(card).getByText("Image")).toBeInTheDocument();
    expect(card.querySelector("img")).toBeNull();
  });

  it("ignores a preview that arrives after its file was removed", async () => {
    const user = userEvent.setup();
    const pending = deferred<{ ok: true; dataUrl: string }>();
    installBridge(cardsBridge(() => pending.promise));
    render(<IntakeScreen {...props} />);
    await user.click(
      within(logoSection()).getByRole("button", { name: "Add files…" }),
    );
    await screen.findByText("logo.png");
    await user.click(screen.getByRole("button", { name: "Remove logo.png" }));
    await act(async () => {
      pending.resolve({ ok: true, dataUrl: PNG });
      await pending.promise;
    });
    expect(screen.queryByText("logo.png")).not.toBeInTheDocument();
    expect(document.querySelector("img")).toBeNull();
  });

  it("keeps Start gated on preflight with the cards in place", async () => {
    const user = userEvent.setup();
    const bridge = intakeBridge(githubMissing);
    installBridge(bridge);
    render(<IntakeScreen {...props} />);
    await fillIntake(user);
    await screen.findByText(/GitHub is not connected\./);
    expect(screen.getByRole("button", { name: "Start" })).toBeDisabled();
  });
});

type Preview =
  { readonly ok: true; readonly dataUrl: string } | { readonly ok: false };

/** A bridge whose logo input yields `count` PNGs, named `p1.png`…; `preview` answers each thumbnail call. */
function manyBridge(count: number, preview: (id: string) => Promise<Preview>) {
  return fakeBridge({
    chooseWorkflowInputs: vi.fn(() =>
      Promise.resolve({
        chosen: true as const,
        files: Array.from({ length: count }, (_, index) => ({
          id: `p${index + 1}`,
          name: `p${index + 1}.png`,
          size: 100,
        })),
        refused: [],
      }),
    ),
    workflowInputPreview: vi.fn(preview),
  });
}

describe("previews, in a line", () => {
  const props = {
    definition: workflowDefinition(),
    onBack: vi.fn(),
    onStarted: vi.fn(),
    onOpenIntegrations: undefined,
  };
  const addLogos = async (user: ReturnType<typeof userEvent.setup>) => {
    await user.click(
      within(
        screen.getByRole("region", { name: "4. Logo references" }),
      ).getByRole("button", { name: "Add files…" }),
    );
    await screen.findByText("p6.png");
  };

  it("asks for at most three at once, the next only after one settles, and never for a file removed while it waited", async () => {
    const user = userEvent.setup();
    const answers = new Map<string, ReturnType<typeof deferred<Preview>>>();
    const bridge = manyBridge(6, (id) => {
      const answer = deferred<Preview>();
      answers.set(id, answer);
      return answer.promise;
    });
    installBridge(bridge);
    render(<IntakeScreen {...props} />);
    await addLogos(user);

    await waitFor(() =>
      expect(bridge.workflowInputPreview).toHaveBeenCalledTimes(3),
    );
    expect(
      vi.mocked(bridge.workflowInputPreview).mock.calls.map(([id]) => id),
    ).toEqual(["p1", "p2", "p3"]);

    // p5 is still waiting: dropping it must mean it is never asked for.
    await user.click(screen.getByRole("button", { name: "Remove p5.png" }));
    expect(bridge.workflowInputPreview).toHaveBeenCalledTimes(3);

    await act(async () => {
      answers.get("p1")!.resolve({ ok: true, dataUrl: PNG });
      await answers.get("p1")!.promise;
    });
    await waitFor(() =>
      expect(bridge.workflowInputPreview).toHaveBeenCalledTimes(4),
    );
    expect(vi.mocked(bridge.workflowInputPreview).mock.calls[3]?.[0]).toBe(
      "p4",
    );

    await act(async () => {
      answers.get("p2")!.resolve({ ok: false });
      await answers.get("p2")!.promise;
    });
    await waitFor(() =>
      expect(bridge.workflowInputPreview).toHaveBeenCalledTimes(5),
    );
    expect(
      vi.mocked(bridge.workflowInputPreview).mock.calls.map(([id]) => id),
    ).toEqual(["p1", "p2", "p3", "p4", "p6"]);
  });

  it("asks again for an id that is added again after it was removed", async () => {
    const user = userEvent.setup();
    const bridge = manyBridge(1, () =>
      Promise.resolve({ ok: true as const, dataUrl: PNG }),
    );
    installBridge(bridge);
    render(<IntakeScreen {...props} />);
    const add = () =>
      within(
        screen.getByRole("region", { name: "4. Logo references" }),
      ).getByRole("button", { name: "Add files…" });
    await user.click(add());
    await waitFor(() =>
      expect(document.querySelector('li[data-preview="image"]')).not.toBeNull(),
    );
    await user.click(screen.getByRole("button", { name: "Remove p1.png" }));
    expect(bridge.workflowInputPreview).toHaveBeenCalledTimes(1);
    await user.click(add());
    await waitFor(() =>
      expect(bridge.workflowInputPreview).toHaveBeenCalledTimes(2),
    );
    await waitFor(() =>
      expect(document.querySelector('li[data-preview="image"]')).not.toBeNull(),
    );
  });
});

describe("removing a card", () => {
  const props = {
    definition: workflowDefinition(),
    onBack: vi.fn(),
    onStarted: vi.fn(),
    onOpenIntegrations: undefined,
  };
  const setup = async (count: number) => {
    const user = userEvent.setup();
    installBridge(
      manyBridge(count, () => Promise.resolve({ ok: false as const })),
    );
    render(<IntakeScreen {...props} />);
    const section = screen.getByRole("region", { name: "4. Logo references" });
    await user.click(
      within(section).getByRole("button", { name: "Add files…" }),
    );
    await screen.findByText(`p${count}.png`);
    return { user, section };
  };

  it("moves focus to the next card, announcing the removal", async () => {
    const { user, section } = await setup(3);
    await user.click(screen.getByRole("button", { name: "Remove p2.png" }));
    expect(screen.getByRole("button", { name: "Remove p3.png" })).toHaveFocus();
    expect(within(section).getByRole("status")).toHaveTextContent(
      "Removed p2.png",
    );
  });

  it("moves focus to the previous card when the last one is removed", async () => {
    const { user } = await setup(3);
    await user.click(screen.getByRole("button", { name: "Remove p3.png" }));
    expect(screen.getByRole("button", { name: "Remove p2.png" })).toHaveFocus();
  });

  it("moves focus to Add files when no card is left", async () => {
    const { user, section } = await setup(1);
    await user.click(screen.getByRole("button", { name: "Remove p1.png" }));
    expect(
      within(section).getByRole("button", { name: "Add files…" }),
    ).toHaveFocus();
    expect(within(section).getByRole("status")).toHaveTextContent(
      "Removed p1.png",
    );
  });
});

describe("the AI tool choice: why a tool cannot be picked", () => {
  // A new provider fails typecheck here, and the test below, until it has a fixture.
  const BINARY: Record<Provider, string> = { claude: "/bin/claude", opencode: "/bin/opencode", codex: "/bin/codex" };
  const NAME: Record<Provider, RegExp> = { claude: /claude/i, opencode: /opencode/i, codex: /codex/i };

  const EN = {
    unsupportedLauncher: "Installed in a way devteam cannot start. Reinstall it with the tool's official installer.",
    notStarted: "It did not start. Reinstall it, or choose another tool.",
    timeout: "It took too long to answer. Open the form again to retry.",
    failed: "It failed when started. Reinstall it, or choose another tool.",
    sandbox: "Installed and working. devteam runs a workflow on its own only inside the tool's sandbox, and Claude Code has no sandbox on native Windows. Use Codex (install it if needed), or run this workflow from a Claude Code session in a terminal.",
    noBoundedShell: "Installed and working. Running on its own, opencode refuses the shell commands every devteam step needs, on any system. Use it in a terminal session, or choose another tool.",
    unsupported: "It cannot run workflows on its own. Choose another tool, or run the command in a terminal.",
  };
  const REASON_TEXT: Record<ProviderReason, string> = {
    "unsupported-launcher": EN.unsupportedLauncher,
    "not-started": EN.notStarted,
    timeout: EN.timeout,
    failed: EN.failed,
    unknown: EN.notStarted,
  };
  const GENERIC: Record<HeadlessWhy, string> = {
    "does-not-start": EN.notStarted,
    "sandbox-unavailable": EN.unsupported,
    "no-bounded-shell": EN.unsupported,
    unsupported: EN.unsupported,
    unknown: EN.unsupported,
  };
  // Only these two tool/code pairs have a sentence of their own.
  const WHY_TEXT: Record<Provider, Record<HeadlessWhy, string>> = {
    claude: { ...GENERIC, "sandbox-unavailable": EN.sandbox },
    opencode: { ...GENERIC, "no-bounded-shell": EN.noBoundedShell },
    codex: GENERIC,
  };
  const TERMINAL_ONLY = "(installed · terminal only here)";
  const NONE_FOUND = "No AI tool that can run workflows was found on this machine.";
  const NONE_RUNNABLE = "None of the installed AI tools can run workflows on their own on this machine.";
  const NONE_STARTS = "None of the installed AI tools starts on this machine.";
  // What the CLI reports for a tool that does not start: both signals at once.
  const BROKEN = { usable: false, reason: "failed", headless: false, headless_why: "does-not-start" } as const;

  const reportOf = (provider: Provider, entry: Partial<DetectedProvider>, others: DetectedProvider[] = []): DetectReport =>
    detectReport({
      providers: {
        installed: [{ name: provider, binary: BINARY[provider], version: "1", usable: true, ...entry }, ...others],
        in_project: [],
        suggested: null,
      },
    });
  const show = (report: DetectReport) =>
    render(<ProviderChoice detect={{ phase: "done", report }} onRetry={vi.fn()} value={null} onChange={vi.fn()} />);

  it("has a fixture for every provider of the app", () => {
    expect(Object.keys(BINARY).sort()).toEqual([...PROVIDERS].sort());
    expect(Object.keys(NAME).sort()).toEqual([...PROVIDERS].sort());
    expect(Object.keys(WHY_TEXT).sort()).toEqual([...PROVIDERS].sort());
  });

  for (const provider of PROVIDERS) {
    describe(provider, () => {
      for (const [reason, text] of Object.entries(REASON_TEXT)) {
        it(`disables a tool that does not start (${reason}) and describes why`, () => {
          show(reportOf(provider, { usable: false, reason: reason as keyof typeof REASON_TEXT }));
          const radio = screen.getByRole("radio", { name: NAME[provider] });
          expect(radio).toBeDisabled();
          expect(radio).toHaveAccessibleDescription(text);
        });
      }

      for (const [why, text] of Object.entries(WHY_TEXT[provider])) {
        it(`disables a tool that cannot run workflows (${why}) and describes why`, () => {
          show(reportOf(provider, { headless: false, headless_why: why as HeadlessWhy }));
          const radio = screen.getByRole("radio", { name: NAME[provider] });
          expect(radio).toBeDisabled();
          expect(radio).toHaveAccessibleDescription(text);
          if (why === "does-not-start") {
            expect(screen.getByText("(does not start)")).toBeInTheDocument();
            expect(screen.queryByText(TERMINAL_ONLY)).not.toBeInTheDocument();
            expect(screen.queryByText(/Installed and working/)).not.toBeInTheDocument();
          } else {
            expect(screen.getByText(TERMINAL_ONLY)).toBeInTheDocument();
          }
        });
      }

      it("tags a tool reported broken by both signals as not starting", () => {
        show(reportOf(provider, BROKEN));
        const radio = screen.getByRole("radio", { name: NAME[provider] });
        expect(radio).toBeDisabled();
        expect(radio).toHaveAccessibleDescription(EN.failed);
        expect(screen.getByText("(does not start)")).toBeInTheDocument();
        expect(screen.queryByText(TERMINAL_ONLY)).not.toBeInTheDocument();
        expect(screen.queryByText(/Installed and working/)).not.toBeInTheDocument();
      });

      it("leaves a runnable tool enabled and undescribed", () => {
        show(reportOf(provider, { headless: true }));
        const radio = screen.getByRole("radio", { name: NAME[provider] });
        expect(radio).toBeEnabled();
        expect(radio).not.toHaveAttribute("aria-describedby");
      });

      it("says it does not start, with no explanation, when the reason is null", () => {
        show(reportOf(provider, { usable: false, reason: null }));
        const radio = screen.getByRole("radio", { name: NAME[provider] });
        expect(radio).toBeDisabled();
        expect(radio).not.toHaveAttribute("aria-describedby");
        expect(screen.getByText("(does not start)")).toBeInTheDocument();
        expect(screen.queryByText(/Installed and working/)).not.toBeInTheDocument();
      });
    });
  }

  describe("the one-time setup note", () => {
    const COMMAND = "codex sandbox setup --elevated --current-user";
    const NOTE_EN = "Workflows with this tool on Windows need a one-time setup in PowerShell as administrator. Skip it if already done.";
    const NOTE_PT = "Fluxos de trabalho com esta ferramenta no Windows exigem uma configuração única no PowerShell como administrador. Ignore se já foi feita.";
    const withNote = { headless: true, headless_note: "sandbox-setup", headless_note_command: COMMAND } as const;

    it("describes a selectable tool with the note and shows the command as plain text", () => {
      show(reportOf("codex", withNote));
      const radio = screen.getByRole("radio", { name: NAME.codex });
      expect(radio).toBeEnabled();
      expect(radio).toHaveAccessibleDescription(NOTE_EN);
      expect(screen.getByText(COMMAND)).toBeInTheDocument();
      expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    });

    it("shows the command as text even when it looks like markup", () => {
      show(reportOf("codex", { ...withNote, headless_note_command: "<b>x</b> & y" }));
      expect(screen.getByText("<b>x</b> & y")).toBeInTheDocument();
      expect(document.querySelector("b")).toBeNull();
    });

    it("keeps the tool preselectable", () => {
      const onChange = vi.fn();
      render(<ProviderChoice detect={{ phase: "done", report: reportOf("codex", withNote) }} onRetry={vi.fn()} value="codex" onChange={onChange} />);
      expect(screen.getByRole("radio", { name: NAME.codex })).toBeChecked();
    });

    it("shows no note without the keys, with an unknown code or without a command", () => {
      for (const entry of [
        { headless: true },
        { headless: true, headless_note: "unknown", headless_note_command: COMMAND },
        { headless: true, headless_note: "sandbox-setup", headless_note_command: null },
        { headless: true, headless_note: null, headless_note_command: COMMAND },
      ] as const) {
        const view = show(reportOf("codex", entry));
        expect(screen.getByRole("radio", { name: NAME.codex })).not.toHaveAttribute("aria-describedby");
        expect(screen.queryByText(NOTE_EN)).not.toBeInTheDocument();
        expect(screen.queryByText(COMMAND)).not.toBeInTheDocument();
        view.unmount();
      }
    });

    it("shows the note in Portuguese", () => {
      const pt = { choice: "pt-BR", resolved: "pt-BR", systemLanguage: "pt-BR", regionalLocale: "pt-BR", enabled: true } as const;
      render(
        <LanguageProvider initial={pt}>
          <ProviderChoice detect={{ phase: "done", report: reportOf("codex", withNote) }} onRetry={vi.fn()} value={null} onChange={vi.fn()} />
        </LanguageProvider>,
      );
      expect(screen.getByRole("radio", { name: NAME.codex })).toHaveAccessibleDescription(NOTE_PT);
      expect(screen.getByText(COMMAND)).toBeInTheDocument();
    });
  });

  it("alerts that none of the installed tools can run workflows when every tool starts but none can", () => {
    const installed = PROVIDERS.map((name) => ({ name, binary: BINARY[name], version: "1", usable: true, headless: false }));
    show(detectReport({ providers: { installed, in_project: [], suggested: null } }));
    expect(screen.getByRole("alert")).toHaveTextContent(NONE_RUNNABLE);
    expect(screen.queryByText(NONE_FOUND)).not.toBeInTheDocument();
  });

  it("alerts that none of the installed tools starts when every one is broken", () => {
    const installed = PROVIDERS.map((name) => ({ name, binary: BINARY[name], version: "1", ...BROKEN }));
    show(detectReport({ providers: { installed, in_project: [], suggested: null } }));
    expect(screen.getByRole("alert")).toHaveTextContent(NONE_STARTS);
    expect(screen.queryByText(NONE_RUNNABLE)).not.toBeInTheDocument();
    expect(screen.queryByText(NONE_FOUND)).not.toBeInTheDocument();
  });

  it("keeps the cannot-run alert when only some installed tools are broken", () => {
    show(reportOf("claude", BROKEN, [{ name: "codex", binary: BINARY.codex, version: "1", usable: true, headless: false }]));
    expect(screen.getByRole("alert")).toHaveTextContent(NONE_RUNNABLE);
  });

  it("alerts that no tool was found when nothing is installed", () => {
    show(detectReport({ providers: { installed: [], in_project: [], suggested: null } }));
    expect(screen.getByRole("alert")).toHaveTextContent(NONE_FOUND);
    expect(screen.queryByText(NONE_RUNNABLE)).not.toBeInTheDocument();
  });

  it("does not alert while one tool can run workflows", () => {
    show(reportOf("claude", { headless: false, headless_why: "unsupported" }, [{ name: "codex", binary: "/bin/codex", version: "1", usable: true, headless: true }]));
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  describe("in Portuguese", () => {
    const pt = { choice: "pt-BR", resolved: "pt-BR", systemLanguage: "pt-BR", regionalLocale: "pt-BR", enabled: true } as const;
    const PT = {
      notStarted: "Não iniciou. Reinstale-a ou escolha outra ferramenta.",
      sandbox: "Instalada e funcionando. O devteam só roda um fluxo de trabalho sozinho dentro do sandbox da ferramenta, e o Claude Code não tem sandbox no Windows nativo. Use o Codex (instale-o, se precisar) ou rode este fluxo de trabalho a partir de uma sessão do Claude Code no terminal.",
      noBoundedShell: "Instalada e funcionando. Rodando sozinho, o opencode recusa os comandos de shell que todo passo do devteam precisa, em qualquer sistema. Use-o numa sessão de terminal, ou escolha outra ferramenta.",
      unsupported: "Ela não executa fluxos de trabalho sozinha. Escolha outra ferramenta ou rode o comando em um terminal.",
    };
    const GENERIC_PT: Record<HeadlessWhy, string> = {
      "does-not-start": PT.notStarted,
      "sandbox-unavailable": PT.unsupported,
      "no-bounded-shell": PT.unsupported,
      unsupported: PT.unsupported,
      unknown: PT.unsupported,
    };
    const WHY_PT: Record<Provider, Record<HeadlessWhy, string>> = {
      claude: { ...GENERIC_PT, "sandbox-unavailable": PT.sandbox },
      opencode: { ...GENERIC_PT, "no-bounded-shell": PT.noBoundedShell },
      codex: GENERIC_PT,
    };
    const showPt = (report: DetectReport) =>
      render(
        <LanguageProvider initial={pt}>
          <ProviderChoice detect={{ phase: "done", report }} onRetry={vi.fn()} value={null} onChange={vi.fn()} />
        </LanguageProvider>,
      );

    for (const provider of PROVIDERS) {
      for (const [why, text] of Object.entries(WHY_PT[provider])) {
        it(`tags and describes ${provider} (${why})`, () => {
          showPt(reportOf(provider, { headless: false, headless_why: why as HeadlessWhy }));
          const radio = screen.getByRole("radio", { name: NAME[provider] });
          expect(radio).toBeDisabled();
          expect(radio).toHaveAccessibleDescription(text);
          const tag = why === "does-not-start" ? "(não inicia)" : "(instalada · só no terminal aqui)";
          expect(screen.getByText(tag)).toBeInTheDocument();
          if (why === "does-not-start") expect(screen.queryByText(/Instalada e funcionando/)).not.toBeInTheDocument();
        });
      }
    }

    it("says none of the installed tools starts", () => {
      showPt(reportOf("claude", { usable: false, reason: "failed", headless: false, headless_why: "does-not-start" }));
      expect(screen.getByRole("alert")).toHaveTextContent("Nenhuma das ferramentas de IA instaladas inicia nesta máquina.");
    });

    it("tells installed tools that cannot run apart from no tool at all", () => {
      const none = "Nenhuma ferramenta de IA que execute fluxos de trabalho foi encontrada nesta máquina.";
      const noneRunnable = "Nenhuma das ferramentas de IA instaladas executa fluxos de trabalho sozinha nesta máquina.";
      const view = showPt(reportOf("claude", { headless: false, headless_why: "unsupported" }));
      expect(screen.getByRole("alert")).toHaveTextContent(noneRunnable);
      view.unmount();
      showPt(detectReport({ providers: { installed: [], in_project: [], suggested: null } }));
      expect(screen.getByRole("alert")).toHaveTextContent(none);
    });
  });

  it("preselects the tool that can run workflows on the new project form (the Windows case)", async () => {
    const user = userEvent.setup();
    const bridge = intakeBridge(ready);
    vi.mocked(bridge.workflowDetect).mockResolvedValue(
      ok(
        detectReport({
          providers: {
            installed: [
              { name: "claude", binary: "/bin/claude", version: "2", usable: true, headless: false, headless_why: "sandbox-unavailable" },
              { name: "codex", binary: "/bin/codex", version: "1", usable: true, headless: true },
            ],
            in_project: [],
            suggested: "claude",
          },
        }),
      ),
    );
    installBridge(bridge);
    render(<IntakeScreen definition={workflowDefinition()} onBack={vi.fn()} onStarted={vi.fn()} onOpenIntegrations={undefined} />);
    await fillIntake(user);
    await waitFor(() => expect(screen.getByRole("radio", { name: /codex/i })).toBeChecked());
    expect(screen.getByRole("radio", { name: /claude/i })).toBeDisabled();
  });
});

describe("a section heading", () => {
  it("shows no hollow mark while the section is empty, and still says so in words for a screen reader", () => {
    const { container } = render(
      <SectionTitle id="briefing-heading" icon="image" state="empty">Brand image</SectionTitle>,
    );
    expect(container.querySelector('[data-state="empty"]')).toBeInTheDocument();
    expect(container.querySelector("svg.lucide-circle")).toBeNull();
    expect(screen.getByText("not filled in yet")).toHaveClass("sr-only");
  });

  it("keeps the mark for a section that is ready", () => {
    const { container } = render(
      <SectionTitle id="briefing-heading" icon="image" state="ok">Brand image</SectionTitle>,
    );
    expect(container.querySelector("svg.lucide-circle-check")).toBeInTheDocument();
    expect(screen.getByText("ready")).toHaveClass("sr-only");
  });
});
