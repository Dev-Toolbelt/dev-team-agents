**Status:** Approved — approved by the user in chat on 2026-12-09, run under `/devteam:autopilot` (local commits only) on branch `design/flow-standard`

## Plan — Standardize how the gated doc flow produces and consumes screen flows and prototypes

### Context
The gated layout (ADR-0045) defines `design-prototypes`, `design-screens` and `design-flows`, but nothing says which prototype version is current. Tasks have no link to individual screens, agents have no rule for reading design artifacts, and nothing owns cross-feature navigation. A real project that followed the pipeline showed what follows: every doc pinned a different version, PNGs came from older HTML, agents loaded whole 20–45 KB flow files and dozens of PNGs, design gaps never reached tasks, and stale "current version" statements piled up. `frontend-developer` and `qa-specialist` currently contain no design-artifact rule at all.

### Scope
**In scope (gated layout only):**
- One canonical version per feature: the flow frontmatter pins it; a bump resets the flow's states to `draft`.
- One slug scheme — `<feature>` / `<screen>` / `<state>` — shared by the prototype folders, the screens folder, the flow, the `?screen=&state=` URL and the contract.
- A new `**Screens**:` task field. Design gaps reach a task by derivation (an open gap on a listed screen), never by a task field.
- A new owner doc, `design-map`, holding the cross-feature screen map: roles, entry points, global navigation, journeys and gaps `G<n>`.
- A derived per-task design slice through the CLI (`devteam design slice`), read-only and never stored.
- An agent consumption rule, homed in doc-flow, reached from spec-gate.
- New spec-lint checks for missing pins, stale pins, unknown screen IDs, open gaps and features without a flow.
- A `Component` column in the flow's Elements table, and an optional `@<breakpoint>` suffix on PNG names (naming convention only, not linted this round).
- A no-absolute-paths item in the design import check.
- An ADR, mirrors, docs and tests.

**Out of scope:**
- The static-site family (`/devteam:layout`, `/devteam:prototype`, `/devteam:relayout`, `site-prototype`, `layout-flow-proposals`): a client hand-off pipeline with no per-feature states, scenarios or sprint tasks.
- The `development` layout and `layout-previews` (ADR-0096).
- A harness-shipped PNG capture tool.
- Any change to the read-only status of `design-prototypes`.

### Decisions (approved with the plan)
| Decision | Choice |
|---|---|
| Where the canonical version lives | Flow frontmatter `prototype:` pin; a bump resets states to draft |
| Machine-readable index | Derived CLI slice `devteam design slice TASK-NNN [--json]`, never stored |
| How design gaps reach a task | Derived: an open `G<n>` touching a task's `Screens` makes it `[NOT-READY]` |
| Responsive breakpoints | Naming convention `@<breakpoint>` only, no lint this round |
| Static-site family | Explicitly out of scope |

