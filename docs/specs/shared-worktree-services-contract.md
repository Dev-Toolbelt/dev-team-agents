---
spec: shared-worktree-services.md
---

## Contract — Shared services for isolated worktree stacks

Decision record: [ADR-0131](../development/adrs/0131-isolated-worktree-stacks-share-data-services-through-a-separate-compose-project.md).
Every `--json` body follows the envelope in `CLAUDE-md/cli.md` § The `--json` contract. The `engine` object, the
engine-call invariants, `risks` and the refusals `not_bound`, `remote_context`, `compose_missing`,
`config_unreadable`, `remote_include`, `shared_project_name` and the engine reasons are those of
`docker-integration-contract.md`; this file names them and does not redefine them. "Step 4" is
`skills/shared/worktree/references/docker-isolation.md` § Step 4.

### Interfaces

#### Rules for every leaf

- The leaves are `devteam docker shared plan|up|recreate|release|status|down`. Parsers use `allow_abbrev=False`.
- `--path <dir>` resolves the checkout as `devteam docker` does. It may be any checkout or worktree of the bound project, except where a leaf says it must be a linked worktree.
- A write runs only with `--apply` as the first word after the leaf; the literal argv starts `docker shared <leaf> --apply`, else exit 2, `non_canonical`. Without `--apply`, `recreate`, `release` and `down` preview. The preview of `up` is `plan`: `up` without `--apply` exits 2, `apply_required`.
- `--expect <digest>` is the 64-hex digest of the preview. It is required by `up`, `recreate`, `--drop-data` and `--volumes`, and by any `release` or `down` whose `lost_databases` is not empty. Missing or malformed: 2, `expect_required`. Different from the one recomputed under the lock: 4, `plan_changed`, nothing done.
- Exit codes: 0 done or previewed, 1 a write finished with entries in `failed`, 2 usage, 3 environment, 4 conflict. `plan` and `status` exit 0 when the engine is absent or remote, and say so in `engine`.
- Every engine write pins the resolved local context. Engine and database error text never reaches the output; a fixed reason does.
- No leaf prints, logs or stores an environment value. A difference is reported by setting name only (`environment.POSTGRES_USER`).
- **Keyed hashes.** Definitions and digests here are HMAC-SHA256, because a plain hash would let someone who sees it test password guesses. The key is the machine-local one that `credentials_local.py` already keeps in the machine folder (mode 600, never exported, ADR-0013), with the prefix `shared-services:`. It is not a user credential, so ADR-0010 does not apply to it. A definition is not part of any JSON output. If the key is lost, every definition differs and `recreate` settles it.

#### Names and labels — covers S6, S7, S32, S48, S52, S58

| Item | Value |
|---|---|
| Shared project | `<base>-shared-<6 hex>`: `base` as `docker.py` derives it for `-wt-` names; the hex starts the sha256 of the `project_id`. When a record exists, its name is used, so renaming the repository's folder does not change it |
| Its `--project-directory` | The project's machine-local folder, so `com.docker.compose.project.working_dir` is in no checkout. A store that lies inside a bound checkout is refused: 3, `store_inside_checkout` |
| Labels on its containers, volumes and network | `io.devteam.shared=<shared project>` and `io.devteam.project=<project_id>`; containers also carry `io.devteam.definition=<64 hex>` |
| Database | `wt_<slug>_<lease id>`, at most 48 characters, matching `^wt_[a-z0-9_]+$`. `slug` is the worktree slug with `-` as `_`, cut to fit. The rest of PostgreSQL's 63 is left for test suffixes |
| Lease id | 8 random hex characters, made once per lease and never derived from the path |
| Marker | `devteam-lease` in the worktree's private git directory (`git rev-parse --git-dir`), holding the lease id |

A container, volume or network that has the shared project's name, or a volume name that the project would use, without these labels makes every write exit 4, `shared_project_name`. Containers must also match on `working_dir`.

#### Which lease is a worktree's own — covers S14, S32, S35, S54, S55

