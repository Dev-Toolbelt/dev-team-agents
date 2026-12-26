# Plan: orchestrated sprints as forks of the session, on every provider

**Status:** Approved on 2026-12-26, in progress on branch `sprint/session-forks`.

## Context

An orchestrated sprint request must do on every provider what the user saw in a Claude Desktop session: the session becomes the orchestrator and each sprint runs in a titled fork of it. Today only Codex Desktop has a route. Its admission checks need hook receipts that were never observed there, so it has never run end to end.

## Scope

**In scope:**

- An attended fork flow for `claude`, `opencode` and `codex`, started by flag, preference or plain language, for a whole scope or chosen sprints.
- The title `Sprint <n>: <sprint name>`, computed by the CLI.
- Parent-made worktrees and environments, the child brief, supervision, merge and resume.
- Tests, spec, contract, ADR, docs and app preference text.

**Out of scope:**

- Plan steps with no sprint file. The flow needs files in `docs/backlog/sprints/`.
- Unattended fork runs on Claude and opencode. `/devteam:sprint` on Autopilot remains their unattended route.
- `sprint_orchestration.py`, `sprint_consent.py`, the hooks, `opencode/plugin/`, everything under `.dev-team-agents/`, and any push, PR or deploy authority.

## User decisions (2026-12-26)

| Question | Answer |
|---|---|
| When do the forks start? | The sprints the user named start right after the table is shown. Other ready sprints join when the request asks for them; otherwise the parent asks once about them |
| What happens to the Codex admission machinery? | It stays for unattended runs only. Attended Codex runs use the new flow |
| May the implementation run live probes? | Yes, on Claude CLI, opencode and Codex CLI, in a throwaway repository. The Codex Desktop probe is left to the user |
| Title | Always exactly `Sprint <n>: <sprint name>`, also when a run mixes scopes. The parent's table names each sprint's scope |

## Approach

`sprint-orchestration/SKILL.md` becomes a short provider-neutral attended flow. One reference file holds each provider's fork mechanics. The current Codex admission text moves unchanged to its own reference and applies only to unattended runs. Rejected alternatives:

- **Extending the admission machinery to all providers:** it would block the attended flow on receipts that hosts may not deliver.
- **A new `devteam` launcher command:** Claude Desktop and Codex Desktop fork through host tools, which a CLI cannot call.

### 1. Recognizing the request

| Input | Result |
|---|---|
| `--orchestrate <scope> --all` | Every unfinished sprint of the scope, in dependency order |
| `--orchestrate <scope> <n> [<n>…]`, or sprint file paths | The chosen sprints |
| `<scope> --all` with `sprint_execution_strategy=native-forks` | Same as the first row; the default stays `worktree` |
| Plain language: orchestrate sprints, or run them in forks of this session | Same route, with sprints taken from the message |

- Plain language needs a line in the `## dev-team-agents` routing block, which currently sends execution requests to sub-agents. The block is at its 50-line limit, so the text joins an existing line. The marker goes to v9, with a `legacy-routing-v8.md` snapshot.
- Extra sprints come from `devteam backlog graph --json`. One qualifies when it is unfinished, every predecessor is `Done` on the base branch with its branch merged, it conflicts with no chosen or running sprint, and it has no live claim.
- The parent excludes running sprints itself, because their status changes only in their own worktree. It gives one line on why each remaining sprint cannot start.
- `sprint_max_parallel` (default 3) caps concurrency; the rest queue.

### 2. Mechanism per provider

"Proven" means observed. "Documented" means help text or official docs only. Step 1 updates this through the probe record.

