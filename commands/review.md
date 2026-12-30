---
description: Review code before merge
argument-hint: [branch|PR link|path] [scope]
---

Load `.dev-team-agents/skills/shared/current-context/SKILL.md` and restrict all work to the active branch/worktree scope unless $ARGUMENTS requests broader. Load `.dev-team-agents/skills/shared/interaction-patterns/SKILL.md` and use `AskUserQuestion` for every question with a finite set of answers — never a plain-text prompt.

**Agent base path:** `.claude/agents/dev-team/` — the agents named below all live there, one file per agent name; spawn each by name with the Task tool.

---

## Step 0 — Resolve review target

If `$ARGUMENTS` already names a target (a branch, a PR link/number, a path, or a free-text scope), use it and skip this step.

If `$ARGUMENTS` is **empty**, ask the user with `AskUserQuestion` (single-select) what to review:

> "What should I review?"
- **Current local branch** — review the diff of the active branch against its base branch (default)
- **Another local branch** — ask which branch (free-text), then review its diff against the base branch
- **A pull request link** — ask for the PR URL (GitHub, GitLab, Bitbucket, etc.), then fetch and review that PR's diff
- **Other** — let the user type a custom scope (specific files, a commit range, a folder)

Act strictly on the chosen target:

- **Current local branch** → proceed with the scope detected by `current-context`.
- **Another local branch** → `git diff <base>...<branch>` for that branch; restrict the review to those files.
- **A pull request link** → use the platform CLI/API to fetch the diff (`gh pr diff <url-or-number>` for GitHub; for GitLab/Bitbucket use the available MCP/CLI or fetch the diff). Review the PR changeset. Commenting on or approving the PR happens only through the PR Comment Gate (Step 8).
- **Other** → review exactly the scope the user described.

Once the target is resolved, load `.dev-team-agents/skills/shared/spawn-classifier/SKILL.md` and apply its decision tree to the resolved changeset to determine which conditional agents below to spawn.

---

**MANDATORY:** Use the Task tool to spawn the agents below. Do NOT review inline — always delegate. The only exception is if the user explicitly asks not to use agents.

Every reviewer reports its findings in `.dev-team-agents/skills/shared/review-result/SKILL.md` § Findings Table and closes with its marker, so the Review Loop in Step 9 can compare rounds — say so in each spawn prompt. Every Task spawn prompt below MUST end with, verbatim: "Close with a plain, concise report only: files changed (paths, no diffs), key decisions and why, and anything the user must know. Do not paste full file contents, command logs, or a play-by-play of intermediate steps."

Before spawning, follow `.dev-team-agents/skills/shared/scoped-test-execution/SKILL.md` § Checks Handoff for your role (owner or not).

Always spawn in parallel:
- `code-reviewer` — overall code quality, routes internally to backend-reviewer and/or frontend-reviewer based on what changed
- `software-architect` — architectural consistency and design decisions
- `security-specialist` — security vulnerabilities and OWASP concerns
- `qa-specialist` — validate behavior against acceptance criteria and assess regression risk

Also spawn if the task involves database changes:
- `database-specialist` — query efficiency, schema correctness, migration safety

Also spawn if the diff includes mobile files (ios/, android/, *.swift, *.kt, App.tsx, pubspec.yaml, *.dart):
- `mobile-developer` — review mobile-specific code quality, platform APIs, memory management, and lifecycle patterns

Task: $ARGUMENTS

---

## Step 8 — PR comment or approval (PR/MR targets only)

After all spawned agents complete and return their findings, present all findings to the user, merged across agents, in the `review-result` skill § Findings Presentation. If the target is a pull/merge request, run `.dev-team-agents/skills/shared/pr-review/SKILL.md` § PR Comment Gate on those findings before Step 9. Then, only when `BACKLOG_LOCATION` is set, not `local`, and names a conforming adapter (`.dev-team-agents/skills/shared/tracker-protocol/SKILL.md` § Adapter Selection), this command runs the `review` event of § Events for the task keys of the reviewed change; each reviewer's spawn prompt says not to write to the tracker, so its findings are the event inputs. Under an unattended or autopilot run, its remote writes are deferred per § Consent.

---

## Step 9 — Apply findings (mandatory)

Then use `AskUserQuestion` (single-select) to ask:

> "Apply the review findings?"
- **Apply all findings** — apply every finding that holds up (`review-result` § Review Loop)
- **Apply selected findings** — ask which findings to apply and apply only those
- **Skip, just show the summary** — do not modify any files; print the full review report

If the user chooses to apply, execute the changes directly (edit files, create commits if files were modified). Apply the changes yourself — never delegate the applying back to agents. Re-reviewing the fixes is the one exception, and it runs only through § Review Loop of the review-result skill named above; report its terminal state.

If the user chooses to skip, print a one-line confirmation: "Findings noted. No files were modified."

## Step 10 — Visual check (UI scope only)

When the reviewed scope is `frontend` or `both`, ask the **Visual Check Gate** from the interaction-patterns skill loaded above, after Step 9. Its skip conditions cover PR/MR and other-branch targets.