The marker decides. It goes away with the worktree's private git directory, moves with `git worktree move`, and is in no commit. A worktree whose private git directory does not point back to it is refused as `not_a_worktree`, so a copied folder cannot use the original's marker.

| Marker | Record | Result |
|---|---|---|
| Names a live lease | Same path | That lease |
| Names a live lease | Another path, which no longer exists | The worktree was moved: the lease gets the new path and project name, and keeps its databases |
| Names a `retained` entry | | `up` makes it live again, with the servers of its databases as shared. This happens only after a rebuild, because `release` deletes the marker |
| Absent, or names no entry | A live lease has this path | That lease is another worktree's: `up` turns it into `retained` first, then makes a new one |
| Absent, or names no entry | None | A new lease |

`up` writes the marker before the record. An entry is **held** when it is live, or when the marker of an existing worktree names it.

#### The declaration in `project.json` — covers S2–S5, S38

```json
"docker": {
  "shared_services": {
    "db":      {"class": "database", "engine": "postgres", "database_env": ["DB_DATABASE"]},
    "mailpit": {"class": "shared"},
    "redis":   {"class": "dedicated"}
  }
}
```

| Field | Rule |
|---|---|
| key | A service name, by the Docker service pattern. At most 50 |
| `class` | `database`, `shared` or `dedicated`. `shared` is accepted only for a recognised mail catcher |
| `engine` | Required with `database`; only `postgres` in this version |
| `database_env` | Required with `database`: 1 to 5 names matching `^[A-Za-z_][A-Za-z0-9_]*$` |

- Anything else makes the whole block invalid: `plan` reports `declaration: "invalid"` with the reason and lists every service as dedicated; `up` exits 2, `invalid_declaration`. A declared service that the compose files do not have is a warning, `unknown_service`.
- It is read from the worktree. `dedicated` in the main checkout's `project.json` wins over whatever the worktree says.
- The key is additive: `project.SCHEMA` does not change, and `docker map` and `environment record` keep it. No leaf writes it: the user or an agent edits the file.

#### Classification — covers S1–S4, S16, S56, S57

Rows are checked in order and the first match decides. `reason` is one of these values. Images are matched by full repository, with an optional registry host: `postgres` or `library/postgres`; `axllent/mailpit`, `mailhog/mailhog` and `maildev/maildev`.

| Result | `reason` | When |
|---|---|---|
| dedicated | `declared_dedicated` | The worktree or the main checkout says so |
| dedicated | `requested_dedicated` | `--dedicate`, or the lease pinned it |
| dedicated | `not_declared` | A PostgreSQL image without a `database` declaration |
| dedicated | `unknown_service` | Any other image that is neither a recognised mail catcher nor declared as a `database`. The declaration vouches for a custom PostgreSQL image, such as one with PostGIS |
| dedicated | `unsafe_setting` | `settings` names them. The service has a key outside the allowed ones below, or a volume that is external, has a fixed name, a driver other than `local`, or `driver_opts` other than tmpfs; or `docker up` would still report a risk for the service after the rewrites of the shared model |
| dedicated | `unsafe_mount` | A socket, read-only or not; a bind, `env_file`, config or secret that resolves outside the checkout; or a bind on the image's data folder or a parent of it |
| dedicated | `variable_path` | The source of a volume or bind, an `env_file`, or the file of a config or secret contains `$` in the uninterpolated model. Compose then misreads the path when the model is piped |
| dedicated | `unhashable_mount` | A mounted file or folder, config or secret is unreadable, or over 1 MiB or 200 files |
| dedicated | `definition_differs` | See the comparison below; `settings` names what differs |
| shared | `null` | None of the above |

**Allowed keys**: `image`, `platform`, `pull_policy`, `command`, `entrypoint`, `user`, `environment`, `env_file`, `healthcheck`, `volumes`, `tmpfs`, `configs`, `secrets`, `networks`, `ports`, `expose`, `profiles`, `depends_on`, `labels`, `logging`, `restart`, `init`, `read_only`, `shm_size`, `ulimits`, `stop_signal`, `stop_grace_period`, `mem_limit`, `cpus`, and `deploy` with only `resources.limits`. A key whose resolved value is empty does not count. Everything else is refused by default: `build`, `container_name`, `network_mode`, `privileged`, host namespaces, `cap_add`, `devices`, `provider`, `use_api_socket`, `volumes_from`, `links`, and keys that Compose adds later. `depends_on` may name only services that are themselves shared.

