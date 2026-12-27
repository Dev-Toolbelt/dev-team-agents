# ADR-0081: devteam docker attributes compose stacks to bound checkouts by label and never acts on what it cannot attribute

**Date:** 2026-11-30
**Status:** Accepted
**Deciders:** dev-team-agents maintainers
**Applies to:** `scripts/lib/devteam/docker.py`, `skills/devops/local-environment/SKILL.md`, `skills/shared/worktree/references/docker-isolation.md`, `commands/up.md`, `commands/down.md`, `scripts/lib/devteam/permissions.py`, `app/src/main/dockerIpc.ts`, `app/src/cli/dockerOperations.ts`, `app/src/renderer/screens/ProjectDockerEnvironment.tsx`, `app/src/renderer/docker/*`, `scripts/hooks/session-start.sh`

## Context

Docker reached the harness piece by piece. `skills/devops/local-environment/SKILL.md` derives a
compose project's identity from its `com.docker.compose.project.working_dir` label;
`skills/shared/worktree/references/docker-isolation.md` derives a second name for isolated
worktree stacks (ADR-0061); `skills/devops/docker-dev/SKILL.md` sets the command form. Each agent
runs that derivation by hand, with `docker inspect` and `grep`, and the two naming rules can
disagree. The desktop app (ADR-0011) sees none of it, so a user cannot tell which stack belongs to
which checkout, which isolated stacks a dead session left behind, or what they cost on disk.

The spec is `docs/specs/docker-integration.md`; the interface is
`docs/specs/docker-integration-contract.md`.

## Decision

1. **One resolver.** `scripts/lib/devteam/docker.py` is the only code that decides which compose
   project belongs to which checkout. It is exposed as `devteam docker project`, `status`, `doctor`,
   `usage`, `logs`, `stop` and `clean`. The skills delegate to it when the CLI is on `PATH` and keep
   their manual procedure only as a fallback.
2. **Attribution by label, never by name.** A stack is attributed when its `working_dir` label,
   normalized (realpath; on a Windows host, `ntpath` and case-insensitive), equals a bound checkout
   in the registry, one of its `git worktree list` entries, or a worktree location under its
   `worktree_path`, compared component by component. A project name alone attributes nothing, and
   a write refuses a project name that another checkout's containers also carry
   (`shared_project_name`), because Compose keys containers, networks and volumes by name. A
   Windows-style label on a non-Windows host is not attributed.
3. **The engine is reached through the `docker` binary.** Argument lists, no shell, no SDK, no direct
   socket access, no `sudo`. Every read uses `--format` with named fields or labels; a bare
   `docker inspect`, which dumps a container's environment, is never run. The CLI inherits the
   user's context, `DOCKER_HOST` and socket permissions, and reports a permission denial as a
   denial.
4. **Local engine only.** Local is an allowlist: `unix://`, `npipe://`, or `tcp://` on a loopback
   host. Anything else, including an endpoint that cannot be parsed, is remote: reads carry a
   warning, writes are refused (exit 3), and a write pins the resolved context on every call.
5. **No state is recorded.** Every command derives its answer from the engine and the registry at
   call time, as local-environment § Stop already does. `MACHINE_LOCAL_RECORDS` does not change.
6. **Two write commands, both preview-first and attributed-only** (four since the 2026-11-30 amendment below). `stop` is `compose down` without
   `-v`. `clean --orphans` previews by default and acts only with `--apply`; it removes only orphan
   stacks (isolated `-wt-` stacks whose worktree directory no longer exists). `--volumes` is allowed
   only there, the same case ADR-0061's finalization teardown already removes volumes for, and only
   for stacks named with `--project`, so an apply never removes more than the user confirmed. An
   orphan is fail-closed: an unreadable or unmounted path is not missing. Containers are removed by
   ID; a volume or network only when it carries the `<project>_` prefix and no container outside
   the removed set uses it. Every compose call runs with `COMPOSE_REMOVE_ORPHANS=false`. Nothing
   prunes globally, removes images, or touches a container without compose labels.
