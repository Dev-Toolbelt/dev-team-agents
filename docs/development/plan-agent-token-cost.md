# Plan — Cut subagent token cost without losing result quality

**Status:** Approved on 2026-12-15, ready for execution

> **Pre-flight decisions (2026-12-15). These override the "Open Decisions" section at the end of this file.**
> 1. `main`'s uncommitted edits are left alone: they belong to other live sessions on the checkout. The worktree is cut from `main` without them, steps touching those files run as late as their dependencies allow, and the branch is rebased onto `main` once those sessions have committed. Nothing is merged.
> 2. Benchmark scope is A+B+D only (steps 3 and 15, Claude, hard cap $190 at list prices; runs past it are parked and reported). Step 17 does not run. C (step 16) is implemented off by default on every provider until the user approves its measurement, and step 18 records that state.
> 3. The benchmark runs in throwaway project copies bound to a dev core installed from the worktree. Never in the user's live project trees, never against the live devteam store.
> 4. Defaults 3, 4 and 5 of "Open Decisions" are accepted.

### Context
Devteam subagents cost $1,471 over 2026-12-01..15 at API list prices: 1,895 spans, about $98/day. Cache writes are $609 (41%), cache reads $487 (33%), output $375 (25.5%). The user asked to cut that cost without lowering result quality and approved four packages:
- **A:** cache-expiry re-writes
- **B:** five initial-context cuts
- **C:** an output and turn rule for implementing agents, adapted from an external project
- **D:** mandatory skill loads that fail or are skipped

This repository is the source of truth. External ideas come in rewritten to fit its canonical homes.

### Evidence (measured 2026-12-15, aggregates only)
Sources: devteam execution traces for every bound project, and 892 Claude Code subagent transcripts (usage, timestamps, tool names, attachment sizes). Token figures from `usage` are measured. Figures converted from character counts (about 3.8 chars/token) are marked *est.* Rates: Sonnet 5.5 $2 input / $2.50 5-minute write / $0.20 read / $10 output; Opus 5.5 double. Blended rates from the baseline: cache write $2.73/M, read $0.105/M. **Removing 1K tokens from every span's starting context saves about $0.68/day**: one write, plus 0.42 re-writes per span, plus a read on each of about 14 later turns.

**Cost by agent (top 5 by cache write = 63% of cache writes, 74% of cost):**

| Agent | Spans | Cache write | CW/span | Cost | Model |
|---|---|---|---|---|---|
| backend-developer | 242 | 44.0M | 182K | $304.62 | Sonnet |
| code-reviewer | 357 | 28.5M | 80K | $148.95 | Sonnet |
| security-specialist | 193 | 25.3M | 131K | $258.02 | Opus |
| frontend-developer | 156 | 22.0M | 141K | $152.56 | Sonnet |
| software-architect | 152 | 21.1M | 139K | $223.39 | Opus |

**Where cache writes come from:**
- **17%:** the first request of each span.
- **35%:** re-writes after the 5-minute cache expired. 373 events, median 155K tokens each; every subagent write uses the 5-minute TTL.
- **48%:** growth during the task.

**First request (~56K tokens median).** About 30-36K is tool schemas and harness text, and about 5.5K is the user's own skills and plugins; neither is controlled by this repo. What this repo controls on a bound project:
- devteam skill listing: 183 entries, ~2.5K *est.*
- agent body: ~2.7-4K *est.*
- spawn prompt: ~0.5-1.1K *est.*
- managed `CLAUDE.md` blocks: ~0.4K *est.*

In this repository's own sessions, `CLAUDE.md` adds about 11K (41.6K chars; 18.5% of sampled spans).

**Cache re-writes by cause (about $14.4/day):**

