# Plan — Structured session checkpoint on every compact

**Status:** Implemented and validated on `codex/compact-session-summary` (2026-12-12).
Local commit, rebase onto main, merge and worktree removal were authorized after validation. No remote push is in scope.

### Context

The current compact hook records at most one summary per date and only when Git reports changes.
Every interactive compact should leave a concise six-field hand-off for the restored context
and the next session, across every provider in `ALL_PROVIDERS`.

### Scope

**In scope:**
- Structured `Objective`, `Stopped at`, `Files involved`, `What changed`, `Failures and why`, and
  `Next step` fields for every interactive compact.
- Per-session pending cycles, idempotent retry, concurrent writes and atomic persistence.
- Claude Code, opencode and Codex bindings, with provider limits stated rather than hidden.
- Legacy session-summary reading, retention, provider-parity tests and observable-behavior docs.

**Out of scope:**
- A new memory layer, a transcript archive or task-board/repair-ledger synthesis.
- Unattended workflow sessions, which keep ADR-0073's run-record contract.
- Commits, pushes or publication.

### Approach

Use the native compacting model to produce the semantic checkpoint while the conversation is still
available, then persist its bounded marked block after the provider restores the compacted session.
A Codex-only auxiliary call covers remote-v2 before native compaction using only bounded public
messages, a six-field JSON schema and no model tools; it passes validated text to the same writer.
A shared internal writer owns pending-cycle state, validation, locking, atomic prepend and legacy
retention. A field missing from an otherwise valid checkpoint becomes `Not recorded`; a missing or
invalid marked block is an incomplete occurrence and does not replace the last useful checkpoint.
The implementation never invents a failure cause or stores the full transcript. Claude Code and
Codex capture through `SessionStart(source=compact)`; Codex enqueues that source after compaction.
OpenCode captures best-effort from its supported `session.compacted` event and the SDK's
`client.session.messages` response.

### Steps

| # | Action | Files / Areas Affected | Complexity | Par. |
|---|---|---|---|---|
| 1 | Record the contract and provider limits in ADR-0099 | `docs/development/adrs/0099-*.md`, ADR index, this plan | High | --- |
| 2 | Implement the bounded writer, pending-cycle state, lock, atomic prepend and legacy-compatible entry format | `scripts/hooks/lib/session-summary-*`, shared data-dir/lock helpers | High | A |
| 3 | Run the writer from every provider's compact lifecycle, install the format rule, and add the approved one-shot, tool-free Codex public generator for remote-v2 | `scripts/hooks/{pre-compact,session-start}.sh`, `scripts/hooks/lib/codex-compact-checkpoint*`, provider installers/bindings, opencode plugin, instruction setup/template | High | A |
| 4 | Make startup/context loading prefer the newest checkpoint while preserving legacy entries | `skills/shared/project-context/SKILL.md`, its session-summary write rules | Medium | B |
| 5 | Add scoped lifecycle, retry, concurrency, malformed-output, legacy and `ALL_PROVIDERS` tests; update README/CLAUDE/provider docs and mirrors | `tests/`, `README*`, `CLAUDE*`, `docs/providers.md` | Medium | B |
| 6 | Run the repository's mandatory scoped review and apply in-scope findings, then re-run targeted verification | approved diff only | Medium | --- |

### Risks & Dependencies
- **Provider control differs:** no implementation assumes exit 2 blocks all providers.
- **Model shape may drift:** the writer validates the marked block and records an incomplete
  occurrence instead of guessing; startup reports it and keeps the last complete same-branch
  checkpoint as the useful hand-off.
- **opencode is best-effort:** event delivery and SDK message shape are versioned, so a missing or
  malformed marked block is recorded as incomplete rather than guessed.
- **Codex remote-v2 needs an extra call:** the approved generator adds one bounded model call and
  may fail because the CLI, current model, auth or safe capability isolation is unavailable. It
  fails open, reports the failure and preserves the latest complete same-branch checkpoint.
- **Shared portable file:** a local lock plus atomic replace prevents two local sessions losing each
  other's checkpoint; the global store has no cross-machine synchronization guarantee.
- **Dependency:** provider payloads must expose a stable session id; the current Claude/Codex hooks
  and opencode plugin input do.

### Definition of Done
- [x] Every attended compact prepares and settles one checkpoint without a Git/date gate.
- [x] Complete checkpoints have six concise evidence-based fields; missing facts say `Not recorded`.
- [x] An incomplete occurrence is visible but never hides the last complete checkpoint for the
      current branch or silently substitutes another branch/session.
- [x] A retry upserts one cycle; a later compact and a concurrent session each keep their own entry.
- [x] Legacy summaries remain readable and rotation limits still hold.
- [x] Provider-parity tests cover every value in `ALL_PROVIDERS`; Codex remote-v2 covers successful
      auxiliary generation plus explicit fail-open behavior without decrypting native content.
- [x] Codex auxiliary tests prove public-message filtering, redaction and bounds; exact no-tool/
      no-hook/no-MCP CLI isolation; recursion guard; timeout/invalid-schema failure; and one-call/no-retry behavior.
- [x] Scoped tests, required lints and the mandatory review pass.
- [x] README.md, README.pt-BR.md, CLAUDE.md and provider/hook documentation agree on the additional
      Codex call, its isolation, and honest incomplete fallback.

Integration note: renumbered to ADR-0099 because `main` already uses ADR-0098 for machine identity.

### Validation record — 2026-12-12

- QA: 74 Python tests covering the auxiliary generator, writer and hook dispatchers;
  103 provider installation/migration tests; 52 OpenCode plugin tests passed.
- Final targeted regressions: native all-unknown fields remain incomplete; the managed
  60-second hook budget preserves separate user hooks and remains idempotent.
- Real Codex 0.170 synthetic smoke: the current-model auxiliary generation persisted all
  six fields in the prepared cycle in 8 seconds, with tools, hooks, MCP and web disabled.
- Agent lint, size limits, canonical facts, orphan-skill scan, Python compilation, Bash
  syntax and diff whitespace checks passed. CLAUDE.md remains below its hard size limit.
- Code, architecture, security and QA reviews ran. Findings were applied, including
  safe instruction migration, bounded native capture, storage/retention corrections,
  durable auxiliary acknowledgment, visible fail-open diagnostics, bounded output reads
  and explicit disabling of the request-user-input tool.
- The no-Python installer symlink fallback and final native all-unknown guard were
  verified with targeted regressions by the main agent after review fixes.

Model generation and provider event delivery remain best-effort: failures are explicit and
preserve the latest complete checkpoint for the current branch. Live validation used a
synthetic Codex conversation; Claude and OpenCode lifecycle coverage used fixtures.
