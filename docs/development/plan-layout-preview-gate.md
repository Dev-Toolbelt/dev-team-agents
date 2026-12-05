# Plan — Layout Preview Gate (visual preview before layout work)

**Status:** Approved — approved in chat on 2026-12-05 with every recommended Open Decision; to run on autopilot on `feat/layout-preview-gate`

### Context
When a request adds or changes the layout of a screen, the user wants a quiz offering a visual preview before any code is written. On Claude Code the preview is an Artifact. On Codex and opencode it is an image, made only if the model has an image tool; with no such tool the normal flow runs. Simple edits such as a label or a text change never trigger the quiz.

### Approved decisions
| # | Decision | Choice |
|---|---|---|
| 1 | Plan | Approved; no new preference key, the quiz always offers `Implement directly` |
| 2 | No preview tool available | Normal flow, no quiz. "Do it in the chat" means the image tool's output shown inline |
| 3 | Where approved previews are kept | Committed under a new `layout-previews` doc-layout key, `docs/design/previews/<slug>.(html\|png)` |
| 4 | Planned features | Asked at `/devteam:plan` close for each approved spec that adds or reshapes a screen; `/devteam:sprint` passes the stored preview to its agents |

### Scope
**In scope:**
- A new canonical gate, `skills/shared/interaction-patterns/SKILL.md` § Layout Preview Gate, next to the Visual Check Gate. Build details go in a new `references/layout-preview.md` so the SKILL.md stays under 500 lines.
- One-line pointers to the gate from the routing block, `/devteam:frontend`, `/devteam:fullstack`, `/devteam:mobile`, `/devteam:design`, `/devteam:plan` and `/devteam:sprint`; from the orchestration skill, the `orchestrator.md` skills row and the autopilot gate table.
- The `layout-previews` doc-layout key.
- ADR-0096, the CLAUDE.md Canonical Rule Homes row, README.md and README.pt-BR.md, and a per-provider capability table in `docs/providers.md` with sources.
- Provider parity tests.

**Out of scope:**
- `/devteam:layout`, `/devteam:relayout`, `/devteam:prototype`, `/devteam:design-system`, `/devteam:logo-kit`, `/devteam:og-image`: their output is already a visual or they require a reference image.
- `/devteam:fix`: a layout-shaped fix reaches the gate through the routing line.
- Agent bodies: spawned agents get the approved preview through the spawn prompt (`frontend-developer` is at 210 of 211 lines).
- The unrelated uncommitted files under `.dev-team-agents/`, `docs/reports/` and `.devteam-rm-probe`.

### Approach
**Runtime capability check, not per-provider rendering.** Skills are never rendered by `render_provider.py`, so the canonical text is provider-neutral. The agent checks its own tool list and takes the first match:
1. `Artifact` is listed → an HTML preview Artifact.
2. An image-generation tool is listed → a mockup image (Codex: `image_gen`; opencode: experimental `generate_image`, present only when a connected provider has an image model).
3. Neither → normal flow, no quiz.

None of these tool names is in `tool-map.json`'s rewrite or unavailable lists; a test locks that in. Precedent: the same check in `commands/logo-kit.md`, `og-image.md` and `layout.md`.

**Gate rules:**
- **Who asks:** only the main conversation or the command, before spawning implementation agents. The spawn prompt carries `LAYOUT_PREVIEW: <path> (approved)` or `LAYOUT_PREVIEW: skipped`.
- **Triggers:** a new screen, page or view; rearranged sections, grid or columns; navigation structure; how a modal, card or form is laid out; responsive behavior; a visual redesign.
- **Exceptions:** label or copy changes, one style value on an existing element, icon swaps, logic fixes, a field added to a form following its existing pattern.
- **Skipped when:** an approved visual reference already exists; already asked for these screens this session; an unattended workflow run (no preview); an autopilot run (no preview, noted in the morning report); no preview tool.
- **Quiz:** `Preview first (Recommended)` / `Implement directly` / `Other`; with Artifact, the description says the page is published as a private Artifact.
- **Build and approve:** design-system doc and placeholder content only, never real user data or secrets; mobile at phone width. Approval quiz `Approve` / `Change` / `Implement without preview`, at most 3 revision rounds before asking whether to continue.

### Steps
| # | Action | Files / Areas Affected | Complexity | Par. |
|---|---|---|---|---|
| 1 | ADR-0096 and its index row | `docs/development/adrs/0096-*.md`, `docs/development/adrs/README.md` | Low | A |
| 2 | § Layout Preview Gate and `references/layout-preview.md` | `skills/shared/interaction-patterns/SKILL.md`, `skills/shared/interaction-patterns/references/layout-preview.md` | Medium | A |
| 3 | `layout-previews` doc-layout key (`design/previews/` in both layouts) and its mirrors | `scripts/lib/doc-layouts.json`, `skills/architecture/architecture-docs/SKILL.md` | Low | A |
| 4 | One-line pointers in commands, orchestration, orchestrator, autopilot gate table | `commands/{frontend,fullstack,mobile,design,plan,sprint}.md`, `skills/architecture/orchestration/SKILL.md`, `agents/orchestrator.md`, `skills/shared/autopilot/SKILL.md` | Medium | B |
| 5 | Routing block v5 → v6 (pointer appended to the existing Execution line), `ADDED_IN[6]`, `legacy-routing-v5.md` snapshot | `skills/shared/auto-routing/SKILL.md`, `skills/shared/setup-health-check/references/legacy-routing-v5.md`, `tests/test_planning_routing.py` | Medium | B |
| 6 | Parity tests: per-provider surface fixture map equals `ALL_PROVIDERS`; gate pointer survives render for every provider; no surface name in `tool_rewrites`/`tool_unavailable` | `tests/test_layout_preview_gate.py` | Medium | B |
| 7 | Docs: CLAUDE.md Canonical Rule Homes row; README.md + README.pt-BR.md; capability table with sources in `docs/providers.md` | `CLAUDE.md`, `README.md`, `README.pt-BR.md`, `docs/providers.md` | Low | B |
| 8 | Re-verify: `agent-lint.sh`, `size-limits.sh`, `orphan-skill-scan.sh`, `canonical-facts.py`, scoped tests | — | Low | — |
| 9 | Scoped review: `code-reviewer`, `security-specialist`, `software-architect`; apply in-scope findings, one re-review | diff only | Low | — |

### Risks & Dependencies
- Codex `image_gen` facts come mostly from third-party pages ([skills.sh/openai/codex/imagegen](https://skills.sh/openai/codex/imagegen)); opencode `generate_image` from [opencode.ai/docs/tools](https://opencode.ai/docs/tools). The gate checks the live tool list, so a wrong fact only changes which rung is taken.
- The routing marker bump triggers the stale-section auto-fix in installed projects; handled by the `legacy-routing-v<N>.md` mechanism (ADR-0065).
- An Artifact sends the preview to claude.ai: placeholder content only, and the quiz option says where the page goes.

### Definition of Done
- [ ] A layout-shaped request on Claude Code with `Artifact` gets the quiz, the Artifact, the approval loop, then a spawn with `LAYOUT_PREVIEW:`.
- [ ] On Codex or opencode the image tool is used when listed; otherwise the normal flow runs.
- [ ] A label or text edit never triggers the gate.
- [ ] Unattended and autopilot runs never block on the gate.
- [ ] Lints, size limits, orphan scan, canonical facts and scoped tests pass.
- [ ] README.md and README.pt-BR.md in sync; CLAUDE.md row and ADR-0096 written.
- [ ] Scoped review returned and its fixes landed.