| Cause | Share | $/day |
|---|---|---|
| A finished subagent resumed by a new message after a median 13 idle minutes (plan approval, apply review findings, fix rounds, messages from other sessions, background notifications) | 61% | 8.8 |
| software-architect, running as a subagent, blocked on a foreground child agent | 23% | 3.3 |
| Bash sleep/poll loops and test runs over 5 minutes | 13% | 1.8 |
| Hand-back waits | 3% | 0.5 |

**Skill loads.** The share of spans that loaded any devteam skill, by any route, in any turn: backend-developer 12%, frontend-developer 6%, code-reviewer 34%, security-specialist 53%. About 35% of security-specialist's skill reads fail. The cause: agent bodies say `Load skills/<cat>/<name>/SKILL.md`, and that path does not exist in a bound project, where skills live under `.claude/skills/<name>/` and the store core. Enforcing today's "always load" lists as written would add 14-24K tokens per span, about +$12/day.

**Skill tool use.** Since Dec 1, 32 of 184 devteam skills were invoked through the Skill tool.

**Verified platform facts** (code.claude.com/docs/en/prompt-caching; platform.claude.com prompt-caching):
- Subagents get a 5-minute TTL by default.
- A 1-hour write costs 2× base input, a 5-minute write 1.25×, a read 0.1×.
- A 1-hour TTL is selectable globally or per agent through an experimental frontmatter field.
- Modelled per agent, a global 1-hour subagent TTL loses about $4.1/day. **Rejected.** An architect-only 1-hour TTL is deferred until A1/A2 are measured.

**External input: dietrichgebert/ponytail (MIT).** Read-only review. We adopt its benchmark method and adapt its "smallest complete change" ladder in our own wording; no text is copied. Its published claims, not re-run here:
- −26% cost and −45% output tokens on Opus 5.5, from an agentic run with Bash disabled and no `CLAUDE.md`.
- 26-39% *higher* cost on OpenAI reasoning models.

That second claim is why the codex benchmark decides the ladder's codex default.

### Scope
**In scope:**
- **A1:** a subagent that needs approval or a review round ends; the work continues in a fresh spawn with a written hand-off when the gap is over about 4 minutes.
- **A2:** a software-architect spawned as a subagent returns plan and spawn list; the main session owns implementation spawns.
- **A3:** no single blocking wait over about 270 s; long tests run in the background.
- **B:**
  - cut 1: aggressive skill-listing exposure, keeping only the 32 Skill-tool-invoked skills, the user-invocable skills and commands, and the skills D2 makes "always"
  - cut 2: trim this repository's `CLAUDE.md`
  - cut 3: trim the six most-used agent bodies
  - cut 4: compact the spawn-prompt boilerplate
  - cut 5: byte budget on managed instruction blocks
- **C:** the ladder for implementing agents, measured on its own; the codex result sets its codex default.
- **D:**
  - D1: skill paths resolve on every provider
  - D2: an "always" / "on trigger" load split, merged with cut 3
  - D3: review and security checklists stay mandatory
- ADRs, docs, the benchmark, and the scoped review.

**Out of scope:**
- 1-hour cache TTL, for any agent; the architect-only variant is revisited after the benchmark
- Tool schemas and per-agent `tools:` restrictions
- User-level skills, plugins and MCP servers
- Model tiers
- Off limits in every step: acceptance criteria, security rules, review checklists, test gates, reuse-registry rules. They are never trimmed, moved out of mandatory loading, or reworded in meaning.

### Approach
Measure a baseline first, then land the changes in dependency order:
- D1 makes every skill path resolvable before cut 1 hides skills from the listing.
- D2 and cut 3 are one edit per agent file.
- A1/A2 change the orchestration rules once, in their canonical homes.
- C lands last and alone, so its effect is measured apart from A+B+D.

Every provider-facing change (path resolution, listing exposure, managed blocks, the C default) is implemented and tested for each provider in `ALL_PROVIDERS` (claude, opencode, codex), with tests that iterate `ALL_PROVIDERS` against a per-provider fixture map. Every moved rule gets exactly one home (Canonical Rule Homes) and nothing is deleted without a home.

