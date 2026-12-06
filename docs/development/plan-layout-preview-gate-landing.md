## Plan — Land the Layout Preview Gate on main and close its entry-point gaps

**Status:** Approved — approved in chat on 2026-12-05 with Open Decisions 1–7 (ADR 0096; pointers in `architect` and `fix`; skip-rule tightening; Scope Guard unchanged; session 15 left to the user; existing worktree, attended). Step 1 (rebase onto `main` 85ffc80) done by the main conversation.

### Context
Session 15 ("UI refinements: badges, task cards, canvas") asked for layout-shaped work through `/devteam:architect`, and no visual preview was offered at any point. The rule that covers it, the Layout Preview Gate (`plan-layout-preview-gate.md`, approved 2026-12-05), exists only on `feat/layout-preview-gate`, and even there `/devteam:architect` has no pointer to it.

### Verified state
| # | Finding | Evidence |
|---|---|---|
| 1 | Session 15 confirmed: its plan (`plan-board-canvas-ux-polish.md`) is still `Proposed`, no code changed; the only visual step is a post-implementation check (step 6); no preview, no `ui-ux-designer` | Plan Status line; Steps 1–7 |
| 2 | Gate absent from `main`; branch has 18 commits, `main` is 40 ahead (merge base `de4b1b8`) | `git rev-list --count` both ways |
| 3 | Only **one** textual conflict: `docs/development/adrs/README.md` (index rows). `CLAUDE.md`, both READMEs, `docs/providers.md`, `auto-routing`, `autopilot` and `tests/test_planning_routing.py` auto-merge | `git merge-tree --write-tree main feat/layout-preview-gate` |
| 4 | Routing marker: `main` is still `devteam:routing v5`; the branch's `v6` and its `legacy-routing-v5.md` snapshot stay valid (main changed only the prose above the fence, not the block). The block is at 50 lines, the budget ceiling | `auto-routing` diff since merge base |
| 5 | ADR number: the branch's `0094-layout-…` collides with main's `0094-the-cli-keeps-a-machine-local-run-history…`; **0095 is also claimed** by an uncommitted ADR in `.worktrees/fix/autopilot-wait-signal` (`0095-autopilot-runs-are-isolated-per-worktree…`) | `ls` of each live worktree's `adrs/` |
| 6 | Branch pointers exist in `frontend`, `fullstack`, `mobile`, `design`, `plan`, `sprint`, `agents/orchestrator.md` (load table), `orchestration` § Orchestration Flow step 2, `autopilot`. **None** in `architect`, `fix`, `refactor`, `backend`, `orchestrate` | `git show feat/layout-preview-gate:<file> \| grep` |
| 7 | `/devteam:architect` gap is real: the gate's **Who asks** forbids the spawned `software-architect` from asking, and `architect.md` Sequence (step 1 plan relay → step 2 Execution Strategy Gate → step 3 autopilot pre-flight) has no slot for it, though the gate's **Order** puts it before both | `commands/architect.md` Sequence; gate § Order, § Who asks |
| 8 | `orchestrate` / `orchestrator.md` need no pointer: the Route table sends work to commands, and "Anything else" goes through `orchestration` § Orchestration Flow, which already points at the gate. `backend` builds no UI; `refactor` keeps observable behavior (gate exception) | Route table; gate exceptions column |
| 9 | Second gap in the gate text: **Skip it when** "an approved visual reference already exists … (a reference image …)". Session 15 attached 4 screenshots of the *current* UI; a main conversation can read those as a reference and skip legitimately | Gate § Skip it when |
| 10 | Scope Guard of `architect.md` redirects refactor/design/mobile/fullstack/review, not frontend. Real but secondary: session 15 mixed frontend with a CLI change (fullstack-ish), and the pointer in item 7 closes the preview gap whatever the entry point | `commands/architect.md` § Scope Guard |

