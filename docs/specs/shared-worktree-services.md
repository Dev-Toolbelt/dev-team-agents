---
status: approved
touches: [backend, frontend]
depends_on: [docker-integration.md, teardown.md, local-environment-catalog.md]
---

## Spec — Shared services for isolated worktree stacks

### User Story
As a developer who works on several tasks of one repository at the same time, I want their worktrees to use one database server and one mail catcher with separate data, so that each extra task costs only its application containers and one task does not damage another's data by accident, and none can reach my main environment.

### Context
With isolated Docker stacks, each worktree duplicates every service of the project. This spec lets the services that do not run the branch's code be shared between worktrees, and defines when that is refused. Phase 1 covers PostgreSQL, for development and test servers, and mail catchers.

Sharing protects against accidents, not against hostile code. The worktrees use the same database user, normally an administrator, so code in one of them can read or delete another's data, change the server and reach the other worktrees' networks through it. A branch from someone the user does not trust runs dedicated.

#### Terms

- **Shared project**: the compose project, one per repository, that runs the shared services of its worktrees. It is not the main checkout's stack.
- **Shared, dedicated**: a service used by several worktrees, or one that a worktree runs for itself.
- **Declaration**: the `docker.shared_services` entry of a service in the committed `project.json`.
- **Definition**: everything that decides how a service behaves: image, command, settings and the contents of the files it mounts. Paths, ports, volume names and the server's default database do not count.
- **Lease**: the record that a worktree uses the shared project. It is **live** from the start of provisioning until it is released. A stopped worktree stack keeps its lease.
- **Retained database**: one the user chose to keep when its lease was released.
- **Volatile server**: one that keeps its data in memory or in no named volume, as most test databases do. Its data is gone when the server is recreated or taken down.
- **Outsider**: a network attached to a shared container that belongs to no live lease.

### Links
- **PRD rules**: none — no PRD
- **Contract**: `docs/specs/shared-worktree-services-contract.md`
- **Flow**: none — no new screen; the app gains one preference switch
- **Decision**: [ADR-0131](../development/adrs/0131-isolated-worktree-stacks-share-data-services-through-a-separate-compose-project.md)

### Acceptance Criteria

#### Which services are shared

**Scenario S1: the preview explains every service**
- Given a project that declares `db` and `db-test` as PostgreSQL databases and also runs `mailpit`, `redis`, `api` and `admin`
- When the user previews sharing for a worktree
- Then `db`, `db-test` and `mailpit` are listed as shared and the others as dedicated, each dedicated one with a reason
- And nothing is started, nothing in the project or the engine changes, and no environment value appears in the output

**Scenario S2: an undeclared database stays dedicated**
- Given sharing is on and the project declares nothing
- When a worktree is previewed
- Then its database is dedicated, with "not declared" as the reason

**Scenario S3: an unsuitable service stays dedicated even when declared**
- Given a declared service that has a fixed container name, its own network mode, a build section, extra privileges, a fixed or external volume, a data folder of the host, a socket, a file from outside the checkout, or a mounted file that cannot be read
- When a worktree is previewed
- Then the service is dedicated, and the reason names which of these it is

**Scenario S4: a project can opt a service out**
- Given a project whose main checkout, or whose branch, declares `mailpit` as dedicated
- When a worktree is previewed
- Then `mailpit` is dedicated

**Scenario S5: an invalid declaration shares nothing**
- Given a declaration with an unknown class, engine or key
- When a worktree is previewed or started
- Then the command reports the invalid entry and shares no service

#### Starting

**Scenario S6: the first worktree starts the shared project**
- Given a repository with no shared project and one worktree
- When its shared stack is started
- Then the shared project runs with its own empty volumes, the worktree has its own empty database, and its application containers reach the server under the usual host name from their first attempt

**Scenario S7: a second worktree uses the same servers**
- Given one worktree already running on the shared project
- When a second worktree is started
- Then no second database server or mail catcher exists, each worktree has its own database, and a row written in one is absent from the other and from the main checkout

