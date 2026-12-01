---
status: approved
touches: [backend, frontend]
depends_on: [prompt-recall.md, v4-app-and-distribution.md]
---

## Spec — Local Docker integration

### User Story
As a developer whose projects and worktrees run compose stacks on my machine, I want one command, read by me, my agents and the desktop app, that says which stacks belong to which checkout, whether they are healthy, what they cost on disk and which are left over, so that nobody guesses, starts a duplicate stack, or stops another checkout's stack by mistake.

### Context
`skills/devops/local-environment/SKILL.md` (compose project identity, start, stop), `skills/shared/worktree/references/docker-isolation.md` (isolated `-wt-` stacks per worktree, ADR-0061) and `skills/devops/docker-dev/SKILL.md` describe how agents work with Docker today, but each agent re-derives the stack identity and state by hand. This spec adds a `devteam docker` subcommand that is the single answer to those questions, for the terminal, the chat flows (`/devteam:up`, `/devteam:down`), the session-start hint and a new Environment tab in the desktop app.

#### Terms

- **Attributed stack** — a compose project whose `com.docker.compose.project.working_dir` label resolves to a bound checkout, or to a worktree location of a bound checkout. Attribution is by that label, never by the project name alone.
- **Isolated stack** — a stack named `<base-project>-wt-<context>-<brief-title>` per docker-isolation.
- **Worktree location** — a path, compared component by component, under `<checkout>/<worktree_path>` (the `worktree_path` preference, default `.worktrees`) of a bound checkout.
- **Orphan stack** — an isolated stack, named from that checkout, whose worktree directory is known to be gone: it does not exist (an unreadable or unmounted path is not "gone"), the checkout itself is readable, and git no longer lists the worktree or lists it as prunable.
- **Local engine** — an engine reached through a local socket or named pipe, or a `tcp://` endpoint on a loopback address. An `ssh://` endpoint or a non-loopback `tcp://` endpoint is a **remote context**.
- **Write command** — `stop` and `clean --apply`. Every other `devteam docker` command is a read command.

#### Engines

Any Docker-compatible CLI with Compose v2 (Docker Desktop, OrbStack, Colima, Rancher Desktop, a native Linux engine). Podman is not supported.

#### Safety invariants (hold for every scenario)

- No command acts on a container, network or volume that is not part of an attributed stack.
- No command prints a container's full environment, and no output carries an environment value.
- No command runs `sudo`, mounts the Docker socket, prunes globally, or removes images.
- `stop` never removes volumes.

### Links
- **PRD rules**: none — no PRD (development layout)
- **Contract**: `docs/specs/docker-integration-contract.md` (software-architect; the spec-gate Gate Rule fires: two layers and a new CLI surface)
- **Flow**: none — one tab in the existing per-project app view; its confirmations are stated in S56–S57

### Acceptance Criteria

#### F1 — status

**Scenario S1: stacks of the current checkout**
- Given a bound checkout with one running compose stack attributed to it
- When the user runs `devteam docker status --path <checkout>`
- Then the output lists that stack with each service's state, health (healthy, unhealthy, starting, or none when the service has no health check), published ports and uptime

**Scenario S2: ports bound on all interfaces are flagged**
- Given a service that publishes a port on `0.0.0.0` or `::`, and another that publishes on `127.0.0.1`
- When `status` runs
- Then the first port is flagged as reachable from other machines and the second is not

**Scenario S3: worktrees are listed per checkout**
- Given a bound checkout whose main stack runs and one of whose worktrees runs an isolated stack
- When `status --path <checkout>` runs
- Then both stacks are listed, each under the checkout or worktree it belongs to

**Scenario S4: every bound checkout**
- Given three bound checkouts, two of them with running stacks
- When `status --all` runs
- Then the stacks of the two are listed under their checkouts and the third is shown with no running stack

**Scenario S5: orphans on request**
- Given an orphan stack of a bound checkout
- When `status --orphans` runs
- Then the orphan is listed, marked as orphan, with the worktree path that no longer exists; without `--orphans` it is not listed

**Scenario S6: same project name, another checkout**
- Given two checkouts both in a folder named `app`, and a running stack `app` whose working_dir is the other checkout
- When `status --path <this checkout>` runs
- Then the `app` stack is not shown as belonging to this checkout

**Scenario S7: Docker absent or daemon down**
- Given no Docker CLI on the PATH, or a Docker CLI whose daemon is not reachable
- When any read command runs (`status`, `project`, `doctor`, `usage`, `logs`, `clean` without `--apply`)
- Then it exits 0 and reports Docker as unavailable with the reason (not installed, or not running)

