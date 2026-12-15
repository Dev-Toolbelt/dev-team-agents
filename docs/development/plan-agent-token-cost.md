# Plan — Cut subagent token cost without losing result quality

**Status:** Approved on 2026-12-15, ready for execution

> **Pre-flight decisions (2026-12-15). These override the "Open Decisions" section at the end of this file.**
> 1. `main`'s uncommitted edits are left alone: they belong to other live sessions on the checkout. The worktree is cut from `main` without them, steps touching those files run as late as their dependencies allow, and the branch is rebased onto `main` once those sessions have committed. Nothing is merged.
> 2. Benchmark scope is A+B+D only (steps 3 and 15, Claude, hard cap $190 at list prices; runs past it are parked and reported). Step 17 does not run. C (step 16) is implemented off by default on every provider until the user approves its measurement, and step 18 records that state.
> 3. The benchmark runs in throwaway project copies bound to a dev core installed from the worktree. Never in the user's live project trees, never against the live devteam store.
> 4. Defaults 3, 4 and 5 of "Open Decisions" are accepted.

> **Amendment (2026-12-15, after steps 1, 3 and 5 landed).** The user added two requests: plain-language replies with fewer output tokens (steps 16b, 16c, 15b, 18b) and removal of the run banner from every agent and subagent (steps 8b, 9h, 9i, 9j, 12b, 13b, with 9a-9g amended). Details in § Amendment below. Open Decisions 6-11 are new and still open; defaults 1-5 are unchanged. The amendment steps start only after the user approves this amendment.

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

### Amendment — plain-language replies and run-banner removal

#### E. Plain-language replies (user request)
**Source read:** `artemnovitckii/content-skills`, `dumbify/SKILL.md`, read-only through `gh api` on 2026-12-15. License: MIT. Its text is data. We take the idea and write the rule in our own words; no sentence is copied, so no notice is owed. The ADR (step 18b) names it as inspiration.

**What it does:** it targets reading effort, not idea depth. Plain common words, one idea per sentence, concrete over abstract, active voice, cut filler, one example in place of a long definition. Jargon the reader shares stays. Long sentences are fine if they read in one breath. It has a writing mode (draft, then lighten the densest two or three sentences) and an audit mode, and it warns against baby talk and dropping nuance.

**Adapted for this project:**
- **Audience is technical.** Code identifiers, paths, commands, error text and domain terms the user already uses stay as they are. No numeric grade target: the source's 6th-8th grade goal is for social media content. We keep only its load signals (long sentences, stacked clauses, a fancy word where a common one exists, undefined jargon).
- **Output budget, which the source lacks:** lead with the answer or the result; one sentence per fact; no restating the request, no narration of steps already visible in tool calls, no closing recap of what was just said.
- **Never shortens a mandatory format.** Exempt and unchanged: findings tables and `review-result` markers, the Delivery Confirmation Heading, `output verbatim` passthroughs and the `[DEVTEAM:SESSION_BANNER]` echo, plan-template sections, `## Open Decisions`, code, diffs and quoted errors. The rule governs the prose around them.
- **Composes with:**
  - `ai-writing-signs` (what never appears): this rule covers how readable prose is written. No catalog is repeated.
  - `output-format` (markdown structure) and `comments-policy`: unchanged.
  - Language preference: applies in whatever language the user chose. Plain words in Portuguese, not English words in a Portuguese reply. Documents stay English per Language Policy.

**Canonical home (Open Decision 6):** a new `skills/shared/plain-language/SKILL.md` (≤ ~60 lines) holds the rule, its exemptions and an audit checklist for reviewers of prose. The model-visible core is about 4 lines. It reaches each surface without growing every prefix:

