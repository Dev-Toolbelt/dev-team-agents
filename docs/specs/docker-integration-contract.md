---
spec: docker-integration.md
---

## Contract — Local Docker integration

Decision record: [ADR-0081](../development/adrs/0081-devteam-docker-attributes-compose-stacks-to-bound-checkouts-by-label-and-never-acts-on-what-it-cannot-attribute.md).
Every `--json` body below follows the CLI envelope in `CLAUDE-md/cli.md` § The `--json` contract
(`ok` always present; failures carry `error`, `exit_code`, optional `hint` and `details`). Shapes are
additive-only from the first release (ADR-0014).

### Interfaces

#### Invariants for every engine call

- `docker` runs as an argv list, no shell, with a timeout. Every positional list is preceded by `--`
  (`docker rm -f -- <ids>`).
- Every `docker compose` call runs with `COMPOSE_REMOVE_ORPHANS=false` set in the child environment.
- Every write call pins the context resolved by the remote check (`docker --context <name> …`).
- Docker or Compose stderr never reaches `error`, `hint`, `details` or `warnings` raw: it goes through the
  endpoint sanitizer (userinfo, query and fragment dropped) and `tasks.clean_line`; a fixed reason is preferred.
- Every `docker` leaf parser is built with `allow_abbrev=False` (as `integration call` is).
- Service names accepted from the user or the app match `^[a-zA-Z0-9][a-zA-Z0-9._-]*$`; anything else → 2.

#### Shared objects

**`engine`** — present in every `devteam docker` body, success or `available: false`.

| Field | Type | Meaning |
|---|---|---|
| `available` | bool | The `docker` binary ran and the daemon answered |
| `reason` | string \| null | `null` when available; else one of `not_installed`, `daemon_down`, `permission_denied`, `timeout` |
| `product` | string \| null | `docker-desktop`, `orbstack`, `colima`, `rancher-desktop`, `native`, `unknown` |
| `context` | string \| null | Resolved context name |
| `endpoint` | string \| null | That context's endpoint, sanitized |
| `remote` | bool | See *Local engine* below |
| `server_version` | string \| null | Engine version |
| `compose_version` | string \| null | `docker compose version --short`; `null` when Compose v2 is absent |

**Local engine.** The endpoint is resolved from `DOCKER_HOST`, else `DOCKER_CONTEXT`, else the current context
(`docker context inspect --format '{{.Endpoints.docker.Host}}'`). Local is an allowlist: `unix://`, `npipe://`, or
`tcp://` whose host is a loopback literal (`127.0.0.0/8`, `::1`) or `localhost`. Anything else, including an empty or
unparsable endpoint, is `remote: true`.

**`port`** — `{host_ip, host_port, container_port, protocol, all_interfaces, url}`. `all_interfaces` is `true` for
`0.0.0.0` / `::` / empty host IP. `url` is `http://localhost:<host_port>` only for a TCP port; never a non-loopback host.

**`stack`** — one attributed compose project.

| Field | Type | Meaning |
|---|---|---|
| `project` | string | Compose project name |
| `working_dir` | string | The `com.docker.compose.project.working_dir` label as read |
| `checkout_root` | string | The bound checkout (main checkout path) it is attributed to |
| `project_id` | string | Registry id of that checkout |
| `worktree` | string \| null | The worktree path when `working_dir` is a worktree or a worktree location, else `null` |
| `isolated` | bool | Name equals `<base>-wt-<slug>` with `<base>` derived from `checkout_root` (docker-isolation § Step 2) |
| `orphan` | bool | See *Orphan* below |
| `shared_name` | bool | A container carrying this `project` label has a `working_dir` other than this stack's |
| `services` | `service[]` | Sorted by `service` |

**`service`** — `{service, container, state, health, ports: port[], started_at, uptime_seconds}`. `state` is the engine's
(`running`, `exited`, `restarting`, `paused`, `created`, `dead`); `health` is `healthy`, `unhealthy`, `starting` or `null`.
`started_at` is ISO-8601 UTC; `uptime_seconds` is `null` unless running.

#### Attribution (all commands)

- **Reads use named fields only.** `docker ps -a --filter label=com.docker.compose.project --format` with
  `{{.ID}}`, `{{.Names}}`, `{{.State}}`, `{{.Status}}`, `{{.Ports}}` and the four labels
  `com.docker.compose.project`, `.project.working_dir`, `.service`, `.project.config_files` via `{{.Label "…"}}`;
  `docker inspect --format` reads only `.State.Status`, `.State.StartedAt`, `.State.Health.Status`. Never
  `{{json .}}`, `Command`, `Config.Env`, mounts, or `Health.Log`.
