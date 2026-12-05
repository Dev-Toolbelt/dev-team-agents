**Status:** Approved — by the user on 2026-12-04, run on autopilot (local commits only) in `.worktrees/feat/app-tools`

**User decisions on `docs/specs/app-tools-contract.md` § Open Points:**
- SEO guide on its own takes the client's raw briefing files, runs Client briefing then SEO guide, and offers both outputs to the user: the optimized briefing and the SEO guide.
- Re-running a tool whose output exists keeps the old output as `-v<N>` and writes the new one (`commands/brief.md`, `commands/design-system.md` unattended defaults change accordingly).
- Tool outputs are left uncommitted; the run lists the written files when it ends.
- Design system always reads a brand image the user adds.

## Plan — App Tools menu (logo kit, SEO guide, design system on their own)

### Context
The user asked for a **Tools** button left of **New project** with **Logo Kit**, **SEO guide** and **Design system**, each running the same activity as the Static site workflow, alone, reusing its UI. Spec: `docs/specs/app-tools.md`; contract: `docs/specs/app-tools-contract.md`; decision: ADR-0092.

### Scope
**In scope:**
- Workflow engine: definitions of `kind: "tool"`, a per-tool run record `tool-runs/<name>.json`, tool preflight (`folder` = bound project, `idle`, `provider-bound`, `git`), `workflow list --kind`, `--workflow` on `status` / `artifact` / `export`
- Three tool definitions: `logo-kit.json`, `seo-guide.json`, `design-system.json`
- Unattended defaults of `commands/brief.md` and `commands/design-system.md` (versioning on re-run), subject to the open decision
- App: preload API, main IPC, `ToolsMenu`, `ToolIntakeScreen`, icons, `FlowView`, artifact calls carrying the workflow name, catalog strings in `en` and `ptBR`
- Provider parity: `claude`, `opencode` and `codex` are all in scope. No provider-specific code is added; tests iterate `ALL_PROVIDERS` for preflight (`provider`, `provider-auth`, `provider-bound`, `core`) and run

**Out of scope:**
- Other site steps as tools; resuming a tool run from a list after restart; committing or pushing tool output (pending the open decision); the unrelated changes stashed from `seo/verified-2026-facts`

### Approach
Reuse the workflow engine rather than add a second runner: a tool is a workflow definition with `kind: "tool"`, only command steps, run on a project this machine has bound, with its own machine-local record so a project's site run is never overwritten. The CLI grows only additively (`--kind`, `--workflow`, new check ids, a `kind` field), so older apps are unaffected. The app composes the existing intake sections and reuses `RunScreen` / `StepCard` / `ArtifactPanel` / `ArtifactGallery` unchanged except for passing the workflow name to the artifact calls. A separate `devteam tool` runner and a shared `workflow-run.json` were rejected (ADR-0092 § Alternatives).

