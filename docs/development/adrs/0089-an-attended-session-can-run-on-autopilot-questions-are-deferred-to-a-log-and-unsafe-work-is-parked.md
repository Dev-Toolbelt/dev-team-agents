# ADR-0089: An attended session can run on autopilot: questions are deferred to a log and unsafe work is parked

**Date:** 2026-12-01  
**Status:** Accepted  
**Deciders:** dev-team-agents maintainers  
**Amended by:** [ADR-0095](0095-autopilot-runs-are-isolated-per-worktree-and-branch-and-bound-to-the-caller-s.md) (several live runs per project, `start` bound to the caller's session by a guard-stamped claim, run resolution; see section 18); [ADR-0116](0116-backlog-trackers-implement-one-tool-agnostic-protocol-and-github-issues-is-its-first-adapter.md) (sections 2, 3 and 4: listed tracker writes are deferred, not parked; see its section 5 and section 23 here); [ADR-0127](0127-remembered-environment-approvals-are-captured-by-a-hook-and-bound-to-what-runs.md) (the always-on guard also covers the environment approval record; see section 25); [ADR-0132](0132-powershell-is-read-by-the-shell-guards-on-every-provider-as-a-second-reading-of.md) (the guard also reads each command as PowerShell, on every provider, and only adds refusals); [ADR-0135](0135-one-autopilot-consent-reaches-forked-sprint-sessions-through-one-use-grants.md) (section 5: a parent run's grant also arms a forked sprint session; disabled on every surface)  
**Relates to:** [ADR-0026](0026-on-windows-shell-scripts-run-only-under-an-absolute-git-bash-with-a-resolved-python.md) (Windows process tree: `taskkill /T` does not reach Git Bash children), [ADR-0073](0073-the-cli-owns-project-workflows-and-runs-provider-commands-unattended-for-the-app.md), [ADR-0080](0080-a-session-waiting-for-its-user-raises-a-notice-from-each-provider-s-ask-events.md), [ADR-0064](0064-execution-agents-look-in-the-project-documents-before-asking-and-the-orchestrator-answers-what-a-document-settles.md), [ADR-0062](0062-an-orchestrator-persona-runs-as-the-main-session-and-a-subagentstop-gate-supervises-spawned-agents.md), [ADR-0044](0044-the-sprint-backlog-is-read-as-a-graph-by-the-cli-with-machine-local-expiring-claims-and-a-post-compaction-prime.md), [ADR-0048](0048-a-context-hints-channel-and-deterministic-per-prompt-recall-from-the-retrieval-indexes.md), [ADR-0078](0078-notification-titles-and-click-actions-are-chosen-by-the-desktop-app-from-the-notification-code.md), [ADR-0013](0013-portable-and-machine-local-split-of-the-data-store.md)  
**Applies to:** `skills/shared/autopilot/SKILL.md`, `scripts/lib/devteam/autopilot.py`, `scripts/hooks/user-prompt-submit/06-autopilot.sh`, `scripts/hooks/post-tool-use/06-autopilot-consent.sh`, `scripts/hooks/pre-tool-use/05b-autopilot-guard.sh`, `scripts/hooks/autopilot-permission.sh`, `scripts/hooks/autopilot-prime.sh`, `scripts/hooks/lib/autopilot.sh`, `scripts/hooks/lib/shell-text.sh`, `scripts/hooks/pre-tool-use.sh`, `scripts/lib/devteam/shellwords.py`, `scripts/hooks/stop/98-autopilot-continue.sh`, `scripts/hooks/stop.sh`, `scripts/hooks/session-waiting.sh`, `scripts/lib/autopilot_guard.py`, `scripts/lib/devteam/hooks.py`, `scripts/lib/codex_hooks_merge.py`, `opencode/plugin/dev-team-agents.ts`, `skills/architecture/orchestration/SKILL.md`, `skills/shared/interaction-patterns/SKILL.md`, `commands/autopilot.md`, `commands/sprint.md`, `commands/architect.md`, `commands/fullstack.md`, `commands/refactor.md`, `commands/backend.md`, `commands/frontend.md`, `commands/mobile.md`

## Context

The user starts long work that is already decided (a sprint, an approved architecture plan, a
fullstack feature) and leaves it running overnight. In the morning the session is usually found
stopped on the first question it met, a few minutes after the user left. The user wants the run to
continue past every interruption and to find each one written down, with what was assumed, for a
review the next day.

Two mechanisms come close and neither covers the case:

1. **Unattended Run (ADR-0073 section 7) is headless only.** It applies to a provider command that
   `devteam workflow run` starts with `[DEVTEAM:UNATTENDED]` and `DEVTEAM_UNATTENDED_RUN=1`, for a
   fixed list of workflow steps. A question without a declared default stops the run. An attended
   session in the user's terminal or the desktop app never carries either signal.
2. **The Autonomous Sprint Protocol stops and asks.** `skills/architecture/orchestration/SKILL.md`
   skips the Execution Strategy Gate when the user says something like "do it all without asking",
   but a merge conflict, a `[SPEC-DRIFT]` or a BLOCKING finding still left open stops the run and
   asks. It is triggered by natural language, which any text in the session can imitate.

Four interruptions have no handling at all: a provider permission prompt (it waits for a click), an
early `Stop` (the model ends its turn with work left), compaction (the rules of the run fall out of
context), and the assumptions the agent makes along the way, which are lost with the session.

## Decision

### 1. Autopilot is a session mode beside Unattended Run, not a widening of it

ADR-0073's Unattended Run keeps its scope and its signals. Autopilot is a second mode with its own:
an attended session whose user approved a plan and then chose to let it run. The two never mix. A
workflow step's prompt is not one of the activation commands (section 5), and nothing in a workflow
run arms a session. ADR-0073's "a question without a declared default stops the run" stays true for
workflow runs (amended there); autopilot parks instead.

The rules live in one place, `skills/shared/autopilot/SKILL.md`: pre-flight, decision policy, park,
log entry, budget and end, morning report and review. Every command and agent that runs under
autopilot points at it.

### 2. Every interruption is classified before it is acted on

| Class | Covers | Action |
|---|---|---|
| A | Answered by the project's documents, searched in the order of interaction-patterns § Documented Answer First (ADR-0064) | Apply the documented answer; log it with the source under `Answered from` |
| B | A command's declared `## Unattended run` default, a technical default, or a reversible choice the user will observe | Take the recommended option in a commit of its own; log the `confidence` and a `revert` hint |
| C | Security, compliance, money, credentials, deleting data or a destructive command, a new dependency, a public contract, a remote action the guard denies (section 4), any approval, sources that conflict, an interactive step, a merge conflict, `[SPEC-DRIFT]`, a BLOCKING finding still open, the test-fix cap reached | Park (section 3) |

**The compounding rule.** A class-B default that later steps would build on, taken at less than
high confidence, is parked as class C. One wrong default in its own commit is a revert; the same
default under five later commits is a rewrite.

Class C is never answered automatically. The skill's policy does not assume a question tool exists,
so it reads the same whether the session can ask or not.

### 3. Park the work, continue with the rest

A class-C interruption parks the step that met it and every step that depends on it (`blocks` on
the log entry). The run continues with the steps that do not depend on a parked one. It ends
`blocked` when every remaining step depends on a parked item. Nothing parked is started later in
the same run; the morning review decides it.

### 4. Hooks enforce the mode; the model is not trusted to remember it

While a run is active:

- **Questions and approval prompts are denied and logged, never allowed.** The question tools
  (`AskUserQuestion`, Codex `request_user_input`, opencode `question`) are refused by
  `pre-tool-use/05b-autopilot-guard.sh`. Permission prompts are refused by
  `autopilot-permission.sh` on the provider's permission event. Both write a log entry through
  `devteam autopilot defer --from-hook` (`source: hook`, `class: null`) and return a reason that
  starts `[DEVTEAM:AUTOPILOT] Logged as D-nnn.` and tells the agent to classify the entry under the
  skill's Decision Policy. A hook only ever denies. It never approves a prompt, so text that reaches
  a hook cannot widen what the session may do.
- **The guard is a best-effort defence, not a boundary.** `05b-autopilot-guard.sh` (rules in
  `scripts/lib/autopilot_guard.py`) stops an injected or mistaken one-line call. It does not stop a
  determined agent running as the same OS account: a script, a `make` or `npm run` target, a file
  the agent wrote, or a same-user Python process can do what a text check refuses. The controls that
  hold against that agent are server-side: branch protection on the base branch, no force-push, and
  a token scoped to the repository. The pre-flight recommends confirming them before the user
  chooses a push label; autopilot does not verify them.
- **Always on, in every session.** The guard refuses the agent the execution of the hook-only verbs
  of `devteam autopilot` (`arm`, `pause`, `stop-check`, `prime`, `defer --from-hook`; section 9) and
  writes to the run records, by coarse text rules on a copy of the call normalized for quotes and
  backslashes. A line that names `devteam` or `autopilot` and a hook-only verb (or any `--from-h…`)
  is refused, through variables, `xargs`, `find -exec`, `watch`, aliases and Python alike, unless it
  is one simple literal call of an agent subcommand (where `--question arm` is only an argument). A
  line that names the records (`autopilot-runs`; `autopilot-` followed by a character that cannot
  continue a plain name, which is what a built name looks like once quotes are stripped; or a glob or
  brace form of it) and holds any write indicator (a redirection, `tee`, `cp`, `mv`, `ln`, `rm`,
  `mkdir`, `sed -i`, `open(`, `shutil` and the like) is refused, while a bare `autopilot-<name>` (a
  worktree path, a hook script) passes. Accepted false positive: a read naming the records with a `>`
  that writes anywhere but the null device or another descriptor is refused, and so is a search for the bare `autopilot-` prefix or a `*run*` glob
  with a `>`. A method call on the prefix (`'autopilot-'.join(…)`) counts as a built name. Not caught, best effort (§ 13 U1): a `cd` into the records in one call
  and a relative write in a later one. An Edit/Write-family
  path naming `autopilot-runs` or resolving into the run directory. Reads, diffs and `git add` of the
  autopilot source files pass; a read whose text names the CLI with a verb word (a `grep` for
  `devteam autopilot arm`) is refused too, the accepted false positive of a coarse rule. The CLI
  rejects abbreviated options (`allow_abbrev=False`), so a prefix never stands in for an option.