Alternatives rejected:
- **Global 1-hour TTL:** a net loss.
- **Restricting tool sets per agent:** it breaks the cached prefix shared by sibling spawns and risks behavior.
- **Installing ponytail as a plugin:** it brings a competing persona and conflicts with `comments-policy` and our test gates.

Expected effect *(est.)*:
- **A:** +$7-9/day
- **B:** +$2.5-3/day
- **D:** −$1.5-2.5/day (adds tokens on purpose to restore quality-relevant loads)
- **C:** +$1.5-4/day on Claude, unverified until measured
- **Net A+B+D:** about +$8-9.5/day, roughly 9% of subagent spend

### Pre-flight: overlap with `main`
`main` gained 19 commits today and has uncommitted work. This plan edits these files, which are **modified but uncommitted on `main`**: `CLAUDE.md`, `AGENTS.md`, `scripts/lib/devteam/bind.py`, `scripts/lib/devteam/doctor.py`, `scripts/lib/devteam/plugin_instructions.py`, `scripts/lib/devteam/instruction_setup.py`, `scripts/install.sh`, `scripts/install-codex.sh`. A worktree cut from `main` will not contain those edits, and the merge back will conflict on them (see Open Decisions 1). The untracked `docs/development/plan-memory-retrieval-hardening.md` does not overlap.

### Steps
Owners are the agents the main session spawns. Every spawn carries `WORKTREE_PATH` and `BRANCH`. Steps in the same Par. group touch disjoint files and can be sent in one message. "Review" here is the scoped review at the end. Benchmark cost is at API list prices *(est.)*.