### Steps
| # | Action | Files / Areas Affected | Complexity | Par. |
|---|---|---|---|---|
| 1 | Engine and CLI: `kind` validation, tool record path, tool preflight, `--repo/--visibility/--mode` refused for tools, `list --kind`, `--workflow` selector, `tool-runs/` in `MACHINE_LOCAL_RECORDS` (backend-developer) | `scripts/lib/devteam/workflow.py`, `cli.py` (workflow parser), `paths.py`, `bind.py` (read-only use of manifest) | High | A |
| 2 | Unattended defaults: an existing `client-briefing` / `design-system-full` is archived as `-v<N>` before writing, as `seo-guide` does (technical-writer, per the open decision) | `commands/brief.md`, `commands/design-system.md` | Low | A |
| 3 | Preload API and main IPC: `workflowList(kind)`, `toolPreflight`, `toolStart` (main checks the name is a listed tool), optional `workflow` on status and artifact calls (frontend-developer) | `app/src/shared/api.ts`, `app/src/main/workflowIpc.ts`, preload | Medium | A |
| 4 | Tool definitions, with a test asserting the copied step blocks equal `static-site.json` (backend-developer) | `scripts/lib/devteam/workflows/{logo-kit,seo-guide,design-system}.json` | Low | B |
| 5 | Renderer: `ToolsMenu` left of `NewProjectMenu`, `toolIcons`, `ToolIntakeScreen` (project picker + `ProviderChoice` + `InputPicker` + `SectionProblems`), `FlowView` `tool-intake`, workflow name passed through `RunScreen` / `useStepArtifacts` / `ArtifactPanel` / `ArtifactGallery`, catalog keys `onboarding.tools.*` (frontend-developer) | `app/src/renderer/tools/*`, `app/src/renderer/newProject/{flowView,NewProjectFlow,RunScreen,useStepArtifacts,ArtifactPanel,ArtifactGallery,findRun}.ts(x)`, `app/src/renderer/screens/Projects.tsx`, `app/src/shared/i18n/onboarding.ts` | Medium | B |
| 6 | Backend tests: definitions, preflight per provider over `ALL_PROVIDERS`, record isolation (S8), shared lock (S9), versioned re-run (S10), `--json` contract sweep for the new flags (backend-test-specialist) | `tests/test_workflow*.py`, `tests/test_json_contract.py` | Medium | C |
| 7 | Frontend tests: menu states (S1, S2), intake checks (S3–S5), run and artifacts through the tool record (S6, S7), pt-BR strings (S13) (frontend-test-specialist) | `app/test/renderer/tools*.test.tsx`, `app/test/workflowIpc.test.ts` | Medium | C |
| 8 | Docs: `CLAUDE-md/cli.md` workflow rows and machine subtree, `CLAUDE-md/user-data.md`, `CLAUDE.md` Machine-Local Records, `README.md` + `README.pt-BR.md`, `CHANGELOG` (technical-writer) | listed files | Low | C |
| 9 | Accept ADR-0092 and set the spec to `approved` with the user's decisions; amend the contract if a decision differs from the recommendation (software-architect) | `docs/development/adrs/0092-*.md`, `docs/specs/app-tools*.md`, ADR index row | Low | C |
| 10 | Scoped review: `backend-reviewer` + `frontend-reviewer` (diff is BOTH), `security-specialist` (CLI and IPC touched), `software-architect` (provider-facing, ADR), `qa-specialist` (spec exists); apply in-scope findings; re-verify with `helpers/agent-lint.sh`, `helpers/size-limits.sh`, `helpers/orphan-skill-scan.sh`, `helpers/canonical-facts.py` and scoped tests | whole diff minus baseline | Medium | D |

Complexity scale: Low = routine change | Medium = multiple touch points | High = architectural impact
Par. column: steps sharing the same letter (A, B, C) can be sent as simultaneous agent prompts in a single message after approval. Use "---" for steps that must wait for the previous one to complete.

### Risks & Dependencies
- **Risk:** a provider selected for a tool is not bound in the target project, so its session cannot load the command — **Mitigation:** `provider-bound` preflight check with the bind command as its fix.
- **Risk:** intake adds `client-inputs/` to an existing project's `.gitignore` — **Mitigation:** named in the run's activity line and in the spec; it is required so client files are never committed.
- **Risk:** the tool definitions drift from `static-site.json` — **Mitigation:** the equality test of step 4.
- **Risk:** IPC widening — **Mitigation:** main accepts only a name from its last `--kind tool` list and the existing path validation; security review in step 10.
- **Depends on:** the user's answers to the open decisions (SEO input, re-run behaviour, commit rule, design system input).
- **Assumption:** main at `5745b88` is the base; the New project flow already reads its strings through the catalog (`onboarding.newProject.*`).

### Definition of Done
- [ ] S1–S13 of `docs/specs/app-tools.md` pass
- [ ] A tool run leaves `workflow-run.json` byte-identical
- [ ] `workflow list` without `--kind` returns the same population as before
- [ ] Linter / type-checker passes (`npm run typecheck` and lint in `app/`, Python tests)
- [ ] Tests pass (scoped per `skills/shared/scoped-test-execution/SKILL.md`)
- [ ] Documentation updated (cli.md, user-data.md, CLAUDE.md, both READMEs, CHANGELOG)

---
Awaiting your approval before proceeding.
Reply "approved" to execute or provide feedback to adjust.

After approving: steps that share the same Par. group letter can be sent as simultaneous agent prompts in a single message to run them in parallel and reduce total execution time.
