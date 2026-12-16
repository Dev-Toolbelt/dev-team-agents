# Plan — Memory write and retrieval hardening, informed by memsearch and i-have-adhd

**Status:** Implemented — steps 1–9 on memory/harden-retrieval (cca4ceb, 95cc6fc, 09a3eb9, 46dddfb, e9f7f8a, 276693d, 1a38836, f3cd24f); scoped review fixes 4c752a2, f4ce2a3, ac82906, 64bea36; D-031 fixed with the user's approval in f5b0b97 and 17234c8. Open follow-ups outside this plan: D-020, D-021. Approved — approved by the user on 2026-12-15 (relayed by the coordinator), with three
changes to the proposal: rotation keeps deleting, the archive is read-only, and transcript links are
in scope. Execution: isolated worktree from `main`, autopilot, local commits only.

This document holds the analysis and the plan. The decisions get recorded in a new ADR and in
amendments to ADR-0048 and ADR-0099 (step 1).

### Approval decisions

| # | Question | Decision |
|---|---|---|
| 1 | Plan | Approved |
| 2 | Execution | Isolated worktree from `main`, autopilot, local commits only |
| 3 | Rotation | Keep deleting as today. No code writes `session-summary.archive.md`, and `upgrade.py` `ENTRY_RECORDS` is not changed |
| 4 | Search scope | `devteam memory search` and `show` read the summary, plus `session-summary.archive.md` read-only when it exists (the user keeps it by hand) |
| 5 | Deferred items | Transcript links (table item 5) are in scope now. The memsearch plugin (item 15) stays deferred and is recorded as evaluated and deferred in the ADR |

---

## 1. Sources reviewed

Both repositories were read on 2026-12-15 through `gh api` (README, architecture and design docs,
hook scripts, core modules). Their content was treated as reference data.

| Repository | What it is | Parts read |
|---|---|---|
| `zilliztech/memsearch` | Cross-agent memory layer. Markdown journals are the source of truth; Milvus (Lite, server or cloud) holds a derived hybrid index (dense embeddings + BM25, fused with RRF). Plugins for Claude Code, Codex, opencode and others | `docs/architecture.md`, `docs/design-philosophy.md`, `docs/home/skills-from-memory.md`, the Claude Code plugin hooks (`session-start.sh`, `stop.sh`, `user-prompt-submit.sh`), the `memory-recall` skill, `src/memsearch/maintenance.py`, `index_state.py`, the `project_review` prompt, `pyproject.toml` |
| `ayghri/i-have-adhd` | An output-style skill: lead with the next action, restate state every turn, cap visible lists at 5. Ships an opt-in always-on `SessionStart` hook and scenario evals | `README.md`, `skills/i-have-adhd/SKILL.md`, `hooks/hooks.json`, `hooks/always-on.sh`, `extensions/context-compat.ts`, `evals/scenarios/persistence-topic-switch-stop/` |

`i-have-adhd` is not a memory system. Its value for us is narrow: how a rule set survives
compaction and topic switches, and the split between what is shown and what is retained.

### memsearch mechanisms that matter here

- **Markdown is canonical, the index is derived and rebuildable.** Dropping the vector store loses nothing.
- **Pull-based deep recall.** Every prompt gets only a one-line capability hint. The search itself runs in a forked sub-agent skill, so intermediate results stay out of the main context.
- **Progressive disclosure in three layers.** L1 search returns snippets, L2 `expand` returns the full section, L3 reads the original transcript turns through a session anchor (`<!-- session:… turn:… transcript:… -->`).
- **Bounded cold-start injection.** `SessionStart` injects the newest non-empty journal sections, capped at 1,800 bytes, because Claude Code head-truncates inline hook context at about 2 KB.
- **Lazy session headings.** Writing the heading only on the first content-bearing Stop fixed header-only stub journals that were taking recent-memory slots.
- **Content-hash dedup and index-health state.** A composite chunk id makes re-indexing incremental. A `.index-state.json` feeds status-line warnings.
- **LLM-driven capture and maintenance.** Every Stop summarizes the last turn through `claude -p` (or an API provider). Background tasks rewrite `PROJECT.md` and `USER.md`, and repeated workflows become skill candidates that a human installs.
- **Runtime cost.** `pymilvus`, `milvus-lite`, `watchdog`, `openai` and more are required. The default local embedding model (bge-m3, about 568M parameters) is a large download. A file watcher runs as a singleton process.

