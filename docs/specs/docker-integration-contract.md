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
- Service names accepted from the user or the app match `^[a-zA-Z0-9][a-zA-Z0-9._-]*$`; anything else → 2. Service names
  read from `compose config` are kept only when they match the same pattern.
- Project names accepted from the user or the app (`--project` of `clean`, `up`, `down`) match `^[a-z0-9][a-z0-9_-]*$` over the
  whole string (`re.fullmatch`, so a trailing newline does not pass); anything else → 2.
- Every `docker compose` write (`stop`, `up --apply`, `down`) runs with `cwd` set to the stack's normalized working directory
  and takes its `-f` files only from local-environment § Discovery Order of the root the stack is attributed to (a valid
  `docker.compose_files` mapping, else a root compose file, ADR-0085 as amended 2026-12-01) — never from a container's
  `config_files` label. That label is read only to compare it with the Discovery files before `down` and `stop` act
  (`files_changed`, added 2026-12-01, S100); it is never passed as `-f`.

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

**`port`** — `{host_ip, host_ips, host_port, container_port, protocol, all_interfaces, url}`. One entry per
`(host_port, container_port, protocol)` of a service: bindings that differ only by host IP (the engine reports `0.0.0.0` and
`[::]` separately for one published port) are merged into it. `host_ips` lists every merged host IP, IPv4 first, then
IPv6, each group in the engine's order; `host_ip` is `host_ips[0]`. `all_interfaces` is `true` when any merged binding is
on `0.0.0.0` / `::` / an empty host IP. `url` is `http://localhost:<host_port>` only for a TCP port; never a non-loopback
host. Shape note: each element keeps every earlier field and gains `host_ips`; the list itself gets fewer elements (one
per published port instead of one per address family). Entries are sorted by `host_port`, then `container_port`, then
`protocol`.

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
| `config_files` | string[] | Absolute paths from local-environment § Discovery Order of the stack's attributed root (plus `docker-compose.worktree.yml` when `isolated`); `[]` when that root is missing or unreadable, or when `working_dir` lies below the root and is not the directory of the first discovery file (ADR-0085 rule 8). Never the container's `config_files` label. Used by `down` and the app's Down dialog |
| `services` | `service[]` | Sorted by `service` |

**`service`** — `{service, container, state, health, ports: port[], started_at, uptime_seconds}`. `state` is the engine's
(`running`, `exited`, `restarting`, `paused`, `created`, `dead`); `health` is `healthy`, `unhealthy`, `starting` or `null`.
`started_at` is ISO-8601 UTC; `uptime_seconds` is `null` unless running.

#### Attribution (all commands) — covers S45–S48, S85, S86

- **Reads use named fields only.** `docker ps -a --filter label=com.docker.compose.project --format` with
  `{{.ID}}`, `{{.Names}}`, `{{.State}}`, `{{.Status}}`, `{{.Ports}}` and the four labels
  `com.docker.compose.project`, `.project.working_dir`, `.service`, `.project.config_files` via `{{.Label "…"}}`;
  `docker inspect --format` reads only `.State.Status`, `.State.StartedAt`, `.State.Health.Status`. Never
  `{{json .}}`, `Command`, `Config.Env`, mounts, or `Health.Log`.
- **Normalization.** `os.path.realpath` (non-strict, always — an orphan path does not exist but its symlinked prefix
  still resolves); on a Windows host then `ntpath.normcase`. Paths compare **component by component**, never as string
  prefixes (`/a/app` never matches `/a/app2`). On a non-Windows host a label matching `^[A-Za-z]:[\\/]` or starting
  with `\\` never matches (S45–S47).
- **Attributed** to the **deepest containing root** (ADR-0085 rule 8, amends ADR-0081): the candidate roots are every
  registry checkout path, every path in that checkout's `git worktree list --porcelain`, and every path under
  `<checkout>/<worktree_path>` (the resolved `worktree_path` preference, default `.worktrees`) — a *worktree location*.
  A normalized `working_dir` equal to a root or lying below one belongs to the deepest root that contains it, compared
  over every registered checkout, so a worktree under `<main>/.worktrees/<x>` wins over the main checkout for anything
  inside it. An exact match is the deepest case, so a stack started at a root attributes as before.
- **Contained stack** — attributed with `working_dir` below its root. It is acted on only when the directory of its root's
  first discovery file equals its `working_dir` (the way Compose derives that label); otherwise its `config_files` is `[]`
  and `stop` and `down` list it under `skipped` with `reason: "no_compose_files"`.
- **Orphan** when all hold: `isolated`; `working_dir` is a worktree location; the engine is local; the checkout root
  and `<checkout>/<worktree_path>` both resolve to existing, readable directories (an unmounted symlink target fails
  this); `os.lstat(working_dir)` raises `FileNotFoundError` (any other error → not an orphan); the path is absent from
  `git worktree list --porcelain` or listed `prunable`.
- A container without compose labels is never listed nor acted on (S48).

#### `devteam docker project [--path <dir>]` — covers S10–S14, S88, S90, S96, S97, S99 — new

- **Response**: `{engine, path, checkout_root, project_id, worktree, has_compose, project, config_files, working_dir, isolated, name_source, conflict, files_source, mapped_files, mapping_error, candidates, files_in_use, root_file}`
  - `has_compose` false → `project`, `config_files` are `null` (S13).
  - `config_files`: absolute paths from local-environment § Discovery Order: a valid `docker.compose_files` mapping in
    `project.json`, else the root file (`compose.yaml`, `compose.yml`, `docker-compose.yml`, `docker-compose.yaml`)
    (ADR-0085 § 3 as amended 2026-12-01, S97), then `docker-compose.override.yml` when present at the root, then
    `docker-compose.worktree.yml` when isolated. An invalid mapping yields no file and never falls back to the root
    file. Never taken from a container's `config_files` label.
  - Added by the 2026-12-01 amendment (ADR-0085 rule 5), additive under ADR-0014:

    | Field | Type | Meaning |
    |---|---|---|
    | `files_source` | string | `mapped` (a valid mapping is used, root file present or not), `invalid` (a mapping exists and fails ADR-0085 rule 2; nothing is used, the root file included), `root` (no mapping; the root compose file is used) or `none` |
    | `mapped_files` | string[] | The mapping as relative paths when `mapped`; the raw string entries (at most 20, sanitized) when `invalid` so the screen can show them; else `[]` |
    | `mapping_error` | string \| null | Sanitized reason the mapping is invalid (S90); `null` unless `files_source` is `invalid` |
    | `candidates` | string[] | Always filled, whatever `files_source` is (amended 2026-12-01, S99): the root compose files present (names from `COMPOSE_FILES`, in that order) first, then compose files one level inside `infra/`, `docker/`, `.docker/`, `deploy/`, `ops/` (no symlink followed, at most 50); relative to the root. A subfolder candidate is never used until mapped (S88) |
    | `files_in_use` | string[] | Added 2026-12-01 (S96): the discovery files actually used, relative to the root: the mapped files or the root file, plus the root override and `docker-compose.worktree.yml` when appended; `[]` when `files_source` is `invalid` or `none` |
    | `root_file` | string \| null | Added 2026-12-01: the root compose file's name when one exists, mapped or not; else `null` |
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

