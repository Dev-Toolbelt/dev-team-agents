// @vitest-environment jsdom
/** A fast double click on Start or Add to queue sends one call, not two (spec app-run-center S16, S17). */
import "./setup.js";
import "@testing-library/jest-dom/vitest";
import { act, cleanup, configure, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { IntakeScreen } from "../../src/renderer/newProject/IntakeScreen.js";
import { ToolIntakeScreen } from "../../src/renderer/tools/ToolIntakeScreen.js";
import type { WorkflowPreflight, WorkflowStartAnswer } from "../../src/shared/api.js";
import { detectReport, deferred, fakeBridge, installBridge, ok, workflowDefinition } from "./support.js";
import { fillIntake, intakeBridge as siteBridge, ready, render } from "./newProjectSupport.js";

configure({ asyncUtilTimeout: 4000 });

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const logoKit = workflowDefinition({
  name: "logo-kit",
  kind: "tool",
  title: "Logo Kit",
  steps: [{ id: "logo-kit", title: "Logo Kit", approx_minutes: 3, kind: "command" }],
  inputs: [{ key: "logo-reference", label: "Logo references", min: 1, extensions: ["png"] }],
});

const passing: WorkflowPreflight = { ready: true, checks: [{ id: "workspace", ok: true, message: "ok", fix: null }] };
const busy: WorkflowPreflight = { ready: false, checks: [{ id: "idle", ok: false, message: "A run is in progress in this project.", fix: null }] };

function toolBridge(preflight: WorkflowPreflight, start: Promise<WorkflowStartAnswer>) {
  return fakeBridge({
    workflowDetect: vi.fn(() => Promise.resolve(ok(detectReport()))),
    chooseWorkflowInputs: vi.fn(() => Promise.resolve({ chosen: true as const, files: [{ id: "f1", name: "logo.png", size: 10 }], refused: [] })),
    toolPreflight: vi.fn(() => Promise.resolve(ok(preflight))),
    toolStart: vi.fn(() => start),
  });
}

/** Two clicks in one act: the second lands before React re-renders with `starting`, as a fast double click does. */
const doubleClick = (button: HTMLElement) => {
  act(() => {
    button.click();
    button.click();
  });
};

describe("a double click on the intake's start button", () => {
  // [spec:app-run-center#S16]
  it("sends one toolStart for Start", async () => {
    const user = userEvent.setup();
    const pending = deferred<WorkflowStartAnswer>();
    const bridge = toolBridge(passing, pending.promise);
    installBridge(bridge);
    render(<ToolIntakeScreen definition={logoKit} bound={[]} onBack={vi.fn()} onStarted={vi.fn()} />);
    await user.click(within(screen.getByRole("region", { name: /Logo references/ })).getByRole("button", { name: /Add files/ }));
    const start = await screen.findByRole("button", { name: "Start" });
    await waitFor(() => expect(start).toBeEnabled());

    doubleClick(start);
    expect(bridge.toolStart).toHaveBeenCalledTimes(1);
    await act(async () => {
      pending.resolve({ started: false, message: "refused" });
      await pending.promise;
    });
  });

  // [spec:app-run-center#S17]
  it("sends one queued toolStart for Add to queue", async () => {
    const user = userEvent.setup();
    const pending = deferred<WorkflowStartAnswer>();
    const bridge = toolBridge(busy, pending.promise);
    installBridge(bridge);
    render(<ToolIntakeScreen definition={logoKit} bound={[{ id: "p1", path: "/work/acme", name: "Acme" }]} initialPath="/work/acme" onBack={vi.fn()} onStarted={vi.fn()} />);
    await user.click(within(screen.getByRole("region", { name: /Logo references/ })).getByRole("button", { name: /Add files/ }));
    const queue = await screen.findByRole("button", { name: "Add to queue" });
    await waitFor(() => expect(queue).toBeEnabled());

    doubleClick(queue);
    expect(bridge.toolStart).toHaveBeenCalledTimes(1);
    expect(bridge.toolStart).toHaveBeenCalledWith(expect.objectContaining({ queueIfBusy: true }));
    await act(async () => {
      pending.resolve({ started: false, message: "refused" });
      await pending.promise;
    });
  });

  // [spec:app-run-center#S16]
  it("sends one workflowStart for the Static site's Start", async () => {
    const user = userEvent.setup();
    const pending = deferred<WorkflowStartAnswer>();
    const bridge = siteBridge(ready);
    vi.mocked(bridge.workflowStart).mockReturnValue(pending.promise);
    installBridge(bridge);
    render(<IntakeScreen definition={workflowDefinition()} onBack={vi.fn()} onStarted={vi.fn()} onOpenIntegrations={undefined} />);
    await fillIntake(user);
    const start = screen.getByRole("button", { name: "Start" });
    await waitFor(() => expect(start).toBeEnabled());

    doubleClick(start);
    expect(bridge.workflowStart).toHaveBeenCalledTimes(1);
    await act(async () => {
      pending.resolve({ started: false, message: "refused" });
      await pending.promise;
    });
  });
});