**Scenario S8: a service name does not lead to another worktree by accident**
- Given two worktrees on the shared project that both have an `api` service
- When one of them resolves `api`
- Then the name leads only to its own

**Scenario S9: the main checkout is never touched**
- Given a main checkout with its stack running
- When worktrees are started, stopped, released and the shared project is removed with its volumes
- Then the main stack's containers, networks, volumes and databases are the same as before

**Scenario S10: only the previewed change is applied**
- Given a preview whose files changed afterwards
- When the start is applied with that preview's digest
- Then it is refused and nothing is started

**Scenario S11: nothing is published on the host**
- Given a project whose compose file publishes the database port
- When a worktree is started
- Then no shared service publishes a port, and an application port that was opened on the loopback address for this worktree stays open

**Scenario S12: a stack that reaches outside itself is not started**
- Given a worktree whose dedicated services use a fixed or external volume or network, host networking, a fixed container name, a socket, or a writable host folder outside the worktree, even in a service behind a profile
- When it is started
- Then it is refused, and the message names what reaches outside

#### Several at once, and crashes

**Scenario S13: two starts at the same moment**
- Given two worktrees of one repository and no shared project
- When both are started at once
- Then one shared project exists, with one database for each worktree, and both starts succeed or the later one asks to be repeated and changes nothing

**Scenario S14: a start that was killed is repaired by repeating it**
- Given a start that was killed at any point
- When the same start is run again
- Then it finishes, uses the same lease and the same database, and leaves nothing duplicated

**Scenario S15: an abandoned lease is reported**
- Given a lease left in provisioning by a crash, or one whose worktree folder is gone
- When the status is read
- Then it is listed as such, with the command that releases it, and nothing is removed

#### Differences and changes

**Scenario S16: a worktree that changed the database definition**
- Given a new worktree whose branch uses another PostgreSQL image or another init script than the running server
- When it is started
- Then its database is dedicated, with a reason that names the differing settings and none of their values, and the shared server is not changed

**Scenario S17: the main checkout moved on**
- Given a running shared server and a main checkout whose database definition changed since
- When a worktree that still matches the running server is started
- Then it uses the running server, and a warning says the main checkout differs

**Scenario S18: a worktree in use changes its definition**
- Given a worktree that uses the shared database and then changes that service in its branch
- When it is started again
- Then it is refused, nothing changes, and the message offers a dedicated service

**Scenario S19: moving one service to dedicated**
- Given the refusal of S18
- When the user starts the worktree asking for a dedicated `db`
- Then the shared server is disconnected from this worktree before its own starts, the preview and the result say that the data does not move, the old database stays, and other worktrees are not affected

**Scenario S20: one name never has two servers**
- Given a worktree network where a second container would answer to a shared service's name
- When the worktree is started
- Then its application is not started, and the message names both containers

**Scenario S21: recreating a shared server**
- Given two worktrees on the shared project and a changed definition in the main checkout
- When the user previews and confirms recreating the server
- Then the preview named both worktrees and any volatile data that will be lost, and afterwards both reach the new server under the same name

**Scenario S22: a new major version is not put on old data**
- Given a shared server whose stored data was written by one PostgreSQL major version
- When starting or recreating it would run another major version on the same volume
- Then it is refused and the running server and its data stay as they are

**Scenario S23: starting never recreates**
- Given a running shared server that differs from the main checkout
- When any worktree is started
- Then the server's container is the same one as before

#### Stopping and finishing

**Scenario S24: stopping a worktree stack keeps its data**
- Given a worktree on the shared project
- When its stack is taken down
- Then its containers and its network are gone, the lease and the database remain, and starting it again finds the same data

**Scenario S25: finishing a worktree keeps the database by default**
- Given a finished worktree whose stack is down
- When it is released without asking for its data to be deleted
- Then its database is recorded as retained and other worktrees keep working

**Scenario S26: finishing a worktree and deleting its data**
- Given the preview of a release that lists the databases to be deleted
- When the user confirms the deletion
- Then only those databases are gone, including the numbered copies that parallel tests made from them