| Surface | Fork | Title | Message a child | Wake the parent |
|---|---|---|---|---|
| Claude Desktop | `start_session`, `context: "fork"`, `user_asked`, `wake_when_done`: proven | `title`: proven | `SendMessage`: proven | App wakes it: proven |
| Claude CLI | `claude --resume "$CLAUDE_CODE_SESSION_ID" --fork-session --bg -n "$title" "$brief"`: combination unproven | `-n`: documented | `SendMessage`: unproven in the CLI | `notify_when_idle`, else a background wait on `claude agents --json --all`: unproven |
| opencode 2.x | `opencode run --session "$OPENCODE_SESSION_ID" --fork --title "$title" --format json`, in the background: unproven, including the variable | `--title`: documented | `opencode run --session <child>` after its turn ends: unproven | Process exit; otherwise the parent waits in its turn: unproven |
| Codex Desktop | `fork_thread`, `same-directory`: proven, returns the child ID at once | `set_thread_title`: available, no recorded result | `send_message_to_thread`: same | `wait_threads` in the active turn, confirmed by `read_thread` |
| Codex CLI | `codex exec fork <id> --json`, in the background: unproven | No title flag; an app-server set-name method exists in the schema only: unproven | `codex queue --thread <id> --message … --resume`: unproven | Process exit; otherwise the parent waits: unproven |

- Sidebar nesting is proven only on Claude Desktop and is promised nowhere else.
- `opencode run` and `codex exec` children are headless. They cannot ask, so they end with `## Open Decisions` and the parent resumes them.
- No route adds a permission-bypass flag such as `--auto` or `--dangerously-*`.
- **Fallback:** if a fork cannot be made, the parent asks once: run in this session with worktrees (recommended), get the briefs and commands to start by hand, or stop. It never switches silently. A missing title is reported and does not block the run.

### 3. Title rule

- `<n>` comes from the file name `<scope>-sprint-<n>.md`.
- The name is the text after the separator in the `# Sprint <n> — <Theme>` heading. The fallbacks are the index `Theme` column, then the scope slug.
- The name stays in the file's own language. Control characters are removed, and the whole title is cut to 59 characters because Claude Desktop requires under 60.
- `backlog graph --json` returns it as a new `session_title` field on each node, so every provider uses the same string.
- Sprint text is untrusted. Shell launches pass the title and brief as quoted variables or files, never pasted into the command.

### 4. Preparation by the parent, before any fork

1. Run the existing sprint pre-flight: lint, specs, committed planning docs.
2. For each sprint, reuse or create `<worktree_path>/sprint/<scope>-<n>` on branch `sprint/<scope>-<n>` from the base. If a branch, worktree or claim already exists, reconcile it; never fork twice.
3. Apply the worktree skill's Docker isolation: own project name, `.env`, volumes and ports.
4. Assign separate migration ranges and name the files siblings share.

### 5. Child brief contract

- `SPRINT_CHILD`, `PLAN_APPROVED`, `WORKTREE_PATH`, `BRANCH`, and "you are no longer the orchestrator".
- It owns only this sprint and starts no other session. The session folder may be the shared checkout: never write, commit or switch branches there.
- Environment, documents, agents, must-include list, out-of-scope list, siblings and shared-file rules.
- It runs `/devteam:sprint` Steps 4–5 and its own claim release and sprint close, attended. It skips the plan, strategy and Autopilot steps.
- Local commits only. Merge, push, teardown and tracker writes stay with the parent.
- Done criteria and report: head commit, reviews, tests, assumptions, open decisions.

### 6. Supervision, merge and resume

- A child sends scope questions to the parent. The parent answers only from a cited document; anything else goes to the user in the parent session.
- Before calling a sprint finished, the parent checks the head commit, clean tree, review results and tests in Git.
- Each merge needs the user's yes and follows the worktree finalization rule. If the base moved, the child rebases and repeats the affected checks. Push is a separate request.
- After a merge, the parent recomputes the graph and offers the newly ready sprints.
- No new state store. Resume rebuilds from Git worktrees, claims, the graph and the provider's session list. Child IDs also go in the session summary.

### 7. The existing Codex machinery

It stays for unattended runs only. Attended forks lose hook-verified identity, one-use admission and the tamper-resistant merge receipt; the user's presence, claims, Git checks and a yes per merge replace them. Unattended Codex forks stay blocked, as today.

## Steps

