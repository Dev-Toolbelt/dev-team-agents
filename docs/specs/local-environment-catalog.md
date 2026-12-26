---
status: approved
touches: [backend]
depends_on: [docker-integration.md, teardown.md]
---

## Spec — Local environment catalog and remembered approval

### User Story
As a developer who starts and stops the same project many times, I want the project to remember how it runs and my machine to remember what I already approved, so that later runs neither search the docs again nor ask me the same question.

### Context
`/devteam:up` and `/devteam:down` repeat the whole discovery of docs, manifests and wrappers on every run. The plan is `docs/development/plan-local-environment-catalog.md`; the user approved its nine decisions on 2026-12-25.

#### Terms

- **Catalog**: the `environment` key of the committed `project.json`. It says how the project starts and stops. It is data, never permission.
- **Fresh / drifted / invalid / absent**: the catalog's sources did not change / changed / the catalog breaks a validation rule / there is none.
- **Approval**: this machine's record that the user accepted one exact start or stop of one checkout.
- **Plan digest**: the fingerprint of everything an approval is bound to.
- **Coverable flags**: `reuses_volumes`, `all_interfaces_port` and `build`. An approval may cover them once shown. No other compose risk flag can be covered.
- **Plain compose start**: a catalogued docker mode whose only step is `docker compose up -d`, with no wrapper and no setup step.

### Links
- **PRD rules**: none — no PRD; the decisions are in the plan
- **Contract**: `docs/specs/local-environment-catalog-contract.md`
- **Decision records**: ADR-0126 (catalog), ADR-0127 (remembered approval and sub-agent start)
- **Flow**: none — no desktop app or web UI

### Acceptance Criteria

#### Catalog

**Scenario S1: a healthy first start records the catalog**
- Given a bound checkout with no catalog and a documented start
- When `/devteam:up` runs, the user confirms and the health check passes
- Then the catalog is recorded in `project.json`, every other key there is unchanged, nothing is committed, and the user is told the file is not committed

**Scenario S2: a failed first start records nothing**
- Given a bound checkout with no catalog
- When the confirmed start fails its health check
- Then `project.json` is unchanged

**Scenario S3: invalid input is refused**
- Given a catalog with a multi-line or invisible character, a secret-looking value (a very short `-p<value>` or `--password=<value>` included), a path that is absolute on any platform, holds `..` or leaves the checkout through a symlink, or an unknown key
- When it is passed to `devteam environment record`
- Then the call is refused with the reason and the field, the refused value is not printed, and nothing is written

**Scenario S4: no documented stop is remembered as such**
- Given a catalog whose mode has an empty `stop`
- When `/devteam:down` runs
- Then it does not search the docs for a stop command, and uses the environment's own default way to stop

**Scenario S5: an older CLI ignores the catalog**
- Given a `project.json` with the `environment` key
- When a command that does not know the key reads or rewrites the file
- Then it works as before and the key is kept

#### Drift

**Scenario S6: changes that do not matter keep the catalog fresh**
- Given a fresh catalog
- When README text outside code blocks, a `package.json` key other than `scripts`, the line endings of a Makefile, the content of a compose file, or a block devteam itself manages in `CLAUDE.md` or `AGENTS.md` changes
- Then the state is still `fresh`

**Scenario S7: changes that matter are drift**
- Given a fresh catalog
- When a README code block, the `scripts` of a catalogued `package.json`, or a catalogued Makefile changes, or a catalogued source or compose file is removed
- Then the state is `drifted` and names the file

