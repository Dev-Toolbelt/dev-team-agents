# Agent Memory System (detail)

> Companion to [`CLAUDE.md`](../CLAUDE.md) § Agent Memory System. The text below is moved verbatim from the root file; `CLAUDE.md` keeps the rule summary and the links here.

Interactive compaction is a separate per-event checkpoint. It is independent of Git state and
date, and uses the six-field native block (`Objective`, `Stopped at`, `Files involved`, `What
changed`, `Failures and why`, `Next step`). The pre-compact hook prepares a pending cycle; the
provider continuation persists it after compaction. Retries are idempotent and concurrent sessions
are locked. An invalid block is recorded as incomplete and the next context load uses the newest
complete checkpoint from the current branch only. Unattended workflow sessions remain exempt.
Codex remote-v2 first attempts one bounded auxiliary Codex generation from redacted public messages,
with tools, hooks, MCP servers and web search disabled. The extra call fails open; an unavailable or
invalid result falls back to native capture and may remain incomplete rather than claiming success.

**At the end of any session where files were created or modified**, record it with `devteam memory add` (JSON on stdin: `title` required, plus `done`, `decisions`, `next`, optional `agent`). The CLI adds the date and branch; the `Stop` hook adds the session anchor. Fallback: edit the file at `.dev-team-agents/memory-dir` per `skills/shared/project-context/references/session-summary-write-rules.md`. Entry format:


- One entry per session per task; append to the same entry if continuing the same task the same day
- **Always write in English** — even if the conversation with the user is in another language
- This file is read at agent startup via `skills/shared/project-context/SKILL.md`
- The `Stop` dispatcher (`scripts/hooks/stop.sh`) runs `scripts/hooks/stop/01-session-summary.sh`, which detects when this is missing and prompts you. An unattended workflow session (`DEVTEAM_UNATTENDED_RUN=1`, ADR-0073) is the exception: there the dispatcher runs only its `00-` bookkeeping tier and never blocks, and `pre-compact.sh` does not wait for a summary
- **A push is also a finalization signal, not only session end.** `/devteam:push`, and the push that `/devteam:pr` triggers via `gh pr create`, run the same detection the `Stop` hook uses (dirty working tree, staged changes, or a commit made today — see `scripts/hooks/lib/session-summary-detect.sh`) right after the push succeeds, and write today's entry then if it is missing, instead of waiting for the session to end.

**Multi-agent sessions**: when multiple agents work in the same session, each agent **appends** its contribution to today's entry — never overwrites. Use the agent name as a sub-heading:

```
## YYYY-MM-DD HH:MM:SS | [task title]
### backend-developer
**Done**: ...

**Decisions**: ...

**Next**: ...

### frontend-developer
**Done**: ...

**Decisions**: ...

**Next**: ...

---
```

If no entry exists for today yet, create one with the agent name as the first sub-heading.

**Rotation**: runs on the next write through the memory module (a CLI write or a compaction checkpoint) and deletes past the limits. A hand edit runs no code, so on the fallback path (CLI unavailable) trim entries beyond the cap by hand per `skills/shared/project-context/references/session-summary-write-rules.md`. Incomplete compaction stubs sit outside the cap.

**Automated gap detection.** `scripts/hooks/stop/03e-adr-gap-check.sh` is a heuristic, non-blocking safety net for this rule: it warns when a session touched a dependency manifest, a schema migration, or a provider config file but added no new file under `docs/development/adrs/`. It never decides whether an ADR is actually warranted — that judgment stays with the triggers above — it only prevents the signal from being silently missed. It warns **once per distinct set of signals** (signature kept as `.adr-gap-warned` in the machine-local state dir): a Stop exit 2 makes Claude Code continue the turn, so a warning nothing in the turn can clear would otherwise repeat after every reply.

**Governed-path reminder.** `scripts/hooks/stop/03h-adr-scope-check.sh` covers the opposite gap: an Accepted ADR may list the paths it governs in an `**Applies to:**` header line (`skills/shared/adr/SKILL.md` § Applies To), and a session that touches one of them without touching the ADR is told once to re-read it (ADR-0039). Add the line when you write an ADR that constrains specific files.

### Learn Trigger Rule

`/devteam:learn` should not be treated as an end-of-session-only command — any point where work is about to leave the current session's context is a finalization signal worth checking. The canonical nudge implementation is `commands/merge.md` § Step 4 (checks `.dev-team-agents/.learn-last-run` against current `HEAD`, asks via `AskUserQuestion`; on Yes it runs the learn flow inline — see that step). The following commands carry the same check at their own closing point — patch all of them together if the mechanism ever changes:

| Command | Finalization point |
|---------|--------------------|
| `/devteam:merge` | Just before merging the working branch into the target, so learn commits ride into it (canonical implementation) |
| `/devteam:pr` | After `gh pr create` succeeds |
| `/devteam:refactor` | Session close, alongside the session-summary step |
| `/devteam:audit` | After the report is written, even on **Report only** |
| `/devteam:sprint` | Sprint close (Step 6), from the integration worktree, before the PR hand-off |

Not every finalization point has a mechanical nudge — some triggers (recurring findings across sessions, a bug that took many iterations to isolate, a first-time integration with an external service) are real signals but have no persistent cross-session store to detect them from today. Do not invent one ad hoc inside a single command; that is a harness-level feature, not a per-command patch.
### Correction Pattern Rule

When the user corrects the same agent behavior **2 or more times in the same session** — pushing back on the same workflow choice, format, or default — that is a standing preference, not a one-off note for that task. Do not just comply silently a second time. Before continuing:

1. State the pattern you noticed in one sentence ("You've asked twice this session not to spawn a worktree — want this to be the default going forward?").
2. Check whether it maps to an existing field in `preferences.json` (see `skills/shared/user-preferences/SKILL.md` § Schema and Defaults) — most behavioral preferences already have one (`worktree_active`, `worktree_commit_action`, `qa_browser`, `language`, etc.).
3. Ask via `AskUserQuestion` whether to persist it. **Never write to `preferences.json` without this confirmation** — a correction scoped to the current task is not consent to change a standing default.
4. If confirmed, update the field and confirm the new value back to the user.

If the correction does not map to any existing field, do not invent a new preferences.json key on the spot — say so, and suggest the user phrase it as an explicit instruction for this session instead.

This rule does not replace the Session Summary Rule above — a corrected preference is still worth a line in **Decisions** if it shaped the session's work, even after being persisted to `preferences.json`.
### Stop Hook (Automated Enforcement)

`install.sh` registers `scripts/hooks/stop.sh` as the `Stop` dispatcher in `.claude/settings.json`, running every sub-script in `scripts/hooks/stop/` in order — including `01-session-summary.sh`, which detects missing session-summary entries and prompts for one. No manual setup is required.

→ See [`CLAUDE-md/hooks.md`](hooks.md) for the Stop and PreToolUse sub-script conventions, the Session Start Banner echo rule, and the full hook files map.
