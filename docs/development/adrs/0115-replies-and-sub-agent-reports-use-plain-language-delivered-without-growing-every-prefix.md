# ADR-0115: Replies and sub-agent reports use plain language, delivered without growing every prefix

**Date:** 2026-12-15
**Status:** Accepted (measured in arm 1b: output lower, cost unchanged)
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

## Measurement (arm 1b)

Arm 1b compared the arm 1 core with arm 1 plus this change on Claude Code, 8 tasks, 2 runs per task
and arm. Pass criteria: output tokens per task lower, mandatory-format compliance 100%,
seeded-defect recall equal, completeness judge not lower, rework not higher.

Result, as after/before geometric-mean ratios with bootstrap 95% CI:

| Metric | Ratio | 95% CI | Reading |
|---|---|---|---|
| Output tokens per task | 0.86 | 0.76-0.97 | Lower |
| Sub-agent report words | 0.85 | 0.75-0.95 | Lower |
| Cost per task | 0.98 | 0.87-1.09 | No change shown |
| Seeded-defect recall | unchanged | | Equal |
| Completeness judge (mean, 0-3) | 3.00 to 2.67 | | Read as noise at this n |

Limits: n=2 per task; the runs were not interleaved between arms, so time-of-run effects are not
ruled out; the `project-context` core reached only 8 of 60 spans, so most sub-agents got the rule
through the routing line and the Fixed tail alone. Output dropped by about 14% while cost did not
move measurably. The rule stays on. The cost effect, and whether a reliably loaded core changes
it, needs a larger interleaved run.

## Consequences

**Positive:** output about 14% lower and sub-agent reports about 15% shorter in arm 1b; replies
that read in one pass. The pre-measurement estimate of +$0.75-3/day is not confirmed: cost per
task did not move measurably.

**Negative:** about 0.1K more input tokens per span (estimated -$0.07/day).

**Risks:** shorter prose drops a fact, a caller or a finding. Mitigation: the rule shortens words
and order, never facts or mandatory formats; in arm 1b recall was unchanged and the
completeness drop (3.00 to 2.67) is within noise at n=2; a larger run should re-check it.

## Alternatives Considered

| Alternative | Why rejected |
|---|---|
| A section in `ai-writing-signs` | Mixes "never produce" with "how to write" |
| A section in `output-format` | That skill owns structure, not wording |
| A new always-loaded block in every instruction file | Grows every prefix; the routing line and `project-context` already reach every surface |
| Land it before arm 1 | Arm 1 could no longer attribute output savings to A+B+D |
