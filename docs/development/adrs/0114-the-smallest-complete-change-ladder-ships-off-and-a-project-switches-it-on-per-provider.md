# ADR-0114: The smallest-complete-change ladder ships off and a project switches it on per provider with one instruction-file line

**Date:** 2026-12-15
**Status:** Accepted
**Amended 2026-12-30:** the reference file holds the current rungs and never-cut list; the default stays off.
**Deciders:** dev-team-agents maintainers
**Applies to:** `skills/shared/reuse-guidelines/SKILL.md`, `skills/shared/reuse-guidelines/references/smallest-complete-change.md`, `tests/test_change_ladder_default.py`

## Context

The cost plan for sub-agents included a rule for implementing agents on how much new code a change
needs, adapted from the MIT-licensed `dietrichgebert/ponytail` project and written in our own
words. Its published claims are -26% cost and -45% output tokens on Opus 5.5, and 26-39% higher
cost on OpenAI reasoning models. Neither was re-run here. The plan was to measure it per provider
(benchmark arm 2) and let the render engine set a per-provider default from the result. The user
limited the benchmark to A+B+D and has not approved arm 2.

## Decision

1. **Text.** The ladder lives in one place,
   `skills/shared/reuse-guidelines/references/smallest-complete-change.md`: scope first (every
   caller, test and fixture the change must reach), then the first rung that does the job (existing
   code and the reuse registry, the standard library or platform, an installed dependency, a
   one-line expression, the least new code), a bug-fix rule (find every caller, fix the root cause
   once) and a never-cut list matching the plan's off-limits list (acceptance criteria, security
   rules, review checklists, test gates, reuse-registry rules). `reuse-guidelines` carries a
   four-line pointer section and nothing else.
2. **Off on every provider.** Nothing devteam renders, binds or writes enables it.
3. **Switched on by the project, per provider,** with one line in the instruction file that
   provider reads (`CLAUDE.md` for Claude Code, `AGENTS.md` for opencode and Codex) that names the
   reference file. Removing the line switches it off. It applies only to agents that write or
   change code (`backend-developer`, `frontend-developer`, `mobile-developer`,
   `backend-test-specialist`, `frontend-test-specialist`).
4. A test iterating `ALL_PROVIDERS` checks that no rendered or bound file carries the switch line.

### Deviation from the approved plan

Step 16 planned a **render-time per-provider default** in `scripts/render-provider.sh`, set from
arm 2. This ADR ships **no render default and no render change**: with arm 2 not approved there is
no measurement to set a default from, and a render switch that is off everywhere adds code that
does nothing. The user-visible difference: switching the ladder on is a line the project owner adds
by hand, not a devteam setting.

The plan also named one-line pointers to the ladder in `backend-developer`, `frontend-developer`,
`mobile-developer`, `backend-test-specialist` and `frontend-test-specialist`. **They were not
added.** With the ladder off, a pointer in every agent body would cost tokens on every span for a
rule that does not apply. The switch line names the reference file directly, so an enabled project
reaches it without them. If arm 2 runs and supports a provider default, a new ADR records it
and adds the render or bind write.

## Consequences

**Positive:** no unmeasured change in agent behavior on any provider; the text is ready to measure.

**Negative:** projects that want it must find and add the line themselves.

**Risks:** an enabled ladder makes agents skip a caller or a test. Mitigation: scope is the first
rung, the never-cut list, and the test gates stay authoritative.

## Alternatives Considered

| Alternative | Why rejected |
|---|---|
| Ship it on for Claude Code from the external claim | Not re-run here, and the claim was for a run with Bash disabled and no `CLAUDE.md` |
| A `preferences.json` key | A new consent-like default for an unmeasured feature; a line is reversible and visible |
| Render-time per-provider default now | Nothing to set it from until arm 2 runs |
| Install the external project as a plugin | Brings its own persona and conflicts with `comments-policy` and the test gates |
