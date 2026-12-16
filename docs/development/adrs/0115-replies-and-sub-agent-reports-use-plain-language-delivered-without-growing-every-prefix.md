# ADR-0115: Replies and sub-agent reports use plain language, delivered without growing every prefix

**Date:** 2026-12-15
**Status:** Accepted (measurement pending: benchmark arm 1b)
**Deciders:** dev-team-agents maintainers
**Relates to:** [ADR-0065](0065-routing-block-marker-bumps-upgrade-unedited-installed-sections-through-the-health-check.md) (routing marker), [ADR-0110](0110-approval-gates-end-a-sub-agent-and-the-main-session-owns-implementation-spawns.md) (Fixed tail)
**Applies to:** `skills/shared/plain-language/SKILL.md`, `skills/shared/project-context/SKILL.md`, `skills/shared/auto-routing/SKILL.md`, `skills/architecture/orchestration/SKILL.md`, `commands/*.md`

## Context

The user asked for replies that are easier to read and cost fewer output tokens. Sub-agent output
is about $25/day at list prices, and an unknown share of it (estimated 30-50%) is prose. The idea
comes from the MIT-licensed `artemnovitckii/content-skills` (`dumbify`), read on 2026-12-15. No
text was copied. That source targets social-media readers with a 6th-8th grade goal; this project's
readers are engineers, and its replies carry mandatory formats that must not shrink.

## Decision

1. **One home.** `skills/shared/plain-language/SKILL.md` (61 lines) holds the rule: common words,
   one idea per sentence, concrete over abstract, active voice when the actor matters, no filler.
   It adds a technical-audience rule (identifiers, paths, commands, error text and the user's own
   terms stay exact; no grade target), an output budget (answer first, no restated request, no
   narration of visible steps, no closing recap), the exemptions, and an audit checklist for prose
   reviewers. It is hidden from the listing and loaded by path (ADR-0111).
2. **Exemptions.** Findings tables and `review-result` markers, the Delivery Confirmation Heading,
   verbatim passthroughs and the `[DEVTEAM:SESSION_BANNER]` echo, plan-template sections,
   `## Open Decisions`, code, diffs and quoted errors are never shortened. Facts and caveats are
   never dropped.
3. **Delivery without a new per-prefix block:**

   | Surface | Delivery |
   |---|---|
   | Main session, every provider | One line in the `## dev-team-agents` routing section (`CLAUDE.md` for Claude Code, `AGENTS.md` for opencode and Codex); marker `devteam:routing` v6 to v7, upgraded by the health check per ADR-0065 |
   | Every agent | A short core in `project-context` § Prose a Person Reads, already a mandatory load and already the pointer to `ai-writing-signs` |
   | Sub-agent reports | The Fixed tail's closing sentence, and every command that copies it, says "a plain, concise report" |
   | Prose reviewers, `technical-writer` | Load the full skill by path |

4. **Composition.** `ai-writing-signs` stays the list of what never appears; this rule covers how
   readable prose is written. `output-format` and `comments-policy` are unchanged. The rule applies
   in the user's chosen language; documents stay English.

## Measurement (pending)

Arm 1b compares the arm 1 core with arm 1 plus this change on Claude Code, 8 tasks x 2 runs,
alternating. Pass: output tokens per task lower, mandatory-format compliance 100%, seeded-defect
recall equal, completeness judge not lower, rework not higher. Arm 0's stored transcripts are
re-scored with the new prose metrics at no cost. **No result is recorded yet.** This ADR is amended
with the arm 1b result; on a fail, the rule is reworded once and re-run, or reverted, at the user's
choice.

## Consequences

**Positive:** estimated +$0.75-3/day from shorter prose output, plus main-session output outside
that figure; replies that read in one pass.

**Negative:** about 0.1K more input tokens per span (estimated -$0.07/day).

**Risks:** shorter prose drops a fact, a caller or a finding. Mitigation: the rule shortens words
and order, never facts or mandatory formats; arm 1b checks recall, completeness and format
compliance.

## Alternatives Considered

| Alternative | Why rejected |
|---|---|
| A section in `ai-writing-signs` | Mixes "never produce" with "how to write" |
| A section in `output-format` | That skill owns structure, not wording |
| A new always-loaded block in every instruction file | Grows every prefix; the routing line and `project-context` already reach every surface |
| Land it before arm 1 | Arm 1 could no longer attribute output savings to A+B+D |
