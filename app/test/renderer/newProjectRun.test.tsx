// @vitest-environment jsdom
/** The run screen of a New project workflow: steps, the banner, documents and the image gallery. */
import "./setup.js";
import "@testing-library/jest-dom/vitest";
import { act, cleanup, configure, fireEvent, render as renderScreen, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ActivityLog } from "../../src/renderer/newProject/ActivityLog.js";
import { ArtifactGallery } from "../../src/renderer/newProject/ArtifactGallery.js";
import { RunBanner } from "../../src/renderer/newProject/RunBanner.js";
import { RunScreen } from "../../src/renderer/newProject/RunScreen.js";
import { Projects } from "../../src/renderer/screens/Projects.js";
import type { WorkflowActivityEntry, WorkflowEventMessage } from "../../src/shared/api.js";
import { deferred, environment, fail, fakeBridge, installBridge, ok, workflowDefinition, workflowSnapshot, workflowStep } from "./support.js";
import { render, PNG } from "./newProjectSupport.js";

configure({ asyncUtilTimeout: 4000 });

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const BRIEFING =
  "# Client briefing\n\nThe goals.\n\n| Audience | Need |\n| --- | --- |\n| Buyers | Speed |\n\n[a link](https://example.com)\n\n<script>alert(1)</script>\n";

function runBridge() {
  return fakeBridge({
    workflowArtifact: vi.fn((_path: string, step: string) =>
      Promise.resolve(
        ok({
          artifacts:
            step === "brief"
              ? [
                  {
                    key: "briefing",
                    path: "/work/site/docs/briefing.md",
                    kind: "markdown",
                    content: BRIEFING,
                  },
                ]
              : step === "design"
                ? [
                    {
                      key: "preview",
                      path: "/work/site/preview.html",
                      kind: "html",
                      content: null,
                    },
                  ]
                : [],
        }),
      ),
    ),
  });
}

