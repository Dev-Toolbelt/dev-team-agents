# ADR-0093: Layout changes are previewed before implementation through a runtime capability check

**Date:** 2026-12-05  
**Status:** Accepted  
**Deciders:** project maintainer, software-architect  
**Applies to:** `skills/shared/interaction-patterns/SKILL.md`, `skills/shared/interaction-patterns/references/layout-preview.md`  
**Relates to:** [ADR-0045](0045-a-gated-pre-implementation-documentation-flow-is-the-default-docs-layout-for-new-projects.md), [ADR-0073](0073-the-cli-owns-project-workflows-and-runs-provider-commands-unattended-for-the-app.md), [ADR-0089](0089-an-attended-session-can-run-on-autopilot-questions-are-deferred-to-a-log-and-unsafe-work-is-parked.md)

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

| Order | Tool listed | Preview |
|---|---|---|
| 1 | `Artifact` | HTML page published as a private Artifact (Claude Code, when the account has the tool) |
| 2 | An image-generation tool (`image_gen` on Codex, `generate_image` on opencode) | Mockup image shown in the chat |
| 3 | Neither | No quiz; the normal flow runs. No ASCII or Markdown wireframe is offered instead |

**3. The questions.** The quiz is an `AskUserQuestion` with `Preview first (Recommended)`,
`Implement directly` and `Other`. When the surface is an Artifact, the option text says the page is
published as a private Artifact. After the preview, an approval quiz offers `Approve`, `Change` and
`Implement without preview`. After three revision rounds the user is asked whether to continue.

**4. Who asks.** Only the main conversation or the command asks, and it does so before it spawns
implementation agents. Sub-agents never ask. The spawn prompt carries one of:

- `LAYOUT_PREVIEW: <path> (approved)`
- `LAYOUT_PREVIEW: skipped`

**5. Storage.** An approved preview is committed under the new `layout-previews` doc-layout key,
`docs/design/previews/<slug>.html` or `<slug>.png`. A committed file can be read by agents on every
provider and by later sprint sessions. An Artifact URL can be read only on Claude Code. The preview
holds placeholder content only, never real user data or secrets.

**6. Planned features.** `/devteam:plan` asks the gate at its close for each approved spec that adds
or reshapes a screen; the slug is the spec's feature filename. `/devteam:sprint` passes a stored
preview to its agents and never asks.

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
- An Artifact sends the preview to claude.ai. This is why the content is placeholder-only and the quiz
  option says where the page goes.
- The image-tool facts for Codex and opencode rest on third-party and experimental sources. If they
  are wrong, the check finds no tool and takes rung 3, the normal flow.

### Neutral
- A provider without a preview tool behaves as it did before this decision.
- Commands that already produce a visual or require a reference image (`/devteam:layout`,
  `/devteam:relayout`, `/devteam:prototype`, `/devteam:design-system`, `/devteam:logo-kit`,
  `/devteam:og-image`) do not call the gate.
- A test locks that none of the three surface names enters `tool-map.json`'s rewrite or unavailable
  lists, and that the gate pointer survives rendering for every provider in `ALL_PROVIDERS`.

## Alternatives Considered

| Alternative | Why rejected |
|-------------|-------------|
| Per-provider substitution at render time | Skills never pass through the render engine, and the `Artifact` tool is gated per account, so install time cannot know whether a Claude Code session has it |
| ASCII or Markdown wireframe when no preview tool exists | It does not show what the user asked to see, and it adds a question that delays the normal flow for little gain |
| Keep previews for the session only, in `.devteam-tmp/` | Later sprint sessions and other providers could not read them, so the approved picture would be lost before it is built |
| A `layout_preview_mode` preference | No evidence yet that users want to turn it off; the quiz already offers `Implement directly`, and the Correction Pattern Rule can add a key once there is a pattern |
