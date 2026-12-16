# Session Summary — Write Rules

## Writer Order

1. **CLI first:** `devteam memory add` reads JSON on stdin (`title` required; `done`, `decisions`, `next`, optional `agent`) or takes equivalent flags. It refuses outside a bound project, sets the date and records the branch. The `Stop` hook adds the session anchor.
2. **File edit as fallback** when the CLI is unavailable. Insert the new entry at the top of the file at `.dev-team-agents/memory-dir`.
3. **Anchors** (`<!-- devteam-session: provider=<p> session=<id> [branch=<token>] -->`) are added by hooks, never by hand. The `Stop` hook stamps a pending entry from its payload. A pending entry not stamped within 6 hours expires without an anchor. Inside that window, two sessions running concurrently in one checkout can attribute an entry to whichever session's `Stop` fires first; this is a known limitation.
4. **`**Next**`** names one concrete action.
5. **Archive:** `session-summary.archive.md` is user-kept and read-only. No code path writes it, and `devteam memory search` reads it when present.

## Multi-Agent Sessions

When multiple agents work in the same session, each agent **appends** its contribution to today's entry — never overwrites. Use the agent name as a sub-heading:

```markdown
## YYYY-MM-DD | [task title]
### backend-developer
**Done**: ...
**Decisions**: ...
**Next**: ...
### frontend-developer
**Done**: ...
```

If no entry exists for today, create one with the agent name as the first sub-heading.

## Rotation Policy

Rotation runs inside the memory module on the next write through it (a CLI write or a compaction checkpoint). A hand edit runs no code. On the fallback path (CLI unavailable), trim by hand after the edit, using the steps below. Incomplete compaction stubs do not count toward the cap, and the newest stub per branch is kept. Limits come from `.dev-team-agents/resolved/preferences.json` (fall back to `.dev-team-agents/user-data/preferences.json`):
- `session_summary_max_days` (default: 30) — remove entries older than this many days
- `session_summary_max_entries` (default: 30) — keep at most this many entries total

To trim: identify the cutoff date (`date -v-${MAX_DAYS}d +%Y-%m-%d` on macOS, `date -d "${MAX_DAYS} days ago" +%Y-%m-%d` on Linux), then remove all `## YYYY-MM-DD` blocks with a date before the cutoff. If the remaining count still exceeds `session_summary_max_entries`, remove the oldest entries until within the limit.

### Promotion Guard — check before trimming

Trimming is the one place in the memory layer where knowledge is destroyed by design, and it is the correct design: episodic memory is supposed to decay. What must not decay is the durable knowledge that was only ever recorded there.

Before removing any block, scan the blocks about to go for a non-empty `**Decisions**:` line. For each one, check whether that decision already exists in a durable artifact:

```bash
grep -ril "<distinctive term from the decision>" docs/development/adrs/ docs/wiki/ 2>/dev/null
```

For compact checkpoints, treat a non-empty `**What changed**:` line as a decision candidate too. If nothing matches, the helper emits one bounded, redacted warning before trimming:

> ⚠️ Expiring session entries contain decisions not found in any ADR or wiki entry:
> - YYYY-MM-DD — [decision, one line]
>
> Run `/devteam:learn` to promote them, or confirm they can be dropped.

Then proceed with the trim. **The guard reports; it does not block, and it does not promote on its own** — an automatic promotion would fill the wiki with entries nobody chose to keep, which is the failure mode the "not derivable from code" test exists to prevent.

Entries whose `**Decisions**:` line is empty or absent are trimmed silently — there is nothing to lose.