describe("the run screen", () => {
  const props = {
    definition: workflowDefinition(),
    projectName: 'Acme site',
    onBack: vi.fn(),
    onResumed: vi.fn(),
  };

  it("shows the briefing as soon as its step is done, with both buttons, and renders it without links or script", async () => {
    const user = userEvent.setup();
    const bridge = runBridge();
    installBridge(bridge);
    const snapshot = workflowSnapshot({
      steps: [
        workflowStep({
          id: "project",
          title: "Project setup",
          status: "done",
          started_at: 1,
          finished_at: 3,
        }),
        workflowStep({
          id: "brief",
          title: "Client briefing",
          status: "done",
          started_at: 3,
          finished_at: 70,
        }),
        workflowStep({
          id: "logo",
          title: "Logo kit",
          status: "running",
          started_at: 70,
        }),
      ],
    });
    render(<RunScreen {...props} snapshot={snapshot} />);

    const document = await screen.findByRole("region", {
      name: "Document: briefing",
    });
    expect(
      within(document).getByRole("heading", { name: "Client briefing" }),
    ).toBeInTheDocument();
    expect(within(document).getByRole("table")).toBeInTheDocument();
    expect(within(document).getByText("a link")).toBeInTheDocument();
    expect(within(document).queryByRole("link")).not.toBeInTheDocument();
    expect(document.querySelector("script")).toBeNull();
    expect(screen.getByText("Client briefing is done.")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Copy" }));
    expect(bridge.copyWorkflowArtifact).toHaveBeenCalledWith(
      "/work/site",
      "brief",
      "briefing",
    );
    expect(await screen.findByText("Document copied")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Show in folder" }));
    expect(bridge.revealWorkflowArtifact).toHaveBeenCalledWith(
      "/work/site",
      "brief",
      "briefing",
    );
  });

  it("offers Preview for a web page and no Copy", async () => {
    const user = userEvent.setup();
    const bridge = runBridge();
    installBridge(bridge);
    const snapshot = workflowSnapshot({
      state: "ended",
      end: { reason: "completed", failed_step: null },
      steps: [
        workflowStep({
          id: "design",
          title: "Design system",
          status: "done",
          started_at: 1,
          finished_at: 3,
        }),
      ],
    });
    render(<RunScreen {...props} snapshot={snapshot} />);

    await user.click(
      await screen.findByRole("button", { name: /Design system/ }),
    );
    await user.click(await screen.findByRole("button", { name: "Preview" }));
    expect(bridge.openWorkflowArtifact).toHaveBeenCalledWith(
      "/work/site",
      "design",
      "preview",
    );
    expect(
      screen.queryByRole("button", { name: "Copy" }),
    ).not.toBeInTheDocument();
    // The notice says the run is over and where to look; it does not list the steps a second time.
    const notice = screen.getByText("The workflow is complete").closest('[role="status"]') as HTMLElement;
    expect(notice).toHaveTextContent("Every step finished. Open a step to see what it produced.");
    expect(within(notice).queryByRole("list")).not.toBeInTheDocument();
    expect(within(notice).queryByText(/Design system/)).not.toBeInTheDocument();
  });

  it("resumes a failed run from its Resume button", async () => {
    const user = userEvent.setup();
    const bridge = runBridge();
    const resumed = workflowSnapshot();
    vi.mocked(bridge.workflowResume).mockResolvedValue({
      started: true,
      snapshot: resumed,
    });
    installBridge(bridge);
    const onResumed = vi.fn();
    const snapshot = workflowSnapshot({
      state: "ended",
      end: { reason: "failed", failed_step: "brief" },
      steps: [
        workflowStep({
          id: "project",
          title: "Project setup",
          status: "done",
          started_at: 1,
          finished_at: 3,
        }),
        workflowStep({
          id: "brief",
          title: "Client briefing",
          status: "failed",
          started_at: 3,
          finished_at: 9,
          message: "The provider stopped early.",
        }),
      ],
    });
    render(<RunScreen {...props} snapshot={snapshot} onResumed={onResumed} />);

    expect(
      screen.getAllByText("The provider stopped early.").length,
    ).toBeGreaterThan(0);
    expect(
      screen.getByText("It stopped at: Client briefing."),
    ).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Resume" }));
    expect(bridge.workflowResume).toHaveBeenCalledWith("/work/site");
    expect(onResumed).toHaveBeenCalledWith(resumed);
  });

  it("asks before stopping, and stops only on the confirmation", async () => {
    const user = userEvent.setup();
    const bridge = runBridge();
    installBridge(bridge);
    render(<RunScreen {...props} snapshot={workflowSnapshot()} />);

    await user.click(screen.getByRole("button", { name: "Stop" }));
    expect(bridge.workflowStop).not.toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: "Keep running" }));
    expect(bridge.workflowStop).not.toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: "Stop" }));
    await user.click(
      await screen.findByRole("button", { name: "Stop workflow" }),
    );
    expect(bridge.workflowStop).toHaveBeenCalledWith("/work/site");
  });

  it("states each step by word, time and the running one open with its sub-steps, findings and activity", () => {
    installBridge(runBridge());
    const snapshot = workflowSnapshot({
      steps: [
        workflowStep({
          id: "project",
          title: "Project setup",
          status: "done",
          started_at: 100,
          finished_at: 165,
        }),
        workflowStep({
          id: "brief",
          title: "Client briefing",
          status: "running",
          started_at: Date.now() / 1000 - 30,
          substeps: [
            {
              id: "reading",
              title: "Reading files",
              status: "running",
              message: "2 of 3",
            },
          ],
          findings: [
            {
              level: "warn",
              category: "hooks",
              message: "a hook was missing",
              hint: null,
              fixed: true,
            },
          ],
        }),
        workflowStep({ id: "logo", title: "Logo kit" }),
      ],
      activity: [
        { seq: 1, step: "brief", message: "Read briefing.pdf", level: "info" },
        { seq: 2, step: "brief", message: "Slow file", level: "warn" },
      ],
      problem: "The stream hiccuped.",
    });
    render(<RunScreen {...props} snapshot={snapshot} />);

    expect(
      screen.getByRole("button", { name: /Project setup.*about 2 min.*1m 5s.*Done/ }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: /Client briefing.*Running/ }),
    ).toHaveAttribute("aria-expanded", "true");
    // A step that has not started is locked: no control to open, said in words.
    expect(screen.queryByRole("button", { name: /Logo kit/ })).toBeNull();
    expect(screen.getByText("Logo kit").closest("li")).toHaveTextContent(/Waiting.*Not started yet/);
    expect(
      screen.getByText("Step 2 of 3: Client briefing"),
    ).toBeInTheDocument();
    expect(screen.getByText("Reading files")).toBeInTheDocument();
    expect(screen.getByText("fixed")).toBeInTheDocument();
    const log = screen.getByRole("log", { name: "Activity: Client briefing" });
    expect(within(log).getByText("Read briefing.pdf")).toBeInTheDocument();
    expect(within(log).getByText(/warning:/)).toBeInTheDocument();
    expect(screen.getByText("The stream hiccuped.")).toBeInTheDocument();
  });

  it.each([
    ["a project run", {}],
    ["a standalone tool run", { destination: "standalone" as const, workflow: "logo-kit" }],
  ])("hides a refused shell call in the activity of %s and keeps other refusals", (_name, extra) => {
    installBridge(runBridge());
    const snapshot = workflowSnapshot({
      ...extra,
      steps: [workflowStep({ id: "brief", title: "Client briefing", status: "running", started_at: Date.now() / 1000 - 30 })],
      activity: [
        { seq: 1, step: "brief", message: "Read briefing.pdf", level: "info" },
        { seq: 2, step: "brief", message: "Refused: Shell: npm install", level: "warn", detail: "npm install" },
        { seq: 3, step: "brief", message: "Refused: Wrote notes.md", level: "warn" },
      ],
    });
    render(<RunScreen {...props} snapshot={snapshot} />);
    const log = screen.getByRole("log", { name: "Activity: Client briefing" });
    expect(within(log).getByText("Read briefing.pdf")).toBeInTheDocument();
    expect(within(log).getByText(/Refused: Wrote notes\.md/)).toBeInTheDocument();
    expect(within(log).queryByText(/Refused: Shell/)).toBeNull();
  });

  it("marks a finished step with its own border and locks a waiting one", () => {
    installBridge(runBridge());
    const snapshot = workflowSnapshot({
      steps: [
        workflowStep({
          id: "project",
          title: "Project setup",
          status: "done",
          started_at: 100,
          finished_at: 165,
        }),
        workflowStep({
          id: "brief",
          title: "Client briefing",
          status: "running",
          started_at: Date.now() / 1000 - 30,
        }),
        workflowStep({ id: "logo", title: "Logo kit" }),
      ],
    });
    render(<RunScreen {...props} snapshot={snapshot} />);
    const card = (title: string): HTMLElement => {
      const item = screen.getByText(title).closest("li");
      if (item === null) throw new Error(`no card for ${title}`);
      return item;
    };

    // The state is always said in words; the border and the muted look only add to it.
    expect(within(card("Project setup")).getByText("Done")).toBeVisible();
    expect(within(card("Client briefing")).getByText("Running")).toBeVisible();
    expect(within(card("Logo kit")).getByText("Waiting")).toBeVisible();

    // jsdom computes no styles, so the class names are the only observable sign of the look.
    expect(card("Project setup")).toHaveClass("border-emerald-600/50");
    expect(card("Client briefing")).toHaveClass("border-primary/50");
    expect(card("Logo kit")).toHaveClass("border-dashed");
    expect(card("Project setup")).not.toHaveClass("border-dashed");
    expect(card("Client briefing")).not.toHaveClass("border-dashed");
    // No opacity on a card: its text stays at full contrast.
    for (const title of ["Project setup", "Client briefing", "Logo kit"])
      expect(card(title).className).not.toMatch(/(^|\s)opacity-/);

    // Locked: nothing to open and no tab stop, however the person tries.
    expect(within(card("Logo kit")).queryByRole("button")).toBeNull();
    expect(within(card("Logo kit")).getByText("Not started yet")).toHaveClass("sr-only");
    expect(card("Logo kit").querySelector("[id^='step-body-']")).toBeNull();
  });
});

