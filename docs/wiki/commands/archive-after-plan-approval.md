# Archive a Document Set Only After the Spawned Agent's Plan Is Approved

**Origin:** /devteam:learn consolidation, archive rule for content-map, seo-guide, layout and prototype | 2026-12-05
**Tags:** archived versions, -v<N>, spawn prompt, plan gate, plan rejected, content-map, docs-sync, archive before spawn

> Never archive a `-v<N>` set in the main conversation before a spawn: when the spawned agent's plan is rejected, the set is left moved, with nothing at the original names.

---

## What it is
Four commands regenerate a document set and keep the earlier set as `-v<N>` (`/devteam:content-map`, `/devteam:seo-guide`, `/devteam:layout`, `/devteam:prototype`). The archive rule is `skills/shared/docs-sync/SKILL.md` § Archived Versions. Its **When** row says the archive happens right before the first write to a member's path, after every check, plan approval included.

In these commands the write is done by a spawned agent, so the agent does the archiving.

## How it works
1. The command builds a spawn prompt for the agent that writes the set.
2. The agent produces its plan and waits for approval (the plan gate).
3. Only after approval does the agent archive the existing set, then write the new one.
4. The agent returns the archived paths, and the command reports them.

```text
main conversation: spawn prompt (no archive)
  -> agent: plan -> user approves -> archive set as -v<N> -> write new set
  -> agent returns archived paths
```

## Gotchas
- An earlier draft archived the set in the main conversation before the spawn. A rejected sub-agent plan then left the set as `-v<N>` with no files at the original names.
- The fix moved the archive into the spawn prompt. Do not move it back out.
- A future command author who archives before a spawn reintroduces the bug. The rule says the spawn prompt tells the agent to archive at the plan-approved point, so keep that instruction in the prompt.
- Nothing is overwritten or deleted by a rejected plan once the archive waits for approval.

## References
- `skills/shared/docs-sync/SKILL.md` § Archived Versions (When row)
- `commands/content-map.md`, `commands/seo-guide.md`, `commands/layout.md`, `commands/prototype.md`