**Scenario S8: a new root file is reported**
- Given a fresh catalog
- When a run file or instruction file that was absent appears at the checkout root (a Markdown file only when it holds a code block of the project's own)
- Then the state is `drifted` and the file is listed as added; a new manifest in a nested folder is not detected

**Scenario S9: drift re-reads only what changed**
- Given a drifted catalog
- When `/devteam:up` runs
- Then only the changed and added files are read, the difference is shown, a question is asked, and the catalog is recorded again after a healthy start

**Scenario S10: refresh repeats the discovery**
- Given a fresh catalog
- When the user runs `/devteam:up refresh`
- Then the full discovery runs, and the catalog is recorded again after a healthy start

#### Binding

**Scenario S11: any bound change ends the approval**
- Given an approved start
- When one of these changes, alone: the checkout path, the mode, the service subset, a command or its order or folder, a script of the bound `package.json`, `packageManager`, a runner config file, a bound Makefile or its literal include, the compose configuration, a reused volume name, a published port, the contents of a build service's Dockerfile, or the matching `launch.json` entry
- Then `show` reports `approved: false` and a question is asked

**Scenario S12: start and stop are approved apart**
- Given an approved start and no approved stop
- When a stop is requested
- Then it is not approved

**Scenario S13: an unsupported command form always asks**
- Given a catalogued command that is a shell script, `just`, `task` or `Procfile`, uses a shell operator or substitution, or is a `make` target whose Makefile has a dynamic include, `$(shell …)`, `!=`, a `+` recipe line, a recursive `make`, a computed or wildcard target or any Docker Compose call
- When `show` or `request` reads it
- Then `ask` holds `unsupported_form`, and `request` creates no pending request

**Scenario S14: an unreadable Dockerfile always asks**
- Given a build service whose Dockerfile is outside the checkout, remote or unreadable
- When the start is shown
- Then `ask` holds `unreadable_dockerfile`

**Scenario S15: what the approval does not bind is stated**
- Given an approved start
- When application code, a dependency, or a file a Dockerfile copies in changes
- Then the approval still matches, and the user documentation says so

#### Provenance

**Scenario S16: choosing the exact option stores the approval**
- Given a pending request
- When the user picks `Run and remember on this machine` on an option that carries the CLI's exact text
- Then the approval is stored for that digest, and the next `show` of the same start reports `approved: true` with an empty `ask`

**Scenario S17: anything else stores nothing**
- Given a pending request
- When the user picks `Run once` or another option, the label or text was edited or translated, the request is over 30 minutes old, the answer comes from a sub-agent, or the text appears only in a quoted message or in another tool's output
- Then no approval is stored

**Scenario S18: a change after the request does not inherit the approval**
- Given a pending request
- When a bound file changes before the user answers
- Then the stored approval is for the old digest, and the changed start still asks

**Scenario S19: no command grants an approval**
- Given the `devteam environment` commands
- When each one runs in any form
- Then none adds an approval

**Scenario S20: direct writes are refused**
- Given an agent session
- When a file tool or a one-line shell command writes `environment-approvals.json`, or calls the hook's entry point
- Then the guard refuses it; reading the record and editing the framework's own sources of this feature pass

#### Always ask

**Scenario S21: a catalog that is not fresh asks**
- Given a catalog that is absent, drifted or invalid
- When a start or stop is shown
- Then `ask` holds the matching reason, even with a stored approval

**Scenario S22: setup steps ask**
- Given a mode with setup steps
- When a start is approved
- Then no setup step runs without its own question, and a missing `.env` with a template present puts `setup_needed` in `ask`; an approved start with an empty `ask` skips the setup steps without asking and names them in the report

**Scenario S23: risky shapes ask**
- Given a command, script or recipe that pipes into a shell, uses `sudo`, downloads, writes outside the checkout or runs `rm`
- When it is shown
- Then `ask` holds `risky_shape` and it cannot be remembered

**Scenario S24: other compose flags ask**
- Given a compose start with any risk flag other than the three coverable ones, `build_ssh`, `build_network_host` and `build_entitlements` included
- When it is shown
- Then `ask` holds `risk_flag` with that flag, even with a stored approval

**Scenario S25: the coverable flags are remembered once shown**
- Given a compose start with `reuses_volumes`, `all_interfaces_port` or `build`
- When the user accepts the option that names those flags
- Then the same start asks nothing more, and a new one of those flags asks again

**Scenario S26: removing data is never remembered**
- Given a stop that removes volumes, images, databases, caches or `.env`, directly or through a wrapper
- When it is shown
- Then `ask` holds `removes_data`, `request` refuses it, and it is asked as its own question

**Scenario S27: live conflicts ask**
- Given an approved start or stop
- When the port or project name is held by something else, or the native process was not started by this session
- Then the user is asked; a compose stack attributed to this checkout by label may still use its stop approval

**Scenario S28: several modes ask**
- Given a catalog with several modes and no mode named
- When exactly one of them is approved for this action
- Then that one is used; otherwise `ask` holds `mode_required`

**Scenario S29: an option that cannot show everything asks**
- Given commands or flags that do not fit the option text limit
- When `request` runs
- Then it is refused with `option_too_long`

#### Storage

**Scenario S30: the record stays on this machine**
- Given a stored approval
- When the project is committed, or the store is exported without its machine-local part
- Then the approval is in neither

**Scenario S31: worktrees keep their own approvals**
- Given an approval in the main checkout
- When the same start is shown in a worktree of it
- Then it is not approved there

**Scenario S32: forget revokes**
- Given approvals in a checkout and in its worktree
- When `devteam environment forget` runs for the checkout
- Then only that checkout's approvals and pending requests are gone; with `--all`, every one of the project is

**Scenario S33: a damaged record means no approval**
- Given an approval record that cannot be read or has a newer schema
- When a start is shown
- Then nothing is approved, a question is asked, and the file is not overwritten by a read

#### Sub-agent start

**Scenario S34: a clean plain compose start is allowed**
- Given a sub-agent that needs stopped containers, a fresh catalog with a plain compose start, no conflict, and a preview with a `config_digest` and empty `risks`
- When it follows the skill
- Then it runs only `devteam docker up --apply` with the previewed project and digest, and reports the stack, services, ports and checkout, that the stack was left running, and that `/devteam:down` stops it

**Scenario S35: coverable flags need the user's approval**
- Given the same case with `build`, `reuses_volumes` or `all_interfaces_port` in `risks`
- When `show` reports `approved: true` for that exact start with an empty `ask`
- Then the sub-agent may start it; otherwise it reports back

**Scenario S36: everything else goes back to the main conversation**
- Given any other flag, a wrapper, a setup step, a refusal, a conflict, a catalog that is not fresh, an unbound checkout or no `devteam` on `PATH`
- When a sub-agent finds the containers stopped
- Then it starts nothing and reports back

**Scenario S37: a sub-agent never stops, restarts or approves**
- Given a sub-agent in any state
- When it follows the skill
- Then it never stops, restarts or cleans a stack, never starts named services, and never creates an approval; a denied or unanswered provider prompt is a "no" that it does not retry another way

**Scenario S38: a second start of the same stack waits**
- Given `devteam docker up --apply` running for a compose project
- When a second one is called for the same compose project
- Then it is refused with `up_in_progress` and starts nothing, and the caller waits a bounded time and reuses the stack; a start of a different compose project is not blocked, and a lock left by a dead process does not block for longer than 30 seconds

#### Flows

**Scenario S39: a cached, approved run reads no docs**
- Given a fresh catalog and an approved start
- When `/devteam:up` runs
- Then no doc is read and no question of ours is asked about the start; the exact commands, their source and "approved on this machine on `<date>`" are printed before anything runs. The offer to open the running web UI at the end stays

**Scenario S40: a cached run that is not approved asks once**
- Given a fresh catalog with no approval
- When `/devteam:up` runs
- Then no doc is read and one question offers the run, the run to remember when it can be remembered, and any other mode

**Scenario S41: `down` can come first**
- Given no catalog
- When `/devteam:down` runs
- Then discovery covers start and stop, and the catalog is recorded after the stop or when nothing is running; if the sources disagree about how to start, nothing is recorded

**Scenario S42: a cached start that fails offers a rediscovery**
- Given a fresh catalog
- When its start fails
- Then the redacted error is shown and a rediscovery is offered

**Scenario S43: other flows read and never record**
- Given the Visual Check Gate, the layout capture or `release-qa`
- When one of them needs the environment
- Then it reads the catalog and honors an approval, and never records the catalog

**Scenario S44: nothing records what is running**
- Given a stack started by an earlier session
- When `/devteam:down` runs
- Then its targets come from live state, not from the catalog or the approval

**Scenario S45: without `devteam` today's flow runs**
- Given no `devteam` on `PATH`
- When `/devteam:up` or `/devteam:down` runs
- Then it works as before, and nothing is catalogued or remembered

**Scenario S46: autopilot starts with the environment up**
- Given a plan whose steps need the environment
- When the autopilot pre-flight runs
- Then it asks for the environment to be up before the run; during a run, a Docker start that needs a provider prompt is denied and logged

#### Single point

**Scenario S47: no raw local start or stop outside the skill**
- Given the shipped agents, commands and skills
- When they are scanned for a raw local start or stop
- Then every match is in a named allowlist

**Scenario S48: a plain-language request reaches the commands**
- Given a project with the current routing block
- When the user asks to start or stop the project in their own words
- Then the block sends the request to `/devteam:up` or `/devteam:down`

#### Provider parity

**Scenario S49: ask rules on every provider**
- Given each provider in `ALL_PROVIDERS`
- When its rules are rendered
- Then `devteam environment record` asks, `show`, `request` and `forget` do not, and the existing Docker rules are byte-identical

**Scenario S50: capture on every provider**
- Given each provider's own question payload, and one from a sub-agent
- When the hook reads it
- Then the exact choice is stored for the main session and nothing is stored for the sub-agent

**Scenario S51: no captured answer means asking**
- Given a session with no question tool, or one whose hook payload has no final answer
- When the user accepts a start
- Then it runs, nothing is remembered, and the next run asks again

### Out of Scope
- A record of what is running
- Any change to the existing provider ask rules
- The desktop app, apart from showing a refusal it receives
- Deploy flows, self-hosted tool setup, on-device mobile dev servers and third-party skills
- `/devteam:teardown`
- Starting a worktree's isolated stack for the first time (`docker-isolation.md` owns it)

### Dependencies
- **Depends on**: `docker-integration.md` (preview, digest, risks), `teardown.md` (current Docker surface)
- **Blocks**: none

### Amendment Log
- 2026-12-25 | orchestrator | S22: an approved start skips the setup steps and names them in the report; S39: "no question" covers the start, and the offer to open the web UI stays | the user decided both after step 3 found S22 and S39 in tension
- 2026-12-26 | backend-developer | S39 ending: the open-page offer and the question about documenting an inferred command go in one question-tool call, open-page first | user decision
- 2026-12-26 | backend-developer | S6 and S8: blocks devteam manages in `CLAUDE.md`/`AGENTS.md` are not drift, and a new Markdown file with no command block is not added | user decision in the final review
- 2026-12-26 | backend-developer | S13: a `make` command that reaches Docker Compose, and a computed or wildcard make target, are unsupported | user decision and re-review
