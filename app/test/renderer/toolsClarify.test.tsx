// @vitest-environment jsdom
/** A tool's pre-run check on the intake screen: when it runs, what Start does after it, and what the run is handed (ADR-0120, S22 to S30). */
import "./setup.js";
import "@testing-library/jest-dom/vitest";
import { act, cleanup, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { RunsProvider } from "../../src/renderer/runs/RunsProvider.js";
import { ToolIntakeScreen } from "../../src/renderer/tools/ToolIntakeScreen.js";
import type { ToolClarifyOutcome, ToolClarifyQuestion, ToolClarifyRequest, ToolRequest, WorkflowDefinition, WorkflowOptionDefinition, WorkflowQueueEntry, WorkflowStartAnswer, WorkflowPreflight, WorkflowRunAgainAnswer } from "../../src/shared/api.js";
import { detectReport, fakeBridge, installBridge, ok, workflowDefinition } from "./support.js";
import { render } from "./newProjectSupport.js";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const passing: WorkflowPreflight = { ready: true, checks: [{ id: "workspace", ok: true, message: "ok", fix: null }] };

/** The project is held by another run: the only failed check is the lock, so Start becomes Add to queue (S9). */
const busyProject: WorkflowPreflight = { ready: false, checks: [{ id: "idle", ok: false, message: "A run is in progress in this project.", fix: "Wait for it to end." }] };

const detail: WorkflowOptionDefinition = {
  key: "detail",
  label: "Detail",
  default: "normal",
  choices: [
    { value: "normal", label: "Normal" },
    { value: "high", label: "High" },
  ],
};

const tool = (checked: boolean, options: readonly WorkflowOptionDefinition[] = []): WorkflowDefinition =>
  workflowDefinition({
    options,
    name: "logo-kit",
    kind: "tool",
    title: "Logo Kit",
    steps: [{ id: "logo-kit", title: "Logo Kit", approx_minutes: 3, kind: "command", ...(checked ? { clarify: true } : {}) }],
    inputs: [{ key: "logo-reference", label: "Logo references", min: 1, extensions: ["png", "svg"] }],
  });

const question = (n: number, overrides: Partial<ToolClarifyQuestion> = {}): ToolClarifyQuestion => ({
  n,
  id: `logo-kit.q${n}`,
  step: "logo-kit",
  text: `Which color for item ${n}?`,
  recommended: n === 1 ? "Blue" : null,
  ...overrides,
});
const asked = (round: number, count = 1, status: "questions" | "cap-reached" = "questions"): ToolClarifyOutcome => ({
  status,
  round,
  questions: Array.from({ length: count }, (_, index) => question(index + 1)),
});

interface Options {
  readonly features?: readonly string[];
  readonly checked?: boolean;
  readonly clarify?: (call: number) => Promise<ToolClarifyOutcome>;
  readonly prefill?: Extract<WorkflowRunAgainAnswer, { ok: true }>["clarification"];
  /** The earlier run's file is gone from where it was (S43): Start waits until it is removed. */
  readonly prefillMissing?: boolean;
  readonly options?: readonly WorkflowOptionDefinition[];
  /** Two AI tools are installed, so the choice can change. */
  readonly twoProviders?: boolean;
  /** The tool runs in a project that another run holds: Start is Add to queue. */
  readonly busy?: boolean;
  readonly toolStart?: () => Promise<WorkflowStartAnswer>;
  readonly onQueued?: (entry: WorkflowQueueEntry) => void;
}

async function open({ features = ["clarify"], checked = true, clarify, prefill, prefillMissing = false, options = [], twoProviders = false, busy = false, toolStart: starts, onQueued }: Options = {}) {
  const user = userEvent.setup();
  const definition = tool(checked, options);
  let calls = 0;
  let counter = 0;
  const toolStart = vi.fn<(request: ToolRequest) => Promise<WorkflowStartAnswer>>(() => starts?.() ?? Promise.resolve({ started: false as const, message: "not stubbed" }));
  const toolClarify = vi.fn<(request: ToolClarifyRequest) => Promise<ToolClarifyOutcome>>(
    () => clarify?.(++calls) ?? Promise.resolve<ToolClarifyOutcome>({ status: "clear", round: 1 }),
  );
  const toolClarifyCancel = vi.fn(() => Promise.resolve());
  const bridge = fakeBridge({
    workflowList: vi.fn(() => Promise.resolve(ok({ workflows: [definition], features }))),
    workflowDetect: vi.fn(() =>
      Promise.resolve(
        ok(
          twoProviders
            ? detectReport({
                providers: {
                  installed: [
                    { name: "claude", binary: "/bin/claude", version: "2", usable: true },
                    { name: "codex", binary: "/bin/codex", version: "1", usable: true },
                  ],
                  in_project: [],
                  suggested: "claude",
                },
              })
            : detectReport(),
        ),
      ),
    ),
    workflowBusy: vi.fn(() => Promise.resolve({ busy: true as const, label: "Design System · a.png", external: false })),
    chooseWorkflowInputs: vi.fn(() => {
      counter += 1;
      return Promise.resolve({ chosen: true as const, files: [{ id: `f${counter}`, name: `file${counter}.png`, size: 10 }], refused: [] });
    }),
    toolPreflight: vi.fn(() => Promise.resolve(ok(busy ? busyProject : passing))),
    toolStart,
    toolClarify,
    toolClarifyCancel,
  });
  installBridge(bridge);
  const prefillProp =
    prefill === undefined
      ? {}
      : {
          prefill: {
            answer: { ok: true as const, workflow: "logo-kit", destination: "standalone" as const, projectId: null, provider: "claude" as const, options: {}, files: [{ key: "logo-reference", name: "kept.png", id: prefillMissing ? null : "f9", missing: prefillMissing }], clarification: prefill },
          },
        };
  render(
    <RunsProvider>
      <ToolIntakeScreen definition={definition} bound={[]} onBack={vi.fn()} onStarted={vi.fn()} onQueued={onQueued} {...(busy ? { initialPath: "/work/acme" } : {})} {...prefillProp} />
    </RunsProvider>,
  );
  const addFile = async () => {
    const region = screen.getByRole("region", { name: /Logo references/ });
    await user.click(within(region).getByRole("button", { name: /Add files/ }));
  };
  const start = () => screen.getByRole("button", { name: busy ? "Add to queue" : "Start" });
  if (prefill === undefined) {
    await addFile();
    await screen.findByText("file1.png");
  }
  if (!prefillMissing) await waitFor(() => expect(start()).toBeEnabled());
  if (features.includes("clarify") && checked && !prefillMissing) await screen.findByRole("button", { name: "Run without checking" });
  return { user, bridge: { toolStart, toolClarify, toolClarifyCancel }, addFile, start };
}
const toolStartArg = (bridge: Awaited<ReturnType<typeof open>>["bridge"], call = 0): ToolRequest => bridge.toolStart.mock.calls[call]![0];

describe("when Start checks the tool", () => {
  // [spec:app-tools#S22]
  it("S22 a CLI that lists clarify and a tool with a checked step: Start asks the tool first, with no answers on the first check", async () => {
    // Arrange
    const { user, bridge, start } = await open({ clarify: () => Promise.resolve(asked(1, 1)) });

    // Act
    await user.click(start());

    // Assert
    await waitFor(() => expect(bridge.toolClarify).toHaveBeenCalledTimes(1));
    const sent = bridge.toolClarify.mock.calls[0]![0];
    expect(sent).toMatchObject({ workflow: "logo-kit", provider: "claude" });
    expect(sent.checkId).toMatch(/^[A-Za-z0-9-]{8,64}$/);
    expect(sent).not.toHaveProperty("answers");
    expect(bridge.toolStart).not.toHaveBeenCalled();
    expect(await screen.findByRole("textbox", { name: /1\. Which color/ })).toBeInTheDocument();
  });

  // [spec:app-tools#S22]
  it("S22 without the clarify feature Start runs as it always did: no check, no section, no Run without checking", async () => {
    // Arrange
    const { user, bridge, start } = await open({ features: [] });

    // Act
    await user.click(start());

    // Assert
    await waitFor(() => expect(bridge.toolStart).toHaveBeenCalledTimes(1));
    expect(bridge.toolClarify).not.toHaveBeenCalled();
    expect(toolStartArg(bridge)).not.toHaveProperty("answers");
    expect(screen.queryByRole("button", { name: "Run without checking" })).not.toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Tool questions" })).not.toBeInTheDocument();
  });

  // [spec:app-tools#S22]
  it("S22 with the feature but no checked step Start runs as it always did", async () => {
    // Arrange
    const { user, bridge, start } = await open({ checked: false });

    // Act
    await user.click(start());

    // Assert
    await waitFor(() => expect(bridge.toolStart).toHaveBeenCalledTimes(1));
    expect(bridge.toolClarify).not.toHaveBeenCalled();
    expect(toolStartArg(bridge)).not.toHaveProperty("answers");
    expect(screen.queryByRole("button", { name: "Run without checking" })).not.toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Tool questions" })).not.toBeInTheDocument();
  });

  // [spec:app-tools#S22]
  it("S22 a check with no question starts the run by itself, handing over the round it cleared at", async () => {
    // Arrange
    const { user, bridge, start } = await open();

    // Act
    await user.click(start());

    // Assert
    await waitFor(() => expect(bridge.toolStart).toHaveBeenCalledTimes(1));
    expect(toolStartArg(bridge)).toMatchObject({ workflow: "logo-kit", answers: { round: 1, items: [] } });
  });
});

describe("a check that is already running", () => {
  // [spec:app-tools#S22]
  it("S22 two Start presses before the screen has drawn the check ask the tool once", async () => {
    // Arrange
    const { bridge, start } = await open({ clarify: () => new Promise<ToolClarifyOutcome>(() => undefined) });

    // Act: both presses are handled by the same render, as a fast double click is
    act(() => {
      start().click();
      start().click();
    });

    // Assert
    await waitFor(() => expect(bridge.toolClarify).toHaveBeenCalledTimes(1));
    await new Promise((resolve) => setTimeout(resolve, 50));
    expect(bridge.toolClarify).toHaveBeenCalledTimes(1);
  });

  // [spec:app-tools#S22]
  it("S22 holds the AI tool choice still while the check runs, and gives it back after a cancel", async () => {
    // Arrange
    const { user, start } = await open({ twoProviders: true, clarify: () => new Promise<ToolClarifyOutcome>(() => undefined) });
    await user.click(screen.getByRole("button", { name: /More settings/ }));
    await waitFor(() => expect(screen.getByRole("radio", { name: /codex/i })).toBeEnabled());

    // Act
    await user.click(start());
    await waitFor(() => expect(screen.getByRole("radio", { name: /codex/i })).toBeDisabled());
    expect(screen.getByRole("radio", { name: /claude/i })).toBeDisabled();
    await user.click(within(screen.getByRole("region", { name: "Tool questions" })).getByRole("button", { name: "Cancel" }));

    // Assert
    await waitFor(() => expect(screen.getByRole("radio", { name: /codex/i })).toBeEnabled());
  });
});

describe("questions and re-checks", () => {
  // [spec:app-tools#S24]
  it("S24 answers are handed to Check again, and the run that follows a clear check carries every answer", async () => {
    // Arrange
    const { user, bridge, start } = await open({
      clarify: (call) => Promise.resolve(call === 1 ? asked(1, 2) : ({ status: "clear", round: 2 } as const)),
    });
    await user.click(start());
    const first = await screen.findByRole("textbox", { name: /1\. Which color/ });
    expect(first).toHaveFocus();

    // Act
    await user.click(screen.getByRole("button", { name: "Use the recommendation for question 1" }));
    await user.type(screen.getByRole("textbox", { name: /2\. Which color/ }), "Red{Enter}Dark");
    await user.click(screen.getByRole("button", { name: "Check again" }));

    // Assert
    await waitFor(() => expect(bridge.toolStart).toHaveBeenCalledTimes(1));
    const items = [
      { id: "logo-kit.q1", step: "logo-kit", question: "Which color for item 1?", recommended: "Blue", answer: "Blue" },
      { id: "logo-kit.q2", step: "logo-kit", question: "Which color for item 2?", recommended: null, answer: "Red\nDark" },
    ];
    expect(bridge.toolClarify.mock.calls[1]![0]).toMatchObject({ answers: { round: 1, items } });
    expect(toolStartArg(bridge)).toMatchObject({ answers: { round: 2, items } });
  });

  // [spec:app-tools#S24]
  it("S24 Start with questions on screen checks again instead of running", async () => {
    // Arrange
    const { user, bridge, start } = await open({ clarify: (call) => Promise.resolve(call === 1 ? asked(1) : asked(2)) });
    await user.click(start());
    await screen.findByRole("textbox", { name: /1\./ });

    // Act
    await user.click(start());

    // Assert
    await waitFor(() => expect(bridge.toolClarify).toHaveBeenCalledTimes(2));
    expect(bridge.toolStart).not.toHaveBeenCalled();
    expect(await screen.findByText("Check 2 of 3")).toBeInTheDocument();
  });

  // [spec:app-tools#S23]
  it("S23 an answer holding <!-- keeps Start and Check again off, with the reason said", async () => {
    // Arrange
    const { user, bridge, start } = await open({ clarify: () => Promise.resolve(asked(1)) });
    await user.click(start());
    const field = await screen.findByRole("textbox", { name: /1\./ });

    // Act
    await user.click(field);
    await user.paste("see <!-- here");

    // Assert
    expect(await screen.findByText(/cannot contain/)).toBeInTheDocument();
    expect(start()).toBeDisabled();
    expect(screen.getByRole("button", { name: "Check again" })).toBeDisabled();
    expect(bridge.toolClarify).toHaveBeenCalledTimes(1);
  });
});

describe("the cap", () => {
  const capped = (call: number) => Promise.resolve(call < 3 ? asked(call, 3) : asked(3, 3, "cap-reached"));

  // [spec:app-tools#S25]
  it("S25 cap reached: Run anyway sends answer: null for open items and typed text for answered ones", async () => {
    // Arrange
    const { user, bridge, start } = await open({ clarify: capped });
    await user.click(start());
    await screen.findByRole("textbox", { name: /1\./ });
    await user.click(screen.getByRole("button", { name: "Check again" }));
    await screen.findByText("Check 2 of 3");
    await waitFor(() => expect(screen.getByRole("button", { name: "Check again" })).toBeEnabled());
    await user.click(screen.getByRole("button", { name: "Check again" }));
    const runAnyway = await screen.findByRole("button", { name: "Run anyway" });
    expect(screen.queryByRole("button", { name: "Check again" })).not.toBeInTheDocument();
    await user.type(screen.getByRole("textbox", { name: /2\. Which color/ }), "Green");

    // Act
    await user.click(runAnyway);

    // Assert
    await waitFor(() => expect(bridge.toolStart).toHaveBeenCalledTimes(1));
    const { answers } = toolStartArg(bridge);
    expect(answers?.round).toBe(3);
    expect(answers?.items.map((entry) => [entry.id, entry.answer])).toEqual([
      ["logo-kit.q1", null],
      ["logo-kit.q2", "Green"],
      ["logo-kit.q3", null],
    ]);
    expect(bridge.toolClarify).toHaveBeenCalledTimes(3);
  });

  // [spec:app-tools#S25]
  it("S25 cap reached: Start waits for a choice, and Cancel returns to the intake with the answers kept", async () => {
    // Arrange
    const { user, bridge, start } = await open({ clarify: () => Promise.resolve(asked(3, 1, "cap-reached")) });
    await user.click(start());
    const field = await screen.findByRole("textbox", { name: /1\./ });
    await user.type(field, "Teal");
    expect(start()).toBeDisabled();

    // Act
    await user.click(screen.getByRole("button", { name: "Cancel" }));

    // Assert
    expect(screen.getByRole("textbox", { name: /1\./ })).toHaveValue("Teal");
    expect(start()).toBeEnabled();
    expect(bridge.toolStart).not.toHaveBeenCalled();
  });
});

describe("a check that does not finish well", () => {
  // [spec:app-tools#S26]
  it("S26 a failed check shows its message and sign-in command in the section, holds Start, and Run without checking still runs", async () => {
    // Arrange
    const { user, bridge, start } = await open({ clarify: () => Promise.resolve({ status: "failed", message: "You are not signed in", signin: "claude login" }) });

    // Act
    await user.click(start());

    // Assert
    const section = await screen.findByRole("region", { name: "Tool questions" });
    expect(within(within(section).getByRole("group", { name: "What needs attention in this section" })).getByText("You are not signed in")).toBeInTheDocument();
    expect(within(section).getByText("claude login")).toBeInTheDocument();
    expect(start()).toBeDisabled();
    await user.click(screen.getByRole("button", { name: "Run without checking" }));
    await waitFor(() => expect(bridge.toolStart).toHaveBeenCalledTimes(1));
    expect(toolStartArg(bridge)).not.toHaveProperty("answers");
  });

  // [spec:app-tools#S26]
  it("S26 a check that throws fails with the error, and Check again in the section asks again", async () => {
    // Arrange
    const { user, bridge, start } = await open({ clarify: (call) => (call === 1 ? Promise.reject(new Error("bridge down")) : Promise.resolve(asked(1))) });
    await user.click(start());
    const section = await screen.findByRole("region", { name: "Tool questions" });
    expect(within(await within(section).findByRole("group", { name: "What needs attention in this section" })).getByText(/bridge down/)).toBeInTheDocument();

    // Act
    await user.click(within(section).getByRole("button", { name: "Check again" }));

    // Assert
    await waitFor(() => expect(bridge.toolClarify).toHaveBeenCalledTimes(2));
    expect(await screen.findByRole("textbox", { name: /1\./ })).toBeInTheDocument();
  });

  // [spec:app-tools#S27]
  it("S27 Cancel stops the running check by its id and gives the screen back with nothing started", async () => {
    // Arrange
    const { user, bridge, start } = await open({ clarify: () => new Promise<ToolClarifyOutcome>(() => undefined) });
    await user.click(start());
    const section = await screen.findByRole("region", { name: "Tool questions" });
    await waitFor(() => expect(section).toHaveAttribute("aria-busy", "true"));
    const { checkId } = bridge.toolClarify.mock.calls[0]![0];

    // Act
    await user.click(within(section).getByRole("button", { name: "Cancel" }));

    // Assert
    expect(bridge.toolClarifyCancel).toHaveBeenCalledWith(checkId);
    await waitFor(() => expect(section).toHaveAttribute("aria-busy", "false"));
    expect(bridge.toolStart).not.toHaveBeenCalled();
    expect(start()).toBeEnabled();
  });

  // [spec:app-tools#S30]
  it("S30 Run without checking is offered at all times; while a check runs it stops the check and runs with no answers", async () => {
    // Arrange
    const { user, bridge, start } = await open({ clarify: () => new Promise<ToolClarifyOutcome>(() => undefined) });
    expect(screen.getByRole("button", { name: "Run without checking" })).toBeEnabled();
    await user.click(start());
    await waitFor(() => expect(screen.getByRole("region", { name: "Tool questions" })).toHaveAttribute("aria-busy", "true"));
    const { checkId } = bridge.toolClarify.mock.calls[0]![0];

    // Act
    await user.click(screen.getByRole("button", { name: "Run without checking" }));

    // Assert
    expect(bridge.toolClarifyCancel).toHaveBeenCalledWith(checkId);
    await waitFor(() => expect(bridge.toolStart).toHaveBeenCalledTimes(1));
    expect(toolStartArg(bridge)).not.toHaveProperty("answers");
  });

  // [spec:app-tools#S27]
  it("S27 leaving the screen stops a check that is still running", async () => {
    // Arrange
    const { user, bridge, start } = await open({ clarify: () => new Promise<ToolClarifyOutcome>(() => undefined) });
    await user.click(start());
    await waitFor(() => expect(bridge.toolClarify).toHaveBeenCalledTimes(1));
    const { checkId } = bridge.toolClarify.mock.calls[0]![0];

    // Act
    cleanup();

    // Assert
    expect(bridge.toolClarifyCancel).toHaveBeenCalledWith(checkId);
  });
});

describe("a result that no longer applies", () => {
  // [spec:app-tools#S28]
  it("S28 adding a file drops the questions and says so; Start then asks again with no answers", async () => {
    // Arrange
    const { user, bridge, start, addFile } = await open({ clarify: () => Promise.resolve(asked(1)) });
    await user.click(start());
    await user.type(await screen.findByRole("textbox", { name: /1\./ }), "Teal");

    // Act
    await addFile();
    await screen.findByText("file2.png");

    // Assert
    expect(await screen.findByText(/earlier questions were dropped/)).toBeInTheDocument();
    expect(screen.queryByRole("textbox", { name: /1\./ })).not.toBeInTheDocument();
    await waitFor(() => expect(start()).toBeEnabled());
    await user.click(start());
    await waitFor(() => expect(bridge.toolClarify).toHaveBeenCalledTimes(2));
    expect(bridge.toolClarify.mock.calls[1]![0]).not.toHaveProperty("answers");
  });
});

describe("a tool started in a busy project", () => {
  // [spec:app-tools#S22]
  it("S22 Add to queue goes through the check first, then queues the run with the answers it was handed", async () => {
    // Arrange
    const entry: WorkflowQueueEntry = { id: "q1", workflow: "logo-kit", projectPath: "/work/acme", projectId: "p1", label: "Logo Kit", provider: "claude", enqueuedAt: 1, position: 1, state: "queued", blocker: null, problem: null };
    const onQueued = vi.fn();
    const { user, bridge, start } = await open({ busy: true, onQueued, toolStart: () => Promise.resolve({ started: false as const, queued: true as const, entry }) });

    // Act
    await user.click(start());

    // Assert
    await waitFor(() => expect(bridge.toolClarify).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(bridge.toolStart).toHaveBeenCalledTimes(1));
    expect(toolStartArg(bridge)).toMatchObject({ destination: "project", path: "/work/acme", queueIfBusy: true, answers: { round: 1, items: [] } });
    expect(bridge.toolClarify.mock.invocationCallOrder[0]!).toBeLessThan(bridge.toolStart.mock.invocationCallOrder[0]!);
    await waitFor(() => expect(onQueued).toHaveBeenCalledWith(entry));
  });
});

describe("a result that no longer applies, by option and by AI tool", () => {
  // [spec:app-tools#S28]
  it("S28 changing one of the tool's options drops the questions and says so; Start then asks again with the new option", async () => {
    // Arrange
    const { user, bridge, start } = await open({ options: [detail], clarify: () => Promise.resolve(asked(1)) });
    await user.click(start());
    await user.type(await screen.findByRole("textbox", { name: /1\./ }), "Teal");

    // Act
    await user.click(screen.getByRole("button", { name: /More settings/ }));
    await user.click(await screen.findByRole("radio", { name: "High" }));

    // Assert
    expect(await screen.findByText(/earlier questions were dropped/)).toBeInTheDocument();
    expect(screen.queryByRole("textbox", { name: /1\./ })).not.toBeInTheDocument();
    await waitFor(() => expect(start()).toBeEnabled());
    await user.click(start());
    await waitFor(() => expect(bridge.toolClarify).toHaveBeenCalledTimes(2));
    expect(bridge.toolClarify.mock.calls[1]![0]).toMatchObject({ options: { detail: "high" } });
    expect(bridge.toolClarify.mock.calls[1]![0]).not.toHaveProperty("answers");
  });

  // [spec:app-tools#S28]
  it("S28 picking another AI tool drops the questions and says so; Start then asks again with that tool", async () => {
    // Arrange
    const { user, bridge, start } = await open({ twoProviders: true, clarify: () => Promise.resolve(asked(1)) });
    await user.click(start());
    await user.type(await screen.findByRole("textbox", { name: /1\./ }), "Teal");

    // Act
    await user.click(screen.getByRole("button", { name: /More settings/ }));
    await user.click(await screen.findByRole("radio", { name: /codex/i }));

    // Assert
    expect(await screen.findByText(/earlier questions were dropped/)).toBeInTheDocument();
    expect(screen.queryByRole("textbox", { name: /1\./ })).not.toBeInTheDocument();
    await waitFor(() => expect(start()).toBeEnabled());
    await user.click(start());
    await waitFor(() => expect(bridge.toolClarify).toHaveBeenCalledTimes(2));
    expect(bridge.toolClarify.mock.calls[1]![0]).toMatchObject({ provider: "codex" });
    expect(bridge.toolClarify.mock.calls[1]![0]).not.toHaveProperty("answers");
  });
});

describe("running a tool again", () => {
  const earlier = [
    { id: "logo-kit.q1", step: "logo-kit", question: "Which color for item 1?", recommended: "Blue", answer: "Teal" },
    { id: "logo-kit.q2", step: "logo-kit", question: "Which color for item 2?", recommended: "Grey", answer: "" },
  ];

  // [spec:app-tools#S29]
  it("S29 the earlier questions come back prefilled with the answers, the recommendations and the note", async () => {
    // Act
    await open({ prefill: earlier });

    // Assert
    expect(await screen.findByRole("textbox", { name: "1. Which color for item 1?" })).toHaveValue("Teal");
    expect(screen.getByRole("textbox", { name: "2. Which color for item 2?" })).toHaveValue("");
    expect(screen.getByText("Recommended: Blue")).toBeInTheDocument();
    expect(screen.getByText("Recommended: Grey")).toBeInTheDocument();
    expect(screen.getByText(/answers of the earlier run/)).toBeInTheDocument();
  });

  // [spec:app-tools#S29]
  it("S29 nothing starts by itself; Start checks with only the answered questions", async () => {
    // Arrange
    const { user, bridge, start } = await open({ prefill: earlier, clarify: () => Promise.resolve(asked(1)) });
    expect(bridge.toolClarify).not.toHaveBeenCalled();
    expect(bridge.toolStart).not.toHaveBeenCalled();

    // Act
    await user.click(start());

    // Assert
    await waitFor(() => expect(bridge.toolClarify).toHaveBeenCalledTimes(1));
    expect(bridge.toolClarify.mock.calls[0]![0]).toMatchObject({ answers: { round: 0, items: [earlier[0]] } });
  });

  // [spec:app-tools#S29]
  it("S29 adding a file again, where the earlier run's file is missing, keeps the prefilled answers instead of dropping them as out of date", async () => {
    // Arrange
    const { user, bridge, addFile, start } = await open({ prefill: earlier, prefillMissing: true, clarify: () => Promise.resolve(asked(1)) });
    await user.click(await screen.findByRole("button", { name: /Remove kept\.png|Remove/ }));

    // Act
    await addFile();
    await screen.findByText("file1.png");

    // Assert
    expect(screen.getByRole("textbox", { name: "1. Which color for item 1?" })).toHaveValue("Teal");
    expect(screen.queryByText(/earlier questions were dropped/)).not.toBeInTheDocument();
    await waitFor(() => expect(start()).toBeEnabled());
    await user.click(start());
    await waitFor(() => expect(bridge.toolClarify).toHaveBeenCalledTimes(1));
    expect(bridge.toolClarify.mock.calls[0]![0]).toMatchObject({ answers: { round: 0, items: [earlier[0]] } });
  });
});