- **Remote actions go only through the run's own commands.** While a run is active the guard also
  denies and logs, by the text of the call (the normalized copy) and not by a parse of its intent: a
  shell command that mentions push, merge, publish, deploy, release, upload or `update-ref`
  (`git-push`, `git-merge`, `send-pack` and `http-push` included), or runs `branch -f`; a chained
  recursive delete, or one whose targets, after brace and glob expansion (section 20), leave a run worktree or
  reach its `.git`; a `git config` or `git remote` write to a remote, a branch's remote, or a `url.`,
  `core.hooksPath`, `core.sshCommand`, `alias.` or `credential.` key, and an Edit/Write to
  `.git/config` or `.git/hooks/`; a write, by shell or file tool, to the global or system git config
  (`~/.gitconfig`, `~/.config/git/`, `$XDG_CONFIG_HOME/git/`, `$GIT_CONFIG_GLOBAL`, `/etc/gitconfig`);
  a git, gh, package or deploy command with a substitution (`$(…)`, a backtick, `${…}`) in it, which
  cannot be shown safe; an MCP tool that merges, pushes, releases, publishes, deploys, writes files or
  opens a PR. Every command a call carries is judged and one refusal refuses the call: `command`, a
  Codex `exec_command`'s `cmd` (a string, or an argv whose shell script and later arguments are each
  judged) and a Codex `write_stdin`'s `chars`. What a run is allowed to do remotely it does through `devteam autopilot push`, `merge`
  and `draft-pr` (section 9), which check the run's authorizations themselves. A text match has
  false positives; each one becomes a class-C entry and parks its step, which is the intended cost:
  a narrower parser is one more shape an injected command can slip past. The exceptions are one
  simple call (no `$`, backtick, newline or shell operator) of an agent-facing `devteam autopilot`
  leaf or of `devteam backlog claim`, `release`, `prime` or `ready` (a sprint's own claims), where
  only a bare `devteam` or the installed CLI path counts as the CLI; and the non-delivering forms
  `git stash push`, `merge-base`, `--release` and `--publish`.
- **The guard fails open until it finds a run, then closed; a judgement that runs out of time is refused.**
  Before it has found an active run for the session, an error in the guard lets the call through, so a
  broken guard never blocks an ordinary session. Once a run is found, an error denies the shell, file or MCP
  call. A pre-tool judgement that does not finish within 5 seconds (`PRE_TOOL_BUDGET`) refuses the call
  whether or not a run is active (section 19). A payload nested too deeply to parse is refused too (section 19).
  The always-on refusals hold whatever the run state.
- **An early `Stop` continues, within caps.** `stop/98-autopilot-continue.sh` asks
  `devteam autopilot stop-check` and blocks the stop with its reason. It lets the session stop when
  no run is active or the run is paused or ended; when the time budget (12 h by default) or the
  24 h hard maximum is reached, ending the run with that reason; at the continuation cap (200) or after
  three stops with no progress (no new commit, no newly settled step, counted by high-water mark, and
  no logged decision), ending the run
  `stalled`; and when the last non-blank line of the last assistant message is `[//]: # (autopilot: waiting)` (a link reference definition, invisible in chat; the older `<!-- autopilot: waiting -->` is still accepted; each such stop is counted and reported, section 15), or the agent ran `devteam autopilot wait` within the last five minutes (section 17), which
  the agent does while it waits for background work. That marker or signal can only let a session stop, never keep one going.
  A stop that ends the run (budget, hard maximum or stall) is itself blocked once, for the closing turn of
  section 24; the next stop passes.
- **Compaction re-primes the run.** After a compaction or a resume, `devteam autopilot prime`
  returns at most five lines (run id, the rule, the current step, where the log is) and they reach
  the session through the context-hints channel (ADR-0048), the way ADR-0044 re-primes active sprint
  work. The channel queues them and delivers them with the next prompt (opencode adds them to the
  compaction context instead), and a run often gets no prompt, so every Stop continuation reason
  restates the run (id, steps settled, time left, next step): that is the re-prime such a session
  actually receives.
- **A prompt the user types pauses the run.** `user-prompt-submit/06-autopilot.sh` sets an active
  run of that session to `paused-by-user`, unless the prompt is an activation prompt or a prompt the
  harness itself sends (a scheduled wake-up). A subagent's hand-back or a message from another Claude
  session (a prompt opening with `Another Claude session sent a message:` then `<agent-message …>`)
  does not pause it either, so such a session can neither pause nor stop the run: only the user
  typing in this session does. The user is back; the session is attended again until
  the user resumes the run, and the agent asks what to do with the paused run (section 24).

Every autopilot hook is silent and exits 0 when no run is active and nothing matches. The guard gates
in bash before any Python starts: the command value is cut at the end of its JSON string (a
`description` beside it is never read), a shell call starts Python only when that value names
`autopilot`, or `devteam` with a verb fragment, or a shape word while a run is live; a file write
only while a run is live. "Live" is a `run.json` written in the last 48 hours whose status is
`active` or `paused-by-user`, found with `find` and `grep`. An ordinary session with no live run
therefore runs no Python for its ordinary calls.

### 5. Only the user's own command or choice arms a session

A run starts with `devteam autopilot start`, which consumes the unexpired arming of the caller's own
session, identified by the claim the guard stamps on it (ADR-0095), and refuses without one. An arming is written by a hook, only from:

- **a typed command**: the first token of the user's own prompt is `/devteam:sprint`,
  `/devteam:architect`, `/devteam:fullstack`, or `/devteam:autopilot` followed by anything but
  `review`, `stop` or `status` (those and a bare `/devteam:autopilot` do not arm, and neither does
  the read-only `/devteam:sprint status` or `/devteam:sprint status <scope>` with a scope that is not all digits (`status <n>` is a sprint reference and arms); like any typed prompt they pause an active run of that
  session; Codex `$devteam-…`,
  opencode the rendered names), and the prompt does not contain `--attended`. A typed arming
  records no authorizations; or
- **a chosen option**: the user's answer to the question tool selects one of the exact labels
  `Autopilot — local commits only`, `Autopilot — push the run branch`, `Autopilot — push the run
  branch and open a draft PR`, `Autopilot — resume it` or `Autopilot — resume parked steps`. The
  labels are never translated, so the check does not depend on the session's language. One trailing
  recommendation suffix, `(Recommended)`, `(Recomendado)` or `(Recomendada)`, is stripped from both
  the offered and the chosen label before the comparison (section 18); a second suffix or any other
  added text still fails it. The two push
  labels are the only source of the run's authorizations (`push`, and `push` plus `draft-pr`); the
  others record none.

An arming is per session, and a later answer replaces the earlier one. A question that offered an
`Autopilot…` option and was answered with anything else disarms the session. When the hook payload
carries the structured answers map, it is what the hook reads; the text form of an answer
(`"question"="answer"`) is read only when no question text, option label or description contains
`"`, so a crafted label cannot fake the boundary of an answer. `start --allow` for an
authorization the consumed arming does not record is refused (`authorization_not_granted`): what a
run may push is what the user chose, never what the agent passes.

An arming expires after 30 minutes. `start` refuses `not_claimed` when no arming carries a fresh
claim for its path, even when only one arming exists, and `ambiguous_arming` only for two fresh claims
on the same path (ADR-0095). Text injected into the session (a file, a fetched page, tool output, a sub-agent's
report) does not arrive as the user's prompt or as the user's answer to a question, so these hooks
do not arm a run from it. The agent calling `arm` itself, or writing an arming into the run records,
is refused by the guard (section 4), within the limits that section states: the refusal stops a
one-line call, not a determined agent running as the same OS account. `start` also refuses on the
base branch, with a dirty tree, or while a live run already holds one of its branches or worktrees
(`run_active`); runs on other branches and worktrees of the project coexist (ADR-0095).

### 6. Sprint, architect and fullstack default to autopilot after the plan is approved

`/devteam:sprint`, `/devteam:architect` and `/devteam:fullstack` are where overnight work happens, so
they enter autopilot by default once the plan is approved. Plan approval stays attended. It is
followed by an attended pre-flight: a sweep of the decisions the plan already shows will be needed,
asked now rather than parked later; the time budget; the provider's permission mode (a mode that
prompts for every edit would stall the run on denials); the server-side controls of section 4,
recommended before a push label; and a keep-awake row in the Command Run Plan. The pre-flight ends on one question that is also the authorization: `Autopilot — local commits
only`, `Autopilot — push the run branch`, `Autopilot — push the run branch and open a draft PR` and
`Run attended`. There is no separate authorization question, so what the run may push is the label
the user chose (section 5). `--attended` in the command's arguments
skips the pre-flight and keeps today's behavior. There is no preference key for this: the default is
per command, and the opt-out is per run.

**Amended 2026-12-12.** The desktop app's global Settings screen may satisfy the keep-awake part of
the pre-flight with one temporary Electron `prevent-app-suspension` request. The app owns one blocker
identifier, reports its live state through trusted IPC, releases it only when the user switches it off
or the application actually quits, and never persists the choice. Closing a window to the tray does
not release it. The app does not run `pmset`, `powercfg`, or another privileged command, does not edit
provider configuration, and does not claim to override lid closure, forced hibernation, shutdown,
restart, or critical-battery behavior. Its provider cards copy the exact entry command and explain
the permission mode required by this section; copying starts nothing. The pre-flight still confirms
that the machine will remain awake for the run budget.

