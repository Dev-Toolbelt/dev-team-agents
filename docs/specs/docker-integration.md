---
status: approved
touches: [backend, frontend]
depends_on: [prompt-recall.md, v4-app-and-distribution.md]
---

## Spec — Local Docker integration

### User Story
As a developer whose projects and worktrees run compose stacks on my machine, I want one command, read by me, my agents and the desktop app, that says which stacks belong to which checkout, whether they are healthy, what they cost on disk and which are left over, so that nobody guesses, starts a duplicate stack, or stops another checkout's stack by mistake.

### Context
`skills/devops/local-environment/SKILL.md` (compose project identity, start, stop), `skills/shared/worktree/references/docker-isolation.md` (isolated `-wt-` stacks per worktree, ADR-0061) and `skills/devops/docker-dev/SKILL.md` describe how agents work with Docker today, but each agent re-derives the stack identity and state by hand. This spec adds a `devteam docker` subcommand that is the single answer to those questions, for the terminal, the chat flows (`/devteam:up`, `/devteam:down`), the session-start hint and a new Docker tab in the desktop app.

#### Terms

- **Attributed stack** — a compose project whose `com.docker.compose.project.working_dir` label resolves to a bound checkout or a worktree location of one, or lies inside one; it belongs to the deepest of those roots that contains it (ADR-0085). Attribution is by that label, never by the project name alone.
- **Isolated stack** — a stack named `<base-project>-wt-<context>-<brief-title>` per docker-isolation.
- **Worktree location** — a path, compared component by component, under `<checkout>/<worktree_path>` (the `worktree_path` preference, default `.worktrees`) of a bound checkout.
- **Orphan stack** — an isolated stack, named from that checkout, whose worktree directory is known to be gone: it does not exist (an unreadable or unmounted path is not "gone"), the checkout itself is readable, and git no longer lists the worktree or lists it as prunable.
- **Local engine** — an engine reached through a local socket or named pipe, or a `tcp://` endpoint on a loopback address. An `ssh://` endpoint or a non-loopback `tcp://` endpoint is a **remote context**.
- **Compose file mapping** — the `docker.compose_files` list in the committed `project.json`: compose files inside the checkout. A valid mapping is used even when the checkout root holds a compose file; an invalid one is used for nothing and never falls back to the root file (ADR-0085, amended 2026-12-01).
- **Files in use** — the discovery files a command acts with: the mapped files or the root compose file, plus the root override file and the worktree file when they are appended.
- **Live output** — the lines Compose writes while `up --apply` or `down` runs, sent as they arrive when `--stream` is given. Each line is sanitized and capped, and a run emits a bounded number of them.
- **Write command** — `stop`, `clean --apply`, `up --apply`, `down` and `map --apply`. Every other `devteam docker` command, `up` without `--apply` included, is a read command.

#### Engines

Any Docker-compatible CLI with Compose v2 (Docker Desktop, OrbStack, Colima, Rancher Desktop, a native Linux engine). Podman is not supported.

#### Safety invariants (hold for every scenario)

- No command acts on a container, network or volume that is not part of an attributed stack.
- No command prints a container's full environment, and no output carries an environment value.
- No command runs `sudo`, mounts the Docker socket, prunes globally, or removes images.
- `stop` and `down` never remove volumes or images.
- `up` never forces a build, a pull or a recreate (no `--build`, `--pull`, `--force-recreate`).
- Live output passes through the same sanitizer as every other output: no raw Compose line reaches the terminal, an agent or the app.
- The compose files of this checkout's running stack are never changed under it: `down` must act with the files that started the stack.

### Links
- **PRD rules**: none — no PRD (development layout)
- **Contract**: `docs/specs/docker-integration-contract.md` (software-architect; the spec-gate Gate Rule fires: two layers and a new CLI surface)
- **Flow**: none — one tab in the existing per-project app view; its confirmations are stated in S56–S57 and S76–S77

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

**Scenario S72: one port row per published port**
- Given a service whose port 8080 is published on both `0.0.0.0` and `[::]` to container port 80/tcp
- When `status` runs
- Then the service lists one port 8080 → 80/tcp, flagged as reachable from other machines, and the warnings carry one line for it, not two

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
- When `devteam docker usage --full` runs
- Then it reports, per bound project, the disk used by containers, images and volumes, attributed through compose labels, the build cache, and a reclaimable estimate