**Scenario S27: a database in use is not deleted**
- Given a database to be deleted that still has a connection
- When the deletion is applied
- Then it is refused, no connection is closed by force, and the lease and the database remain

**Scenario S28: the last release stops the shared project**
- Given one live lease
- When it is released
- Then the shared containers stop and their volumes remain
- And the preview had listed what is lost on a volatile server, and only that preview could be confirmed

**Scenario S29: a shared project in use is not stopped**
- Given a live lease, or an outsider attached to a shared container
- When the user asks to stop the shared project
- Then it is refused, and the message names what still uses it

**Scenario S30: removing the volumes names what is lost**
- Given no live lease and two retained databases
- When the user previews removing the shared volumes
- Then both databases are listed, and nothing is removed until that preview is confirmed

**Scenario S31: other cleanup commands leave the shared project alone**
- Given a shared project with a live lease
- When stop, down, clean, worktree cleanup and teardown run, from the main checkout and from any worktree
- Then the shared project's containers, networks and volumes are unchanged

**Scenario S32: a new worktree does not inherit old data**
- Given a retained database of a worktree that was removed
- When a new worktree is created at the same path and started
- Then it gets a new empty database, and the old one is unchanged
- And the same holds when the old worktree was never released: its lease becomes a retained entry

#### A damaged or missing record

**Scenario S33: an unreadable record stops every write**
- Given a lease record that cannot be read or was written by a newer version
- When any shared write is run
- Then it is refused, the file is left as it is, and the message names it

**Scenario S34: a missing record blocks removal**
- Given a shared project with databases and no lease record
- When the user asks to release or to remove volumes
- Then it is refused

**Scenario S35: a missing record is rebuilt without losing data**
- Given the state of S34
- When a worktree is started again
- Then it gets its own former database back, and every other database found is recorded as retained
- And each other worktree gets its own back on its next start, and releasing one of them does not stop the server while another is attached

#### Projects that start their stack another way

**Scenario S36: a wrapper that includes the generated override**
- Given a worktree on the shared project and a `make up` that includes the generated file
- When the wrapper runs while the worktree's network exists
- Then no private copy of a shared service starts

**Scenario S37: a wrapper that ignores it**
- Given a wrapper that starts a private `db` in the worktree's project
- When the status is read, or the worktree is started
- Then the duplicate is reported as an error and named

**Scenario S38: a wrong database variable fails instead of sharing data**
- Given a declaration that names a variable the application does not read
- When the worktree is started
- Then the preview warned that no service uses that variable, and the application fails to connect to the project's default database name, because the CLI never created it

#### Preference

**Scenario S39: a new install shares**
- Given a machine or project where dev-team-agents is installed for the first time
- When the preference is read
- Then `worktree_docker_share` is on

**Scenario S40: an existing install does not start sharing by itself**
- Given an install made before this preference existed
- When it is updated
- Then the preference is off until the user turns it on

**Scenario S41: an older project joins a new install**
- Given a new install with the preference on and a project whose older preferences file lacks it
- When that project is bound
- Then the preference is off for that project

**Scenario S42: restoring a backup on a fresh machine**
- Given a machine whose store holds nothing but the preference written at install
- When a backup is restored, whether it had the preference on, off or absent
- Then the restore needs no force option, the machine's preference is on, and the output says so
- And a value the user had set for one project is kept

**Scenario S43: on does not mean shared**
- Given a restored machine with the preference on
- When a worktree of a project without a declaration is started
- Then its database is dedicated and only a recognised mail catcher is shared

**Scenario S44: turning it off**
- Given worktrees on the shared project
- When the user turns the preference off
- Then new worktrees get dedicated stacks, and the existing ones can still be started, stopped and released

#### Limits

**Scenario S45: a remote or missing engine**
- Given a remote Docker context, or no Docker
- When a shared write is run
- Then it is refused; the preview and the status still answer and say why

**Scenario S46: Compose is too old**
- Given Docker Compose older than 2.24.4
- When a shared start is run
- Then it is refused and names the minimum version