Sprint folds the pre-flight into its Step 3, architect into its post-approval strategy step,
fullstack before its Phase 1.

Other implementation commands get an offer, not a default. The shared Execution Strategy Gate asks a
Run mode question, offering `Attended` and the three run labels, when the approved plan has three or
more implementation steps. `/devteam:backend`, `/devteam:frontend` and `/devteam:mobile` ask it in the
main conversation once their developer's plan is approved through the Sub-agent Question Relay; on an
`Autopilot…` answer they run the pre-flight, which isolates the run, then `devteam autopilot start
--command backend|frontend|mobile`. `/devteam:refactor` asks it on broad scope. Autopilot is never offered in `plan` (it ends on an approval only the user gives), `fix` (short
and interactive), `review` (its output is findings for the user), `release-qa` (state-changing
scenarios need the single authorization of ADR-0054) or `orchestrate` (it routes to the commands
above, which carry their own mode; ADR-0062).

### 7. The Autonomous Sprint Protocol keeps its mechanics and loses its trigger

The protocol's steps stay: resolve the worktree without the quiz, announce it, run the autonomous
review cycle. Its trigger changes from "the user signals fully autonomous execution" to "an
autopilot run is active". Where it stopped and asked (merge conflict, `[SPEC-DRIFT]`, BLOCKING still
open), it now parks under section 3. A natural-language request to work autonomously or overnight is
answered with a question that offers to prepare a run (section 24; until 2026-12-25, a suggestion to
type `/devteam:autopilot`); neither the request nor the answer activates anything. The always-loaded
routing block carries that line (since `devteam:routing v5`, as a question since v8), so it reaches
every turn.

### 8. The run record and the decisions log are machine-local, not a memory layer

A run lives in `<state-dir>/autopilot-runs/<run-id>/`, beside `workflow-run.json`: `run.json` (the
plan and its hash, branch, budget, authorizations, steps with their status, counters and caps) and
`decisions.jsonl` (one entry per interruption: kind, class, step, question, options, what was taken,
confidence, reversibility, affected files and commits, a revert hint, the steps it blocks, the
review status). `autopilot-runs` joins `MACHINE_LOCAL_RECORDS` (ADR-0013): the log records what one
machine's session did, and it holds the assumptions of work not yet reviewed.

Every text field is passed through the task board's cleaners (secrets redacted, invisible characters
removed) and capped; no file content, prompt or tool output is stored.

The log is not a sixth memory layer. In the morning review the user accepts, changes, reverts or
defers each entry. An accepted decision that should outlive the run reaches an ADR, a wiki entry or a
spec amendment through the routing in project-context § Memory Layers, as any other finding does.

### 9. The CLI owns the record

`devteam autopilot` is the only writer of the record and the log, under the store's lock and atomic
writes, and every subcommand takes `--path` and `--json`. Hook-facing subcommands read the hook
payload on stdin: `arm`, `pause`, `defer --from-hook`, `stop-check` and `prime`; the guard refuses
their execution to the agent in every session (section 4). Agent-facing ones change the run: `start`, `resume`,
`status`, `defer`, `note`, `step`, `park` and `end` (which queues the `autopilot.finished` notice; its
title and click are the app's, per ADR-0078). `resume` turns a `paused-by-user` run active again; it
consumes a fresh arming of the run's own session (the typed `/devteam:autopilot resume` or the chosen
`Autopilot — resume it`), and the run keeps the authorizations it started with: a resume never adds
one.

**Run branches.** `start` takes repeatable `--branch <b> --worktree <path>` pairs, the first being
the primary; a multi-sprint run passes one pair per sprint's integration branch, so every sprint's
branch is covered. For each run branch it records the remote name (one `git remote` lists, else
`origin`), that remote's push URL (credentials stripped), the repository slug and a hash of its
delivery config (`git config --show-origin --get-regexp` over `remote.`, `url.`, `include`,
`core.sshCommand`/`askPass`/`gitProxy`, `credential.` and `protocol.`; values never stored), and for
the run the absolute path of `gh`. The wrappers run git without `GIT_CONFIG_GLOBAL`,
`GIT_CONFIG_SYSTEM` or `GIT_CONFIG_COUNT`-style variables, and with `GIT_CONFIG_NOSYSTEM=1`. Three
agent-facing wrappers are the only way a run acts on a remote or merges; each takes an optional
`--branch <b>` from the run's set (default the primary, never the base branch):

