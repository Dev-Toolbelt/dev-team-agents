# ADR-0086: An attended session can run on autopilot: questions are deferred to a log and unsafe work is parked

**Date:** 2026-12-01  
**Status:** Accepted  
**Deciders:** dev-team-agents maintainers  
**Relates to:** [ADR-0073](0073-the-cli-owns-project-workflows-and-runs-provider-commands-unattended-for-the-app.md), [ADR-0080](0080-a-session-waiting-for-its-user-raises-a-notice-from-each-provider-s-ask-events.md), [ADR-0064](0064-execution-agents-look-in-the-project-documents-before-asking-and-the-orchestrator-answers-what-a-document-settles.md), [ADR-0062](0062-an-orchestrator-persona-runs-as-the-main-session-and-a-subagentstop-gate-supervises-spawned-agents.md), [ADR-0044](0044-the-sprint-backlog-is-read-as-a-graph-by-the-cli-with-machine-local-expiring-claims-and-a-post-compaction-prime.md), [ADR-0048](0048-a-context-hints-channel-and-deterministic-per-prompt-recall-from-the-retrieval-indexes.md), [ADR-0078](0078-notification-titles-and-click-actions-are-chosen-by-the-desktop-app-from-the-notification-code.md), [ADR-0013](0013-portable-and-machine-local-split-of-the-data-store.md)  
**Applies to:** `skills/shared/autopilot/SKILL.md`, `scripts/lib/devteam/autopilot.py`, `scripts/hooks/user-prompt-submit/06-autopilot.sh`, `scripts/hooks/post-tool-use/06-autopilot-consent.sh`, `scripts/hooks/pre-tool-use/05b-autopilot-guard.sh`, `scripts/hooks/autopilot-permission.sh`, `scripts/hooks/autopilot-prime.sh`, `scripts/hooks/lib/autopilot.sh`, `scripts/hooks/stop/98-autopilot-continue.sh`, `scripts/lib/autopilot_guard.py`, `commands/autopilot.md`, `commands/sprint.md`, `commands/architect.md`, `commands/fullstack.md`, `commands/refactor.md`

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
| C | Security, compliance, money, credentials, deleting data or a destructive command, a new dependency, a public contract, a push, merge or publish not authorized in the pre-flight, any approval, sources that conflict, an interactive step, a merge conflict, `[SPEC-DRIFT]`, a BLOCKING finding still open, the test-fix cap reached | Park (section 3) |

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
  (`AskUserQuestion`, Codex `request_user_input`, opencode `question`) and the push, merge, publish
  and destructive shapes the pre-flight did not authorize are refused by
  `pre-tool-use/05b-autopilot-guard.sh`. Permission prompts are refused by
  `autopilot-permission.sh` on the provider's permission event. Both write a log entry through
  `devteam autopilot defer --from-hook` (`source: hook`, `class: null`) and return a reason that
  starts `[DEVTEAM:AUTOPILOT] Logged as D-nnn.` and tells the agent to classify the entry under the
  skill's Decision Policy. A hook only ever denies. It never approves a prompt, so text that reaches
  a hook cannot widen what the session may do.
- **An early `Stop` continues, within caps.** `stop/98-autopilot-continue.sh` asks
  `devteam autopilot stop-check` and blocks the stop with its reason. It lets the session stop when
  no run is active or the run is paused or ended; when the time budget (12 h by default) or the
  24 h hard maximum is reached, ending the run with that reason; at the continuation cap (200) or after
  three stops with no progress (no new commit, step change or logged decision), ending the run
  `stalled`; and when the last assistant message carries `<!-- autopilot: waiting -->`, which the
  agent writes while it waits for background work. That marker can only let a session stop, never keep one going.
- **Compaction re-primes the run.** After a compaction or a resume, `devteam autopilot prime`
  returns at most five lines (run id, the rule, the current step, where the log is) and they reach
  the session through the context-hints channel (ADR-0048), the way ADR-0044 re-primes active sprint
  work. The channel queues them and delivers them with the next prompt (opencode adds them to the
  compaction context instead), and a run often gets no prompt, so every Stop continuation reason
  restates the run (id, steps settled, time left, next step): that is the re-prime such a session
  actually receives.
- **A prompt the user types pauses the run.** `user-prompt-submit/06-autopilot.sh` sets an active
  run of that session to `paused-by-user`, unless the prompt is an activation prompt or a prompt the
  harness itself sends (a scheduled wake-up). The user is back; the session is attended again until
  the user resumes the run.

Every autopilot hook is silent and exits 0 when no run is active and nothing matches, so an ordinary
session pays one file check per event.

### 5. Only the user's own command or choice arms a session

A run starts with `devteam autopilot start`, which consumes one unexpired arming for the project and
refuses without one. An arming is written by a hook, only from:

- **a typed command**: the first token of the user's own prompt is `/devteam:autopilot`,
  `/devteam:sprint`, `/devteam:architect` or `/devteam:fullstack` (Codex `$devteam-…`, opencode the
  rendered names of the same four), and the prompt does not contain `--attended`; or