### i-have-adhd mechanisms that matter here

- **Re-injection after compaction.** The always-on hook fires on `SessionStart` with matcher `startup|resume|clear|compact`, so the rules come back after the context that held them is gone. `context-compat.ts` checks whether the newest marker is still in context before it re-injects.
- **Presentation cap without data loss.** "Cap lists to 5" limits what is displayed, never what is retained or searched.
- **Next action first.** The reader should know what happened and what to do next from the first and last line.
- **Scenario evals** for persistence across topic switches.

---

## 2. Current memory paths in dev-team-agents

### Write paths

| Path | Mechanism | Owner |
|---|---|---|
| Episodic entry | The agent edits `<memory-dir>/session-summary.md` with its own file tools, prompted by `scripts/hooks/stop/01-session-summary.sh` | Agent (model) |
| Compact checkpoint | `scripts/hooks/pre-compact.sh` prepares a pending cycle, and `scripts/hooks/lib/session-summary-checkpoint.py settle` prepends a six-field block atomically, then runs `rotate()` (ADR-0099) | Hook + helper |
| Rotation and Promotion Guard | `rotate()` keeps entries newer than `session_summary_max_days` and within `session_summary_max_entries`, deletes the rest, and queues a warning for expiring decisions not found in ADRs or the wiki | Helper, on checkpoint writes only. Agent-written entries rely on the agent trimming by hand |
| Durable layers | `/devteam:learn`, `feature-learn`, `new-adr.sh`, wiki entries, `/devteam:rule` | Agent + user |
| Candidate rules | `devteam mine sessions` reads per-provider transcripts and lists repeated corrections (ADR-0050) | CLI, read-only |

### Read and retrieval paths

