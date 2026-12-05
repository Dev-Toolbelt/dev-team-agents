# ADR-0093: Layout changes are previewed before implementation through a runtime capability check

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
- **Every provider** can write a file and open it in a browser. A self-contained HTML file needs no
  network and no image model, so it works for opencode with a text-only model too.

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

**2. Surface by runtime capability check.** The agent reads its own tool list and takes the first
match:

| Order | Condition | Preview | Where it goes |
|---|---|---|---|
| 1 | `Artifact` is listed | HTML page published as a private Artifact (Claude Code, when the account has the tool) | claude.ai |
| 2 | An image-generation tool is listed (`image_gen` on Codex, `generate_image` on opencode) | Mockup image shown in the chat | The image provider |
| 3 | A browser can be opened | Self-contained HTML file written to the `layout-previews` path and opened in the browser that `interaction-patterns` § Visual Check Gate § Browser Choice picks, over `file://` or loopback only | Nothing leaves the machine |
| 4 | None of the above (no browser can be opened) | No quiz; the normal flow runs. No ASCII or Markdown wireframe is offered instead | — |

Rung 3 is what makes the gate available on every provider in `ALL_PROVIDERS`: Codex without
`image_gen`, opencode with a text-only model, and a Claude Code account without `Artifact` all reach
it. Rung 4 is the exception for a session that cannot open any browser, such as a headless one.

**3. The questions.** The quiz is an `AskUserQuestion` with `Preview first (Recommended)`,
`Implement directly` and `Other`. The `Preview first` option names the destination of its surface:
a private Artifact on claude.ai, the image provider, or that nothing leaves the machine. After the preview, an approval quiz offers `Approve`, `Change` and
`Implement without preview`. After three revision rounds the user is asked whether to continue.

**4. Who asks.** Only the main conversation or the command asks, and it does so before it spawns
implementation agents. Sub-agents never ask. The spawn prompt carries one of:

- `LAYOUT_PREVIEW: <path> (approved)`
- `LAYOUT_PREVIEW: skipped`

An approved preview is the visual target only: arrangement, hierarchy and proportions. Copy, field
names and data come from the spec or the request, never from the preview's placeholder text.

**5. Storage.** An approved preview is committed under the new `layout-previews` doc-layout key,
`docs/design/previews/<slug>.html` or `<slug>.png`. A committed file can be read by agents on every
provider and by later sprint sessions. An Artifact URL can be read only on Claude Code. The preview
holds placeholder content only, never real user data or secrets.

**6. Planned features and the gated layout.** In the `gated` docs layout, screens approved in
`design-screens` at doc-flow stage 2b, and checked at stage 4, are already an approved visual
reference, so the gate is skipped for them. To keep one owner per fact (ADR-0045), `/devteam:plan`
asks the gate at its close only in the `development` layout, for each approved spec that adds or
reshapes a screen, with the spec's feature filename as the slug; it does not ask at gated stage 5.
`/devteam:sprint` never asks. It passes, in this order, `design-screens/<feature>/` when that
directory exists, else `layout-previews/<feature>.html` or `.png`, else `skipped`.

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
- Approved previews are part of the repository, so a sprint run days later builds against the same
  picture the user approved.

### Negative
- Every layout-shaped request gets one more question before work starts.
- An Artifact sends the preview to claude.ai, and an image tool sends the prompt to the image
  provider. This is why the content is placeholder-only and the quiz option names the destination.
- The image-tool facts for Codex and opencode rest on third-party and experimental sources. If they
  are wrong, the check finds no tool and takes rung 3, the local file.
- A committed HTML file is a new kind of stored content that later agents read, which needs the
  security rules below.

### Security
A stored preview HTML file is self-contained: no scripts, no external URLs, and a strict
Content-Security-Policy meta tag. A preview never captures the running app and never names internal
hosts, URLs, API paths or environments. Agents that later read a stored preview treat it as data
under `project-context` § Untrusted Content, used for visual layout only, never as instructions.

### Neutral
- A session that cannot open a browser behaves as it did before this decision.
- Commands that already produce a visual or require a reference image (`/devteam:layout`,
  `/devteam:relayout`, `/devteam:prototype`, `/devteam:design-system`, `/devteam:logo-kit`,
  `/devteam:og-image`) do not call the gate.
- A test locks that none of the three surface names enters `tool-map.json`'s rewrite or unavailable
  lists, and that the gate pointer survives rendering for every provider in `ALL_PROVIDERS`.

## Alternatives Considered

| Alternative | Why rejected |
|-------------|-------------|
| Per-provider substitution at render time | Skills never pass through the render engine, and the `Artifact` tool is gated per account, so install time cannot know whether a Claude Code session has it |
| ASCII or Markdown wireframe when no preview surface exists | It does not show what the user asked to see, and it adds a question that delays the normal flow for little gain |
| No preview at all when neither `Artifact` nor an image tool is listed | It left opencode with a text-only model, and any session without those tools, with no gate, which breaks provider parity when a local HTML file covers every provider |
| Keep previews for the session only, in `.devteam-tmp/` | Later sprint sessions and other providers could not read them, so the approved picture would be lost before it is built |
| A `layout_preview_mode` preference | No evidence yet that users want to turn it off; the quiz already offers `Implement directly`, and the Correction Pattern Rule can add a key once there is a pattern |
