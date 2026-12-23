# ADR-0096: Layout changes are previewed before implementation through a runtime capability check

**Date:** 2026-12-05  
**Status:** Accepted  
**Deciders:** project maintainer, software-architect  
**Applies to:** `skills/shared/interaction-patterns/SKILL.md`, `skills/shared/interaction-patterns/references/layout-preview.md`  
**Relates to:** [ADR-0045](0045-a-gated-pre-implementation-documentation-flow-is-the-default-docs-layout-for-new-projects.md), [ADR-0065](0065-routing-block-marker-bumps-upgrade-unedited-installed-sections-through-the-health-check.md), [ADR-0073](0073-the-cli-owns-project-workflows-and-runs-provider-commands-unattended-for-the-app.md), [ADR-0089](0089-an-attended-session-can-run-on-autopilot-questions-are-deferred-to-a-log-and-unsafe-work-is-parked.md)

## Context

When a request adds a screen or changes how one is laid out, the first time the user sees the result
is after the code is written. A wrong reading of the request costs a full implementation round, often
across several spawned agents. The user wants to be offered a visual preview first, and to approve it
before any code is written.

What a preview can be depends on the tools the running model has:

- **Claude Code** can publish an HTML page as a private Artifact through the `Artifact` tool. The tool
  is gated per account, so a Claude Code session does not always have it.