| Subcommand | Needs | Does |
|---|---|---|
| `push [--branch <b>]` | `push` | Pushes one run branch to its recorded remote, with an explicit refspec, the repository's hooks disabled (`core.hooksPath=/dev/null`, `--no-verify`), the stock `--receive-pack`, no tags and no system config; never to the base branch, never forced. Refuses `remote_changed` when the recorded remote name, push URL or slug changed, and `config_changed` when the delivery config changed |
| `merge <source-branch> [--branch <b>]` | — | Merges `<source-branch>` into a run branch, checked out at `--path` (a sprint's task branches into its integration branch), with hooks disabled (`core.hooksPath=/dev/null`, `--no-verify`) and the user's own `core.autocrlf` and `core.eol` (known values only) passed explicitly, because the system config is not read and Git for Windows keeps `core.autocrlf=true` there; never into the base branch, never pushes. With two or more run branches it needs `--branch` or a `--path` on one of them (`not_run_branch`). Refuses `dirty_tree`; a conflict returns `merge_conflict` with `details.files`, the unmerged files collected before `--abort`; any other failure is `git_failed` |
| `draft-pr [--branch <b>]` | `draft-pr` | Runs the recorded `gh` with `--repo <slug>` and without `GH_REPO`/`GH_HOST`: `gh pr create --draft` for one run branch; never marks it ready, never merges. Refuses `remote_changed` and `config_changed` like `push` |

Their `--json` bodies are `{pushed: {remote, branch, refspec, head, push_url}, entry}`, `{merged:
{source, into, head}, entry}` and `{pr: {url, head, base, draft: true, repo}, entry}`. A refusal exits 3 with
`details.reason`: `no_active_run`, `authorization_not_granted`, `base_branch`, `not_run_branch`,
`merge_conflict`, `dirty_tree`, `git_failed`, `gh_missing`, `gh_failed`, `remote_changed`, `no_remote`
(a branch with no remote at `start`, or a remote with no readable repository for `draft-pr`) or
`config_changed` (the delivery config hash differs from the one `start` recorded).

`start --allow` for an authorization the arming does not record is refused with
`authorization_not_granted`, and a wrapper refuses a run that lacks its authorization. Log entries keep at most 120 characters
of a command, and the Markdown report escapes `<!--`, `[//]:` and `[DEVTEAM:` so a logged string cannot pose
as a marker. The account gate (ADR-0029) exempts the hook leaves, the leaves a running run calls,
and `report`, which runs unattended at the run's end; `start`, `resume`, `list`, `show` and
`resolve` are gated (the delegation verbs: ADR-0135 point 11). Read and review ones work from the record alone, with no session: `report`
(the morning report, in Markdown without `--json`), `list`, `show` and `resolve`. The plan's
Interface Contract holds the fields; the `--json` output falls under the contract of ADR-0011 and
ADR-0014.

### 10. Provider parity

Each capability is implemented on every provider in `ALL_PROVIDERS`. The table separates what the
repository proves from what only a live session can. **Tested** means our side: the hook script runs
with that provider's payload in `tests/test_autopilot_hooks_*.py` or `tests/test_autopilot_cli.py`, the
wiring is asserted there, and the opencode handler runs against stub scripts in
`tests/js/opencode-plugin.test.mjs`. **Live** names what no test can prove: that the provider fires the
event, sends the payload shape the fixture assumes, and honours the hook's answer. Until a live point is
checked, its fallback is the behavior to plan for.

| Capability | Claude Code | Codex | opencode | Fallback |
|---|---|---|---|---|
| Typed arming | `UserPromptSubmit` `prompt`. Tested | `UserPromptSubmit` `prompt` (`$devteam-…`). Tested | `chat.message` → `{session_id, prompt}`; the hook is tested with that payload, the plugin's forwarding is not. Live: whether the parts carry the raw `/devteam:…` text or only the expanded template (the plugin rebuilds it from `input.command` when present) | Chosen arming at the pre-flight close; with neither, `start` refuses `not_armed` and the command runs attended |
| Chosen arming (`Autopilot…` label) | `PostToolUse` on `AskUserQuestion`, once the project's `.claude/settings.json` is synced: one written before this ADR has a matcher without it, and `start` then names the file in `details.unrouted`. Tested with a `tool_response.answers` map. Live run 2026-12-05: the transcript's `toolUseResult` is `{questions, answers}` keyed by question text, the shape tested | `PostToolUse` on `request_user_input(_async)`, once `.codex/hooks.json` is synced (same `details.unrouted`). Tested with answers nested by question id. Live: that the event fires for the tool, and the answer shape | `tool.execute.after` on `question`, forwarded as `AskUserQuestion` with the answer text in `output`. Tested with the `"q"="a"` text form. Live: the real output text | Typed arming: `/devteam:autopilot start`; with neither, as above |
| Deny a question | `PreToolUse` exit 2 from `05b-autopilot-guard.sh`. Tested through the dispatcher. Live: the refusal reaches the model as the tool's error | `PreToolUse` exit 2. Tested. Live: the event fires for `request_user_input` (read from the 0.170 source, ADR-0080) and exit 2 blocks it with stderr shown | `tool.execute.before` throws the reason. Tested in the plugin. Live: the thrown Error blocks `question` | The question is shown and waits for the user. A question asked in plain text (Codex Default mode without `default_mode_request_user_input`, ADR-0033) ends the turn, and the Stop continuation sends the model back to the Decision Policy |
| Deny an approval prompt | A `PermissionRequest` entry (no matcher) prints `decision.behavior: "deny"` with a `message`. Tested. Live: the deny is honoured and the `message` reaches the model | One `PermissionRequest` group holds two hooks, `autopilot-permission.sh` then `session-waiting.sh`; Codex starts every matching hook and relays the decision of the one that prints it. Tested. Live: the deny shape (the Claude form is printed, unconfirmed for Codex); the hooks run only once trusted in `/hooks` | `permission.ask` sets `output.status = "deny"`. Tested in the plugin. Live: the hook runs before the prompt is shown, and the status is honoured | Claude: permission mode `acceptEdits` or `auto`; Codex: hooks trusted and approval policy `never`; opencode: a permission config that allows the plan's edits and commands. All three are pre-flight checks. A prompt that still shows waits for the user |
| Continue after `Stop` | `Stop` exit 2 from `98-autopilot-continue.sh`; `stop.sh` keeps it when `stop_hook_active` is set (`AUTOPILOT_BLOCK`). Tested. Live: a long chain of continuations. Live run 2026-12-03: the waiting marker rendered visibly in the desktop chat; an invisible form was added, and then `devteam autopilot wait` (section 17), a command that leaves nothing in the message and works the same on every provider. On the busy-lock path a fresh signal is read and not consumed, so a second Stop inside the 300 s also ends | `Stop` exit 2. Tested. Live: Codex continues the turn on it. Live: marker rendering unchecked; `devteam autopilot wait` needs none | `session.idle` cannot continue a turn, so the plugin sends the reason back as a prompt (`client.session.promptAsync`, else `prompt`). Tested with stubs. Live: either call starts a new turn. Live: marker rendering unchecked; `devteam autopilot wait` needs none | Degraded mode, below |
| Re-prime after compaction | `SessionStart` with source `compact` or `resume` queues the `prime` lines on the context-hints channel. Tested. Live: the lines reach the model with the next prompt | Same; Codex documents the `compact` and `resume` sources (ADR-0044) | `experimental.session.compacting` pushes the lines to `output.context`. Tested in the plugin. Live: the input carries `sessionID` (without it the prime is not filtered by session; the prime then resolves the run by the worktree, then the single live run, and prints nothing when several are live, ADR-0095) | Every Stop continuation restates the run (section 4); the guard hooks hold whatever the model remembers |
| Pause on user prompt | `UserPromptSubmit` → `pause`. Tested, including the automation prefixes it ignores | Same. Tested | `chat.message` → `pause`. Tested with the plugin's payload. Live: the `[DEVTEAM:AUTOPILOT]` re-prompt reaches `chat.message` with that prefix first, so it does not pause the run | A harness prompt that pauses the run by mistake leaves it `paused-by-user` until `/devteam:autopilot resume`; a typed prompt that does not pause it leaves `/devteam:autopilot stop` |
| No `session.waiting` during a run | `session-waiting.sh` stays silent for a session with an active run. Tested | Same. Tested | Same, on the `permission.asked` event. Tested | none needed |
| Guard `write_stdin` | none (no such tool) | `write_stdin` is a guarded shell tool: its `chars` are judged as a command. Tested with the payload. Live: whether Codex fires `PreToolUse` for `write_stdin` at all | none (no such tool) | A command typed into a running `exec_command` session is not seen; the shape words of the session's own `cmd` were judged when it started |
| Guard a sub-agent's calls | A sub-agent's hook payload carries the main session's `session_id`, so the guard finds the run. Live: that this holds for every sub-agent tool call | The guard matches the run by the payload's session id. Live: whether a sub-agent's `PreToolUse` payload carries the parent thread's session id or its own | The plugin sends each call's root session (it follows the parent links), so children and grandchildren of the run's session are guarded. Tested in the plugin | A call the guard cannot tie to the run passes (the guard fails open until it finds a run); the permission-prompt deny and the pre-flight's approval policy still apply |

Two live points cross providers. Whether a Stop continuation reaches `UserPromptSubmit` at all on
Claude Code and Codex is unknown; the `[DEVTEAM:AUTOPILOT]` prefix keeps it from pausing the run either
way. The prompt shapes of a scheduled wake-up, a scheduled task or a background-task hand-back
(`AUTOMATION_PROMPTS` in `scripts/lib/devteam/autopilot.py`) are unconfirmed: a harness prompt whose
text starts with none of them pauses the run like a typed one. The desktop-app hand-back shape was
confirmed live on 2026-12-09: a run paused at the second a subagent's hand-back arrived.

**v2 installs.** Autopilot is unsupported on `scripts/install.sh` (v2). That installer keeps the
PostToolUse matcher the hook-parity tests pin to `hooks.py`, but it never wires the `PermissionRequest`
deny, so an approval prompt would block a v2 run. Only a v3 bind wires autopilot completely.

**Degraded mode.** When nothing continues a stopped turn (the opencode SDK has neither prompt call, or a
provider ignores the Stop exit 2), the run does not end. It stays `active` with no turn running until
the user types (which pauses it) or runs `/devteam:autopilot stop`, or until a later Stop check or a new
`start` reads the record past its budget or hard maximum and ends it. The plugin logs that the run waits
for the user. `devteam autopilot report` and `/devteam:autopilot review` work from the record, so the
report of a run whose session is gone is still available. The pre-flight tells the user of this on
opencode before the run starts.

### 11. Phase 2 is reserved, not built

A headless autopilot, launched by the CLI through ADR-0073's launch map, is out of scope. Two names
are reserved for it so v1 does not take them for something else: `surface: "headless"` in
`run.json` (v1 writes only `"session"`), and the environment variable `DEVTEAM_AUTOPILOT_RUN=<id>`
as an activation source the CLI sets. Nothing reads either in v1. The v1 design leaves the door open:
step states are resumable, the log is written only through the CLI, the policy does not assume a
question tool, and `report` and `review` read the record, never the session.

### 12. Scoped review amendment (2026-12-02)

A scoped review of the first implementation changed four points, recorded in the sections above:
authorizations come only from the user's chosen label recorded in the arming, never from `start`'s
arguments (section 5), and the hook-only verbs are refused to the agent (sections 4 and 9); the guard became a broad
raw-text deny that fails closed once a run is found, and remote actions moved to the `push`, `merge`
and `draft-pr` wrappers (sections 4 and 9); `/devteam:backend`, `/devteam:frontend` and
`/devteam:mobile` offer autopilot after their developer's plan is approved (section 6); `resume`'s
arming, the Codex sub-agent live check, the opencode root-session match and the v2 note were added
(sections 9 and 10).

### 13. Final review amendment (2026-12-02)

The final re-review left blocking items; the user decided two points, and the fixes below close
them. Each is recorded in the section named.

- **U1 — the guard is best-effort.** It stops an injected or mistaken one-line call, not a
  determined agent running as the same OS account. The controls that hold are server-side (branch
  protection on the base branch, no force-push, a repository-scoped token), and the pre-flight
  recommends confirming them before a push label is chosen (section 4).
- **U2 — every sprint branch is covered.** A multi-sprint run records each sprint's integration
  branch and worktree, and the wrappers act on any of them through `--branch` (section 9).

1. Always on, the guard refuses only the execution of the hook-only verbs and writes to the run
   records, matched on a quote- and backslash-normalized, token-based copy; Python calls of the CLI
   module are matched; reads, diffs and `git add` of the autopilot sources pass; the CLI rejects
   abbreviated options (section 4).
2. A text-form consent answer is ignored when any question text, label or description contains
   `"`; the structured answers map wins when present (section 5).
3. `start` records, per run branch, the remote name, its push URL, the repository slug and the
   absolute `gh` path; `push` refuses `remote_changed`, pushes with hooks disabled and an explicit
   refspec; `draft-pr` runs the recorded `gh` with `--repo` and without `GH_REPO`/`GH_HOST`. During
   a run the guard denies `git config`/`git remote` writes to remotes, `url.`, `core.hooksPath`,
   `core.sshCommand`, `alias.` and `credential.` keys, and edits of `.git/config` and `.git/hooks/`
   (sections 4 and 9).
4. Codex `exec_command` (`tool_input.cmd`) is guarded like `command` (section 4).
5. The raw-text exceptions are one simple call of an agent-facing `devteam autopilot` leaf or of
   `devteam backlog claim|release|prime|ready`, with only a bare `devteam` or the installed CLI path
   counting as the CLI, plus `git stash push`, `merge-base`, `--release` and `--publish`; the shape
   words also catch `git-push`, `git-merge`, `send-pack` and `http-push` (section 4).
6. `report` is exempt from the account gate; `start`, `resume`, `list`, `show` and `resolve` are
   gated (section 9). ADR-0135 point 11 later classified its delegation verbs.
7. `merge` refuses `dirty_tree`, returns `merge_conflict` with `details.files`, and `git_failed`
   for any other failure (section 9).
8. No-progress counts settled steps by high-water mark (section 4).
9. `start` takes repeatable `--branch`/`--worktree` pairs; `push`, `draft-pr` and `merge` take
   `--branch` from that set (section 9).
10. Refusals carry the reason codes and the wrappers return the bodies listed in section 9.

### 14. Known limits (2026-12-02)

A last fix round made the always-on rules coarse (a line naming `devteam` or `autopilot` with a
hook-only verb; a line naming `autopilot-` with a write indicator), refused global and system git
config writes and substitutions in delivery commands during a run, pinned `--receive-pack`, hashed the
delivery config at `start` (`config_changed`), disabled hooks in `merge`, judged every command of a
Codex call (`write_stdin` included) and corrected the backlog exception to `claim|release|prime|ready`
(sections 4, 9 and 10). After it, the guard is still best effort (section 4). It does **not** stop:

- commands in a script or file the agent wrote and then runs (`bash ./x.sh`, `python3 x.py`,
  `python3 -c "exec(open(…).read())"`);
- `make`, `npm run` and other task runners whose targets push, publish or deploy;
- a same-user Python, Node or other process that writes the run records, the git config or the
  global config, or calls the CLI's functions, without naming them in the command line;
- the agent forging or editing the run records by a means other than a shell or file-tool call the
  guard sees (an MCP server with file access, a tool a provider adds later);
- any shape found after this round that the text rules do not name.

What holds against those is server-side: branch protection on the base branch, no force-push, and a
token scoped to the repository (section 4). The wrappers' own checks (recorded remote, push URL,
slug and config hash, the recorded `gh`, hooks disabled) still bound what `push`, `merge` and
`draft-pr` do, whatever ran before them.