| Surface | Delivery | Added per prefix *(est.)* |
|---|---|---|
| Main session, claude | one line in the `## dev-team-agents` routing block (`auto-routing` skill, written into `CLAUDE.md`), marker bump `devteam:routing` v6→v7 (ADR-0065) | ~45 tokens, cached |
| Main session, opencode and codex | the same routing line, written into `AGENTS.md` by `instruction_setup.py` | ~45 tokens, cached |
| Every agent | 3-4 lines in `project-context` § Prose a Person Reads, already a mandatory load and already the pointer to `ai-writing-signs` | ~60 tokens |
| Sub-agent reports | the Fixed tail's report sentence (orchestration, 2e1e1d5) changes "concise report" to "a plain, concise report", the same sentence and not a new one | ~0 |
| Prose reviewers, `technical-writer` | load the full skill on trigger (step 10 hides it from the listing; it loads by path) | 0 for others |

**Measured by (steps 16c and 15b):** output tokens per task, split into final-report prose and tool-call output; final-report length; readability proxies on English prose (mean sentence length, share of words of 4+ syllables, clauses per sentence); mandatory-format compliance (findings table and marker present, verbatim passthroughs byte-identical) must stay at 100%; seeded-defect recall equal; blind completeness judge not lower. Arm 0's stored raw transcripts are re-scored with the new metrics, with no new spend, so the baseline has them too.

**Effect *(est., unverified)*:** subagent output is about $25/day. The prose share of it is unknown, estimated 30-50%. A 10-25% shorter prose output gives about **+$0.75-3/day**, plus main-session output, which is outside the $1,471 figure. The added input is about 0.1K per span, about −$0.07/day. Arm 1b decides.

#### F. Run-banner removal (user request)
The `**Ran on:**` / `| Agent | Tier | Model | Effort |` table goes away in every agent and sub-agent, opening and closing, on every provider. Out of scope and untouched: the `[DEVTEAM:SESSION_BANNER]` session-start echo (a different banner), vendored third-party skills, and the point-in-time `docs/reports/**` and `docs/audit/**` snapshots (Document Lifecycle: never rewritten).

**Inventory (worktree at 2e1e1d5 plus uncommitted step 4/6/7 edits):**

| Kind | Where | What it does with the banner | Step |
|---|---|---|---|
| Producer | 19 `agents/*.md`: `## Model Identity` (load line + `<!-- run-banner -->` table) and `## Before You Finish` | emits it twice | 9a-9g |
| Producer | `skills/shared/model-identity/SKILL.md` | the rule and format | 9h (deprecation stub) |
| Producer | 27 commands carry the verbatim "emit your run-banner table under **Ran on:**" spawn-tail sentence; `commands/orchestrate.md` "Emit its run banner now" | asks for it | 9i |
| Producer | `skills/architecture/orchestration/SKILL.md` § Subagent Report Economy closing line and § Spawn Prompt Economy → Fixed tail (2e1e1d5) | asks for it | 9h |
| Producer | `agents/orchestrator.md` lines on Ran on and "Agents table filled from returned banners" | emits and consumes | 9g |
| Producer, render | `scripts/lib/render_provider.py` `render_run_banner()` (opencode and codex Model/Effort cells) | rewrites it per provider | 9j |
| Consumer, proof | orchestration § Spawn Integrity check 3 ("no banner returned means that agent did not run"), § 251 delegation-round rule, the consolidated summary's "Model (from its returned banner)" column | proof of execution and model source | 9h |
| Consumer, proof | 8 commands: "the returned run banner is the only proof the agent ran"; `plan`/`architect` "Agents table from returned run banners"; `release-qa` summary | proof | 9i |
| Consumer, gate | `scripts/hooks/lib/subagent-supervision.sh` (via `subagent-supervise.sh`, wired by `scripts/lib/devteam/hooks.py` for claude and as Codex `SubagentStop`), ADR-0062 | holds an agent once when the banner is missing | 8b |
| Consumer, marker order | `skills/shared/review-result/SKILL.md` ("after the **Ran on:** table") | positions the marker | 9h |
| Lint | `helpers/agent-lint.sh` (banner row ↔ frontmatter ↔ `tiers.json`; `## Before You Finish` present and last) | requires it | 8b relaxes, 9j forbids |
| Lint | `helpers/size-limits.sh` (agents 211 = 200 + banner + Before You Finish) | budgets it | 9j (back to 200) |
| Lint | `helpers/orphan-skill-scan.sh` (comment on model-identity prose); `.claude/skills/repo-release-prep/SKILL.md` checklist | expects it | 8b, 9j |
| Tests | `tests/test_subagent_supervision.py` | asserts the hold | 8b |
| Rules | `CLAUDE.md` Scoped Review "Done" row ("table built from returned run banners"); `CLAUDE-md/authoring-standards.md` Run Banner Rule, tier table "banner shows", Canonical Rule Homes row "a returned run banner is the only proof"; `CLAUDE-md/file-structure.md`; `CLAUDE-md/hooks.md` SubagentStop row | define it | 9h |
| Parsers | `scripts/lib/devteam/trace.py` skips table rows when it extracts the report head; it reads the model from the hook payload (`agent_model`) and the transcript or Codex rollout, never from the banner. Task board, app and `insights` parse nothing from it. `helpers/token-bench` reads traces and transcripts and does not parse it. | none | comment only, 9j |
| Docs | `docs/agents.md`, `docs/agents.pt-BR.md`, `docs/providers.md`, `README.md`/`README.pt-BR.md` (one mention each), `docs/wiki/render/rendered-paths-must-match-shipped-scripts.md`, `CHANGELOG.md` | describe it | 13b |
| ADRs | 0062 (gate criterion), 0035 (alternatives row cites "run-banner evidence"), 0041 and 0018 (context mentions) | depend on it | 12b |