**Scenario S8: permission denied on the socket**
- Given a daemon that is running but whose socket the user is not allowed to open
- When any command runs
- Then it reports a permission denial, never "not running", and does not retry with elevated rights

**Scenario S9: remote context on a read**
- Given the active engine endpoint is a remote context
- When a read command runs
- Then it runs and its output carries a warning naming the remote endpoint

#### F2 — project

**Scenario S10: default name in a main checkout**
- Given a bound checkout in folder `MyApp` with a compose file and no stack named `myapp` running anywhere
- When `devteam docker project --path <checkout>` runs
- Then it reports the project name `myapp` and the compose config files it found

**Scenario S11: name taken by another checkout**
- Given a running stack named `myapp` whose working_dir is a different checkout
- When `project --path <this checkout>` runs
- Then it reports a name unique to this checkout, `<folder>-<short hash of its resolved path>`, and says the default name was taken and by which path

**Scenario S12: inside a worktree with an isolated stack**
- Given a worktree `auth/add-oauth` of the `myapp` checkout that has an isolated stack or its isolation override file
- When `project --path <worktree>` runs
- Then it reports `myapp-wt-auth-add-oauth` and the config files including the worktree override

**Scenario S13: no compose configuration**
- Given a checkout with no compose file
- When `project` runs
- Then it exits 0 and reports that the checkout has no compose project

**Scenario S14: the resolver is the single source**
- Given `/devteam:up`, `/devteam:down`, `stop`, `logs` and the app tab acting on the same checkout
- When each needs the project name
- Then each uses the name `project` reports for that checkout

#### F3 — doctor

**Scenario S15: healthy engine**
- Given a reachable local engine with Compose v2
- When `devteam docker doctor` runs
- Then it reports the daemon as reachable, the engine product (Docker Desktop, OrbStack, Colima, Rancher Desktop, or other), the active context, the Compose version and the free disk space of the engine's storage

**Scenario S16: Compose v2 missing**
- Given a Docker CLI with only the legacy `docker-compose` or no Compose at all
- When `doctor` runs
- Then it reports Compose v2 as missing and names it as required

**Scenario S17: low engine disk**
- Given a native engine whose storage is nearly full
- When `doctor` runs
- Then it reports the free space as a warning
- And on a VM-backed engine (Docker Desktop, OrbStack, Colima, Rancher Desktop) it reports the free space as not readable plus the space used, and no container is started to measure it

**Scenario S18: port conflict**
- Given the project's compose configuration publishes port 5432 and that port is already held by another container or a host process
- When `doctor --path <checkout>` runs
- Then it reports the conflict and names the holder: the container and its compose project, or the process name and PID; a holder it cannot identify is reported as unknown, never guessed

**Scenario S19: each failure is distinct**
- Given, in turn, Docker not installed, daemon not running, socket permission denied, and a remote context
- When `doctor` runs
- Then each case is reported under its own reason, and `doctor` exits 0

#### F4 — orphan detection

**Scenario S20: an isolated stack whose worktree was removed**
- Given an isolated stack `myapp-wt-auth-add-oauth` whose working_dir is a worktree location of the bound `myapp` checkout, and that directory no longer exists
- When orphan detection runs (through `status --orphans`, `clean --orphans`, or the session-start hint)
- Then the stack is reported as an orphan of `myapp`

**Scenario S21: a live worktree is not an orphan**
- Given an isolated stack whose worktree directory exists
- When orphan detection runs
- Then the stack is not reported as an orphan

**Scenario S22: an unattributed `-wt-` stack is not an orphan**
- Given a stack whose name contains `-wt-` but whose working_dir is not a worktree location of any bound checkout
- When orphan detection runs
- Then it is not reported as an orphan and no command acts on it

#### F5 — usage

**Scenario S23: disk by bound project**
- Given images, volumes and build cache created by the stacks of two bound projects
- When `devteam docker usage` runs
- Then it reports, per bound project, the disk used by images, volumes and build cache, attributed through compose labels, and a reclaimable estimate

**Scenario S24: usage that belongs to no bound project**
- Given disk used by images and volumes that carry no label attributing them to a bound checkout
- When `usage` runs
- Then that disk is reported as a single unattributed total, not split across projects

**Scenario S25: report only**
- Given any engine state
- When `usage` runs
- Then nothing is removed, stopped or pruned