describe("the banner", () => {
  it("lists a run that is not over, with its step, and goes back to it; a finished run is not listed", async () => {
    const user = userEvent.setup();
    const onView = vi.fn();
    const live = workflowSnapshot();
    const over = workflowSnapshot({
      projectPath: "/work/done",
      state: "ended",
      end: { reason: "completed", failed_step: null },
    });
    render(
      <RunBanner
        runs={{ [live.projectPath]: live, [over.projectPath]: over }}
        definitions={[workflowDefinition()]}
        onView={onView}
      />,
    );

    expect(
      screen.getByText(/Static site is running: Client briefing/),
    ).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: "View Static site" })).toHaveLength(1);
    await user.click(screen.getByRole("button", { name: "View Static site" }));
    expect(onView).toHaveBeenCalledWith("/work/site");
  });

  it("keeps following a run from the Projects screen while its screen is closed", async () => {
    const user = userEvent.setup();
    let push: (message: WorkflowEventMessage) => void = () => undefined;
    const live = workflowSnapshot();
    installBridge(
      fakeBridge({
        listProjects: vi.fn(() =>
          Promise.resolve(ok({ current: "2.48.0", projects: [] })),
        ),
        workflowList: vi.fn((kind?: "project" | "tool") =>
          Promise.resolve(ok({ workflows: kind === "tool" ? [] : [workflowDefinition()] })),
        ),
        workflowRuns: vi.fn(() =>
          Promise.resolve(
            ok({
              runs: [
                { project_id: "p1", path: "/work/site", workflow: "static-site", run_id: "r1", status: "running", resumable: true, steps_done: 1, steps_total: 3, started_at: 1, finished_at: null },
              ],
            }),
          ),
        ),
        workflowSnapshot: vi.fn(() => Promise.resolve(live)),
        onWorkflowEvent: vi.fn(
          (listener: (message: WorkflowEventMessage) => void) => {
            push = listener;
            return () => undefined;
          },
        ),
      }),
    );
    render(<Projects environment={environment()} />);

    const menu = (
      await screen.findAllByRole("button", { name: "New project" })
    ).find((button) => button.getAttribute("aria-haspopup") === "menu")!;
    await waitFor(() => expect(menu).toBeEnabled());
    await user.click(menu);
    await user.click(
      await screen.findByRole("menuitem", { name: "Resume a workflow…" }),
    );
    await user.click(await screen.findByRole("button", { name: "site" }));
    await screen.findByRole("heading", { name: "site" });
    await user.click(screen.getByRole("button", { name: "Back to Projects" }));

    expect(
      await screen.findByText(/Static site is running: Client briefing/),
    ).toBeInTheDocument();
    push({
      projectPath: "/other",
      event: { event: "end", reason: "completed", failed_step: null },
    });
    push({
      projectPath: "/work/site",
      event: {
        event: "step",
        step: "brief",
        status: "done",
        started_at: 160,
        finished_at: 200,
        message: null,
      },
    });
    push({
      projectPath: "/work/site",
      event: {
        event: "step",
        step: "logo",
        status: "running",
        started_at: 200,
        finished_at: null,
        message: null,
      },
    });
    expect(
      await screen.findByText(/Static site is running: Logo kit/),
    ).toBeInTheDocument();
    push({
      projectPath: "/work/site",
      event: { event: "end", reason: "completed", failed_step: null },
    });
    await waitFor(() =>
      expect(
        screen.queryByText(/Static site is running/),
      ).not.toBeInTheDocument(),
    );
  });
});