- **a chosen option**: the user's answer to the question tool selects an option whose label starts
  with `Autopilot`. The product name is not translated, so the check does not depend on the
  session's language.

An arming expires after 30 minutes. `start` refuses with zero armings and reports a conflict with
more than one. Text injected into the session (a file, a fetched page, tool output, a sub-agent's
report) never arms one, whatever it says: it does not arrive as the user's prompt or as the user's
answer to a question. `start` also refuses on the base branch, with a dirty tree, or while another
run is active in the project.

### 6. Sprint, architect and fullstack default to autopilot after the plan is approved

`/devteam:sprint`, `/devteam:architect` and `/devteam:fullstack` are where overnight work happens, so
they enter autopilot by default once the plan is approved. Plan approval stays attended. It is
followed by an attended pre-flight: a sweep of the decisions the plan already shows will be needed,
asked now rather than parked later; the time budget; whether push or a draft PR is authorized; the
provider's permission mode (a mode that prompts for every edit would stall the run on denials); and
a keep-awake row in the Command Run Plan. The pre-flight ends on two options,
`Autopilot — start now` (recommended) and `Run attended`. `--attended` in the command's arguments
skips the pre-flight and keeps today's behavior. There is no preference key for this: the default is
per command, and the opt-out is per run.

Sprint folds the pre-flight into its Step 3, architect into its post-approval strategy step,
fullstack before its Phase 1.

Other implementation commands get an offer, not a default. The shared Execution Strategy Gate asks a
Run mode question when the approved plan has three or more implementation steps, which reaches
`backend`, `frontend` and `mobile` wherever they run the gate. `/devteam:refactor` asks it on broad
scope. Autopilot is never offered in `plan` (it ends on an approval only the user gives), `fix` (short
and interactive), `review` (its output is findings for the user), `release-qa` (state-changing
scenarios need the single authorization of ADR-0054) or `orchestrate` (it routes to the commands
above, which carry their own mode; ADR-0062).

### 7. The Autonomous Sprint Protocol keeps its mechanics and loses its trigger