#### F6 — logs

**Scenario S26: bounded output**
- Given a service of this checkout's stack with a long log
- When `devteam docker logs <service> --path <checkout>` runs without `--tail`
- Then a default line limit applies, and a `--tail` above the maximum the contract sets is capped and the output says so

**Scenario S27: since and errors**
- Given a service log with mixed levels
- When `logs <service> --since 10m --errors` runs
- Then only lines from the last 10 minutes that are error-level are returned

**Scenario S28: secrets are redacted**
- Given a log line that contains a token, password or connection string with credentials
- When `logs` returns it
- Then the secret is masked with the credential-guard patterns before it is printed

**Scenario S29: only attributed services**
- Given a service name that exists in another checkout's stack but not in this checkout's
- When `logs <service> --path <this checkout>` runs
- Then it reports that this checkout has no such service and prints no log

#### F7 — session-start hint

**Scenario S30: running stacks and orphans at session start**
- Given this project has a running stack and one orphan worktree stack
- When a session starts
- Then a hint through the context-hints channel names the running stack and the orphan, and points to `/devteam:down orphans`

**Scenario S31: caps shared with the channel**
- Given more running stacks and orphans than fit, plus other pending hints
- When hints are delivered
- Then at most 5 lines are delivered in total, with the remainder summarized as a count

**Scenario S32: nothing to say, or Docker unavailable**
- Given no running stack and no orphan, or Docker absent, down or denied
- When a session starts
- Then no Docker hint is delivered and session start is not delayed

**Scenario S33: delivery on every provider**
- Given a project bound for each provider in `ALL_PROVIDERS` (today `claude`, `opencode`, `codex`)
- When a session starts with a running stack
- Then the hint reaches the session through that provider's context-hints delivery path

#### F8 — stop and clean

**Scenario S34: stop keeps data**
- Given this checkout's stack is running
- When `devteam docker stop --path <checkout>` runs
- Then the stack is brought down with its own project name and config files, its volumes are kept, and the output lists what stopped

**Scenario S35: stop never touches another checkout's stack**
- Given a running stack with the same project name whose working_dir is another checkout, and no stack attributed to this checkout
- When `stop --path <this checkout>` runs
- Then nothing is stopped and the output says this checkout has no running stack

**Scenario S36: stop on an unbound checkout**
- Given a path that is not a bound checkout
- When `stop --path <path>` runs
- Then it is refused with that reason and nothing is stopped

**Scenario S37: clean previews by default**
- Given two orphan stacks
- When `devteam docker clean --orphans` runs without `--apply`
- Then it lists each orphan stack with the containers and networks it would remove and the volumes it would keep, and changes nothing

**Scenario S38: clean applies without volumes**
- Given the same two orphan stacks
- When `clean --apply --orphans` runs
- Then both stacks are brought down, their volumes are kept, and the output lists what was removed

**Scenario S39: clean with volumes, orphan only**
- Given one orphan stack with named volumes
- When `clean --apply --orphans --volumes --project <that stack>` runs and the volume removal was confirmed as its own question
- Then that orphan's volumes are removed together with its stack

**Scenario S40: volumes are never removed from a live or non-isolated stack**
- Given an isolated stack whose worktree still exists, and a main (non `-wt-`) stack
- When `clean --apply --orphans --volumes` runs
- Then neither stack nor any of their volumes is touched

**Scenario S61: same isolated name in two checkouts**
- Given two bound checkouts with the same folder name, an orphan `-wt-` stack of the first and a stack of the second carrying the same project name
- When `clean --apply --orphans --volumes` runs
- Then the orphan is skipped as sharing its project name with another checkout, and nothing of either stack is removed

**Scenario S41: provider ask rule gates writes**
- Given a project bound for each provider in `ALL_PROVIDERS`
- When an agent runs `devteam docker stop` or `devteam docker clean --apply --orphans`
- Then the provider asks the user before the command runs; `status`, `project`, `doctor`, `usage`, `logs` and `clean` without `--apply` run without asking

**Scenario S42: non-canonical command line is refused**
- Given an option placed before the `docker` word, such as `devteam --path . docker stop`
- When it runs
- Then it is refused, nothing is changed, and the output names the canonical form `devteam docker stop --path .`

**Scenario S43: remote context refuses writes**
- Given the active engine endpoint is a remote context
- When `stop` or `clean --apply` runs
- Then it is refused with the remote endpoint named, and nothing is changed