describe("the documents of a finished step", () => {
  const props = {
    definition: workflowDefinition(),
    projectName: 'Acme site',
    onBack: vi.fn(),
    onResumed: vi.fn(),
  };
  const done = (id: string, title: string) =>
    workflowStep({ id, title, status: "done", started_at: 1, finished_at: 5 });

  it("says when they could not be loaded, apart from having none, and asks again on Try again", async () => {
    const user = userEvent.setup();
    const answers = [
      fail("the CLI did not answer"),
      ok({
        artifacts: [
          {
            key: "palette",
            path: "/work/site/docs/palette.md",
            kind: "markdown",
            content: "# Palette",
          },
        ],
      }),
    ];
    const bridge = fakeBridge({
      workflowArtifact: vi.fn(() => Promise.resolve(answers.shift()!)),
    });
    installBridge(bridge);
    render(
      <RunScreen
        {...props}
        snapshot={workflowSnapshot({
          steps: [done("brief", "Client briefing")],
        })}
      />,
    );

    await user.click(
      await screen.findByRole("button", { name: /Client briefing/ }),
    );
    expect(
      await screen.findByText(
        "The documents of this step could not be loaded.",
      ),
    ).toBeInTheDocument();
    expect(screen.getByText("the CLI did not answer")).toBeInTheDocument();
    expect(
      screen.queryByText("This step produced no documents."),
    ).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(
      await screen.findByRole("region", { name: "Document: palette" }),
    ).toBeInTheDocument();
    expect(bridge.workflowArtifact).toHaveBeenCalledTimes(2);
  });

  it('says "none" for an agent step that produced no documents', async () => {
    const user = userEvent.setup();
    installBridge(
      fakeBridge({
        workflowArtifact: vi.fn(() => Promise.resolve(ok({ artifacts: [] }))),
      }),
    );
    render(
      <RunScreen
        {...props}
        snapshot={workflowSnapshot({
          steps: [done("brief", "Client briefing")],
        })}
      />,
    );
    await user.click(
      await screen.findByRole("button", { name: /Client briefing/ }),
    );
    expect(
      await screen.findByText("This step produced no documents."),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Try again" }),
    ).not.toBeInTheDocument();
  });

  it("shows a built-in step as its parts only: no activity log and no documents, even when the documents call failed", async () => {
    const user = userEvent.setup();
    const bridge = fakeBridge({
      workflowArtifact: vi.fn(() => Promise.resolve(fail("no documents here"))),
    });
    installBridge(bridge);
    render(
      <RunScreen
        {...props}
        snapshot={workflowSnapshot({
          steps: [
            workflowStep({
              id: "project",
              title: "Project setup",
              status: "done",
              started_at: 1,
              finished_at: 5,
              substeps: [
                { id: "tools", title: "Tools", status: "done", message: null },
                {
                  id: "kit",
                  title: "Kit",
                  status: "skipped",
                  message: "already there",
                },
                {
                  id: "push",
                  title: "Push",
                  status: "failed",
                  message: "refused",
                },
              ],
            }),
          ],
        })}
      />,
    );
    await user.click(
      await screen.findByRole("button", { name: /Project setup/ }),
    );

    const parts = screen.getByRole("list", { name: "Parts of this step" });
    const rows = within(parts).getAllByRole("listitem");
    expect(rows.map((row) => row.getAttribute("data-status"))).toEqual([
      "done",
      "skipped",
      "failed",
    ]);
    // Every part says its state in words, whatever its mark looks like.
    expect(rows[0]).toHaveTextContent(/Tools.*done/i);
    // A finished part says "done" to a screen reader only; any other state is written out.
    expect(within(rows[0]!).getByText("done")).toHaveClass("sr-only");
    expect(within(rows[1]!).getByText("skipped")).not.toHaveClass("sr-only");
    expect(rows[1]).toHaveTextContent(/Kit.*skipped.*already there/i);
    expect(rows[2]).toHaveTextContent(/Push.*failed.*refused/i);

    // A built-in step makes no documents, so none are asked for.
    expect(bridge.workflowArtifact).not.toHaveBeenCalled();
    expect(screen.queryByRole("log")).not.toBeInTheDocument();
    expect(screen.queryByText("Activity")).not.toBeInTheDocument();
    expect(screen.queryByText("Documents")).not.toBeInTheDocument();
    expect(
      screen.queryByText("The documents of this step could not be loaded."),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByText("This step produced no documents."),
    ).not.toBeInTheDocument();
  });

  it("keeps one persistent status region with the current step and no timer", () => {
    installBridge(fakeBridge());
    render(<RunScreen {...props} snapshot={workflowSnapshot()} />);
    const regions = screen.getAllByRole("status");
    expect(
      regions.some(
        (region) => region.textContent === "Client briefing: Running",
      ),
    ).toBe(true);
  });
});