| Path | Mechanism | Cost and precision |
|---|---|---|
| Startup | `skills/shared/project-context/SKILL.md` Context Loading Order, step 4: read the newest entry; `session-summary-checkpoint.py latest` returns the newest complete checkpoint on the current branch | Agent-driven. Nothing bounds how much of the file a read pulls in |
| Per-prompt recall | `scripts/hooks/user-prompt-submit/05-recall.sh` + `scripts/lib/recall.py` match the prompt against ADR, wiki and reuse-registry index rows. At most 5 pointers and about 1,200 characters, each once per session (ADR-0048) | Deterministic and cheap. Lexical over curated keywords |
| Hints channel | `scripts/hooks/lib/context-hints.sh` queues lines and drains them on the next prompt. All three providers deliver it (opencode through the plugin's system-prompt transform) | Bounded |
| Indexes | ADR `README.md`, `docs/wiki/README.md` (ADR-0038), CodeGraph (code structure), Context Mode (local SQLite index over the project, MCP) | Code and docs, not episodic memory |

### Weak spots, with evidence

Measured in this repository's own store on 2026-12-15:

1. **Write-path token cost.** The live `session-summary.md` is 57,374 bytes, 439 lines, 31 entries (about 14k tokens). The agent writes an entry with an edit tool, which needs the file read first. Every session end pays that.
2. **Rotation does not run on the main write path.** `rotate()` runs only when a compact checkpoint settles. The file holds 31 entries against a cap of 30, because agent-written entries are never rotated mechanically.
3. **Incomplete checkpoint stubs take retention slots.** 4 of the 31 entries are `Compaction occurrence` stubs with status Incomplete and no content. Under the entry cap they push real entries out. memsearch hit the same problem with empty journal headings and fixed it by writing lazily.
4. **Trimmed memory is deleted, not archived.** A hand-made `session-summary.archive.md` (88,521 bytes, 53 entries) exists in the store, and no shipped code writes or reads it. The user is already working around the deletion. The episodic layer has no search at all, so anything past the newest entry is reachable only by reading the whole file.
5. **The Promotion Guard misfires.** `_warn_unpromoted()` checks for the decision line as an exact substring of ADR and wiki bodies. A 240-character decision sentence almost never appears verbatim, so the guard warns on nearly everything. It also reads only the first 50 files from `rglob` (8 KB each), and the ADR directory holds 102.
6. **Recall forgets across compaction.** `.context-shown-<session>` is never reset. After a compaction drops a pointer from the context, recall will not deliver it again in that session. i-have-adhd's reason for firing on `compact` applies directly.
7. **Recall is English-bound.** `recall.py` stems with English suffix rules against English keywords. A prompt in Portuguese, this maintainer's working language, matches only through shared technical tokens. Paths, identifiers and ADR numbers, which work in any language, are not used as signals, and `Applies to` globs (ADR-0039) are not consulted.
8. **Silent truncation.** When more than 5 entries qualify, the rest are dropped with no sign that more exist.
9. **No memory health signal.** Nothing reports an over-cap, out-of-order or stub-heavy summary. memsearch surfaces index health in its status line.

---

## 3. Opportunity table

Constraints applied to every row: stack-agnostic; bash hooks and a python3 CLI with no heavy
runtime dependency by default; provider parity across `ALL_PROVIDERS`; the portable versus
machine-local split (ADR-0013); the No-Destruction Rule; the `--json` contract (ADR-0011, ADR-0014).

| # | Idea | From | What it solves for us | Fit with constraints | Cost | Recommendation |
|---|---|---|---|---|---|---|
| 1 | Markdown stays canonical; any index is derived and rebuildable | memsearch | Confirms our design. Any search we add must read the markdown and keep no second store | Full | None | **Already have.** Record it as a constraint in the new ADR |
| 2 | Mechanical writer for episodic entries (`devteam memory add`) that inserts by date, appends agent sub-headings to the same day, locks, writes atomically and rotates | memsearch (hook-owned capture) | Weak spots 1 and 2. The agent sends a few hundred bytes instead of reading 57 KB, and rotation runs on every write | Python stdlib; CLI shared by all providers; additive `--json` | Medium | **Adapt.** Our model writes the content; only the file handling moves to the CLI. No per-turn LLM call |
| 3 | Archive on rotation instead of delete | memsearch (journals kept forever, index rebuilt) | Weak spot 4 | Portable, same directory as the summary | Low | **Rejected at approval.** Rotation keeps deleting, guarded by the Promotion Guard. A hand-kept `session-summary.archive.md` is read, never written |
| 4 | Pull-based L1/L2 search over episodic memory (`devteam memory search`, `devteam memory show`) | memsearch (progressive disclosure, pull-based recall skill) | Weak spot 4. Older decisions become reachable at snippet cost, not file cost | Pure-python BM25 over entries split at `## ` headings; a few hundred entries need no index | Medium | **Adapt.** Lexical only, no embeddings. Reads the summary and, read-only, the archive when present. Agent-invoked, never injected per prompt |
| 5 | L3 transcript drill-down via session anchors | memsearch | Exact commands from a past session, beyond what a summary keeps | The portable entry stores only `provider` and `session` id. The transcript is located on demand on this machine with the `mining.py` locations (ADR-0050), so no path enters portable memory and no new machine-local record is needed | Medium-High | **Adopt (approved into scope).** Output is bounded and redacted; an entry from another machine reports "transcript not on this machine" |
| 6 | Bounded cold-start pointer: newest complete entry on this branch, one line, `Next` first | memsearch (1,800-byte injection), i-have-adhd (next action first) | The read path stops depending on the agent reading the file | Uses the existing hints channel, so no new provider wiring. Capped to fit the 5-line / 1,200-character budget | Low | **Adapt.** A one-line `[DEVTEAM:HINT]` pointer, not a 1.8 KB body |
| 7 | Do not let empty stubs take memory slots | memsearch (lazy headings) | Weak spot 3 | Changes ADR-0099's retention behaviour, not its capture | Low | **Adopt.** Incomplete stubs do not count toward the entry cap, and only the newest one per branch is kept |
| 8 | Re-deliver context after compaction | i-have-adhd (`compact` matcher, marker check) | Weak spot 6 | `pre-compact.sh` runs on all three providers | Low | **Adopt.** Clear `.context-shown-<session>` in `pre-compact.sh` |
| 9 | Show a capped set, keep the rest reachable | i-have-adhd (rule 9) | Weak spot 8 | Fits the ADR-0048 budget: one line replaces the lowest-ranked pointer | Low | **Adopt.** A trailing "N more" line naming the `devteam memory search` or index grep to run |
| 10 | Language-neutral recall signals: paths, file basenames, backticked identifiers, ADR numbers, matched against ADR `Applies to` globs and keywords | memsearch (BM25 catches exact names that semantic search misses) | Weak spot 7 | Deterministic. Must keep the 150 ms target, so the `Applies to` map is cached in a machine-local dot file keyed by the index mtime | Medium | **Adapt.** Fixes most non-English misses without a model |
| 11 | Golden-set recall evals (English, Portuguese, identifier-only prompts) | i-have-adhd (scenario evals), memsearch (reranking evaluation) | Regression guard for recall precision and coverage | Offline pytest, no model call | Low | **Adopt** |
| 12 | Memory health in `devteam doctor` and its `--json` | memsearch (`.index-state.json`) | Weak spot 9 | Additive JSON fields | Low | **Adopt** |
| 13 | Promotion Guard compares against index keywords, not raw bodies | memsearch (BM25 term overlap) | Weak spot 5 | Reuses `recall.py` stems and scoring; reads only the two index files | Low | **Adopt** |
| 14 | Hybrid dense + BM25 search with RRF over Milvus | memsearch | Semantic recall across vocabularies | Violates "no heavy runtime deps by default": pymilvus, milvus-lite, an ONNX model of about 568M parameters, a watcher process. ADR-0048 already rejected embeddings for per-prompt recall | High | **Reject for core.** Possible later as an optional plugin (see 15) |
| 15 | memsearch as an optional plugin that indexes our markdown (summary, archive, wiki, ADRs) with its own capture turned off | memsearch | Semantic search for users who want it | The plugin manifest (ADR-0019, `install`, `requires`) fits. The derived index would be machine-local. It overlaps the Context Mode plugin, and its default Stop capture would create a second episodic layer | Medium | **Defer.** Only on user demand, and only with `plugins.<platform>.summarize.enabled=false` |
| 16 | Per-turn LLM summarization on Stop | memsearch | Automatic capture | A model call on every turn, network access, cost, and a duplicate of the session summary. ADR-0099 allows one bounded auxiliary call, for Codex remote-v2 only | High | **Reject** |
| 17 | LLM-maintained `PROJECT.md` / `USER.md` | memsearch | Durable project state | Conflicts with the Promotion Guard rule that promotion is never automatic, and duplicates `docs/project.md`, the wiki and `preferences.json` | Medium | **Reject** |
| 18 | Skill candidates distilled from repeated workflows, installed by a human | memsearch | Procedural memory | `devteam mine sessions` and `/devteam:rule` already cover candidate rules with a human gate | Medium | **Already have** a near equivalent. Skill-shaped candidates are out of scope |
| 19 | Content-hash chunk ids and a file watcher | memsearch | Incremental embedding cost | Only meaningful with an embedding index | — | **Reject** (not applicable without item 14) |
| 20 | The i-have-adhd output skill itself | i-have-adhd | Terser answers | Output style, not memory. `output-format` and `ai-writing-signs` already cover it | — | **Reject** for this plan |

---

## 4. Plan

## Plan — Memory write and retrieval hardening

### Context
The episodic memory layer costs a full-file read on every write, rotates only on compaction, has no
search, and lets empty compaction stubs push real entries out. Per-prompt recall forgets across
compaction and misses prompts written in other languages. Opportunity-table items 2, 4–13 address
this with stdlib code on the existing channels (item 3 was rejected at approval).

### Scope
**In scope:**
- A shared episodic-memory module and `devteam memory add|search|show|transcript|status` (`--json`), with mechanical rotation (deletion, as today), stub collapsing and a keyword-based Promotion Guard.
- Read-only search of a hand-kept `session-summary.archive.md` when it exists.
- Transcript anchors: entries carry `provider` and `session` id; `devteam memory transcript` resolves them on this machine for every provider.
- A one-line cold-start pointer through the hints channel; the Stop prompt pointing at the CLI writer.
- Recall: shown-set reset on compaction, language-neutral signals with `Applies to`, an overflow line, and a golden-set test.
- `devteam doctor` memory health, and the docs, skills, ADR and amendments that describe the new behaviour.
- All of `ALL_PROVIDERS` (claude, opencode, codex) for every provider-facing step. No provider is excluded.

**Out of scope:**
- Any embedding model, vector store or new runtime dependency (table items 14, 19).
- The memsearch plugin (item 15), recorded in the ADR as evaluated and deferred.
- Writing, rotating into or reformatting `session-summary.archive.md`; changing `upgrade.py` `ENTRY_RECORDS`.
- LLM capture or maintenance (items 16, 17); skill distillation (item 18).
- Rewriting existing summary entries. Existing entries are read as they are; old entries without an anchor stay without one.

### Approach
Move file handling for the session summary out of the model and into one python module used by
both the CLI and the hooks, so writing, ordering and rotation are deterministic and locked, while
the content stays model-written. Retrieval stays lexical and pull-based, as memsearch does for deep
recall and as ADR-0048 already decided for per-prompt recall; the hints channel carries the only new
push, a single pointer line. Transcript links follow memsearch's L3 layer but keep machine paths out
of portable memory: an entry stores the provider and session id, and the transcript is found at read
time from the provider's known location on the current machine. Every provider runs
`session-start.sh`, `pre-compact.sh`, `stop.sh` and the CLI, so parity comes from shared code rather
than per-provider wiring. The optional memsearch plugin was set aside: it brings a heavy runtime and
a second episodic layer, and the lexical fixes address recall first at much lower cost.

**Transcript location per provider** (all three are covered; none is excluded):

| Provider | Session id available to the hooks | Transcript on this machine | How `devteam memory transcript` reads it |
|---|---|---|---|
| claude | `session_id` in the Stop, SessionStart and PreCompact payloads | `transcript_path` in the same payloads; file `~/.claude/projects/<slug>/<session_id>.jsonl` (worktrees: `<slug>--worktrees-…`) | Finds the file by slug and session id (the `mining.py` `read_claude` location), parses the JSONL turns |
| codex | `session_id` in the hook payloads | `transcript_path` in the hook payloads (already used by `codex-compact-checkpoint.py`); rollout `${CODEX_HOME:-~/.codex}/sessions/**/rollout-*.jsonl`, whose first `session_meta` line carries the id | Finds the rollout by session id (the `read_codex` location), parses its turns |
| opencode | `session_id` in the payload the plugin sends to `stop.sh` (`session.idle`) and `session-start.sh` (`session.created`) | No transcript file: messages live in `opencode.db` (SQLite) under `${XDG_DATA_HOME:-~/.local/share}/opencode/` | Reads the `session` / `message` / `part` tables for that session id (the `read_opencode` location, read-only). The legacy JSON layout stays best-effort, as `mining.py` already marks it unverified |

### Steps
| # | Action | Files / Areas Affected | Complexity | Par. |
|---|---|---|---|---|
| 1 | Write the ADR "Episodic memory is written by the CLI, rotated mechanically, searched on demand and linked to transcripts" (records table items 1, 2, 4–7, 12, 13; item 3 rejected at approval; items 14, 16, 17 rejected; item 15 evaluated and deferred). Amend ADR-0048 (shown-set reset, language-neutral signals, overflow line) and ADR-0099 (stub collapsing; checkpoints carry the transcript anchor). Agent: software-architect. Providers: decision covers all three | `docs/development/adrs/0109-*.md`, ADR-0048, ADR-0099, `docs/development/adrs/README.md` | Medium | — |
| 2 | Episodic-memory module: parse `## YYYY-MM-DD` entries, insert by date, append agent sub-headings to the same day's entry, rotate by deleting per `session_summary_max_days` / `session_summary_max_entries` on every write, keep one incomplete stub per branch outside the cap, Promotion Guard scored against index keywords with `recall.py` stems. Entries carry an anchor comment `<!-- devteam-session: provider=<p> session=<id> -->` (no path). Read the archive read-only when present; never write it. Lock and atomic write per the store rule. `session-summary-checkpoint.py` delegates rotation to it and writes the anchor on checkpoints from its payload. Agent: backend-developer. Providers: provider-neutral python; checkpoint anchors come from each provider's existing payload | `scripts/lib/devteam/memory.py` (new), `scripts/hooks/lib/session-summary-checkpoint.py` | High | A |
| 3 | Recall: clear `.context-shown-<session>` in `pre-compact.sh`; add path, basename, backticked-identifier and ADR-number signals matched against keywords and a cached `Applies to` map (machine-local dot file, keyed by the ADR index mtime); add the "N more" overflow line inside the existing 5-line / 1,200-character budget. Keep the under-150 ms target. Agent: backend-developer. Providers: `pre-compact.sh` and `05-recall.sh` run on all three; opencode already captures the `[DEVTEAM:RECALL]` prefix | `scripts/hooks/pre-compact.sh`, `scripts/lib/recall.py`, `scripts/hooks/user-prompt-submit/05-recall.sh` | Medium | A |
| 4 | CLI subcommands, all with `--json`: `devteam memory add` (stdin JSON or flags; records the new entry id as a pending anchor in the machine-local state dir under a dot-prefixed name), `search <query>` (BM25 over the summary and the read-only archive; L1 rows: id, date, title, one-line snippet, source file), `show <id>` / `show --latest [--branch]` (L2 full entry), `transcript <id> [--turns N]` (L3: resolves the entry's anchor per the transcript table above, returns at most N turns, default 6, through `tasks.redact`, "not on this machine" when absent), `status`. Add the memory health block to `devteam doctor`. Agent: backend-developer. Providers: one CLI; the `transcript` resolver has one reader per provider in `ALL_PROVIDERS`, reusing the `mining.py` locations | `scripts/lib/devteam/cli.py`, `scripts/lib/devteam/memory.py`, `scripts/lib/devteam/mining.py` (shared locator, read-only), `scripts/lib/devteam/doctor.py` | High | B |
| 5 | Hooks: `session-start.sh` enqueues one `[DEVTEAM:HINT]` line with the newest complete entry on this branch (`Next` first, then title, about 200 characters, skipped when none exists); `01-session-summary.sh` tells the agent to run `devteam memory add`, with editing the file kept as the fallback when the CLI is missing, and stamps the session anchor (provider and `session_id` from its payload) on this checkout's pending entries that have none. Agent: backend-developer. Providers: claude and codex run both hooks natively with `session_id` in the payload; opencode runs them through `session.created` and `session.idle`, whose payloads carry `session_id` | `scripts/hooks/session-start.sh`, `scripts/hooks/stop/01-session-summary.sh` | Medium | B |
| 6 | Tests: module unit tests (ordering, same-day append, deletion rotation, archive never written, stub collapsing, guard precision, lock contention, anchor round trip); recall golden set (English, Portuguese and identifier-only prompts, shown-set reset after a simulated compact, overflow line); a per-provider fixture map iterating `ALL_PROVIDERS` for the session-start pointer, the pre-compact reset, the Stop anchor stamp and `memory transcript` (a claude JSONL, a codex rollout, an opencode SQLite fixture), failing when a provider has no case; opencode plugin capture of the new hint; `tests/test_json_contract.py` picks up the new subcommands. Agent: backend-test-specialist | `tests/test_memory.py`, `tests/test_recall_golden.py`, `tests/test_memory_provider_parity.py`, existing opencode plugin tests | Medium | C |
| 7 | Docs and skills: Context Loading Order step 4 uses the pointer and `devteam memory show --latest`; `session-summary-write-rules.md` covers the CLI writer, mechanical rotation, the read-only archive, anchors and a one-action `Next`; `CLAUDE.md` Session Summary Rule; `CLAUDE-md/cli.md` command table and `--json` shapes; `README.md` and `README.pt-BR.md` together; `CHANGELOG.md`; set this document's status. Agent: technical-writer | `skills/shared/project-context/SKILL.md`, `skills/shared/project-context/references/session-summary-write-rules.md`, `CLAUDE.md`, `CLAUDE-md/cli.md`, `README.md`, `README.pt-BR.md`, `CHANGELOG.md`, this file | Medium | C |
| 8 | Re-verify: `helpers/agent-lint.sh`, `helpers/size-limits.sh`, `helpers/orphan-skill-scan.sh`, `helpers/canonical-facts.py`, and scoped tests per `skills/shared/scoped-test-execution/SKILL.md` | — | Low | — |
| 9 | Scoped review per `CLAUDE.md` § Mandatory Scoped Review Before Done: `code-reviewer` (or `backend-reviewer` alone if it classifies the diff as backend-only), `security-specialist` (hooks and CLI touched; transcript reads; untrusted text in memory and hints), `software-architect` (canonical rules, provider-facing behaviour, ADRs), all in parallel; apply in-scope findings; at most one re-review | Diff since the approved baseline | Medium | — |

Complexity scale: Low = routine change | Medium = multiple touch points | High = architectural impact
Par. column: steps sharing the same letter (A, B, C) can be sent as simultaneous agent prompts in a single message after approval. Use "---" for steps that must wait for the previous one to complete.

### Risks & Dependencies
- **Risk:** the writer mis-parses a hand-edited summary and drops content. **Mitigation:** blocks that do not parse are kept verbatim in place; rotation deletes only whole dated blocks past the cutoff, after the Promotion Guard ran. A test runs against a copy of a real-shaped file with mixed agent and checkpoint entries.
- **Risk:** something writes to the hand-kept archive. **Mitigation:** the module opens it read-only; a test asserts its bytes and mtime are unchanged after add, rotate and search.
- **Risk:** transcript output leaks secrets or large tool output into the context. **Mitigation:** turns pass through `tasks.redact`, the turn count is capped, each turn is length-capped, and the text is framed as data. Transcripts are read, never copied into portable memory.
- **Risk:** the Stop hook stamps the wrong session onto an entry when two sessions write in the same checkout. **Mitigation:** pending anchors are keyed by checkout path; when more than one session could own an entry, no anchor is written (fail-open, the entry stays readable without L3).
- **Risk:** provider transcript formats change (opencode's SDK and storage are versioned). **Mitigation:** the readers skip what they cannot parse and report "transcript unreadable", as `mining.py` already does; the per-provider fixtures pin today's shapes.
- **Risk:** the recall changes break the 150 ms budget or add noise. **Mitigation:** the `Applies to` map is cached; identifier signals require an exact path or basename match; the golden set asserts both hits and non-hits.
- **Risk:** untrusted text from summaries reaches the model through the new hint. **Mitigation:** the same invisible-character stripping and data framing as ADR-0048's amendment; one line, length-capped.
- **Depends on:** step 1 before code; step 2 before steps 4 and 5; steps 3–5 before step 6.
- **Assumption:** all three providers run `session-start.sh`, `pre-compact.sh` and `stop.sh` with a `session_id` (verified in `opencode/plugin/dev-team-agents.ts`, which maps `session.created`, `experimental.session.compacting` and `session.idle`; codex payloads carry `transcript_path`, as `codex-compact-checkpoint.py` relies on).

### Definition of Done
- [x] Writing an entry through `devteam memory add` never reads the whole summary into the model context
- [x] Rotation runs on every write and still deletes; incomplete stubs no longer count toward the cap
- [x] `session-summary.archive.md` is searched when present and never written by any code path
- [x] `devteam memory search`, `show` and `transcript` return L1, L2 and L3 results with `--json`, and the JSON contract test passes
- [x] New entries and checkpoints carry a provider and session anchor with no machine path, and `devteam memory transcript` resolves it for claude, codex and opencode fixtures
- [x] A recall pointer delivered before a compaction can be delivered again after it, on all three providers
- [x] The golden set shows identifier-only and Portuguese prompts hitting their ADRs
- [x] `devteam doctor --json` reports memory health
- [x] Linters and scoped tests pass; README and README.pt-BR are in sync
- [x] Scoped review done, findings applied or listed