7. **Provider-native ask rules gate the writes.** `devteam docker stop` and
   `devteam docker clean --apply` get ask rules on every provider through `permissions.py`, as
   ADR-0032 does for integration writes. The CLI refuses a write whose literal argv does not start
   with `docker stop` / `docker clean --apply` (a global option placed first, `--apply` later in the
   line), and its `docker` parsers are built with `allow_abbrev=False`, because Codex matches a
   prefix only and an abbreviated `--app` would match no rule.
8. **Unavailable is not an error for reads.** Docker absent, daemon down or socket denied: read
   commands exit 0 with `available: false` and a `reason`, as `devteam mine reviews` does. Writes
   exit 3.
9. **Engines.** Docker-compatible CLIs with Compose v2 (Docker Desktop, OrbStack, Colima, Rancher
   Desktop, native Linux). Podman is not supported.

## Rationale

- One resolver removes the drift between the two naming rules and gives the app the `--json` view
  ADR-0011 requires.
- Shelling out to `docker` keeps the CLI on the standard library (ADR-0009) and uses exactly the
  access the user already granted; an SDK would need its own socket handling and its own context
  resolution.
- Attribution by label is what lets every write stay away from another checkout's stack with the
  same default name.
- Preview-first writes plus ask rules follow `store gc` (ADR-0076) and ADR-0032; the volume rule
  adds no new destructive case beyond what ADR-0061 already performs.

## Alternatives Considered

- **A skill only, no CLI.** No `--json` for the app, and a fifth hand-written copy of the identity
  rule. Rejected.
- **Docker SDK or raw socket over HTTP.** Adds a dependency or a second implementation of context
  resolution, and widens what the CLI can do with the socket. Rejected.
- **A machine-local cache of stack state.** Goes stale the moment a user runs `docker compose down`
  by hand; the engine is the source of truth and is cheap to ask. Rejected.
- **Podman support.** Different labels and compose implementation, doubling the test matrix for no
  requested use. Deferred.

## Consequences

- The skills shrink to pointers for identity, reuse and pre-flight; the manual procedure remains for
  a machine without the CLI.
- `devteam docker` output is part of the `--json` contract (ADR-0014): additive changes only.
- The ask rules are a prompt in the agent's own tool, not a sandbox. A command spelled another way
  (`bash -c`, the script by path) walks past them, as ADR-0032 already records.
- The desktop app confirms `stop` and `clean --apply` in native main-process dialogs built from
  a preview the main process ran, never in the renderer that also shows container logs.
- Starting a stack stays in `/devteam:up`, whose confirmation reads wrappers and compose risks; the
  app gets no start control. Reversed by the 2026-11-30 amendment below.

## Amendments

### 2026-11-30 — `up` and `down` from the CLI and the app

**What changed.** The scope cut in the last Consequence ("the app gets no start control") is reversed
at the user's request: the user decided that starting and bringing down a single stack belongs in the
desktop app and the CLI, not only in a chat flow. Two write commands join `stop` and `clean --apply`;
`stop` is unchanged.

- `devteam docker up --path <checkout> [--project <name>]` previews: the compose files, the project
  name, the services that would start and the compose risk flags. `devteam docker up --apply …` runs
  `docker --context <ctx> compose -p <project> -f <files…> up -d`, nothing else: no `--build`,
  `--pull`, `--force-recreate`, `--remove-orphans`. Its target is a stack attributed to the checkout
  or one of its worktrees, or the checkout itself when it has a compose file and no stack yet.
- `devteam docker down --path <checkout> --project <name>` runs `compose -p <project> -f <files…> down`
  for one attributed stack, a worktree stack included. Never `-v`, never `--rmi`.

**Why reversing it is safe enough.** The chat flow's confirmation (`/devteam:up`, local-environment
§ Start) did three things: it showed what would run, it flagged risky compose shapes, and the user
answered it in the agent's own tool. Each is replaced by a guard that does not depend on the agent:

| Chat-only guard it replaces | Guard now |
|---|---|
| The agent prints the commands before running them | `up` is preview-first; the confirmation (a native main-process dialog in the app, the provider prompt plus the agent's question in chat) is built from the preview the CLI ran, never from renderer or model text |
| The agent flags `privileged`, host mounts of `/` or `docker.sock`, `network_mode`/`pid: host`, `cap_add`, `build:` contexts and all-interfaces ports | The `up` preview carries the same flags as `risks`, read from `docker compose config --format json` (the evaluation `project` step 2 already runs), and the app dialog lists them |
| The agent decides which files and name to use | Compose files come only from local-environment § Discovery Order in the stack's attributed working directory, never from a container's `config_files` label; the name is the attributed project or the checkout's `project` resolution |
| The user answers in the agent's tool | `up --apply` and `down` get provider-native ask rules on every provider (ADR-0032 amendment of the same date); the canonical forms are `devteam docker up --apply …` (`--apply` is argv[2], as `clean --apply`) and `devteam docker down …`, with `allow_abbrev=False` |

The guards of this ADR apply unchanged: attribution by label, local engine only with the context
pinned, labels re-read right before the call, `COMPOSE_REMOVE_ORPHANS=false`, and a refusal
(`shared_project_name`) when any container in any state carrying the project name has another
`working_dir`, because `compose up` with that name would adopt or recreate another checkout's
containers. An `up --apply` acts on the project the preview named (the app always passes it as
`--project`), so it never starts more than was confirmed.

**What it does not cover.** `devteam docker up` runs plain compose. A project whose documented start is
a wrapper (a `make up` that exports variables first, a script that seeds a database) still starts the
way its docs say only through `/devteam:up`; the app dialog states that it runs `docker compose up -d`.
A worktree whose isolated stack has no containers left is not started from the app or `up`: creating
its override file is docker-isolation's job, in the agent session. Missing images are still pulled or
built by Compose's own default (`pull_policy: missing`); the preview flags every service with a
`build:` context so the user sees that Dockerfile steps may run.

**Rejected alternative.** Leaving start in chat and only adding `down`: the user asked for start in
the app explicitly, and the guards above reproduce what the chat confirmation checked.

The contract is `docs/specs/docker-integration-contract.md` (Amendment Log, 2026-11-30); the scenarios
are S62–S78 of `docs/specs/docker-integration.md`.

### 2026-11-30 — `up` guards widened after review

The `up` guards now also include a configuration digest (the preview's `config_digest`, required as
`--expect` on `up --apply`, refused as `config_changed` when it differs), a shared-name refusal for
leftover labelled volumes or networks and for another checkout or worktree resolving to the same name,
a `worktree_not_started` refusal that enforces "what it does not cover" above, a `remote_include`
refusal that keeps Compose from fetching a remote `include` or `extends`, and a larger `risks` list
(contract Amendment Log; scenarios S79–S84).

### 2026-12-01 — compose files outside the root and subfolder attribution

[ADR-0085](0085-compose-files-outside-the-project-root-are-mapped-in-project-json-and-stacks-are-attributed-to-the-deepest-containing-checkout.md) adds a committed `docker.compose_files` mapping in `project.json`, subfolder candidates on `devteam docker project`, the `devteam docker map --apply` write, and attribution of a stack to the deepest bound checkout or worktree that contains its `working_dir`. An exact match is the deepest case, so existing attribution is unchanged.

### 2026-12-01 — live output of `up --apply` and `down`

`devteam docker up --apply` and `devteam docker down` accept `--stream`. With `--json` they print JSON
Lines: an `output` event for each line Compose writes while it runs, then one `result` event carrying the
command's usual body plus `output_lines` and `output_dropped`. The app shows these lines in a log panel
below the stack card while Up or Down runs, and keeps it until the user closes it. `up --stream` without
`--apply` is refused (`stream_requires_apply`, exit 2).

The guards of this ADR hold for the new output:

- **Lines are sanitized.** Every line has ANSI escapes and control characters removed and secret-looking
  tokens redacted by the same sanitizer as the rest of the output, is cut to 500 characters, and blank
  lines are dropped. Redaction matches known token shapes and is best-effort, so the log is not safe to
  share. A Compose line is untrusted text; the app renders it as plain text only.
- **Output is capped.** At most 5000 `output` events per run; the rest are counted in `output_dropped`, so
  a noisy build cannot flood an agent's context or the app's memory.
- **Same outcome.** Refusals, target resolution, the digest check, timeouts and exit codes are those of
  the run without `--stream`. A refusal raised before Compose starts is one line, the usual error document
  plus `"event": "error"` and `exit_code`, as `notifications watch` prints its failures.
- **Ask rules unchanged.** The canonical forms gain an optional trailing `--stream`; the CLI still requires
  argv to start with `docker up --apply` or `docker down`, so the existing prefixes (`devteam docker up
  --apply`, `devteam docker down`) match the streaming variants on every provider and no rule is added
  (ADR-0032 amendments of 2026-11-30).

Compose runs with `COMPOSE_PROGRESS=plain`, `COMPOSE_ANSI=never` and `BUILDKIT_PROGRESS=plain` in stream
mode so its progress output arrives as lines rather than redrawn terminal frames. The contract is
`docs/specs/docker-integration-contract.md` (§ `--stream`, Amendment Log 2026-12-01); the scenarios are
S91–S95 of `docs/specs/docker-integration.md`.

### 2026-12-25 — `down --if-idle`

`devteam docker down --if-idle` refuses (`stack_not_idle`) a stack with any container that is not `exited`,
`created` or `dead`, read right before `compose down`. `/devteam:teardown` uses it for the idle stacks of
other checkouts ([ADR-0125](0125-devteam-teardown-reuses-git-cleanup-and-docker-and-adds-a-narrow-local-process.md)).

### 2026-12-25 — `down --volumes` for isolated worktree stacks

[ADR-0125](0125-devteam-teardown-reuses-git-cleanup-and-docker-and-adds-a-narrow-local-process.md) amends
"Never `-v`" for `down`, and the rule that only `clean --orphans` removes volumes. `devteam docker down
--volumes --expect <digest>` removes the volumes of a worktree's isolated stack after `docker status
--volumes` listed them. It still never passes `-v` to Compose: it removes by name the volumes `clean` would,
so one with a fixed name is kept. Any other stack is refused (`not_isolated`), and `down` without the flag
keeps volumes as before. The ask rule on `devteam docker down` covers the new form. The contract is
`docs/specs/teardown.md` § B.

### 2026-12-25 — a catalog of how the project runs, remembered approvals and `up_in_progress`

**§ 5 refined.** [ADR-0126](0126-the-local-environment-catalog-lives-in-project-json.md) records how a project starts and stops in the `environment` key of
`project.json`. It holds nothing about what is running, so the rule above stands for stacks: every command
still derives its answer from the engine and the registry. `MACHINE_LOCAL_RECORDS` gains
`environment-approvals.json`, which holds consent and no stack state.

**Consent.** [ADR-0127](0127-remembered-environment-approvals-are-captured-by-a-hook-and-bound-to-what-runs.md) lets a user's approval on this machine skip the question `/devteam:up` and
`/devteam:down` ask for the same start or stop. The provider ask rules of § 7 and the preview and
`--expect` of `up --apply` do not change. A sub-agent may run `up --apply` for a plain compose start under
that ADR's conditions.

**One start at a time.** `docker up --apply` takes a lock per compose project name. A second call for the
same name is refused with exit 4, `up_in_progress`, and starts nothing.

### 2026-12-26 — shared services of worktree stacks

[ADR-0131](0131-isolated-worktree-stacks-share-data-services-through-a-separate-compose-project.md) amends rules 2 and 5.

**Rule 2.** The per-repository shared project is the one compose project the CLI acts on that belongs to no
checkout. Its `working_dir` label is the project's machine-local folder. The CLI recognises it only when that
label, its `io.devteam.shared` and `io.devteam.project` labels and its name all match, and only the
`devteam docker shared` leaves act on it.

**Rule 5.** `MACHINE_LOCAL_RECORDS` gains `shared-services.json`. It records which worktree holds which database,
which the engine cannot tell once a stack is down. It records nothing about what is running, which every command
still reads from the engine.