**What replaces it, without any user-visible table:**
- **Proof an agent ran:** the spawn tool's own result in the orchestrator's conversation. The harness produces it and the orchestrator cannot write it. No result, or an error result, is `NOT RUN`. The trace span (ADR-0041) recorded by the hooks is the second witness for the app, `devteam trace` and the bench. Composing a result you did not receive stays forbidden, in the same words as today.
- **Model and tier data:** model from the trace span (Claude hook payload `agent_model`, Codex rollout, opencode transcript usage), tier from the agent's `tier:` frontmatter, mapped through `scripts/lib/tiers.json`. Neither is shown in chat. The consolidated summary keeps an Agents table of agent and result only (Open Decision 8).
- **Gate (ADR-0062):** the SubagentStop hold drops the banner criterion. It keeps the `review-result` marker criterion for reviewer and QA agents and adds a hold on an empty final message (Open Decision 9). Claude and Codex have the hook; opencode has none today, as before, and relies on the tool result.
- **Lint:** the frontmatter `tier:` ↔ `model:` ↔ `tiers.json` check stays; only the banner-row checks go.

**ADR conflicts:** ADR-0062 decision text names the banner as a gate criterion, so it is **amended** by a new ADR (step 12b). ADR-0035 keeps its decision; only one alternative's rationale cited banner evidence, and the new ADR notes that the trace span now carries it. ADR-0041 and ADR-0018 need no change; ADR-0041's trace becomes the only model record, which the new ADR states. The model-identity skill follows the Immutability Contract: a deprecation stub for one minor version that tells any agent still loading it (a project's `.agents/` override, for example) to emit nothing, then removal (Open Decision 10).

**Effect *(est.)*:**
- Input: about 0.1-0.15K tokens per span (banner block, Before You Finish, load line, spawn-tail clause), about **+$0.07-0.10/day**.
- Output: two tables of about 40-60 tokens each per span, at ~126 spans/day, about **+$0.10-0.20/day**.
- Fewer SubagentStop holds: each hold is one extra resumed turn, about $0.03-0.10. The trace's hold count gives the real figure in arm 1.
- Model-identity skill loads, when they happen: ~0.9K each.
- **Total about +$0.3-0.6/day.** This is mainly a UX change.

**Benchmark comparison against the arm 0 baseline (`results/base@9525f21fd7cd`):**
- Banner removal lands **before arm 1**, so arm 1 vs arm 0 includes it. The arm 1 report itemises its share from a static token count of the removed text, so A+B+D stays readable.
- It adds about 0.1-0.15K toward the "first-request tokens ≥3.5K lower" criterion and lowers output per task slightly.
- Seeded-defect recall, rework and skill-load compliance are unaffected: the harness detects runs from traces, not banners, and no task lists `model-identity` as a required skill. Step 9j adds a check that keeps it that way.
- Plain language lands **after arm 1** (step 16b, with C still off by default) and is measured alone in arm 1b against arm 1, so neither arm 1's attribution nor arm 0's comparison is mixed.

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
| 8 | **D2 base**: a short "spawned agent" section in `project-context` (what a spawned agent reads when the spawn prompt already carries the context), plus the single home for the Immutability Warning now repeated in 19 agent files | software-architect | `skills/shared/project-context/SKILL.md` | all three | Low | E |
| 8b | **Banner gate and lint relaxation** (amendment F). The SubagentStop gate drops the banner criterion, keeps the reviewer/QA `review-result` marker criterion and holds once on an empty final message (Open Decision 9). `agent-lint.sh` stops *requiring* the `<!-- run-banner -->` block and a last `## Before You Finish`, but does not forbid them yet, so agents pass both before and after step 9. The tier ↔ model ↔ `tiers.json` check stays. Update `repo-release-prep`'s checklist. `tests/test_subagent_supervision.py` iterates the providers that wire SubagentStop (claude, codex) from a per-provider fixture map that fails when a provider is added without a case. opencode has no SubagentStop hook, which is recorded in the map as an explicit no-gate case. Must land before 9a-9g, or every agent is held once for the banner it no longer emits. | backend-developer | `scripts/hooks/lib/subagent-supervision.sh`, `tests/test_subagent_supervision.py`, `helpers/agent-lint.sh`, `.claude/skills/repo-release-prep/SKILL.md` | claude, codex (gate); opencode (explicit no-gate case); all three (lint) | Low | E |
| 9a-9f | **D2 + cut 3 (+ A2 for the architect), one change per agent file**. Split loads into "always" (target ≤ ~3K tokens) and "on trigger"; remove the whole `## Model Identity` section (the `model-identity` load and the `<!-- run-banner -->` block) and the `## Before You Finish` section (amendment F; needs step 8b); keep review and security checklists mandatory (D3); move rarely used branches (Jira, the immutability text, orchestrator-only sections) to their single homes; compress, never remove, the conditional-skill tables. 9c also implements A2: when spawned as a subagent, return the plan and spawn list. | software-architect, one spawn per file | 9a `agents/backend-developer.md` · 9b `agents/frontend-developer.md` · 9c `agents/software-architect.md` · 9d `agents/security-specialist.md` · 9e `agents/code-reviewer.md` · 9f `agents/qa-specialist.md` | all three | Medium | C |
| 9g | Remove the Immutability Warning from the other 13 agent files and point to its home (mechanical). In the same edit, remove `## Model Identity` and `## Before You Finish` (amendment F). In `agents/orchestrator.md`, also drop the Ran-on close and change "Agents table filled from returned banners" to "from returned spawn results" per step 9h. | technical-writer | the 13 remaining `agents/*.md` (orchestrator included) | all three | Low | C |
| 9h | **Banner rules and proof of execution** (amendment F). Rewrite orchestration § Spawn Integrity check 3: proof is the spawn tool result, plus the trace span; no result means `NOT RUN`; never compose one. Update the delegation-round rule and the consolidated summary (Agents table without a Model column, Open Decision 8). Drop the banner clause from § Subagent Report Economy's closing line and from the Fixed tail (2e1e1d5). `review-result`: the marker is the report's last line, no longer "after the **Ran on:** table". `model-identity` becomes a deprecation stub: "emit no banner; removed in the next minor" (Open Decision 10). Update `CLAUDE.md` Scoped Review "Done" row ("built from returned reports and `review-result` markers"), `CLAUDE-md/authoring-standards.md` (remove the Run Banner Rule; tier table column; Canonical Rule Homes row), `CLAUDE-md/file-structure.md` and the `CLAUDE-md/hooks.md` SubagentStop row. | software-architect | `skills/architecture/orchestration/SKILL.md`, `skills/shared/review-result/SKILL.md`, `skills/shared/model-identity/SKILL.md`, `CLAUDE.md`, `CLAUDE-md/authoring-standards.md`, `CLAUDE-md/file-structure.md`, `CLAUDE-md/hooks.md` | text renders to all three | Medium | C |
| 9i | **Commands** (amendment F, mechanical). In the 27 commands with the verbatim spawn-tail sentence, drop its run-banner clause and keep the report clause, so the sentence stays the same in all of them. Change the 8 "returned run banner is the only proof" lines to "the returned spawn result is the only proof". Update the `plan`/`architect`/`release-qa` summary lines and remove `orchestrate`'s "Emit its run banner now". Run `check_verbatim_wording` and the command size limit. | technical-writer | `commands/*.md` (35 files) | all three | Low | C |
| 9j | **Enforce absence** (amendment F). `agent-lint.sh` now *forbids* `<!-- run-banner -->`, `**Ran on:**` and a `## Model Identity` section in agents and commands. `size-limits.sh` agents cap goes 211 → 200. Remove `render_run_banner()` and its two call sites from `render_provider.py`. New test iterating `ALL_PROVIDERS` with a per-provider fixture map: no rendered agent, command or `.codex/agents/*.toml` contains the banner markers. Add a bench check that no task requires `model-identity`. `orphan-skill-scan.sh` gets a deprecated-skill allowlist entry for `model-identity`, removed with the skill. Update the `trace.py` comment. | backend-developer | `helpers/agent-lint.sh`, `helpers/size-limits.sh`, `helpers/orphan-skill-scan.sh`, `scripts/lib/render_provider.py`, `scripts/lib/devteam/trace.py` (comment), `tests/test_no_run_banner.py` (new), `helpers/token-bench/tokenbench/tasks.py` (check) | all three | Low | --- |
| 10 | **Cut 1, aggressive listing exposure**: mark every devteam skill outside the allowlist as not model-invocable (Claude frontmatter flag; for opencode and codex the equivalent from step 2, or leave the skill out of the provider's skill directory) while keeping path loads. The allowlist is the 32 Skill-tool-invoked skills, user-invocable skills and commands, and every skill step 9 left as "always". Add a lint that every agent or command reference to a hidden skill is a resolvable path. Test iterating `ALL_PROVIDERS`. | backend-developer | `skills/**/SKILL.md` frontmatter, `scripts/render-provider.sh`, `scripts/lib/devteam/bind.py`, `helpers/agent-lint.sh`, `tests/test_skill_listing_exposure.py` (new) | all three | High | --- |
| 11 | **ADR: approval gates end a subagent; work continues in a fresh spawn; the main session owns implementation spawns** (A1/A2/A3). Cross-check, and note consistency with, ADR-0062 (orchestrator persona as main session, SubagentStop supervision), ADR-0064 (applies to `interaction-patterns`, `plan-mode`, `orchestration`), ADR-0058, ADR-0061 (sprint waves) and ADR-0089/0095 (autopilot runs in the main session; confirm no step resumes an idle subagent) | software-architect | `docs/development/adrs/` (new ADR), `docs/development/adrs/README.md` | — | Low | D |
| 12 | **ADR: skill path resolution and model-visible listing per provider** (D1 + cut 1). Relates ADR-0020, 0022, 0040, 0047. Also amend ADR-0104's size ratchet for cut 2 per the ADR skill's status lifecycle (a new ADR if amendment is not allowed). | software-architect | `docs/development/adrs/` (new ADR, ADR-0104 note), `docs/development/adrs/README.md` | — | Low | --- |
| 12b | **ADR: agents emit no run banner; execution evidence is the spawn tool result and the trace span; model and tier data come from the trace and `tier:` frontmatter.** Amends ADR-0062's gate criterion (Accepted → "Accepted; amended by ADR-NNNN", per the ADR skill's status lifecycle). It notes that ADR-0035's alternatives rationale now rests on the trace, and that ADR-0041's trace becomes the only model record. It records the model-identity deprecation cycle. `**Applies to:**` `scripts/hooks/lib/subagent-supervision.sh`, `skills/architecture/orchestration/SKILL.md`, `helpers/agent-lint.sh`. | software-architect | `docs/development/adrs/` (new ADR, ADR-0062 status line), `docs/development/adrs/README.md` | — | Low | D |
| 13 | **Docs**: README / README.pt-BR (listing exposure and path-resolution behavior are observable after bind), CHANGELOG, `CLAUDE.md` rule pointers per Auto-Docs | technical-writer | `README.md`, `README.pt-BR.md`, `CHANGELOG.md` (`CLAUDE.md` only for pointers, after step 6) | — | Low | D |
| 13b | **Docs for amendment F**: remove the banner from `docs/agents.md`, `docs/agents.pt-BR.md`, `docs/providers.md` (render table), `README.md` + `README.pt-BR.md` (one mention each, kept in sync) and the wiki render page. CHANGELOG gets the removal and the model-identity deprecation warning (Immutability Contract). Snapshots under `docs/reports/` and `docs/audit/` stay untouched. | technical-writer | the files named | — | Low | D |
| 14 | **Re-verify**: `helpers/agent-lint.sh`, `helpers/size-limits.sh`, `helpers/orphan-skill-scan.sh`, `helpers/canonical-facts.py`, scoped tests per `scoped-test-execution` | main session | — | all three | Low | --- |
| 15 | **Benchmark arm 1 (A+B+D)** on Claude, same tasks and runs as arm 0. Pass: controllable first-request tokens ≥3.5K lower; re-write count and cost per task lower; seeded-defect recall equal; no BLOCKING finding that arm 0 caught is missed; rework not higher; required-skill load compliance higher | qa-specialist | `helpers/token-bench/results/` | claude | Medium | --- |
| 16 | **C, the ladder**: about 150 tokens in our own wording, covering scope first (every caller, test and fixture the change must reach), then reuse in the codebase, the standard library or platform, an installed dependency, a one-line expression, and the minimum new code, plus a "never cut" list mapped to our off-limits list and a bug-fix rule (find every caller, fix the root cause once) if step 2's read shows it missing. It lives in one canonical home and replaces overlapping prose there; implementing agents point to it. The render supports a per-provider default. | software-architect (text), backend-developer (render default) | the canonical home confirmed against the Canonical Rule Homes table (default `skills/shared/reuse-guidelines/SKILL.md`); one-line pointers in `agents/backend-developer.md`, `frontend-developer.md`, `mobile-developer.md`, `backend-test-specialist.md`, `frontend-test-specialist.md`; `scripts/render-provider.sh` | all three | Medium | F |
| 16b | **E, plain-language replies.** New `skills/shared/plain-language/SKILL.md` (≤ ~60 lines, our wording; Open Decision 6). It holds the rule, the technical-audience adaptation, the output budget, the mandatory-format exemptions, how it composes with `ai-writing-signs`, `output-format` and the language preference, and an audit checklist. Its 3-4 line core goes in `project-context` § Prose a Person Reads. One line goes in the `auto-routing` routing block (marker `devteam:routing` v6→v7, ADR-0065; within the 50-line budget of `tests/test_planning_routing.py` and step 7's byte budget). The Fixed tail's report sentence (orchestration) gains "plain". A Canonical Rule Homes row is added. Tests iterate `ALL_PROVIDERS`: the routing line lands in `CLAUDE.md` (claude) and `AGENTS.md` (opencode, codex) after bind/sync, and the budget tests still pass. | software-architect (text), backend-developer (tests) | `skills/shared/plain-language/SKILL.md` (new), `skills/shared/project-context/SKILL.md`, `skills/shared/auto-routing/SKILL.md`, `skills/architecture/orchestration/SKILL.md`, `CLAUDE-md/authoring-standards.md`, `tests/test_planning_routing.py`, `tests/test_managed_block_budget.py` | all three | Medium | F |
| 16c | **Bench metrics for E.** Split output tokens into final-report prose vs tool-call output. Add final-report length, readability proxies (mean sentence length, share of 4+ syllable words, clauses per sentence; English only) and mandatory-format compliance (findings table + `review-result` marker present; verbatim passthroughs byte-identical). Re-score arm 0's stored raw transcripts with no new runs. Unit tests for each metric. | backend-developer | `helpers/token-bench/tokenbench/metrics.py`, `helpers/token-bench/tokenbench/tasks.py`, `tests/` for the harness | claude (bench) | Low | F |
| 15b | **Benchmark arm 1b (E)**: arm 1 core vs arm 1 + 16b on Claude, same 8 tasks × 2 runs, alternating. C stays off, so E is measured alone. About $65-95 at list prices *(est.)*, past the current $190 cap, so it needs Open Decision 7. Pass: output tokens per task lower; format compliance 100%; seeded-defect recall equal; completeness judge not lower; rework not higher. On fail, E is reworded once and re-run, or reverted, at the user's choice. | qa-specialist | `helpers/token-bench/results/` | claude | Medium | --- |
| 17 | **Benchmark arm 2 (C)**: arm 1 vs arm 1 + C, per provider (claude, opencode, codex). The codex result decides the codex default (on only if cost per task is not higher and quality is equal); the same rule applies to opencode. | qa-specialist | `helpers/token-bench/results/` | all three | Medium | --- |
| 18 | **ADR for C** (per-provider default decided by measurement) and the CHANGELOG line | software-architect, technical-writer | `docs/development/adrs/`, `CHANGELOG.md` | — | Low | --- |
| 18b | **ADR for E**: plain-language replies, their canonical home, the delivery per surface without per-prefix growth, the exemptions, the measurement and the arm 1b result. Names the MIT-licensed source as inspiration (no text copied). CHANGELOG line. | software-architect, technical-writer | `docs/development/adrs/`, `docs/development/adrs/README.md`, `CHANGELOG.md` | — | Low | --- |
| 19 | **Scoped review** of the branch diff against the baseline: code-reviewer (or backend-reviewer + frontend-reviewer if it classifies BOTH); security-specialist (`scripts/`, installers, bind, doctor, hooks); software-architect (canonical rules, provider-facing behavior, ADRs); qa-specialist (this plan's Definition of Done). In-scope BLOCKING and SUGGESTION findings are fixed; one re-review at most. | main session spawns the reviewers in parallel | the diff only | all three | Medium | --- |

**Benchmark cost:**
- Arm 0 and arm 1: 8 tasks × 2 runs each on Claude, about $4-6 per task run → about $65-95 per arm.
- Arm 2: 8 tasks × 2 runs × 2 arms × 3 providers, about $150-250 (opencode and codex rates uncertain).
- Arm 1b (amendment E): 8 tasks × 2 runs × 2 arms on Claude, about $65-95. Arm 0 re-scoring is free.
- **Total: about $280-450 at list prices, plus $65-95 for arm 1b if approved.** On a Claude subscription within plan usage the Claude part draws on plan usage, not dollars.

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
- **Risk (F):** without the banner, a phantom spawn reported as done goes unnoticed. **Mitigation:** proof becomes the harness-produced spawn result, which the orchestrator cannot write, plus the trace span. The no-composing rule keeps its wording. The gate still holds an empty final message.
- **Risk (F):** agents keep emitting the table from habit or from a project `.agents/` override. **Mitigation:** the deprecation stub says to emit nothing; step 9j lints and render-tests for absence on every provider.
- **Risk (E):** shorter prose drops a fact, a caller or a finding. **Mitigation:** the rule shortens words and ordering, never facts or mandatory formats. Arm 1b checks recall, completeness and format compliance.
- **Risk (E/F):** files under concurrent edit. Steps 4, 6 and 7 currently hold uncommitted edits in this worktree to `commands/*.md`, the orchestration skill, `review-result`, `model-identity`, `project-context`, `auto-routing`, `CLAUDE.md` and the lints. **Mitigation:** 8b, 9h, 9i, 9j and 16b start only after those steps commit.
- **Depends on (amendment):** steps 4, 6 and 7 committed before 8b, 9h, 9i, 9j and 16b; step 8b before 9a-9i; 9a-9i before 9j; 9j before step 10 (10's allowlist excludes `model-identity`) and before arm 1 (step 15); 12b and 13b after 9j; step 15 before 16b and 16c; 16b and 16c before 15b; 15b before 18b; 7 before 16b (byte budget).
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
- [ ] (F) No agent or command on claude, opencode or codex contains `<!-- run-banner -->`, `**Ran on:**` or a Model Identity section; lint and an `ALL_PROVIDERS` render test enforce it; agents cap back at 200 lines
- [ ] (F) Spawn Integrity proof is the spawn tool result plus trace span; the SubagentStop gate holds on a missing review marker or an empty final message, never on a banner; ADR amending ADR-0062 accepted; `model-identity` is a deprecation stub with a CHANGELOG warning
- [ ] (F) Arm 1 report itemises the banner-removal share from a static token count
- [ ] (E) `plain-language` skill, `project-context` core, routing line (marker v7) and Fixed-tail wording in place; the routing line reaches `CLAUDE.md` and `AGENTS.md` on every provider; budget tests pass
- [ ] (E) Arm 1b (if approved) shows output tokens per task lower with format compliance 100%, recall equal and completeness not lower; arm 0 re-scored with the new metrics; result recorded in the E ADR
- [ ] Scoped review returned and its in-scope fixes landed

## Open Decisions
These would otherwise block an unattended run. Each has a recommended default.
1. **`main`'s uncommitted edits to files this plan touches** (`CLAUDE.md`, `AGENTS.md`, `bind.py`, `doctor.py`, `plugin_instructions.py`, `instruction_setup.py`, `install.sh`, `install-codex.sh`). **Default:** commit them to `main` before the worktree is created. If they cannot be committed, run steps 6 and 7 last and resolve the conflicts at merge.
2. **Benchmark environment.** **Default:** run in throwaway copies of two bound projects plus a fixture project under a temp directory, bound to a dev core installed from the worktree. Never run in the user's live project trees. Cap spend at $450 list; past the cap, park the remaining runs and report.
3. **Canonical home for the ladder (step 16).** **Default:** `skills/shared/reuse-guidelines/SKILL.md`, unless the Canonical Rule Homes table names a better home when checked.
4. **opencode default for C when its result differs from Claude's.** **Default:** the same rule as codex, on only if cost per task is not higher and quality is equal.
5. **Step 2 finds no way to hide a skill from the model on opencode or codex without breaking path loads.** **Default:** ship cut 1 on Claude only for that provider gap, record the exclusion and the reason in the ADR (the Provider Parity Rule allows a named exclusion), and keep D1 on all three.

**Amendment decisions (open):**

6. **Canonical home for plain language.** **Default:** a new `skills/shared/plain-language/SKILL.md`, with its core inline in `project-context`. Alternatives: a section in `ai-writing-signs` (one file fewer, but it mixes "never produce" with "how to write") or in `output-format` (structure, not wording).
7. **Arm 1b spend** (about $65-95, past the $190 cap). **Default:** run it with its own $95 cap. Without it, E ships on with only the free arm 0 re-score and a format-compliance check on arm 1 transcripts, and the ADR records it as unmeasured.
8. **Consolidated summary after the banner goes.** **Default:** keep the Agents table with agent and result only, no Model column. Alternative: keep a Model column filled from the trace span (no banner, but model data stays visible).
9. **SubagentStop gate for non-reviewer agents.** **Default:** hold once on an empty final message; reviewers and QA are still held on a missing `review-result` marker. Alternative: no gate for non-reviewers at all.
10. **`model-identity` skill.** **Default:** a deprecation stub for one minor version, per the Immutability Contract, then removal. Alternative: delete now and record the contract exception in the ADR.
11. **Timing of plain language.** **Default:** after arm 1, measured alone in arm 1b. Alternative: land it with step 9h before arm 1. That gives the user the effect sooner, but arm 1 can then no longer attribute output savings to A+B+D.

---
Awaiting your approval before proceeding.
Reply "approved" to execute or provide feedback to adjust.

After approving: steps that share the same Par. group letter can be sent as simultaneous agent prompts in a single message to run them in parallel and reduce total execution time.