**Scenario S24: usage that belongs to no bound project**
- Given disk used by images and volumes that carry no label attributing them to a bound checkout
- When `usage` runs
- Then that disk is reported as a single unattributed total, not split across projects

**Scenario S25: report only**
- Given any engine state
- When `usage` runs
- Then nothing is removed, stopped or pruned

**Scenario S73: usage answers quickly by default**
- Given an engine with large volumes, on which reading every volume's size takes longer than the app waits for a read
- When `devteam docker usage` runs without `--full`
- Then it answers within its own deadline with, per bound project, the size of its containers and of the images it built and how many volumes it has, and it reports volume sizes, build cache and the reclaimable estimate as not measured, never as zero

**Scenario S74: usage past its deadline**
- Given an engine that does not answer the quick reads within the deadline the contract sets
- When `usage` runs without `--full`
- Then it reports a timeout as the reason and returns before the app gives up on it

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

#### F10 — up and down

**Scenario S62: up previews by default**
- Given a bound checkout with a compose file and no stack
- When the user runs `devteam docker up --path <checkout>`
- Then it lists the compose files it found in the checkout, the local files they include or extend, the project name, a digest of the evaluated configuration, the services that would start and every risky setting of S84, and nothing starts

**Scenario S63: up starts the checkout's stack**
- Given the same checkout
- When `devteam docker up --apply --path <checkout> --project <the previewed name> --expect <the previewed digest>` runs
- Then the stack starts detached with the files and name the preview showed, on the local engine, without forcing a build, a pull or a recreate, and the output lists the services that run

**Scenario S64: up restarts a worktree stack from its own folder**
- Given an isolated worktree stack of this checkout whose containers exist but are stopped
- When `up --apply --path <checkout> --project <that stack>` runs
- Then the compose files are the ones found in that worktree's folder (its worktree override included), never a path read from a container label, and only that stack starts

**Scenario S65: up acts only on what was previewed**
- Given a project name that is neither a stack of this checkout or its worktrees nor this checkout's own project name, or one that changed after the preview
- When `up --apply --path <checkout> --project <name>` runs
- Then it is refused with the valid project names listed, and nothing starts

**Scenario S66: up refuses a name another checkout uses**
- Given another checkout's containers, running or stopped, carry the project name this checkout would start
- When `up` runs, with or without `--apply`
- Then it is refused as sharing its project name with another checkout, and nothing of either stack changes

**Scenario S67: up without a folder or a compose file**
- Given a stack whose worktree folder is gone, or a working folder with no compose file
- When `up` runs for it
- Then it is refused with that reason (an orphan points to `clean --orphans`), and nothing starts

**Scenario S79: up shows leftover volumes under the name as a risk**
- Given volumes or networks labelled with the project name this checkout would start, and no container of this checkout carrying that name (this checkout's own stack was taken down, or another checkout's stack is down)
- When `up` runs, with or without `--apply`
- Then the preview lists a `reuses_volumes` risk naming them, first in the risk list, and the stack starts only on the user's confirmation; it is not refused

**Scenario S80: up refuses a name another checkout or worktree resolves to**
- Given another registered checkout, or a worktree git lists, whose project name resolves to the same name as this checkout's
- When `up` runs, with or without `--apply`
- Then it is refused as sharing its project name with that checkout, and nothing starts

**Scenario S81: up does not start a worktree that has no containers**
- Given `--path` is a worktree whose isolated stack has no containers left
- When `up` runs, with or without `--apply`
- Then it is refused as a worktree not started yet, pointing to the worktree Docker isolation guide, and nothing starts

**Scenario S82: up starts only the configuration that was previewed**
- Given a preview that returned a configuration digest, and a compose file, an included file or an `.env` value that changed after it
- When `up --apply` runs with that digest, or without `--expect`
- Then the first is refused as a changed configuration and the second as a missing digest, and nothing starts in either

