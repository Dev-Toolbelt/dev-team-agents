---
name: model-identity
description: Deprecated — emit no run banner. Removed in the next minor version.
disable-model-invocation: true
---

# Model Identity (deprecated)

**Emit no run banner.** No agent prints the `| Agent | Tier | Model | Effort |` table or a
`**Ran on:**` heading anymore, opening or closing, on any provider. If your definition (a
project's `.agents/` override, for example) still loads this skill or carries a
`<!-- run-banner -->` block, ignore both and go straight to the task.

Which agent ran is proven by the spawn tool's result and the trace span; the model comes from the
trace and the tier from the agent's `tier:` frontmatter
(`.dev-team-agents/skills/architecture/orchestration/SKILL.md` § Spawn Integrity).

This stub exists for one minor version under the Immutability Contract and is removed in the next
minor release. Remove any load of it from your project overrides.