#### `devteam docker status [--path <dir> | --all] [--orphans] [--volumes] [--hint]` — covers S1–S9, S20–S22, S30–S32, S50, S53, S72 — new

- **Response**: `{engine, scope, path, checkouts, stacks: stack[], orphans, warnings}`
  - `--volumes` (added by ADR-0125, read-only): each `stacks[]` entry gains `volumes: {names, digest} | null`. `null` when
    the stack does not qualify for volume removal (§ `down`), the endpoint is remote, or its volumes could not be read.
    `names` are the volumes with the project label and the `<project>_` prefix that no other container uses; `digest` is
    the sha256 hex of the canonical JSON (sorted keys, no spaces) of `{project, volumes, working_dir}`, with the normalized
    working directory and the sorted names. Each entry also gains `skip_reason: "unsafe_name" | null`: a path of the
    stack holds a quote, backtick, `$` or control character, so cleanup never offers it (`volumes: null`).
  - `checkouts`: `[{project_id, path, stacks: [project]}]`, one per checkout in scope, sorted by `path`, including a
    checkout with no stack (`stacks: []`, S4).
  - `scope`: `checkout` (default; the checkout of `--path`, default cwd, with its worktrees) or `all` (every registry checkout).
  - `orphans`: `null` without `--orphans`; with it, `stack[]` of `orphan: true` entries, never repeated in `stacks` (S5).
  - `warnings`: sanitized strings — a remote-context line (S9) and one line per merged port with `all_interfaces` (S2, S72).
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

#### `devteam docker usage [--path <dir> | --all] [--full]` — covers S23–S25, S55, S73, S74 — new

- **Response**: `{engine, mode, projects: [{project_id, path, stacks, containers_bytes, images_bytes, volumes_bytes, volumes_count, reclaimable_bytes}], unattributed: {containers_bytes, images_bytes, volumes_bytes, build_cache_bytes}, totals: {containers_bytes, images_bytes, volumes_bytes, build_cache_bytes, reclaimable_bytes}}`
  - Added by the 2026-11-30 amendment: `mode`, every `containers_bytes`, `volumes_count`. A byte field is an integer when
    its mode measures it and `null` when it does not. The feature is in no release yet, so the int → int-or-null widening
    needs no deprecation; ADR-0014 applies from the first release.
- **`mode: "fast"`** (default). One overall deadline of **15 s** shared by every engine call, under the app's 20 s read
  deadline; past it → 3, `details.reason: "timeout"`. Reads, all with named-field `--format`:
  1. `docker ps -a --size --filter label=com.docker.compose.project --format` with `{{.ID}}`, `{{.Size}}` and the
     `project` and `working_dir` labels → `containers_bytes`: the writable layer, the first number of `{{.Size}}`; its
     `virtual` part is never added. Attributed per stack as in `status`; a `shared_name` stack's containers and unattributed
     compose containers go to `unattributed`.
  2. `docker image ls --filter label=com.docker.compose.project=<project> --format '{{.ID}}\t{{.Size}}'`, one call per
     attributed, non-`shared_name` project → that project's `images_bytes`, deduplicated by image ID. Compose labels the
     images it builds; a pulled image (`postgres:16`) carries no label and counts as `unattributed`.
  3. `docker image ls --format '{{.ID}}\t{{.Size}}'` once → `totals.images_bytes`, deduplicated by ID;
     `unattributed.images_bytes` = total − attributed. An image's size includes layers it shares with other images, so
     these sums can exceed what the disk holds.
  4. `docker volume ls --filter label=com.docker.compose.project --format '{{.Name}}\t{{.Label "com.docker.compose.project"}}'`
     → `volumes_count` per project.
  Not measured in this mode (`null`): every `volumes_bytes`, `build_cache_bytes` and `reclaimable_bytes`. The engine
  sizes volumes only by walking each of them (`docker system df`), which is what took the first version past the app's
  deadline, and build cache and "unused" come only from that same call.
- **`mode: "full"`** (`--full`). `docker system df -v` with named-field `--format` and a 60 s timeout, plus step 1 for
  containers. Images and volumes are attributed by their `com.docker.compose.project` label to an attributed,
  non-`shared_name` stack; the rest and all build cache go to `unattributed` (S24). `reclaimable_bytes` = attributed
  volumes and images no container uses. `volumes_count` as in step 4. The app never passes `--full`.
- Read-only in both modes (S25).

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

#### `devteam docker stop [--path <dir>]` — covers S34–S36, S41–S44, S56, S87, S100 — new, write

- **Canonical form**: literal argv begins `["docker", "stop"]`; otherwise 2, `details.reason: "non_canonical"`, `hint`
  `devteam docker stop --path <dir>` (S42).
- **Behaviour**: for each stack attributed to this checkout (not its worktrees): refuse the whole command with 4,
  `details.reason: "shared_project_name"`, when `shared_name` is true; else
  `docker --context <ctx> compose -p <project> -f <Discovery config files…> down` — never `-v`, `--rmi`, `--remove-orphans`.
  Labels are re-read immediately before each call.