A service behind a profile is classified as any other. When shared, it starts with the shared project.

**Volatile.** A database is volatile unless a named volume is mounted where its image keeps the data: `PGDATA` when set, else `/var/lib/postgresql/data` below version 18 and `/var/lib/postgresql` from 18 on. When the version is unknown, it is volatile. A tmpfs or an anonymous volume does not survive `down`.

**Definition.** The keyed hash of the canonical JSON of the service as Compose resolves it, with every top-level volume, config and secret that it references, after these rewrites, applied the same way to the main checkout and to the worktree:
1. drop `ports`, `expose`, `profiles`, `depends_on`, `networks` and the devteam labels;
2. for a database, set `POSTGRES_DB` to `postgres` and `POSTGRES_DB_FILE` to empty;
3. set every bind to read-only;
4. replace the checkout root in paths with a placeholder, and a volume's full name with its key;
5. add the hash of the content of each mounted file or folder, config and secret.

Resolving means reading interpolated values in memory. They go into the hash and nowhere else.

**Comparison.** W is the worktree's definition, M the main checkout's, R the label of the existing shared container.

| State | Result |
|---|---|
| No shared container, W = M | Shared; the server is created from M |
| No shared container, W ≠ M | Dedicated, `definition_differs` |
| Shared container, W = R | Shared; when M ≠ R, warning `main_definition_changed` |
| Shared container, W ≠ R, no live lease of this worktree on the service | Dedicated, `definition_differs`; when W = M, a warning names `recreate` |
| Shared container, W ≠ R, the lease pins it as shared | `up` exits 4, `definition_changed`, with `services` and the hint `--dedicate <service>` |

**Environment file.** Both sides are read with one explicit `--env-file` when it exists: `.env` beside the first compose file, else `.env` at the root of that checkout. When a required variable is still missing, `config_unreadable`.

#### `devteam docker shared plan --path P [--dedicate S]…` — covers S1–S5, S11, S12, S16–S19, S38, S45, S56, S57, S59 — new, read-only

`P` must be a linked worktree: else 2, `not_a_worktree`.

| Field | Type | Meaning |
|---|---|---|
| `engine`, `path` | | As in `devteam docker` |
| `enabled` | bool | `worktree_docker_isolate` and `worktree_docker_share` are both on, or this worktree has a live lease. Both preferences are read from the store's layers only, never from a file of the repository |
| `declaration` | string | `valid`, `absent` or `invalid`; `declaration_error` has the reason or `null` |
| `shared_project`, `worktree_project` | string | The two names |
| `lease` | object \| null | The lease that `up` would use, as in `status` |
| `services` | `[{service, class, mode, reason, settings, volatile}]` | `class` is `database`, `mail` or `other`; `mode` is `shared` or `dedicated`. `volatile` is `null` when dedicated |
| `databases` | `[{server, name, env, exists}]` | `name` ends in `<lease>` before a lease exists |
| `switched` | `[{service, kept_database}]` | Services that `--dedicate` takes off the shared server. The data does not move; `kept_database` stays there in the lease |
| `override` | string \| null | The text of the worktree override that `up` will write |
| `shared_risks`, `worktree_risks` | array | The `risks` of `devteam docker up`, for each of the two configurations |
| `refusals` | `[{reason, detail}]` | What `up` would refuse now |
| `warnings` | `[{reason, detail}]` | See below |
| `plan_digest` | string \| null | `null` when `refusals` is not empty, when nothing would be shared, or without a local engine |

| Warning | When |
|---|---|
| `shared_access` | Always when a service is shared. `detail` lists the worktrees of the other live leases. Fixed text: code in any of them can read, change and delete this worktree's data and mail, and this worktree can do the same to them; keep an untrusted branch dedicated |
| `main_definition_changed`, `recreate_available`, `unknown_service` | See above |
| `database_env_unused` | No service sets the variable |
| `init_scripts` | They run once, not per worktree |
| `lease_replaced` | A live lease of a former worktree at this path becomes `retained` |