describe("the images of a directory artifact", () => {
  const props = {
    definition: workflowDefinition(),
    projectName: 'Acme site',
    onBack: vi.fn(),
    onResumed: vi.fn(),
  };
  const logoStep = workflowStep({
    id: "logo",
    title: "Logo kit",
    status: "done",
    started_at: 1,
    finished_at: 5,
  });
  const image = (name: string) => ({
    name,
    path: `assets/logo/${name}`,
    kind: "image",
    size: 2048,
  });
  const directory = (files: unknown, truncated?: boolean) => ({
    key: "logo-files",
    path: "/work/site/assets/logo",
    kind: "directory",
    content: null,
    ...(files === undefined ? {} : { files }),
    ...(truncated === undefined ? {} : { truncated }),
  });
  const gallery = (artifact: unknown, extra: Record<string, unknown> = {}) =>
    fakeBridge({
      workflowArtifact: vi.fn(() =>
        Promise.resolve(ok({ artifacts: [artifact] }) as never),
      ),
      ...extra,
    });
  const open = async (user: ReturnType<typeof userEvent.setup>) => {
    render(
      <RunScreen
        {...props}
        snapshot={workflowSnapshot({ steps: [logoStep] })}
      />,
    );
    // A finished step that produced images opens by itself once its artifacts load; one that
    // did not stays closed. Wait for the answer, then open it only when it is still closed.
    const toggle = await screen.findByRole("button", { name: /Logo kit/ });
    await waitFor(() =>
      expect(window.devteam.workflowArtifact).toHaveBeenCalled(),
    );
    await waitFor(() =>
      expect(
        screen.queryByText("Loading the documents…"),
      ).not.toBeInTheDocument(),
    );
    if (toggle.getAttribute("aria-expanded") !== "true")
      await user.click(toggle);
  };
  const files = [
    image("mark.png"),
    image("wordmark.png"),
    {
      name: "colors.md",
      path: "assets/logo/colors.md",
      kind: "markdown",
      size: 300,
    },
  ];

  it("opens a finished step by itself when it produced images", async () => {
    installBridge(gallery(directory(files)));
    render(
      <RunScreen
        {...props}
        snapshot={workflowSnapshot({ steps: [logoStep] })}
      />,
    );
    expect(await screen.findByText("2 images")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Logo kit/ })).toHaveAttribute(
      "aria-expanded",
      "true",
    );
  });

  it("draws one card per image and none for the markdown file, and says how many other files the zip holds", async () => {
    const user = userEvent.setup();
    installBridge(gallery(directory(files)));
    await open(user);
    expect(await screen.findByText("2 images")).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Download mark.png" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Download wordmark.png" }),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Download colors.md" }),
    ).not.toBeInTheDocument();
    expect(screen.queryByText("colors.md")).not.toBeInTheDocument();
    expect(
      screen.getByText("1 other file is not shown here; the zip includes it."),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("region", { name: /Document:/ }),
    ).not.toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Show in folder" }),
    ).toBeInTheDocument();
  });

  it("shows a skeleton, then the image, and falls back to the icon for a failed preview", async () => {
    const user = userEvent.setup();
    const first = deferred<
      { readonly ok: true; readonly dataUrl: string } | { readonly ok: false }
    >();
    const bridge = gallery(
      directory([image("mark.png"), image("bad.png"), image("boom.png")]),
      {
        workflowArtifactPreview: vi.fn(
          (_p: string, _s: string, _k: string, file: string) =>
            file === "mark.png"
              ? first.promise
              : file === "bad.png"
                ? Promise.resolve({ ok: false } as const)
                : Promise.reject(new Error("x")),
        ),
      },
    );
    installBridge(bridge);
    await open(user);
    await screen.findByText("3 images");
    await waitFor(() =>
      expect(document.querySelectorAll('li[data-preview="icon"]')).toHaveLength(
        2,
      ),
    );
    expect(document.querySelector('li[data-preview="loading"]')).not.toBeNull();
    expect(bridge.workflowArtifactPreview).toHaveBeenCalledWith(
      "/work/site",
      "logo",
      "logo-files",
      "mark.png",
    );
    await act(async () => {
      first.resolve({ ok: true, dataUrl: PNG });
      await first.promise;
    });
    await waitFor(() =>
      expect(
        document.querySelector('li[data-preview="image"] img'),
      ).toHaveAttribute("src", PNG),
    );
  });

  it("refuses to draw an answer that is not a PNG data URL", async () => {
    const user = userEvent.setup();
    installBridge(
      gallery(directory([image("mark.png")]), {
        workflowArtifactPreview: vi.fn(() =>
          Promise.resolve({
            ok: true as const,
            dataUrl: "https://example.com/x.png",
          }),
        ),
      }),
    );
    await open(user);
    await waitFor(() =>
      expect(document.querySelector('li[data-preview="icon"]')).not.toBeNull(),
    );
    expect(document.querySelector("img")).toBeNull();
  });

  it("asks for at most three previews at once", async () => {
    const user = userEvent.setup();
    const answers = new Map<
      string,
      ReturnType<typeof deferred<{ readonly ok: false }>>
    >();
    const bridge = gallery(
      directory(
        Array.from({ length: 5 }, (_, index) => image(`i${index + 1}.png`)),
      ),
      {
        workflowArtifactPreview: vi.fn(
          (_p: string, _s: string, _k: string, file: string) => {
            const answer = deferred<{ readonly ok: false }>();
            answers.set(file, answer);
            return answer.promise;
          },
        ),
      },
    );
    installBridge(bridge);
    await open(user);
    await waitFor(() =>
      expect(bridge.workflowArtifactPreview).toHaveBeenCalledTimes(3),
    );
    await new Promise((resolve) => setTimeout(resolve, 30));
    expect(bridge.workflowArtifactPreview).toHaveBeenCalledTimes(3);
    await act(async () => {
      answers.get("i1.png")!.resolve({ ok: false });
      await answers.get("i1.png")!.promise;
    });
    await waitFor(() =>
      expect(bridge.workflowArtifactPreview).toHaveBeenCalledTimes(4),
    );
  });

  it("downloads one image with its step, key and name, and says what was saved", async () => {
    const user = userEvent.setup();
    const bridge = gallery(directory(files));
    installBridge(bridge);
    await open(user);
    await user.click(
      await screen.findByRole("button", { name: "Download mark.png" }),
    );
    expect(bridge.saveWorkflowArtifactFile).toHaveBeenCalledWith(
      "/work/site",
      "logo",
      "logo-files",
      "mark.png",
    );
    expect(await screen.findByText("Saved mark.png")).toBeInTheDocument();
  });

  it("says nothing when the save dialog is cancelled, and gives the reason when a save is refused", async () => {
    const user = userEvent.setup();
    const bridge = gallery(directory(files), {
      saveWorkflowArtifactFile: vi
        .fn()
        .mockResolvedValueOnce({ saved: false, cancelled: true })
        .mockResolvedValueOnce({
          saved: false,
          cancelled: false,
          message: "The disk is full.",
        }),
    });
    installBridge(bridge);
    await open(user);
    await user.click(
      await screen.findByRole("button", { name: "Download mark.png" }),
    );
    await waitFor(() =>
      expect(
        screen.getByRole("button", { name: "Download mark.png" }),
      ).toHaveAttribute("aria-disabled", "false"),
    );
    expect(screen.queryByText("Saved mark.png")).not.toBeInTheDocument();
    expect(
      screen.queryByText("The file was not saved"),
    ).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Download mark.png" }));
    expect(
      await screen.findByText("The file was not saved"),
    ).toBeInTheDocument();
    expect(screen.getByText("The disk is full.")).toBeInTheDocument();
  });

  it("saves everything as a zip, with every download disabled while it runs", async () => {
    const user = userEvent.setup();
    const pending = deferred<{ readonly saved: true }>();
    const bridge = gallery(directory(files), {
      saveWorkflowArtifactZip: vi.fn(() => pending.promise),
    });
    installBridge(bridge);
    await open(user);
    await user.click(
      await screen.findByRole("button", { name: "Download all (.zip)" }),
    );
    expect(bridge.saveWorkflowArtifactZip).toHaveBeenCalledWith(
      "/work/site",
      "logo",
      "logo-files",
    );
    expect(screen.getByRole("button", { name: "Saving…" })).toHaveAttribute(
      "aria-disabled",
      "true",
    );
    expect(
      screen.getByRole("button", { name: "Download mark.png" }),
    ).toHaveAttribute("aria-disabled", "true");
    expect(
      screen.getByRole("button", { name: "Download wordmark.png" }),
    ).toHaveAttribute("aria-disabled", "true");
    await act(async () => {
      pending.resolve({ saved: true });
      await pending.promise;
    });
    expect(
      await screen.findByText("Saved the files as a .zip"),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Download all (.zip)" }),
    ).toHaveAttribute("aria-disabled", "false");
    expect(
      screen.getByRole("button", { name: "Download mark.png" }),
    ).toHaveAttribute("aria-disabled", "false");
  });

  it("says only the first files are shown when the list was cut", async () => {
    const user = userEvent.setup();
    installBridge(gallery(directory([image("mark.png")], true)));
    await open(user);
    expect(
      await screen.findByText(
        "Only the first files are shown. The zip has all of them.",
      ),
    ).toBeInTheDocument();
  });

  it("keeps the path and Show in folder for a directory without a file list", async () => {
    const user = userEvent.setup();
    installBridge(gallery(directory(undefined)));
    await open(user);
    expect(
      await screen.findByText("/work/site/assets/logo"),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Show in folder" }),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Download all (.zip)" }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("region", { name: /Document:/ }),
    ).not.toBeInTheDocument();
  });

  it("restores the buttons and shows one refusal toast when a save rejects", async () => {
    const user = userEvent.setup();
    installBridge(
      gallery(directory(files), {
        saveWorkflowArtifactFile: vi.fn(() =>
          Promise.reject(new Error("boom")),
        ),
      }),
    );
    await open(user);
    await user.click(
      await screen.findByRole("button", { name: "Download mark.png" }),
    );
    expect(
      await screen.findByText("The file was not saved"),
    ).toBeInTheDocument();
    expect(screen.getAllByText("The file was not saved")).toHaveLength(1);
    expect(screen.getByText(/boom/)).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Download mark.png" }),
    ).not.toHaveAttribute("aria-disabled", "true");
    expect(
      screen.getByRole("button", { name: "Download all (.zip)" }),
    ).not.toHaveAttribute("aria-disabled", "true");
  });

  it("keeps focus on the pressed button, marks every download aria-disabled and announces the save", async () => {
    const user = userEvent.setup();
    const pending = deferred<{ readonly saved: true }>();
    installBridge(
      gallery(directory(files), {
        saveWorkflowArtifactFile: vi.fn(() => pending.promise),
      }),
    );
    await open(user);
    const button = await screen.findByRole("button", {
      name: "Download mark.png",
    });
    await user.click(button);
    expect(button).toHaveFocus();
    expect(button).toHaveAttribute("aria-disabled", "true");
    expect(button).not.toBeDisabled();
    expect(
      screen.getByRole("button", { name: "Download wordmark.png" }),
    ).toHaveAttribute("aria-disabled", "true");
    expect(
      screen.getByRole("button", { name: "Download all (.zip)" }),
    ).toHaveAttribute("aria-disabled", "true");
    expect(
      screen
        .getAllByRole("status")
        .some((region) => region.textContent === "Saving mark.png…"),
    ).toBe(true);
    await user.click(
      screen.getByRole("button", { name: "Download wordmark.png" }),
    );
    expect(window.devteam.saveWorkflowArtifactFile).toHaveBeenCalledTimes(1);
    await act(async () => {
      pending.resolve({ saved: true });
      await pending.promise;
    });
    await waitFor(() =>
      expect(
        screen
          .getAllByRole("status")
          .some((region) => region.textContent?.startsWith("Saving")),
      ).toBe(false),
    );
    expect(button).toHaveAttribute("aria-disabled", "false");
  });

  it("announces the zip save", async () => {
    const user = userEvent.setup();
    const pending = deferred<{ readonly saved: true }>();
    installBridge(
      gallery(directory(files), {
        saveWorkflowArtifactZip: vi.fn(() => pending.promise),
      }),
    );
    await open(user);
    await user.click(
      await screen.findByRole("button", { name: "Download all (.zip)" }),
    );
    expect(
      screen
        .getAllByRole("status")
        .some((region) => region.textContent === "Saving the files as a .zip…"),
    ).toBe(true);
    await act(async () => {
      pending.resolve({ saved: true });
      await pending.promise;
    });
  });

  it("lists the cards as a list, on a checkerboard only where an image is drawn", async () => {
    const user = userEvent.setup();
    installBridge(
      gallery(directory([image("mark.png"), image("bad.png")]), {
        workflowArtifactPreview: vi.fn(
          (_p: string, _s: string, _k: string, file: string) =>
            Promise.resolve(
              file === "mark.png"
                ? { ok: true as const, dataUrl: PNG }
                : ({ ok: false } as const),
            ),
        ),
      }),
    );
    await open(user);
    expect(await screen.findByRole("list", { name: "Images" })).toHaveAttribute(
      "role",
      "list",
    );
    await waitFor(() =>
      expect(document.querySelector('li[data-preview="image"]')).not.toBeNull(),
    );
    await waitFor(() =>
      expect(document.querySelector('li[data-preview="icon"]')).not.toBeNull(),
    );
    expect(
      document.querySelector('li[data-preview="image"] span'),
    ).toHaveClass("checker-bg");
    expect(
      document.querySelector('li[data-preview="icon"] span'),
    ).not.toHaveClass("checker-bg");
  });

  it("shows the skeleton, not the icon, for a preview not asked for yet", async () => {
    const user = userEvent.setup();
    const answers = Array.from({ length: 4 }, () =>
      deferred<{ readonly ok: false }>(),
    );
    let next = 0;
    installBridge(
      gallery(
        directory(
          Array.from({ length: 4 }, (_, index) => image(`q${index}.png`)),
        ),
        {
          workflowArtifactPreview: vi.fn(() => answers[next++]!.promise),
        },
      ),
    );
    await open(user);
    await screen.findByText("4 images");
    expect(document.querySelectorAll('li[data-preview="icon"]')).toHaveLength(
      0,
    );
    await act(async () => {
      for (const answer of answers) answer.resolve({ ok: false });
      await Promise.all(answers.map((answer) => answer.promise));
    });
  });

  it("never draws an image for a file removed while its preview was pending", async () => {
    const pending = deferred<{ readonly ok: true; readonly dataUrl: string }>();
    installBridge(
      fakeBridge({
        workflowArtifactPreview: vi.fn(
          (_p: string, _s: string, _k: string, file: string) =>
            file === "gone.png"
              ? pending.promise
              : Promise.resolve({ ok: false as const }),
        ),
      }),
    );
    const view = renderScreen(
      <ArtifactGallery
        projectPath="/work/site"
        stepId="logo"
        artifactKey="k"
        files={[image("gone.png")]}
        truncated={false}
        onReveal={vi.fn()}
      />,
    );
    await waitFor(() =>
      expect(window.devteam.workflowArtifactPreview).toHaveBeenCalledTimes(1),
    );
    view.rerender(
      <ArtifactGallery
        projectPath="/work/site"
        stepId="logo"
        artifactKey="k"
        files={[image("kept.png")]}
        truncated={false}
        onReveal={vi.fn()}
      />,
    );
    await act(async () => {
      pending.resolve({ ok: true, dataUrl: PNG });
      await pending.promise;
    });
    expect(document.querySelector("img")).toBeNull();
    expect(screen.queryByText("gone.png")).not.toBeInTheDocument();
  });

  it("causes no state update error when a preview answers after the gallery is gone", async () => {
    const errors = vi
      .spyOn(console, "error")
      .mockImplementation(() => undefined);
    const pending = deferred<{ readonly ok: true; readonly dataUrl: string }>();
    installBridge(
      fakeBridge({ workflowArtifactPreview: vi.fn(() => pending.promise) }),
    );
    const view = renderScreen(
      <ArtifactGallery
        projectPath="/work/site"
        stepId="logo"
        artifactKey="k"
        files={[image("a.png")]}
        truncated={false}
        onReveal={vi.fn()}
      />,
    );
    await waitFor(() =>
      expect(window.devteam.workflowArtifactPreview).toHaveBeenCalledTimes(1),
    );
    view.unmount();
    await act(async () => {
      pending.resolve({ ok: true, dataUrl: PNG });
      await pending.promise;
    });
    expect(errors).not.toHaveBeenCalled();
  });
});