The protocol's steps stay: resolve the worktree without the quiz, announce it, run the autonomous
review cycle. Its trigger changes from "the user signals fully autonomous execution" to "an
autopilot run is active". Where it stopped and asked (merge conflict, `[SPEC-DRIFT]`, BLOCKING still
open), it now parks under section 3. A natural-language request to work autonomously or overnight is
answered with a suggestion to run `/devteam:autopilot`; it activates nothing.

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
payload on stdin: `arm`, `pause`, `defer --from-hook`, `stop-check` and `prime`. Agent-facing ones
change the run: `start`, `status`, `defer`, `note`, `step`, `park` and `end` (which queues the
`autopilot.finished` notice; its title and click are the app's, per ADR-0078). Read and review ones
work from the record alone, with no session: `report` (the morning report, in Markdown without
`--json`), `list`, `show` and `resolve`. The plan's Interface Contract holds the fields; the
`--json` output falls under the contract of ADR-0011 and ADR-0014.

### 10. Provider parity

Each capability is implemented on every provider in `ALL_PROVIDERS`. The table separates what the
repository proves from what only a live session can. **Tested** means our side: the hook script runs
with that provider's payload in `tests/test_autopilot_hooks.py` or `tests/test_autopilot_cli.py`, the
wiring is asserted there, and the opencode handler runs against stub scripts in
`tests/js/opencode-plugin.test.mjs`. **Live** names what no test can prove: that the provider fires the
event, sends the payload shape the fixture assumes, and honours the hook's answer. Until a live point is
checked, its fallback is the behavior to plan for.

| Capability | Claude Code | Codex | opencode | Fallback |
|---|---|---|---|---|
| Typed arming | `UserPromptSubmit` `prompt`. Tested | `UserPromptSubmit` `prompt` (`$devteam-…`). Tested | `chat.message` → `{session_id, prompt}`; the hook is tested with that payload, the plugin's forwarding is not. Live: whether the parts carry the raw `/devteam:…` text or only the expanded template (the plugin rebuilds it from `input.command` when present) | Chosen arming at the pre-flight close; with neither, `start` refuses `not_armed` and the command runs attended |
| Chosen arming (`Autopilot…` label) | `PostToolUse` on `AskUserQuestion` (matcher wired). Tested with a `tool_response.answers` map. Live: the real `tool_response` shape | `PostToolUse` on `request_user_input(_async)` (matcher wired). Tested with answers nested by question id. Live: that the event fires for the tool, and the answer shape | `tool.execute.after` on `question`, forwarded as `AskUserQuestion` with the answer text in `output`. Tested with the `"q"="a"` text form. Live: the real output text | Typed arming: `/devteam:autopilot start`; with neither, as above |
| Deny a question | `PreToolUse` exit 2 from `05b-autopilot-guard.sh`. Tested through the dispatcher. Live: the refusal reaches the model as the tool's error | `PreToolUse` exit 2. Tested. Live: the event fires for `request_user_input` (read from the 0.170 source, ADR-0080) and exit 2 blocks it with stderr shown | `tool.execute.before` throws the reason. Tested in the plugin. Live: the thrown Error blocks `question` | The question is shown and waits for the user. A question asked in plain text (Codex Default mode without `default_mode_request_user_input`, ADR-0033) ends the turn, and the Stop continuation sends the model back to the Decision Policy |
| Deny an approval prompt | A `PermissionRequest` entry (no matcher) prints `decision.behavior: "deny"` with a `message`. Tested. Live: the deny is honoured and the `message` reaches the model | One `PermissionRequest` group holds two hooks, `autopilot-permission.sh` then `session-waiting.sh`; Codex starts every matching hook and relays the decision of the one that prints it. Tested. Live: the deny shape (the Claude form is printed, unconfirmed for Codex); the hooks run only once trusted in `/hooks` | `permission.ask` sets `output.status = "deny"`. Tested in the plugin. Live: the hook runs before the prompt is shown, and the status is honoured | Claude: permission mode `acceptEdits` or `auto`; Codex: hooks trusted and approval policy `never`; opencode: a permission config that allows the plan's edits and commands. All three are pre-flight checks. A prompt that still shows waits for the user |
| Continue after `Stop` | `Stop` exit 2 from `98-autopilot-continue.sh`; `stop.sh` keeps it when `stop_hook_active` is set (`AUTOPILOT_BLOCK`). Tested. Live: a long chain of continuations | `Stop` exit 2. Tested. Live: Codex continues the turn on it | `session.idle` cannot continue a turn, so the plugin sends the reason back as a prompt (`client.session.promptAsync`, else `prompt`). Tested with stubs. Live: either call starts a new turn | Degraded mode, below |
| Re-prime after compaction | `SessionStart` with source `compact` or `resume` queues the `prime` lines on the context-hints channel. Tested. Live: the lines reach the model with the next prompt | Same; Codex documents the `compact` and `resume` sources (ADR-0044) | `experimental.session.compacting` pushes the lines to `output.context`. Tested in the plugin. Live: the input carries `sessionID` (without it the prime is not filtered by session, which one run per project keeps safe) | Every Stop continuation restates the run (section 4); the guard hooks hold whatever the model remembers |
| Pause on user prompt | `UserPromptSubmit` → `pause`. Tested, including the automation prefixes it ignores | Same. Tested | `chat.message` → `pause`. Tested with the plugin's payload. Live: the `[DEVTEAM:AUTOPILOT]` re-prompt reaches `chat.message` with that prefix first, so it does not pause the run | A harness prompt that pauses the run by mistake leaves it `paused-by-user` until `/devteam:autopilot resume`; a typed prompt that does not pause it leaves `/devteam:autopilot stop` |
| No `session.waiting` during a run | `session-waiting.sh` stays silent for a session with an active run. Tested | Same. Tested | Same, on the `permission.asked` event. Tested | none needed |

Two live points cross providers. Whether a Stop continuation reaches `UserPromptSubmit` at all on
Claude Code and Codex is unknown; the `[DEVTEAM:AUTOPILOT]` prefix keeps it from pausing the run either
way. The prompt shapes of a scheduled wake-up, a scheduled task or a background-task hand-back
(`AUTOMATION_PROMPTS` in `scripts/lib/devteam/autopilot.py`) are unconfirmed: a harness prompt whose
text starts with none of them pauses the run like a typed one.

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

## Consequences

### Positive
- A run continues past questions, permission prompts, early stops and compaction, and every
  interruption it met is in one log with what was assumed and how to undo it.
- Class-B choices are each in a commit of their own, so a wrong one is reverted without touching
  the rest.
- Arming depends on what the user typed or chose, so the mode cannot be started by content the
  session reads.
- The morning report and the review need neither the session nor the provider.

### Negative
- `/devteam:sprint`, `/devteam:architect` and `/devteam:fullstack` change their default behavior. A
  user who expects to be asked during execution has to choose `Run attended` or pass `--attended`;
  the CHANGELOG carries a behavior-change note.
- Work can end the night parked rather than done, when its first step meets a class-C item early.
- An arming expires after 30 minutes. A pre-flight that runs longer is re-armed by choosing
  `Autopilot — start now`; where chosen arming is unverified, the user types
  `/devteam:autopilot start`.
- The run spends tokens unattended. The time budget, the hard maximum, the continuation cap and the
  no-progress stop bound it; they do not make it cheap.
- On opencode a run continues past a stop only through the plugin's re-prompt; without it the run
  sits active with no turn running until the user is back (section 10, degraded mode).
- Several provider capabilities in section 10 rest on provider behavior that only a live session
  confirms.

### Neutral
- `session.waiting` is not raised while a run is active (ADR-0080, amended): the prompt is denied
  and nobody is waiting for it.
- Merge, deploy and release are never done under autopilot. Push and a draft PR are done only when
  authorized in the pre-flight.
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