- **Changed files** (added 2026-12-01, S100): before each stack's call, its containers' `com.docker.compose.project.config_files`
  label (comma-separated absolute paths) is compared with the Discovery files it would pass, normalized and order-insensitive.
  When they differ, the stack is listed in `skipped` with `kind: "stack"`, `reason: "files_changed"` and `message`
  `the compose files changed since this stack started; restore them or stop it from its own folder`, and the other stacks
  proceed. When no container carries the label, nothing is compared.
- **Response**: `{engine, path, stopped: [{project, services}], failed: [{project, kind, name, reason}], skipped: [{project, kind, name, reason, message}], volumes_kept: true, nothing_running}`;
  `nothing_running: true` with `stopped: []` when no stack is attributed (S35). Exit 1 when `failed` is not empty.
  A contained stack whose files cannot be matched is listed in `skipped` with `kind: "stack"`, `reason: "no_compose_files"`
  and a fixed `message`; nothing runs for it, and a skip is not a failure (exit code unchanged, S87).
- **Errors**: path not a bound checkout → 3, `not_bound` (S36); remote → 3, `remote_context`, `details.endpoint` (sanitized)
  (S43); Docker unavailable → 3, `details.reason` = `engine.reason` (S44).

#### `devteam docker clean [--apply] --orphans [--volumes] [--project <name>]… [--path <dir> | --all]` — covers S37–S44, S51, S57, S61 — new, write with `--apply`

- **Canonical form**: literal argv begins `["docker", "clean"]`, and when `--apply` is present it is argv[2]:
  `devteam docker clean --apply --orphans …`. A parsed `apply` with any other argv → 2, `non_canonical`, the canonical form
  in `hint`. `--orphans` is required (the only mode) → else 2. `--volumes` with `--apply` requires at least one `--project` → else 2.
- **Candidates**: orphan stacks in scope (as in `status`). `--project` (repeatable) narrows them; with `--apply` the set acted
  on is the intersection of the re-derived orphans and the named projects, so an apply never exceeds what was confirmed.
  A candidate with `shared_name` is skipped, `reason: "shared_project_name"` (S61); one with a path that is unsafe in a
  shell line is skipped, `reason: "unsafe_name"` (ADR-0125).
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

#### `devteam docker up [--apply] --path <dir> [--project <name>] [--expect <digest>] [--stream]` — covers S62–S67, S70, S71, S79–S84, S91, S93, S94, S101 — new, write with `--apply`

- **Canonical form**: literal argv begins `["docker", "up"]`, and when `--apply` is parsed it is argv[2]:
  `devteam docker up --apply --path <dir> --project <name> --expect <digest> [--stream]`, with `--stream` accepted anywhere
  after `--apply`, like the other flags (§ `--stream` below). A parsed `apply` with any other argv → 2,
  `non_canonical`, the canonical form in `hint` (S70). The same rule as `clean --apply`, so the Codex prefix
  `devteam docker up --apply` is reliable; the ask-rule prefixes do not change. `--apply` without `--expect` → 2,
  `expect_required`, before anything is read (S82).
- **Target**, re-derived on every call (with `--apply`, from labels re-read right before compose runs):
  1. With `--project <name>`: the attributed stack of this checkout or one of its worktrees whose `project` is `<name>`;
     else this checkout's own `project` resolution (as `devteam docker project --path <dir>`) when its `project` is `<name>`
     and `has_compose`; else 2, `details.reason: "unknown_project"`, `details.valid_projects` (sorted). So an apply that
     names the previewed project fails rather than start a different one when the name changed in between (S65).
  2. Without `--project`: the attributed stack whose working directory is the `--path` folder itself (`Ctx.own`) when there
     is exactly one; more than one → 2, `project_required`, `details.valid_projects`; none → this checkout's `project`
     resolution (`new_stack: true`).
  The working directory is the stack's normalized `working_dir`, or the checkout root for a new stack.