**Scenario S83: up refuses a remote include or extends**
- Given a compose file whose `include` or a service's `extends` names a git, `oci://`, `http(s)://` or other `://` reference
- When `up` runs, with or without `--apply`
- Then it is refused naming the references, Compose never evaluates the configuration, and nothing is fetched or starts

**Scenario S84: up flags every risky setting it can read**
- Given services with any of: privileged mode; a bind of `/`, the Docker socket, another socket, a named pipe, `$HOME`, `/etc`, `/proc`, `/sys`, `/dev`, `/root`, `/boot` or `/var/lib/docker`, or any other path outside the working folder; a volume whose driver binds a host device; devices; added capabilities; an unconfined security option; host network, PID, IPC, UTS, user or cgroup namespace, or one shared with another container or service; a build context, build SSH, host build network or build entitlements; a privileged lifecycle hook; a port on all interfaces
- When `up` previews
- Then each one appears as a risk with its service and the value that triggered it, in a stable order

**Scenario S68: down brings one stack down and keeps its data**
- Given this checkout's stack and one of its worktree stacks both running
- When `devteam docker down --path <checkout> --project <the worktree stack>` runs
- Then only that stack is brought down, with the files found in its own folder; its volumes and images are kept, and the other stack keeps running

**Scenario S69: down refuses what it cannot attribute**
- Given a project name that is not a stack of this checkout or its worktrees, a stack whose name another checkout also uses, or an orphan stack
- When `down --path <checkout> --project <name>` runs
- Then it is refused with the reason (the valid names, the shared name, or `clean --orphans` for the orphan), and nothing changes

**Scenario S70: canonical form, remote context and unavailable engine on up and down**
- Given `devteam docker up --path . --apply`, or a remote context, or Docker absent, down or denied
- When `up --apply` or `down` runs
- Then the first is refused naming `devteam docker up --apply --path .`, the second names the remote endpoint, the third reports the reason, and nothing changes in any of them

**Scenario S71: provider ask rules gate up and down**
- Given a project bound for each provider in `ALL_PROVIDERS`
- When an agent runs `devteam docker up --apply …` or `devteam docker down …`
- Then the provider asks the user before the command runs; `devteam docker up` without `--apply` runs without asking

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

#### F11 — compose files outside the root

**Scenario S85: stack started from a mapped subfolder**
- Given a bound checkout with no compose file at its root, a mapping to `infra/compose.dev.yml`, and a stack started from that file, so its working_dir label reads `<checkout>/infra`
- When `status` runs, or the user stops or brings down that stack
- Then the stack is listed under that checkout with the mapped file in its compose files, and `stop`, `down` and the app's Up and Down act on it

**Scenario S86: the deepest worktree wins**
- Given a bound main checkout and a worktree of it under `<main>/.worktrees/<x>`, and a stack whose working_dir lies inside that worktree
- When any command attributes stacks
- Then the stack belongs to the worktree, not to the main checkout, and a stack started at the main checkout root still belongs to the main checkout

**Scenario S87: a contained stack with no matching compose file is skipped**
- Given a stack whose working_dir lies inside a bound checkout but is not the folder of that checkout's first compose file (for example started by hand from `tools/`)
- When the user runs `stop` for the checkout or `down` for that stack
- Then the stack is reported as skipped with reason `no_compose_files` and a message, no compose command runs for it, and the skip alone does not make the command fail

**Scenario S88: compose files in a subfolder are suggested, not used**
- Given a bound checkout with no root compose file, no mapping, and `infra/compose.dev.yml` and `infra/compose.prod.yml`
- When `devteam docker project` runs
- Then it reports no compose project, `files_source: none`, and both files as candidates; no command uses a candidate until the user maps it

**Scenario S89: mapping the compose files**
- Given a bound checkout
- When the user or the app runs `devteam docker map --apply --path <checkout> --file infra/compose.dev.yml`
- Then `project.json` gains `docker.compose_files: ["infra/compose.dev.yml"]`, every other key is unchanged, and the file is not committed; `--clear` removes the mapping; an absolute path, a `..`, a file outside the checkout or a non-YAML file writes nothing; a non-canonical command line is refused; on every provider the apply form asks before it runs, and the app sends it only with its window focused