- **Normalization.** `os.path.realpath` (non-strict, always — an orphan path does not exist but its symlinked prefix
  still resolves); on a Windows host then `ntpath.normcase`. Paths compare **component by component**, never as string
  prefixes (`/a/app` never matches `/a/app2`). On a non-Windows host a label matching `^[A-Za-z]:[\\/]` or starting
  with `\\` never matches (S45–S47).
- **Attributed** when the normalized `working_dir` equals a registry checkout path, a path in that checkout's
  `git worktree list --porcelain`, or lies under `<checkout>/<worktree_path>` (the resolved `worktree_path` preference,
  default `.worktrees`) — a *worktree location*.
- **Orphan** when all hold: `isolated`; `working_dir` is a worktree location; the engine is local; the checkout root
  and `<checkout>/<worktree_path>` both resolve to existing, readable directories (an unmounted symlink target fails
  this); `os.lstat(working_dir)` raises `FileNotFoundError` (any other error → not an orphan); the path is absent from
  `git worktree list --porcelain` or listed `prunable`.
- A container without compose labels is never listed nor acted on (S48).

#### `devteam docker project [--path <dir>]` — covers S10–S14 — new

- **Response**: `{engine, path, checkout_root, project_id, worktree, has_compose, project, config_files, working_dir, isolated, name_source, conflict}`
  - `has_compose` false → `project`, `config_files` are `null` (S13).
  - `config_files`: absolute paths from local-environment § Discovery Order (`compose.yaml`, `compose.yml`,
    `docker-compose.yml`, `docker-compose.yaml`, plus `docker-compose.override.yml` when present, plus
    `docker-compose.worktree.yml` when isolated). Never taken from a container's `config_files` label.
  - `name_source`: `isolated` | `declared` | `default` | `unique`. First match wins:
    1. Inside a linked worktree whose `docker-compose.worktree.yml` exists, or whose isolated name already has a stack
       → `<base>-wt-<slug>` per docker-isolation § Step 2 (`isolated`).
    2. `docker compose -f … config --format json`, with a timeout and stderr discarded → its top-level `name` only
       (`declared` when it differs from the folder default, else `default`). This evaluates the checkout's compose
       configuration (`.env`, interpolation, `include:`); nothing else from the output is kept or printed.
    3. A stack with that name is up and its `working_dir` is not this checkout → `<folder>-<first 8 hex of sha256(normalized realpath)>`
       (`unique`) and `conflict = {name, working_dir}` (S11); otherwise `conflict = null`.
  - An unbound path still resolves (`project_id: null`); only writes require binding.
- **Errors**: unreadable path → 3. Docker unavailable is not an error: `engine.available: false`, exit 0, steps 2–3
  skipped, `name_source: default`.

#### `devteam docker status [--path <dir> | --all] [--orphans] [--hint]` — covers S1–S9, S20–S22, S30–S32, S50, S53 — new

- **Response**: `{engine, scope, path, checkouts, stacks: stack[], orphans, warnings}`
  - `checkouts`: `[{project_id, path, stacks: [project]}]`, one per checkout in scope, sorted by `path`, including a
    checkout with no stack (`stacks: []`, S4).
  - `scope`: `checkout` (default; the checkout of `--path`, default cwd, with its worktrees) or `all` (every registry checkout).
  - `orphans`: `null` without `--orphans`; with it, `stack[]` of `orphan: true` entries, never repeated in `stacks` (S5).
  - `warnings`: sanitized strings — a remote-context line (S9) and one line per port with `all_interfaces` (S2).
- **`--hint`** (hook-facing, text only; with `--json` → 2): resolves the endpoint first and makes **no engine call** when
  remote. Otherwise at most 2 lines, empty when there is nothing to report or Docker is unavailable; one overall deadline
  of **2 s** shared by every child it starts (`docker` and `git worktree list`), after which the running child's process
  group is killed and nothing is printed; always exit 0 (S30–S32).
  Only project names matching `^[a-z0-9][a-z0-9_-]*$` are printed; others are counted, not named. Line forms:
  `Docker: <n> stack(s) of this project running (<names, max 3>)` and
  `Docker: <n> orphan worktree stack(s) — /devteam:down orphans to review`.