| # | Action | Files / areas | Owner | Complexity | Par. |
|---|---|---|---|---|---|
| 1 | Save the review baseline. Run the approved live probes in a throwaway repository and record the results | `docs/development/sprint-fork-provider-probes.md` | main conversation | Medium | --- |
| 2 | Amend spec and contract: current S1–S4 become unattended-only; add attended scenarios. Write the ADR amending 0061 and pointing to 0089 | `docs/specs/sprint-orchestration.md`, `docs/specs/sprint-orchestration-contract.md`, new ADR, ADR-0061, ADR index | `software-architect` | Medium | --- |
| 3 | Add `session_title` to graph nodes | `scripts/lib/devteam/backlog.py`, `CLAUDE-md/cli.md` | `backend-developer` | Low | A |
| 4 | Rewrite the skill as the attended flow, keeping the "Quiet root and native live state" heading that three skills cite. Add provider and brief references; move the Codex text | `skills/shared/sprint-orchestration/SKILL.md`, `references/fork-providers.md`, `references/child-brief.md`, `references/unattended-codex.md` | `backend-developer` | High | A |
| 5 | Update app preference text in both languages; key and values unchanged | `app/src/shared/i18n/preferences.ts` | `frontend-developer` | Low | A |
| 6 | Update command grammar and child mode, orchestrator route, and routing block v9 with its v8 snapshot | `commands/sprint.md`, `agents/orchestrator.md`, `skills/shared/auto-routing/SKILL.md`, `skills/shared/setup-health-check/references/legacy-routing-v8.md` | `backend-developer` | Medium | --- |
| 7 | Write the tests below | `tests/` | `backend-test-specialist` | Medium | B |
| 8 | Update docs and mirrors | `README.md`, `README.pt-BR.md`, `CHANGELOG.md`, `docs/providers.md`, `docs/user-preferences.md`, `docs/user-preferences.pt-BR.md`, `skills/shared/user-preferences/SKILL.md`, `CLAUDE-md/commands.md`, `CLAUDE-md/preferences.md`, `CLAUDE-md/authoring-standards.md` | `technical-writer` | Medium | B |
| 9 | Scoped review: `code-reviewer`, `software-architect`, `security-specialist` and `qa-specialist` in parallel; apply in-scope fixes; at most one re-review | Diff minus baseline | main conversation | Medium | --- |

### Tests

- **Every provider in `ALL_PROVIDERS`:** a fixture map that fails when a provider has no case. It checks the rendered command's route, a `fork-providers.md` section covering fork, title, message, wake-up and fallback, and no bypass flag.
- **Title:** dash variants, missing heading, missing index row, long name, control characters, shell metacharacters, and the same number in two scopes.
- **Graph:** existing fields unchanged and `approval_revision` stable.
- **Routing:** the 50-line budget, v9 marker and v8 snapshot. The brief has every required field.
- **Regression:** the existing sprint consent, gates and scenario suites pass unmodified. The render test changes only where the route text changes.

## Risks & Dependencies

- **Unproven combinations fail.** Probe first; a failing surface ships with the explicit fallback and is documented as unsupported.
- **Codex's sandbox may block commits**, because a linked worktree's Git data sits in the main `.git`. The probe includes a commit.
- **A child writes in the shared checkout.** The brief sets the boundary and the parent checks the main checkout after each report. This is detection, not enforcement.
- **Each fork copies the whole conversation**, so a long parent multiplies token use. State the fork count before starting.
- **The v9 block makes installed projects report a stale routing section.** The existing health-check upgrade handles it.
- **Overlap:** worktree `practical-haibt-04b48a` has uncommitted edits to both READMEs, `CHANGELOG.md`, `docs/providers.md` and the ADR index, and uses ADR-0129. `feat/environment-catalog` uses 0126 and 0127. Take 0130 or later.

## Definition of Done

- [ ] All four request forms reach the attended flow on the three providers
- [ ] Forks are titled `Sprint <n>: <name>` wherever the surface can set a title
- [ ] Each surface is marked proven or unsupported from a recorded probe, or left explicitly unproven
- [ ] Children only commit locally; every merge and push needs the user's yes
- [ ] The unattended Codex suites pass unmodified
- [ ] Scoped tests, `agent-lint.sh`, `size-limits.sh`, `orphan-skill-scan.sh`, `canonical-facts.py` and `skill-listing.py` checks pass
- [ ] Both READMEs are in sync, and the scoped review returned with its fixes applied