**Scenario S90: an invalid mapping is reported**
- Given a `project.json` whose mapping names a file that no longer exists or lies outside the checkout
- When `devteam docker project` runs
- Then it reports `files_source: invalid` with the entries and the reason, uses no compose file, and offers the subfolder candidates

#### F12 — live output of up and down

**Scenario S91: up streams compose output**
- Given a checkout whose `up` preview the user confirmed
- When `devteam docker up --apply --path <checkout> --project <name> --expect <digest> --stream --json` runs
- Then stdout is JSON Lines: an `output` event for each line Compose writes (stdout and stderr merged) while it runs, then one `result` event carrying the same `up` body as without `--stream` plus `output_lines` and `output_dropped`; the exit code is the one the run would have without `--stream`; without `--json` the lines print as plain text, then the usual summary; `--stream` without `--apply` is refused with `stream_requires_apply` (exit 2) and nothing starts

**Scenario S92: down streams compose output**
- Given an attributed stack of this checkout or one of its worktrees
- When `devteam docker down --path <checkout> --project <name> --stream --json` runs
- Then the lines Compose writes arrive as `output` events while it runs, and the last line is a `result` event with the same `down` body as without `--stream` plus `output_lines` and `output_dropped`, with the same exit code

**Scenario S93: output lines are sanitized, capped and counted**
- Given Compose writes ANSI colour codes, other control characters, a secret-looking token, a line longer than 500 characters, blank lines, and more than 5000 lines in one run
- When `up --apply --stream` or `down --stream` emits them
- Then each emitted line has the escapes and control characters removed and the token redacted, is cut to 500 characters, blank lines are not emitted, and after 5000 `output` events the rest are counted in `output_dropped` and not emitted

**Scenario S94: a refusal before compose starts is one line**
- Given an `up --apply --stream` or `down --stream` that is refused before Compose runs (for example `config_changed`, `shared_project_name`, `unknown_project`, `non_canonical`, a remote context or Docker unavailable)
- When it runs with `--json`
- Then stdout holds one compact line, the error document the command prints today, with today's exit code, and no `output` event

**Scenario S95: the log stays below the card until closed**
- Given the user confirmed Up or Down for a stack in the Docker tab, or Up for a checkout with no stack
- When Compose runs and ends
- Then a log panel below that stack card (or below the no-stack Up) shows the lines as plain text while they arrive, headed `Starting <name>…` or `Taking down <name>…`; it follows the newest line unless the user scrolled up, keeps the last 500 lines and says how many earlier lines are not shown, ends with the result summary, and stays visible until the user closes it

#### F13 — compose files strip and precedence

**Scenario S96: the strip shows the files in use and their source**
- Given a bound project whose `devteam docker project` read has `files_source` `root` or `mapped`
- When the Docker tab renders
- Then a "Compose files" strip lists `files_in_use`, labelled `Project root` or `Mapped in project.json`, with a Change button that opens the mapping dialog; with `invalid` or `none` the tab shows the cards of S88 and S90 instead

**Scenario S97: a mapping wins over the root file**
- Given a checkout with a root `compose.yaml` and a valid mapping to `infra/compose.dev.yml`
- When `devteam docker project` runs, or `up`, `down` or `stop` resolves its compose files
- Then `files_source` is `mapped`, the mapped file is used (with the root override and the worktree file appended when present) and the root `compose.yaml` is not, and `root_file` is `compose.yaml`; with an invalid mapping no file is used and the root file is not taken in its place

**Scenario S98: changing the files is refused while this checkout's stack runs**
- Given a stack attributed to this checkout root itself (not to one of its worktrees) has running containers, and the engine answers
- When `devteam docker map --apply` would change the files in use
- Then it is refused with `stack_running` (exit 4) naming the stacks and pointing to `devteam docker down --path <checkout> --project <name>`, and `project.json` is unchanged; a write that leaves the files in use the same is not refused; when the engine does not answer the write goes ahead and reports `stack_check: skipped`; in the app the Change button is disabled with the reason `Take this checkout's stack down before changing its compose files`