- **Refusals**, in both modes, before `compose config` runs and before any compose write:
  - the working directory is an orphan's → 3, `orphan`, `hint` `devteam docker clean --orphans --path <dir>`;
  - Discovery finds no compose file there → 3, `no_compose`;
  - a new stack (no attributed stack matched) whose `project` resolution has `worktree` set, so the `--path` folder is a
    worktree with no containers under its name → 3, `worktree_not_started`, `details.hint`
    `skills/shared/worktree/references/docker-isolation.md` (creating its override is that file's job, in the agent session) (S81);
  - a remote `include` or `extends` reference (below) → 3, `remote_include`, `details.references` (sanitized); `compose config`
    is **not** run, since Compose would fetch the reference to evaluate it (S83);
  - the project name is shared → 4, `shared_project_name`, `details.projects`, and `details.cause` naming which check fired.
    Compose keys containers, volumes and networks by project name, so `up` with that name would adopt or recreate another
    checkout's resources:
    - `containers` — a container **in any state** carrying the project label has another `working_dir` (S66);
    - `checkout` — another registered checkout or worktree (registry `all_checkouts` plus `git worktree list`) resolves to
      the same project name (S80).
  - leftover volumes or networks labelled `com.docker.compose.project=<name>` while no container of this working directory
    carries the name are **not** a refusal: Compose does not label a volume with the folder that created it, so this
    checkout's own volumes (kept by `stop` and `down`) cannot be told from another checkout's. They are reported as the
    risk `{service: null, flag: "reuses_volumes", detail: <volume names, then networks>}`, listed first, and the user
    confirms knowingly (S79, user decision 2026-12-01).
- **`include` / `extends` scan**: before `compose config`, `up` reads the Discovery files as YAML for a top-level `include`
  and each service's `extends.file`. Only the Discovery files themselves are scanned (one level): an included file's own
  `include` or `extends` is not read by the scan. A reference is remote when it is a git reference, starts with `oci://`,
  `http://` or `https://`, or contains `://` anywhere; any remote reference refuses the call (`remote_include`). Local
  references, resolved against the file that names them, are listed as absolute paths in `included_files`.
- **Preview reads**: the Discovery files, the stack's containers (from `status`), the project's labelled volumes and
  networks, and `docker compose -p <project> -f <files…> config --format json` (timeout, stderr discarded,
  `COMPOSE_PROJECT_NAME` unset). `config_digest` is the sha256 hex of that command's stdout, the bytes as returned. Only
  service names and the risk inputs below are kept; `environment`, `env_file` contents, labels and every other key are
  never kept or printed (S49 holds).
- **`risks`**: `[{service, flag, detail}]`, the shapes local-environment § Start flags for `/devteam:up`. `detail` is `null`
  for a flag with nothing to add. Sorted by `service`, then `flag` (S84):
  - `privileged`; `host_root_mount` (a bind source of `/`); `docker_socket_mount` (a bind source ending in `docker.sock`);
    `network_mode_host`; `pid_host`; `cap_add` (`detail`: the capabilities); `build` (`detail`: the context relative to the
    working directory, since Dockerfile steps run when the image is missing); `all_interfaces_port` (`detail`: the
    published port, when its host IP is empty, `0.0.0.0` or `::`);
  - `socket_mount` (`detail`: the source) — a bind source ending in `.sock` other than `docker.sock`, or under `/run` or `/var/run`;
  - `npipe_mount` (`detail`: the source) — a Windows named pipe as a mount source;
  - `sensitive_mount` (`detail`: the source) — a bind source equal to or under `$HOME` itself (a subfolder of the working
    directory is not), `/etc`, `/proc`, `/sys`, `/dev`, `/root`, `/boot` or `/var/lib/docker`;
  - `bind_outside_checkout` (`detail`: the source) — a bind source outside the working directory not already flagged above;
  - `volume_driver_bind` (`detail`: the volume) — a top-level volume whose `driver_opts` bind a host `device`;
  - `devices` (`detail`: the devices);
  - `security_opt_unconfined` (`detail`: the option) — `seccomp:unconfined`, `apparmor:unconfined`, `label:disable` or
    `systempaths=unconfined`;
  - `userns_host`, `ipc_host`, `uts_host`, `cgroup_host`;
  - `shared_namespace` (`detail`: the value) — a `container:` or `service:` value of `network_mode`, `pid` or `ipc`;
  - `build_ssh`, `build_network_host`, `build_entitlements` (`detail`: the entitlements);
  - `privileged_hook` — a `post_start` or `pre_stop` hook with `privileged: true`;
  - `provider` (`detail`: the provider type) — Compose runs a host program for the service; `use_api_socket`;
  - `env_file_outside_checkout` (`service: null`, `detail`: the path, or `<file>: env_file could not be read`) — an
    `env_file` of a compose file, or of one it includes or extends, that resolves outside the checkout or cannot be
    placed; read from the source files, since Compose drops the key from the resolved configuration (added 2026-12-26);
  - `secret_outside_checkout`, `config_outside_checkout` (`service: null`, `detail`: `<name>: <file>`) — a top-level
    `secrets` or `configs` `file:` that resolves, symlinks followed, outside the working directory (added 2026-12-26);
  - `root_file_ignored` (added 2026-12-01, S101) — `service: null`, when `files_source` is `mapped` and a root compose file
    exists; `detail` `project.json maps <files>; <root_file> at the root is not used`.
- **One start at a time** (added 2026-12-25, ADR-0127): once the target is resolved, `--apply` takes a store lock keyed by the
  compose project name, without waiting, and holds it until Compose returns and the response is built. When a live process
  holds it → 4, `up_in_progress`, `details.project`, and nothing starts. Another project name is never blocked. A lock whose
  process is gone is taken over after 30 s. A preview takes no lock, and `down` and `stop` do not check it. With `--stream`
  the refusal is the one-line JSON of the other refusals before Compose.
- **Apply**: the target and the refusals above run again on labels re-read now; then `compose config` runs again, and a
  digest other than `--expect` → 4, `config_changed`, and nothing starts (S82). Then
  `docker --context <ctx> compose -p <project> -f <files…> up -d`, `cwd` the working directory,
  `COMPOSE_REMOVE_ORPHANS=false`, timeout **900 s** (a missing image may be pulled or built under Compose's default
  `pull_policy: missing`). Never `--build`, `--pull`, `--force-recreate`, `--remove-orphans`, `--renew-anon-volumes`. On
  timeout the compose process group is killed and the project is listed in `failed` with `reason: "timeout"`. When the
  re-read after a failed or timed-out `compose up` itself fails (Docker unavailable), the response keeps `failed` and
  reports `started: []` instead of raising.
- **Response**: `{engine, path, applied, project, name_source, new_stack, working_dir, worktree, config_files, included_files, config_digest, services: [{service, state, build}], risks, started: [service], failed: [{project, kind, name, reason}]}`.
  `name_source` is `attributed` for an existing stack, else the `project` resolution's value. `state` is the engine state
  of the service's container, `null` when none exists. `working_dir`, `config_files` and `included_files` pass through the
  sanitizer. Preview: `applied: false`, `started: []`. After apply, `started` lists the services whose container runs,
  re-read from labels. Exit 1 when `failed` is not empty.
- **Errors**: path not a bound checkout → 3, `not_bound`. `--apply` on a remote context → 3, `remote_context`,
  `details.endpoint` (sanitized); a preview there runs as a read and changes nothing. Docker unavailable: `--apply` → 3,
  `details.reason` = `engine.reason`; a preview → exit 0, `engine.available: false`, `project: null`, `services: []`,
  `risks: []`, `included_files: []`, `config_digest: null`. `compose_version` null → 3, `compose_missing`, in both modes (the
  preview needs `compose config`). `compose config` failing (unreadable or invalid compose files) → 3, `config_unreadable`,
  in both modes: nothing starts from a configuration the preview could not show.

#### `devteam docker down --path <dir> --project <name> [--volumes --expect <digest>] [--if-idle] [--stream]` — covers S68–S71, S87, S92–S94, S100 — new, write

- **Canonical form**: literal argv begins `["docker", "down"]`; otherwise 2, `non_canonical`, `hint`
  `devteam docker down --path <dir> --project <name>`. `--project` is required. An optional `--stream` may appear anywhere
  after the leaf (§ `--stream` below).
- **Target**: the attributed stack of this checkout or one of its worktrees whose `project` is `<name>`, from labels re-read
  right before the call; else 2, `unknown_project`, `details.valid_projects`. Refusals as `up`: `orphan` → 3 (use `clean`),
  `no_compose` → 3, `shared_name` → 4, `shared_project_name` — the `containers` cause only; `down` does not run `up`'s
  volume, checkout, worktree, `include` or digest checks.
- **Changed files** (added 2026-12-01, S100): the stack's `config_files` label is compared with the Discovery files as in
  `stop`; when they differ → 4, `details.reason: "files_changed"`, `details.project`, `details.started_with` and
  `details.current` (paths sanitized), `hint` to take it down from the files that started it or restore `project.json`;
  nothing is brought down. No label on any container → no comparison.
- **Behaviour**: `docker --context <ctx> compose -p <project> -f <files…> down`, `cwd` the working directory,
  `COMPOSE_REMOVE_ORPHANS=false`, the same timeout as `stop` — never `-v`, `--rmi`, `--remove-orphans`. Other stacks of the
  checkout, its worktrees included, are not touched. `stop` is unchanged and still brings down every stack of the checkout
  itself.
- **Response**: `{engine, path, project, working_dir, worktree, config_files, stopped: [service], failed: [{project, kind, name, reason}], skipped: [{project, kind, name, reason, message}], volumes_kept: true}`.
  `stopped` is computed from a container list read after `compose down` returns (2026-12-01), not from the list read
  before it. Exit 1 when `failed` is not empty. The named stack, when contained and unmatched, is returned in `skipped` with
  `reason: "no_compose_files"` as in `stop`, before the stack refusals run; nothing is brought down (S87).
- **Only when idle** (`--if-idle`, ADR-0125): after every refusal above and right before `compose down`, the
  containers are listed again; when any container of the project is not `exited`, `created` or `dead` → 4,
  `details.reason: "stack_not_idle"`, `details.project`, `details.services`; nothing is stopped.
- **Volumes** (`--volumes --expect <digest>`, ADR-0125; without the flag nothing above changes). A stack qualifies only
  when its root is a linked worktree or a path in the worktree location, its name equals the isolated name derived from
  that root, and no other live worktree derives the same name. `down` still never passes `-v` to Compose. Refusals, all
  before anything stops:

  | Refusal | Exit | `details.reason` |
  |---|---|---|
  | `--volumes` without a valid `--expect`, or `--expect` alone | 2 | `expect_required` |
  | The stack does not qualify | 3 | `not_isolated` |
  | Another live worktree derives the name, or that cannot be read | 4 | `shared_project_name` |
  | The digest differs, or the volumes cannot be read | 4 | `volumes_changed` |

  After a successful `compose down`, each confirmed volume is checked again and removed with `docker volume rm -- <name>`;
  a failed `down` removes none. The body gains `volumes_removed: [name]`; `volumes_kept` is `false` only when at least one
  was removed; a volume still in use or not removable goes to `failed[]` with `kind: "volume"` (exit 1). Anonymous volumes
  and volumes with a fixed `name:` are kept.

#### `--stream` on `up --apply` and `down` — covers S91–S94 — added 2026-12-01 (ADR-0081 amendment)

- **Where it applies.** `up --apply` and `down` only. `up --stream` without `--apply` → 2, `details.reason:
  "stream_requires_apply"`, before anything is read. The refusals, target resolution, digest check and timeouts of each
  command are unchanged.
- **Output with `--json`**: JSON Lines on stdout, one compact object per line (the emitter's streaming mode, entered for
  these two commands only when `--stream` is present):
  - `{"event": "output", "line": "<text>", "ok": true}` — one per line Compose writes, stdout and stderr merged, read line
    by line while the process runs. Each line has ANSI escapes and control characters removed, secret-looking tokens
    redacted by the existing sanitizer, and is cut to 500 characters; blank lines are skipped. Redaction is best-effort:
    it matches known token shapes, so a secret in another shape can pass through, and the log is not safe to share. At most 5000 `output`
    events per run; later lines are counted, not emitted (S93).
  - `{"event": "result", …the command's body as without --stream…, "output_lines": <emitted>, "output_dropped": <not emitted>, "ok": …}`
    — always the last line of a run that reached Compose; `ok` and the exit code are those of the same run without
    `--stream` (S91, S92).
  - A refusal or error raised before Compose starts is one line: `{"event": "error", "ok": false, "error", "exit_code", …}`,
    the error document the command prints today plus `event` and `exit_code` (the shape `notifications watch` uses), and
    the process exits with that code; no `output` event precedes it (S94).
- **Output without `--json`**: the sanitized lines as plain text while Compose runs, then today's human summary.
- **Compose child process**: as without `--stream`, plus `COMPOSE_PROGRESS=plain`, `COMPOSE_ANSI=never` and
  `BUILDKIT_PROGRESS=plain` in its environment. Timeouts are unchanged (900 s for `up`, the `stop` timeout for `down`);
  on timeout the process group is killed as in the non-stream run, and the `result` event reports it in `failed`.
- **Additive**: `output_lines` and `output_dropped` exist only on the `result` event; the non-stream bodies do not change
  (ADR-0014).

#### `devteam docker map --apply --path <dir> (--file <f>… | --clear)` — covers S89, S98 — new, write (ADR-0085)

- **Write-only leaf.** There is no preview form: without `--apply` → 2, `details.reason: "apply_required"`, `hint` naming
  the apply form; the mapping is read through `devteam docker project` (`files_source`, `mapped_files`, `mapping_error`).
- **Canonical form**: literal argv begins `["docker", "map", "--apply"]`; otherwise 2, `non_canonical`, `hint`
  `devteam docker map --apply --path <dir> --file <relative path> [--file ...] | --clear`. `allow_abbrev=False`.
  Exactly one of `--file` (repeatable) or `--clear` → else 2, `file_or_clear`.
- **Validation** (ADR-0085 rule 2, before the lock): each `--file` is relative on every platform, has no `..`, and after
  realpath is a regular `.yml` / `.yaml` file inside the checkout; at most 20 entries. Any failure → 2,
  `details.reason: "invalid_mapping"`, and nothing is written.
- **Running-stack guard** (added 2026-12-01, S98, ADR-0085 amendment): before the lock, when the engine answers, `map`
  reads this checkout's attributed stacks. If a stack attributed to the checkout root itself (worktree stacks excluded)
  has running containers, and the files in use after the write would differ from the current ones → 4,
  `details.reason: "stack_running"`, `details.projects` (the stack names, sorted), `hint`
  `take the stack down first: devteam docker down --path <dir> --project <name>`; nothing is written. A write that leaves
  the files in use unchanged is not refused. When the engine does not answer, the write goes ahead unchecked.
- **Write**: `project.json`'s `docker.compose_files` set to the relative list (or removed with `--clear`, dropping an empty
  `docker` block). Every other key is kept, the schema number is unchanged, the write is atomic and serialised against
  other `docker map` writes by a per-project lock. The file is never committed. No engine call.
