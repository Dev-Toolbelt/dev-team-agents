## Plan — Shared services for isolated worktree stacks

**Status:** Approved 2026-12-26 (all 11 steps). Steps 1 and 2 are done. `feat/environment-catalog` is merged (`main` at 8c7a284). Step 3 is done: its documents were approved on 2026-12-26. Steps 4 to 11 have not started.

**Documents of step 3:** [ADR-0131](adrs/0131-isolated-worktree-stacks-share-data-services-through-a-separate-compose-project.md) (`Accepted`), [spec](../specs/shared-worktree-services.md) (`approved`) and [contract](../specs/shared-worktree-services-contract.md). They own the detail; where this plan is shorter, they decide.

### Context
With `worktree_docker_isolate`, every worktree gets its own copy of the whole Compose project, so a second task duplicates the database, test database, cache and mail catcher. The request is one instance of what can be shared, application services per worktree, and data kept apart logically.

### Facts this plan rests on

Verified by running (Docker Compose v5.8.1, Engine 29.10.2, read-only or `config` only):

| Fact | Consequence |
|---|---|
| `ports: []` in an override does **not** clear the base ports. `docker compose config` still shows every published port | The current protocol (`skills/shared/worktree/references/docker-isolation.md` § Step 3) does not work: isolated stacks collide on host ports. `ports: !reset []` and `ports: !override [...]` do work |
| Putting a service in an unused profile fails with `depends on undefined service` while another service depends on it. It passes with `depends_on: !reset {}` or `required: false` | A generated override must rewrite `depends_on` for every consumer of a shared service |
| `config --no-interpolate` keeps `${VAR}` placeholders, resolves relative paths, renders the whole model (service filtering is ignored) and writes volume names with the current project prefix | The shared model can be built without resolving `${VAR}`, if the CLI filters services and drops the volume `name`. A value written literally in the project's file still appears in it, so the model goes to Compose on standard input and is never stored |
| `revolution-training/infra/compose.dev.yml` keeps the compose file below the root, reaches `db` and `redis` through `env_file` values, has `db-test` (tmpfs) behind a `test` profile, and runs its queue worker and scheduler inside `api` | Hostnames must keep working, the test database needs its own handling, and a shared Redis would let one worktree's worker take another's jobs |
| Its `Makefile` passes `-f infra/compose.dev.yml` explicitly, names linked-worktree stacks `revolution-training-<slug>` (not `-wt-`) and offsets app ports itself | A project wrapper ignores a generated override, and these stacks are never seen as isolated orphans |

Memory from one `docker stats --no-stream` sample (engine VM: 9.7 GiB), measured, in MiB:

| Stack | api | admin / static | db | db-test | redis (+test) | mailpit / storage |
|---|---|---|---|---|---|---|
| revolution-training-push-minimal-1 | 376.6 | 627.7 | 39.8 | 225.2 | 6.1 | 7.3 |
| provador-virtual-wt-…-mvp-6 | not running | 36.7 | 25.0 | 251.6 | 5.2 + 4.1 | 14.4 |
| provador-virtual-wt-…-mvp-4 | not running | not running | 17.0 | 81.4 | 5.9 + 4.4 | 11.6 |

Spike results (step 1, 2026-12-26: throwaway `devteam-spike-*` projects, one shared server and two app stacks, all removed afterwards):