**Scenario S99: candidates include the root files**
- Given a checkout with a root `compose.yaml` and `infra/compose.dev.yml`, mapped or not
- When `devteam docker project` runs
- Then `candidates` lists `compose.yaml` first and then `infra/compose.dev.yml`, as relative paths, whatever `files_source` is; the mapping dialog pre-checks the files in use and, when a mapping exists and a root file is present, offers `Use the project root file`, which clears the mapping

**Scenario S100: a stack whose compose files changed since it started is not taken down with the new files**
- Given a running stack whose containers carry the `config_files` label they were started with, and the files Discovery would pass now differ from it (a `git pull` changed `project.json`, or a mapping written before 2026-12-01 now wins over the root file)
- When `devteam docker down` runs for that stack, or `devteam docker stop` runs for its checkout
- Then `down` is refused with `files_changed` (exit 4), naming the files the stack started with and the current ones, and nothing changes; `stop` lists that stack under `skipped` with reason `files_changed` and stops the checkout's other stacks; when no container carries the label the comparison is skipped and both act as before; `clean` is unaffected, since it removes orphans by ID

**Scenario S101: up warns that the root compose file is ignored**
- Given a checkout with a root `compose.yaml` and a valid mapping to `infra/compose.dev.yml`
- When `up` previews
- Then `risks` holds `{service: null, flag: "root_file_ignored"}` with a detail naming the mapped files and the root file, and the app's Up dialog shows it as a project-level line before the service risks

**Scenario S102: the disk view shows only this project**
- Given an engine with disk used by other projects, by resources no project owns, and by the build cache
- When the Docker tab shows Disk usage
- Then it lists only this project's containers, images built by Compose, volumes and reclaimable space, and shows no unattributed or engine-wide total, while `devteam docker usage` still returns `unattributed` and `totals`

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

#### F9 — desktop app Docker tab

**Scenario S53: status table**
- Given a bound project with a running stack
- When the user opens the project's Docker tab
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

**Scenario S58 [retired 2026-11-30]: no start from the app**
- Retired by the user's decision recorded in ADR-0081's 2026-11-30 amendment; S76 and S77 replace it
- Given any stack state
- When the Docker tab renders
- Then (no longer required) it offers no control to start a stack

**Scenario S59: unavailable engine or remote context in the app**
- Given Docker absent, down, denied, or a remote context
- When the tab renders
- Then it shows the reason from the CLI, and on a remote context the Stop, Clean orphans, Up and Down buttons are disabled with that reason

**Scenario S60: every action goes through the CLI**
- Given any read or action in the tab
- When it runs
- Then it is a `devteam docker` call; the app never calls the Docker engine directly

**Scenario S75: the tab is named Docker**
- Given a bound project
- When the user opens its settings
- Then the Docker section is a tab labelled "Docker"

**Scenario S76: Up and Down per stack, each confirmed natively**
- Given a stack card in the Docker tab, of this checkout or of one of its worktrees
- When the user clicks its Up or Down button
- Then the app's own native dialog, not page content, lists the stack's working folder, compose files and services (and, for Up, every risky setting from S62); only a confirm runs `devteam docker up --apply` or `devteam docker down` for exactly that stack, and Cancel changes nothing

**Scenario S77: Up for a checkout with no stack**
- Given a bound project with a compose file and no stack
- When the Docker tab renders
- Then it shows an Up button where it used to point to `/devteam:up`, and a confirmed Up starts the checkout's stack as in S63

**Scenario S78: Up and Down disabled with a visible reason**
- Given Docker unavailable, a remote context, Compose v2 missing, a stack whose name another checkout uses, a stack folder with no compose file, a stack whose services all run (Up only), or another action in flight
- When the Docker tab renders
- Then the affected Up and Down buttons are disabled and the reason is shown as text beside them

