// @vitest-environment jsdom
/** The approval of a workflow run and the options of its intake (ADR-0086). */
import "./setup.js";
import "@testing-library/jest-dom/vitest";
import { cleanup, configure, fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { IntakeScreen } from "../../src/renderer/newProject/IntakeScreen.js";

import type { WorkflowDefinition, WorkflowSnapshot } from "../../src/shared/api.js";
import { fakeBridge, installBridge, ok, workflowDefinition, workflowSnapshot, workflowStep } from "./support.js";
import { fillIntake, intakeBridge, ready, render, RunScreen, showDetails } from "./newProjectSupport.js";

configure({ asyncUtilTimeout: 4000 });

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const CHOICES = [
  { id: "a", label: "Quiet", thesis: "Whitespace first." },
  { id: "b", label: "Bold", thesis: "Type first." },
  { id: "c", label: "<b>Warm</b>", thesis: "**Photos** first <script>alert(1)</script>." },
];

const definition: WorkflowDefinition = workflowDefinition({
  steps: [
    { id: "layouts", title: "Layouts", approx_minutes: 10, kind: "command" },
    { id: "approval", title: "Approve a layout", approx_minutes: null, kind: "approval" },
    { id: "prototype", title: "Prototype", approx_minutes: 12, kind: "command" },
  ],
});

function waiting(): WorkflowSnapshot {
  return workflowSnapshot({
    state: "ended",
    steps: [
      workflowStep({ id: "layouts", title: "Layouts", status: "done", started_at: 1, finished_at: 2 }),
      workflowStep({ id: "approval", title: "Approve a layout", status: "needs-input", approx_minutes: null }),
      workflowStep({ id: "prototype", title: "Prototype", approx_minutes: 12 }),
    ],
    end: { reason: "needs-input", failed_step: "approval" },
    approval: { step: "approval", choices: CHOICES, preview: { step: "layouts", key: "layouts-page" } },
  });
}

function approvalBridge() {
  return fakeBridge({
    workflowArtifact: vi.fn(() => Promise.resolve(ok({ artifacts: [] }))),
    openWorkflowArtifact: vi.fn(() => Promise.resolve({ ok: true } as const)),
  });
}

const props = { definition, projectName: 'Acme site', onBack: vi.fn(), onResumed: vi.fn() };

describe("the approval panel", () => {
  it("offers each layout as text, never as markup, and keeps Approve off until one is picked", async () => {
    installBridge(approvalBridge());
    render(<RunScreen {...props} snapshot={waiting()} />);
    expect(await screen.findByRole("heading", { name: "Choose a layout to continue" })).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: /Quiet/ })).toBeInTheDocument();
    // Labels and theses are text: the tags and the script are on screen as characters, not elements.
    expect(screen.getByText("<b>Warm</b>")).toBeInTheDocument();
    expect(screen.getByText(/\*\*Photos\*\* first <script>/)).toBeInTheDocument();
    expect(document.querySelector("script")).toBeNull();
    expect(screen.getByRole("button", { name: "Approve and continue" })).toBeDisabled();
    // Resuming without an answer would stop here again, so there is no plain Resume.
    expect(screen.queryByRole("button", { name: "Resume" })).not.toBeInTheDocument();
  });

  it("keeps every step's time on a completed run, totals the working time and gives the approval no clock", async () => {
    installBridge(approvalBridge());
    const completed = workflowSnapshot({
      state: "ended",
      steps: [
        workflowStep({ id: "layouts", title: "Layouts", status: "done", started_at: 100, finished_at: 1300 }),
        // Answered half an hour after the layouts finished: the wait is not working time, even
        // when the record stamps the approval with it.
        workflowStep({ id: "approval", title: "Approve a layout", status: "done", approx_minutes: null, started_at: 1300, finished_at: 3100 }),
        workflowStep({ id: "prototype", title: "Prototype", status: "done", approx_minutes: 12, started_at: 3100, finished_at: 3637 }),
      ],
      end: { reason: "completed", failed_step: null },
    });
    render(<RunScreen {...props} snapshot={completed} />);
    // The times sit in the Steps list beside the run; the total is its last row.
    const steps = await screen.findByRole("region", { name: "Steps" });
    expect(within(steps).getByText("Total").closest("p")).toHaveTextContent("Total28m 57s"); // 1200 + 537 seconds
    const row = (title: RegExp) => within(steps).getByText(title).closest("li") as HTMLElement;
    expect(within(row(/Layouts/)).getByText("20m")).toBeInTheDocument();
    expect(within(row(/Prototype/)).getByText("8m 57s")).toBeInTheDocument();
    expect(within(row(/Approve a layout/)).queryByText(/^\d+[smhd]\b/)).toBeNull();
  });

  it("shows no total while the run has not completed", async () => {
    installBridge(approvalBridge());
    render(<RunScreen {...props} snapshot={{ ...waiting(), state: "running", end: null, approval: null }} />);
    const steps = await screen.findByRole("region", { name: "Steps" });
    expect(within(steps).getByText("Waiting for your choice")).toBeInTheDocument();
    expect(within(steps).queryByText("Total")).not.toBeInTheDocument();
  });

  it("shows the approval step as waiting for the person, with no estimate", async () => {
    installBridge(approvalBridge());
    render(<RunScreen {...props} snapshot={waiting()} />);
    expect(within(await screen.findByRole("region", { name: "Steps" })).getByText("Waiting for your choice")).toBeInTheDocument();
    showDetails();
    expect(screen.getAllByText(/about \d+ min$/)).toHaveLength(2); // the other two steps keep theirs
    const card = screen.getByRole("heading", { name: /Approve a layout/ });
    expect(card).not.toHaveTextContent(/min/);
  });

  it("moves focus to its heading when the run stops at the decision", async () => {
    installBridge(approvalBridge());
    const running = { ...waiting(), state: "running" as const, end: null, approval: null };
    const { rerender } = render(<RunScreen {...props} snapshot={running} />);
    expect(screen.queryByRole("heading", { name: "Choose a layout to continue" })).not.toBeInTheDocument();
    rerender(<RunScreen {...props} snapshot={waiting()} />);
    const heading = await screen.findByRole("heading", { name: "Choose a layout to continue" });
    expect(heading).toHaveAttribute("tabindex", "-1");
    await waitFor(() => expect(heading).toHaveFocus());
  });

  it("offers no preview button when the CLI names no document", async () => {
    installBridge(approvalBridge());
    const bare = waiting();
    render(<RunScreen {...props} snapshot={{ ...bare, approval: { step: "approval", choices: CHOICES } }} />);
    await screen.findByRole("heading", { name: "Choose a layout to continue" });
    expect(screen.queryByRole("button", { name: /Open the proposals page/ })).not.toBeInTheDocument();
  });

  it("opens the page the CLI names through the artifact preview, never in the renderer", async () => {
    const user = userEvent.setup();
    const bridge = approvalBridge();
    installBridge(bridge);
    render(<RunScreen {...props} snapshot={waiting()} />);
    await user.click(await screen.findByRole("button", { name: "Open the proposals page" }));
    expect(bridge.openWorkflowArtifact).toHaveBeenCalledWith("/work/site", "layouts", "layouts-page");
    expect(document.querySelector("iframe")).toBeNull();
  });

  it("records the choice and the note, then resumes the run", async () => {
    const user = userEvent.setup();
    const bridge = approvalBridge();
    const resumed = workflowSnapshot({ state: "running" });
    vi.mocked(bridge.workflowResume).mockResolvedValue({ started: true, snapshot: resumed });
    installBridge(bridge);
    const onResumed = vi.fn();
    render(<RunScreen {...props} onResumed={onResumed} snapshot={waiting()} />);
    await user.click(await screen.findByRole("radio", { name: /Bold/ }));
    await user.type(screen.getByLabelText("Notes for the next step (optional)"), "  keep the logo large ");
    await user.click(screen.getByRole("button", { name: "Approve and continue" }));
    await waitFor(() => expect(onResumed).toHaveBeenCalledWith(resumed));
    expect(bridge.workflowAnswer).toHaveBeenCalledWith("/work/site", "approval", "b", "keep the logo large");
    expect(bridge.workflowResume).toHaveBeenCalledWith("/work/site");
    const answered = vi.mocked(bridge.workflowAnswer).mock.invocationCallOrder[0] ?? 0;
    expect(answered).toBeLessThan(vi.mocked(bridge.workflowResume).mock.invocationCallOrder[0] ?? 0);
  });

  it("counts the note up to 2000 characters and stops Approve past it", async () => {
    const user = userEvent.setup();
    installBridge(approvalBridge());
    render(<RunScreen {...props} snapshot={waiting()} />);
    await user.click(await screen.findByRole("radio", { name: /Quiet/ }));
    expect(screen.getByText("0 of 2000 characters")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Notes for the next step (optional)"), { target: { value: "x".repeat(2001) } });
    expect(screen.getByText("2001 of 2000 characters")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Approve and continue" })).toBeDisabled();
  });

  it("limits the note in the field and says so in text when the limit is reached", async () => {
    installBridge(approvalBridge());
    render(<RunScreen {...props} snapshot={waiting()} />);
    const notes = await screen.findByLabelText("Notes for the next step (optional)");
    expect(notes).toHaveAttribute("maxlength", "2000");
    expect(screen.queryByText("You reached the limit for notes.")).not.toBeInTheDocument();
    fireEvent.change(notes, { target: { value: "x".repeat(2000) } });
    expect(screen.getByText("You reached the limit for notes.")).toBeInTheDocument();
    expect(notes.getAttribute("aria-describedby")).toContain("approval-notes-limit");
  });

  it("shows a refused answer inline and does not resume", async () => {
    const user = userEvent.setup();
    const bridge = approvalBridge();
    vi.mocked(bridge.workflowAnswer).mockResolvedValue({ ok: false, message: "That step is not waiting." });
    installBridge(bridge);
    render(<RunScreen {...props} snapshot={waiting()} />);
    await user.click(await screen.findByRole("radio", { name: /Quiet/ }));
    await user.click(screen.getByRole("button", { name: "Approve and continue" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Your choice was not saved: That step is not waiting.");
    expect(bridge.workflowResume).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: "Approve and continue" })).toBeEnabled();
  });

  it("keeps the choice and note editable after a failed resume, and answers again with what is on screen", async () => {
    const user = userEvent.setup();
    const bridge = approvalBridge();
    vi.mocked(bridge.workflowResume).mockResolvedValueOnce({ started: false, message: "No CLI." });
    installBridge(bridge);
    render(<RunScreen {...props} snapshot={waiting()} />);
    await user.click(await screen.findByRole("radio", { name: /Quiet/ }));
    await user.click(screen.getByRole("button", { name: "Approve and continue" }));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Your choice was saved, but the workflow did not continue: No CLI.");
    expect(screen.getByRole("radio", { name: /Bold/ })).toBeEnabled();
    expect(screen.getByLabelText("Notes for the next step (optional)")).toBeEnabled();
    vi.mocked(bridge.workflowResume).mockResolvedValueOnce({ started: true, snapshot: workflowSnapshot() });
    await user.click(screen.getByRole("radio", { name: /Bold/ }));
    await user.click(screen.getByRole("button", { name: "Approve and continue" }));
    await waitFor(() => expect(bridge.workflowResume).toHaveBeenCalledTimes(2));
    expect(vi.mocked(bridge.workflowAnswer).mock.calls.map((call) => call[2])).toEqual(["a", "b"]);
  });

  it("is not shown for a run that failed or is still running", async () => {
    installBridge(approvalBridge());
    const failed = { ...waiting(), end: { reason: "failed" as const, failed_step: "approval" } };
    render(<RunScreen {...props} snapshot={failed} />);
    await screen.findByText("Failed at step 2: Approve a layout");
    expect(screen.queryByRole("heading", { name: "Choose a layout to continue" })).not.toBeInTheDocument();
  });
});