| # | Action | Owner | Files / Areas Affected | Providers | Complexity | Par. |
|---|---|---|---|---|---|---|
| 1 | **Benchmark harness**: run a fixed task set headless, pin a core version per arm, collect per-task cost from traces and transcripts (first-request tokens, CW/CR/output, re-write count, turns), required-skill load compliance, seeded-defect recall, rework. Statistics: arms alternate task by task, per-task median, geometric mean of after/before ratios with bootstrap 95% CI, sign test, blind 0-3 completeness judge for build tasks. Dev-only, never shipped. | backend-developer | `helpers/token-bench/` (new, stripped from the package) | claude, opencode, codex runners | Medium | A |
| 2 | **Read-only spike**: per provider, where skills are exposed, how the model-visible listing is built, whether agent-body `skills/…` paths are rewritten, and which frontmatter or exposure rule hides a skill but keeps path loads. Report only. | backend-developer | none (reads `scripts/render-provider.sh`, `scripts/lib/devteam/bind.py`, `scripts/install-opencode.sh`, `scripts/install-codex.sh`, `scripts/install-provider.sh`, a bound fixture per provider) | all three | Low | A |
| 3 | **Benchmark arm 0 (baseline)**: current core, 8 tasks × 2 runs on Claude; ladder tasks also on opencode and codex | qa-specialist (runs the harness) | `helpers/token-bench/results/` | all three | Medium | --- |
| 4 | **D1, skill path resolution**: rewrite `skills/<cat>/<name>/SKILL.md` references to each provider's readable path at render/bind time, or emit one managed resolution rule, whichever step 2 shows is reliable. Add a doctor check that every agent-body skill path resolves. Test iterating `ALL_PROVIDERS` with a per-provider fixture map. | backend-developer | `scripts/render-provider.sh`, `scripts/lib/devteam/bind.py`, `scripts/lib/devteam/doctor.py`, `scripts/install-opencode.sh`, `scripts/install-codex.sh`, `tests/test_skill_path_resolution.py` (new) | all three | High | B |
| 5 | **A1 + A3 + cut 4, orchestration rules**. A1: approval and review-round gates end the subagent; continue in a fresh spawn with the plan or findings file path when the gap is over about 4 minutes; `SendMessage` only for short gaps and the stalled-agent nudge. A3: cap blocking waits at about 270 s, background long tests and CI watches. Cut 4: compact the fixed spawn-prompt tail without dropping a field. | software-architect | `skills/architecture/orchestration/SKILL.md`, `skills/shared/interaction-patterns/SKILL.md`, `skills/shared/plan-mode/SKILL.md`, `skills/shared/token-efficiency/SKILL.md`, `skills/shared/github-actions/SKILL.md` | text renders to all three | Medium | B |
| 6 | **Cut 2, repo `CLAUDE.md`**: move contributor detail into `CLAUDE-md/` companions behind one-line pointers (Machine-Local Records list, v3 store narrative, Plugins and updater paragraphs, Agent Memory System detail, Push & CI, Orphan Skill detail); target ≤20K chars; lower the size ratchet; `AGENTS.md` stays pointer-only | technical-writer | `CLAUDE.md`, `CLAUDE-md/*.md`, `AGENTS.md`, `helpers/size-limits.sh` | contributor-only (no provider surface) | Medium | B |
| 7 | **Cut 5, managed blocks**: tighten the plugin-instruction and pre-compact/commit-rule block wording; add a byte-budget test per provider instruction file | backend-developer | `scripts/lib/devteam/plugin_instructions.py`, `scripts/lib/devteam/instruction_setup.py`, `tests/test_managed_block_budget.py` (new) | all three | Low | B |
| 8 | **D2 base**: a short "spawned agent" section in `project-context` (what a spawned agent reads when the spawn prompt already carries the context), plus the single home for the Immutability Warning now repeated in 19 agent files | software-architect | `skills/shared/project-context/SKILL.md` | all three | Low | --- |
| 9a-9f | **D2 + cut 3 (+ A2 for the architect), one change per agent file**. Split loads into "always" (target ≤ ~3K tokens) and "on trigger"; drop the `model-identity` load (the banner is inline); keep review and security checklists mandatory (D3); move rarely used branches (Jira, the immutability text, orchestrator-only sections) to their single homes; compress, never remove, the conditional-skill tables. 9c also implements A2: when spawned as a subagent, return the plan and spawn list. | software-architect, one spawn per file | 9a `agents/backend-developer.md` · 9b `agents/frontend-developer.md` · 9c `agents/software-architect.md` · 9d `agents/security-specialist.md` · 9e `agents/code-reviewer.md` · 9f `agents/qa-specialist.md` | all three | Medium | C |
| 9g | Remove the Immutability Warning from the other 13 agent files and point to its home (mechanical) | technical-writer | the 13 remaining `agents/*.md` | all three | Low | C |
| 10 | **Cut 1, aggressive listing exposure**: mark every devteam skill outside the allowlist as not model-invocable (Claude frontmatter flag; for opencode and codex the equivalent from step 2, or leave the skill out of the provider's skill directory) while keeping path loads. The allowlist is the 32 Skill-tool-invoked skills, user-invocable skills and commands, and every skill step 9 left as "always". Add a lint that every agent or command reference to a hidden skill is a resolvable path. Test iterating `ALL_PROVIDERS`. | backend-developer | `skills/**/SKILL.md` frontmatter, `scripts/render-provider.sh`, `scripts/lib/devteam/bind.py`, `helpers/agent-lint.sh`, `tests/test_skill_listing_exposure.py` (new) | all three | High | --- |
| 11 | **ADR: approval gates end a subagent; work continues in a fresh spawn; the main session owns implementation spawns** (A1/A2/A3). Cross-check, and note consistency with, ADR-0062 (orchestrator persona as main session, SubagentStop supervision), ADR-0064 (applies to `interaction-patterns`, `plan-mode`, `orchestration`), ADR-0058, ADR-0061 (sprint waves) and ADR-0089/0095 (autopilot runs in the main session; confirm no step resumes an idle subagent) | software-architect | `docs/development/adrs/` (new ADR), `docs/development/adrs/README.md` | — | Low | D |
| 12 | **ADR: skill path resolution and model-visible listing per provider** (D1 + cut 1). Relates ADR-0020, 0022, 0040, 0047. Also amend ADR-0104's size ratchet for cut 2 per the ADR skill's status lifecycle (a new ADR if amendment is not allowed). | software-architect | `docs/development/adrs/` (new ADR, ADR-0104 note), `docs/development/adrs/README.md` | — | Low | --- |
| 13 | **Docs**: README / README.pt-BR (listing exposure and path-resolution behavior are observable after bind), CHANGELOG, `CLAUDE.md` rule pointers per Auto-Docs | technical-writer | `README.md`, `README.pt-BR.md`, `CHANGELOG.md` (`CLAUDE.md` only for pointers, after step 6) | — | Low | D |
| 14 | **Re-verify**: `helpers/agent-lint.sh`, `helpers/size-limits.sh`, `helpers/orphan-skill-scan.sh`, `helpers/canonical-facts.py`, scoped tests per `scoped-test-execution` | main session | — | all three | Low | --- |
| 15 | **Benchmark arm 1 (A+B+D)** on Claude, same tasks and runs as arm 0. Pass: controllable first-request tokens ≥3.5K lower; re-write count and cost per task lower; seeded-defect recall equal; no BLOCKING finding that arm 0 caught is missed; rework not higher; required-skill load compliance higher | qa-specialist | `helpers/token-bench/results/` | claude | Medium | --- |
| 16 | **C, the ladder**: about 150 tokens in our own wording, covering scope first (every caller, test and fixture the change must reach), then reuse in the codebase, the standard library or platform, an installed dependency, a one-line expression, and the minimum new code, plus a "never cut" list mapped to our off-limits list and a bug-fix rule (find every caller, fix the root cause once) if step 2's read shows it missing. It lives in one canonical home and replaces overlapping prose there; implementing agents point to it. The render supports a per-provider default. | software-architect (text), backend-developer (render default) | the canonical home confirmed against the Canonical Rule Homes table (default `skills/shared/reuse-guidelines/SKILL.md`); one-line pointers in `agents/backend-developer.md`, `frontend-developer.md`, `mobile-developer.md`, `backend-test-specialist.md`, `frontend-test-specialist.md`; `scripts/render-provider.sh` | all three | Medium | --- |
| 17 | **Benchmark arm 2 (C)**: arm 1 vs arm 1 + C, per provider (claude, opencode, codex). The codex result decides the codex default (on only if cost per task is not higher and quality is equal); the same rule applies to opencode. | qa-specialist | `helpers/token-bench/results/` | all three | Medium | --- |
| 18 | **ADR for C** (per-provider default decided by measurement) and the CHANGELOG line | software-architect, technical-writer | `docs/development/adrs/`, `CHANGELOG.md` | — | Low | --- |
| 19 | **Scoped review** of the branch diff against the baseline: code-reviewer (or backend-reviewer + frontend-reviewer if it classifies BOTH); security-specialist (`scripts/`, installers, bind, doctor, hooks); software-architect (canonical rules, provider-facing behavior, ADRs); qa-specialist (this plan's Definition of Done). In-scope BLOCKING and SUGGESTION findings are fixed; one re-review at most. | main session spawns the reviewers in parallel | the diff only | all three | Medium | --- |

**Benchmark cost:**
- Arm 0 and arm 1: 8 tasks × 2 runs each on Claude, about $4-6 per task run → about $65-95 per arm.
- Arm 2: 8 tasks × 2 runs × 2 arms × 3 providers, about $150-250 (opencode and codex rates uncertain).
- **Total: about $280-450 at list prices.** On a Claude subscription within plan usage the Claude part draws on plan usage, not dollars.

**Benchmark task set** (fixed commits, seeded where marked):
- two `/devteam:review` runs on diffs with seeded defects
- one security review with a seeded injection and an IDOR
- one architect conformance check
- one small backend fix
- one small frontend change
- one QA pass against an existing spec
- one test-writing task

### Risks & Dependencies
- **Risk:** a fresh spawn after approval repeats the investigation. **Mitigation:** the plan or findings file is the hand-off and names files, decisions and open risks; arm 1 compares turns and rework.
- **Risk:** hiding skills breaks a by-name load. **Mitigation:** D1 lands before cut 1; the allowlist comes from observed use plus the "always" set; a lint enforces path references.
- **Risk:** D raises spend. **Mitigation:** "always" is capped at about 3K tokens per agent; review and security checklists are kept on purpose.
- **Risk:** the ladder makes agents skip a caller or a test. **Mitigation:** the "never cut" list, our test gates stay authoritative, and arm 2 checks seeded-defect recall and hidden checks.
- **Risk:** the merge conflicts with `main`'s uncommitted edits. **Mitigation:** Open Decision 1.
- **Depends on:** the worktree off `main` (created by the main session); arm 0 before steps 4-10; step 2 before steps 4 and 10; step 4 before step 10; step 5 before step 9c; step 8 before steps 9a-9g; steps 9a-9f before step 10; step 15 before step 16.
- **Assumption:** estimates use the Dec 1-15 agent mix, list prices and about 3.8 chars/token; real savings move with the mix.

### Definition of Done
- [ ] Arm 1 shows: controllable first-request tokens ≥3.5K lower per span; fewer cache re-writes per task; cost per task lower; seeded-defect recall equal; no BLOCKING finding missed that arm 0 caught; rework not higher; required-skill load compliance higher
- [ ] Every agent-body skill path resolves on claude, opencode and codex (doctor check and tests)
- [ ] Hidden skills still load by path; the listing contains only the allowlist; tests iterate `ALL_PROVIDERS`
- [ ] No global or per-agent 1-hour TTL is set anywhere
- [ ] Off-limits content unchanged in meaning (checked in the scoped review)
- [ ] C's default per provider is set from arm 2 and recorded in its ADR
- [ ] ADRs written; README / README.pt-BR / CHANGELOG updated
- [ ] Agent lint, size limits, orphan scan, canonical facts and scoped tests pass
- [ ] Scoped review returned and its in-scope fixes landed

## Open Decisions
These would otherwise block an unattended run. Each has a recommended default.
1. **`main`'s uncommitted edits to files this plan touches** (`CLAUDE.md`, `AGENTS.md`, `bind.py`, `doctor.py`, `plugin_instructions.py`, `instruction_setup.py`, `install.sh`, `install-codex.sh`). **Default:** commit them to `main` before the worktree is created. If they cannot be committed, run steps 6 and 7 last and resolve the conflicts at merge.
2. **Benchmark environment.** **Default:** run in throwaway copies of two bound projects plus a fixture project under a temp directory, bound to a dev core installed from the worktree. Never run in the user's live project trees. Cap spend at $450 list; past the cap, park the remaining runs and report.
3. **Canonical home for the ladder (step 16).** **Default:** `skills/shared/reuse-guidelines/SKILL.md`, unless the Canonical Rule Homes table names a better home when checked.
4. **opencode default for C when its result differs from Claude's.** **Default:** the same rule as codex, on only if cost per task is not higher and quality is equal.
5. **Step 2 finds no way to hide a skill from the model on opencode or codex without breaking path loads.** **Default:** ship cut 1 on Claude only for that provider gap, record the exclusion and the reason in the ADR (the Provider Parity Rule allows a named exclusion), and keep D1 on all three.

---
Awaiting your approval before proceeding.
Reply "approved" to execute or provide feedback to adjust.

After approving: steps that share the same Par. group letter can be sent as simultaneous agent prompts in a single message to run them in parallel and reduce total execution time.