### Scope
**In scope:**
- Rebase `feat/layout-preview-gate` onto `main` in the existing worktree `.worktrees/feat/layout-preview-gate`, resolving the ADR-index conflict
- Renumber the gate ADR to the next number free across `main` and every live worktree (0096 today, see Open Decisions) and fix every reference to it
- Add a delegate-style gate pointer to `commands/architect.md` (and `commands/fix.md`, if approved), with the `LAYOUT_PREVIEW:` line forwarded to the continued architect
- Tighten the gate's skip clause so a screenshot of the current screen is not a visual reference
- Extend `tests/test_layout_preview_gate.py`: new consumers, a consumer-or-exempt guard over every command that can spawn a UI-building agent, and the gate-before-strategy order in `architect`, all across `ALL_PROVIDERS`
- Docs mirrors: `CLAUDE.md` Canonical Rule Homes row, `README.md` + `README.pt-BR.md` (ADR link only, if present), `docs/providers.md`, `CHANGELOG.md` `[Unreleased]`

**Out of scope:**
- Session 15's own plan and code (its preview is an Open Decision for the user, done by hand in that session)
- `/devteam:architect` Scope Guard (Open Decision; recommended unchanged)
- `refactor`, `backend`, `orchestrate`, `agents/orchestrator.md` Route table (finding 8)
- Merging into `main`, pushing, opening a PR — only when the user asks (`/devteam:merge`)
- `.worktrees/fix/autopilot-wait-signal`: not touched; only its ADR number is respected