`plan_digest` covers the worktree path, both project names, the mode of every service, each shared definition, the worktree's compose configuration with the override, and both risk lists. It leaves out the lease and the warnings, so another worktree's start does not invalidate it.

#### `devteam docker shared up --apply --path P --expect D [--dedicate S]…` — covers S6–S14, S16–S20, S23, S35, S36, S46, S54, S55, S58 — new, write

`D` is the `plan_digest` of a `plan` with the same `--dedicate`. Steps, each safe to repeat:

1. Under the repository lock: recompute the plan and compare `D`. Find or create this worktree's lease (`provisioning`), with the mode of every service. Write the marker, then the record.
2. Start the shared project. With no container of a service, create it from the main checkout's model. With one, start that container. Never `--force-recreate`; every call has `--no-recreate`.
3. Wait up to 120 s for each server. A database is ready when its healthcheck, if any, is `healthy` **and** `pg_isready -h 127.0.0.1` succeeds inside the container: the temporary server that the image runs during its first start answers on the socket only. Another service is ready when it runs and any healthcheck is `healthy`.
4. Create each missing database of the lease. Set the lease to `ready` and release the lock.
5. Under the `docker up` lock of the worktree's project (`up_in_progress`): recompute the worktree's part of the plan, and stop with `plan_changed` when it differs from step 1. Write the override, run `up --no-start`, connect each shared container, check the names, then `start`.

- **The model** goes to `docker compose -f -` on standard input, from `config --no-interpolate` of the main checkout's files. It has the shared services and the top-level entries they reference, without `ports`, `profiles`, custom networks and volume names. It adds the labels above, `POSTGRES_DB: postgres`, an empty `POSTGRES_DB_FILE` (the image rejects both being set) and `read_only: true` on every bind. It is never written to disk.
- **The worktree's own calls** (`config`, `up`, `start`) take the explicit `--env-file` and the project's files with the override last. Checks read the configuration with `--profile '*'`; the start does not enable a profile.
- **The override** is `docker-compose.worktree.yml` at the worktree root, listed in the repository's `info/exclude`. It covers every service, those behind a profile included. It removes each shared service (`!reset null`), rewrites `depends_on` with `!override` to keep dedicated services only, sets every `database_env` variable on every remaining service to the database name, and clears `ports`. A port already bound to `127.0.0.1` in the existing override is kept. When the configuration resolved with `--profile '*'` cannot be read, or still has a shared service or a reference to one, nothing starts: 3, `override_ineffective`.
- **Connect** means every network of the worktree's stack on which the service was declared and that exists, with the service name and its declared aliases. An endpoint that is already there with those aliases is left alone, because a second connect fails; one with other aliases is replaced.
- **The check of names**: on each such network exactly one container answers to each shared service's name; else 4, `duplicate_alias`, with `service`, `network` and `containers`, and the application is not started.
- **`--dedicate S`** moves a leased service: disconnect it from this worktree's networks, pin `dedicated`, then go on. Its database stays in the lease. Moving back is a release and a new start.
- **Missing record** while the shared project's containers or volumes exist: the servers are started and the record is rebuilt first. Every database named by the pattern becomes a `retained` entry under the lease id in its name, with `worktree: null`. The marker then gives each worktree its own back, on its own next `up`.
- A `ready` lease whose database is gone from its server gets an empty one, listed in `recreated_databases`.

**Response**: the fields of `plan` without `override`, plus `lease`, `created_databases`, `recreated_databases`, `started` (service names of both projects), `failed` (`[{project, kind, name, reason}]`).