### Steps
| # | Action | Files / Areas Affected | Complexity | Par. |
|---|---|---|---|---|
| 1 | ADR-0097: one pinned prototype version per feature (pin in the flow, bump resets states to draft), stable screen IDs, screen map as owner doc, design slice derived not stored, consumption rule. `**Applies to:**` globs and the ADR index row | `docs/development/adrs/0097-*.md`, `docs/development/adrs/README.md` | Medium | A |
| 2 | Map key `design-map` (gated `design/screen-map.md`, development `null`, owner `ui-ux-designer`, not read-only); mirror in the process template's key table and stage 2b row | `scripts/lib/doc-layouts.json`, `templates/process-template.md`, `tests/test_doc_layouts.py` | Low | A |
| 3 | `templates/screen-map-template.md`: Roles · Entry points · Global navigation · Screen inventory (`<feature>/<screen>` ID, route, roles, flow link; no sprint order) · Journeys · Gaps (`G<n>`, affected screen IDs, `open`/`closed`, closing source) · Amendment Log | `templates/screen-map-template.md` | Low | A |
| 4 | Flow template: frontmatter `prototype: <feature>/<YYYY-MM-DD>` pin; `**Screen ID:**` per screen; Prototype line as `?screen=<screen>&state=<state>` relative to the pin; Elements `Component` column; PNG naming `--<state>[@<breakpoint>].png` | `templates/design-flow-template.md` | Low | A |
| 5 | doc-flow: stage 2b adds `design-map`; Trace Chain gains Screen and Gap; new § Canonical Version; Design-tool Rule import check adds "no absolute machine paths"; frontend DoR row (Screens listed, pin exists, states approved, no open gap); Pacing points at `design-map`; new § Design Consumption; exit-gate wording moves to `?screen=&state=`; stays under 500 lines | `skills/shared/doc-flow/SKILL.md` | Medium | B |
| 6 | Migration note: an already-gated project adopts pins by adding `prototype:` to each flow; until then frontend tasks show `[NOT-READY]` without changing the exit code | `skills/shared/doc-flow/references/migration.md` | Low | B |
| 7 | backlog-template adds `**Screens**:` after `**Flow**:`; spec-gate names `Screens`, points § Scope Lock and § Spec Sync at doc-flow § Design Consumption, and lists the new checks in § Mechanical Check | `skills/shared/backlog-template/SKILL.md`, `skills/shared/spec-gate/SKILL.md` | Low | B |
| 8 | ui-ux-designer stage 2b/4 bullets point at doc-flow (screen map, pin bump, slugs), within 211 lines; design-system-audit inventory gains a `Prototype selector` column; docs-sync update-triggers rows for screen map changed and pin bumped | `agents/ui-ux-designer.md`, `skills/design/design-system-audit/SKILL.md`, `skills/shared/docs-sync/references/update-triggers.md` | Low | B |
| 9 | Move flow parsing out of `spec_lint.py` into a shared module; add `[NOT-READY]` checks (frontend task without `Screens`, unknown screen ID, flow without pin or with a missing pinned folder, open gap on a listed screen) and WARNs (approved frontend spec with no flow, `[DESIGN-DRIFT]` for a non-pinned prototype path in an owner doc, prototype/screens slug with no spec) | `scripts/lib/design_flows.py`, `scripts/lib/spec_lint.py`, `tests/test_spec_gate.py` | High | C |
| 10 | `devteam design slice <TASK-NNN> [--path] [--json]` — screens, flow section anchor and line range, states, pinned prototype URL per state, PNG paths and status, open gaps, components; read-only, additive to the `--json` contract, auth-gate and json-contract sweep; CLI table row | `scripts/lib/devteam/design.py`, CLI parser, `tests/test_design_cli.py`, `CLAUDE-md/cli.md` | Medium | C |
| 11 | Stop hook trigger regex picks up `design/screen-map\.md$`; regex-vs-map test gains the key | `scripts/hooks/stop/03f-spec-lint.sh`, `tests/test_doc_layouts.py` | Low | C |
| 12 | Parity test over `ALL_PROVIDERS` with a per-provider fixture map: rendered trees carry the new template, the § Design Consumption anchor and the `design-map` key | `tests/test_design_artifacts_parity.py` | Medium | C |
| 13 | README + README.pt-BR (gated-flow paragraph, CLI row), CHANGELOG, canonical-facts entries for the retired wording | `README.md`, `README.pt-BR.md`, `CHANGELOG.md`, `helpers/canonical-facts.json` | Low | D |
| 14 | Re-verify: agent-lint, size-limits, orphan-skill-scan, orphan-template-scan, canonical-facts, scoped tests | — | Low | — |
| 15 | Scoped review (`CLAUDE.md` § Mandatory Scoped Review Before Done): code-reviewer, security-specialist, software-architect; fix in-scope BLOCKING/SUGGESTION, at most one re-review | diff since the baseline | Medium | — |

### Provider parity
All effects are provider-agnostic content (skills, templates, agent text — symlinked for claude, rendered for opencode and codex) or provider-agnostic code (doc-layouts map, spec-lint, Stop hook, CLI). Covered by the parity test (step 12), `test_doc_layouts.py`, the hook tests over `ALL_PROVIDERS`, `test_design_cli`, the json-contract sweep and the auth-gate test. No provider is excluded.

### Risks & Dependencies
- Existing gated projects see new `[NOT-READY]` and WARN lines — they never change the exit code; migration note and CHANGELOG call it out.
- `spec_lint.py` growth — the parser moves to `design_flows.py`, shared by the lint and the CLI.
- `[DESIGN-DRIFT]` scan cost — only writable owner-doc paths, only when the hook regex fired.
- Depends on ADR-0045 and ADR-0096 staying as they are.

### Definition of Done
- [ ] ADR-0097 is Accepted and indexed with `Applies to`
- [ ] A gated fixture project (two prototype versions, a pinned flow, a screen map with an open gap, a task with `Screens`) produces the expected `[NOT-READY]` and `[DESIGN-DRIFT]` lines, and `design slice --json` returns only that task's screens
- [ ] Lints and size limits pass; scoped tests pass
- [ ] README and README.pt-BR in sync; CHANGELOG updated
- [ ] Scoped review table filled from returned banners