- **Errors**: `--all` with `--path` → 2. Docker unavailable → exit 0, `stacks: []`.

#### `devteam docker doctor [--path <dir>]` — covers S15–S19 — new

- **Response**: `{engine, checks: [{id, ok, message, fix, details}]}`; exit 0 regardless of results (S19).
- Check ids, in order: `docker-cli`, `daemon`, `socket`, `context`, `compose`, `disk`, `ports`.
  - `socket`: `ok: false` for `permission_denied` (S8); `ok: null` ("not checked") when the engine is unavailable for
    any other reason; `ok: true` when the daemon answered.
  - `context`: `ok: false` when `engine.remote`.
  - `disk`: `ok: true | false | null`. Readable only on a `native` engine (`shutil.disk_usage` of `DockerRootDir`);
    `false` below 10 % or 5 GiB free. On a VM engine `null`, `message` "free space inside the engine VM is not readable
    without starting a container", `details.used_bytes` from `docker system df`. Never starts a container.
  - `ports`: `details.conflicts`, one per published host port of this checkout's compose config (read as in `project`
    step 2, keeping only ports) that is held: `{port, holder: {kind: "container" | "process" | "unknown", name, pid, project}}` (S18).
    A port held by this checkout's own stack is not a conflict.

#### `devteam docker usage [--path <dir> | --all]` — covers S23–S25, S55 — new

- **Response**: `{engine, projects: [{project_id, path, stacks, images_bytes, volumes_bytes, reclaimable_bytes}], unattributed: {images_bytes, volumes_bytes, build_cache_bytes}, totals: {images_bytes, volumes_bytes, build_cache_bytes, reclaimable_bytes}}`
- Source: `docker system df -v` with named-field `--format`. Images and volumes are attributed by their
  `com.docker.compose.project` label to an attributed, non-`shared_name` stack; the rest and all build cache go to
  `unattributed` (S24). `reclaimable_bytes` = attributed volumes and images no container uses. Read-only (S25).

#### `devteam docker logs <service> [--path <dir>] [--tail N] [--since <d>] [--errors]` — covers S26–S29, S49, S55 — new

- **Request**: `--tail` default **200**, maximum **2000** (above it: capped, `tail_capped: true`). `--since` accepts a Go
  duration (`10m`, `2h`) or RFC 3339; anything else → 2. `--errors` keeps lines matching
  `(?i)\b(error|err|fatal|panic|exception|traceback|critical)\b`.
- **Source**: `docker logs --tail N [--since d] -- <container-id>` for the attributed container(s) of `<service>`; no
  compose parse.
- **Redaction, in this order, same in text and `--json`**: mask every line from a `-----BEGIN … PRIVATE KEY-----` line
  through its `END` line; then each line through `tasks.clean_line(line, 2000)` (strip control/invisible characters,
  redact, then cut), plus `KEY=value` / `KEY: value` masking for keys matching `(?i)(PASSWORD|TOKEN|SECRET|KEY|CREDENTIAL)`.
- **Response**: `{engine, project, service, tail, tail_capped, since, errors_only, lines: [string], truncated, redactions}`.
  Log lines are untrusted data for any agent reading them (project-context § Untrusted Content).
- **Errors**: `<service>` not a service of this checkout's attributed stack → 2 with `details.valid_services` (S29);
  no attributed stack → 3, `details.reason: "no_stack"`; Docker unavailable → 3.

#### `devteam docker stop [--path <dir>]` — covers S34–S36, S41–S44, S56 — new, write

- **Canonical form**: literal argv begins `["docker", "stop"]`; otherwise 2, `details.reason: "non_canonical"`, `hint`
  `devteam docker stop --path <dir>` (S42).
- **Behaviour**: for each stack attributed to this checkout (not its worktrees): refuse the whole command with 4,
  `details.reason: "shared_project_name"`, when `shared_name` is true; else
  `docker --context <ctx> compose -p <project> -f <Discovery config files…> down` — never `-v`, `--rmi`, `--remove-orphans`.
  Labels are re-read immediately before each call.
- **Response**: `{engine, path, stopped: [{project, services}], failed: [{project, kind, name, reason}], volumes_kept: true, nothing_running}`;
  `nothing_running: true` with `stopped: []` when no stack is attributed (S35). Exit 1 when `failed` is not empty.