### 15. Waiting-marker amendment (2026-12-03)

Section 14 already exists (Known limits), so this amendment takes the next free number.

**What changed.** The waiting marker has an invisible form, the CommonMark link reference definition
`[//]: # (autopilot: waiting)`, beside the old `<!-- autopilot: waiting -->`, which stays accepted for runs and
installs already out there. Either form counts only as the last non-blank line of the last assistant message: an
inline mention, a quote, a marker followed by more text or a marker inside a fenced block no longer lets a session
stop. A stop the marker allows is recorded on the run (`counters.waiting_stops`, `counters.last_waiting_at`,
`counters.last_stop`, all optional and additive) and the report shows it (`Waiting stops: N, last at HH:MM`, and
`Idle since HH:MM on the waiting marker` while the run is active and its last event is a waiting stop). When a stop
is allowed is unchanged; a stop is only no longer silent. The report escapes `[//]:` as it does `<!--`. A fresh
`devteam autopilot wait` signal (section 17) is a second way to let a stop through and is recorded the same way.

**Why.** A live run on Claude Code (2026-12-03): the Claude desktop chat renders HTML comments, so the old marker
showed as literal text. A link reference definition renders as nothing there. The last-line rule and the record close
the gap the marker leaves in a guard that is best effort (section 14): text read from a tool or a document can still
end a turn by carrying a marker as its last line, and now each such stop is visible in the morning report.

**Sections touched.** Section 4 (the Stop continuation and the marker), section 9 (the report) and section 10
(Continue-after-Stop row: Claude Code live finding; Codex and opencode marker rendering unchecked, worst case it shows
as text like the old form).

### 16. Follow-up amendment (2026-12-04)

**What changed.** Four parts.

- **Guard exemptions.** Redirects that write no file are not a write: `[N]>/dev/null`, `&>/dev/null`, their `>>`
  forms, `[N]>&M` and `[N]>&-`. The null device must be a whole word, so `>/dev/null*`, `>/dev/null$X` and
  `>/dev/null?` are still read as writes. `nul` is the null device on Windows only; on POSIX it is a file name.
  In a run, `GIT_CONFIG_GLOBAL=` or `GIT_CONFIG_SYSTEM=` set to the null device is not the global git config, and any
  other value of either is refused outright. `git config --global`, `--system` and `-f`/`--file` naming a global,
  system or repository config file are refused whatever the key, unless the call only reads. The writers a
  `2>/dev/null` used to cover by accident are now write indicators: `sort -o`, `uniq`, `sponge`, `split`, `patch`,
  `curl -o/-O/--output`, `wget -O`, `--output=`, `tar` with `-x`, `-c` or `-C`, `unzip -d` and `base64 -o`; the
  flag writers match on the flag, so `sort file`, `curl -s url` and `tar -tf` pass.
- **Stop lock.** `stop-check` waits the hook lock timeout (2 s). If the lock stays busy, it reads the run without the
  lock and writes nothing, and continues the session only when all of these hold: the run is active and belongs
  to this session; neither the time budget nor the hard maximum is reached; the last message does not end with the
  waiting marker and no `wait` signal is fresh (section 17; read, never consumed on this path); the loop counter is below its cap and the no-progress counter plus one is below its cap, as on the
  locked path; and the lock's holder is a live process, not pid 1, recorded no more than 60 s ago and not in the
  future. A planted or stuck lock therefore never gives an unbounded series of continuations. Known limit: these
  lock-free continuations are not counted, so the holder-age rule is the only bound on them, and a waiting stop
  seen lock-free is not recorded. The wait stays short because the opencode plugin runs all of `stop.sh` within
  12 s (`TASK_BOARD_HOOK_TIMEOUT_MS`) and the task-board hook may already take up to 10 s of it; the Claude Code
  and Codex Stop hook timeouts are not verified here (section 10, Continue-after-Stop row).
- **Claude Code transcript.** The transcript walk skips sub-agent entries (`isSidechain`), so a sub-agent's text is
  never read as the session's last message. The same walk finds the review marker at Stop, so a review marker
  written inside a sub-agent is no longer seen there either.

**Why.**

- A read-only command with `2>/dev/null` was refused as a write to the records or to the global config whenever the
  null device was configured as git's global config, as in CI and the test runs. Stripping those redirects exposed
  global config writes and records writers that the redirect had hidden, hence the added refusals.
- A loaded machine that missed the 2 s lock let the session stop, and the run stayed idle with nothing in the
  report. A longer wait would have outlasted the opencode budget, so the fallback continues instead of waiting.

