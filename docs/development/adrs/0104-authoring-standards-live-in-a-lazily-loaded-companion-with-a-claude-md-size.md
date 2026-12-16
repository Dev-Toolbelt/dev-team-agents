# ADR-0104: Authoring standards live in a lazily loaded companion with a CLAUDE.md size ratchet

**Date:** 2026-12-14
**Status:** Accepted; amended by ADR-0112 (size ratchet)
**Deciders:** dev-team-agents maintainers
**Applies to:** `CLAUDE.md`, `AGENTS.md`, `CLAUDE-md/authoring-standards.md`, `CLAUDE-md/commands.md`, `helpers/size-limits.sh`, `helpers/orphan-skill-scan.sh`

## Context

`AGENTS.md` requires the contributor rules in `CLAUDE.md` to be read in full before any task. The
file had grown to 81,271 bytes / 672 lines (about 20,300 tokens at `bytes/4`), 31% above the "about
62 KB" figure still written in `AGENTS.md` itself. The cost is not uniform across providers: Claude
Code injects the file into a cached prefix, while opencode and Codex load it as a tool read that stays
in the conversation until compaction. Either way, a single contributor-only block —
`## Authoring Standards`, 43,537 bytes / 53.6% of the file — was being charged to every task.

Inside that block, the Canonical Rule Homes table alone is 24,859 bytes and the Agents section
10,340 bytes. None of it applies to a task that does not edit `agents/`, `skills/`, `commands/`,
`templates/` or `scripts/`. The repository already had a working lazy-load mechanism: eight
`CLAUDE-md/` companions with `→ See` pointers, totalling 295,427 bytes, none of which is opened
without a matching task. The defect was that the always-loaded summary above that layer had become
the expensive part.

`helpers/size-limits.sh` already checked `CLAUDE.md` length (warn 600, fail 700 lines); 672 lines
was already past the advisory threshold and 28 lines from a blocking failure. That existing check is
the natural place for a ratchet — no new CI job is needed.

## Decision

Move the detail of `## Authoring Standards` into `CLAUDE-md/authoring-standards.md` and leave in
`CLAUDE.md` only the invariants, a 6–8 line digest and the load trigger. Load the companion in full
when the task edits `agents/`, `skills/`, `commands/`, `templates/` or `scripts/`; never restate its
rules in `CLAUDE.md`, an agent, a command or a skill.

Keep two subsections inline because executable consumers read them from `CLAUDE.md`:
`#### User-Invocable Skills` and `#### User-Invocable Commands`. `helpers/orphan-skill-scan.sh`
parses those tables with an `awk` window that must end at the next `## ` or `### ` heading; the
terminator is widened accordingly now that `### Templates` moved out. The move also removes an
earlier stray mention of "User-Invocable Skills" from the Canonical Rule Homes table, which had
made the scan start 96 lines too early.

Recalibrate the existing ratchet to warn at 520 and fail at 560 lines (baseline after extraction:
497 lines / 41,425 bytes). Correct `AGENTS.md` to say 41 KB and to describe the two layers of
reading: `CLAUDE.md` in full, companions by trigger. `skills/shared/project-context/SKILL.md` is
unchanged — its "always in full" rule concerns the small instruction file of an installed project,
not this repository's companions.

## Consequences

### Positive

- The always-loaded file drops from 81,271 to 41,425 bytes and from 672 to 497 lines: a 49% cut in
  the per-session cost on every provider.
- One source of truth is preserved: content is moved, never copied, and the pointer form is the one
  already used eight times in `CLAUDE.md`.
- The companion ships automatically because `CLAUDE-md` is an `OPTIONAL_TREES` entry in
  `scripts/lib/devteam/versions.py`; no packaging change is required.
- The stale size claim in `AGENTS.md` is corrected, and the orphan scan's start point is fixed as a
  side effect.

### Negative

- Contributors must know to open `CLAUDE-md/authoring-standards.md` for framework edits; the rule
  is enforced by instruction, not by a tool call.
- The ratchet counts lines, not tokens. A future compaction of prose into longer lines could raise
  bytes without tripping it; the measured byte figure is recorded here and in the script comment.
- Only ~60 lines of headroom remain before the fail threshold, and installer-appended plugin blocks
  also count toward it.

### Neutral

- `README.md` and `README.pt-BR.md` are unchanged: this is contributor documentation, not an
  observable behavior change.
- Prompt caching still reduces the repeated cost of the remaining prefix on Claude Code; it does not
  change the size of the tool read on delegated providers.

## Alternatives Considered

| Alternative | Why rejected |
|-------------|-------------|
| Turn all of `CLAUDE.md` into a pointer file with a full section index | Saves more tokens, but moves every section and every lint anchor at once — high blast radius for a problem concentrated in one block. Left as the next step if the file regrows. |
| Add a short executive summary at the top | Saves nothing while the "read in full" rule holds; it only makes the file larger. |
| Generate a compact `AGENTS.md` from templates | Adds a generated artifact and a drift check; the existing file is only 2.8 KB and already carries the trigger. |
| Rely on explicit prompt caching alone | Reduces cost and latency but not the context window or the tool-read pressure that drives compaction. |
| Keep the file unchanged | Charges ~20k tokens of contributor-only rules to every task and leaves the stale 62 KB claim in place. |
