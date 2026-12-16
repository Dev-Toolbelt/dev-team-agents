# Push and CI Monitoring

> Companion to [`CLAUDE.md`](../CLAUDE.md) § Push & CI Monitoring Rule. The text below is moved verbatim from the root file; `CLAUDE.md` keeps the rule summary and the links here.

## Push & CI Monitoring Rule

Before any push or merge the user asks for — by command or in plain language — run the **Dirty-Tree Pre-flight** (`skills/shared/git-workflow/SKILL.md`): uncommitted changes go through the `/devteam:commit` flow automatically, then the push or merge runs.

When the user **explicitly asks to push** (a commit alone does not count) — including via `/devteam:push` — and the GitHub CLI is configured (`gh auth status` succeeds):

1. **Load `skills/shared/github-actions/SKILL.md`** and follow it.
2. If the repo has workflow files (`.github/workflows/*`, cached in `preferences.json` as `ci_cd_detected`), **ask the user first** with a dynamic quiz (`AskUserQuestion`): watch CI and auto-fix (recommended), push only, or other. Only proceed to watching if they opt in.
3. If watching, watch the triggered run and, on failure, run the capped **diagnose → fix → re-push** loop (max 3 attempts), reporting a **one-line summary** to the user each cycle.
4. Stop and hand back to the user when the run is green, the 3-attempt cap is reached, or the failure is not auto-fixable (missing secret, infra, required approval). Never disable/skip a workflow or weaken a test to force green.

If `gh` is not configured or there are no workflow files, push normally and skip both the quiz and the monitoring loop. The same quiz gates the push that happens when opening a PR via `/devteam:pr`.