**Scenario S44: Docker unavailable on a write**
- Given Docker absent, the daemon down, or the socket denied
- When `stop` or `clean --apply` runs
- Then it reports the reason and changes nothing

#### Attribution edge cases

**Scenario S45: Windows-style working_dir**
- Given a Windows host and a stack whose working_dir label reads `C:\Users\dev\app` while the bound checkout is recorded as `c:/Users/dev/app`
- When any command attributes stacks
- Then the stack is attributed to that checkout (drive letter, case and separators compared the way Windows paths compare)

**Scenario S46: Windows-style label on a non-Windows host**
- Given a macOS or Linux host and a stack whose working_dir label is a Windows-style path
- When any command attributes stacks
- Then the stack is not attributed to any bound checkout and no write command acts on it

**Scenario S47: symlinked checkout path**
- Given a bound checkout reached through a symlink, and a stack whose working_dir label holds the resolved path
- When any command attributes stacks
- Then the stack is attributed to that checkout

**Scenario S48: containers without compose labels**
- Given a running container started with plain `docker run`, carrying no compose labels
- When any command runs
- Then it is never shown as part of a project and no write command acts on it

**Scenario S49: environment values never printed**
- Given a container whose environment holds a secret
- When `status`, `project`, `doctor`, `usage` or `logs` runs
- Then no output contains any environment value of that container

#### Chat surface

**Scenario S50: `/devteam:up` reuses a running stack**
- Given this checkout's stack is already running and healthy
- When the user runs `/devteam:up`
- Then the flow reads `status`, reports the running stack and its loopback URLs, and starts nothing

**Scenario S51: `/devteam:down orphans`**
- Given orphan stacks of this project
- When the user runs `/devteam:down orphans`
- Then the flow shows the `clean --orphans` preview, asks for confirmation, runs `clean --apply --orphans` with the confirmed stacks on a yes, and asks volume removal as its own separate question

**Scenario S52: no new slash command**
- Given the installed command set
- When this feature ships
- Then no new `/devteam:*` command exists; the chat surface is `/devteam:up` and `/devteam:down`

#### F9 — desktop app Environment tab

**Scenario S53: status table**
- Given a bound project with a running stack
- When the user opens the project's Environment tab
- Then it shows a table of stacks and services with state, health, ports and uptime, taken from `devteam docker status`

**Scenario S54: loopback port links only**
- Given a service publishing ports
- When the tab renders them
- Then each port links to a loopback address only, and a port bound on all interfaces carries the flag from S2

**Scenario S55: logs and disk usage**
- Given a running service
- When the user opens its logs or the disk view
- Then the logs come from `devteam docker logs` (bounded, redacted) and the disk view from `devteam docker usage`

**Scenario S56: stop with confirmation**
- Given a running stack
- When the user clicks Stop
- Then a confirmation dialog names the stack and says volumes are kept, and only a confirmed dialog runs `devteam docker stop`

**Scenario S57: clean orphans with confirmation**
- Given orphan stacks
- When the user clicks Clean orphans
- Then the dialog shows the `clean --orphans` preview; a confirm runs `clean --apply --orphans` for exactly the confirmed stacks; the confirmation dialogs are the app's own native dialogs, not page content; volume removal is a separate, unchecked-by-default choice with its own confirmation

**Scenario S58: no start from the app**
- Given any stack state
- When the Environment tab renders
- Then it offers no control to start a stack

**Scenario S59: unavailable engine or remote context in the app**
- Given Docker absent, down, denied, or a remote context
- When the tab renders
- Then it shows the reason from the CLI, and on a remote context the Stop and Clean orphans buttons are disabled with that reason

**Scenario S60: every action goes through the CLI**
- Given any read or action in the tab
- When it runs
- Then it is a `devteam docker` call; the app never calls the Docker engine directly

### Out of Scope
- Starting a stack from the app or from `devteam docker` (stays in `/devteam:up`)
- Podman and any engine without a Docker-compatible CLI
- Acting on a remote engine
- Removing images, global prune, or any cleanup of resources not attributed to a bound checkout
- Removing volumes of a live or non-isolated stack
- A new slash command
- Production or deploy concerns (`skills/devops/docker-prod/SKILL.md`)

### Dependencies
- **Depends on**: `prompt-recall.md` (context-hints channel, F7); `v4-app-and-distribution.md` (CLI `--json` as the app's contract, F9)
- **Blocks**: none

### Amendment Log
