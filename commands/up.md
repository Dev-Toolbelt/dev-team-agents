---
description: Start the project's local environment as its docs describe (Docker, native, …)
argument-hint: [docker|local] [service ...] | refresh | forget
---

Load `.dev-team-agents/skills/shared/current-context/SKILL.md` — the environment belongs to the active branch/worktree checkout. Load `.dev-team-agents/skills/shared/interaction-patterns/SKILL.md` and use `AskUserQuestion` for every question with a finite set of answers — never a plain-text prompt. Read `.dev-team-agents/resolved/preferences.json` → `language` (default `en`) and use it for every message and option label, except the texts § Remembered Approval keeps word for word.

**This command spawns no agent.** It starts long-lived processes, may need the in-app browser's `preview_start`, and asks the user before running anything — a subagent can do none of that and would hand back processes nobody tracks. Work in the main context.

> No Plan Gate: Step 3 prints the exact commands before anything runs, and its confirmation, or the one this machine remembered, is the guardrail.
> Runs on the current checkout as it is: the worktree decision cascade does not apply, and no worktree or branch is created. On a provider where this command runs as an agent (opencode), that agent's Plan Mode does not apply either — Step 3 replaces it.

Load `.dev-team-agents/skills/devops/local-environment/SKILL.md`. Every step below points into it; do not restate its rules.

---

## Step 1 — Find out how the project runs

`$ARGUMENTS` is `forget` → follow § Remembered Approval's Forget and end.

Follow § Catalog; it says when § Discovery Order runs (`refresh` in `$ARGUMENTS` forces it). `$ARGUMENTS` may name a mode (`docker`, `local` — as that section defines them) and/or a subset of services, validated there; when it names a mode, use it instead of asking. A mode the docs do not describe → say so and list the documented ones.

## Step 2 — Reuse, then pre-flight

Run § Reuse Before Starting for the requested services (compose stacks come from `devteam docker status` there). Every one already running for this checkout → skip to Step 5 and report them as reused. Otherwise run § Pre-flight for the missing ones only.

## Step 3 — Confirm

Follow § Remembered Approval and § Start, step 1. On an answer other than run → adapt or stop; nothing has been executed yet.

## Step 4 — Start and health-check

Follow § Start, steps 2–4, then record per § Catalog. A failed health check records nothing and ends the command with the redacted log excerpt and the command to rerun.

## Step 5 — Report

Print the § Report table and the `/devteam:down` line.

Then ask whichever of these apply in one question-tool call, in this order; where the tool takes one question per call, ask them back to back:

1. A web UI is up → offer to open it with the **Visual Check Gate**'s options and Browser Choice from the interaction-patterns skill loaded above. Here it is an open-the-running-app prompt: no screen changed, so its "Ask it when" trigger does not apply, and the environment was already reused or started in Steps 2–4 — the gate only opens the page, with no second start.
2. The command was inferred → the documentation question from § Report.

Arguments: $ARGUMENTS