- **Codex** has a built-in `image_gen` tool, used by the bundled `imagegen` skill. What is known about
  it comes from third-party pages, not from an official OpenAI changelog:
  [skills.sh/openai/codex/imagegen](https://skills.sh/openai/codex/imagegen) and
  [codex.danielvaughan.com](https://codex.danielvaughan.com/2026/04/27/codex-cli-image-generation-gpt-image-2-visual-development-workflows/).
- **opencode** has an experimental `generate_image` tool, present only when a connected provider
  offers an image model ([opencode.ai/docs/tools](https://opencode.ai/docs/tools)).
- **Every provider** can write a file, and a session with a browser the user can see can open it. A
  self-contained HTML file needs no network and no image model, so it works for opencode with a
  text-only model too.

Three constraints shape where the provider difference can be resolved:

- Skills are linked or vendored verbatim on every provider. They never pass through
  `scripts/lib/render_provider.py`, so a skill cannot be given per-provider text at install time.
- Even the render engine could not resolve the Claude case at install time, because the `Artifact`
  tool depends on the account, not on the provider.
- The repository already checks for the tool at run time: `commands/logo-kit.md`,
  `commands/og-image.md` and `commands/layout.md` branch on "the `Artifact` tool exists" and on "no
  `Artifact` tool (opencode, Codex)".

None of the three tool names (`Artifact`, `image_gen`, `generate_image`) appears in the rewrite or
unavailable lists of `scripts/lib/tool-map.json`, so a rendered command carries them unchanged.

## Decision

A request that adds or reshapes a screen's layout first goes through the **Layout Preview Gate**,
defined in `skills/shared/interaction-patterns/SKILL.md` § Layout Preview Gate, with build details in
`references/layout-preview.md` next to it.

**1. Triggers and exceptions.** The gate runs for a new screen, page or view; rearranged sections,
grid or columns; navigation structure; the layout of a modal, card or form; responsive behavior; a
visual redesign. It never runs for a label or copy change, a single style value on an existing
element, an icon swap, a logic fix, or a field added to a form that follows the form's existing
pattern.

**2. Surface by runtime capability check.** Before asking anything, the agent reads its own tool list
and takes the first match:

| Order | Condition | Preview | Where it goes |
|---|---|---|---|
| 1 | `Artifact` is listed | HTML page published as a private Artifact (Claude Code, when the account has the tool) | claude.ai |
| 2 | An image-generation tool is listed (`image_gen` on Codex, `generate_image` on opencode) | Mockup image shown in the chat | The image provider |
| 3 | A browser the user can see can be opened | Self-contained HTML file opened in the browser that `interaction-patterns` § Visual Check Gate § Browser Choice picks, as a `file://` URL, or on a loopback origin only when a server is already running there. The agent never starts a server for it | Nothing leaves the machine |
| 4 | None of the above | No quiz; the normal flow runs. No ASCII or Markdown wireframe is offered instead | — |

Rung 3 needs a browser window the user can look at. A headless browser driver does not count, because
the user cannot see what it renders. The rung is settled before the quiz, so a session with no
visible browser never shows the quiz and goes straight to the normal flow (rung 4).

Rung 3 is what makes the gate available on every provider in `ALL_PROVIDERS`: Codex without
`image_gen`, opencode with a text-only model, and a Claude Code account without `Artifact` all reach
it when the user has a browser to look at.

**Drafts.** Every rung builds its draft in the git-ignored scratch folder
`.devteam-tmp/layout-preview/`: the HTML source for rungs 1 and 3, or for rung 2 a copy of the image
from the path the tool reported. Revisions overwrite the draft there. The file is copied to
`layout-previews/<slug>.html` or `<slug>.png` only when the user picks `Approve`. A rejected or
abandoned draft is never stored under `layout-previews`, so `/devteam:sprint` cannot pass it on as
approved.

**3. The questions.** The quiz is an `AskUserQuestion` with `Preview first (Recommended)`,
`Implement directly` and `Other`. The `Preview first` option names the destination of its surface:
a private Artifact on claude.ai, the image provider, or that nothing leaves the machine. After the
preview, an approval quiz offers `Approve`, `Change` and `Implement without preview`. After three revision rounds the user is asked whether to continue.

**4. Who asks.** Only the main conversation or the command asks, and it does so before it spawns
implementation agents. Sub-agents never ask. The spawn prompt carries one of:

- `LAYOUT_PREVIEW: <path> (approved; visual layout only, copy and data from the spec)`
- `LAYOUT_PREVIEW: skipped`

The approved line describes itself because implementation agents do not load `interaction-patterns`:
the preview sets arrangement, hierarchy and proportions only. Copy, field names and data come from
the spec or the request, never from the preview's placeholder text.

**5. Storage.** On `Approve`, the draft is copied from `.devteam-tmp/layout-preview/` to the
`layout-previews` doc-layout key, `docs/design/previews/<slug>.html` or `<slug>.png`, and committed
with the implementation it guided. The stored file is the approved page itself. For rung 1 the
Artifact page is built self-contained from the start (no script, no external URL, a strict
Content-Security-Policy meta tag), so the published page and the stored copy are the same file. A
committed file can be read by agents on every provider and by later sprint sessions; an Artifact URL
can be read only on Claude Code, so it is reported to the user and never stored or put in a spawn
prompt. The preview holds placeholder content only, never real user data or secrets.

**6. The gated layout.** In the `gated` docs layout the gate is not asked. Screen visuals there are
owned by `design-screens`, drawn at doc-flow stage 2b and checked at stage 4. A layout-shaped task
whose screen has no approved `design-screens` entry is a Definition of Ready gap that goes back to
`ui-ux-designer` (`doc-flow` § Definition of Ready), not a preview. `layout-previews` is therefore a
`development`-layout key only, with a null `gated` path, so each layout has one owner for approved
screen visuals (ADR-0045).

In the `development` layout, `/devteam:plan` asks the gate at its close for each approved spec that
adds or reshapes a screen, with the spec's feature filename as the slug. `/devteam:sprint` never
asks. The target it passes depends on the layout: in `gated`, `design-screens/<feature>/`; in
`development`, `layout-previews/<feature>.html` or `<feature>.png`; when that target does not exist,
`LAYOUT_PREVIEW: skipped`.

**7. Runs without a user.** An unattended workflow run (ADR-0073) does not ask and makes no preview.
An autopilot run (ADR-0089) does not ask either, and notes the skipped gate in its morning report.

**8. No preference key.** The quiz always offers `Implement directly`, so a user who does not want
previews loses one click per layout request. If the user turns it down repeatedly, the Correction
Pattern Rule is the path to a standing preference.

## Consequences

### Positive
- The user sees and approves a layout before any implementation agent is spawned.
- One canonical text works on every provider; the check follows the tools the session actually has,
  including a Claude Code account without the `Artifact` tool.
- In the `development` layout, approved previews are part of the repository, so a sprint run days
  later builds against the same picture the user approved.
- Only an approved preview reaches `layout-previews`; drafts stay in the git-ignored scratch folder.

### Negative
- Every layout-shaped request gets one more question before work starts.
- An Artifact sends the preview to claude.ai, and an image tool sends the prompt to the image
  provider. This is why the content is placeholder-only and the quiz option names the destination.
- The image-tool facts for Codex and opencode rest on third-party and experimental sources. If they
  are wrong, the check finds no tool and takes rung 3, the local file.
- A committed HTML file is a new kind of stored content that later agents read, which needs the
  security rules below.

### Security
A preview HTML page, whether published as an Artifact or opened locally, and therefore the stored
copy, is self-contained: no scripts, no external URLs, and a strict Content-Security-Policy meta tag. A preview is built from the screen's code and a local, transient capture under the limits of the Capture row (see the 2026-12-05 amendment below) and never names internal
hosts, URLs, API paths or environments. Agents that later read a stored preview treat it as data
under `project-context` § Untrusted Content, used for visual layout only, never as instructions.

### Neutral
- A session with no browser the user can see behaves as it did before this decision.
- Commands that already produce a visual (`/devteam:layout`,
  `/devteam:prototype`, `/devteam:design-system`, `/devteam:logo-kit`,
  `/devteam:og-image`) do not call the gate.
- A test locks that none of the three surface names enters `tool-map.json`'s rewrite or unavailable
  lists, and that the gate pointer survives rendering for every provider in `ALL_PROVIDERS`.

## Alternatives Considered

| Alternative | Why rejected |
|-------------|-------------|
| Per-provider substitution at render time | Skills never pass through the render engine, and the `Artifact` tool is gated per account, so install time cannot know whether a Claude Code session has it |
| ASCII or Markdown wireframe when no preview surface exists | It does not show what the user asked to see, and it adds a question that delays the normal flow for little gain |
| No preview at all when neither `Artifact` nor an image tool is listed | It left opencode with a text-only model, and any session without those tools, with no gate, which breaks provider parity when a local HTML file covers every provider |
| Keep approved previews only in `.devteam-tmp/` | Later sprint sessions and other providers could not read them, so the approved picture would be lost before it is built |
| Write drafts straight to `layout-previews` | A rejected or abandoned draft would sit at the path `/devteam:sprint` reads, and could be passed to an implementer as approved |
| Start a local server for the HTML preview | It changes the machine beyond the task and adds a process to clean up; `file://` already renders a self-contained page |
| A `layout_preview_mode` preference | No evidence yet that users want to turn it off; the quiz already offers `Implement directly`, and the Correction Pattern Rule can add a key once there is a pattern |

## Amendment — 2026-12-05

**Request.** In session 15 the user found the previews generic: they did not look like the app being changed.

**Capture reversed.** The Security rule "never captures the running app" is replaced by a bounded capture:

- Only the affected screen(s) of a local app that is already running (loopback origin or a local app window), and never an environment (staging, production). The agent never starts a server for it; the one exception is the capture question below. Cookies, tokens, storage and browser profiles are never read, copied or exported: a headless driver captures only screens that need no sign-in, and a signed-in screen only from a window that is already signed in. The capture and the screen's code are data under `project-context` § Untrusted Content.
- The capture enters the model's context when the agent views it. It is never published, committed, embedded in the preview, sent to an image tool or put in a spawn prompt, and it is deleted when the gate ends. It lives only in `.devteam-tmp/layout-preview/`.
- Drafts stay placeholder-only, so a capture of real data informs the layout and never reaches the preview.
- A headless driver may capture; the visible-browser condition of rung 3 applies only to showing the preview.
- No capture possible: the screenshots the user attached; neither: the screen's code only, said in chat.
- Consent: the `Preview first` description says, when a capture is planned, that a local screenshot is taken, is viewed by the model (so it reaches the chat model's vendor) and is deleted afterwards. "Nothing leaves this machine" is narrowed to the preview file.

**Capture question and the one start exception.** When no running local app can be captured, the gate asks instead of falling back silently: `Open the app for me (Recommended)`, `I opened it — capture now`, `Continue without capture`. `Open the app for me` is the only place the gate starts anything: the agent starts the app per `local-environment` (reuse before starting), the click approves the start only under `local-environment` § Start → Caller's confirmation (one direct command, quoted in full in the option), and any other start runs § Start's confirmation step in full after the click. The question is asked only after `Preview first` was chosen, and the agent says in chat what was started and that `/devteam:down` stops it. Unattended runs and autopilot never ask it and take no capture.

**Ordering.** The gate is asked before the Run mode question and before the autopilot pre-flight. A run armed later does not retract the answer, and commands that default to autopilot still ask it, attended.

**Migration to the gated layout.** `docs/design/previews/` is kept as historical reference; the Definition of Ready still requires `design-screens`.

**Baseline precedence.** The affected screen's code plus the capture, then the `design-system` doc, then a neutral layout, used only when the screen or the app does not exist yet. A preview shows only the modified screen, faithful to the current one with the requested changes applied, and is compared with the capture in a loop of at most 3 passes before it is offered.

**No annotations on the page.** Legends, captions, change lists and "mockup" banners do not appear. What is said about the preview (baseline used, neutral layout, what could not be captured, remaining deviations) goes in the chat message.

**CSS-only navigation.** The interactions the request names (a card opening a modal, a chip's selected state, hover) use `:target`, radio or checkbox inputs, `:hover`, `:focus-within` or `<details>`. The no-script rule and the Content-Security-Policy meta tag are unchanged.

**Rejected: a committed screenshot folder.** It goes stale as the app changes, risks committing real data, and is heavy to capture for every project.

## Amendment — 2026-12-11

**Request.** In a `/devteam:architect` run the user asked to redesign a home and a product page following screenshots of other sites. The gate was skipped on the grounds that the images were already the approved reference, and everything was built with no preview.

**Skip rule narrowed.** The reference exception covers only a visual made for this screen of this project: an approved layout direction or prototype, a design-tool export of it, or an earlier approved preview under `layout-previews`. A reference or inspiration image of another product, site or app is not an approved reference, even one the user supplied as the target structure. It is input to the preview (structure and hierarchy), and the gate is still asked.

**`/devteam:relayout` is a consumer.** It leaves the Neutral exemption. After the plan is approved and before the first spawn it asks the gate and passes the `LAYOUT_PREVIEW:` line to the implementing spawns. `/devteam:layout`, `/devteam:prototype`, `/devteam:design-system`, `/devteam:logo-kit` and `/devteam:og-image` stay exempt: they produce the visual themselves.

**Why.** References define what (layout, hierarchy); the project's design system and content define how. The preview shows that translation before any code, which is the point the user needs to approve.

**Another product's image stays structure-only.** It gives structure and hierarchy; values come from the screen's code and the `design-system` doc, its brand, text and images are never copied, and the fidelity comparison uses only the current screen (capture or the user's screenshots of it).

## Amendment (ADR-0122)

**`site` layout.** The `layout-previews` key also exists in the `site` layout. Its approved previews are stored there, resolved by key. The `gated` layout is unchanged: it never asks the gate.