| `details.reason` | Exit | When |
|---|---|---|
| `sharing_off` | 3 | `enabled` is false |
| `nothing_to_share` | 3 | Every service is dedicated and the worktree has no lease |
| `invalid_declaration`, `not_a_worktree`, `unknown_service` (in `--dedicate`) | 2 | |
| `compose_too_old` | 3 | Below 2.24.4 |
| `stack_not_isolated` | 3 | Step 4 would block the worktree's configuration, override included, resolved with `--profile '*'`. All of its rules apply, sockets, volume devices and published ports among them. `items` lists them |
| `definition_changed`, `duplicate_alias`, `plan_changed`, `up_in_progress`, `shared_busy`, `shared_project_name` | 4 | |
| `repository_moved` | 4 | An existing shared container mounts files from a folder that is no longer the main checkout. `shared_project` and `old_root` name it; the hint is `recreate`, which keeps leases and volumes |
| `major_version_changed` | 4 | The new image has another PostgreSQL major version than the one that wrote the volume |
| `override_ineffective`, `server_unhealthy`, `database_failed` | 3 | |
| `record_unreadable` | 3 | See § Schema |

A refusal in step 1 changes nothing. After a later failure the lease stays, and running the same command again continues.

#### `devteam docker shared status --path P` — covers S15, S29, S33, S34, S37, S45, S58 — new, read-only

| Field | Type | Meaning |
|---|---|---|
| `engine`, `path`, `shared_project` | | |
| `record` | string | `ok`, `absent`, `missing` (the shared project exists without one) or `unreadable` |
| `servers` | `[{service, class, state, health, volatile, main_changed}]` | |
| `leases` | `[{id, worktree, worktree_project, state, held, worktree_missing, services, databases, connected}]` | `retained` entries included. `services` has the modes only. `held`, `connected` and `worktree_missing` are read now |
| `other_databases` | `[{server, name}]` \| null | Every database in no entry, except the templates and `postgres`; `null` when a server cannot be asked |
| `outsiders` | string[] | Networks attached to a shared container, other than its own, that belong to no live lease |
| `duplicate_aliases` | `[{worktree, service, containers}]` | |
| `problems` | `[{reason, detail, command}]` | `provisioning_stale`, `worktree_missing`, `duplicate_alias`, `record_missing`, `record_unreadable`, `main_definition_changed`, `repository_moved` |

`worktree_missing` uses the orphan rule of `docker.py`: any doubt means the worktree is there. A marker that cannot be read counts as holding the entry.

#### `devteam docker shared recreate [--apply] --path P [--expect D]` — covers S21, S22, S58 — new, write

- Acts on the shared servers whose definition differs from the main checkout's, or that mount files from a former location of it. None: `servers: []`, exit 0.
- **Preview**: `{engine, path, applied: false, shared_project, servers: [{service, from_image, to_image, settings, volatile}], leases: [{id, worktree}], lost_databases: [{server, name}], risks, digest}`. `lost_databases` are those on a volatile server.
- **Apply**, under the repository lock: recreate those servers, wait as `up` does, connect them again to every network they were on, create the live leases' missing databases again. Adds `reconnected`, `recreated_databases` and `failed`. `failed` names each worktree that could not be reconnected; running that worktree's `up` repairs it.
- A leased worktree whose definition no longer matches gets `definition_changed` on its next `up`.
- Refusals: `major_version_changed`, `record_missing`, `record_unreadable`, `outsider_attached`, `plan_changed`, `shared_busy` and the engine refusals.
- The major version is read from the image tag. When either is unknown, `major_version_unknown` joins `risks`; PostgreSQL itself then refuses to start on another version's files.

#### `devteam docker shared release [--apply] --path P [--lease ID] [--drop-data] [--expect D]` — covers S15, S25–S28, S34, S35, S60 — new, write