| Inferred fact | Result | Evidence and consequence |
|---|---|---|
| `network connect --alias db` makes `db` resolve from each worktree stack | Confirmed | Each app resolved `db` to the shared container's address on its own network and ran a query |
| One app stack cannot resolve the other's services | Confirmed | Each resolved `api` to itself only; the other stack's container name did not resolve |
| `up --no-start`, connect, `start` gives the alias from the first process | Confirmed | The entrypoint's first lookup of `db` already succeeded |
| `compose down` with a foreign endpoint attached | Confirmed, with a trap | Exit 0, containers removed, network left behind (`Resource is still in use`). After disconnect it is removed. The exit code cannot signal the leftover |
| Recreating the shared container loses the connection | Confirmed | `up --force-recreate` kept only its own network and apps could not resolve `db`. A plain restart keeps connections |
| `config --hash` detects drift | Confirmed, with limits | Stable across runs and project names, equal to the `config-hash` label, changes with an interpolated value and with `env_file` contents. It includes absolute paths: two identical files in different folders differ unless both use the same `--project-directory` |
| A private `db` beside the shared one is ambiguous | Confirmed | `db` returned both addresses and 8 connections split 7 to 1, so writes land in two servers without any error |
| Minimum Compose version for `!override` | Confirmed: 2.24.4 | Not run on old versions. compose-go added `!override` in [v2.0.0-rc.3](https://github.com/compose-spec/compose-go/pull/552); Compose [v2.24.4](https://github.com/docker/compose/releases/tag/v2.24.4) is the first to vendor it (`go.mod`; v2.24.3 has rc.2) |
| Minimum Compose version for `!reset` | 2.18 not established as the first | [v2.18.0](https://github.com/docker/compose/releases/tag/v2.18.0) vendors compose-go 1.13.5, whose notes already fix `!reset`, so support is older or equal. 2.24.4 is the binding minimum anyway |

The topology holds. Consequences for steps 3 to 6: reconnect after every recreate; disconnect before `down` and check the network is gone; compare drift with a fixed `--project-directory`; a shared service must never call an app service by name (the shared container can resolve one stack's `api`).

### Service classification

Classes: **S** shareable as is; **L** shareable only with logical isolation; **N** never shared.

| Category (example images) | Class | Isolation key | Why, and what forces a dedicated instance |
|---|---|---|---|
| SQL database (`postgres`, `mysql`, `mariadb`) | L | One database per worktree | Cheap to separate by name. Dedicated when: image or major version differs; command, config, init scripts or extensions differ; the branch upgrades the engine or an extension; it changes roles, `ALTER SYSTEM` or other cluster-wide state; it uses replication slots or logical decoding; tests kill connections or restart the server |
| Document database (`mongo`) | L | One database per worktree | Same rules. Dedicated also for replica-set tests and `dropDatabase` over all databases |
| Test database (same images, tmpfs) | L | One database per worktree, on a shared test server separate from the dev server | Never merged into the dev server: it runs with `fsync=off`. Dedicated when tests create cluster-wide objects or restart the server. Parallel-test suffixes (`<db>_test_<n>`) stay under the worktree's prefix |
| Cache and queue (`redis`, `valkey`, `keydb`) | L, **dedicated by default** | Logical DB indexes per worktree, plus key prefix | About 4 to 6 MiB measured, so little to gain. `FLUSHALL` ignores every boundary; `cache:clear` flushes a whole DB; a queue worker consumes any job in its DB; pub/sub ignores DB indexes; `maxmemory` and eviction are global; 16 indexes by default |
| Memcached | N | none | No namespaces and `flush_all` is global |
| Mail catcher (`mailpit`, `mailhog`, `maildev`) | S | None; one shared inbox | Low risk. Dedicated when tests clear the inbox or assert message counts, or the config differs (relay, auth) |
| Message broker (`rabbitmq`) | L (later) | Virtual host per worktree | Dedicated for plugin, policy or version changes |
| Message broker (`kafka`, `redpanda`, `nats`) | N in the first releases | Topic and group prefix only where the app supports it | The app must cooperate, and the CLI cannot check it |
| Object storage (`minio`, `garage`, `localstack`) | L (later) | Bucket and access key per worktree | Dedicated when bucket names are hard-coded or server policy or lifecycle config changes. `localstack` beyond S3: N |
| Search (`elasticsearch`, `opensearch`, `meilisearch`, `typesense`) | L (later) | Index prefix | Dedicated for mapping or analyzer plugin changes, cluster settings, or tests that delete `*` |
| Reverse proxy, TLS (`nginx`, `traefik`, `caddy`) | N | none | Routes to app containers and mounts branch config. A machine-wide ingress proxy is a different feature |
| Observability (`grafana`, `prometheus`, `jaeger`, OTel collector) | N by default; S when a project declares it | A service-name label | Harmless to share, but config and dashboards usually live in the branch |
| Admin UIs (`pgadmin`, `adminer`, `redis-commander`) | S only if it mounts no branch config, else N | none | Stateless viewer; low value |
| Auth server (`keycloak`, `ory`) | N | none | Realm and client config change with the branch, and redirect URIs depend on ports |
| Mock and simulator servers (`wiremock`, `mockoon`, `stripe-mock`) | N | none | Stubs and recorded state belong to the branch |
| API, frontend, workers, schedulers, one-shot migrate and seed jobs, test runners | N | none | They run the branch's code |

**Unknown service:** dedicated. An image is recognised by repository name only, and a recognised image is still dedicated when it has `container_name`, `network_mode`, a fixed or `external` volume name, a data bind mount, a `build:` section, any setting outside a closed list of safe ones, a socket, a file from outside the checkout, or a path with a variable (list in the contract). `dedicated` in the main checkout wins. A custom image built from `postgres` (PostGIS builds, for example) is unknown until declared.

**Project override**, committed in `project.json` beside `docker.compose_files`:

```json
"docker": {
  "shared_services": {
    "db":      {"class": "database", "engine": "postgres", "database_env": ["DB_DATABASE"]},
    "db-test": {"class": "database", "engine": "postgres", "database_env": ["TEST_DB_DATABASE"]},
    "mailpit": {"class": "shared"},
    "redis":   {"class": "dedicated"}
  }
}
```

A declaration is required for every **L** service, because the CLI cannot know which variable carries the database name. Without one the service stays dedicated. A project may force `dedicated` on anything; it may not force `shared` on a service the structural checks above reject.

### Topology

| Option | For | Against | Verdict |
|---|---|---|---|
| Reuse the main checkout's stack | No extra containers | A worktree migration or teardown reaches the main data; the main stack must be up | Rejected: the main data must never be at risk |
| **Separate shared project per repository** | Own volumes and lifecycle; versions match the repository | One more project to manage | **Recommended** |
| One per machine, across repositories | Fewest containers | Version and config conflicts; unrelated projects fail together | Rejected for now |

- **Name:** `<base>-shared-<6 hex from the project id>`, so two clones named alike do not collide and a moved repository keeps its shared project.
- **Compose model:** generated from the **main checkout's** compose model (`config --no-interpolate`), filtered to the shared services, with ports and volume names removed, passed to Compose on standard input (never written to disk) and run with the project's machine-local directory as a fixed `--project-directory` (never a checkout, so the `working_dir` label matches none) and `--env-file` pointing at the main `.env`. The server's `POSTGRES_DB` is set to an administrative name, so the CLI never creates the app's default database there and a wrong `database_env` fails loudly instead of sharing data. Init scripts therefore run once, against that administrative database, and `plan` warns about them. No environment value is printed or stored.
- **Why outside any checkout:** the stack's `working_dir` label then matches no bound checkout, so an older CLI or desktop app neither lists nor stops it. The new CLI attributes it by that label, its `io.devteam.shared` and project id labels and its name together. This amends ADR-0081's label rule.
- **Network:** the shared containers are connected **into each worktree network on which the service was declared**, with the original service name as alias (`db`, `db-test`, `mailpit`). App services keep their own network, hard-coded hostnames keep working, and no worktree's `api` can resolve another's. The rejected alternative, app services joining one common network, puts several `api` aliases on it and lets one stack call another.
- **`depends_on`:** the worktree override removes each shared service (`!reset null`, so no profile flag can start a private copy) and keeps only dependencies on dedicated services (`depends_on: !override`). The CLI waits for the shared service's health before starting the app.
- **Start order:** shared `up --wait`, provision, worktree `up --no-start`, connect, worktree `start`.
- **Ports:** shared services publish nothing in phase 1. App ports stay unpublished by default; one that a browser needs is published on a free `127.0.0.1` port with `!override` (step 2).
- **Volumes:** `<shared-project>_<volume>` only, fresh and never copied from or mounted onto the main stack's volumes. Test servers keep their tmpfs.

### Lifecycle

**When sharing starts:** with the first worktree of an opted-in project (recommended). The request says "two or more"; with one worktree the shared server is the same container count as a dedicated one, so starting there needs no migration. The exception is a test database behind a profile, which now runs from the start. Moving at the second worktree would mean dumping the first worktree's data, recreating its stack under a running session, and two code paths.

| Stage | Behaviour |
|---|---|
| Preflight | Classify, warn which other worktrees can reach the data, then compare the worktree's definition of each service with the running server, or with the main checkout's when no server exists. Every side goes through the same filter and rewrites (`POSTGRES_DB`, removed ports, volume names) first. A main checkout that moved on is a warning and does not block a worktree that still matches the server. A definition is the resolved model with checkout roots and the project directory normalised to placeholders, plus a hash of every bind-mounted file (init scripts, config), all keyed with a machine-local key so that nobody can test password guesses against it; a mount that cannot be hashed makes the service dedicated. A new worktree whose definition differs gets a dedicated service, with the reason printed |
| Provision | Under a per-repository file lock: write the lease id to a marker in the worktree's private git directory, record a lease as `provisioning` with each service's mode (shared or dedicated), start the shared project with `up --no-recreate`, create `wt_<slug>_<lease id>` (random id, at most 48 characters), mark `ready`. Every step is safe to repeat |
| Seed and migrate | The project's own documented commands run inside the worktree's app service against the empty database. The shared server holds no template of main data |
| Usage tracking | `shared-services.json` in the machine-local project directory: worktree path, services, database names, state. A stopped stack keeps its lease, because its data still exists. The marker decides whose lease it is: a new branch at a reused path gets a new one, and a moved worktree keeps its own |
| Worktree stack down | Disconnect the shared containers first, then `compose down`. Lease and databases stay |
| Finalize one worktree | Drop only the databases of its lease and their parallel-test copies, only after the merge and the volume-style question (default keep). A database with an open connection is not dropped, and no session is ended by force. Names that do not start with `wt_` are refused. A kept database stays in the record as `retained` |
| Last lease released | Stop the shared project without `-v`; data of a server without a named volume is lost, which needs a confirmed preview. The server keeps running while a foreign network is attached. `shared down` refuses while a lease is live or a foreign network is attached. Removing volumes is a separate confirmed action whose confirmation lists every `retained` database |
| Recovery | `status` reports leases whose worktree is gone (the fail-closed test `docker.py` already uses for orphans), `provisioning` leases left by a crash, and databases with no lease. Nothing is dropped without confirmation; a missing or unreadable lease file blocks every release, recreate and volume removal. `up` rebuilds a missing one and records the databases it finds as `retained`; each worktree takes its own back through its marker. `release --lease` refuses a worktree that still exists |
| Shared definition changed | `up` never recreates the server; it warns. `recreate` is a separate confirmed action that names the leases it affects, recreates, and reconnects every one. Another PostgreSQL major version on the same volume is refused. It is also the recovery after the repository was moved |
| Leased service changes mode | The lease pins the choice. A changed definition stops `up` and asks. `up --dedicate <service>` disconnects the shared container from that network first and says that the data does not move. `up` refuses to start when an alias would answer from two containers |
| Concurrency | One lock per repository around the lease file, shared start, provisioning and release, so parallel sprints (ADR-0061, ADR-0130) start one shared project. A waiter gives up after 120 s |

The shared project is excluded from `docker stop`, `docker down`, `docker clean`, idle cleanup and teardown of a single worktree. Only the `docker shared` leaves act on it.

Credentials are the project's own, normally a PostgreSQL superuser, so isolation is by database name, not by privilege. Code in one worktree can read or drop another's database, change the server, and run programs in the shared container, which is on every worktree's network. Sharing prevents accidents only; an untrusted branch runs dedicated. Per-worktree roles are a later option.

### Trade-offs

- **Savings are modest.** Estimate from the sample: a second revolution-training stack is about 1.28 GiB, and at most about 270 MiB of it (db, db-test, mailpit: 21%) goes away. Most of the rest is `api` and `admin`. Much of the `db-test` figure is data on tmpfs, which still exists when shared, so the real saving is likely lower. For the provador stacks, about 110 to 290 MiB per extra stack. CPU and disk effects were not measured.
- **It does not pay** with one worktree at a time, branches that often change the database image or config, projects whose wrappers ignore the override, or when the memory pressure comes from builds and dev servers.
- **Noisy neighbour:** a heavy test run or bad migration slows every worktree; `max_connections` is now split between them.
- **Single point of failure:** a shared server crash stops all of them.
- **Wrappers are the sharpest edge.** `make up` or `make api-test` without the override would start a private `db` or `db-test` on the same network, giving two answers for one hostname. In a shared worktree the stack must be started by `devteam`, or the wrapper must include `docker-compose.worktree.yml`. `status` flags a duplicate alias as an error.

### Scope
**In scope:**
- Phase 0: fix the ports bug in the current protocol
- Phase 1: opt-in sharing for PostgreSQL (dev and test servers) and mail catchers, deterministic in the `devteam` CLI
- ADR, spec, skill, preference, docs, tests

**Out of scope:**
- Later phases: MySQL/MariaDB, MongoDB, object storage, Redis opt-in, RabbitMQ, search, per-worktree roles, desktop app screens, machine-wide sharing
- Changes to revolution-training or any other project
- Production or staging compose files, and remote engines (writes stay refused)

### Approach
The logic goes into the CLI, in a new `scripts/lib/devteam/shared_services.py`, because locking, leases and the refusal to delete must not depend on an agent following prose. Skills call it and keep the dedicated stack as the fallback whenever it is missing or refuses. Phase 1 is small on purpose: one database engine and mail catchers cover the screenshot's duplication except Redis, which stays dedicated.

Leaves: `devteam docker shared plan` (read: classification, reasons, override preview), `up --apply [--dedicate S]`, `recreate --apply`, `release --apply [--lease ID] [--drop-data]`, `status`, `down --apply [--volumes]`. `up` takes the digest of `plan`; a write that recreates a server or deletes data takes the digest of its own preview. Preference: `worktree_docker_share` (bool), only read when `worktree_docker_isolate` is true. A fresh install gets `true`; an existing install that lacks the key resolves to `false`, because sharing changes where a worktree's data lives. `prefs.resolve` fills an absent key from the defaults and withholds only `CONSENT_KEYS` (`prefs.py`), so the key has to join `CONSENT_KEYS` there and in `session-start.sh` and `install.sh`, with their docs. That alone would also give a fresh v3 install `false`: only `prefs set` and the legacy import were found to write a v3 layer. Step 8 therefore adds one writer of an explicit `true`, at the first install on a machine (no user record and no installed version yet) and on a restore onto a fresh machine (decision 7), never at another time. Even when on, a database is shared only after the project declares it (§ Service classification). A recognised mail catcher needs no declaration.

**With the environment catalog** (merged; ADR-0126, ADR-0127): a remembered approval binds one compose project of one checkout and never covers a shared start. `docker up` refuses a worktree that has a live lease (`shared_stack`), so `/devteam:up` calls `docker shared plan` and asks with its own question. A sub-agent starts no shared stack. `docker up` already locks one compose project; the repository lock is a second one, for the shared project.

**Platforms and providers:** argv calls only, existing lock helper, `ntpath`-aware paths as in `docker.py`, identifiers derived in ASCII. Tests use the fake `docker` executable on Linux, macOS and Windows. The new write leaves get ask rules for `claude`, `opencode` and `codex`, tested by iterating `ALL_PROVIDERS`.

### Steps
| # | Action | Files / Areas Affected | Complexity | Par. |
|---|---|---|---|---|
| 1 | Spike in a throwaway project: network alias, `down` with a foreign endpoint, `config --hash` drift, minimum Compose versions | scratchpad only; needs permission to create containers | Low | --- |
| 2 | Phase 0: replace `ports: []` with `!override` (nothing published unless needed), honour `docker.compose_files`, refuse below the minimum Compose version | `skills/shared/worktree/references/docker-isolation.md`, `branch-flow.md`, a config-level test | Medium | --- |
| 3 | ADR and spec plus contract; amend ADR-0081 (rule 2, label attribution, and rule 5, no recorded state, because of the lease file) and ADR-0032 (ask rules) | `docs/development/adrs/` (via `new-adr.sh`), `docs/specs/shared-worktree-services*.md` | High | --- |
| 4 | Classification, project override and `plan` (read only) | `shared_services.py`, `project.py`, `cli.py`, `compat.py`, tests | Medium | --- |
| 5 | Leases, marker, lock, generated override, `up`, `recreate`, `release`, `down`, `status`, with their ask rules | `shared_services.py`, `cli.py`, `compat.py`, `permissions.py`, `paths.py` (`MACHINE_LOCAL_RECORDS` and mirrors), tests | High | --- |
| 6 | Guards: exclude the shared project from existing writes, disconnect before down, teardown order, `docker down` honouring profiles, env files and sibling overrides | `docker.py`, `git_cleanup.py`, `docs/specs/teardown.md`, `docker-integration*.md`, tests | High | --- |
| 7 | Skills and commands call the new leaves, with fallback | `skills/shared/worktree/**`, `skills/devops/local-environment/SKILL.md`, `commands/up.md`, `down.md`, `sprint.md`, `teardown.md` | Medium | A |
| 8 | Preference, consent handling for existing installs, fresh-install writer, import handling, every mirror, app schema and both languages | `preferences-defaults.json`, `prefs.py`, `store.py`, `versions.py` (writes the seeded value), `session-start.sh`, `install.sh`, `CLAUDE.md`, `CLAUDE-md/preferences*.md`, `docs/user-preferences*.md`, `app/src/**preferences*` | Medium | A |
| 9 | Docs | `README.md`, `README.pt-BR.md`, `CLAUDE.md`, `CLAUDE-md/cli.md`, `CHANGELOG.md` | Low | --- |
| 10 | Validation on a real two-worktree project, measuring memory before and after | none committed | Medium | --- |
| 11 | Scoped review | per `CLAUDE.md` § Mandatory Scoped Review | Medium | --- |

| # | Owner | Depends on | Acceptance criteria |
|---|---|---|---|
| 1 | `devops-specialist` | approval | Each inferred fact is marked confirmed or refuted; if the alias design fails, the plan returns for approval before step 3 |
| 2 | `devops-specialist` | 1 (versions) | `docker compose config` of base plus generated override shows no port equal to a base port, with the compose file at the root and under `infra/` |
| 3 | `software-architect` | 1, catalog merged | Contract lists every leaf, refusal reason, record field (mode per service, `retained`) and the interaction with environment approvals; the ADR amends ADR-0081 rules 2 and 5; the user approves the ADR and the spec |
| 4 | `backend-developer` | 3 | On a fixture modelled on revolution-training: `db`, `db-test`, `mailpit` shared; `redis`, `api`, `admin` dedicated; an unknown image, a fixed volume name, a data bind mount, a socket, an unsafe setting, a path with a variable and an unhashable mount are dedicated with a reason; `dedicated` in the main checkout wins; the warning lists every other live lease; changing an init script's content changes the definition; two checkouts with identical files compare equal; no env value appears in any output; a worktree identical to the running server compares equal after the rewrites |
| 5 | `backend-developer` | 4 | Two concurrent `up` calls yield one shared project and two databases; a killed `up` is repaired by rerunning it; a new branch at a reused path gets an empty database and a moved worktree keeps its own; after the record is deleted, two worktrees get their own databases back and releasing one leaves the other's server running; `release --lease` refuses an existing worktree; the override resolves with `--profile '*'` when a profiled service depends on a shared one; no database is created on the image's temporary first-start server; images configured with `POSTGRES_DB_FILE` and `POSTGRES_USER_FILE` work; losing volatile data needs `--expect`; `shared down` refuses while a lease is live; ask rules exist for every provider in `ALL_PROVIDERS`; `up` never recreates the server when main's definition changed, and `recreate` reconnects every lease; a leased service whose definition changed stops `up`, and no network ever holds two containers for one alias; the shared project's `working_dir` matches no checkout, its model is on no disk, and the CLI does not create the app's default database on it; `release --drop-data` drops only its lease's databases and refuses while one has a connection; kept ones are recorded `retained` and listed before volume removal; a corrupt lease file refuses every removal; main-stack volumes are never referenced by the shared model |
| 6 | `backend-developer` | 5 | `docker stop`, `down`, `clean --orphans`, idle cleanup and teardown leave a shared project with a live lease untouched, from the main checkout and from any worktree; `docker up` refuses a worktree with a live lease (`shared_stack`), also when it has no containers, and a project named like a shared one; `docker down` on an isolated stack leaves no container when a profile-gated service runs, when the files need `--env-file` for a `${VAR:?}`, and when a `compose.override.yaml` sibling exists, after which the raw fallback in `docker-isolation.md` § Step 6 can shrink |
| 7 | `technical-writer` | 5, 6 | With the preference off or the CLI absent the flow matches step 2's behaviour; size limits and agent lint pass |
| 8 | `backend-developer` (app part: `frontend-developer`) | 3 | A fresh install resolves `true` on v2 and v3; an existing install without the key resolves `false` on both (`consent-withheld` in v3); app typecheck and tests pass; a project bound into a new store, whose v2 preferences file lacks the key, gets `false` written in its project layer even when the global layer says `true`, and so does one whose file says `true` but is tracked by git or cannot be checked; a first install that fails halfway and is repeated ends with `true`; `devteam import` onto a fresh store that only holds the seeded preferences file succeeds without `--force`, and the machine's value is `true` afterwards whether the archive had it on, off or absent, with `preferences_seeded` in the output; a project's own layer is restored as it was; `import --force` onto a store with records leaves the machine's value off |
| 9 | `technical-writer` | 7, 8 | Both READMEs describe the same behaviour |
| 10 | `qa-specialist` | 7 | Two worktrees run at once; a row written in one is absent in the other and in main; finalizing one leaves the other working; measured savings recorded next to the estimate above |
| 11 | main conversation | all | `agent-lint.sh`, `size-limits.sh`, `orphan-skill-scan.sh`, `canonical-facts.py` and scoped tests pass; findings table delivered |

`Par.` group A (7, 8) can be sent together once step 6 is done; step 9 runs after both.

### Risks & Dependencies
- **Risk:** data loss by a wrong drop. **Mitigation:** drop only names held in the lease, `wt_` prefix enforced, default keep, no drop from hooks or unattended runs.
- **Risk:** the network design does not behave as expected. **Mitigation:** step 1 comes first. Fallback: one network per worktree created by `devteam` and declared `external` in both files.
- **Risk:** a wrapper starts private servers. **Mitigation:** duplicate-alias check in `status`, and a documented one-line wrapper include.
- **Risk:** the shared definition goes stale after `main` changes the database. **Mitigation:** drift check on every `up`; recreating a shared server with live leases asks first.
- **Depends on:** Compose 2.24.4 or newer. `!reset null` on a whole service was checked with `config` on 5.8.1 only; step 5 checks it on 2.24.4 before relying on it.
- **Separate fix, not part of this feature:** `prefs.import_legacy` also takes `telemetry: true` and `auto_update: true` from a preferences file that a repository can commit. This feature guards only its own key.
- **Assumption:** app services take the database name from an environment variable that beats the `env_file` value.

### Rollback
Set `worktree_docker_share` to `false`: new worktrees get dedicated stacks. Existing shared worktrees keep working until finalized; `devteam docker shared down --apply` then stops the shared project and keeps its volumes. Removing the code leaves a labelled Compose project that `docker compose -p <name> down` handles. Main-checkout data is never touched in either direction. Step 2 reverts as one commit.

### Definition of Done
- [ ] The ports bug is fixed and covered by a test
- [ ] Two opted-in worktrees of one repository use one `db`, `db-test` and `mailpit`, with separate databases
- [ ] No existing command can remove or stop a shared project that has a live lease
- [ ] The main checkout's containers, volumes and databases are unchanged throughout
- [ ] Tests pass on the three platforms and cover all three providers
- [ ] Scoped review completed

## Decisions

Answered by the user on 2026-12-26:

1. **Plan:** approved in full. Only steps 1 and 2 run before `feat/environment-catalog` merges.
2. **Redis and other caches:** dedicated per worktree. Sharing stays a later opt-in.
3. **When sharing starts:** from the first worktree.
4. **Default of `worktree_docker_share`:** on for fresh installs, off for existing ones.
5. **Projects with their own wrapper** (`make up`): `devteam` starts shared worktree stacks; a wrapper must include the override to be used there.
6. **Execution:** isolated worktree `infra/shared-worktree-services`, attended.
7. **Restore onto a fresh machine** (was Q1): `worktree_docker_share` turns on again automatically, as on a new install, even when the backup had it off.
8. **ADR-0131 and the spec:** approved, knowing that worktrees on one server are separated by database name and not protected from each other's code.
9. **A project that turned sharing off for itself** stays off after a restore; only the machine-wide setting turns on.