- **Response**: `{path, project_file, applied: true, cleared, committed: false, files_source, mapped_files, config_files, stack_check}`,
  re-read from the file just written. `stack_check` (added 2026-12-01) is `checked` when the running-stack guard read the
  engine, `skipped` when the engine did not answer.
- **Errors**: path not a bound checkout → 3, `not_bound`.
- **Errors**: `not_bound`, `remote_context`, Docker unavailable and `compose_missing` as `up --apply`.

#### Provider ask rules — covers S41, S71, S89 — `permissions.py` (ADR-0032 amendments 2026-11-30, ADR-0085)

| Provider | Rule text |
|---|---|
| claude | `Bash(devteam docker stop)`, `Bash(devteam docker stop *)`, `Bash(devteam docker clean --apply)`, `Bash(devteam docker clean --apply *)`, `Bash(devteam docker up --apply)`, `Bash(devteam docker up --apply *)`, `Bash(devteam docker down)`, `Bash(devteam docker down *)` in `permissions.ask` |
| opencode | the same eight patterns, each `"ask"`, in `permission.bash` |
| codex | `prefix_rule(decision = "prompt")` with `pattern` `["devteam", "docker", "stop"]`, `["devteam", "docker", "clean", "--apply"]`, `["devteam", "docker", "up", "--apply"]` and `["devteam", "docker", "down"]` |
| claude (2026-12-01, ADR-0085 rule 7) | adds `Bash(devteam docker map --apply)`, `Bash(devteam docker map --apply *)` in `permissions.ask` |
| opencode (2026-12-01) | the same two patterns, each `"ask"`, in `permission.bash` |
| codex (2026-12-01) | adds `prefix_rule(decision = "prompt")` with `pattern` `["devteam", "docker", "map", "--apply"]` |

