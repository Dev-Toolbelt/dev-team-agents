# Smallest Complete Change

**Off by default on every provider.** It applies only in a project whose instruction file carries the line below, and then only to agents that write or change code (`backend-developer`, `frontend-developer`, `mobile-developer`, `backend-test-specialist`, `frontend-test-specialist`). It is not shipped on by default until its benchmark is approved.

To switch it on for one provider, add this line to the instruction file that provider reads (`CLAUDE.md` for Claude Code, `AGENTS.md` for opencode and Codex). Remove it to switch it off:

```markdown
Agents that write or change code follow `.dev-team-agents/skills/shared/reuse-guidelines/references/smallest-complete-change.md`.
```

## The Ladder

The goal is the simplest solution that fully meets the requirements, including the error handling and edge cases that the requirements or the project's standards call for. When fewer lines and correct behavior conflict, correct behavior wins.

1. **Scope first.** Before writing anything, list every caller, test and fixture the change must reach. A change that misses one is incomplete, however small.
2. Then take the first rung that does the job, in this order:
   - nothing: leave out what nobody asked for, and say so in one line
   - code that already exists in this codebase, including the rules in `docs/development/reuse-guidelines.md`
   - the language's standard library or the platform, unless the project has its own version
   - a dependency the project already installs
   - a one-line expression a reader understands at a glance
   - the least new code that covers the scope, and nothing beyond it

## Fixing a Bug

Find every caller of the faulty code before editing. Fix the root cause once, where it lives, and leave no caller-side workaround behind. If a caller depends on the faulty behavior, report it instead of patching around it.

## Never Cut

The ladder shrinks new code, never these:

- acceptance criteria, spec scenarios and anything the user asked for
- the edge cases that the requirements or the project's standards call for
- security checks: input validation at trust boundaries, authorization, secret handling
- error handling at external boundaries, and any that prevents data loss
- accessibility
- the project's architecture, layers and code standards
- the tests the project's test gate requires, and the tests that cover the fixed bug
- review checklists and reuse-registry rules
