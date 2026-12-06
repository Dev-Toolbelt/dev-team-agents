/** What the New project test files share: the render wrapper, preflight answers and intake bridges. */
import { fireEvent, render as renderScreen, screen, within } from "@testing-library/react";
import type { ComponentProps } from "react";
import { RunScreen as RealRunScreen } from "../../src/renderer/newProject/RunScreen.js";
import type userEvent from "@testing-library/user-event";
import type { ReactElement } from "react";
import { vi } from "vitest";
import { Toaster } from "../../src/components/ui/sonner.js";
import type { WorkflowPreflight } from "../../src/shared/api.js";
import { detectReport, fakeBridge, ok } from "./support.js";

export function render(ui: ReactElement) {
  return renderScreen(
    <>
      {ui}
      <Toaster />
    </>,
  );
}

export const ready: WorkflowPreflight = {
  ready: true,
  checks: [
    {
      id: "git-identity",
      ok: true,
      message: "Git identity is set.",
      fix: null,
    },
  ],
};
export const githubMissing: WorkflowPreflight = {
  ready: false,
  checks: [
    {
      id: "github",
      ok: false,
      message: "GitHub is not connected.",
      fix: "Connect GitHub in Integrations.",
    },
  ],
};

/** A bridge that answers the intake screen: a folder, one usable tool, one briefing file. */
export function intakeBridge(preflight: WorkflowPreflight) {
  return fakeBridge({
    chooseWorkflowFolder: vi.fn(() =>
      Promise.resolve({ chosen: true as const, path: "/work/site" }),
    ),
    workflowDetect: vi.fn(() => Promise.resolve(ok(detectReport()))),
    chooseWorkflowInputs: vi.fn(() =>
      Promise.resolve({
        chosen: true as const,
        files: [{ id: "f1", name: "briefing.pdf", size: 2048 }],
        refused: ["notes.exe: not an accepted type"],
      }),
    ),
    workflowPreflight: vi.fn(() => Promise.resolve(ok(preflight))),
  });
}

export async function fillIntake(user: ReturnType<typeof userEvent.setup>) {
  await user.click(screen.getByRole("button", { name: "Choose folder…" }));
  await screen.findByText("/work/site");
  await user.type(await screen.findByLabelText("GitHub repository"), "acme/site");
  const section = screen.getByRole("region", {
    name: "3. Client briefing files",
  });
  await user.click(within(section).getByRole("button", { name: "Add files…" }));
  await within(section).findByText("briefing.pdf");
}

export const PNG = "data:image/png;base64,iVBORw0KGgo=";

/** An intake bridge whose logo input yields one PNG and whose briefing input yields one PDF; `preview` answers the thumbnail call. */
export function cardsBridge(
  preview: (
    id: string,
  ) => Promise<
    { readonly ok: true; readonly dataUrl: string } | { readonly ok: false }
  >,
) {
  return fakeBridge({
    chooseWorkflowInputs: vi.fn((_workflow: string, key: string) =>
      Promise.resolve({
        chosen: true as const,
        files:
          key === "logo"
            ? [{ id: "img1", name: "logo.png", size: 4300 }]
            : [{ id: "doc1", name: "briefing.pdf", size: 2048 }],
        refused: [],
      }),
    ),
    workflowInputPreview: vi.fn(preview),
  });
}

type RunScreenProps = ComponentProps<typeof RealRunScreen>;

/** The run screen with the props only the Runs tab supplies defaulted: no project link, no record, no AI tool, no Minimize. */
export function RunScreen(props: Omit<RunScreenProps, "projectId" | "record" | "provider" | "onMinimize"> & Partial<Pick<RunScreenProps, "projectId" | "record" | "provider" | "onMinimize">>) {
  return <RealRunScreen projectId={null} record={null} provider={null} onMinimize={undefined} {...props} />;
}

/** Unfolds Atividade (View details): the step cards sit inside it, hidden until it is open. */
export function showDetails() {
  const toggle = screen.queryByRole("button", { name: "View details", expanded: false });
  if (toggle !== null) fireEvent.click(toggle);
}

/** Renders a run screen with Atividade unfolded, for the tests that read the step cards. */
export function renderRun(ui: ReactElement) {
  const result = render(ui);
  showDetails();
  return result;
}