`permissions.py` stays the one source of rule text; merged on bind/sync and by the delegated installers via
`scripts/lib/permission_rules.py`, removed on unbind, exactly as the existing integration rules. A preview
(`clean` or `up` without `--apply`) and every read match no rule. `--stream` (2026-12-01) adds no rule: it follows the
leaf (and `--apply`), so `devteam docker up --apply … --stream` and `devteam docker down … --stream` match the existing
prefixes on every provider in `ALL_PROVIDERS`. This table covers `devteam docker` only;
the `devteam git cleanup --apply` rule is recorded in ADR-0084 rule 8.

#### Client classification — `compat.py`

`("docker", "project" | "status" | "doctor" | "usage" | "logs")` → `READ_ONLY`; `("docker", "stop")`,
`("docker", "clean")`, `("docker", "up")`, `("docker", "down")` → `STORE_NEUTRAL` (they change the engine, no declared
store shape; `up` is classified per command, its preview included, as `clean` is). `up` and `down` follow `stop` for
`NEEDS_MACHINE_LAYOUT`. `("docker", "map")` → `MUTATING` (2026-12-01): it writes the committed `project.json`, a declared
store shape, so a client's schema declaration applies to it. `--stream` does not change any classification. Account gate:
not exempt.

#### Session-start hint — covers S30–S33

`scripts/hooks/session-start.sh` runs `devteam docker status --hint --path "$PROJECT_ROOT"` only when `devteam` and
`docker` are on `PATH` and the project root holds a compose file; each output line is enqueued through
`scripts/hooks/lib/context-hints.sh` (ADR-0048 caps apply). The hook waits no longer than the command's 2 s deadline.

#### Desktop app IPC — covers S53–S57, S59, S60, S75–S78, S82, S84, S89, S95, S96, S98, S99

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
| `docker:up` | project id, stack project name or `null` | the name must be `null` (the checkout's own stack or a new one) or a `stacks[].project` of the main process's last `status` body for that project; runs the preview `docker up --path <root> [--project <name>] --json`; shows a **native** dialog built from the preview body (working directory, `config_files`, `included_files`, services, `risks`; type `warning` when `risks` is not empty); on confirm `docker up --apply --path <root> --project <preview.project> --expect <preview.config_digest> --json`, the digest of the preview the dialog showed, never one the renderer sends |
| `docker:down` | project id, stack project name | the name must be a `stacks[].project` of the main process's last `status` body for that project; runs `status` again and shows a **native** dialog built from that stack's entry (working directory, `config_files`, services, volumes and images kept); on confirm `docker down --path <root> --project <name> --json` |
| `devteam:docker-map` | project id, `{files: string[]}` or `{clear: true}` | refused unless an app window has focus (logged); each file must be a relative path without `..`, `\`, a drive letter or a leading `-`, no duplicates, 1–50 entries; then `docker map --apply --path <root> (--file <f>… \| --clear) --json`. No native dialog: the renderer's mapping form is the gesture, and the CLI re-validates (ADR-0085) |
| `docker:openPort` | project id, service, host port | checks the port against the main process's last `status` body for that project (TCP, `url` exactly `http://localhost:<port>`), then `shell.openExternal(url)`; anything else is refused |

`docker:stop`, `docker:cleanOrphans`, `docker:up` and `docker:down` resolve to `{outcome: "cancelled"}` when a native dialog is dismissed and `{outcome: "done", body}` after the CLI ran (the body may carry `failed`); a CLI failure resolves as the app's `OperationResult` failure (`ok: false` with the envelope's `error`), like every other channel. Logs list only this checkout's own services. The confirmations follow the existing `confirmConsent` pattern in `app/src/main/ipc.ts`. The renderer renders log
lines as plain text only (no HTML, no ANSI-to-HTML). Port links open only loopback `url` values. Stop and clean are
disabled when `engine.available` is false or `engine.remote` is true (S59); Up and Down follow S78. Only `docker:up` starts
a stack, and only after its native dialog (S76, S77). One action per project runs at a time (the main process's `busy`
set covers every write, `devteam:docker-map` included).

