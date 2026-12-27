# ADR-0131: Isolated worktree stacks share data services through a separate compose project per repository

**Date:** 2026-12-26  
**Status:** Accepted  
**Deciders:** dev-team-agents maintainers  
**Applies to:** `scripts/lib/devteam/shared_services.py`, `scripts/lib/devteam/docker.py`, `scripts/lib/devteam/permissions.py`, `scripts/lib/devteam/prefs.py`, `scripts/lib/devteam/store.py`, `skills/shared/worktree/references/docker-isolation.md`

Amends [ADR-0081](0081-devteam-docker-attributes-compose-stacks-to-bound-checkouts-by-label-and-never-acts-on-what-it-cannot-attribute.md) (rules 2 and 5) and [ADR-0032](0032-bind-writes-provider-native-ask-rules-for-integration-writes.md) (four more ask rules). Builds on [ADR-0061](0061-the-sprint-is-the-isolation-unit-and-independent-sprints-run-in-parallel.md), [ADR-0085](0085-compose-files-outside-the-project-root-are-mapped-in-project-json-and-stacks-are-attributed-to-the-deepest-containing-checkout.md), [ADR-0125](0125-devteam-teardown-reuses-git-cleanup-and-docker-and-adds-a-narrow-local-process.md) and [ADR-0127](0127-remembered-environment-approvals-are-captured-by-a-hook-and-bound-to-what-runs.md).

## Context

With `worktree_docker_isolate`, each worktree starts its own copy of the whole compose project (ADR-0061). Two
parallel tasks run two databases, two test databases and two mail catchers, although only the application
services run the branch's code. In the one project measured, those three services took about 270 MiB of a
1.28 GiB stack.

Sharing them raises three problems. A worktree must never reach the main checkout's data. Hard-coded host names
such as `db` must keep working without one worktree's `api` resolving to another's. And somebody has to know
which worktrees still use a server before it is stopped, which the engine alone cannot say: a stopped worktree
stack has no container, but its database still matters.

A spike with throwaway containers confirmed the network behaviour used below. Its results are in
[the plan](../plan-shared-worktree-services.md).

## Decision

1. **One shared compose project per repository.** Eligible services of all worktrees run in
   `<base>-shared-<6 hex>`, apart from the main checkout's stack and from every worktree's stack. Its volumes are
   its own and start empty. It never mounts, copies or names a volume of the main stack.
2. **Its definition comes from the main checkout and is not kept on disk.** The CLI filters the main checkout's
   compose model and passes it to Compose on standard input, with `${VAR}` references left in place. A project
   may write a password straight into its compose file, and a generated copy in the store would keep it.
3. **Shared containers are connected into each worktree's networks** under their original service names. App
   services stay on their own network. The worktree's generated override removes the shared services from its
   stack, so nothing started with that override can create a private second copy.
4. **Data is separated by database name.** Each worktree gets its own database, named from a random lease id. The
   CLI never creates the project's own database name, so an app that ignores its assigned name fails to connect
   instead of sharing data. The separation is by name, not by privilege: it prevents accidents and
   does not contain hostile code. An untrusted branch runs dedicated, and every preview lists the worktrees that
   can reach the data.
5. **Sharing a database needs a committed declaration** in `project.json` that names the environment variable
   holding the database name. A recognised mail catcher holds no project data and needs none. Even then a service
   stays dedicated unless its settings are on a list of safe ones and everything it mounts comes from the
   checkout. `dedicated` in the main checkout wins. Phase 1 covers PostgreSQL and mail catchers.
6. **A lease records what the engine cannot tell.** `shared-services.json` in the project's machine-local folder
   holds, per worktree, its lease id, the mode of each service and its databases, the `retained` ones included. A
   marker in the worktree's private git directory proves whose lease it is, so a new branch at a reused path does
   not get the old data, and a lost record can be rebuilt. **This amends ADR-0081 rule 5**, which said that no
   state is recorded. Running state still comes only from the engine.