- Without `--lease`, acts on the worktree's own entry, by its marker. No such entry: 2, `unknown_lease`, with `valid`.
- `--lease ID` is for a worktree that is gone or a `retained` entry. When the entry is live and its worktree is not `worktree_missing`, or an existing worktree's marker names it: 4, `lease_in_use`, with `worktree` and the hint to run it with that `--path`.
- **Preview**: `{engine, path, applied: false, lease, drop_data, databases: [{server, name, connections, volatile, derived}], last_lease, outsiders, lost_databases, risks, digest}`. `derived` marks a database named `<name>_…`, such as parallel test copies. One that matches two entries is never listed. `last_lease` says that applying stops the shared project, and `lost_databases` are then those on a volatile server. `risks` has the shared model's risks when a server would have to be created, and is in the digest.
- **Apply without `--drop-data`** disconnects the shared containers from the worktree's networks, deletes the marker and turns the lease into a `retained` entry when it has databases that survive; otherwise it removes the entry.
- **Apply with `--drop-data`** starts or creates servers that are down first, as `up` does, with its major version check. A preview made while a server was down has `connections: null` and no `derived` names; when the apply then finds derived ones it exits 4, `plan_changed`, drops nothing and leaves the server running for the next preview. `connections` is not part of the digest. Every name is checked again against the record and the pattern, then dropped with a plain `DROP DATABASE`. It never uses `FORCE` and never ends a session, so a database that anyone is connected to is left alone: 4, `database_in_use`. Nothing is dropped when one of the listed databases has a connection at the check. A drop that fails afterwards goes to `failed` and the entry stays with what is left.
- When no held entry remains and no outsider is attached, the shared project goes down in the same lock, with its volumes kept. Otherwise it keeps running, and `shared_stopped` is `false`.
- Refusals: `stack_running` (4, the worktree's stack still has a running container), `lease_in_use` (4), `database_in_use` (4), `record_missing` (3), `record_unreadable` (3), `plan_changed`, `shared_busy`.
- **Response** of an apply: `{…preview fields, applied: true, dropped, retained, shared_stopped, failed}`.

#### `devteam docker shared down [--apply] --path P [--volumes] [--expect D]` — covers S9, S29, S30, S34 — new, write

- **Preview**: `{engine, path, applied: false, shared_project, services, live_leases, outsiders, retained: [{server, name, worktree}], other_databases, lost_databases, volumes: [{name, created_at}], risks, digest}`. The digest covers the volumes' creation times, so a volume that was made again since the preview is not removed.
- **Apply** stops and removes the shared containers and network. With `--volumes` it then removes by name the volumes that carry both labels and that no other container uses, and removes the `retained` entries. It never passes `-v` to Compose.
- Refused with `leases_live` (4, `leases`) while an entry is held, and with `outsider_attached` (4, `networks`) while an outsider is attached. `--volumes` is also refused with `record_missing` and `record_unreadable`.
- After the last release the servers are down, so `other_databases` is usually `null`: the preview then lists what the record knows and adds the risk `databases_unknown`. That does not block the removal, because the record is readable and the digest covers the risk.

#### Reaching the server without credentials — covers S26, S27, S53

- The CLI runs `docker exec -i` on the shared container with a fixed `sh -c` script: `psql -X -w -v ON_ERROR_STOP=1 -U <user> -d postgres` over the container's local socket, with the SQL on standard input. The script takes the user from `$POSTGRES_USER`, else from the file in `$POSTGRES_USER_FILE`, else `postgres`; and the password from `$POSTGRES_PASSWORD` or the file in `$POSTGRES_PASSWORD_FILE`. It hands the password to `psql` in `PGPASSWORD`, never in an argument or a connection string.
- The CLI does not read these values or ask the engine for the container's environment.
- A database name is checked against the pattern, passed as a `psql` variable and used as `:"db"`, which `psql` quotes. That works on standard input and not with `-c`.
- Only the exit status and output of a fixed form (names and counts) are used. Any other output becomes `database_failed`.
- The database belongs to that user, normally a superuser. An application that connects with another role has to be `dedicated` in this version.

#### Changes to existing leaves and callers — covers S24, S31, S47, S48, S50

The implementing step amends the contracts that own these leaves.

| Leaf | Change |
|---|---|
| `docker up` (preview and apply) | A worktree with a live lease that shares a service: 3, `shared_stack`, with the hint `devteam docker shared plan`. Checked before `worktree_not_started`. A compose project named like a shared one (`-shared-` and 6 hex at the end) is refused: 4, `shared_project_name` |
| `docker down`, `docker stop`, `docker clean --orphans` | Before removing a worktree's stack, disconnect the shared containers from its networks, and afterwards check that the networks are gone. One left goes to `failed` with `kind: "network"`. The lease stays. `stop` keeps the networks and the connection |
| `docker down` of an isolated stack | Runs with the files Compose would load, sibling overrides included, the `--env-file` of § Classification and `--profile '*'` |
| `docker map` | Refused with the existing `stack_running` rule only; leases do not block it, because the next `up` compares definitions |
| `git cleanup`, `/devteam:teardown` | A worktree with a live lease is still offered. The entry carries `shared_lease: <id>`, and the caller releases it before the folder goes |
| `docker status`, `usage` | No change: the shared project is in no checkout and is not listed |
| `bind`, `store install`, `import` | See § Preference |
| Skills and commands | On any refusal of `shared plan` or `up`, `enabled: false`, an unknown leaf or no CLI: the dedicated stack of `docker-isolation.md`, with the reason. Not after `definition_changed`, `duplicate_alias`, `repository_moved` or `record_unreadable`, which go to the user. A branch from someone the user does not trust gets a dedicated stack without asking `shared plan` |

#### Environment approvals and sub-agents — covers S50, S51

- An approval of ADR-0127 binds one compose project of one checkout: its name, files and `config_digest`. Sharing changes neither the record nor the digest rule.
- **Start.** The generated override changes `config_digest`, so an approval given before sharing stops matching. After that `environment show` reports `preview_refused` with `shared_stack`, which always asks and cannot be remembered. The caller then uses `shared plan` and asks with its own question. No approval is stored for a shared start, because it can start or create servers for other worktrees.
- **Stop.** A remembered stop still applies to the worktree's own stack, through `docker down`. It never covers `release`, `recreate` or `shared down`.
- **Sub-agents** run `plan` and `status` only. The session that owns the worktree does the rest.

#### Classification and ask rules — covers S49

| Leaf | `compat.py` | Ask rule |
|---|---|---|
| `shared plan`, `shared status` | `READ_ONLY` | none |
| `shared up`, `recreate`, `release`, `down` | `STORE_NEUTRAL` | `devteam docker shared <leaf> --apply` on every provider in `ALL_PROVIDERS`, in the form of `docker up --apply` |

All six join `NEEDS_MACHINE_LAYOUT`. The existing `devteam docker up --apply` and `devteam docker down` rules do not match them. Hooks and unattended runs call none of the four writes: a provider that cannot ask denies them.

#### Preference `worktree_docker_share` — covers S39–S44, S61–S63

| State | Value |
|---|---|
| Schema default in `preferences-defaults.json` | `true` |
| Key absent in an existing install | `false`: the key joins `CONSENT_KEYS` in `prefs.py` (`consent-withheld`), `session-start.sh` and `install.sh` |
| New v2 install | `install.sh` writes `true` into the new file |
| New v3 install | `devteam store install` decides before it takes its first lock: the machine is new when the store has no portable entry and no installed core version. It then writes `true` in the global layer, and only after that installs. A first install that fails halfway still counts as new, so the next one succeeds the same way |
| A v2 file imported by `bind`, `true`, and git answers that it does not track the file | `true` in that project's layer |
| Any other v2 file: the key is absent or `false`, git tracks the file, or git cannot tell | `false` in that project's layer. A `true` that was not taken over is in the import report's `ignored`, with the reason `consent_not_portable` |
| `devteam import` onto a fresh machine | `true` is written in the restored global layer, whatever the archive held. The body gains `preferences_seeded: ["worktree_docker_share"]`. A project's own layer is restored as it was |
| `devteam import --force` onto a store with records | The archive's global value is stripped, as every consent key is, and nothing is written, so it is off |

- **Fresh**, for `import`, means that the store has no portable entry, or only a `preferences.json` that holds exactly this one seeded value. `portable_entries()` ignores that file, so a restore needs no `--force`. A value that the project layer already has wins over the v2 file, as today.
- Only read when `worktree_docker_isolate` is on. Off stops new leases and does not affect live ones.
- On means that the machine may share. A database still needs the project's declaration; a recognised mail catcher does not.

#### Locking — covers S13, S14

- One lock per repository, `store_lock("docker-shared-<project_id>")`, around the record, the shared project and its databases. A waiter gives up after 120 s: 4, `shared_busy`, nothing changed.
- A lock left by a dead process is taken over as the `docker up` lock is. The lock of a live process is never taken.
- The worktree's own start runs outside it, under the `docker up` lock of that project, because an image build can take minutes. When a server is recreated in between, the check of names fails and the start is repeated.

### Schema

`shared-services.json` in the project's machine-local folder in the store. Its basename joins `paths.MACHINE_LOCAL_RECORDS`, so it is never exported. Written atomically, under the repository lock.

```json
{
  "schema": 1,
  "machine_id": "<uuid>",
  "project_id": "<uuid>",
  "shared_project": "app-shared-1a2b3c",
  "servers": {
    "db": {"class": "database", "engine": "postgres", "image": "postgres:16", "volatile": false}
  },
  "leases": [
    {"id": "9f3c01ab", "worktree": "/abs/app/.worktrees/auth/login", "worktree_project": "app-wt-auth-login",
     "state": "ready", "created_at": "2026-12-26T12:00:00Z", "updated_at": "2026-12-26T12:01:00Z",
     "services": {
       "db": {"mode": "shared"},
       "redis": {"mode": "dedicated", "reason": "unknown_service"}
     },
     "databases": [{"server": "db", "name": "wt_auth_login_9f3c01ab"}]}
  ]
}
```

| Field | Rule |
|---|---|
| `state` | `provisioning` and `ready` are live. `retained` is a kept database whose lease was released or replaced |
| `worktree`, `worktree_project` | `null` only for a `retained` entry found while rebuilding |
| `services.<s>.mode` | Pinned when the lease is created; changed only by `--dedicate` |
| `servers.<s>.image` | The image that wrote the volume; kept when the project goes down, for the major version check |

- **Valid** means: every field has its type; every name matches its whole pattern; lease ids, live worktree paths and `(server, name)` pairs are unique; a database name ends in `_` and the id of its own lease; every `server` is in `servers`; `project_id` is this project's and `shared_project` ends in its hex.
- **Never in the record**: what is running, network names, definitions, environment values, credentials.
- **Unreadable** means not valid, a higher `schema`, or another `machine_id`. Every write exits 3, `record_unreadable`, and names the file. The CLI never replaces or deletes it; once the user moves it away, the state is `missing`.
- **Missing** means that no file exists while the shared project has a container or volume: `release`, `recreate` and `down --volumes` exit 3, `record_missing`. `up` rebuilds it.

**Compatibility.** The leaves and fields are additive (ADR-0014). The record is machine-local and no client writes it, so `store_schemas()` gains no key and the release order of ADR-0118 does not apply. An older CLI:

| Action on a shared worktree | Result |
|---|---|
| Lists stacks | The shared project is not shown |
| `docker stop`, then `docker up` | The application starts again and still reaches the shared server, if that runs. No private one starts |
| `docker down` | Containers go; the network stays, because a shared container is attached. The next `shared up` reuses it |
| `docker up` after that | Refused with the existing `worktree_not_started` |
| `docker clean --orphans` | Leaves a network that is in use |
| Deletes the lease record, the marker or shared volumes | Never |

An older desktop app shows the text of `shared_stack` when its Up button is used with a new CLI. The preference is an unknown key to it and is kept.

### Error Format
The CLI envelope and exit codes in `CLAUDE-md/cli.md`. `details.reason` is one of the values listed above.

### Dependency Order
1. The declaration, classification, definitions and `plan`.
2. The record, the marker, the lock, `up`, `status`, `recreate`, `release` and `down`, with the ask rules and `compat.py` rows in the same change, so no write exists without its rule.
3. The changes to existing leaves. Nothing calls `shared up` before they land, because `docker down` would leave networks behind.
4. The preference, then the skills and commands that read it.

### Open Points
- none

### Amendment Log