### Approach
Land the already approved gate rather than re-designing it: rebase onto `main` (the worktree skill's finalization order is rebase onto base, then merge), resolve the single index conflict by keeping main's 0093/0094 rows plus the gate row, then renumber in one dedicated commit so the history stays readable. Then close the two gaps session 15 exposed: the missing `/devteam:architect` entry point (a pointer, never a restatement, placed between plan approval and the Execution Strategy Gate so the gate's own Order holds) and the skip clause that a current-state screenshot could satisfy. A structural test makes the next missing entry point fail CI instead of failing a user: every command that names a UI-building agent must be a gate consumer or carry an explicit exemption with its reason. Rejected alternative: merge `main` into the branch instead of rebasing — one conflict resolution instead of two, but it breaks the repo's rebase-then-merge finalization rule and leaves a merge commit on a branch that is going to be merged anyway. No new routing-block line: the block is at its 50-line ceiling and already carries the gate sentence (v6).

### Steps
| # | Action | Files / Areas Affected | Complexity | Par. |
|---|---|---|---|---|
| 1 | (main conversation, in the worktree) `git -C .worktrees/feat/layout-preview-gate rebase main`. Expected stops at `081b832` (adds the gate row as 0093) and `7448762` (renumbers it to 0094): keep main's `0093`/`0094` rows and the gate row. Run `tests/test_planning_routing.py` and `tests/test_layout_preview_gate.py` after the rebase | `docs/development/adrs/README.md`; whole branch | Medium | — |
| 2 | Re-check the free ADR number across `main`, every branch and every `.worktrees/*` / `.claude/worktrees/*` checkout; `git mv` the gate ADR to it (0096 unless decided otherwise), fix the H1, move its index row after main's 0094 row, and replace every `ADR-0094` / `0094-layout` reference; `git grep` must return none | `docs/development/adrs/00NN-layout-changes-…md`, `adrs/README.md`, `CLAUDE.md`, `skills/shared/interaction-patterns/SKILL.md`, `…/references/layout-preview.md`, `docs/providers.md`, `README*.md`, `plan-layout-preview-gate.md` | Low | A |
| 3 | Routing check: confirm `main` is still `v5` at that moment, keep `v6`, confirm `legacy-routing-v5.md` matches main's v5 fence and the block stays ≤ 50 lines | `skills/shared/auto-routing/SKILL.md`, `skills/shared/setup-health-check/references/legacy-routing-v5.md` | Low | A |
| 4 | (backend-developer) `commands/architect.md`: one **Layout preview.** paragraph in Sequence between steps 1 and 2 — on a layout-shaped approved plan, ask the Layout Preview Gate from the interaction-patterns skill loaded above before step 2, and pass its `LAYOUT_PREVIEW:` line when continuing the architect in step 4. If approved, the same one-line pointer in `commands/fix.md` before the first spawn. No restated triggers, options or surfaces | `commands/architect.md`, `commands/fix.md` | Low | B |
| 5 | (backend-developer) Gate § Skip it when: the reference image must show the target layout; a screenshot of the current screen, annotated or not, is not one. Mirror in the ADR only if it restates the skip list | `skills/shared/interaction-patterns/SKILL.md`, gate ADR | Low | B |
| 6 | (backend-developer) `tests/test_layout_preview_gate.py`: add `architect` (and `fix`) to `CONSUMER_COMMANDS`; new `test_every_ui_spawning_command_is_consumer_or_exempt` — commands whose body names `frontend-developer`, `mobile-developer`, `ui-ux-designer` or `software-architect` are in `CONSUMER_COMMANDS` or in an `EXEMPT` map with a one-line reason each; new test that in each provider's rendered `architect` the gate pointer precedes `Execution Strategy Gate`. Iterate `providers.ALL_PROVIDERS` | `tests/test_layout_preview_gate.py` | Medium | B |
| 7 | (technical-writer) `CHANGELOG.md` `[Unreleased]`: gate, routing v6, `architect`/`fix` entry points; `CLAUDE.md` row and `docs/providers.md` already carry the ADR link (step 2); `README.md` + `README.pt-BR.md` change only if they name the ADR or the entry commands, and always together | `CHANGELOG.md`, `CLAUDE.md`, `README.md`, `README.pt-BR.md`, `docs/providers.md` | Low | B |
| 8 | Re-verify: `helpers/agent-lint.sh`, `helpers/size-limits.sh`, `helpers/orphan-skill-scan.sh`, `helpers/canonical-facts.py`, scoped tests per `scoped-test-execution` (`test_layout_preview_gate.py`, `test_planning_routing.py`, `test_orphan_skill_scan.py`) | — | Low | — |
| 9 | Scoped review (CLAUDE.md § Mandatory Scoped Review Before Done), scope = `main...feat/layout-preview-gate` after step 8, since the gate was never reviewed against current `main`: `code-reviewer`, `software-architect` (canonical rule, provider-facing, ADR), `security-specialist` (`scripts/lib/doc-layouts.json`, `scripts/lib/docs-root.sh` in the diff) — in parallel; apply in-scope BLOCKING/SUGGESTION, one re-review cap | branch diff | Medium | — |

Complexity scale: Low = routine change | Medium = multiple touch points | High = architectural impact
Par. column: steps sharing the same letter (A, B, C) can be sent as simultaneous agent prompts in a single message after approval. Use "---" for steps that must wait for the previous one to complete.

### Risks & Dependencies
- **Risk:** `fix/autopilot-wait-signal` also edits `adrs/README.md`, `skills/shared/autopilot/SKILL.md`, `tests/test_planning_routing.py` and `CHANGELOG.md` — **Mitigation:** whichever lands second rebases; its ADR keeps 0095 and the gate takes 0096, so no renumber of theirs is needed.
- **Risk:** the rebase stops twice on the same index file — **Mitigation:** the resolution is mechanical (keep both sides' rows, ordered by number); tests in step 1 catch a lost row.
- **Risk:** the routing marker races another branch bumping to v6 — **Mitigation:** step 3 re-checks main's marker right before landing; if main moved, bump to the next version and add its legacy snapshot.
- **Risk:** the `EXEMPT` map becomes a rubber stamp — **Mitigation:** each entry carries a reason the reviewer checks; `refactor` (behavior-preserving), `backend` (no UI), `relayout`/`layout`/`prototype`/`design-system`/`logo-kit`/`og-image` (already produce or require a visual, per the ADR's Neutral list).
- **Depends on:** plan approval and the Open Decisions below; work happens only in `.worktrees/feat/layout-preview-gate` on `feat/layout-preview-gate`.
- **Assumption:** no autopilot run is active (`devteam autopilot status --json` returned none) and the branch worktree is clean.

### Definition of Done
- [ ] Branch rebased onto current `main`, linear, no conflict markers
- [ ] Gate ADR renumbered to a number unused on `main` and every live worktree; zero stale `ADR-0094`/`0094-layout` references in the branch's files
- [ ] `commands/architect.md` (and `fix.md` if approved) points at the gate before the Execution Strategy Gate, in every provider's render
- [ ] Skip clause excludes current-state screenshots
- [ ] Consumer-or-exempt guard test passes for every provider in `ALL_PROVIDERS`
- [ ] Lints pass (`agent-lint`, `size-limits`, `orphan-skill-scan`, `canonical-facts`); scoped tests pass
- [ ] `CHANGELOG.md` updated; `README.md` and `README.pt-BR.md` in sync if either changed
- [ ] Scoped review returned, fixes applied, results table built from returned banners

### Amendment — 2026-12-05: faithful, annotation-free, CSS-navigable previews
Requested by the user in chat on 2026-12-05, after the preview session 15 published in Claude Artifacts looked generic rather than like the real app. The user's answers are decisions; they run on this branch after steps 2–8 and before step 9 (scoped review).

| # | Decision |
|---|---|
| D1 | Baseline = the affected screen's code (components, CSS, tokens, the theme the app actually renders, the icons actually used inlined as SVG, spacing, typography) plus an on-demand capture of only the affected screen(s) of the locally running app into `.devteam-tmp/layout-preview/`; capture tool picked by runtime capability, a headless driver allowed for capture (the visible-browser rule is only for showing rung 3); loopback or local app only; the capture is never published, committed, put in the preview or a spawn prompt, or sent to an image tool. No capture possible → the user's attached screenshots; neither → code only, said in chat. Fidelity loop: render the draft locally, compare with the capture or screenshots, fix deviations before offering. Precedence: screen code + capture > `design-system` doc > neutral layout (neutral only when the screen or app does not exist yet). A committed screenshot folder is rejected (stale, real-data risk, heavy). Placeholder data only, unchanged. Reverses the "never capture the running app" Build rule: recorded as an ADR-0096 amendment |
| D2 | The preview shows only the modified screen, faithful to the original, with the requested changes applied. No annotations, legends, captions, change lists or "mockup" banners on the page; anything said about the preview, the neutral-layout note included, goes in the chat message |
| D3 | Minimally navigable, limited to what was asked (a card opens the requested modal and it closes, a chip shows its selected state, hover states), in pure CSS (`:target`, radio/checkbox inputs, `:hover`, `:focus-within`, `<details>`). No `<script>` and the CSP meta tag stay exactly as they are |

Applied by the orchestrator where the user's answers were silent (reversible, see the report's Open Decisions): a capture uses an app that is already running and never starts one, matching the gate's existing "never start a server for a preview"; captures are deleted when the gate ends (approve, implement without preview, or abandoned); a screen behind sign-in is captured only with the session the local app already has, never with credentials asked for; the fidelity loop runs at most 3 passes, then the remaining deviations are said in chat.

| # | Action | Files / Areas Affected | Complexity | Par. |
|---|---|---|---|---|
| 10 | (backend-developer) Gate § Layout Preview Gate: rewrite the **Build** row per D1–D3 as a short rule plus a pointer, keep **Build HTML** (no `<script>`, CSP) unchanged in substance; move the procedure (baseline sources and precedence, capture by capability and its limits, fallback chain, fidelity loop, CSS-only interaction patterns, no-annotation rule) to `references/layout-preview.md`, and update its HTML skeleton to show one CSS-only interaction with no annotation; SKILL.md stays under 500 lines | `skills/shared/interaction-patterns/SKILL.md`, `…/references/layout-preview.md` | Medium | — |
| 11 | (backend-developer) ADR-0096: an `## Amendment — 2026-12-05` section recording the capture reversal with its privacy reasoning, the rejected committed-screenshot folder, no on-page annotations and CSS-only navigation; the original Security text stays, marked as amended | `docs/development/adrs/0096-*.md`, its index row keywords | Low | — |
| 12 | (backend-developer) Tests and canonical facts: guard the fidelity baseline and precedence, the no-annotation rule, the CSS-only interaction rule next to the unchanged no-`<script>`/CSP rule, and a fallback that is always possible (code only) for every provider in `ALL_PROVIDERS`; add the retired wordings ("never capture the running app", a note "under the preview") to `helpers/canonical-facts.json` | `tests/test_layout_preview_gate.py`, `helpers/canonical-facts.json` | Medium | — |
| 13 | (technical-writer) `CHANGELOG.md` `[Unreleased]` line; `README.md` + `README.pt-BR.md` only if they describe the Build rule | `CHANGELOG.md`, READMEs | Low | — |
| 14 | Re-run step 8 checks | — | Low | — |

Added to the Definition of Done: the gate builds from the current screen's code and a local capture, carries no on-page annotation, allows only CSS interactions, and ADR-0096 records the reversal.

---
Awaiting your approval before proceeding.
Reply "approved" to execute or provide feedback to adjust.

After approving: steps that share the same Par. group letter can be sent as simultaneous agent prompts in a single message to run them in parallel and reduce total execution time.