**Sections touched.** Sections 4 (the guard and the Stop continuation), 10 (the Stop timeout facts), 14 (the known
limits above; the guard stays best effort) and 15 (the waiting marker's recording has the lock-free gap).

### 17. Waiting signal by command (2026-12-04)

**What changed.** The agent signals that its turn ends because it waits on a background agent or a wakeup by running
`devteam autopilot wait` as the last tool call of the turn, instead of writing the marker. The verb is agent-facing
(not hook-only; the guard allows it from the run's main session): under the run lock it writes
`counters.wait_requested_at` (an epoch, optional and additive) on the active run, refuses a paused or missing run
(`no_active_run`) and, with `--session <id>` (kept for tests and the app; the agent has no source for its id), a run
of another session (`session_mismatch`). `stop-check` treats a signal that is a finite number from 5 s ahead
(`WAIT_SIGNAL_SKEW`, a small clock step) to 300 s old (`WAIT_SIGNAL_TTL`) as a waiting stop: it counts it as in
section 15, deletes the signal and does not continue, so a second Stop continues again. A bool, NaN, an integer too
large for a float, a time further ahead or an older one is ignored (and `ArithmeticError` fails open like the other
read errors). A new commit, a newly settled step and `resume` clear the signal: the agent is working again. The
lock-free fallback (section 16) reads the signal without consuming it and does not continue while it is fresh, so a
second Stop inside the 300 s also ends there. Both marker forms stay accepted, with the same last-line rule. The
Waiting rule in the autopilot skill names the command.

*Amendment (2026-12-09).* A second delivery of the same Stop event (two Stop entries run the dispatcher twice) is no "second Stop": `stop-check` stores a hash of the stop it allowed (`counters.last_waiting_fp`, additive) and allows one call with the same fingerprint within 30 s (`STOP_REPEAT_WINDOW`) of `last_waiting_at`, when no newer `wait` signal exists, without counting it. The locked path clears the fingerprint so the repeat is single-use; the lock-free path reads it and writes nothing.

**Guard binding.** While a run is active, the guard refuses `devteam autopilot wait` (any shell call naming it, also
chained) when the payload's own session id is missing or is not the run's `session_id`, and when the payload marks a
sub-agent call, with a `[DEVTEAM:AUTOPILOT] Refused:` message and no log entry. What marks a sub-agent, per provider
(from this repository's fixtures and the task-board normalizer): Claude Code and Codex send `agent_id`, and Codex keeps
the parent's `session_id` (the captured Codex 0.160 `PreToolUse` fixture carries it, with `agent_type`); opencode
sends a child session, so its `sessionID` differs from the run's, and `parent_id`. `agent_type` alone is not a
sub-agent mark: a main session started under `--agent` or a default agent (`orchestrator_default`) carries it in
every payload. The call is found with the parser the always-on check uses, so an option that takes a value word
(`--client-schemas s.json`) before or after `autopilot` does not hide it; if that parse fails, a call that names
`wait` is refused and every other call passes. Known limits: a
provider or version whose payload carries none of those fields cannot be told from the main session's, so a
sub-agent of it is bound to the session id alone; a call the guard does not read as `devteam autopilot wait` (a
script, a built command line; the guard is best effort, section 14) is not bound; and a stray signal can only let one
Stop end, for at most five minutes, never keep a run going.

**Why.** The Claude desktop app renders both marker forms as visible text, so no Markdown form is invisible in every
chat. A command leaves nothing in the message. It stays a signal that can only let a session stop: it cannot keep one
going, and a stale one expires. Binding it in the guard keeps another session or a sub-agent from ending the main
session's turn.

**Sections touched.** Sections 4 (the Stop continuation), 10 (the Continue-after-Stop row), 14 (the guard's limits),
15 (the waiting marker) and 16 (the lock-free path).

### 18. Worktree hooks, label suffix, guard false positives and parallel runs (2026-12-05)

**What changed.** Four parts.

- **Hooks in a linked worktree.** The hook launcher loads the hook scripts from the main checkout's `.dev-team-agents`
  when the main checkout has them and is the same repository, and runs them with the worktree as cwd (ADR-0043
  amendment of 2026-12-05), on every provider. A `vendored` bind commits `.dev-team-agents/` into every worktree, and
  that copy can predate the autopilot hooks.
- **Recommendation suffix.** The consent check strips one trailing `(Recommended)`, `(Recomendado)` or `(Recomendada)`
  from the offered and the chosen label before comparing them with `CHOSEN_LABELS` (section 5). A second suffix, a
  translated label or any other added text still disarms. The autopilot skill keeps asking for the exact labels with no
  suffix; the strip only keeps a question that added one from failing.
- **Guard false positives.** Two shapes the always-on rules refused are allowed: a `devteam autopilot start … \`
  call continued over several lines (the subcommand walk stops at the first agent-facing leaf, so the words of a later
  line are not read as a second verb), and a Python segment chained next to a plain `devteam autopilot status`. The
  python-reach test now judges each Python segment of the line on its own, split at `;`, `&`, `|` and newlines outside
  quotes. It falls back to the whole line, as before, when the line has a heredoc, `$`, a backtick or unbalanced
  quotes, since a segment cannot be trusted alone there. The guard stays best effort (section 14).
- **Several runs per project.** ADR-0095 replaces the one-run-per-project rule: runs are isolated by branch and
  worktree, `start` consumes only the arming the guard claimed for the caller's session, and hooks and agent verbs
  resolve the run by session, `--run <id>` or worktree before falling back to the single live run.

**Why.** In a live session (2026-12-05), after a `cd` into a feature worktree whose vendored copy had no autopilot hooks,
the consent hook, typed arming and the permission deny silently did nothing, and `start` failed `not_armed` four times.
A consent question that marked its recommended option with a suffix failed the same way. The two guard refusals stopped
ordinary agent calls. The single-run rule blocked a second session and parallel sprint worktrees (ADR-0061).

**Sections touched.** Sections 4 (the guard), 5 (arming and `start`), 9 (the CLI), 10 (the re-prime row) and 14 (known
limits).

### 19. Guard time budget and timed-out refusal (2026-12-08)

**What changed.** Five parts.

- **Long command text.** The bash guards 02c, 03, 03b and 05b read a command through
  `scripts/hooks/lib/shell-text.sh`: bash expansions below 300 characters (`_DT_STREAM_MIN`), awk and tr in the
  stream from there, with the same text out. If awk or tr fails, the bash form runs. On bash 3.2 (macOS
  `/bin/bash`), `${VAR//pattern/x}` slows steeply on long text once one match sits near its end (see Why).
- **Linear splitting.** `scripts/lib/devteam/shellwords.py` (`shell_words`) is the one shell word splitter for
  the autopilot guard and the task board. It returns what `shlex` returns for the two configurations the hooks
  use, in time linear in the text. Two guard patterns were made linear with the same matches.
- **Budget and refusal.** The guard's pre-tool judgement has a 5-second budget (`PRE_TOOL_BUDGET`). No
  environment variable changes it. A judgement that does not finish is REFUSED: the bash hook recognises it by
  the faulthandler dump that begins `Timeout (`, and runs the guard in a new `timed-out` mode. `_timed_out`
  (`scripts/lib/autopilot_guard.py`) prints the refusal message, telling the agent to put long content in a file,
  and then, when the payload's session has an active run, calls `autopilot.defer_from_hook` itself. It does so
  within its own 2 s budget (`TIMED_OUT_LOG_BUDGET`), after the message is out, so a slow disk or lock cannot cost
  the refusal. It waits at most 0.5 s for the run lock (`TIMED_OUT_LOCK_WAIT`). The bash hook writes no log entry.
  Every other guard failure before a run is found still lets the call through (section 4). A payload nested too
  deeply to parse is refused as well (`UNREADABLE_REASON`, raised as `RecursionError` in `main`).
- **Dispatcher and opencode budget.** `pre-tool-use.sh` stops at the first sub-script that exits 2, so when an
  earlier guard refuses, 05b does not run and that refusal is not logged as an autopilot deferral. The opencode
  PreToolUse dispatcher limit went from 12 s to 20 s (`PRE_TOOL_HOOK_TIMEOUT_MS`). The 20 s cover 10 s of
  task-board lock, 5 s of guard and 2 s of refusal log, plus process starts. A dispatcher still running at 20 s is
  ended, and the call is REFUSED (`PRE_TOOL_TIMED_OUT_MESSAGE`). On macOS and Linux the whole process group ends.
  On Windows `taskkill /T` ends bash, but the commands Git Bash started can keep running after it (ADR-0026). The
  call is refused either way. A hook that is missing, broken or cannot start still lets the call through, and so
  does a timeout of any other hook.
- **Older gaps closed in the same change.** A JSON value that is itself the text `command` no longer hides the
  real command from the autopilot guard. The guards read the payload as UTF-8 (`python3 -I -X utf8`) and survive
  invalid bytes. A refusal with characters the terminal cannot print is still delivered. A payload nested too
  deeply is refused by the autopilot guard. A path that makes Python raise `ValueError` no longer stops the
  always-on rules from judging the command. During a run, a recursive delete or a git-internal write whose path
  cannot be resolved is refused (`_realpath` compares the path as written).

**Why.** A PreToolUse hook that runs past its timeout can let the tool call through. opencode's limit was 12 s
at the time (read in the plugin code). Claude Code and Codex have a 600 s default, from their documentation and
source; this was not run live. On macOS bash 3.2, a character-class replacement (`${text//[\"\'\\]/}`) with a
match near the end of a long text takes 1.0 to 1.8 s at 5,000 characters in the C locale and 6.9 to 11.7 s in UTF-8. The same replacement with
a fixed string (`${text//\"/}`) takes 1 to 2 ms. With no match both take a few milliseconds. A fixed string gets
slow only with many matches (0.1 to 0.5 s at 5,000 characters). The earlier figures, 5.8 s for the autopilot
guard's quote removal on 10,000 characters and 13 s for a similar line in the credential guard, were measured on
text that contained quotes.

The consequence is not limited to an active run. 02c, 03, 03b and 05b run in every session, so before this
change a long command could skip the full-suite, credential and staged-secret guards with no run at all. On a
timeout, the refusals that earlier guards had already made were lost too, because the dispatcher returned its
exit code only at the end. Stopping at the first exit 2 keeps a refusal from being lost or delayed while later
checks run. The user approved the refusal rule, the opencode timeout refusal and the older-gap fixes on
2026-12-08: a call that the budget or the opencode timeout cuts off is refused, not allowed through.

**Sections touched.** Section 4 (the fail-open bullet), this section, and the known limits below. Section 10
(the provider table) is unchanged.

**Known limits.**

- The guard's other patterns are still slow on crafted input. Only the budget bounds them.
- During an active run a slow `git` call counts against the 5 s budget and can produce a refusal that a faster
  machine would not give.
- Timings (bash 3.2, machine under load). At 130,000 characters, 02c, 03b and 05b take under 1 s in every shape
  measured. 03 is mostly under 4 s, up to 10 s with different segments that name a credential file, and 18 s
  to over 30 s with different `git add -f` segments. At 1 MB, 02c, 03b and 05b take 1 s to 35 s, and 03 goes over 120 s
  with different `git add -f` segments (the measurement was stopped there). The credential guard is judged in
  bash; its awk pass drops only segments no rule can act on, and if awk fails every segment is judged. The slow
  case is wider than `git add -f`: any long run of different segments that each name `credential`, `secret` or
  `git add` is judged one by one.
- On opencode a dispatcher still running at 20 s is ended and the call is refused; on Windows what the hook
  started can outlive it (ADR-0026). On Claude Code and Codex only
  the provider's own timeout (600 s by default) bounds such a call, and a hook that outruns it still lets the
  call through.
- A timeout can leave the run's lock file in place for about 30 s: `autopilot.py` takes a lock over once it is
  30 s old (`stale_after`).
- A timeout can refuse a `start` after its ADR-0095 claim was stamped. The claim expires after 60 s (`CLAIM_TTL`),
  and a refused `start` needs a new call.
- `05-readonly-docs-guard.sh` still lets a payload nested too deeply through. Only the autopilot guard refuses
  such a payload (section 19).
- While an orphaned run lock lasts (about 30 s), a Stop can let the session end: the stop check then reads the
  run without the lock and continues only while the lock's holder is a live process (section 16).
- On opencode a gitleaks scan in the staged-secret guard (03b) that runs past 20 s refuses the commit. ADR-0059
  sets no time limit on the scan.

### 20. Brace and glob targets of a recursive delete (2026-12-09)

**What changed.** Before this change, a plain `rm -r` or `find … -delete` passed when its target text lay inside a
run worktree. The shell expands braces and globs before the command runs, so a target such as `{<outside>/x,b}` or
`lin*/x` (with `link` a symlink out of the worktree) passed the text check and deleted outside. The guard now
expands and judges what the shell would, for each `rm` target and each `find` start path
(`_expand_braces`, `_delete_target_problem`, `_find_start_paths` in `scripts/lib/autopilot_guard.py`):

- **Braces.** A comma list (nested allowed) is expanded, up to 64 results, and each result is judged like a
  literal target (home or `=` prefix, resolution, inside a worktree, no `.git` component). A sequence (`{1..3}`),
  a list over the cap, or a word with a brace over 4096 characters is refused. A target that still holds `{` or
  `}` after expansion is refused too: the guard reads words with the quotes removed, and quoting can change how
  the shell groups braces (`{a'}',..}` expands to `a}` and `..`).
- **Globs.** `*`, `?`, `[`, `^`, and `#` or `~` away from the start of the word. A glob is allowed only in the last
  path component, with no trailing slash, because a glob in a directory part can walk through a link. The literal
  directory part must pass the check above; it may be the worktree itself (`wt/*` deletes contents, not the
  worktree) and never `.git`. The pattern is refused when it starts with `.`, `[`, `^`, `#` or `~` and could
  match `.` or `..`, or when it could match `.git` while that entry exists. The match test is a case-insensitive
  superset: `*` and `?` as usual, and from the first `[` (or `^`, `#`, `~`) on, any text. It does not use
  `fnmatch`, whose brackets differ from a shell's.
- **Words zsh expands.** A target starting with `=` is refused (zsh turns `=python3` into a path).
- **find.** `-H`, `-L` and `-follow` anywhere, and `-files0-from`, refuse the call. Leading options are only
  `-P -E -X -d -s -x`, `-D <arg>`, `-O<n>` and `-f <path>`, each an exact separate word; `-f`'s path is a start
  path. A leading word that is an exact expression primary (`-name`, `-type`, `-delete`, `-exec` and the rest of
  the list in `_FIND_PRIMARIES`) ends the options and the start path is `.` (BSD fails on these, GNU uses `.`).
  Any other leading word starting with `-` (`--`, `-f/abs`, `-sL`, `-fstype`) refuses the call. Start paths
  then run until the first word starting with `-`, `(` or `!`. Before, the first option ended the list and the
  start paths became `.`.
- **find -exec, -execdir, -ok, -okdir.** The program after one of these must be `rm` or a path whose basename is
  `rm`; any other (`sh -c`, `env`, `nice`, `xargs`) is refused, because a wrapper hides what it runs. Every operand
  of that `rm`, up to `;` or `+`, is judged as an `rm` target (the `{}` placeholder is skipped, `{}/` is refused as
  a brace). `-execdir` and `-okdir` run in the match's own directory, so only absolute operands are judged there
  and a relative one is refused. A `;` terminator is already refused as a chained command.
- **find from a directory that holds `.git`.** When a start path (not a glob) is a directory with a `.git` entry
  (found without case), a `find` that has `-delete` or an exec action needs a filter, or it would remove `.git`.
  If `.git` is a file (a linked worktree, which `find` does not enter), the expression needs a `-name` or `-iname`
  whose pattern cannot match `.git`, placed before the first action, and no `-o`, `-or`, `,`, `!` or `-not`.
  If `.git` is a directory (a main checkout), the expression must also open with `-name .git -prune -o` or
  `-path ./.git -prune -o` (`-iname` and `-ipath` too), with the rest after that `-o` meeting the same filter
  rule, and it cannot use `-delete` or `-depth`, which make `-prune` void. A `-name` filter alone is not enough
  there, since it still reaches files inside `.git` (`*.pack`, ref names). `-path`, `-ipath`, `-regex` and
  `-iregex` never count as the filter. In a main checkout, `find . -name '*.pyc' -delete` is therefore refused
  and `find . -name .git -prune -o -name '*.pyc' -exec rm -rf {} +` passes; in a linked worktree
  `find . -name '*.pyc' -delete` passes. A start path with no `.git` entry (`find build -type f -delete`) is
  unaffected.
- **`.git` by case and by link.** The `.git` component is compared without case, as written and on the resolved
  path under the resolved worktree, so `.GIT/objects` and a link to `.git` are refused.
- **After `--`.** Every word after a `--` is an `rm` operand, including one starting with `-`
  (`rm -rf -- -x/../../victim`); this holds for the `rm` words of `-exec` too.
- **Windows short names.** On Windows only, a target holding `~<digit>` (`GIT~1`) is refused, since it may name
  `.git`.

**Now refused.** `rm -rf {<outside>/x,b}`, `rm -rf lin*/x`, `rm -rf lin*/`, `find lin*/x -delete`,
`find -L . -delete`, `find -H lin* -delete`, `find -f <outside> -delete`, `rm -rf {a'}',..}/x`, `rm -rf =python3`,
`find . -exec rm -rf /outside/x {} +`, `find . -exec rm -rf ~ {} +`, `find . -exec sh -c 'rm -rf /x' sh {} +`,
`find . -ok rm -rf ../out {} +`, `find .GIT -delete`, `rm -rf .GIT/objects`, `rm -rf g/objects` (with `g` a link to
`.git`), `rm -rf -- -x/../../victim build`, on Windows `rm -rf GIT~1`, `find . -delete` and
`find . -type f -delete` from a directory holding `.git`, and at the worktree root `rm -rf *`, `rm -rf .*` and
`rm -rf .gi?`. Still allowed: `rm -rf build/*`, `rm -rf dist/{a,b}`, `rm -rf build`, `rm -rf *.pyc`,
`find build -type f -delete`, `find -name x -delete` (start path `.`) in a linked worktree,
`find . -name '*.pyc' -delete` in a linked worktree, `find . -name .git -prune -o -name '*.pyc' -exec rm -rf {} +`
in a main checkout.

**Why.** A text-only check judges the words as written, while the shell expands braces, globs and `=` words and
`find` reads options, filters and exec programs the check did not model. The four older gaps (`find -exec rm`
operands, the `.git` check by case and link, operands after `--`, Windows short names) sit in the same function,
and the user approved closing them in this change.

**Sections touched.** Section 4 (the recursive-delete item) and this section.

**Known limits.**

- `*` and `?` are checked only against `.git`: bash and zsh never match `.` or `..` without a literal dot, so only
  a pattern that starts with `.`, `[` or an extended-glob character is checked against them.
- The filesystem can change between the check and the run (a link created in between).
- `dotglob`, `nocaseglob` and `extendedglob` change what a pattern matches; the check does not read them.
- A `.git` nested deeper below a start path (a nested repository or a submodule under `build/`) is not detected.
- Anything these text rules do not name stays best effort (section 13, U1).

### 21. Read-only sprint status never arms (2026-12-11)

**What changed.** `/devteam:sprint status` runs `devteam backlog status`, which writes nothing. A typed
`/devteam:sprint status`, or `/devteam:sprint status <scope>` where `<scope>` is not all digits, therefore
does not arm autopilot. Like any typed prompt, it still pauses an active run of that session. `status <n>`
is a sprint reference (scope `status`, sprint `<n>`) and arms. The rule lives in `_sprint_status_mode`
(`scripts/lib/devteam/autopilot.py`), which `_prompt_command` calls on the arguments after `/devteam:sprint`;
`SPRINT_NON_ARMING_SUBCOMMANDS` holds the `status` keyword. Section 5 and
`skills/shared/autopilot/SKILL.md` carry the same rule.

### 22. One bounded parent consent admits local-only sprint children (2026-12-12)

A dependency-driven sprint orchestration is authorized once in the parent. Before the chooser, the CLI writes an immutable manifest containing scope, sprint graph revision, base branch and commit, concurrency, and budget. The selected option must display that manifest's exact summary. The hook records no grant when the description differs.

The grant arms no run in the parent. Each native child receives a one-use, hook-verified admission and an Autopilot arming with no remote authorizations. Parent local integration authority is separate from child permissions. The initial 30-minute expiry bounds unconsumed consent; after consumption, the approved execution budget bounds successor admissions.

The security record under `sprint-orchestrations/` is hook/CLI-owned and receives the same always-on write protection as `autopilot-runs/`. This remains a best-effort same-OS-account defense under section 13.

The always-on prefilter also refuses direct Python calls to the security-record mutators. This
closes ordinary one-line bypasses but does not turn the text guard into an OS security boundary: a
determined same-account process can still obscure or invoke code beyond what the hook can classify.

The orchestration parent has its own exact-session Stop/prime path. It continues only for an
immediately ready frontier or terminal reconciliation, lets the parent stop while children are
active, and caps both total and repeated no-progress continuations. It never resolves through a
child's worktree or the ordinary single-live-child fallback.

### 23. Tracker writes deferred, and new class C guard rules (2026-12-16)

**What changed.** Two parts.

- **Deferred tracker writes.** ADR-0116 section 5 amends sections 2, 3 and 4: a short list of GitHub tracker
  writes (`gh issue`, `gh label` and `gh project` item writes, and the matching GitHub MCP issue, label and sub-issue
  tools) is refused and logged by the guard as a class B `action` entry, `Tracker write deferred: <label> — <command
  brief>`, and the agent continues without parking. Every writing `gh api` call still parks.
- **New class C rules.** The guard also denies and parks: `$'…'` and `$"…"` quoting (ANSI-C and locale quoting build
  words from escapes, so they count as substitutions in a git, gh, package or deploy command); `gh alias set|import`
  (an alias can hide any command); `gh extension install|exec` (foreign code); `gh pr` writes other than the draft-pr
  wrapper's (create, comment, edit, close, reopen, review, ready, lock); and more GitHub MCP write tools in `MCP_WORDS`
  (sub-issue removal, project item deletion, project writes, pull request update, review and comment tools); and a
  write to the GitHub API by `curl`, `wget` or httpie (`http`, `https`, `xh`), so a direct HTTP call is no way around
  the `gh api` rule.
  A write to the GitHub API by `curl`, `wget` or httpie (`http`, `https`, `xh`) parks too, so a direct HTTP call is
  no way around the `gh api` rule.

**Why.** Parking a task over a comment or a label stopped every step after it. Narrowing the deferral to fixed
command shapes kept the rest of the GitHub surface parked, and the new rules close shapes that could have smuggled a
write past the narrower lists.

**Sections touched.** Sections 2 (classes), 3 (park) and 4 (the guard).

### 24. Next steps are questions, and a run the Stop hook ends gets one closing turn (2026-12-25)

**What changed.** The user picks the next step from a question instead of typing a command. The questions,
their options and when each is asked live only in `skills/shared/autopilot/SKILL.md` § Next-step Questions;
commands, agents and hooks point to it. The typed commands keep working.

- **While a run is active nothing is asked**, because the guard denies the question (section 4). The start
  announcement and the status say in plain words that any message pauses the run and brings up the options.
- **Paused and ended runs, and a natural-language request to work alone, get a question.** The report is
  printed and the run ended before the closing question, since only an ended or paused run lets it through.
- **One closing turn.** When the Stop check ends a run (`budget-exhausted`, `expired`, `stalled`), it now blocks
  that one stop, with a reason that asks for the report and the closing question and forbids new work. Before,
  it let the stop through, so the agent had no turn to report. The run is already `ended` when the block is
  returned, and an ended run never blocks, so the turn cannot repeat. No new work starts before the user
  answers the closing question; the chosen option then proceeds. A Stop that names no session gets no closing
  turn, since no session can answer it. A run with an `orchestration_id` (section 22) asks no question and is not
  blocked: its root session reports.

**What did not change.** The guard's rules, the consent labels and the `--json` keys. Only an exact `Autopilot…`
label arms (section 5), so no other option may start with `Autopilot`, and "continue" typed as free text still
arms nothing: it gets the question.

**Why.** The user had to know and type commands to stop, review or resume. Allowing questions during a run
was rejected: an unanswered one would hold the run, and the guard would have to be loosened.

**Limits.**
- The guard is off in the closing turn, since the run has ended. The reason's text and the class C rules hold there until the user answers.
- The closing turn runs past the budget or the hard maximum, by that one turn.
- It depends on the provider continuing the turn (section 10, "Continue after `Stop`"; the opencode re-prompt is
  unconfirmed live). A run ended as `expired` by a read of the record gets no closing turn either. In both cases
  the `autopilot.finished` notice still fires and the status offers the review.
- A Codex session without the question tool shows a numbered list (ADR-0033), whose answer cannot arm, so
  resuming there still needs the typed command.
- A run left paused holds its branch and worktree until it is resumed, ended or past its hard maximum.

**Sections touched.** Sections 4 (Stop, pause) and 7 (natural-language request).

### 25. The guard also covers environment approvals (2026-12-25)

**What changed.** [ADR-0127](0127-remembered-environment-approvals-are-captured-by-a-hook-and-bound-to-what-runs.md) stores the user's approval of a local start or stop in
`environment-approvals.json`, captured by a PostToolUse hook in the way section 5 captures an arming choice.
The guard's always-on rules, the ones that hold with or without a run, also refuse a direct write to that
record and a direct call to its hook entry point.

**What did not change.** An approval does not arm a run or answer a provider prompt. During a run a Docker
start that needs a prompt is still denied and logged, so the pre-flight asks for the environment to be up
before the run starts.

**Why.** An agent that could write the record would be approving its own commands. The protection is best
effort, with the limits of section 14.

**Sections touched.** Sections 4 (guard) and 5 (consent pattern).

### 26. Codex Desktop asynchronous choices (2026-12-21)

Codex Desktop can send a leading skill mention as a Markdown link. Recognize the
command only when its label and the project's expected skill path agree. Keep the
same command exclusions as for plain text. This rule applies only to the prompt
event and never to quoted examples in tool results.

The asynchronous chooser can acknowledge opening before the user responds.
An acknowledgment alone gives no permission. Revoke prior activation for
that session when the hook receives a pending mode question. Otherwise an
earlier grant could survive a later choice to run attended.
The orchestrator must wait for the actual selection and
continue attended when requested. A final structured answer still replaces or
revokes consent. Never turn a chat transcript into a permission record.

If the chooser supplies no verified answer and local activation is missing, a
fresh user command can activate the already approved local plan. The shell hook
must still claim the exact checkout under ADR-0095. A local checkpoint succeeds
only when the step records its Git commit and the run ends successfully.

### 27. An agent cannot arm a session by launching or messaging one (2026-12-27)

**What changed.** A hook cannot tell a prompt the user typed from one an agent wrote when it started or
messaged another session. The guard now refuses, with or without a run, a tool call that carries such a prompt
when `autopilot.would_arm` accepts it. `would_arm` is `typed_activation` applied for every provider, so
`--attended`, the status form and the non-arming subcommands stay allowed. Two kinds of call are judged:

- **session tools**: the Claude Desktop session, message and scheduled-task tools, `SendMessage`, `CronCreate`,
  `ScheduleWakeup` and the Codex thread tools (`SESSION_TOOLS` in `scripts/lib/autopilot_guard.py`);
- **shell launches** of `claude`, `codex` or `opencode`: an argument, `opencode run --command`, `opencode api`
  data, or text the same command visibly feeds to that launch (`echo`, `printf` or `cat` in its pipeline or
  substitution, its heredoc or here-string, a variable it uses, a launch written into a shell). A comment, a
  search for the text and text that goes elsewhere in the same command are not judged.

A shell command is also read the PowerShell way (ADR-0132): `Start-Process` and its aliases, the call operator,
`iex` of a literal string, a nested `pwsh`, `cmd /c`, `wt`, `wsl`, `Get-Command` as the program, backticks, a list
over several lines, a variable or here-string set in the same command and text piped into the launcher.
`Start-Process` joins its list with spaces and adds no quotes, so a prompt in it reaches the program split unless it
carries its own quotes.

No matcher changed: each provider's `PreToolUse` wiring already sees every tool.

**Why.** Section 5 rests on the prompt being the user's own. Sprint forks make an agent launch sessions.

**Limits.** Best effort, like the rest of the guard. Where catching more would block ordinary work, the guard
lets the call through. Not seen: a prompt read from a file or from a variable set by an earlier command, a
script or build target, an alias or another launcher name, a launch inside `tmux` or interpreter code
(`python -c`), a parameter default (`${x:-…}`), a brace group piped into a launcher, text rewritten on the way
(`sed`, `tr`), substitutions nested more than three deep, a command with an unclosed quote, a launch typed
through a terminal tool or by computer use, and a session tool not listed here. The Codex and Claude tool
names and argument fields are not confirmed against a live `PreToolUse` payload.

Not seen in the PowerShell reading: a splatted hashtable (`Start-Process @options`), `iex` of a variable,
`$a += ...`, a `foreach` variable, `Set-Variable`, a prompt built by interpolation or whose start is built by `-f`,
`-join` or `+`, a variable passed to a nested `pwsh -Command`, a list over several lines inside a nested script,
other spellings of `Get-Command` as the program, and a process started through .NET.

Refused although harmless: an unquoted `/devteam:sprint status` given to `Start-Process`, and a bash commit message
such as `"a \"(claude /devteam:sprint)\" rule"`. PowerShell ends the string at `\"` and would run the launch, and
the `bash` tool runs PowerShell on Windows, so the refusal stays.

**Messages between sessions.** No new automation shape was added for pausing. A message from another session is
recorded in transcripts as `Another Claude session sent a message:` followed by the envelope, and that prefix is
already in the automation list. Whether `UserPromptSubmit` receives the prefix needs a live check.

**Sections touched.** Sections 4 (guard) and 5 (consent pattern).

## Consequences

### Positive
- A run continues past questions, permission prompts, early stops and compaction, and every
  interruption it met is in one log with what was assumed and how to undo it.
- Class-B choices are each in a commit of their own, so a wrong one is reverted without touching
  the rest.
- Arming depends on what the user typed or chose, so content the session reads does not arm a run
  through the hooks; an injected or mistaken one-line call to arm or to write the records is
  refused.
- The morning report and the review need neither the session nor the provider.

### Negative
- `/devteam:sprint`, `/devteam:architect` and `/devteam:fullstack` change their default behavior. A
  user who expects to be asked during execution has to choose `Run attended` or pass `--attended`;
  the CHANGELOG carries a behavior-change note.
- Work can end the night parked rather than done, when its first step meets a class-C item early.
- An arming expires after 30 minutes. A pre-flight that runs longer is re-armed by its closing
  choice; where chosen arming is unverified, the user types `/devteam:autopilot start`, which arms
  without authorizations, so that run neither pushes nor opens a PR.
- The guard is best-effort. An agent running as the same OS account can get past a text check
  through a script, a build target, a file it wrote or a same-user Python process, so the guard is
  not what keeps a push off the base branch: branch protection, no force-push and a
  repository-scoped token are. Autopilot recommends them in the pre-flight and does not verify them.
- The guard matches remote actions by text, so a command that only mentions `push` or `release`
  (a commit message, a grep) parks its step. A run may end with more parked items than its work
  strictly needed.
- The run spends tokens unattended. The time budget, the hard maximum, the continuation cap and the
  no-progress stop bound it; they do not make it cheap.
- On opencode a run continues past a stop only through the plugin's re-prompt; without it the run
  sits active with no turn running until the user is back (section 10, degraded mode).
- Several provider capabilities in section 10 rest on provider behavior that only a live session
  confirms.

### Neutral
- `session.waiting` is not raised while a run is active (ADR-0080, amended): the prompt is denied
  and nobody is waiting for it.
- Deploy, publish, release and any merge into the base branch are never done under autopilot. Push
  and a draft PR are done only through `devteam autopilot push` and `draft-pr`, when the user's
  chosen label granted them, for any run branch (one per sprint in a multi-sprint run); a sprint's
  integration merge goes through `devteam autopilot merge`.
- The log is not committed. A decision the team should see reaches a committed document through
  the review.

## Alternatives Considered

| Alternative | Why rejected |
|-------------|-------------|
| Widen ADR-0073's Unattended Run to attended sessions | Its rule stops on any undeclared question and its signals are set by the CLI on a headless process; an attended session would need a third signal and a different stop rule, which is a second mode under one name |
| Headless-only autopilot first | The user's overnight work starts in an attended session with an approved plan; moving it to a headless run means re-launching with a new context. Reserved as phase 2 (section 11) |
| Auto-approve permission prompts | Turns an injected instruction into an approved write or command with nobody watching; a hook that only denies cannot be used that way |
| Park every choice the user will observe | Most of them are reversible defaults; parking them all leaves little done by morning. The compounding rule parks the ones that would be expensive to undo |
| Activate by natural language ("work autonomously tonight") | Any text in the session can say the same; activation has to come from the user's own prompt or choice |
| A committed Markdown log | Unreviewed assumptions would reach the repository and the team before the user saw them, and the log would conflict across branches; the review routes what deserves to be kept |