describe("the activity log", () => {
  const line = (seq: number, extra: Partial<WorkflowActivityEntry> = {}): WorkflowActivityEntry => ({
    seq,
    step: "brief",
    message: `line ${String(seq)}`,
    level: "info",
    ...extra,
  });
  const lines = (count: number) => Array.from({ length: count }, (_, index) => line(index + 1));

  /**
   * jsdom lays nothing out: give the box a height, a content height that grows with the lines and
   * opened details, and a `scrollTop` that cannot pass the end, as in a browser.
   */
  function measured(log: HTMLElement, perLine = 26, visible = 100) {
    const height = () => (log.querySelectorAll("li").length + log.querySelectorAll("pre").length * 3) * perLine;
    let top = 0;
    Object.defineProperty(log, "clientHeight", { configurable: true, get: () => visible });
    Object.defineProperty(log, "scrollHeight", { configurable: true, get: height });
    Object.defineProperty(log, "scrollTop", {
      configurable: true,
      get: () => top,
      set: (value: number) => {
        top = Math.max(0, Math.min(value, height() - visible));
      },
    });
  }
  const end = (count: number, perLine = 26, visible = 100) => count * perLine - visible;
  const scrollTo = (log: HTMLElement, top: number) => {
    log.scrollTop = top;
    fireEvent.scroll(log);
  };

  it("opens a line that has more to show, and closes it again", async () => {
    const user = userEvent.setup();
    renderScreen(
      <ActivityLog
        label="Activity: Client briefing"
        entries={[
          line(1, { message: "Shell: Resolve the briefing path", detail: "bash scripts/doc-path.sh client-briefing\ngit status" }),
          line(2, { message: "Read docs/briefing.md" }),
          line(3, { message: "Shell: push failed", level: "error", detail: "git push" }),
        ]}
      />,
    );
    const log = screen.getByRole("log", { name: "Activity: Client briefing" });
    // Only a line with a detail is a control; the others stay plain text.
    expect(within(log).getAllByRole("button")).toHaveLength(2);
    expect(within(log).getByText("Read docs/briefing.md").closest("button")).toBeNull();

    const shell = within(log).getByRole("button", { name: "Shell: Resolve the briefing path" });
    expect(shell).toHaveAttribute("aria-expanded", "false");
    expect(within(log).queryByText(/doc-path\.sh/)).not.toBeInTheDocument();
    await user.click(shell);
    expect(shell).toHaveAttribute("aria-expanded", "true");
    const detail = within(log).getByText(/doc-path\.sh/);
    // The command is shown as text, line breaks kept.
    expect(detail.tagName).toBe("PRE");
    expect(detail.textContent).toBe("bash scripts/doc-path.sh client-briefing\ngit status");
    expect(shell).toHaveAttribute("aria-controls", detail.id);
    await user.click(shell);
    expect(within(log).queryByText(/doc-path\.sh/)).not.toBeInTheDocument();

    // A line's level is said in words inside its control too.
    expect(within(log).getByRole("button", { name: /^error:\s*Shell: push failed$/ })).toBeInTheDocument();
  });

  it("follows new lines, stops when the reader scrolls up and follows again at the end", () => {
    const view = renderScreen(<ActivityLog label="Activity" entries={lines(10)} />);
    const log = screen.getByRole("log", { name: "Activity" });
    measured(log);
    const add = (count: number) => view.rerender(<ActivityLog label="Activity" entries={lines(count)} />);

    add(11);
    expect(log.scrollTop).toBe(end(11));
    // Two lines at once are taller than the slack; the scroll event of the box's own jump, which
    // arrives afterwards, finds the box at its end and changes nothing.
    add(13);
    expect(log.scrollTop).toBe(end(13));
    fireEvent.scroll(log);
    add(16);
    expect(log.scrollTop).toBe(end(16));

    // The reader scrolls up: new lines no longer move the box.
    scrollTo(log, 50);
    add(18);
    expect(log.scrollTop).toBe(50);
    // Scrolling down without reaching the end is still reading.
    scrollTo(log, 120);
    add(19);
    expect(log.scrollTop).toBe(120);

    // Back at the end (within the slack): it follows again.
    scrollTo(log, end(19) - 10);
    add(20);
    expect(log.scrollTop).toBe(end(20));
  });

  it("keeps a scroll up whose event has not arrived when the next line does", () => {
    const view = renderScreen(<ActivityLog label="Activity" entries={lines(10)} />);
    const log = screen.getByRole("log", { name: "Activity" });
    measured(log);
    view.rerender(<ActivityLog label="Activity" entries={lines(11)} />);
    expect(log.scrollTop).toBe(end(11));
    // The wheel moved the box, and a line lands before the browser reports the scroll.
    log.scrollTop = 40;
    view.rerender(<ActivityLog label="Activity" entries={lines(12)} />);
    expect(log.scrollTop).toBe(40);
    fireEvent.scroll(log);
    view.rerender(<ActivityLog label="Activity" entries={lines(13)} />);
    expect(log.scrollTop).toBe(40);
  });

  it("stops following when a line is opened to be read, and follows again once it is closed at the end", async () => {
    const user = userEvent.setup();
    const entries = [...lines(5), line(6, { message: "Shell: build", detail: "npm run build" })];
    const view = renderScreen(<ActivityLog label="Activity" entries={entries} />);
    const log = screen.getByRole("log", { name: "Activity" });
    measured(log);
    const show = (...more: WorkflowActivityEntry[]) => view.rerender(<ActivityLog label="Activity" entries={[...entries, ...more]} />);
    show(line(7));
    expect(log.scrollTop).toBe(end(7));

    // The opened detail makes the content taller than the slack allows: the reader is reading.
    const shell = within(log).getByRole("button", { name: "Shell: build" });
    await user.click(shell);
    expect(within(log).getByText("npm run build")).toBeInTheDocument();
    // Closed with nothing new in between, the box is at its end again and no scroll event says so.
    await user.click(shell);
    show(line(7), line(8));
    expect(log.scrollTop).toBe(end(8));

    // Opened again, a line that arrives meanwhile does not move the box.
    await user.click(shell);
    show(line(7), line(8), line(9));
    expect(log.scrollTop).toBe(end(8));
  });
});