Added 2026-12-01 (S95, S96, S98, S99):

- **Live output.** `docker:up` and `docker:down` also take an `operationId` the renderer generates (`crypto.randomUUID`);
  the main process refuses one that is not UUID-shaped. After the native confirm they run the `--stream` variant of the
  apply command through the app's stream runner (`app/src/cli/stream.ts`). Each `output` event is pushed on
  `devteam:docker-output` (`CHANNELS.dockerOutput`) as `{projectId, operationId, line}`, to the invoking `webContents`
  only. The `result` event is parsed by the existing `up` / `down` body parsers and resolves the invoke as today; an error
  line maps to the existing `OperationResult` failure with the same refusal messages. When the installed CLI rejects
  `--stream` as an unknown argument (an older CLI), the app runs the same apply without `--stream` and shows no live
  lines. The preload exposes
  `onDockerOutput(listener)`, which returns an unsubscribe function. The renderer shows lines as plain text only.
- **Project read.** The `docker project` body (`files_source`, `files_in_use`, `root_file`, `candidates`) is read when the
  tab opens, after a mapping is saved and after each Up or Down ends, and reused between status polls; it is not read on
  every poll.
- **Mapping.** The renderer disables Change while one of this checkout's own stacks runs; the CLI's `stack_running`
  refusal (exit 4) is still the guard and reaches the dialog as a failure with its own message.

Deadlines: the `up` preview uses the read deadline; `docker up --apply` uses **16 min**, above
the CLI's 900 s compose timeout so the CLI reports a timeout before the app kills it; `down` uses the write deadline, as
`stop` does.

### Schema
none — no store record is added; `MACHINE_LOCAL_RECORDS` is unchanged (ADR-0081 § 5).

### Error Format
The CLI envelope in `CLAUDE-md/cli.md` § The `--json` contract and its exit-code table (1 findings, 2 usage,
3 environment, 4 conflict). Refusals carry `details.reason` from: `not_bound`, `remote_context`, `not_installed`,
`daemon_down`, `permission_denied`, `timeout`, `non_canonical` (2), `shared_project_name` (4; on `up` with `details.cause`), `no_stack`, and since the
2026-11-30 amendments `unknown_project` (2), `project_required` (2), `expect_required` (2), `no_compose` (3), `orphan` (3),
`compose_missing` (3), `config_unreadable` (3), `worktree_not_started` (3), `remote_include` (3), `config_changed` (4), and since
the 2026-12-01 amendments `apply_required` (2), `file_or_clear` (2), `invalid_mapping` (2), `stream_requires_apply` (2) and
`stack_running` (4), and `files_changed` (4 on `down`; a `skipped` reason on `stop`), and since the 2026-12-25 amendment
`up_in_progress` (4, on `up --apply`). `no_compose_files` is a
`skipped` reason, never a refusal. A `failed` entry's
`reason` is free text from that same sanitizer (for example a network still attached to a container outside the set).

### Dependency Order
1. `docker.py` read model (engine and remote check, attribution, orphan rule, `project`, `status`) — every other piece
   consumes it.
2. `doctor`, `usage`, `logs`, `stop`, `clean`, the `compat.py` classification and the `test_json_contract.py` fixtures in
   the same change (the client-gate test fails on an unclassified command).
3. Skill and command delegation, the session-start hint, the ask rules — need the CLI surface fixed.
4. The app tab last — it consumes the frozen JSON shapes.
5. Amendment 2026-11-30: the `port` merge, `stack.config_files`, the fast `usage`, `up`, `down`, their `compat.py` rows,
   ask rules and `test_json_contract.py` fixtures in one CLI change, every provider in `ALL_PROVIDERS` covered; then the
   app's IPC channels and the renamed tab.
6. Amendment 2026-11-30 (`up` review fixes): the `include` scan, `config_digest` and `--expect`, the shared-name causes,
   `worktree_not_started` and the larger risk list in `docker.py` with their `test_json_contract.py` fixtures first; the
   app's `docker:up` digest pass-through and dialog after, since they consume `config_digest` and `included_files`.

7. Amendment 2026-12-01 (ADR-0085): `project.py` mapping read, validation and locked write first; then `discovery_files()`
   with the mapping, the deepest-root attribution and the `no_compose_files` skip in `docker.py`; `docker map`, its
   `compat.py` row, ask rules on every provider in `ALL_PROVIDERS` and `test_json_contract.py` fixtures in the same CLI
   change; the app's mapping UI last, since it consumes `files_source`, `candidates` and the `map` body.
8. Amendment 2026-12-01 (live output and precedence): the precedence swap in `discover()`, the `project` fields
   `files_in_use` and `root_file`, `candidates` always filled, the `map` running-stack guard, `--stream` on `up --apply`
   and `down` with its canonical-form and ask-rule tests over `ALL_PROVIDERS`, and the `test_json_contract.py` fixtures in
   one CLI change; then the app's stream operations, the `devteam:docker-output` channel, the log panel and the compose
   files strip, since they consume the stream events and the new `project` fields.
9. Amendment 2026-12-25 (ADR-0127): the `up --apply` lock and `up_in_progress` in `docker.py`, before the skill lets a
   sub-agent start a stack.

### Open Points
- none