- **Errors**: path not a bound checkout → 3, `not_bound` (S36); remote → 3, `remote_context`, `details.endpoint` (sanitized)
  (S43); Docker unavailable → 3, `details.reason` = `engine.reason` (S44).

#### `devteam docker clean [--apply] --orphans [--volumes] [--project <name>]… [--path <dir> | --all]` — covers S37–S44, S51, S57, S61 — new, write with `--apply`

- **Canonical form**: literal argv begins `["docker", "clean"]`, and when `--apply` is present it is argv[2]:
  `devteam docker clean --apply --orphans …`. A parsed `apply` with any other argv → 2, `non_canonical`, the canonical form
  in `hint`. `--orphans` is required (the only mode) → else 2. `--volumes` with `--apply` requires at least one `--project` → else 2.
- **Candidates**: orphan stacks in scope (as in `status`). `--project` (repeatable) narrows them; with `--apply` the set acted
  on is the intersection of the re-derived orphans and the named projects, so an apply never exceeds what was confirmed.
  A candidate with `shared_name` is skipped, `reason: "shared_project_name"` (S61).
- **Apply**, per candidate, after re-deriving:
  1. Containers: `docker rm -f -- <full container IDs>` re-read right before — never a label filter on a remove.
  2. Networks: only names starting `<project>_` whose project label equals the project, not external, and with
     `docker ps -a --filter network=<name>` empty after step 1 → `docker network rm -- <names>`.
  3. Volumes (only with `--volumes`): same rule with `--filter volume=<name>` → `docker volume rm -- <names>`.
  A candidate that stopped being an orphan is listed in `skipped` (S40).
- **Response**: `{engine, applied, volumes, orphans: [{project, worktree, containers: [name], networks: [name], volumes: [name], volumes_action: "keep" | "remove"}], removed: [{project, containers, networks, volumes}], skipped: [{project, reason}], failed: [{project, kind, name, reason}]}`.
  Preview: `applied: false`, `removed: []`; `volumes_action: "remove"` only with `--volumes`. Exit 1 when `failed` is not empty.
- **Errors**: `--apply` on remote or unavailable → 3 as `stop`. Preview with Docker unavailable → exit 0,
  `engine.available: false`, `orphans: []`. `--path` on an unbound path → 3, `not_bound`; `--all` needs none.

#### Provider ask rules — covers S41 — `permissions.py` (ADR-0032 amendment 2026-11-30)

| Provider | Rule text |
|---|---|
| claude | `Bash(devteam docker stop)`, `Bash(devteam docker stop *)`, `Bash(devteam docker clean --apply)`, `Bash(devteam docker clean --apply *)` in `permissions.ask` |
| opencode | the same four patterns, each `"ask"`, in `permission.bash` |
| codex | `prefix_rule(pattern = ["devteam", "docker", "stop"], decision = "prompt")`, `prefix_rule(pattern = ["devteam", "docker", "clean", "--apply"], decision = "prompt")` |

`permissions.py` stays the one source of rule text; merged on bind/sync and by the delegated installers via
`scripts/lib/permission_rules.py`, removed on unbind, exactly as the existing integration rules. A preview
(`clean` without `--apply`) and every read match no rule.

#### Client classification — `compat.py`

`("docker", "project" | "status" | "doctor" | "usage" | "logs")` → `READ_ONLY`; `("docker", "stop")`,
`("docker", "clean")` → `STORE_NEUTRAL` (they change the engine, no declared store shape). Account gate: not exempt.

#### Session-start hint — covers S30–S33

`scripts/hooks/session-start.sh` runs `devteam docker status --hint --path "$PROJECT_ROOT"` only when `devteam` and
`docker` are on `PATH` and the project root holds a compose file; each output line is enqueued through
`scripts/hooks/lib/context-hints.sh` (ADR-0048 caps apply). The hook waits no longer than the command's 2 s deadline.

#### Desktop app IPC — covers S53–S60

Handlers in `app/src/main/dockerIpc.ts`. Each runs the CLI with an argv array (no shell) and `--json`. `<root>` is
resolved in the main process from a registered project id — never a renderer path. `<service>` must match the service
pattern and appear in the main process's last `status` body for that project; `<n>` is clamped to 1–2000.