7. **The shared project is attributed by its labels and name.** Its `working_dir` label points at the
   machine-local folder, never at a checkout, and it carries `io.devteam.shared` and the project id. All must
   match, or the CLI does not act on it. **This amends ADR-0081 rule 2** for this project only. Older clients read
   only the first label and find no checkout for it, so they neither list nor stop it.
8. **The CLI is the only writer.** `devteam docker shared` starts, recreates, releases and stops, under one lock
   per repository. Every write has a preview and matches an ask rule on every provider. `docker stop`, `down`,
   `clean`, `git cleanup` and teardown never act on the shared project.
9. **No CLI step removes another worktree's service or data.** Starting never recreates a server. Stopping is
   refused while a worktree holds a lease or a foreign network is attached, and the automatic stop after the last
   release follows the same rule. The CLI drops a database only when it belongs to the named lease, and never with
   force. Keeping data is the default.
10. **`worktree_docker_share` is on for new installs and off for existing ones.** The key joins `CONSENT_KEYS`, so
    an absent value means off. A new data store gets an explicit `true`, and so does a restore onto a fresh
    machine, even when the backup had it off. A preferences file that git tracks cannot turn it on. A database is
    still shared only under rule 5.

Leaves, shapes, refusals and the record are in the [contract](../../specs/shared-worktree-services-contract.md);
behaviour is in the [spec](../../specs/shared-worktree-services.md).

## Consequences

### Positive
- A second worktree adds application containers only.
- The main checkout's data stays out of every worktree operation.
- Parallel sprints need no coordination of their own: the lock and the leases do it.

### Negative
- The CLI now keeps a record that can be lost or damaged. Removal is refused then, and a user may have to move a
  broken file by hand.
- One server crash or heavy migration affects every worktree, and they split `max_connections`.
- **Worktrees on the shared project are not isolated from each other's code.** Apps connect as `POSTGRES_USER`, a
  superuser in the official image. Code in one worktree can read, change or drop every other worktree's database,
  change server settings, and run programs in the shared container (`COPY ... FROM PROGRAM`), which is attached to
  every worktree's network. The mail catcher is one common inbox.
- The list of safe settings is closed, so a harmless setting that is missing from it costs a dedicated service
  until the list grows.
- A test database that the project keeps behind a profile now runs from the first worktree on, even when no test
  runs. With a single worktree that uses more memory than a dedicated stack.
- An init script runs once, in the server's administrative database, not in each worktree's database. A project
  whose migrations do not create their own extensions has to declare the service `dedicated`.
- Starting a shared worktree stack always asks. A remembered approval (ADR-0127) covers one compose project of
  one checkout and cannot cover this.

### Neutral
- A project wrapper such as `make up` works in a shared worktree only when it includes the generated override.
- The saving is modest where application services use most of the memory.
- Removing the feature leaves a labelled compose project that `docker compose -p <name> down` handles.

## Alternatives Considered

| Alternative | Why rejected |
|-------------|-------------|
| Reuse the main checkout's stack | A worktree migration or teardown would reach the main data, and the main stack would have to be up |
| One shared project per machine | Versions and settings conflict between repositories, and unrelated projects fail together |
| App services join one common network | Several containers answer to `api`, so one worktree can call another's |
| Hide the shared service behind an unused profile | `--profile '*'` or naming the service starts the private copy beside the shared one |
| Write the generated compose file to the store | It would keep any password written literally in the project's file |
| Prove a lease by its path or by the generated override | A path is reused by the next branch, and the override is an ordinary file that can be copied |
| List the unsafe settings instead of the safe ones | A setting that Compose adds later would be shared by default |
| Derive leases from the engine only | A stopped worktree has no container, so its database would look unused |
| Let skills run the Docker commands | A lock and a refusal to delete cannot depend on an agent following prose |
| Share Redis by database index | `FLUSHALL`, eviction and pub/sub ignore indexes, a worker can take another worktree's job, and it saves about 6 MiB |
| One PostgreSQL role per worktree | Stronger separation, but the app's own credentials would have to change. It can follow later |
| Start sharing at the second worktree | The first one's data would have to move while its session runs |
| Leave the preference off after a restore | The user chose to treat a restored machine as a new install |
