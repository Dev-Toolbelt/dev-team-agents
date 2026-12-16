# ADR-0117: Gated design artifacts have one pinned prototype version per feature, stable screen IDs and a derived per-task slice

**Date:** 2026-12-09  
**Status:** Accepted  
**Deciders:** project maintainer, software-architect  
**Applies to:** `skills/shared/doc-flow/SKILL.md`, `templates/design-flow-template.md`, `templates/screen-map-template.md`, `scripts/lib/design_flows.py`, `scripts/lib/spec_lint.py`, `scripts/lib/devteam/design.py`  
**Relates to:** [ADR-0045](0045-a-gated-pre-implementation-documentation-flow-is-the-default-docs-layout-for-new-projects.md), [ADR-0037](0037-spec-status-scenario-ids-and-a-mechanical-spec-lint-close-the-spec-driven-loop.md), [ADR-0096](0096-layout-changes-are-previewed-before-implementation-through-a-runtime-capability.md)

## Context

The gated layout (ADR-0045) stores design-tool exports as read-only dated folders
(`design-prototypes`), approved state PNGs (`design-screens`) and one flow per feature
(`design-flows`). A project that followed it end to end showed these gaps:

- Nothing says which dated prototype folder is current. Specs, flows, the design system and other
  docs each named a different version, PNGs were captured from older HTML than the latest export, and
  agents opened different files for the same screen.
- Sprint tasks link a spec, a flow and scenario IDs but no screen. Agents hop from scenarios to a flow
  to a screen section and end up loading whole 20–45 KB flow files and dozens of full-width PNGs.
- Cross-feature navigation (roles, entry points, journeys) and open design gaps had no owning
  document. doc-flow § Pacing already requires "design system and navigation" to be approved before
  stage 5 without naming where navigation lives, so the map was written ad hoc and its gaps never
  reached the tasks they affected.
- Statements such as "current version" and screen counts drifted in docs that did not own them.
- No rule told an implementing or QA agent when to read the HTML prototype and when to read a PNG.
- Folder slugs, screen names and contract area names diverged.

## Decision

Gated layout only; the `development` layout and its `layout-previews` (ADR-0096) are unchanged.

| Decision | Rule |
|---|---|
| One canonical version | The flow's frontmatter `prototype: <feature>/<YYYY-MM-DD>` is the only place a prototype version is named. Every other doc links the flow. Prototype folders stay read-only and dated |
| Bumping the pin | The designer imports a new dated folder, changes the pin and sets every state row of that flow back to `draft`, with an amendment entry. The existing frontend Definition of Ready row then blocks the feature's tasks until the PNGs are recaptured from the pinned version and approved |
| Stable screen IDs | `<feature>/<screen>`, with states as `<feature>/<screen>--<state>`. `<feature>` is the spec filename, the flow filename and the prototype and screens folder name; screen and state slugs are kebab-case. The prototype takes `?screen=<screen>&state=<state>`. An optional `@<breakpoint>` PNG suffix names a breakpoint token, by convention only |
| Screen map | A new owner doc, map key `design-map` (`design/screen-map.md`), owned by `ui-ux-designer` at stage 2b: roles, entry points, global navigation, screen inventory by ID, cross-feature journeys and gaps `G<n>`. It never states versions, counts or sprint order |
| Task link | A gated sprint task carries `**Screens**:` with screen IDs. Design gaps are derived, not typed: an open `G<n>` whose affected screens intersect the task's screens makes the task `[NOT-READY]` |
| Per-task slice | `devteam design slice TASK-NNN [--json]` derives, on demand, the task's screens, flow section ranges, states, pinned prototype URLs, PNG paths and status, open gaps and components. Nothing is stored, so it cannot go stale |
| Consumption | doc-flow § Design Consumption is the single rule: run the slice first, read only the flow sections it names, use the pinned HTML for structure and copy, open PNGs only for the touched states at the fidelity or QA check, and route a gap to the designer. Other skills and agents point at it |
| Drift checks | `spec-lint` reports missing or dangling pins, unknown screen IDs, open gaps and frontend tasks without screens as `[NOT-READY]`, and warns on a prototype version named outside the flow (`[DESIGN-DRIFT]`), an approved frontend spec with no flow, and design folders with no matching spec |

The static-site family (`/devteam:layout`, `/devteam:prototype`, `/devteam:relayout`,
`site-prototype`, `layout-flow-proposals`) is out of scope. It is a client hand-off pipeline with one
approved direction and its own versioning (docs-sync § Archived Versions), with no per-feature states,
scenarios or sprint tasks.

## Consequences

### Positive
- Every agent and QA run opens the same prototype version and the same PNGs for a screen.
- A version bump cannot leave PNGs or tasks silently out of date; the DoR blocks until they are redone.
- Agents load one task's design slice instead of whole flow files and every PNG.
- Design gaps reach the tasks they affect without anyone copying them into a sprint file.

### Negative
- Existing gated projects see new `[NOT-READY]` lines until each flow carries a pin and each frontend
  task lists its screens. The lint exit code does not change, so nothing is blocked mechanically.
- A pin bump re-opens approval for every state of the feature, including states the new export did
  not change. This is deliberate: proving a state is unchanged costs more than recapturing it.
- One more CLI subcommand to keep in the `--json` contract.

### Neutral
- The breakpoint suffix is a convention with no lint this round.
- The flow parser moves out of `spec_lint.py` into a module the lint and the CLI share.

## Alternatives Considered

| Alternative | Why rejected |
|-------------|-------------|
| A `CURRENT` pointer file or symlink in each prototype folder | Needs a write exception to the read-only folder, and symlinks are unreliable on Windows |
| A version column per state row | Allows mixed versions within one feature, which is the defect being fixed |
| A committed `design/index.json` regenerated by a hook | A second stored copy of the flows that needs its own staleness check |
| A designer-filled index template | Hand-maintained data is what drifted in the project that exposed the gap |
| A `**Design gaps**:` task field | Copies screen-map data into every sprint file and drifts from it |
| Folding the static-site family in | Different lifecycle and versioning; none of the observed gaps come from it |