### Out of Scope
- Forcing a build, a pull or a recreate on `up` (`--build`, `--pull`, `--force-recreate`)
- Running a project's start wrapper (a `make up`, a script) from the app or `devteam docker up`; that stays in `/devteam:up`
- Starting a worktree stack that has no containers left (its override file is created in the agent session, docker-isolation; `up` refuses it, S81)
- Removing volumes or images on `down`
- Podman and any engine without a Docker-compatible CLI
- Acting on a remote engine
- Removing images, global prune, or any cleanup of resources not attributed to a bound checkout
- Removing volumes of a live or non-isolated stack
- A new slash command
- Production or deploy concerns (`skills/devops/docker-prod/SKILL.md`)
- Live output for `stop` or `clean`, and cancelling a running Up or Down from the log panel
- Keeping a live log after the Docker tab is left or the app restarts
- Several named compose file sets per project (dev, staging, prod); the mapping is the one set used locally

### Dependencies
- **Depends on**: `prompt-recall.md` (context-hints channel, F7); `v4-app-and-distribution.md` (CLI `--json` as the app's contract, F9)
- **Blocks**: none

### Amendment Log
- 2026-11-30 | software-architect | Added F10 (S62–S71: `up` preview and apply, `down` per stack, refusals, canonical form, ask rules), S72 (one port row per published port), S73–S74 (fast `usage`), S75–S78 (tab renamed Docker, Up/Down per stack, Up for a checkout with no stack, disabled reasons); S23 now names `usage --full`; S53 and S59 reworded for the Docker tab and its Up/Down buttons; S58 retired; Terms, safety invariants, Links and Out of Scope follow | User decision reversing ADR-0081's start-stays-in-chat scope cut (ADR-0081 amendment 2026-11-30); `usage` exceeded the app's 20 s read deadline; duplicate IPv4/IPv6 port rows
- 2026-11-30 | software-architect | Added S79 (leftover volumes or networks under the name), S80 (another checkout or worktree resolves to the name), S81 (worktree with no containers not started), S82 (configuration digest required and checked), S83 (remote `include`/`extends` refused), S84 (larger risk list); S62 now lists included files, the digest and S84's risks; S63 passes the previewed name and digest | `up` review fixes: security-specialist findings 1–4, software-architect finding 1, user approval of the digest, risk-list and `include` decisions
- 2026-12-01 | main conversation | S79 reworded: leftover volumes or networks under the name are the `reuses_volumes` risk, not a refusal | A refusal blocked Down followed by Up on the same stack, since Compose volumes carry no working-directory label; user decision
- 2026-12-01 | software-architect | Added F11 (S85 subfolder attribution through the mapping, S86 deepest worktree wins, S87 `no_compose_files` skip on `stop` and `down`, S88 subfolder candidates, S89 `docker map --apply`, S90 invalid mapping reported); Terms gain the compose file mapping, the deepest-root attribution and `map --apply` as a write command | ADR-0085; scoped-review `[SPEC-DRIFT]` finding on the implemented CLI
- 2026-12-01 | software-architect | Added F12 (S91 `up --apply --stream`, S92 `down --stream`, S93 sanitized, capped and counted lines, S94 a refusal before Compose starts is one line, S95 the log panel below the card until closed) and F13 (S96 compose files strip, S97 a valid mapping wins over the root file, S98 `stack_running` refusal on `map --apply`, S99 root files in `candidates`); Terms gain files in use and live output and the mapping term follows the new precedence; two safety invariants (sanitized live output, no file change under a running stack); Out of Scope adds `stop`/`clean` streaming, cancel, log persistence and named file sets | User decisions 2026-12-01: the mapping wins over the root file (amends ADR-0085 § 3), the log stays below the card until closed; ADR-0081 and ADR-0085 amendments of the same date
- 2026-12-01 | software-architect | Added S100 (`down` refused and `stop` skipping a stack with `files_changed` when its `config_files` label differs from the files Discovery would pass; `clean` unaffected) and S101 (`root_file_ignored` risk on the `up` preview when a mapping wins over a root compose file) | User decisions R1 and R2 of the 2026-12-01 scoped-review fix round; ADR-0085 amendment of the same date
- 2026-12-02 | main conversation | Added S102 (the app's disk view shows only this project; the CLI body is unchanged) | User request: Disk usage showed sizes that are not the project's
- 2026-12-24 | frontend-developer | The Docker warnings alert has a Dismiss action. It stays dismissed while a tab of the project is open and the warning list is unchanged, and is not saved; the remote engine notice has no Dismiss (ADR-0124 amendment) | user-approved navigation adjustments