### Amendment Log
- 2026-11-30 | software-architect | Folded the stage-3 security sign-off: literal-argv canonical forms with `allow_abbrev=False`, `clean --apply` as the canonical prefix, fail-closed orphan rule and worktree locations, `shared_project_name` refusal, ID-only removal with prefix and reference guards, `COMPOSE_REMOVE_ORPHANS=false`, context pinning and allowlist remote check, named-field reads, log redaction order, `--project` binding, native main-process dialogs | security-specialist findings 1–16 before implementation
- 2026-11-30 | software-architect | `status.checkouts` (S4 needs a checkout with no stack); hint deadline shared with `git worktree list`; orphan requires a readable `<checkout>/<worktree_path>` and a local engine; `doctor.socket` is `null` when not checkable; `logs` reason `no_stack`; `failed.reason` is sanitized free text | implementation feedback from step 4 (backend-developer)
- 2026-11-30 | software-architect | App IPC: `docker:status` also returns the `project` body when no stack runs; new `docker:openPort` (main-validated loopback open); stop/clean resolve `{outcome}`; logs stay checkout-only | ui-ux-designer step 9a questions
- 2026-11-30 | software-architect | App IPC failures resolve as `OperationResult` (`ok: false`) instead of rejecting | consistency with the app's existing channels and toast flow (frontend-developer step 9b)
- 2026-11-30 | backend-developer | `clean` also skips (`shared_project_name`) an orphan whose isolated name a live worktree of any registry checkout derives; `usage` size cells accept human sizes; `_bind_probe` counts only `EADDRINUSE` (and `EADDRNOTAVAIL` for a non-local host IP); `docker clean` joins `NEEDS_MACHINE_LAYOUT`; no `--json` shape change | approved review fixes
- 2026-11-30 | software-architect | New writes `up` (preview-first, canonical `docker up --apply`, target attributed or the checkout's own resolution, `risks`, 900 s compose timeout) and `down` (one attributed stack, worktree stacks included); reasons `unknown_project`, `project_required`, `no_compose`, `orphan`, `compose_missing`; ask rules for both on every provider; `port` entries merged per `(host_port, container_port, protocol)` with `host_ips`; `stack.config_files`; `usage` fast mode by default (`ps --size`, label-filtered `image ls`, `volume ls`, 15 s deadline) with `--full` keeping `system df -v`, new `mode`, `containers_bytes`, `volumes_count`, unmeasured bytes `null`; IPC `docker:up` and `docker:down` with native dialogs | User decision reversing ADR-0081's start-stays-in-chat scope cut (ADR-0081 amendment 2026-11-30); `usage` exceeded the app's 20 s read deadline; duplicate IPv4/IPv6 port rows
- 2026-11-30 | software-architect | `up` review fixes: `shared_project_name` on `up` gains `details.cause` (`containers`, `checkout`; leftover volumes became the `reuses_volumes` risk on 2026-12-01); new refusals `worktree_not_started` (3, `details.hint`), `remote_include` (3, `details.references`, `compose config` not run), `config_changed` (4) and `expect_required` (2); preview fields `config_digest` (sha256 of `compose config --format json` stdout) and `included_files`; `up --apply` requires `--expect <digest>`; fifteen new `risks` flags; `Ctx.own` wording for the no-`--project` target; a failed re-read after `compose up` keeps `failed`; project names fully matched, `compose config` service names filtered, `working_dir`/`config_files`/`included_files` sanitized; Error Format lists every reason with its exit code; IPC `docker:up` passes the previewed digest and lists `included_files` | security-specialist findings 1–6, software-architect finding 1 (ADR-0081 "what it does not cover"), backend-reviewer finding 1 and the user's approval of the digest, risk-list and `include` decisions
- 2026-12-01 | software-architect | Attribution goes to the deepest containing root over every registered checkout and worktree (amends ADR-0081); a contained stack whose first discovery file's directory is not its `working_dir` gets `config_files: []` and is listed by `stop` and `down` under the new `skipped` array (`reason: no_compose_files`, not a failure); Discovery uses the `docker.compose_files` mapping when no root file exists; `project` adds `files_source`, `mapped_files`, `mapping_error`, `candidates`; new write-only leaf `docker map --apply` (`apply_required`, `file_or_clear`, `invalid_mapping`), its ask rules on every provider and its `MUTATING` classification; IPC `devteam:docker-map` (focus check, relative paths only); dependency step 7 | ADR-0085; scoped-review `[SPEC-DRIFT]` finding on the implemented CLI
- 2026-12-01 | software-architect | A valid `docker.compose_files` mapping now wins over the root compose file (Discovery invariant, `project.config_files`, `files_source`); `project` gains `files_in_use` and `root_file`, and `candidates` is always filled with the root files first; `--stream` on `up --apply` and `down` (JSON Lines `output` and `result` events, `output_lines`, `output_dropped`, lines sanitized and capped at 500 characters and 5000 events, one-line refusals, `stream_requires_apply`), canonical forms with an optional `--stream`, ask-rule prefixes unchanged; `map --apply` refuses `stack_running` (4) and reports `stack_check`; IPC `operationId` on `docker:up` / `docker:down`, push channel `devteam:docker-output`, cached project read; dependency step 8 | User decisions 2026-12-01 (mapping wins over the root file; the live log stays below the card until closed); ADR-0081 and ADR-0085 amendments of the same date
- 2026-12-01 | software-architect | Scoped-review fix round: `down` refuses `files_changed` (4, `started_with`, `current`) and `stop` skips with it when a stack's `config_files` label differs from the Discovery files (label read for comparison only, never as `-f`); `clean` unaffected (removes by ID); `root_file_ignored` risk on `up`; the streamed pre-Compose error line carries `event: "error"` and `exit_code`; output redaction is best-effort; `down`'s `stopped` comes from a container list read after `compose down`; the app falls back to the non-stream call when a CLI rejects `--stream` | User decisions R1 and R2 (2026-12-01); scoped-review findings
- 2026-12-25 | backend-developer | `status --volumes` and `down --volumes --expect` for isolated worktree stacks (`not_isolated`, `volumes_changed`, `volumes_removed`); `down --if-idle` (`stack_not_idle`); `unsafe_name` in `status --volumes` and the `clean` preview | ADR-0125, docs/specs/teardown.md § B
- 2026-12-25 | software-architect | `up --apply` takes a lock per compose project name and refuses a second simultaneous start with `up_in_progress` (4, `details.project`); no response field changes | ADR-0127 lets sub-agents start a stack, and parallel ones could otherwise run `compose up` for the same project at once
- 2026-12-26 | backend-developer | `risks` gains `provider`, `use_api_socket`, `secret_outside_checkout` and `config_outside_checkout` | user decision in the environment catalog review (ADR-0127)
- 2026-12-26 | backend-developer | `risks` gains `env_file_outside_checkout` | user decision in the environment catalog re-review (ADR-0127)
