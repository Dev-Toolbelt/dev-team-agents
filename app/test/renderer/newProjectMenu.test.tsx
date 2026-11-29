// @vitest-environment jsdom
/** The New project menu. */
import "./setup.js";
import "@testing-library/jest-dom/vitest";
import { cleanup, configure, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { NewProjectMenu } from "../../src/renderer/newProject/NewProjectMenu.js";
import { Projects } from "../../src/renderer/screens/Projects.js";
import { environment, fail, fakeBridge, installBridge, ok, workflowDefinition } from "./support.js";
import { render } from "./newProjectSupport.js";

configure({ asyncUtilTimeout: 4000 });

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("the New project menu", () => {
  it("lists one item per workflow and a resume item", async () => {
    const user = userEvent.setup();
    const onPick = vi.fn();
    render(
      <NewProjectMenu
        list={ok({ workflows: [workflowDefinition()] })}
        onPick={onPick}
        onResume={vi.fn()}
      />,
    );

    await user.click(screen.getByRole("button", { name: "New project" }));
    expect(
      await screen.findByRole("menuitem", { name: "Resume a workflow…" }),
    ).toBeInTheDocument();
    await user.click(screen.getByRole("menuitem", { name: "Static site" }));
    expect(onPick).toHaveBeenCalledWith("static-site");
  });

  it("does nothing and says why, reachable by keyboard, when the list failed or is still loading", async () => {
    const user = userEvent.setup();
    const onPick = vi.fn();
    const { rerender } = render(
      <NewProjectMenu list={fail("no CLI")} onPick={onPick} onResume={vi.fn()} />,
    );
    const button = screen.getByRole("button", { name: /could not be loaded/ });
    expect(button).toHaveAttribute("aria-disabled", "true");
    // Not `disabled`: a disabled button cannot take focus, so the reason would be out of reach.
    expect(button).not.toBeDisabled();
    await user.tab();
    expect(button).toHaveFocus();
    await user.click(button);
    expect(screen.queryByRole("menu")).not.toBeInTheDocument();

    rerender(<NewProjectMenu list={null} onPick={onPick} onResume={vi.fn()} />);
    expect(
      screen.getByRole("button", { name: /Loading the project types/ }),
    ).toHaveAttribute("aria-disabled", "true");
    expect(onPick).not.toHaveBeenCalled();
  });

  it("opens the intake from the Projects screen", async () => {
    const user = userEvent.setup();
    installBridge(
      fakeBridge({
        listProjects: vi.fn(() =>
          Promise.resolve(ok({ current: "2.48.0", projects: [] })),
        ),
        workflowList: vi.fn(() =>
          Promise.resolve(ok({ workflows: [workflowDefinition()] })),
        ),
      }),
    );
    render(<Projects environment={environment()} />);

    const buttons = await screen.findAllByRole("button", {
      name: "New project",
    });
    await waitFor(() =>
      expect(buttons.some((button) => !button.hasAttribute("disabled"))).toBe(
        true,
      ),
    );
    const menuButton = buttons.find(
      (button) => button.getAttribute("aria-haspopup") === "menu",
    );
    await user.click(menuButton!);
    await user.click(
      await screen.findByRole("menuitem", { name: "Static site" }),
    );
    expect(
      await screen.findByRole("heading", { name: "New project: Static site" }),
    ).toBeInTheDocument();
  });
});