| Channel | Renderer sends | Main process does |
|---|---|---|
| `docker:status` | project id | `docker status --path <root> --orphans --json`; when `stacks` is empty it also runs `docker project --path <root> --json` and returns `{status, project}` (the tab needs `has_compose`); otherwise `{status, project: null}` |
| `docker:usage` | project id | `docker usage --path <root> --json` |
| `docker:logs` | project id, service, n, errorsOnly | `docker logs <service> --path <root> --tail <n> [--errors] --json` |
| `docker:stop` | project id | runs `status`, shows a **native** `dialog.showMessageBox` naming the stacks and that volumes are kept; on confirm `docker stop --path <root> --json` |
| `docker:cleanOrphans` | project id, wantVolumes | runs the preview `docker clean --orphans --path <root> --json`, shows a native dialog listing the stacks; when `wantVolumes`, a **second** native dialog listing the volumes; on confirm `docker clean --apply --orphans --path <root> --project <each confirmed> [--volumes] --json` |
| `docker:openPort` | project id, service, host port | checks the port against the main process's last `status` body for that project (TCP, `url` exactly `http://localhost:<port>`), then `shell.openExternal(url)`; anything else is refused |

`docker:stop` and `docker:cleanOrphans` resolve to `{outcome: "cancelled"}` when a native dialog is dismissed and `{outcome: "done", body}` after the CLI ran (the body may carry `failed`); a CLI failure resolves as the app's `OperationResult` failure (`ok: false` with the envelope's `error`), like every other channel. Logs list only this checkout's own services. The confirmations follow the existing `confirmConsent` pattern in `app/src/main/ipc.ts`. The renderer renders log
lines as plain text only (no HTML, no ANSI-to-HTML). Port links open only loopback `url` values. Stop and clean are
disabled when `engine.available` is false or `engine.remote` is true (S59). No channel starts a stack (S58).

### Schema
none — no store record is added; `MACHINE_LOCAL_RECORDS` is unchanged (ADR-0081 § 5).

### Error Format
The CLI envelope in `CLAUDE-md/cli.md` § The `--json` contract and its exit-code table (1 findings, 2 usage,
3 environment, 4 conflict). Refusals carry `details.reason` from: `not_bound`, `remote_context`, `not_installed`,
`daemon_down`, `permission_denied`, `timeout`, `non_canonical`, `shared_project_name`, `no_stack`. A `failed` entry's
`reason` is free text from that same sanitizer (for example a network still attached to a container outside the set).

### Dependency Order
1. `docker.py` read model (engine and remote check, attribution, orphan rule, `project`, `status`) — every other piece
   consumes it.
2. `doctor`, `usage`, `logs`, `stop`, `clean`, the `compat.py` classification and the `test_json_contract.py` fixtures in
   the same change (the client-gate test fails on an unclassified command).
3. Skill and command delegation, the session-start hint, the ask rules — need the CLI surface fixed.
4. The app tab last — it consumes the frozen JSON shapes.

### Open Points
- none

### Amendment Log
- 2026-11-30 | software-architect | Folded the stage-3 security sign-off: literal-argv canonical forms with `allow_abbrev=False`, `clean --apply` as the canonical prefix, fail-closed orphan rule and worktree locations, `shared_project_name` refusal, ID-only removal with prefix and reference guards, `COMPOSE_REMOVE_ORPHANS=false`, context pinning and allowlist remote check, named-field reads, log redaction order, `--project` binding, native main-process dialogs | security-specialist findings 1–16 before implementation
- 2026-11-30 | software-architect | `status.checkouts` (S4 needs a checkout with no stack); hint deadline shared with `git worktree list`; orphan requires a readable `<checkout>/<worktree_path>` and a local engine; `doctor.socket` is `null` when not checkable; `logs` reason `no_stack`; `failed.reason` is sanitized free text | implementation feedback from step 4 (backend-developer)
- 2026-11-30 | software-architect | App IPC: `docker:status` also returns the `project` body when no stack runs; new `docker:openPort` (main-validated loopback open); stop/clean resolve `{outcome}`; logs stay checkout-only | ui-ux-designer step 9a questions
- 2026-11-30 | software-architect | App IPC failures resolve as `OperationResult` (`ok: false`) instead of rejecting | consistency with the app's existing channels and toast flow (frontend-developer step 9b)
- 2026-11-30 | backend-developer | `clean` also skips (`shared_project_name`) an orphan whose isolated name a live worktree of any registry checkout derives; `usage` size cells accept human sizes; `_bind_probe` counts only `EADDRINUSE` (and `EADDRNOTAVAIL` for a non-local host IP); `docker clean` joins `NEEDS_MACHINE_LAYOUT`; no `--json` shape change | approved review fixes