**Scenario S47: a fallback is always possible**
- Given sharing is off, refused, or `devteam` is not installed
- When an agent sets up a worktree
- Then it uses a dedicated stack and says why

**Scenario S48: an older CLI or desktop app**
- Given a shared project and a version from before this feature
- When that version lists, stops, cleans or tears down stacks
- Then it does not list or stop the shared project, and nothing it does removes the shared data
- And a stack it stopped can be started again by either version, while one it took down needs the new version

#### Consent and parity

**Scenario S49: every write asks, on every provider**
- Given Claude Code, opencode and Codex
- When an agent runs a shared start, recreate, release or stop
- Then the provider asks the user first; the preview and the status do not ask

**Scenario S50: a remembered start does not cover sharing**
- Given a remembered approval to start this checkout's stack
- When its worktree uses the shared project
- Then the ordinary start is refused with a pointer to the shared one, which asks every time

**Scenario S51: a sub-agent does not start or remove shared services**
- Given a sub-agent in a worktree on the shared project whose stack is down
- When it needs the environment
- Then it reports back to the session that owns it

**Scenario S52: the same result on every platform**
- Given Linux, macOS and Windows with a local engine
- When S1 to S35 and S54 to S60 are run
- Then the results are the same, and names and paths are derived the same way

**Scenario S53: no credential leaves the project**
- Given a project whose compose file or environment file holds a database password
- When any shared command runs, succeeds or fails
- Then the password is in no output, no error, no record and no file the CLI wrote

#### Reused paths, moves and reach

**Scenario S54: a moved worktree keeps its data**
- Given a worktree on the shared project that is moved with `git worktree move`
- When it is started at its new path
- Then it has the same lease and the same database

**Scenario S55: a copied worktree folder is not the worktree**
- Given a copy of a worktree's folder made without git
- When the copy is started
- Then it is refused, and the original's lease and database are unchanged

**Scenario S56: a path that contains a variable**
- Given a declared service that mounts `${INIT_DIR:-./init}`
- When a worktree is previewed
- Then the service is dedicated, with the variable path as the reason

**Scenario S57: an unusual setting makes a service dedicated**
- Given a declared service with a setting this version does not know to be safe
- When a worktree is previewed
- Then the service is dedicated, and the reason names the setting

**Scenario S58: the repository was moved**
- Given a repository folder that was moved or renamed while a shared server mounts files from it
- When a worktree is started
- Then it is refused as moved, not as damaged, and the message names the shared project and the old folder
- And after the user confirms recreating the server, the leases and the stored data are still there

**Scenario S59: the preview says who can reach the data**
- Given another worktree with a live lease
- When a worktree is previewed
- Then a warning lists that worktree, says that each can read, change and delete the other's data, names the common inbox, and advises a dedicated stack for an untrusted branch

**Scenario S60: a worktree that exists is not released from elsewhere**
- Given two worktrees that exist, with their stacks down
- When one of them is asked to release the other's lease by its id
- Then it is refused, and nothing changes

#### Who may turn sharing on

**Scenario S61: a repository cannot turn sharing on**
- Given an existing install without the preference, and a project whose git repository contains an older preferences file with `worktree_docker_share` on
- When the project is bound
- Then the preference is off for that project, and the report says that the value was not taken over

**Scenario S62: a first install that fails halfway**
- Given a first install that stopped before it finished
- When it is run again and succeeds
- Then the preference is on

**Scenario S63: a forced restore over existing records**
- Given a machine with bound projects and records
- When a backup is restored with the force option
- Then the machine's preference is off, whatever the backup held

### Out of Scope
- MySQL, MariaDB, MongoDB, Redis and other caches, message brokers, object storage and search
- Separate database users or permissions per worktree, and protection against hostile code in a branch
- Copying or seeding data from the main checkout
- Publishing a port of a shared service
- New desktop app screens; the app only gains the preference switch
- Sharing between repositories or machines, and remote engines

### Dependencies
- **Depends on**: `docker-integration.md`, `teardown.md`, `local-environment-catalog.md`
- **Blocks**: none

### Amendment Log