describe("the intake options", () => {
  const withCms = workflowDefinition({
    options: [
      {
        key: "cms",
        label: "Content management",
        default: "none",
        choices: [
          { value: "none", label: "No CMS" },
          { value: "nuvicms", label: "NuviCMS" },
        ],
      },
    ],
  });
  const intakeProps = { definition: withCms, onBack: vi.fn(), onStarted: vi.fn(), onOpenIntegrations: undefined };

  it("draws each option with the CLI's labels and its default, and renumbers the sections", async () => {
    installBridge(intakeBridge(ready));
    render(<IntakeScreen {...intakeProps} />);
    expect(await screen.findByRole("radiogroup", { name: "Content management" })).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: "No CMS" })).toBeChecked();
    expect(screen.getByRole("radio", { name: "NuviCMS" })).not.toBeChecked();
    expect(screen.getByRole("region", { name: "3. Options" })).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "4. Client briefing files" })).toBeInTheDocument();
  });

  it("sends the picked value to preflight and to the run, and the default when nothing was picked", async () => {
    const user = userEvent.setup();
    const bridge = intakeBridge(ready);
    installBridge(bridge);
    const onStarted = vi.fn();
    render(<IntakeScreen {...intakeProps} onStarted={onStarted} />);
    await screen.findByRole("radio", { name: "NuviCMS" });
    await user.click(screen.getByRole("button", { name: "Choose folder…" }));
    await screen.findByText("/work/site");
    await user.type(await screen.findByLabelText("GitHub repository"), "acme/site");
    const briefing = screen.getByRole("region", { name: "4. Client briefing files" });
    await user.click(within(briefing).getByRole("button", { name: "Add files…" }));
    await within(briefing).findByText("briefing.pdf");
    await waitFor(() => expect(bridge.workflowPreflight).toHaveBeenCalled());
    expect(vi.mocked(bridge.workflowPreflight).mock.calls.at(-1)?.[0]).toMatchObject({ options: { cms: "none" } });

    await user.click(screen.getByRole("radio", { name: "NuviCMS" }));
    await waitFor(() => expect(vi.mocked(bridge.workflowPreflight).mock.calls.at(-1)?.[0]).toMatchObject({ options: { cms: "nuvicms" } }));
    const start = screen.getByRole("button", { name: "Start" });
    await waitFor(() => expect(start).toBeEnabled());
    vi.mocked(bridge.workflowStart).mockResolvedValue({ started: true, snapshot: workflowSnapshot() });
    await user.click(start);
    expect(bridge.workflowStart).toHaveBeenCalledWith(expect.objectContaining({ options: { cms: "nuvicms" } }));
  });

  it("[spec:app-run-center#S20] never queues a Static site run: a busy folder keeps Start off with the check, and no queue button appears", async () => {
    const user = userEvent.setup();
    installBridge(intakeBridge({ ready: false, checks: [{ id: "idle", ok: false, message: "A run is in progress in this project.", fix: "Wait for it to end." }] }));
    render(<IntakeScreen {...intakeProps} />);
    await user.click(await screen.findByRole("button", { name: "Choose folder…" }));
    await screen.findByText("/work/site");
    await user.type(await screen.findByLabelText("GitHub repository"), "acme/site");
    const briefing = screen.getByRole("region", { name: "4. Client briefing files" });
    await user.click(within(briefing).getByRole("button", { name: "Add files…" }));
    expect(await screen.findByText("A run is in progress in this project.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Start" })).toBeDisabled();
    expect(screen.queryByRole("button", { name: /queue/i })).not.toBeInTheDocument();
  });

  it("shows no Options section for a workflow without options", async () => {
    const user = userEvent.setup();
    installBridge(intakeBridge(ready));
    render(<IntakeScreen {...intakeProps} definition={workflowDefinition()} />);
    await fillIntake(user);
    expect(screen.queryByRole("region", { name: /Options/ })).not.toBeInTheDocument();
  });

  it("shows a failed `options` check inside the Options section", async () => {
    const user = userEvent.setup();
    installBridge(
      intakeBridge({ ready: false, checks: [{ id: "options", ok: false, message: "`cms` is not an option of this workflow.", fix: "Pick one of the listed values." }] }),
    );
    render(<IntakeScreen {...intakeProps} />);
    await user.click(await screen.findByRole("button", { name: "Choose folder…" }));
    await screen.findByText("/work/site");
    expect(await screen.findByText("`cms` is not an option of this workflow.")).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "3. Options" })).toContainElement(screen.getByText("`cms` is not an option of this workflow."));
  });
});
