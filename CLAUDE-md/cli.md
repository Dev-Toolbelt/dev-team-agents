# v3 — Global Store, Project Bind and the `devteam` CLI

Companion to [`CLAUDE.md`](../CLAUDE.md). Decisions behind this layout:
[ADR-0007](../docs/development/adrs/0007-global-core-and-data-store-replacing-per-project-vendored-install.md)
(store split), [ADR-0008](../docs/development/adrs/0008-project-identity-via-committed-project-json-and-three-personal-preference-layers.md)
(identity and preference layers), [ADR-0009](../docs/development/adrs/0009-python3-as-the-devteam-cli-runtime-while-hooks-stay-bash.md)
(python3 CLI),
[ADR-0014](../docs/development/adrs/0014-store-schemas-as-the-normative-write-gate-and-the-json-contract-deprecation-policy.md)
(store schemas as the normative write gate, and the `json_contract` deprecation policy).
Acceptance criteria: [`docs/specs/v3-global-install.md`](../docs/specs/v3-global-install.md).

**Milestone status.** M1 (store, CLI, identity, bind, versions/pin, migration), M2 (preference
cascade, memory relocation behind a consented upgrade, `context_paths`, store portability), M2.1
(the portable/machine-local store split, [ADR-0013](../docs/development/adrs/0013-portable-and-machine-local-split-of-the-data-store.md))
and M3 (credentials — see § Credentials, [ADR-0010](../docs/development/adrs/0010-credential-values-in-the-os-keychain-with-non-secret-reference-files.md))
are implemented. **M4 is partially done:** `devteam catalog`, the `compat` block in `version --json`,
the `--json` contract test sweep, and the client write gate (§ The client write gate) are in place.
The desktop app's integrated updater and signed CLI release channel are implemented behind their
release-signing prerequisites; unsigned or source builds fail closed. The v2
`install.sh` path keeps working for one deprecation cycle.

---

## The two stores

| Store | Holds | Lifetime |
|-------|-------|----------|
| **core** | `versions/<X.Y.Z>/` (agents, commands, skills, scripts, templates) + the `current` pointer | Disposable — an uninstall may remove it, `devteam update` rebuilds it |
| **data** | `machine-id`, `preferences.json`, `credentials/` (references only), `integrations/` (account config), `projects/<project_id>/`, `quarantine/`, `machines/<machine-id>/` (registry, locks, per-project state, `secrets/`, `audit.log`) | Survives uninstall; on Windows it is in the roaming profile, so profile backup covers it |

```
macOS    core  ~/Library/Application Support/dev-team-agents/core
         data  ~/Library/Application Support/dev-team-agents/data
         cache ~/Library/Caches/dev-team-agents
Windows  core  %LOCALAPPDATA%\dev-team-agents\core        data  %APPDATA%\dev-team-agents\data
Linux    core  $XDG_DATA_HOME/dev-team-agents/core        data  $XDG_DATA_HOME/dev-team-agents/data
         cache $XDG_CACHE_HOME/dev-team-agents
```

`$DEVTEAM_HOME` overrides all of it (`<home>/core`, `<home>/data`, `<home>/cache`) and is the seam
the test suite uses — no test touches a real user directory.

**`core/current` is a plain text file, not a symlink.** A symlink there would put the Windows
materialisation failure at the most load-bearing path in the design.

### `data/` is split by what a record says ([ADR-0013](../docs/development/adrs/0013-portable-and-machine-local-split-of-the-data-store.md))

```
data/machine-id                                    this machine's UUID, created once
data/preferences.json                              PORTABLE — the global preference layer
data/projects/<project_id>/preferences.json        PORTABLE — the project preference layer
data/projects/<project_id>/session-summary.md      PORTABLE — the user's own memory
data/credentials/                                  PORTABLE — references only, no values
data/integrations/<name>.json                      PORTABLE — integration account config, no token
data/insights-decisions.json                       PORTABLE — suggestions the user dismissed (ADR-0042)
data/quarantine/<date>/<project_id>/               PORTABLE
data/machines/<machine-id>/registry.json           MACHINE-LOCAL — absolute paths
data/machines/<machine-id>/locks/                  MACHINE-LOCAL — a lock names a pid
data/machines/<machine-id>/projects/<id>/…         MACHINE-LOCAL — bind-manifest.json, state.json,
                                                   and the dot-markers (caches, ETags, day stamps)
```

**Portable = what the user authored or decided. Machine-local = what this machine observed or
built.** `paths.is_machine_local_record(name)` is the single answer to which side a per-project
record belongs on — dot-prefixed names are machine-local as a class, and so are `state.json`,
`bind-manifest.json`, `telemetry-queue.json`, `audit.log` (this machine's own reads, and a growing
record that two machines appending to would need merge semantics for), and the notification queue
`notifications.jsonl` with its `notifications-seen.json` (what this machine's hooks noticed and this
machine's app has shown), the `task-board/` directory of per-session task-board records (ADR-0018:
what this machine's agent sessions planned), and `integrations-status.json` (the last connection test of each integration, from this machine), and `entitlement.json` (the signed account entitlement cached on this machine with its clock skew, ADR-0029), and `account-session.json` (which account this machine is signed in as, and which secret backend holds its refresh token, ADR-0029), and `command-usage.json` (how often this machine's user ran each devteam command, which decides the commands the banner reveals, ADR-0030), and `global-skills-lock.json` (what `devteam skills install` put into this machine's user-level skill roots, from which source, with which content hash, ADR-0040), and `backlog-claims.json` (which orchestrator on this machine holds which sprint task, until when, ADR-0044), and `environment-approvals.json` (the starts and stops this machine's user approved, per checkout, ADR-0127), and `repair-ledger.json` (shell commands that failed on this machine and the delta that fixed them, replayed as hints, ADR-0051), and `qa-sessions/` (one 0600 browser session file per credentials group, from `devteam qa auth`, ADR-0054), and `workflow-run.json` (the last workflow run of a project on this machine: step states, timestamps, provider, repository, copied input paths, ADR-0073), `tool-runs/` (one `<tool>.json` per standalone tool run in the project, the same schema, ADR-0092), `tool-outputs/` (the run folders of standalone tools, `<tool>/<YYYYMMDD-HHMMSS>-<hex>/`, outside any project and not a machine-local record, ADR-0092), and `autopilot-runs/` (each autopilot run's `run.json`, its append-only `decisions.jsonl` and the `armed/` arming markers, ADR-0089), `run-history.jsonl` (in `data/machines/<machine-id>/`: the append-only index of every workflow or tool run, one `start` and one `end` line each, ADR-0094) and `workflow-runs/` (one kept `<run_id>.json` per finished run beside `workflow-run.json`, never deleted, ADR-0094). `credentials.local.json` is machine-local by classification but lives in the project tree at `.dev-team-agents/credentials.local.json`, never in the store (ADR-0024). Never re-derive that rule at a call site.

`global-plugin-settings/` is machine-local: explicit global plugin enablement and configuration
applies to bound projects on this machine. It is excluded from portable exports, so importing
preferences elsewhere cannot silently enable hooks or MCP servers on another host.

`sprint-orchestrations/` is also machine-local: it holds each dependency-driven sprint execution,
the parent's scoped consent and operation claims, native child identity evidence, and integration
receipts. None of these records is a portable user preference or an authorization on another host.

`devteam export` archives the portable subtree by default (excludes `machine-id`, `machines/`,
`locks/`, `quarantine/`, and every machine-local record at any depth); `--all` includes the
machine subtree for a full-machine backup. Default destination is `$cache/exports/<stamp>.tar.gz`
with mode `0600` (owner-only). A portable archive restored elsewhere is completed with
`devteam bind` per project — the committed `project.json` reconnects it to its memory, and the
registry and manifests are rebuilt locally. An import that carries no machine subtree keeps the
receiving machine's own `machine-id` and `machines/`, or every bound project there would read as
unbound. `devteam import` strips the consent keys (`telemetry`, `auto_update`) from any incoming
`preferences.json`.

`store.adopt_machine_layout()` relocates a store written before the split, once, from `cli.main`
before any command reads the registry. **No synchronisation exists or is implied** — the split is
what makes one possible later.

## What a bound project contains

```
<project>/.dev-team-agents/project.json   COMMITTED — schema, project_id, layout, context_paths, docs_layout (optional)
<project>/.dev-team-agents/scripts        link to the resolved version's scripts/ (a copy in copy mode)
<project>/.dev-team-agents/templates      link to the resolved version's templates/ (a copy in copy mode)
<project>/.dev-team-agents/resolved/      generated: preferences.json (the cascade's projection)
<project>/.dev-team-agents/state-dir      generated: one line, absolute path of the machine-local state directory
<project>/.dev-team-agents/memory-dir     generated: one line, absolute path of the portable memory directory
<project>/.dev-team-agents/core-dir       generated: one line, absolute path of the store's core (forward slashes), for the hook wrappers' self-heal
<project>/.dev-team-agents/user-data/     project memory — layout 1 only; gone after `devteam upgrade`
<project>/.claude/settings.json           hook dispatchers, merged — project-owned, committed
<project>/.claude/… .opencode/… .codex/…  bind artifacts — excluded, regenerated by sync
```

`docs_layout` (ADR-0045) is `development`, `gated` or `site`; absent means `development`. It picks the docs paths in `scripts/lib/doc-layouts.json` and is unrelated to `layout`, which says where the project's memory lives. `/devteam:setup` writes `gated` for a new project. The static-site workflow's project step records `site` from its `setup` block (`scripts/lib/devteam/workflows/static-site.json`). `project.validate` refuses any other value.

**The `scripts` and `templates` links are what make project-relative framework paths work.** The
framework's own text names 138 of them (`.dev-team-agents/scripts/new-adr.sh`,
`…/templates/plan-template.md`, the reuse and design-token lints the Stop hook runs); the links sit
at exactly that path, so nothing is rewritten and `settings.json`'s hook path is the one a v2 install
used. Only these two trees: nothing shipped reads agents, commands or skills through
`.dev-team-agents/` — Claude Code finds those under `.claude/`. They replaced a single `core`
pointer to the whole version, which put every reference one directory too deep; `sync` retires a
leftover `core` and rewrites `core/scripts/hooks` entries in place. `tests/test_runtime_links.py`
binds this repository's real tree and fails on any cited path that does not resolve. A real
directory at either path is a v2 tree: `bind` and `sync` refuse with exit 4 and point at `migrate`,
with `details.reason = "v2-install"` so a client can offer the migration. A command that needs a
bound project and finds no `project.json` exits 2 with `details.reason = "not-bound"`. A command
that would move the bind of a project a workflow is running in (`bind`, `unbind`, `sync`,
`migrate --apply`, `upgrade --apply`) exits 4 with `details.reason = "workflow_running"`, plus
`details.pid` and `details.lock` (see the `sync` row below).
The v2 tools that now resolve there (`update.sh`, `rollback.sh`, `fix-symlinks.sh`) refuse to run
in a bound project (`scripts/lib/bound-project-guard.sh`) and name the `devteam` command instead.

**The bind registers the hook dispatchers** (`SessionStart`, `Stop`, `PreCompact`,
`PreToolUse`, `PostToolUse`, `SessionEnd`, `UserPromptSubmit`, and `PostToolUseFailure` for a failed
subagent launch) by merging into the project's own `.claude/settings.json`; a stale v2 path is
rewritten in place rather than duplicated, and `unbind` removes only those entries. Without them
the session banner, session-summary enforcement, orphan-skill scan, agent lint and ADR-gap check
do not run in that project at all.

**Files the installers merge into** — `.claude/settings.json`, `.codex/hooks.json`,
`.opencode/opencode.json`, `AGENTS.md` — belong to the project. They are never ignored; the project
commits them, and `unbind` removes only the entries the framework marked (`settings`, `codex-hooks`).

**Every provider's artifacts are files, never the directory that holds them** (ADR-0022). The
project's own agents, commands and skills sit beside them in `.claude/`, `.opencode/` and `.codex/`
and are not claimed, excluded or retired. opencode and Codex artifacts come from their installers,
which answer `--list-targets`; `bind`'s preflight refuses a project-owned path at any target with
exit 4 before the first write, the same as for Claude. A manifest from before ADR-0022 records whole
directories: the next `sync` or `unbind` expands each to the installer's targets under it and never
retires the directory.

Bind artifacts cannot be committed: they carry an absolute path into one developer's store. They are
excluded through **`.git/info/exclude`**, which is local to the clone — a bind links one entry per
skill (152 today), and writing those into a shared `.gitignore` would add ~155 generated lines to a
product repository. `.gitignore` gets only the short project-level block (memory, resolved
preferences, markers, `.worktrees/`), between managed markers.

## Bind modes

| Mode | Artifacts | Default where | Notes |
|------|-----------|---------------|-------|
| `link` | symlinks into `core/versions/<v>`; NTFS junctions on Windows without symlink privilege | macOS, Linux, Windows | `devteam update` re-points every project at once |
| `copy` | real copies, refreshed by `sync` | a filesystem with neither symlinks nor junctions | Recorded in `registry.json`, so the fallback is never silent. Also the choice where a Codex sandbox on Windows cannot read the core through a link (ADR-0137) |
| `vendored` | full tree in the project, relative links — v2 behaviour; real trees where symlinks are refused | opt-in | CI, containers, air-gapped, repos that must ship the harness |

**Every mode serves every provider** (Provider Parity Rule). In `vendored` mode the opencode and
Codex installers run too: their agents, command skills, plugin and `.codex/hooks.json` are regular
files, their skills link is relative (`../../.dev-team-agents/skills`), and every hook path points into
the vendored `scripts/`, so the whole tree resolves on any clone. A project-owned path at any
provider target is refused in every mode; vendored re-vendors (quarantines) only its own trees under
`.dev-team-agents/`.

`auto` probes rather than guessing from the platform name. An explicit `--mode=link` on a
filesystem that can make neither a symlink nor a junction **fails** instead of silently downgrading.

**Claude read grant.** Claude Code judges a Read by a link's target, so a `link` bind with Claude
selected adds `core/versions` (nothing else) to `permissions.additionalDirectories` in the checkout's
`.claude/settings.local.json`, and an `Edit` deny on the same directory in the same atomic write. No
deny rule, no grant, and none while git tracks that file. `claude_grant.py` is the only writer: it records what it added per checkout in
the bind manifest (`claude_read_grant`), never claims an entry that was already there, and removes
its own entries on that checkout's `unbind`, on a mode other than `link` and when Claude is deselected. Run folders
(`workspace`), opencode and Codex get none. Measured on Claude Code 2.1.347: the deny stops Write,
Edit, a Write through a project link, a Write under `bypassPermissions`, a shell redirect and
`touch`. **It is not a sandbox**: with Bash allowed, an interpreter command such as
`python3 -c "open(path, 'w')"` still writes into the directory.

**Junctions (ADR-0069).** Every link a bind makes is to a directory, so on Windows without Developer
Mode `link` mode creates NTFS junctions, which need no privilege. Python sees a junction as a directory,
not a symlink: code that asks whether a bind artifact is a link uses `paths.is_link`, and removes one
with `paths.remove_link`, never `is_symlink()`/`unlink()`/`rmtree`. `quarantine.move` refuses a
junction. `vendored` mode never writes a junction (it is absolute, so it would not survive the commit):
where symlinks are refused it vendors the Claude trees as real copies.

**`link` is the mode to recommend a user** — it is the only one where a `devteam update` to the
store reaches every bound project with no further action. `copy` and `vendored` pick up each update through
`devteam update`, which syncs every bound project (a pinned project stays on its pin). A manual
`devteam sync` (per project) is needed only when the update skipped that project or its sync failed;
`devteam update` reports both. A Codex sandbox on Windows that cannot read the devteam core through the link is a reason to choose `copy`; its costs and the scope of the fix are in ADR-0137. This is a recommendation
for a human choosing among the four, not a change to the CLI's own default: `--mode` still
defaults to `auto`, and `auto` already resolves to `link` on any filesystem that supports it — a
plain `devteam bind` on macOS or Linux gets the recommended behaviour without the caller having to
know that. Only a caller for whom `link` is not viable (a filesystem with neither symlinks nor
junctions, or a project that intentionally wants `vendored`) has a reason to override it. The app's bind dialog
mirrors this: it pre-selects `link` and labels it recommended, but a user can still choose another
mode.

## Commands

| Command | Does |
|---------|------|
| `devteam path` | Resolved store locations |
| `devteam version` | Installed versions and the active one |
| `devteam catalog` | Read-only browse — counts, and per-kind listings; see § Catalog below |
| `devteam skills list \| show <name> \| install --source <dir\|zip> \| remove <name>` | The providers' **global** (user-level) skills — Claude, Codex, opencode; see § Global skills below |
| `devteam tools list \| install [name …]` | The pinned helper tools (`rg`, `fd`, `jq`, `ast-grep`, `tokei`, `delta`, `gitleaks`, `semgrep`, `codegraph`) from `scripts/lib/devteam/tool-pins.json` (ADR-0060). `install` downloads each missing one from its pinned release and checks its sha256 before writing, puts a Python tool in its own venv, or extracts a `bundle` tool (an archive carrying its own runtime) under the tools home with every member kept inside it (ADR-0075); no `sudo`. Progress goes to stderr one line per tool; a tool that cannot be installed is `skipped`/`failed` with a `reason` and never fails the command. `DEVTEAM_SKIP_TOOLS=1` installs nothing. Exempt from the account gate. Writes to `DEVTEAM_BIN_DIR` (default `~/.local/bin`; Windows `%LOCALAPPDATA%\Programs\devteam\bin`) and `DEVTEAM_TOOLS_HOME` (default `~/.local/share/devteam/tools`, under `DEVTEAM_CLI_HOME` when set; Windows `%LOCALAPPDATA%\devteam\tools`, one venv per Python tool, one directory per bundle version). Both sit outside the core and data stores — not store records, so `MACHINE_LOCAL_RECORDS` does not apply, and `devteam uninstall` leaves them in place. `--json`: `{bin_dir, platform, skipped_all, on_path, tools: [{name, version, purpose, status, method, path, reason}]}` |
| `devteam docker project \| status [--all] [--orphans] [--volumes] [--hint] \| doctor \| usage [--all] [--full] \| logs <service> \| up [--apply] [--project <n>] [--expect <digest>] [--stream] \| down --project <n> [--volumes --expect <digest>] [--if-idle] [--stream] \| stop \| clean [--apply] --orphans [--volumes] [--project <n>]… \| map --apply (--file <f>… \| --clear)` | Local Docker stacks attributed to bound checkouts by the compose `working_dir` label, never by project name (ADR-0081; the field shapes are in the contract `docs/specs/docker-integration-contract.md`). Reads derive everything from the engine at call time and record nothing; with Docker absent or the daemon down they exit 0 with `available: false`. `status` lists one entry per published port (IPv4 and IPv6 bindings merged into `host_ips`); `usage` is fast by default and leaves what it does not measure `null` (`--full` runs `system df -v`). `up` previews the compose files, included files, services, risky settings and a `config_digest`, and starts only with `--apply`, the previewed `--project` and that digest as `--expect` (a changed configuration is refused); one `up --apply` runs per compose project at a time (exit 4, `up_in_progress`, while another holds it); `down` takes one attributed stack down, a worktree's included. With `--stream`, `up --apply` and `down` print each line Compose writes as it runs (JSON Lines `output` events with `--json`, then one `result` event with the usual body plus `output_lines` and `output_dropped`), sanitized, cut to 500 characters and capped at 5000 lines, with the same exit codes; `up --stream` without `--apply` exits 2 (`stream_requires_apply`). `stop` runs `compose down` without `-v`; `stop` removes no volume or image, and `down` removes volumes only with `--volumes --expect <digest>`: `status --volumes` gives each qualifying stack `volumes: {names, digest}` (`null` otherwise), only an isolated worktree stack qualifies, every refusal (exit 2 `expect_required`, 3 `not_isolated`, 4 `shared_project_name` or `volumes_changed`) comes before anything stops, and the body gains `volumes_removed` (ADR-0125). `down --if-idle` refuses (exit 4, `stack_not_idle`) a stack with a container that is not `exited`, `created` or `dead`. A stack whose path is unsafe in a shell line reads `skip_reason: "unsafe_name"` in `status --volumes` and is skipped by `clean`. `clean` previews by default and removes only orphan `-wt-` stacks whose worktree directory is gone, by ID, and volumes only with `--volumes` and a named `--project`. Writes refuse remote engines (exit 3) and any argv that is not the canonical `docker up --apply` / `docker down` / `docker stop` / `docker clean --apply` form (exit 2, `non_canonical`); those four carry provider ask rules (§ Provider ask rules in the contract). `docker project` adds `files_source`, `mapped_files`, `files_in_use`, `root_file` and `candidates` (root files first, always filled); a valid mapping wins over the root compose file and an invalid one uses nothing; `stop` and `down` report a contained stack without a compose file under `skipped` (`reason: no_compose_files`), which is not a failure. `map --apply` writes the `docker.compose_files` list in `project.json` (`--clear` removes it), is locked and atomic, never commits the file, and carries the same ask rules; a non-canonical argv exits 2, and a write that would change the files in use while this checkout's own stack runs exits 4 (`stack_running`). `down` refuses (exit 4, `files_changed`) and `stop` skips a stack whose containers were started with other compose files than the ones Discovery now finds; `up` flags `root_file_ignored` when a mapping wins over a root compose file (ADR-0085, amends ADR-0081) |
| `devteam environment show --path P [--action start\|stop] [--mode docker\|local] [--service S]…` | The catalog state of this checkout's `environment` key in `project.json` and, with `--action`, the commands it would run, whether a stored approval covers them, and every reason to ask (`ask`). Read-only: it runs nothing from the project except `docker compose config`. Exit 0 for every catalog state; 2 with `unknown_mode` or `unknown_service` (`details.valid`); 3 with `not_bound`. No ask rule. Shapes and reasons: `docs/specs/local-environment-catalog-contract.md` § `devteam environment show` |
| `devteam environment record --path P --from <file\|->` | Writes the `environment` key of `project.json` from a JSON file of `modes` and `sources` (`-` reads stdin). The CLI computes the fingerprints and adds the watched root files. Replaces the whole key atomically, under the `project-json-<project_id>` lock, and never commits. Exit 2 with `details.reason` `non_canonical`, `invalid_json`, `invalid_catalog`, `invalid_text`, `secret_value`, `invalid_path` or `source_unreadable` (`details.field` names the path); 3 `not_bound`; 4 on a lock timeout. Ask rule on every provider, in the form of `docker map --apply`. Contract: § `devteam environment record` |
| `devteam environment request --path P --action start\|stop [--mode M] [--service S]…` | Writes the pending question for one plan to `environment-approvals.json`, with the option text and a 30-minute expiry. Stores no approval; only the approval hook stores one. Exit 4 with `catalog_not_fresh` (`details.state`), `not_rememberable` (`details.ask`) or `option_too_long`; 2 `unknown_mode` or `unknown_service`; 3 `not_bound` or `record_unreadable`. No ask rule. Contract: § `devteam environment request` |
| `devteam environment forget --path P [--all]` | Removes this checkout's remembered approvals and pending requests; `--all` does the same for every checkout and worktree of the project. Works with the catalog absent or invalid, and replaces an unreadable approval record with an empty one. Returns `removed` and `pending_removed`; zero is success. Exit 3 `not_bound`. No ask rule |
| `devteam process list --path P [--worktree W]… [--current] [--all]` · `devteam process stop --path P [--worktree W]… [--current] [--all] --process PID:ID…` | Local processes attributed to checkouts by working directory only (ADR-0125; contract `docs/specs/teardown.md`). `list` is read-only: processes whose worktree folder is gone (`--all`: every bound project), plus those in each named linked worktree and, with `--current`, in the checkout itself; when unavailable (Windows, no `lsof` or `/proc`, root, timeout) it exits 0 with `available: false` and a `reason`. `stop` sends SIGTERM to each named PID after checking its identity again, never SIGKILL or a process group, and reports `results` and `counts`; exit 0 with failed items, 3 when unavailable, 2 for `nothing_selected`, `invalid_process` or a non-canonical argv. It carries provider ask rules |
| `devteam temp list --path P [--current] [--all]` · `devteam temp clean --apply --path P [--current] [--all] --folder ID:PATH…` | Temporary folders sessions left behind (ADR-0125; contract `docs/specs/teardown.md` § E), known only from the `scratchpadDirectory` field of Claude Code transcripts; codex and opencode are `not_checked`. `list` is read-only: ended, idle sessions' folders of this project (`--all`: every bound project) and, with `--current`, this session's own, with sizes, `kept` reasons and `bytes_total`. `clean` rechecks identity, removes ended folders, empties the current one, never follows links, and reports `results`, `counts` and `bytes_removed`; 3 when unavailable, 2 for `nothing_selected`, `invalid_folder` or a non-canonical argv. It carries provider ask rules |
| `devteam git worktrees \| status \| branches \| log [--ref] [--tip] [--skip] [--limit] [--query] \| commit --sha \| diff (--sha \| --staged \| --unstaged) [--file] \| prs [--state open\|merged\|closed\|all] [--limit]` (all take `--path`; all but `worktrees` take `--worktree <path>`) | Read-only Git views for the desktop app's Git tab (ADR-0082). Every leaf except `cleanup` is in `compat.py` `READ_ONLY`; `cleanup` is the one write (ADR-0084). Reads exit 0 with `available: false` and a `reason` when unavailable; a refused argument exits 2 with `details.reason`. Each git call runs through one allowlisted runner (`run_git()`) that disables `core.fsmonitor`, external diff, textconv, repository-local filter drivers and signature verification, refuses network protocols and lazy fetch, filters the `GIT_*` environment and takes no optional locks, so viewing a repository runs none of its programs and writes nothing. Git 2.30 or newer is required. `prs` reads the GitHub integration first, then `gh`, and each PR carries a sanitized `body` |
| `devteam git cleanup --path P [--json]` · `devteam git cleanup --apply --path P --digest D [--branch B]… [--worktree W]… [--remote B]…` | Stale local branches, linked worktrees and merged remote branches (ADR-0084). Without `--apply` it only previews: candidates, skipped items with a reason per item, the default branch and a `digest` over the candidate set. A branch whose pull request merged into the default branch at the same SHA needs no idle wait, ancestry alone waits 7 days, and protected or long-lived branches are never candidates (`protected`, `protection_unknown`). A worktree in use by an autopilot run, sprint run, agent session or editor is skipped (`autopilot_run_active`, `sprint_run_active`, `session_active`, `use_unknown`); its wait is dropped only for a merged pull request when processes could be checked (`use.processes_checked`), and `after_stack` lists worktrees blocked only by a running stack (ADR-0125). Apply recomputes the preview, refuses with exit 2 (`details.reason: preview_stale`) when the digest differs, and deletes only listed items that are still candidates, reporting each as `done`, `skipped` or `failed`. A merged, idle worktree is offered together with its branch (`branches[].worktree`) and removed first; git-ignored files do not block a worktree, they are listed (`worktrees[].ignored_files`, `ignored_count`, `ignored_truncated`), and `worktree_status` says per linked worktree whether it is merged and why it is not eligible. It runs through its own allowlisted runner with `core.hooksPath` set to an empty directory; remote deletion needs the GitHub integration and never calls git over the network. The apply form carries the same provider ask rules as the other writes (ADR-0032, amended by ADR-0084) |
| `devteam auth login (--google \| --github \| --email <addr> [--password [--signup [--send-code \| --finish]]]) [--name <n>]` | Sign in (ADR-0029). OAuth opens the system browser (PKCE S256, one-shot `127.0.0.1` listener); `--email` is a passwordless 8-digit code; `--email --password` is email and password; `--password --signup` creates the account and, without a terminal, runs in two stages: `--send-code` (password on stdin, sends the confirmation code, exits) then `--finish` (code on stdin; GoTrue's own unconfirmed-signup state carries it, nothing is persisted locally). Codes and passwords come from the terminal without echo or from stdin, **one per line in the order prompted** — no flag takes one. A machine with no display refuses OAuth and points at `--email`. See § Account below |
| `devteam auth logout` | Revoke the session on the server (best effort), then **always** remove the refresh token, `entitlement.json` and `account-session.json` locally; reports which parts succeeded |
| `devteam auth status [--offline]` / `devteam auth check [--offline]` | The session and license state. `status` always exits 0; `check` exits 0 only when entitled, 1 when not (signed out, `trial_expired`, `banned`, invalid cache), 3 when an online check is needed and could not be made. Both refresh the cached license when it is stale and the network is there; `--offline` never touches it. The delegated installers call `check --json`; the session-start banner calls `auth_gate.banner_line()` in-process: cache-only, no network, never the CLI |
| `devteam auth otp start --email <addr> \| verify --email <addr>` | The two-step form of `login --email`, for the desktop app. `start` answers identically for every address |
| `devteam auth password reset --email <addr> [--send-code \| --finish] \| change` | Reset with an emailed recovery code (`--send-code` only sends; `--finish` reads code then new password from stdin; neither flag does both). `change` reads current then new password. Both revoke the account's other sessions |
| `devteam auth profile [show] \| update --name <n> \| identities \| email --new <addr> [--confirm] \| link \| unlink --google\|--github` | The account profile. Unlinking the last sign-in method is refused (exit 1, `details.reason: "last_identity"`) |
| `devteam auth delete [--send-code \| --yes]` | Delete the account after a **fresh** email code (signs in again with it; a refreshed token would fail the server's freshness check). A terminal asks for the address; without one, `--send-code` then `--yes` with the code on stdin |
| `devteam store list \| install --from <tree> \| use <v> \| gc [--apply]` | Manage the versioned core; `gc` previews by default and keeps `current`, every version newer than `current`, every pinned version, every checkout's last-synced version (the entry's `last_synced_version` and its `worktree_versions` map; a checkout whose sync failed still links into it) and the newest version older than `current`, for a rollback. A version is renamed out of the listing before it is deleted and is reported in `removed` only when that worked (ADR-0076) |
| `devteam store access [--repair]` | The Codex Windows sandbox's read access to the store's `core` (ADR-0137). No path argument. Without `--repair` it only reads access lists (`granted` or `missing`); `--repair` adds read and execute, inherited, for the local group `CodexSandboxUsers` on `core` and then reads a core file from inside the sandbox (`already-readable`, `repaired`, `unreadable`, `unverified`, `failed`). Both can answer `not-set-up` (no group, or the sandbox does not run) and, off Windows, `not-applicable`. `--json`: `state`, `core`, `group`, `changed`, `problems` (`{path, reason}`, reason `no-grant`, `not-inherited`, `deny` or `not-listable`; at most 20), `problem_count`, `detail`, `fix`. Exit 0 for `granted`, `already-readable`, `repaired` and `not-applicable`, else 1; exit 2 for `--repair` in an unattended run; exit 3 when `core` is missing, is a link or junction, is on a network path, or overlaps the active or default data folder, and for `--repair` when there is no current version to read. It also covers the two working folders a pre-run check and a tool run with no project use (`tool-clarify`, `tool-outputs`: inheritable read and execute) and read-attributes on the folders above them; `--repair` creates those folders and this machine's folder when missing. Nothing else in the data store is granted. Success needs a read of a file in `core` and one from inside a working folder. The `--json` object adds `tool_folders`: `state` (`skipped` when `core` failed first), `paths`, `changed`, `problems` (`{path, reason}`), `problem_count`. Its reasons: `no-grant` (a working folder or `core`), `no-attributes` (a parent), `hard-link`, `too-large` (over 200,000 items), `not-inherited`, `deny`, `not-listable`, `link`, `network`, `not-a-folder`. The tool-folder grant is refused on a link, a hard link, too many items, or an overlapping deny, and `core` is still repaired. `--repair` holds the parents and both folders open during the repair and briefly creates delete-on-close `.devteam-access-*` files in the two folders. A working path with `[` or `]` fails with its own message and no `repair`. Limit: a hard link made between the walk and the grant is not caught. Top-level `changed` and `problems` cover `core` only. It removes no entry, grants nothing on a folder that has any deny entry for the group, and is never run by another command. In human mode `--repair` writes one line to stderr before the sandbox read. `MUTATING` in `compat.py`; behind the account gate like the rest of `store` |
| `devteam bind [path] [--provider …] [--mode …] [--pin <v>]` | Bind a project; idempotent. **Refuses a v2 vendored install with exit 4** and points at `migrate` — binding over one left the vendored tree tracked in git. `--mode vendored` is exempt, and `sync` never refuses: the check is in the command, not in `bind()`. A **pre-v2.1.0 install at `.claude/dev-team-agents/`** is refused in every mode and pointed at `migrate`. Every collision is checked before the first write, so a refused bind leaves no `project.json` and no `.dev-team-agents/`. A delegated target the installer's `.provider-owned-<provider>` ledger lists is managed, not a collision; after a successful install the ledger is quarantined and listed in `retired` (ADR-0022 amendment 2026-10-02). After binding it runs `devteam tools install` and reports it under `tools` (ADR-0060); `--no-tools` skips that (the key stays, `skipped_all: "--no-tools"`), and `sync` and `migrate` never install. `start` takes the same flag. A registered path whose `project.json` is gone gets it back **with the registered `project_id`**, never a new one — a new id would leave a second registry entry for the same path and orphan the first one's manifest, preferences and memory |
| `devteam unbind [path] [--project-id <id>]` | Remove artifacts, keeping `project.json` and `user-data/`. A path that is, or is inside, a `.dev-team-agents` folder is refused; use `--project-id <id>` (ids from `devteam list`) to unbind a folder mis-bound as a project |
| `devteam list` | Bound projects, mode, resolved version, pin drift; each record also carries `preferences` — `{auto_update, worktree_active, suppress_notifications}` resolved for that project (`bool`; `suppress_notifications` is `bool` or a list of muted types), each `null` when the version does not resolve or the layer is unreadable, never a guess. Additive: the app's Projects table reads it instead of one `prefs list` per row. Each record also carries `layout` and `upgrade_available` (`null` when the path or its `project.json` cannot be read); the app disables Upgrade only on an affirmative `false` |
| `devteam sync [path] [--all]` | Rebuild artifacts from the store. A project a workflow is running in is not touched: `sync` (and `bind`, `unbind`, `migrate --apply`, `upgrade --apply`) exits 4 with `details.reason: "workflow_running"` before its first write, the main checkout and its linked worktrees together. `sync --all` skips that project, lists it under `problems` with the same `reason` and syncs the rest, so `update` does too; every `problems` entry is `{project_id, error, reason}`, `reason` being `null` when the refusal carries none. A lock left by a killed run is not a live run (dead holder, other host, older than 24 hours); the refusal's hint names the lock file to remove when its process id was reused. Re-pointing a bind under a run reads as changed protected files and fails its step (ADR-0073 § 3) |
| `devteam pin <v> \| --release` | Hold a project on a version, or return it to `current`. `<v>` (like `bind --pin`) must be a plain version name (`2.48.0`, optional `v` and `-`/`+` suffix) — anything else exits 2; a bad pin already in the registry is an environment error (exit 3) that `doctor` reports |
| `devteam update [--ref vX.Y.Z] [--check] [--no-gc]` | Fetch a release, activate it, sync every unpinned project, then run `store gc --apply` (ADR-0076). The result's `gc` is `{removed, kept, error}`, or `null` with `--no-gc`; a gc failure fills `error` and never fails the update. The desktop app also runs `store gc --apply` in the background, at most once a day and never during a workflow |
| `devteam migrate [path] [--apply [--untrack]]` | v2 install → bind, in either shape: `root` (vendored at `.dev-team-agents/`) or `pre-root` (at `.claude/dev-team-agents/`, before v2.1.0 — its memory moves to `.dev-team-agents/user-data/`, its `.claude/docs/` stays and joins `context_paths` (first, as the write root, when the current write root — `context_paths[0]`, `docs` by default — does not exist and `.claude/docs` is not a symlink), its hook entries and links are replaced). A pre-root install with a root tree beside it — an update that vendored the new layout and never removed the old one — reports that tree as `detected.secondary` and quarantines both, the root one under `v2-install/root/`. Previews unless `--apply`. An unregistered `project.json` (left by a refused bind) is adopted (`adopts_identity`); a registered path with no `project.json` gets the registered id back (`restores_identity` / `restored_identity`: that id, or `null`) — from the last committed copy of the file when its `project_id` is the registered one, so `docs_layout` and `context_paths` come back too, with `layout` set by where the memory is now; otherwise rebuilt from the id with a warning that those keys were not recovered (`bind` restores the same way, ADR-0072). The release archive's stray dot entries under `.dev-team-agents/` (`migrate.PACKAGING_LEFTOVERS`) are quarantined with the v2 tree and stay `unrecognised` without one. Reports the paths git still tracks — `git_tracked` (the vendored trees, and memory) and `git_tracked_artifacts` (committed links a bind replaced) — and with `--untrack` runs `git rm -r --cached` on exactly those: the index only, never the working tree, nothing committed (`untracked`, `untrack_problem`). The one command that runs git on the user's repository, and only when asked (ADR-0015 amendment). `.claude/` links materialized as real copies (`bind.v2_copy`) and the real files a v2 Codex or opencode installer rendered (`providers.is_v2_render`, or listed in its `.provider-owned-<provider>` ledger, which goes with them) are quarantined with the tree and listed in `v2_copies`, never a path a v3 manifest claims (ADR-0022 amendment 2026-10-02); a project left with only those copies by an interrupted migration is migrated on the same identity. **Symlink stubs** — a link a Windows checkout wrote as a file is one too, in three formats (`providers.read_link_stub`): git's plain text (`core.symlinks=false`), `IntxLNK\x01` + UTF-16LE (MSYS/Interix `ln -s`) and `!<symlink>` (Cygwin). It counts only as a regular file of at most 4096 bytes inside the project whose target resolves into `.dev-team-agents/` or `.claude/dev-team-agents/`. `v2_copies` then also lists a stubbed `.codex/skills/dev-team-agents` / `.opencode/skills/dev-team-agents`, and `bind` over one refuses with `reason: v2-install` like Claude's. Every provider's bind preflight (`bind.check`) runs before the first move, so a refused migration changes nothing |
| `devteam prefs list \| get <key> \| set <key> <value> [--scope project] \| unset <key>` | Read and write the preference layers; `list` names the layer each value came from |
| `devteam plugin list \| show <name> \| enable <name> [--force] \| disable <name> \| config get <name> [<key>] \| config set <name> <key> <value> \| config unset <name> <key> \| run <name> <action>` | Manage plugins; see § Plugins below |
| `devteam integration list \| show <name> \| connect <name> [--field k=v]… \| test <name> \| disconnect <name> [--keep-token] \| config get <name> [<key>] \| config set <name> <key> <value> \| config unset <name> <key> \| resources <name> <kind> \| call <name> <METHOD> <endpoint> [--query k=v]… [--data J \| --data-file F] [--allow-write]` | Account-level GitHub, Jira and Cloudflare connections, and the agents' API proxy; see § Integrations below |
| `devteam integration prepare <name> <key> <value> --path <project> [--json]` | Prepare an existing GitHub repository and safely initialize or synchronize the project's local Git state before persisting its binding; read access only, no create/commit/push/merge/rebase or remote replacement |
| `devteam cred list \| get <key> \| set <key> \| unset <key> \| import <file> \| check \| backends` | Manage credential references and values; see § Credentials below |
| `devteam cred local show \| init \| patch --expect-hash <H> \| secure [--apply] \| exec <P> -- <cmd>` | Manage `.dev-team-agents/credentials.local.json` for agents and the app; see § Local Credentials File below |
| `devteam qa auth <P> [--interactive] \| qa auth clean` | Sign in for release QA without a person typing a password: a Playwright storageState for the credentials group at `<P>` (ADR-0054 § 3); see § Local Credentials File below |
| `devteam upgrade [path] [--apply]` | Move this project's memory into the store. Previews unless `--apply`; **nothing moves on any other command**. A file the store already holds is merged when it has a rule (ADR-0072: session summary entries, log lines, the keys of `state.json` / `notifications-seen.json` / `command-usage.json`, dot-prefixed markers replaced, `task-board/<session>.json` directly under the root keeps the record with the later `updated_at`, then the later `last_seen_at` (missing counts as 0), then the project's copy; `telemetry-queue.json` at the root takes the project's copy when it has the queue's shape (an object whose `events` is a list of at most 100 objects and whose `last_flush`, if present, is finite), otherwise the upgrade refuses), after the store's previous copy goes to quarantine under `pre-upgrade-store-memory/`; the plan lists them in `merges` and the report in `merged` / `merged_backup`. A checkout with no claim on the `project_id` is refused whole, before the inventory and on the preview too. While the bound path exists, any checkout that is neither it nor a linked worktree of it (a fork carries the same id) exits 4 with `details: {project_id, bound_path, new_path}` and the `--reassign-identity` hint, the error `bind` raises for it. When no live path holds the id and the store already knows it (an entry whose directory is gone, or files under the id), it exits 2 with `details.reason: "not-bound"`: run `devteam bind` first. Only the path the registry binds is merged. A linked worktree is copied and never merged (`bound_here: false`, every file both sides hold with different content is a collision), and is recognised more strictly than in `bind`: same git directory and listed by the bound checkout's own `git worktree list`. An id the store has never seen is copied as before. `collisions` holds only what blocks the upgrade, and any entry there refuses with exit 4 before anything is written. A project already on the current layout is refused with exit 2 and `details.reason: "up-to-date"` — nothing to do, not a malformed request |
| `devteam memory add [--json] [--path P]` (stdin JSON: `title` required; `done`, `decisions`, `next`, optional `agent`; or equivalent flags) / `memory search <query> [--limit N]` (default 5; BM25 with recall stemming over the summary and the read-only `session-summary.archive.md`) / `memory show <id> \| --latest [--branch B]` / `memory transcript <id> [--turns N]` (default 6 turns, 2,000 characters each, redacted; statuses `ok`, `no-anchor`, `not-on-this-machine`, `unreadable`; opencode legacy JSON storage is not read) / `memory status` | Episodic memory written and read through the CLI (ADR-0109). `add` refuses outside a bound project, writes under the `.session-summary.lock` taken by `memory.commit()` only, and records the branch; `show --latest` on a detached HEAD returns the newest complete entry with the branch unknown. Show caps 8,000 characters per field and 40,000 per entry. Every subcommand has `--json` (additive shapes) and `--path`. `--json` keys: `memory search` returns `total` (entries matching) and `corpus` (entries searched); `memory add` may return an optional `anchor_warning`. Compat: `search`, `show`, `transcript` and `status` are `READ_ONLY`, `add` is `MUTATING`. `devteam doctor` gains a `memory` key (additive) |
| `devteam export [--to <path>] [--all]` / `devteam import <archive> [--force]` | Move the data store to another machine; portable by default, `--all` includes this machine's registry and manifests |
| `devteam uninstall [--purge --yes]` | Remove the core; `--purge` also deletes the data store and needs `--yes` |
| `devteam notifications list [--project <id>] [--unseen]` | Live notifications across bound projects: what the hooks queued (`scripts/hooks/lib/notify.sh`), minus the expired, each with `seen` (ADR-0017); a record may also carry the optional string keys `run_id` and `branch` (the `autopilot.finished` notice names its run and branch), absent on every other record, so a consumer must tolerate their absence |
| `devteam notifications ack <id>… \| --all [--project <id>]` | Mark notifications seen. Writes `notifications-seen.json` under a lock; **never rewrites the queue** a hook may be appending to |
| `devteam notifications watch [--interval <s>]` | Stream the unseen backlog, then each new record, until stdin closes or SIGTERM. `--json` is JSON Lines — see § The `--json` contract |
| `devteam tasks record --project-root <dir> [--provider auto]` | **Hook-only.** Reads a hook payload on stdin and folds a todo-tool call, or an agent spawn/result (docs/specs/task-board.md § Agent spawns are tasks), into its session's record; prints `{recorded, session, all_done, became_all_done}`. Never fails on bad input — exit 0 with `recorded: false` (ADR-0018) |
| `devteam tasks mark --project-root <dir> --state idle\|ended` | **Hook-only.** Marks the payload's session idle or ended; no-op without a record. Prints `{marked, open, review_result, review_window, review_findings, became_all_done}` — on `idle` it also settles a command/prompt review window from the turn's final message |
| `devteam tasks review-open --project-root <dir>` | **Hook-only.** Reads a review trigger on stdin (a review/QA agent spawn, a review command or an explicit request in a prompt) and opens or joins the session's review window. Prints `{recorded, session, window, joined}`. Never fails on bad input |
| `devteam tasks retitle --project-root <dir>` | **Hook-only.** Writes the payload's `session_title` into its session's record, changing nothing else (no status, no activity time); no-op without a record or when unchanged. Prints `{retitled}`. Called by `session-retitle.sh`, which the opencode plugin runs on a `session.updated` that changed the title — Claude Code and Codex need no call: the view re-reads their title files |
| `devteam tasks waiting --project-root <dir>` | **Hook-only, read-only.** What a session stopped for its user is waiting on: `{kind, label, tool, text, more, key}`, `kind` being `question`, `permission` or `null`; `label` is `tasks.label` (the record's title, else the provider's, cut to 15 characters and quoted, else the id's first 8 characters), which the context notices of `stop/04-notifier.sh` also call in their own python fork. The human output is the same six fields joined by `\x1f`, which `session-waiting.sh` reads (ADR-0080) |
| `devteam tasks review-result --project-root <dir>` | **Hook-only.** Reads a finished review agent's output on stdin, sums its `<!-- review-result: findings=N -->` markers and records the window's result once every source answered. Prints `{recorded, session, window, result, findings, resolved, all_done, became_all_done}` |
| `devteam tasks trace-record --project-root <dir> [--stop]` | **Hook-only.** Reads an agent spawn, result or wait on stdin and folds it into the session's execution trace, one span per agent of any type ([ADR-0041](../docs/development/adrs/0041-execution-trace-kept-beside-the-task-board-record-as-one-span-per-agent-spawn.md), spec `docs/specs/execution-trace.md`); with `--stop` it settles background hand-backs, interrupted foreground spans and late token usage. Prints `{recorded, session}` / `{settled}`. Never fails on bad input |
| `devteam insights report [--project <id>…] [--since <epoch>] [--all]` | The optimization loop's metrics across bound projects: per agent, command, harness version and provider, from execution traces and review windows, plus evidence-backed `suggestions` (never below a rule's minimum sample; the rest is in `insufficient`). Read-only; nothing it suggests is applied ([ADR-0042](../docs/development/adrs/0042-optimization-loop-suggests-harness-changes-from-execution-traces-and-never-applies-them.md), spec `docs/specs/optimization-loop.md`) |
| `devteam check [--base <ref>] [--path <dir>]` | The branch diff (merge-base with `--base`, default origin's default branch, plus the working tree) compared with the base's accepted ADRs (`Applies to`) and reuse rules; see § `check` and `mine` `--json` below. Exits 1 only on a `conflict`; a `lead` never fails. Pre-flight of `/devteam:pr` and `/devteam:push`, [ADR-0049](../docs/development/adrs/0049-devteam-check-compares-a-branch-diff-with-base-branch-decisions-before-a-pr.md) |
| `devteam mine sessions [--path <dir>]` | Candidate rules from the user's own messages in local transcripts (Claude, Codex, opencode), on 2+ distinct days. No network, no model call, secrets scrubbed. Lists candidates only; [ADR-0050](../docs/development/adrs/0050-setup-mines-local-session-transcripts-and-pr-review-threads-into-proposed-rules.md) |
| `devteam mine reviews [--path <dir>]` | Resolved or outdated inline review threads of the last 50 merged PRs, each with its file, through the GitHub integration adapter (`gh` only as fallback). Lists candidates only; exits 0 with `available: false` and a `reason` when no GitHub access exists |
| `devteam insights dismiss <id>` | Records the user's dismissal of a current suggestion in `data/insights-decisions.json` (portable, locked, atomic); it is hidden until its sample has doubled. Refuses an id that no current suggestion has, and never rewrites a damaged record |
| `devteam tasks trace <session> [--path <dir>]` | One session's agent tree — turn (with its `/devteam:*` command) → agent → nested agent — with status, duration, model, tokens and `last_output` (the head-of-report excerpt, re-redacted on read) per node and `subtree_tokens`. `--json` prints `{session_id, provider, harness_version, totals, turns}`. Exit non-zero when the session has no trace |
| `devteam tasks graph --project <id> [--since <epoch>]` | Read-only. One project's canvas graph: the board record of each session joined with its execution trace on the spawn id (board task id = span id). `--json` prints `{schema, project_id, as_of, truncated, notices, groups, nodes, edges}` — `groups` are `session` and `turn` frames, `nodes` the `main` session node (`persona` / `persona_source`: `orchestrator` / `command` when a turn ran `/devteam:orchestrate`) and one `agent`/`review`/`builtin` node per span (status, model, duration, tokens, `last_output`, task text, worktree, PR, todos); every node carries `session_id`, `record_id` (the board record its `task_key` belongs to) and `spawn_id`, and the main node's status is `running`, `idle` or `completed`, `edges` the `spawn` links (sorted by id; the other arrays by `(started_at\|at, id)`). A session with no trace shows its board agents flat under `main` and adds the notice `no_trace:<sid>`; a trace the tree cannot be built from does the same with `bad_trace:<sid>`; `truncated` is true when `MAX_SPANS` / `MAX_TASKS` cut it. `--since` (a finite epoch ≥ 0) drops ended sessions idle before it, without loading their traces. Exit non-zero when the project is not bound |
| `devteam backlog status [<scope>] [--path <dir>] [--json] [--provider <name>]` | Progress of every sprint, read-only. The text form groups sprints by scope, scopes with open work first, and orders rows by sprint number. Each row shows a status icon, the tasks, and one period column. The heading lists the icons in use as a legend, with totals. It shows every open sprint and the 10 most recent done ones, then the dependencies of each open sprint and a parallel recommendation. `N` is the number in the sprint's own file name, never a display position, so a gap means a deleted file. A sprint is suggested only when its predecessors are done in the main checkout, whatever branch it is on, it has a task left, and it is compatible with the sprints already running. Sets are computed per scope. A sprint done only in a worktree also holds a ready sprint that has a declared `Conflicts with` with it, in any scope, until it is merged; a missing mutual `Runs with` does not hold there. When a pending sprint is listed and the main checkout is not on the base branch (`worktree_base_branch`, else auto-detected), one line near the top names the checked-out branch or a detached HEAD. When a sprint of another scope is running, a line next to the suggestion names it and says that compatibility between scopes is not checked. `--provider` takes `claude` (default), `opencode` or `codex` and only changes how the suggested command is written in the text. `--json` is unchanged: it still lists all sprints, open first. The dependency data is in the text only; `backlog graph --json` has the raw graph. Each sprint entry carries `sprint` (file stem, usable with `backlog ready/claim/release`), `label` (short name), `state` (`in_progress`\|`pending`\|`done`), `status` (index label), and `counts` `{total, done, in_progress, ready, blocked, remaining}` where `remaining = total - done`, `ready` and `blocked` count only the not-done tasks, and `in_progress` includes claimed tasks. `totals` is `{sprints, in_progress, pending, done}`. The JSON is `{sprints, totals}`. An empty `<scope>` match returns the normal shape with no sprints. Never writes ([ADR-0044](../docs/development/adrs/0044-the-sprint-backlog-is-read-as-a-graph-by-the-cli-with-machine-local-expiring-claims-and-a-post-compaction-prime.md)) |
| `devteam backlog graph [<scope>] [--path <dir>] [--json]` | Read-only sprint dependency graph, conflict constraints, legacy diagnostics and structural frontier. `revision` tracks source changes; `approval_revision` excludes runtime status and timestamps. Each node carries `session_title`, the title for the sprint's fork: `Sprint <n>: <name>`, at most 59 characters, the name taken from the file's first level-1 heading, else the sprint index theme, else the scope; `null` when the file name gives no sprint number. Structural readiness is not proof of integration. See [sprint orchestration contract](../docs/specs/sprint-orchestration-contract.md). |
| `devteam backlog ready [<sprint>] [--path <dir>]` | The sprint backlog as a graph ([ADR-0044](../docs/development/adrs/0044-the-sprint-backlog-is-read-as-a-graph-by-the-cli-with-machine-local-expiring-claims-and-a-post-compaction-prime.md)): per sprint file, each task's derived `state` (`ready`, `in_progress`, `claimed`, `blocked`, `done`) with `blocked_by`, `external_note` and its live `claim`, plus `ready`, `blocked`, `computed_waves` (dependency layers), `unlayered` (tasks no layer can hold: in or behind a cycle, or held by an open dependency outside the sprint) and `in_cycle`. `<sprint>` is a file stem or a path under `docs/backlog/sprints/`; without it, every sprint with work left. Never writes a sprint file |
| `devteam backlog lint [<sprint>] [--path <dir>]` | `{findings, problems}`: a cycle, a dependency no sprint defines or in a wave that is not earlier, a `Wave` outside the plan table or with no plan table at all, a duplicate task id or `Worktree branch` (ERROR); a missing `Wave` or unreadable `Status` (WARN). Exit 1 when any ERROR |
| `devteam design slice <TASK-NNN> [--path <dir>]` | A gated task's design slice, derived on demand and never stored ([ADR-0117](../docs/development/adrs/0117-gated-design-artifacts-have-one-pinned-prototype-version-per-feature-stable.md); parsers in `scripts/lib/design_flows.py`, shared with `spec-lint`). `{task, sprint, applicable, reason, spec, flow, pin, screens, gaps, problems}`: each `screens[]` entry is `{id, name, flow, pin, section: {heading, start, end}, states: [{state, png, png_exists, status, prototype_url}], components}` (`section` lines are the flow file's; `prototype_url` is `design-prototypes/<pin>/<file>?screen=<screen>&state=<state>`, `null` when the flow names no existing file under the pin), `gaps` the open `G<n>` of the `design-map` doc touching the listed screens. A project not on the gated layout, a task with no `**Screens**:` field (`reason: no_screens_field`) or `none — <reason>` (`screens_none`, plus `none_reason`) answers `applicable: false`, exit 0; an unknown or malformed task id is exit 2 (`details.reason: unknown_task`); `problems` (a missing flow or pin, a pin folder that is not there, a listed screen the flow does not define, a malformed screen ID) is exit 1. An open gap is listed, not a problem. Classified read-only for `compat`, gated by the account check like `backlog lint`. Never writes |
| `devteam backlog claim <sprint> <TASK>… [--owner <token>] [--ttl S] [--take-over] [--path <dir>]` | Claims tasks for one orchestrator, all or none, under a lock, in the machine-local `backlog-claims.json` keyed to the main checkout. Without `--owner` mints one (`own-<hex>`) and returns it in `{sprint, owner, claimed, taken_over}`. Another owner's live claim is exit 4 with `details.claims` (each carrying an `owner_hint`, never the full token), unless `--take-over`. A claims file this release cannot read is refused (exit 3) and left untouched. Default TTL 4 h; needs a bound project |
| `devteam backlog release <sprint> [<TASK>…] --owner <token> [--path <dir>]` | Marks the owner's live claims released (all of the sprint's when no task is named); `{sprint, owner, released}`. Released claims are kept, oldest dropped past 200 |
| `devteam backlog prime [--path <dir>]` | **Hook-facing.** `{active, sprints, claims}`; the text form is the `[DEVTEAM:ACTIVE_WORK]` block `scripts/hooks/backlog-prime.sh` prints after a compaction or resume, empty when no sprint is in progress. Exempt from the account gate |
| `devteam workflow list [--kind project\|tool]` | Every workflow (`scripts/lib/devteam/workflows/<name>.json`) with its steps (`id`, `title`, `approx_minutes` as minutes or `null`, `kind`: `builtin`, `command` or `approval`), inputs (`key`, `label`, `min`, `extensions`) and intake options (`key`, `label`, `default`, `choices: [{value, label}]`) (ADR-0073, ADR-0086). Read-only. `extensions` holds only what this machine can read: legacy `.doc` is listed on macOS alone, where its converter exists. `--kind tool` lists the standalone tools (`kind: tool`, ADR-0092); the default, `--kind project`, lists project workflows only. Every entry carries `kind`. A definition that cannot be loaded is left out of `workflows` and reported in an additive `problems: [{name, message}]` array (present only when non-empty; also a stderr warning), so one broken file never hides the others; with a problem the command exits 1 with `ok: false` and the whole payload (the house rule for a non-empty `problems`), and a definition that is not UTF-8 or has a wrongly typed field is a problem too. The response also carries `features: string[]` (the same for every `--kind`): `history`, `outputs`, `run-ref`, `label`, `origin`, `stop-cause`, which a client reads to know what this CLI offers (a missing key reads as `[]`, ADR-0094). |
| `devteam workflow preflight <name> (--path <dir> \| --standalone) [--provider p] [--repo owner/name] [--visibility private\|public] [--mode link\|auto\|copy\|vendored] [--input key=path …] [--option key=value …]` | `{ready, checks: [{id, ok, message, fix, reason?}]}`: `reason` on a failed check is `unbound`, `provider-unbound` or `no-git` (a bound project outside a git work tree); folder, inputs, intake options, provider headless capability, provider sign-in, git, git identity, GitHub connection, repository name. Writes nothing. Check ids: `folder`, `input:<key>`, `options` (present when the workflow declares options or some were given: an unknown key or a value outside the option's choices fails it), `provider`, `provider-auth`, `core`, `repository`, `visibility`, `git`, `git-identity`, `github`. `core` reads the core the project is or will be bound to (its pin when it has one, else the active version): each command the workflow runs must exist there with its `## Unattended run` section, since a session loads commands from that core and not from the code running the workflow; it carries `command: "devteam update"` when it fails. `provider` (a Codex run on Windows) carries a note that the sandbox needs a one-time administrator setup with its command; the setup is checked at the first Codex step, not here, because the app ends a CLI read after 20 s. `provider` and `provider-auth` resolve the tool without the project folder's PATH entries, as the run does. `provider-auth` runs the tool's own status command from the launch map (`signin` in `headless-run.json`), bounded for the whole process tree, and also carries `command`, the sign-in command, or `null`; `fix` may hold several lines. A status that cannot be read passes with a note. A client may place a check by its id but must show a failed one it does not know. For a `kind: tool` workflow (ADR-0092), `--standalone` runs the `workspace` check and the inputs, options, provider and core checks; `--path` runs `folder`, `idle`, `provider-bound` and `git` for a bound project. `--repo`, `--visibility` and `--mode` are refused with a tool. Writes nothing in either destination |
| `devteam workflow run <name> (--path <dir> \| --standalone) --provider p [--repo owner/name] [--visibility …] [--mode …] [--input key=path …] [--option key=value …] [--label text] [--resume]` | Runs the steps and streams JSON Lines (`run`, `step`, `substep`, `finding`, `activity`, `approval`, `end`). An `approval` line carries `choices: [{id, label, thesis}]`, validated from the file an earlier step wrote, and an optional `preview: {step, key}` naming the artifact to open, and the run then ends `needs-input` at that step (ADR-0086). `--option` values are recorded on a new run; a resumed run keeps its own and a warn `activity` says so when others were given. An `activity` line says what was done (a shell command's description, a path, an agent and its task) and may carry `detail`, the command or full path behind it, redacted and capped; it never carries a file's content (a command is shown only up to the line that opens a here-document), a prompt or a tool's output. Closing stdin terminates the provider child, marks the step `interrupted` and ends with reason `stdin-closed`. `--resume` continues at the first step that is not `done`, and first emits a `step` line with the stored status, times and message of each step already `done`, so a client that rebuilds its view from the `run` line keeps their times. Before and after every step, whatever its outcome, and when the run ends, the engine clears the project's `.devteam-tmp/` (`workflow.clear_scratch`; where a command keeps its working files per `interaction-patterns` § Unattended Run; `/.devteam-tmp/` is git-ignored by `bind`): the path must be inside the project, a symlink or junction there is removed itself (`paths.remove_link`), a folder git tracks anything in is left alone, and a warn `activity` says when it could not clear or left it alone (ADR-0073, amended 2026-12-03). The built-in `project` step runs its sub-steps in order (folder, git, bind, configure, health-check, repository, commit, push): `configure` writes the instruction blocks create-if-absent from the definition's `setup.routing` (ADR-0093), and health-check stamps `last_health_check`. Exit 1 when the run ends `failed` or `needs-input`. The record is `workflow-run.json` (machine-local). The command line must start with `workflow run`: a global option placed first (`devteam --json workflow run`) is refused, because the provider ask rules of ADR-0032 match that prefix. Stdin is watched only when it is a pipe, a socket or a terminal; with `/dev/null` or no stdin the run goes to its end. A tool (`kind: tool`, ADR-0092) takes `--standalone` or `--path` and no `--repo`; `--standalone` creates a new run folder under `tool-outputs/`, and the `run` line adds `kind: "tool"`, `destination` (`project` or `standalone`) and `path`. `--resume` takes the run folder as `--path`. The `end` line of a tool run carries `written` `--label TEXT` (1-80 characters, no control character; `DEVTEAM_RUN_LABEL` when absent, an invalid one ignored with a warn `activity`) names the run; `DEVTEAM_RUN_ORIGIN=app` marks a run the app started (both are removed from the provider child's environment). The default label is `<title> · <basename of the first --input, else of the run folder>`; a resume keeps the stored label. The `run` line gains `label` and `origin`. While a run streams, a stdin line `cancel` or `app-quit` sets the stop cause (last valid wins; closing stdin still stops the run) and the `end` line gains `stop_cause` (`cancel`, `app-quit` or `null`). Every `end` writes the kept record `workflow-runs/<run_id>.json` and then an `end` line in `run-history.jsonl`; the `start` line is written after the `run` line (ADR-0094).  A failure the repair can address carries `"repair": "store-access"` (additive). |
| `devteam workflow clarify <name> (--path <dir> \| --standalone) --provider p [--input key=path …] [--option key=value …] [--answers-file <json>]` | Streams JSON Lines (`clarify-start`, `activity`, `clarify-end`) for a tool's pre-run check: a read-only session per checked step, up to three rounds (ADR-0120). Writes nothing in the project: no project run lock, the project is never the working directory, and the check works in a throwaway folder outside the run folders. Preflight checks: `input:<key>`, `options`, `provider`, `provider-auth`, `core`, `scratch`, and `workspace` with `--standalone`. Asks on every provider in the canonical form (ADR-0032). Stops when stdin closes  A failure the repair can address carries `"repair": "store-access"` (additive). |
| `devteam workflow run <name> (--path <dir> \| --standalone) … --answers-file <json>` | Validates the answers file again (ADR-0120): writes `client-inputs/pre-run-answers/answers.md` in the run folder, expands the `{answers}` placeholder, and records `clarification` in the run record and `clarified_questions` (a count only) in the history. Without the flag nothing is written and the run starts as before |
| `devteam workflow answer <step> --choice <id> [--notes <text>] [--path <dir>]` | `{step, choice, label}`. Records the user's answer to an approval step the run stopped at (`needs-input`, with `choices` in the step's record entry); `--resume` then writes the step's record file and continues. Refused while a run of the project is live, inside a session a workflow started (`DEVTEAM_UNATTENDED_RUN=1`), when the step is not an approval step waiting for an answer, when the choice is not one of its choices, or when the notes pass 2000 characters or hold a control or format character other than a newline or tab. The answer keeps a digest of the choices it was given: a resume that finds the choices file changed drops it and asks again. Must be written as `devteam workflow answer …`: every provider has an ask rule on that prefix (ADR-0032, ADR-0086), so an agent never approves for the user |
| `devteam workflow status [--path <dir>] [--workflow <name>] [--run <run_id>]` | `{run}`: the stored run record (it gains `environment`: `devteam_cli`, `devteam_core`, `os`, `provider_version`; kept `activity`, `substep` and `finding` events carry `at`, and a failed shell command's `activity` carries `exit_code`; ADR-0073 § 2 and § 3) without the engine's own bookkeeping fields (`workflow.INTERNAL_RECORD_KEYS`), or `{"run": null}`. It carries `options` (the resolved intake options), `answers` (per approval step: `choice`, `label`, `thesis`, `notes`, `answered_at`), `resumable` (`workflow.resumable()`: whether `run --resume` continues it, ADR-0086 § 4), per step the `events` it reported (`activity`, `substep`, `finding`, without `step`) and, on an approval step's entry, `choices`. `--workflow <tool>` reads `tool-runs/<tool>.json` instead of `workflow-run.json` (ADR-0092). Read-only `--run <run_id>` reads the kept record of that finished run instead (exit 1, `details.reason: no_such_run` when there is none; exit 2 for a malformed id). The record carries `label`, `origin` and `stop_cause` (a record written earlier has none: `null`, `cli`, `null`). |
| `devteam workflow status --all` | `{runs: [{project_id, path, workflow, run_id, status, resumable, steps_done, steps_total, started_at, finished_at}]}`: one row per registered project that holds a run record; a folder that is gone is skipped. Read-only |
| `devteam workflow artifact <step> [--path <dir>] [--workflow <name>] [--run <run_id>]` | The documents a step produced, resolved through `doc-layouts.json`: path, kind and, for text under 256 KB, content. A directory artifact also lists its `files` (`name`, `path`, `kind`, `size`; up to 200, then `truncated`). An artifact with `show: false` is verified but not returned; one with `inline: false` is returned with `content: null`. Read-only `--run <run_id>` resolves the step of that finished run's kept record, as `status --run`. |
| `devteam workflow history [--path <dir>] [--workflow <name> …] [--kind project\|tool] [--project <id> …] [--no-project] [--status <s> …] [--since <epoch>] [--until <epoch>] [--query <text>] [--limit <n>] [--cursor <token>]` | `{runs: [Entry], next_cursor, total, facets: {projects: [{project_id, path}], standalone}}`: every run on this machine from `run-history.jsonl`, newest first (`started_at` then `run_id`, descending), every filter applied before paging. `--status` is `running`, `completed`, `failed`, `cancelled` (an interrupted run whose stop cause is `cancel`), `interrupted` or `needs-input`; `--project` and `--no-project` combine as either-match; `--query` is a case-insensitive substring of the label; `--limit` 1-200 (default 50). An `Entry` carries the identity, `label`, `origin`, `started_at`, `finished_at`, `status`, `failed_step`, `waiting_on` (`approval`, `decision` or `null`), `stop_cause`, `written_count`, `resumable`, `folder_exists` and `workspace`. A `start` with no later `end` is `running` while the run lock is held, else `interrupted`. Exit 2 with `details.reason` `invalid_status`, `invalid_limit`, `invalid_query`, `invalid_period`, `invalid_cursor` or `no_such_path`; a missing index is an empty result (ADR-0094). Read-only |
| `devteam workflow outputs --path <dir>` | `{groups: [{workflow, kind, title, run_id, finished_at, items: [{step, key, title, path, type, kind, exists}]}], count}`: what the live records of a bound project say its runs left, one item per `written` path of a tool and per shown artifact of each done step of the project's workflow. Exit 2 (`details.reason: not_a_project`) for a run folder or a folder that is not bound. Read-only (ADR-0094) |
| `devteam workflow export <step> --to <file> [--key k] [--file name] [--overwrite] [--path <dir>] [--workflow <name>]` | Writes a zip of a directory artifact (the folder name on top inside), or with `--file` one file of it, to the absolute `--to`, outside the project and the store (both refused, compared by device and inode). Reads by descriptor without following links; only regular single-link files with a safe name and an extension and size the step could commit (its `commit` limits, else a default allow-list); fixed zip modes and dates. Atomic write, existing file refused without `--overwrite`. Caps: 200 MB, 2000 files. `{step, key, to, files, bytes, archive, skipped}`, `bytes` being the uncompressed total of the exported files. Writes only `--to`. Each file passes the secret scan again and an SVG must be a plain drawing (no script, event handler or outside reference); a file that fails is left out of the zip and counted in `skipped`, and without the scanner nothing is exported. The secret scan is one gitleaks run over private copies of everything chosen, before anything is written; a scan that does not run, takes longer than 120 seconds or cannot be matched to a file exports nothing and says the scan could not complete (exit 3). Each export to `--to` first removes its own `.devteam-export-<16 hex>` files older than a day from that folder (`--written` too), and every scan does the same for `.secret-scan/snapshot-*`. |
| `devteam workflow export --written (--to <file.zip> \| --to-dir <dir>) [--overwrite] --path <dir> --workflow <tool>` | Exports the results of a standalone tool run (ADR-0092): exactly the record's `written` list, each path resolved and required to stay inside the run folder. `--to` writes one zip; `--to-dir` creates `<to-dir>/<tool>-<run folder name>/` with an exclusive `mkdir` and never replaces anything, so `--overwrite` does not apply to it. Each file passes the same checks as `export <step>`; a file that fails is counted in `skipped`. Both destinations are refused inside the run folder and inside the store. `--written` with a project workflow → exit 2. Answer `{to, files, bytes, archive, skipped}`, `archive` false for `--to-dir` |
| `devteam sprint-run <action> [--path <dir>] [--json]` | Machine-local native sprint scheduler: bounded manifest and parent consent, verified child admission, exact-head quality and local integration, recovery and cancellation. Mutations consume matching hook claims; arguments never confer session authority. Agent procedure: [CLI protocol](../skills/shared/sprint-orchestration/references/cli-protocol.md); public shapes and refusal semantics: [contract](../docs/specs/sprint-orchestration-contract.md). |
| `devteam autopilot arm [--project-root <dir>] [--provider auto]` | **Hook-only.** Reads a hook payload on stdin and writes an arming for the session when the user's own prompt starts with an activation command (`/devteam:autopilot review`, `stop`, `status` and a bare `/devteam:autopilot` are not) or the option they chose is one of the exact `Autopilot…` labels of `skills/shared/autopilot/SKILL.md` § When It Applies. A typed arming records no authorizations; the push labels record `push` and `draft-pr`; a later answer replaces the session's arming, and an answer other than an `Autopilot…` label to a question that offered one removes it. Writes none for `--attended`, a workflow run or any other source (ADR-0089). Like every hook-only verb below, the autopilot guard refuses the agent its execution (best-effort, ADR-0089 § 4) |
| `devteam autopilot pause [--project-root <dir>] [--provider auto]` | **Hook-only.** The user typed, so the session's active run becomes `paused-by-user`; a continuation or activation prompt does not pause |
| `devteam autopilot defer --from-hook [--project-root <dir>]` | **Hook-only.** Reads a refused question or a denied permission prompt on stdin and logs it as a decisions entry with `class: null`; prints the `D-nnn` id the denial message carries |
| `devteam autopilot stop-check [--project-root <dir>]` | **Hook-only.** Whether a `Stop` becomes a continue; ends the run on expiry, budget or its caps and queues the finished notification; a run it ends is blocked once for the closing turn, except a run of an orchestration. A run with a `parent_run_id` that ends before its deadline (`stalled`) is fenced and gets no closing turn; one that ends at its deadline gets a turn for its report only |
| `devteam autopilot prime [--project-root <dir>]` | **Hook-facing.** At most five lines that re-prime a session after compaction or resume, for the run of the payload's session (`{active, lines, run_id}`); silent without one. Called by `autopilot-prime.sh` |
| `devteam autopilot start --path <worktree> --plan <file> --command <name> [--branch <b> --worktree <path>]… [--until HH:MM \| --for <hours>] [--allow push\|draft-pr] [--step <title>…]` | Agent form, after the attended pre-flight: starts the run for the armed session. `start` must name the run's worktree, with an absolute `--path` (recommended) or from that directory as the session's cwd; the guard resolves a relative `--path` against the payload cwd and refuses a repeated one, one outside the project, a `cd`, `pushd` or `env -C` in the same call, and a shell line that is not one plain command with literal arguments (a `$` or a backtick, `;`, `&&`, `||`, a pipe, a newline, a subshell, the call inside `bash -c` or `eval`, or a wrapper such as `env -iC dir` or `sudo -D dir` ahead of `devteam`); run the call as one plain command, with literal arguments and an absolute `--path`. Takes the arming whose fresh claim (60 s) names the checkout top of `--path`; every attempt clears that claim first, so a refused `start` needs a new call, which the guard stamps again. Before choosing, it ends every run past `started_at + hard_max_hours` as `expired` (emitting `autopilot.finished`), so a dead run does not hold its branch: the PreToolUse guard stamps `claim: {ts, path}` on the arming of the session whose own shell call runs `start` (`autopilot.claim_start`; a sub-agent's or a session-less `start` is denied), so no `--session` is needed. Refuses with no arming (`not_armed`; it lists in `details.unrouted` each Claude or Codex hook config, in the target or the main checkout, whose `PostToolUse` matcher leaves the question tool out, as `{provider, file, tool, checkout}`, with a `devteam sync` hint), no matching claim even when one arming exists (`not_claimed`), two fresh claims for one checkout (`ambiguous_arming`), an `--allow` the consumed arming does not record (`authorization_not_granted`), the base branch, a dirty tree, and `run_active` only when a live run already holds one of its branches or worktrees (every `--branch` pair of a multi-sprint run is checked); several runs can be live, one per branch and worktree. `--json`: `{run, run_id}`. Repeatable `--branch`/`--worktree` pairs name the run branches, the first being the primary (a multi-sprint run passes one per sprint); for each it records the remote name (one `git remote` lists, else `origin`), its push URL (credentials stripped), the repository slug and a hash of its delivery config (`remote.`, `url.`, `include`, `core.sshCommand`/`askPass`/`gitProxy`, `credential.`, `protocol.`), and for the run the absolute `gh` path. Budget defaults to 12 h, at most 24 h |
| `devteam autopilot resume [--run <id>] [--until … \| --for …]` | Resumes a run the user paused; needs a fresh arming of the run's own session (the typed `/devteam:autopilot resume` or the chosen `Autopilot — resume it`). The run keeps the authorizations it started with |
| `devteam autopilot status [--run <id>]` | `{run, runs}`: `runs` is every live run, newest first; `run` the one `--run` or the worktree at `--path` names, else the newest live one, else `null`. Like `start`, it first ends runs past their hard maximum as `expired` |
| `devteam autopilot defer --kind <kind> [--class A\|B\|C] [--question …] [--taken …] [--confidence …] [--reversibility …] [--step …] [--blocks …]` | Agent form: logs a would-be interruption and returns its `D-nnn` id |
| `devteam autopilot note <D-id> [same fields as defer]` | Enriches a hook-captured entry of the current run |
| `devteam autopilot step <step> --status pending\|running\|done\|parked\|failed [--commit <sha>…]` | Sets a plan step's status and records its commits |
| `devteam autopilot park <step> --entry <D-id> [--blocks <step>…]` | Parks a step and its dependents on a logged entry |
| `devteam autopilot end [--run <id>] [--reason done\|blocked\|budget-exhausted\|stalled\|stopped\|expired]` | Ends the run and queues `autopilot.finished` |
| *Run resolution* | Every agent verb (`status`, `report`, `end`, `wait`, `step`, `defer`, `note`, `park`, `push`, `merge`, `draft-pr`, `resume`) takes `--run <id>`; without it the run is the one whose branch records include the worktree at `--path` (else the current directory), else the only live run, else the call is refused `ambiguous_run` with `details.runs` (id, branch, status). A run past `started_at + hard_max_hours` is never resolved, and `push`, `merge` and `draft-pr` refuse it. The guard refuses a call that repeats `--run` or `--path`, names a `--run` that is not a live run of this project, puts a `cd`, `pushd` or `env -C` before the verb on the same line, passes a `--path` outside the project, or runs a run-owned verb or `start` in a shell line that is not one plain command with literal arguments (a `$` or a backtick, `;`, `&&`, `||`, a pipe, a newline, a subshell, the call inside `bash -c` or `eval`, or a wrapper such as `env -iC dir` or `sudo -D dir` ahead of `devteam`); run the call as one plain command, with literal arguments and an absolute `--path`. Hooks resolve by the payload's session id (opencode `parent_id` included), else by its cwd inside a run's worktree, else the only live run, else do nothing. The guard refuses `wait`, `end`, `step`, `defer`, `note`, `park`, `push`, `merge`, `draft-pr` and `delegate` on another session's active run, from a sub-agent and from a payload with no session id. `autopilot.finished` carries `run_id` and `branch` (also in its message text) |
| `devteam autopilot surfaces` | `{surfaces: [{surface, provider, supported, enabled, reason}]}`: where forked sprint runs are enabled (ADR-0135). Read-only. Every surface ships disabled; only the constant in `autopilot_delegation.py` changes it. Gated by the account gate |
| `devteam autopilot delegate --branch <b> --sprint <id> --surface <name> [--run <id>]` | Agent form, the parent run's own main session only (guard claim): a one-use, 10-minute grant for one run branch. `{run_id, delegation_id, token, marker, sprint, branch, worktree, head, surface, expires_at}`; `marker` is the required first line of the fork's brief, and the token is shown only here. Exempt from the account gate (ADR-0135 point 11); the child's `start` is not. Refuses `unknown_surface`, `surface_unsupported`, `surface_disabled`, `surface_mismatch`, `not_claimed`, `child_run`, `not_run_branch`, `base_branch`, `dirty_tree`, `git_failed`, `child_live`, `delegation_limit`. The redeemed child's `start` also refuses `parent_inactive`, `delegation_invalid`, `delegation_mismatch` and `delegation_head_moved` |
| `devteam autopilot delegate --revoke <delegation-id> [--run <id>]` | Same caller rules as `delegate`; takes none of `--branch`, `--sprint`, `--surface` and no surface gate, is exempt from the account gate, and works while the run is `paused-by-user`. Ends that one running child (`stopped`, commits kept) or revokes that unused grant. `{run_id, delegation_id, state, branch, head_end}`. Refuses `not_claimed`, `child_run`, `no_such_delegation`, `delegation_not_live` |
| `devteam autopilot children [--run <id>] [--wait] [--timeout <s>]` | `{run_id, run_status, children: [{delegation_id, sprint, branch, worktree, surface, provider, state, created_at, expires_at, head_start, head_end, child_session_id, child_run_id, run_status, result, detail, steps: {total, settled}, decisions, parked}], changed, timed_out}`; `state` is `issued`, `redeemed`, `started`, `ended`, `revoked` or `expired`. Without `--run` it reads the newest run with grants, a live one before an ended one. `--wait` blocks until a child changes or `--timeout` (default 540, at most 3600) passes; it compares with what the call first read, so a change from before the call does not wake it: read the `children` rows, not only `changed`. A child past its deadline is ended and recorded by this call. Exempt from the account gate. `status` and `report` carry the same rows as `children` for a run that delegated. The parent's `merge`, `push` and `draft-pr` refuse `child_live` and `delegated_head_moved`; `merge` in a run that delegated also refuses `source_not_branch` (only an exact local branch name); a child's `merge` refuses `child_run`. An ended child run leaves its session fenced until the user types there or the run's deadline passes (ADR-0135 point 9) |
| `devteam autopilot push [--branch <b>]` | Agent form, needs the run's `push` authorization: pushes one run branch (default the primary) to its recorded remote with an explicit refspec, hooks disabled (`core.hooksPath=/dev/null`, `--no-verify`), the stock `--receive-pack`, no tags and no system config; never to the base branch, never forced. `{pushed: {remote, branch, refspec, head, push_url}, entry}`. Refuses `remote_changed` when the recorded remote, push URL or slug changed and `config_changed` when the delivery config hash changed. During a run the guard denies every other shell command that mentions a push |
| `devteam autopilot merge <source-branch> [--branch <b>]` | Agent form: merges `<source-branch>` into a run branch, checked out at `--path` (a sprint's task branches into its integration branch), with hooks disabled (`core.hooksPath=/dev/null`, `--no-verify`); never into the base branch, never pushes; with two or more run branches it needs `--branch` or a `--path` on one (`not_run_branch`). `{merged: {source, into, head}, entry}`. Refuses `dirty_tree`; a conflict is `merge_conflict` with `details.files` (the unmerged files, collected before `--abort`); any other failure `git_failed` |
| `devteam autopilot draft-pr [--branch <b>]` | Agent form, needs the run's `draft-pr` authorization: runs the recorded `gh` with `--repo <slug>` and without `GH_REPO`/`GH_HOST`, `gh pr create --draft` for one run branch; never marks it ready, never merges. `{pr: {url, head, base, draft: true, repo}, entry}`; refuses `remote_changed` and `config_changed` like `push`. A wrapper refusal exits 3 with `details.reason`: `no_active_run`, `ambiguous_run`, `expired`, `authorization_not_granted`, `base_branch`, `not_run_branch`, `merge_conflict`, `dirty_tree`, `git_failed`, `gh_missing`, `gh_failed`, `remote_changed`, `no_remote` or `config_changed` |
| `devteam autopilot wait [--run <id>] [--session <id>]` | Agent form: right before a turn ends while a spawned agent or a wakeup is pending, records a one-shot waiting signal (`counters.wait_requested_at`) on the active run; the next Stop within 300 s ends instead of continuing, counts a waiting stop and consumes it. Refuses a missing or paused run and, with `--session`, another session's run; the PreToolUse guard refuses it to another session and to a sub-agent |
| `devteam autopilot report [<run> \| --run <id>]` | The morning report of a run as Markdown (`--json`: the summary). Read-only |
| `devteam autopilot list` · `show <run>` | The project's runs, newest first; one run with its decisions. Read-only |
| `devteam autopilot resolve <run> <D-id> --status accepted\|changed\|reverted\|later [--resolution …]` | Records the reviewer's verdict on one decision (`/devteam:autopilot review`). Machine-local record, written under the run's lock |
| `devteam tasks list [--project <id>…] [--since <epoch>] [--stale-after S] [--ended-after S]` | The task board: every bound project with ≥ 1 task, sessions, tasks and derived state; see § Task board below |
| `devteam tasks watch [same filters] [--interval <s>]` | Stream `snapshot` events per changed project, then `ready`, `heartbeat`, `end`. `--json` is JSON Lines |
| `devteam detect [--path <dir>]` | Detect the machine (git, Python, installed providers), the project's stack and primary provider, and suggest a project type (`new`, `unfinished`, `maintenance`). Each installed provider carries `usable` — whether its binary answered `--version`; a broken install stays listed but is never `suggested`. Each `providers.installed[]` entry also carries `reason` (`null`, `unsupported-launcher`, `not-started`, `timeout` or `failed`: why `usable` is false, from `provider_binary.resolve` and the probe), `headless` (bool: whether `workflow run` can use this provider on this system) and `headless_why` (`null`, `does-not-start`, `sandbox-unavailable`, `no-bounded-shell` or `unsupported`, closed codes the app translates), `headless_note` (`null` or `sandbox-setup`) and `headless_note_command` (`null` or the command a person runs once; set only when `headless` is true and the platform needs that setup, today Codex on Windows; it does not say whether the setup was done). All five are additive (ADR-0014). `doctor --machine` judges providers by the same rule (`detect.probe`). ADR-0030: detection lives in the CLI, the app only displays it. Report is JSON-native (always structured for scripting) |
| `devteam start [--path <dir>] [--provider claude\|opencode\|codex] [--type new\|unfinished\|maintenance]` | Set up the first project and launch a read-only first task (`audit` or `review`). Calls `detect` internally and applies the flag overrides; without `--provider` it sets up every provider the project already uses that starts, else detect's `suggested` (only ever a tool that starts), else the project's own providers or the default — the app preselects the first of that order — and says so when no installed tool starts. Then suggests the task via the provider's permission mode (read-only enforcement). The first-run order is fixed: CLI → sign-in → prerequisites → project → first task. ADR-0030 § Decision |
| `devteam doctor [path] [--reassign-identity] / --machine` | **Without flag:** diagnose store and bind; reconcile a moved project; report a stale layout, a v2 tree left behind by a bind, and machine-local bind artifacts git still tracks (`bind.MACHINE_LOCAL_KINDS` — `settings` is exempt, it is the project's own file). Hook wiring drift is a `hooks` WARN on every bound provider, `vendored` mode included: a Claude matcher that differs from `hooks.MATCHERS`, either `previous` (sync rewrites it) or `custom` (sync keeps it; one that routes every tool is not reported), a Codex managed matcher that differs from the resolved version's `codex_hooks_merge.MATCHERS`, and an opencode plugin copy whose bytes differ from the resolved version's; it also warns (category `plugins`, one finding for every bound provider, no new JSON key) when an enabled plugin's required binary is missing, with the install command of ADR-0106 or the way to disable it. The same allowlist decides what `bind` writes into `.git/info/exclude`, so `.claude/settings.json` is never hidden from `git add`. **With `--machine`:** check git, Python and installed providers instead; each finding carries `fix` (remediation command) and `auto_fixable` (whether the CLI can run it without user input). The desktop app offers a "Fix" button only for auto-fixable findings. ADR-0030 § Consequences |
| `devteam machine adopt <id>` | Point this machine's `machine-id` record at an existing `data/machines/<id>` subtree (a lowercase UUID, as `doctor` lists), for the case where a host-name spelling change re-issued the id and left the registry, session and secrets under the earlier one. The replaced id goes into the record's `previous` list; nothing under `machines/` is deleted, moved or rewritten. Already current: exit 0, `changed: false`, nothing written; unknown id: exit 3. Not account-gated. `--json`: `machine_id`, `previous_machine_id`, `changed`, `machine_dir`, `projects`, `session` |
| `devteam machine merge <id> [--apply]` | Copy the projects another machine record set (`data/machines/<id>`) has and this one lacks: its registry entries and its `projects/<id>/` folders, except `credentials.local.json`, `qa-sessions/` and `audit.log`, which are never copied. **Dry run by default**; `--apply` writes, under the store lock. Never deletes, moves or overwrites: a record that exists on both sides is reported as a conflict and skipped. Also a conflict: a registry key or folder name that is not a project UUID, a `mode` outside `registry.VALID_MODES`, and an entry whose path is missing here or whose `.dev-team-agents/project.json` does not carry the same `project_id`. A recorded worktree that is not a linked worktree of the entry's repository is dropped from the copied entry (conflict kind `worktree`). A folder that cannot be copied is reported as a conflict and under `problems` (`{project_id, error, reason}`), its entry is skipped, the rest is saved and the command exits 1 with `ok: false`. Copied projects keep pointers into the old subtree until `devteam sync --all` runs. `doctor` warns about another record set only when it holds something this machine can recover (a project `merge` would copy, or a session when this machine has none) and suggests `adopt` or `merge` for it; other sets are counted on the OK line. `--json`: `machine_id`, `source_machine_id`, `source_is_earlier_identity` (the id is in this machine's `previous` list), `machine_dir`, `source_dir`, `applied`, `changed`, `entries`, `folders`, `conflicts`, `problems` |

## The `--json` contract

`--json` is accepted before or after the subcommand. stdout then carries exactly one JSON document
with an `ok` field; human text is suppressed and warnings stay on stderr. This is **public API**
defined in [ADR-0011](../docs/development/adrs/0011-two-distribution-channels-and-the-desktop-app-as-a-cli-client.md) —
the desktop app is a client of the CLI, so an output shape change is a breaking change. The contract
is swept across every subcommand by `tests/test_json_contract.py`, which discovers commands from the
real parser rather than a hardcoded list, ensuring new or changed commands are caught before release.

| Exit | Meaning |
|------|---------|
| 0 | success (`plugin run` with `ok: false` in JSON still exits 0) |
| 1 | findings — ran and reported a problem it did not fix; also a command whose stdout reader closed before the result was written (a change may already have been applied) |
| 2 | usage error (bad arguments, unknown subcommand, bad plugin name/action/config key/value, **a malformed client declaration** — see § The client write gate) |
| 3 | environment error (no store, no version, unreadable directory, missing plugin requirement, malformed settings file, **a store whose one-time layout migration a declared client may not perform**) |
| 4 | conflict (lock timeout, identity collision, refusing to overwrite, plugin action requires enabled but plugin is disabled, a declared client refused a mutating command — see § The client write gate) |

This table and the module docstring of `scripts/lib/devteam/errors.py` are two halves of one contract:
the docstring names the same declared-client cases on 2, 3 and 4, and the reasoning for each sits with
the function that raises it (`compat.refusal` for 4, `compat.migration_required` for 3). If you change
one, change the other in the same commit — and see ADR-0014 § 2, which makes *changing which exit code
an existing outcome uses* a `json_contract` obligation.

**Exception: `devteam notifications watch --json` is JSON Lines.** It runs until its stdin closes
(or SIGTERM) and writes one compact JSON document per line, each carrying `ok`: every unseen
`notification` already queued, then `ready`, then each new `notification`, a `heartbeat` every
30 s, and `end` (with `reason`: `stdin-closed`, `sigterm`, `interrupted`) last. No final document
follows. **A failure is a line too:** `{"event": "error", "ok": false, "error", "exit_code", …}` —
the usual error keys, compact, plus `event` — and the process exits with that code. That holds for a
failure before parsing ends (a bad `--interval`) as much as after, because an indented document there
reads as a protocol error and hides the exit code that explains it. `--interval` must be at least
0.01 s. It is excluded from the bulk contract sweep and pinned by `tests/test_notifications.py`
against a real stream instead.

**Exception: `devteam docker up --apply --stream --json` and `devteam docker down --stream --json` are JSON
Lines.** One `output` line per line Compose writes, then one `result` line carrying the command's usual
body plus `output_lines` and `output_dropped`; a failure before Compose starts is one
`{"event": "error", "ok": false, "error", "exit_code", …}` line, as above. Exit codes are those of the
run without `--stream`. Shapes and caps are in `docs/specs/docker-integration-contract.md` § `--stream`.

**`check` and `mine` `--json`.** `devteam check --json` returns `{ok, path, base, merge_base, base_resolved_from, changed_files, sources, findings, conflicts, leads, problems}`. Each finding carries `kind` (`conflict` or `lead`), `source`, `source_type`, `path`, `reason`, and `line` when it has one; `problems` repeats the `conflict` findings. `mine sessions --json` and `mine reviews --json` return `candidates` (plus `messages_by_provider` for sessions, and `prs_scanned`, `source` for reviews). `mine reviews` also returns `available: false` with a `reason` when no GitHub access exists. Candidates are a list the user decides on, never a write.

**Exception: `devteam cred get` refuses `--json`.** The value is written to stdout and nothing else, so wrapping it in a document would put a secret somewhere a client is likely to log. Use `devteam cred list --json` for the references instead.

## Task board

`devteam tasks` ([ADR-0018](../docs/development/adrs/0018-the-task-board-is-captured-by-hooks-into-a-machine-local-per-session-record.md),
spec `docs/specs/task-board.md`). Hooks capture each provider's todo tool (Claude `TodoWrite` /
`TaskCreate` / `TaskUpdate`, Codex `update_plan`, opencode `todowrite`) into one record per session,
`<state-dir>/task-board/<session-key>.json` — machine-local, one file per session so two sessions never
share a lock. `scripts/lib/devteam/tasks.py` owns it: normalizers (defensive, a payload it cannot read
is a no-op), the per-session lock and atomic write, and every derived field — session `status`,
task `column`, `stale`, `abandoned`, `durations` — which is computed on read and **never stored**.
Nothing deletes a record or a task: a task a replace-style call omits gets `removed_at` and stays.

- `record`, `mark`, `retitle`, `review-open` and `review-result` are **mutating** in `compat.MUTATING` but **hook-safe**: they swallow every
  error and exit 0 with `recorded: false` / `marked: false`, and refuse a session id containing a
  path separator.
- The **execution trace** (ADR-0041) lives beside the records, in `<state-dir>/task-board/trace/<session-key>.json`
  (plus `trace/aliases.json`, which routes an opencode child session or a Codex child thread to its top
  session). The board's listing reads only the top level of `task-board/`, so the trace never reaches it,
  and `tasks.py` never writes it: `scripts/lib/devteam/trace.py` owns it, and `scripts/lib/devteam/usage.py`
  is the single token parser, shared with `scripts/hooks/lib/agent-usage.sh`.
- `list` and `watch` are read-only. `watch` is JSON Lines like `notifications watch` (same stdin-EOF /
  SIGTERM / 30 s heartbeat lifecycle); because "stale" moves with the clock, it recomputes every
  project every 30 s and emits a `snapshot` only when the view differs from the last one sent.
- **PR/MR Created** is an optional fifth column. The `mark` subcommand returns `pr_marks` (one per PR/MR mark it fixed), and `tasks.py` owns the membership lifecycle: tasks completed since the previous PR's `fixed_at` are collected at `Stop` and fixed to this column. The record stores marks, merges and refs as parts, never URLs (`docs/specs/task-board.md` § Stored vs emitted). Emitted, all additive to the `--json` contract: `column: "pr_created"`, task `pr` (`{kind, number, url, state}` or null), task `refs` (`{system, key, url}`), session `prs` (`{kind, number, url, state, head}`), project `link_hosts`, `counts.pr_created`, `durations.pr_created`. PR/MR Created counts as finished work, so `session_done` fires while tasks wait there.
- **In Review** (fourth column) is inferred from *review windows* stored in the record
  (`reviews`, absent on older files). `review_triggers.py` decides what opens a window and reads the
  marker; `tasks.py` owns the window lifecycle (open/join, result, Stop scan, fix rule, re-review rule,
  reopen) and the derived `column: "in_review"`, task `review`, `counts.in_review`, project
  `with_findings` and `durations.in_review` — all additive to the `--json` contract. `session_done`
  requires every task in the Done column, so it waits for the review to resolve.
- **Agent spawns are tasks.** `record` also takes an agent call (Claude `Agent`/`Task`, Codex `spawn_agent`/`wait_agent`/`close_agent`,
  opencode `task`): a spawn is an `in_progress` task with `kind: "agent"` (text `<agent>: <description>`, id = the spawn's
  own id, owner = the spawning agent); its result completes it, Claude `PostToolUseFailure` cancels it with `failed: true`,
  a background launch stays open until its transcript hand-back at `Stop` (`tasks mark --state idle`), and a Codex
  `wait_agent` settles each agent id it reports, matched through the `agent_ref` the `spawn_agent` response gave. A result
  never starts a record. Built-ins (`review_triggers.BUILTIN_AGENTS`, one list keyed by provider) and review/QA agents are
  no tasks. `tasks mark --state idle` settles a foreground agent task left open as `cancelled` + `interrupted: true`, and a background hand-back's `<status>` of `failed`/`killed`/`error` fails the task. `became_all_done` for an agent's end is raised only at `Stop`, never with a `failed`/`interrupted` task visible. A task's `kind`, `failed`, `interrupted` and `worktree` (`{path, branch}` of the linked worktree it was started in, else null) are additive in `--json`; an agent task is hidden on read (columns, counts,
  `all_done`) when its owner also keeps `Step N:` plan tasks.
- `sessions_active` counts sessions whose status is not `ended` (active **or** idle).
- `tasks watch` is excluded from the bulk contract sweep and pinned by `tests/test_tasks.py`.

## Catalog

`devteam catalog` is a read-only browse surface for the framework's agents, skills, and commands
in the version the project is bound to.

**Three deliberate behaviors:**

1. **It reads from the bound version, never from the working tree.** If you stand in a project with a
   pin or a stale checkout, catalog shows what that pin resolves to. This is load-bearing for the desktop
   app, which must never report the harness in two different states depending on where the user was
   standing when they asked.
2. **It creates nothing, including not minting a machine identity.** Same discipline as `devteam path`
   and `devteam doctor` — read-only commands leave the store untouched.
3. **Malformed files are flagged, never fatal.** A skill with invalid YAML in the frontmatter is
   listed as `malformed` with its path, so the user can locate and fix it. A catalog that exits on
   one bad file is useless for finding the bad file.

**Subcommands:**

- `devteam catalog` — Summary: installed version, project identity, counts per kind, and malformed counts
- `devteam catalog agents|skills|commands` — Every entry of that kind, with name/tier/model/path/description
- `devteam catalog show <name>` — One entry's metadata plus body; resolves a bare name across all three kinds. When a name is ambiguous, lists the candidates instead

**Flags:**

- `--path <dir>` — Read from a different project (default: current one)
- `--json` — Output JSON with entries in their full structure

**Payload shapes (JSON output):**

- `devteam catalog`: `{version, project_id, counts: {agents, skills, commands}, malformed: {agents, skills, commands}}`
- `devteam catalog agents|skills|commands`: `{version, project_id, <kind>: [{name, tier, model, description, path, version}, …], count}`
- `devteam catalog show`: adds `kind` and `body` to the entry

## Global skills

`devteam skills` manages the skills each provider reads from the user's home — outside every
project and outside the store (ADR-0020). `scripts/lib/global-skill-roots.json` is the single map
of those directories; its unit is the physical **root**, each listing the providers that read it:

| Root | Directory | Read by | Install target for |
|------|-----------|---------|--------------------|
| `claude` | `~/.claude/skills` | claude, opencode | claude |
| `agents` | `~/.agents/skills` | codex, opencode | codex |
| `codex` | `~/.codex/skills` | codex | — (listed, never written; `--root codex` is refused) |
| `opencode` | `~/.config/opencode/skills` | opencode | opencode — used only when no other chosen root already covers opencode |

- `list [--provider claude|codex|opencode|all]` and `show <name> [--root <id>]` are read-only and
  create nothing. Dot-entries (Codex's `.system/`) are not skills; a folder without a valid
  `SKILL.md` is reported `malformed`, never fatal.
- `install --source <dir|.md|.zip|.skill> [--provider …] [--root …] [--replace] [--link]`:
  - **Source kinds** (`source_kind` in the payload): a folder; an archive; or a `.md` file.
    A `SKILL.md` stands for its folder only when that folder carries the skill's `name`.
    Any other `.md`, such as a `SKILL.md` loose in Downloads, is a single-file skill: only that
    file is copied. A copied folder is capped like an archive, so a mistaken pick cannot copy
    a whole directory tree. A source that cannot be installed is exit 2 with
    `details.reason = "invalid-source"`.
  - **Validation:** checks the frontmatter and installs under the frontmatter `name`.
  - **Fewest roots:** covers the chosen providers with as few roots as possible. Claude plus
    opencode writes to `~/.claude/skills` only.
  - **Conflicts:** checks every target before writing any. A conflict is exit 4 with
    `details.reason` set to `exists` or `managed`.
  - **Writing:** stages a copy in every root, then swaps each into place. A failure rolls back
    the roots already swapped, and leftover `.devteam-staging-*` directories are quarantined on
    the next install.
  - **Archives:** validated before extraction. Absolute, `..`, backslash, drive-letter, symlink
    and encrypted members are refused, with limits of 2000 entries and 50 MB. Permission bits
    are kept, except setuid, setgid and sticky, and `__MACOSX/` is skipped.
  - **`--link`:** refuses a source inside the core store or inside a target root.
- `remove <name> [--root <id>]` **never deletes**. A directory goes to the store's quarantine
  (`global-skills/<root>`), and a symlink is unlinked, with its target reported. Anything that
  resolves into the core store is `managed` and refused.
- `show` and `remove` match the name among a root's real children. `.`, `..`, separators, NUL
  and dot-names are refused.
- `install` and `remove` are in `compat.MUTATING`; `$DEVTEAM_USER_HOME` overrides `~` (the test
  seam `StoreTestCase` pins).

**Payload shapes (JSON output):**

- `skills list`: `{provider, roots: [{id, path, exists, providers, install_target_for}], skills: [{name, description, root, root_path, path, providers, is_symlink, link_target, managed, status, error, provenance}], count}` — `provenance` is `null` or `{source, kind, link, sha256, installed_at, modified}` (ADR-0040)
- `skills show`: a `skills list` record plus `body`, `files`, `files_truncated`
- `skills install`: `{name, description, source, linked, source_kind, installed: [{root, path, providers, replaced, quarantined_to}], also_present: [{root, path}]}`
- `skills remove`: `{name, root, path, providers, action: "unlinked"|"quarantined", quarantined_to, link_target}`

## Account

`devteam auth` is the only code that talks to the identity provider ([ADR-0029](../docs/development/adrs/0029-mandatory-accounts-owned-by-the-cli-licensed-through-a-signed-offline-entitlement.md)).
Modules: `auth.py` (handlers and parser), `auth_gotrue.py` (wire protocol, input rules, fixed error
messages), `auth_session.py` (session store, refresh lock), `auth_oauth.py` (PKCE and the loopback
listener), on top of `entitlement.py`. None imports telemetry.

- **Session.** The refresh token is the global secret `account.session.refresh_token` (`secrets.py`,
  default backend); the non-secret half — account id, email, which backend holds the token, last
  online check — is the machine-local `account-session.json`. The access token is in memory only.
  When the backend is `insecure`, `secret_backend` is `"insecure"`, `secret_backend_insecure` is
  `true`, and a warning is printed. A refresh runs under the `auth-session` store lock; a process
  that waited re-reads the stored token. Threads of one process share one exchange.
- **Stale and retry.** A usable license is refreshed when its last online check is over 24 hours old
  (1 hour for `trial_expired`/`banned`). A failed attempt — including one that returned an unusable
  token — is not repeated for 15 minutes **whatever the cached status**, so an offline machine pays
  a network timeout at most once per window. Only a rejected refresh token (400/401) or a 401 from
  `/user` or the entitlement function ends the session; any other 4xx is `server_refused`, an
  environment error that keeps it. Logout runs under the session lock and, on a machine with no
  id yet, touches nothing.
- **Errors.** One fixed sentence per failure; a response body is never echoed. `1` rejected by the
  server (wrong credential or code, dead session, not signed in), `2` usage (bad flag, password
  outside 10-64 characters / 72 bytes, a code that is not 8 digits), `3` environment (unreachable,
  rate limited with `details.retry_after`, no display, secret store, no account server in this
  build), `4` the lock. `details.reason` is the stable machine-readable cause.
- **`--json`.** `login`, `otp verify`, `password reset --finish`, `status` and `check` share one
  shape: `{signed_in, account: {id, email, display_name, provider, signed_in_at} | null, entitled,
  entitlement: {status, reason, token_status, features, trial_ends_at, expires_at}, online:
  {attempted, ok}, last_online_check, secret_backend, secret_backend_insecure, environment (`test-seam` while the test seam is active),
  gate_mode, test_seam, warnings}` (`gate_mode` is `warn` or `enforce`, from `auth-config.json`); `login` adds `method`, `status`/`check` add `offline`. A failing `check`
  returns the same body plus `error`, `exit_code`, `hint` and `details`, so the gate and the
  installers parse one schema. `entitlement.status` is one of `active`, `trial`, `trial_expired`,
  `banned`, `needs_online_check`, `signed_out`, `invalid`.
- **Test seam.** `DEVTEAM_AUTH_TEST_URL` / `_KID` / `_PUBKEY` (loopback URL, `test-` key id) point the
  CLI at a fake server or a local `supabase start` stack (`infra/supabase/dev-local.sh`), with the
  optional `DEVTEAM_AUTH_TEST_ANON_KEY` for that stack's gateway; every command then warns on stderr
  and reports `test_seam: true`. An
  unusable seam (a remote URL, a key id without `test-`, a partial set) is **ignored** with a
  `test seam ignored` warning, so a stray variable can neither redirect the CLI nor fail every
  command. Nothing else — no project file, preference or other variable — changes the endpoint.
- **Environments.** `scripts/lib/auth-config.json` carries the `prod` environment only. The
  repository-only `scripts/lib/auth-config.dev.json` adds and selects `dev`; `strip-tarball.sh`
  drops it and no CLI installer copies it, so a released build embeds prod keys alone (SR-27).
- **Client gate.** Every `auth` leaf is `STORE_NEUTRAL` in `compat.py`: never refused to a declared
  client (a user must always be able to sign in), but not called read-only, because it writes
  machine-local session records and the remote account rather than declared store shapes.
- **Account gate** (`auth_gate.py`, SR-30). `main()` calls `gate.apply()` after the group-usage check and
  before the handler, in-process through `auth.cmd_check` (no subprocess), so its decision, exit
  codes and message are `auth check`'s. The exempt list is an **allowlist on the parsed command
  path** (`auth_gate.EXEMPT`): `auth *`, `version`, `path`, `compat`, `doctor`, `unbind`, `uninstall`,
  `export`, `quarantine restore`, the hook plumbing `tasks *`, the autopilot hook leaves, the leaves a running run calls (`delegate`, with `--revoke`, and `children` included, ADR-0135 point 11) and `report` (it runs unattended at the run's end; the autopilot leaves `start`, a forked child's included, `resume`, `list`, `show`, `resolve` and `surfaces` are gated), and `tools *` (third-party helper
  tools the installers fetch before sign-in, ADR-0060). Everything else, including a
  command added later, is gated; `tests/test_auth_gate.py` walks the real parser to prove it.
  `gate_mode` is `Identity.gate_mode`, read from the compiled `scripts/lib/auth-config.json`: `warn`
  or `enforce`, any other value reads as `enforce` (a typo never opens the gate), and an unreadable
  file falls back to `entitlement.DEFAULT_GATE_MODE` — the release's own mode, flipped together with
  the file (a test holds them equal). `warn` runs the command whatever the check says, **even when
  the check cannot run**, leaves the `--json` document unchanged, and prints its notice only when
  stderr is a terminal; `enforce` refuses with exit 1 (not entitled) or 3 (an online check is needed
  and could not be made), the remedy `devteam auth login`, and `details.gate = "account"`. A cached
  license inside its offline window is entitled, so it never blocks. While blocked, `devteam update`
  still installs the core (hook fixes must reach blocked users): the gate returns `CORE_ONLY` and the
  handler skips the project sync; `sync`, `bind`, `upgrade` and `migrate` stay gated.
  The gate runs after the one-time layout adoption, so a refusal does not skip a store migration.
- **Installers.** `install-opencode.sh`, `install-codex.sh`, `install-provider.sh` and `update.sh`
  (before it re-renders the opencode/Codex trees; the core update above is never gated) source
  `scripts/lib/auth-gate.sh` and call `ag_gate` before their first write: it runs
  `devteam auth check --json` (the tree's own `scripts/cli/devteam`, else `devteam` on PATH),
  takes `gate_mode` from that answer (falling back to the config, then to `AG_DEFAULT_MODE`, held
  equal to `DEFAULT_GATE_MODE` by a test), and returns 0 (proceed) or **5** (blocked, `enforce`
  only). Exits 1 and 3 from `check` are blocked-class; exit 4 (lock busy), any other exit, or no CLI
  at all cannot be decided: `warn` skips with a stderr note, `enforce` blocks (SR-42).
  `install-provider.sh` sources the gate from **its own tree**, never from the downloaded one, so an
  old `--version` cannot opt out; `update.sh` tolerates a tree that predates the gate. `--dry-run`
  and `--list-targets` are never gated. `tests/test_installer_gate.py` iterates `ALL_PROVIDERS` with a per-provider map.
  Run by hand (no `--owned`), the two delegated installers and `install-provider.sh` also exit **4**
  before their first write in a project a workflow is running in, `--dry-run` included
  (`po_refuse_while_workflow_runs` in `scripts/lib/provider-ownership.sh`, which asks
  `bind.refuse_while_workflow_runs` with `python3 -I`; ADR-0073 § 3, which lists the cases that
  cannot ask). `--list-targets` is never asked, and neither is an installer `bind` started. `tests/test_provider_ownership.py` holds the per-provider cases.

## Compatibility block in `version`

`devteam version --json` now includes a `compat` block that reports the JSON contract version and
the store schema numbers:

Keys are alphabetical because `output.py` dumps with `sort_keys=True`. This is a real emission,
captured from `devteam version --json` against a throwaway store — **`store_schemas` carries every
shape the store has, and a client that is silent about one of them is treated as not understanding
it** (see the write gate below), so an example listing a subset would teach the opposite rule:

```json
{
  "compat": {
    "json_contract": 1,
    "min_app_version": null,
    "store_schemas": {
      "bind_manifest": 1,
      "credentials": 1,
      "plugin_settings": 1,
      "project": 1,
      "project_layout": 2,
      "registry": 1
    }
  },
  "core": "/path/to/core",
  "cli_version": null,
  "current": null,
  "installed": [],
  "ok": true
}
```

`cli_version` is additive and nullable. A release installer writes the immutable `X.Y.Z` stamp;
source checkouts and legacy installs without that stamp emit `null`. The field is the CLI executable
identity and must never be inferred from `current` or another core-store version. The desktop
updater uses it to avoid downgrades and to decide whether the managed CLI needs replacement.

A client (the desktop app, for example) reads this before writing to the store: if it does not
understand a schema number in `store_schemas`, it downgrades to read-only mode. `min_app_version`
is `null` until a desktop release ships; it will then carry the minimum app version that understands
the current contract. This is ADR-0011's "compatibility is declared, not assumed" — the alternative
is inferring compatibility from the framework's release version, which moves for reasons that have
nothing to do with the contract.

## The client write gate

`devteam compat` *answers* "may this client write?". The gate is what makes that answer **binding** for
a caller that identified itself. Decided in
[ADR-0014](../docs/development/adrs/0014-store-schemas-as-the-normative-write-gate-and-the-json-contract-deprecation-policy.md);
the reasoning behind each judgment call is recorded in `scripts/lib/devteam/compat.py` beside the code
and is not restated here.

**Declaring.** Two seams, both naming a JSON file holding the same object `devteam compat
--client-file` accepts — every shape `store_schemas` reports, since an omitted one counts as
unsupported:

| Seam | Form |
|------|------|
| `--client-schemas <PATH>` | global — accepted before or after the subcommand, like `--json`. Two exceptions: `workflow run` and `workflow answer` take every option after those two words (see their rows), and a write with a literal-form check (ADR-0032) is refused as `non_canonical` when any option precedes the subcommand. The app passes the flag after the subcommand only for streamed commands |
| `DEVTEAM_CLIENT_SCHEMAS` | the same path in the environment, exported once for a client session. The app's one-shot invocations declare here, so argv starts with the subcommand (ADR-0014 amendment of 2026-12-01) |

**The flag wins over the variable.** The flag is on the invocation in front of you; the variable is
ambient and inherited, so a wrapper that exported it once must not override what this call says about
itself. An empty or whitespace-only variable is treated as *unset*, not as an empty declaration —
`export DEVTEAM_CLIENT_SCHEMAS=` is a shell saying "no value", and reading it as `{}` would refuse
every write in that session.

**An empty flag is the opposite case: `--client-schemas ""` is exit 2, not the anonymous path.** The
asymmetry is deliberate. A shell cannot distinguish an absent variable from an empty one, so empty means
unset *there and only there*; a flag with an empty value is a caller that passed a value and got it
wrong — almost always `--client-schemas "$SCHEMAS"` with `SCHEMAS` unset, the ordinary idiom a client
wrapper has. Downgrading that to silence would drop the gate on exactly the invocation that meant to
declare. Asserted in both directions by `tests/test_client_gate.py::EmptyFlagValueIsNotSilenceTest`,
including against `compat.client_declaration` itself so the rule is pinned as a rule and not only as an
exit code.

One parser (`compat.parse_client_schemas` / `compat.load_client_schemas`)
serves both seams **and** `devteam compat`'s own `--client`/`--client-file`, so the two cannot disagree
about what a valid declaration is. A bare `devteam compat` with no `--client`/`--client-file` falls back
to the same seam, so an exported declaration gets a `may_write` without restating the file.

**Every rejection names the seam that carried the path**, not just the path: `--client-schemas …`,
`--client-file …` or `DEVTEAM_CLIENT_SCHEMAS …`. A client whose wrapper exported the variable three
layers up has to be told which seam is at fault rather than handed a path it never typed. Asserted for
all three seams by `tests/test_client_gate.py::…test_a_declaration_file_names_the_seam_that_carried_it`.

**A malformed declaration is a malformed question — exit 2 on every seam, including `devteam compat`.**
`json.loads` has two failure modes that are not `JSONDecodeError` and `Path.read_text` one that is not
`OSError`: a file that is not valid UTF-8, and input nested too deeply to parse. Both are `UsageError`
now, so `devteam compat --client-file <undecodable-or-too-deep>` is **exit 2**; it was exit 3 before,
reached through `cli.main`'s catch-all as *"unexpected UnicodeDecodeError / RecursionError"*, which is a
crash reported as an environment problem. Exactly one document still goes out on stdout under `--json`,
and no traceback reaches the shell — `tests/test_client_gate.py::UnreadableDeclarationIsADocumentNotATracebackTest`
asserts both on all three seams plus `devteam compat`, and exercises `cli.main`'s remaining catch-all
directly so the net itself is not the untested part.

**When it runs.** A declaration is resolved — and therefore validated — on every invocation that
carries one, including a read-only one: a corrupt declaration file is a broken client installation, and
reporting it on the first call rather than on the first *write* removes the window in which the gate
silently is not there. The refusal itself applies only to a **mutating** command, and it happens in
`cli.main` after the parse and **before `store.adopt_machine_layout()`**, which is itself a store
mutation — so a refused command leaves the store byte-identical. That ordering is not a comment any
more: `tests/test_client_gate.py::PreSplitStoreTest` fabricates a pre-split store and asserts the store
is byte-identical after a refusal, for `bind` and then across the whole of `compat.MUTATING`. Before it
existed, moving the gate block below `adopt_machine_layout()` left every test green.

| Caller | Mutating command | Read-only command |
|--------|------------------|-------------------|
| declares nothing | runs | runs |
| declares, understands every shape | runs | runs |
| declares, is behind on or silent about a shape | **refused, exit 4** | runs — except on a store that has not been relocated, see below |
| declaration file missing, empty, malformed, not UTF-8 or nested too deeply | usage error, exit 2 | usage error, exit 2 |

A client *ahead* of the store is not refused — an older store read by a newer client is the direction
that works.

**Exit 4, not 1.** `devteam compat` exits 1 for an incompatible client because there the negative is a
*finding*: the question ran and answered. A refused write ran nothing, and exit 1 in this CLI always
means "ran and reported a problem it did not fix". Exit 2 stays reserved for a malformed question,
which is what a broken declaration file already raises; exit 3 says the environment cannot support the
command, and for a refused **write** the environment is fine — the client is the party that is behind.
Exit 3 does have one declared-client use, and it is the opposite case: a read-only command whose
*environment* is not ready, described below.

The refusal is an ordinary error document, and its `details` carry the comparison so a client branches
on data rather than on the wording of a sentence. Below is a **real emission**, not an illustration:
`devteam bind --json --client-schemas client-schemas.json` in a throwaway store, against a declaration
naming three of the store's five shapes and one of those a version behind
(`{"project": 1, "project_layout": 2, "registry": 0}`). Keys are alphabetical because the emitter dumps
with `sort_keys=True` (`output.py`), so this is the on-the-wire order, not a tidied one:

```json
{
  "details": {
    "client_schemas": {
      "project": 1,
      "project_layout": 2,
      "registry": 0
    },
    "command": "bind",
    "declaration_source": "client-schemas.json",
    "declared_by": "--client-schemas",
    "may_write": false,
    "store_schemas": {
      "bind_manifest": 1,
      "credentials": 1,
      "plugin_settings": 1,
      "project": 1,
      "project_layout": 2,
      "registry": 1
    },
    "unsupported": {
      "bind_manifest": {
        "client": null,
        "store": 1
      },
      "credentials": {
        "client": null,
        "store": 1
      },
      "registry": {
        "client": 0,
        "store": 1
      }
    }
  },
  "error": "bind would write to this store, and the client declared via --client-schemas does not understand 3 shape(s) it uses: bind_manifest (store=1, client=(not declared)), credentials (store=1, client=(not declared)), registry (store=1, client=0)",
  "exit_code": 4,
  "hint": "Upgrade the client, or run `devteam compat --client-file client-schemas.json` for the full comparison. Read-only commands still work. Dropping the declaration is not a fix — it only hides the mismatch.",
  "ok": false
}
```

Read what that payload is actually saying, because a shorter example would teach the wrong rule. The
store carries **five** shapes (`project`, `project_layout`, `registry`, `bind_manifest`, `credentials`).
This declaration named three, so `unsupported` has **three** entries, not one: `registry` is a version
behind, and `bind_manifest` and `credentials` were never mentioned — silence is not a claim of support,
so both are reported with `"client": null` and render as `client=(not declared)` in the human message.
A client that declares a subset is refused for every shape it left out.

`declaration_source` is the path exactly as the caller passed it — relative here, because the invocation
passed a relative path. `declared_by` names the seam actually used, so a client whose wrapper three
layers up exported `DEVTEAM_CLIENT_SCHEMAS` is told about the variable rather than about a flag it never
passed. This refusal always sets `hint`, so a client parsing `details` should expect it — but `hint` is a
*conditional* key of the error envelope generally (`errors.DevteamError.payload()` emits it only when
set), never a fixed key of any command. The seven `details` keys are the pinned part, held by
`tests/test_client_gate.py::RefusalDetailsAreThePinnedContractTest` in both directions — it fails on an
added key as loudly as on a removed one, and prints the two sets so the next reader decides rather than
silences.

**The one-time machine-layout relocation is suppressed for an incompatible client, and one read-only
command is refused instead — exit 3.** `store.adopt_machine_layout()` moves a pre-ADR-0013 store's
machine-local records to the split paths. It **writes `registry` and `bind_manifest`** — precisely the
shapes an incompatible client just declared it cannot read — so it does not run on that caller's behalf.
A terminal invocation, any anonymous caller and any *compatible* declaration still perform it, so no
store is stranded by this.

With the relocation skipped, a read-only command answers against the layout actually on disk. Every
read-only command answers the same on both layouts **except `devteam list`**, which is why
`compat.NEEDS_MACHINE_LAYOUT` holds exactly that one entry. `paths.registry_file()` resolves only the
post-split path, so `list` read no registry at all and reported *every* bound project as unbound — exit
0, `projects: []`, no error anywhere, the same silent failure mode as the stranded `state-dir` pointer
that made `state_get` return an empty string for every key. The other read-only commands resolve through
the project's own pointers or through the core store rather than through the registry, so the layout
never reaches their answer.

**That membership was measured, not reasoned about.**
`tests/test_client_gate.py::PreSplitStoreTest.test_a_read_only_command_answers_the_pre_split_truth_or_is_refused`
runs every leaf of `compat.READ_ONLY` twice under the same incompatible declaration — once on the split
store, once after de-splitting — and requires each to answer identically or be refused, then asserts the
refused set **equals** `compat.NEEDS_MACHINE_LAYOUT`. A command that starts reading the registry fails
there rather than joining the wrong side quietly. (`cred get` is the one exclusion, and not for
convenience: it appends an audit line, so two runs differ by construction, and it refuses `--json` by
design so there is no document to compare.)

So `list` under an incompatible declaration on a pre-split store is **exit 3, not 4**. Nothing is being
refused *as a write* — this caller is entitled to read, and ADR-0011's rule is that an incompatible
client degrades to read-only. What is not ready is the **environment**: the store is in a shape this
command cannot read, and the one thing that would fix it is a write the caller said it cannot
understand. A clear refusal beats a wrong answer, because a client told `projects: []` would offer to
bind a project that is already bound. `compat.migration_required` raises it, carrying the refusal's seven
`details` keys **plus `machine_layout_pending: true`**, and its `hint` names the fix that does not
require upgrading the client: run any `devteam` command from a terminal without a declaration. The hint's
own escape hatches — `devteam compat`, `version` and `path` — are asserted to answer on a pre-split
store, so the guidance is not a dead end for the caller it is written for.

**Where the classification lives.** `compat.MUTATING` and `compat.READ_ONLY` in
`scripts/lib/devteam/compat.py` — 19 and 16 entries, covering all 35 parser leaves — keyed by the same
path tuples `tests/test_json_contract.py`'s discovery walk produces, with the reason beside every
entry. `compat.is_mutating()` **fails closed**: a command in neither table counts as mutating, so
forgetting to classify a new one cannot open a hole. `tests/test_client_gate.py` (52 tests) walks the real
parser and fails on any unclassified leaf, any leaf in both tables, and any entry naming a command that no
longer exists. A third, much smaller table sits beside them — `compat.NEEDS_MACHINE_LAYOUT`, one entry,
described above — and its membership is swept rather than trusted.

Six entries are judgment calls rather than readings of a name. Five of them carry their reason in the
table; the sixth is noted below because it does not:

- `cred get` is **read-only**. Its audit line is the framework's own record *about* the caller, not one
  of the shapes `store_schemas()` declares; gating it would turn a write gate into a read denial and
  replace its documented `--json` exit-2 refusal with an exit 4.
- `doctor` is **mutating** — it repairs directory pointers and can reassign identity.
- `export` is **mutating** — it creates a restorable archive of shapes the declaring client just said
  it cannot read.
- `store gc` and `migrate` are **mutating** by what the command can do, not by which flag one
  invocation passed — both say exactly that in the table, because both are read-only without `--apply`.
- `upgrade` is **mutating** for the same per-command reason, and its table entry does **not** state it —
  it reads only "relocates this project's memory into the store". It is also gated on `--apply`, so a
  reader comparing it against `store gc` and `migrate` finds the rationale missing from the one entry
  where the flag is most likely to invite re-deciding it from the invocation.

**An anonymous caller keeps its full write access.** No detection, no warning, no log entry: the gate
binds only callers that identify themselves, and omitting the declaration is a complete bypass. That is
deliberate — an anonymous invocation is byte-for-byte a human at a terminal, and the human's CLI is the
one thing this gate may not touch. ADR-0014 § 3 records the boundary, why identification is not
authentication, and the two conditions that would justify reopening it.

## Credentials

Credential **references** (purpose, scope, backend) are portable and reviewed — stored in `data/credentials/global.json` (shared across projects) or `data/credentials/<project_id>.json` (per-project, overrides global). Values stay out of git entirely: the macOS `security` keychain, Windows DPAPI, or a machine-local encrypted store. See [ADR-0010](../docs/development/adrs/0010-credential-values-in-the-os-keychain-with-non-secret-reference-files.md).

### Commands

| Command | What it does | Flags |
|---------|------|-------|
| `devteam cred list` | Every declared credential — references only, never a value | `--path <dir>`, `--global` |
| `devteam cred get <key>` | Print one value on stdout and nothing else — use this for the sanctioned read path (audited) | `--path <dir>`, `--global`, `--agent <name>` |
| `devteam cred set <key>` | Declare a credential and store the value; reads from stdin (never argv) | `--path <dir>`, `--global`, `--purpose <text>` (required), `--scope <agents>` (comma-separated), `--backend <name>` |
| `devteam cred unset <key>` | Remove a reference; the value stays unless `--forget-value` is passed | `--path <dir>`, `--global`, `--forget-value` |
| `devteam cred import <file>` | Migrate a v2 `credentials.local.json` into references and move the file to quarantine | `--path <dir>`, `--global` |
| `devteam cred check` | Report references with no stored value, or any credential on an insecure backend | `--path <dir>`, `--global` |
| `devteam cred backends` | Which secret stores this machine has available (and why, if any are unavailable) | none |

Shared flags (on all but `backends`): `--path <dir>` targets a different project directory (default: the current one); `--global` acts on the global layer instead of the project's.

### Store layout

**Portable** (in archives by default; reviewed in git):

```
data/credentials/global.json                    References used across projects
data/credentials/<project_id>.json              References for one project (overrides global)
```

**Machine-local** (never in archives; never in git):

```
data/machines/<machine-id>/secrets/             Where a backend keeps values on disk (mode 0600, last resort)
data/machines/<machine-id>/projects/<id>/audit.log   Append-only read audit trail — machine-local because two machines appending to one log would need merge semantics we do not have
```

When a reference exists but its value is missing, `devteam cred check` reports it; `devteam cred get` fails cleanly.

### Backends

| Backend | Availability | Behavior |
|---------|--------------|----------|
| `keychain` | macOS only, via `security` CLI | System keychain; service `dev-team-agents`, account `devteam/<project_id>/<key>`. Encrypted by OS. |
| `dpapi` | Windows only, via ctypes | Windows Data Protection API; key derivation from machine identity. Verified in CI on Windows. |
| `insecure` | All platforms (fallback only) | **Not encrypted.** A mode-0600 JSON file at `data/machines/<machine-id>/secrets/`. Last resort when no native store is available. `devteam cred check` reports every value on this backend. Never use in production; suitable for test/CI environments where the value lifetime is seconds. |

A value is stored on the first-available backend by default; `--backend` on `devteam cred set` overrides the probed default. When a backend becomes unavailable (e.g., upgrading to a different OS), values stay on the machine that wrote them — move them across machines with `devteam export --all` → `devteam import`. A reference without a value is not an error; it documents what a project needs even if the value has not been set yet.

### Special behaviors

**Stdin rule:** `devteam cred set` reads the value from stdin, never from a command-line argument. A value in `argv` is in the process table for every other user on the machine, and in the shell history of the user running the command. Interactively, it prompts without echo; non-interactively, pipe it: `printf %s "$TOKEN" | devteam cred set mykey --purpose "an API key"`.

**Scope field:** `--scope` restricts which agents can read the value via `devteam cred get --agent <name>`. Agents not listed get a clear error; comma-separated, no spaces. The scope is **hygiene and auditability, not a sandbox** — an agent with Bash can read anything the user can read. Its value is auditing read paths and reporting scope violations in the audit log.

**`credentials.local.json` migration:** The v2 plaintext file is opt-in, never scanned for. `devteam cred import /path/to/credentials.local.json` reads it, migrates values to the secret store, writes references to the reference layer, and moves the original file to quarantine — a one-way, confirmed operation. Non-secret fields (TTL thresholds, notification prefs) are kept as plain values in the reference layer.

## Local Credentials File

`.dev-team-agents/credentials.local.json` is a plaintext file for staging and production access (see [docs/credentials.local.md](../docs/credentials.local.md) for the schema and [ADR-0024](../docs/development/adrs/0024-the-local-credentials-file-lives-at-the-dev-team-agents-root-and-the-app-edits-it-through-the-cli.md)). One file, shared by every linked worktree of the checkout: developers edit it by hand, agents read it with the Read tool (they get its path from `devteam cred local show`), and the desktop app edits it only through `devteam cred local`.

### Commands

| Command | What it does | Output (success, `ok: true`) |
|---------|------|-------|
| `devteam cred local show` | Read the file; never prints a secret value | `{path, exists, valid, error, hash, data}` |
| `devteam cred local init` | Write the canonical template; refuses (exit 4) if the file exists | same as `show` |
| `devteam cred local patch --expect-hash <H>` | Apply `set`/`unset`/`move`/`set-secret`/`copy`/`reorder` JSON Pointer ops from stdin atomically; refuses (exit 4) on hash conflict | same as `show` |
| `devteam cred local copy-value --pointer <P> --expect-hash <H>` | Return one hidden, set value (ADR-0046); refuses a visible or unset field (exit 2) and a stale hash (exit 4); audited without the value. Human mode prints only the value | `{pointer, value}` |
| `devteam cred local secure [--apply] [--pointer P …]` | ADR-0053 § 5: list plaintext secrets, or with `--apply` move them into the OS secret store and write `{"$ref","$backend"}` leaves (one lock, read-back verified, all or nothing) | `{path, secrets: [{pointer, production}], hash}` |
| `devteam cred local exec [--path D] <P> -- <cmd…>` | Run `<cmd>` with every scalar field of the group at `<P>` as `DEVTEAM_<KEY>`, references resolved and audited; `--json` refused; the child's stdio and exit code pass through | none |
| `devteam qa auth <P> [--interactive]` / `qa auth clean` | ADR-0054 § 3: a Playwright storageState for the group at `<P>` (cache, then login recipe, then `--interactive`); `clean` removes the cached files | `{path, expires_at, source}` / `{removed}` |

`patch` also accepts `{op: "set-secret", pointer, value}` (value to the OS secret store, reference written, key added to `$secrets`; refused under `$production` as `plaintext-in-production` for a plain `set` of a secret and `insecure-backend-in-production` for the plain-file backend). `copy` (`{from, pointer}`) duplicates a visible group, giving each of this project's stored secrets a new reference, and `reorder` (`{pointer, before}`, `null` for last) changes only the order. `show` markers carry an additive `stored` (`<backend>`, `op`, `bw`, `null` for plaintext).

**The file is free-form** (ADR-0024 § 6): the user's own groups and fields, plus two reserved keys valid in any object — `$production: true` (that object and everything below it is production) and `$secrets: [names]` (those sibling keys are secret). **Redaction follows the marks with a safety net** (§ 5): a marked value becomes `{"secret": true, "set": <boolean>, "marked": true}` (a marked container is hidden whole); an unmarked scalar whose key or value looks secret is hidden with `"marked": false`; everything else is shown. `move` renames or re-nests a value without the app ever holding it, and a value hidden by its key stays hidden where it lands (the destination's `$secrets` gains its new name). On `patch`, every value travels on stdin; argv never carries one.

**Hash conflict:** `hash` is an HMAC of the file's bytes keyed with a machine-local key, not a plain digest. If it differs from `--expect-hash`, no change is made and exit 4 is returned with `details.reason: "hash-conflict"`; `init` on an existing file returns exit 4 with `details.reason: "exists"`.

**Relocation:** `doctor`, `sync`, `migrate --apply` and `upgrade --apply` move a legacy copy (`user-data/`, or the store copy of a project the registry binds here) to the root byte-for-byte, after making sure git ignores the target, and report it in an additive `credentials_local` key `{path, changed, moved, quarantined, conflicts}`. Symlinks are reported, never followed; a file at the project's own root is never scanned for; `upgrade` refuses while two different copies exist.

**The app's allowlist:** `devteam cred local show`, `init`, `patch` and `copy-value` are the only `cred` commands the desktop app is allowed to run. `copy-value` is run only by the main process, which writes the value to the clipboard, clears it after 30 s, and never sends it to the renderer (ADR-0046). `devteam cred get` stays forbidden.

## Integrations

`devteam integration` connects the account to GitHub, Jira and Cloudflare. An integration is **not** a plugin: the
token is account-level, and all network I/O happens in the CLI (the desktop app never touches the
network, ADR-0015). Each adapter (`scripts/lib/devteam/integrations/`) declares a descriptor — fields, scope, picker
resource — and the `IntegrationView` in `--json` carries it, so a client renders generically.

| What | Where |
|---|---|
| token | secret store, `creds` key `integration.<name>.token`, global layer; read through `creds.get_value` (audited), never in a payload, exception or log |
| account config | `data/integrations/<name>.json` — `{"schema":1,"config":{…}}` (portable) |
| project binding | `<project>/.dev-team-agents/integration-settings/<name>.json` (committed); a file that cannot be read is treated as unset and reported in the view's `project_problem` |
| last test result | `data/machines/<machine-id>/integrations-status.json` (machine-local) |

`connect` reads the token from **stdin** (empty stdin keeps the stored one) and `--field key=value` sets
account-scope fields. A failing test (bad token, unreachable, rate-limited) is a result — exit `0`,
`test.ok=false` — not a CLI error. `resources` failures are an environment error (exit `3`). `resources` answers `{items: [{value, label, kind?}], truncated}`. Kinds: github `repos` and `owners`, jira `projects`, cloudflare `zones` and `accounts`. For `owners` the first item is the token's own login (`kind: "user"`), the rest are its organisations (`kind: "organization"`), and `truncated` also means the organisations could not be listed (a 403 or 404 from the token's permissions), in which case the login alone is returned.
Two store schemas (`compat.store_schemas()`), each declared by a client before it writes:
`integrations` (the account file) and `integration_settings` (the committed binding). The
machine-local status file is a CLI-only cache with its own number, outside the declaration.
HTTP policy (`integrations/http.py`): https only, the token goes only to the configured origin and
a redirect elsewhere is refused, 10 s socket timeout, 20 s total deadline, 2 MB response cap. The
test suite alone can allow loopback http through `DEVTEAM_INTEGRATIONS_TEST_ALLOW_LOOPBACK_HTTP`; it
is a test hook, not a user setting, and nothing outside `tests/` should set it.

**The token is bound to its origin.** Every token write records `token_origin`
(`scheme://host:port` of `api_url` / `site_url`) as a reserved, non-field key in the account config.
A request is refused, and the token sent nowhere, when the configured origin differs or none was
recorded. Changing the URL with `config set/unset` or `connect --field` and no new token makes the
token **stale**: the keychain value stays (No-Destruction), `auth.stale` is `true`, `connected` is
`false`, `status.state` is `not_connected` with a summary asking for a new token, and `test` /
`resources` fail with a usage error until `connect` supplies one. `connect` adds a top-level
`warning` string to its payload only when the token landed in the `insecure` backend.
Each descriptor field carries `binds_token` (true on the origin field), so a client knows which edit
needs a new token. Storing a token writes, under the lock, the account file without `token_origin`,
then the token, then the new origin and a fresh `token_generation`: a failure in between leaves the
token stale. `test` and `resources` re-read the account file after reading the token and refuse when
it changed. A reference whose value is not on this machine makes `test` answer `not_connected`.
`connect` checks the required account fields before it prompts for a token.

**Project GitHub preparation.** `devteam integration prepare github repository <owner>/<repo> --path <project> [--json]` is the app-facing gated local-write operation for selecting an existing repository. It requires only read access to GitHub and prepares local Git before persisting the project binding. It fetches all remote branches, selects a safe default checkout/upstream, and fast-forwards only a clean compatible branch. It restores bind exclusions after a late `git init`, preserves non-overlapping local files, and is idempotent on retry. It refuses origin mismatches, divergent or dirty history, path collisions, enclosing repositories, and remote machine-local artifacts. It never creates a GitHub repository, commits, pushes, creates a merge commit, rebases, or replaces an existing origin. A late refusal may leave the safe initialization or fetched refs in place for the next retry. Private authentication is process-scoped to the fetch.
Read-modify-write of the account and binding files, and `disconnect`, hold the `integrations` lock
(outer; `creds`' lock nests inside it); no lock is held across a network call.

**`call` is the agents' API proxy** ([ADR-0031](../docs/development/adrs/0031-agents-call-integration-apis-through-a-cli-proxy-that-holds-the-token.md)).
Only an adapter with `supports_call = True` accepts it — `cloudflare` today; `github`/`jira` answer a
usage error. The endpoint is an absolute path of RFC 3986 path characters: no query, fragment, empty,
`.` or `..` segment, and no percent-escape that decodes to `/`, `\`, `.`, `%` or a control character;
query parameters go through `--query`. Its shape is checked **before** the token is read. `{field}`
placeholders take the effective account and project values (never the origin field), each
re-validated by the adapter and percent-encoded; the filled path is checked again and matched
(decoded) against the adapter's `forbidden_endpoints` — endpoints whose response is a credential,
refused even with `--allow-write`. `GET` runs freely; `POST`/`PUT`/`PATCH`/`DELETE` are a usage error
without `--allow-write` (no option abbreviations: `--allow` is rejected), and nothing is sent. The
body is strict JSON, at most 1 MB (`--data`, or `--data-file`, `-` for stdin). An unreadable project
binding is an environment error, never read as an unset field. It uses `http.request_json`: same
policy, **no redirect followed**. Success payload: `{integration, method, endpoint, response}`
(`tests/test_json_contract.py` `AGENT_FACING_KEYS`); an HTTP failure exits `3` with
`details.{state, http_status, response, retry_after?}`, and the human-mode message carries the
adapter's `describe_error` summary. Every call, refused or sent, appends an `integration-call` line
(method, resolved path, `allow_write`, project id, outcome; never body, query values or response) to
the global credential audit log. `compat` classifies it **store-neutral**, and the desktop app's
`ALLOWED_COMMANDS` does not include it. `03-credential-guard.sh` refuses `devteam cred get
integration.*` for agents.

**A write asks the user in the provider's own prompt** ([ADR-0032](../docs/development/adrs/0032-bind-writes-provider-native-ask-rules-for-integration-writes.md)).
`call` refuses a `POST`/`PUT`/`PATCH`/`DELETE` unless the command line starts
`integration call <name> <METHOD>` with the method upper-case (`integrations.is_canonical_call`) —
the form every provider rule matches, Codex's by prefix only. The rules come from one module,
`scripts/lib/devteam/permissions.py` (installers: `scripts/lib/permission_rules.py`): Claude's are
merged into `.claude/settings.json` `permissions.ask` by `hooks.wire` (same `settings` record; the v2
`install.sh` too), opencode's are the last `permission.bash` keys of `.opencode/opencode.json`
(`install-opencode.sh`; removed by `unwire_opencode_commands`), and Codex's are the owned file
`.codex/rules/devteam.rules` (`install-codex.sh`; an ADR-0022 target). Each merge adds and removes
only our exact entries and refuses (exit 4) a file it cannot parse. `doctor` reports a missing rule,
an opencode override (a later key, an agent's own `permission.bash`) and an untrusted Codex project
under the `permissions` category.

## Plugins

See `plugins/README.md` and `docs/development/adrs/0019-plugins-as-manifest-declared-per-project-integrations.md`.

Per-project plugin settings live in `.dev-team-agents/plugin-settings/<name>.json` (committed). The CLI discovers plugins from the manifests in `plugins/` and supports enable/disable toggling, config editing, and running actions.

| Command | What it does | Flags |
|---------|------|-------|
| `devteam plugin list` | Every plugin shipped in the core, its catalog metadata, enable status, requirements, and config | `--path`, `--json` |
| `devteam plugin show <name>` | One plugin's full details | `--path`, `--json` |
| `devteam plugin install <name> [--requirement <binary>]` | Install the plugin's pinned managed tool without enabling the plugin or writing plugin settings. With `--requirement`, install only the declared requirement mapped to the pinned registry | `--path`, `--json` |
| `devteam plugin enable <name> [--force]` | Enable and optionally seed config via detect action; `--force` enables despite missing requirements | `--path`, `--json` |
| `devteam plugin disable <name>` | Disable and keep config and artifacts | `--path`, `--json` |
| `devteam plugin config get <name> [<key>]` | Read effective config (defaults merged) or one value | `--path`, `--json` |
| `devteam plugin config set <name> <key> <value>` | Write one config key (parsed by its declared type) | `--path`, `--json` |
| `devteam plugin config unset <name> <key>` | Remove a key override; it reverts to manifest default | `--path`, `--json` |
| `devteam plugin run <name> <action>` | Execute an action and return its output (or tail on failure) | `--path`, `--json` |

Behaviour worth knowing before calling it:

- `plugin list` also returns `invalid: [{name_or_dir, problem}]` — a manifest that fails validation is reported, never silently dropped (human mode prints a `warning:` line each).
- `plugin install` accepts only a manifest's named entry in the pinned managed-tools registry. Its
  optional `--requirement <binary>` form accepts only a declared requirement that maps to exactly
  one pinned tool. It never executes a command or `install_hint` from the manifest, uses an
  upstream global installer, enables the plugin, or writes plugin settings. When the plugin is
  already enabled, it also reconciles the MCP servers and instruction blocks of every enabled plugin
  in each bound provider, as `sync` does, whatever the tool result (ADR-0107), and reports them as `mcp` and
  `instructions` (both empty for a disabled plugin). A file or step it cannot reconcile is listed in
  their `problems` and the command still succeeds; `devteam sync` finishes a step that could not
  run, while a file problem needs a hand fix first. The desktop app
  offers this repair in the plugin detail when available. `present` and `installed` are successful
  tool states; `failed`, `skipped`, and `missing` remain failures even when the JSON command
  envelope succeeds. Installing one of several requirements does not make the plugin ready until
  all requirements are present. Existing CodeGraph installations found on `PATH` remain valid.
- Catalog metadata is additive: `category`, `tags`, typed `links`, provider `compatibility`, and
  an optional managed `install` reference. The desktop Plugins tab renders these fields as
  category cards and a shared detail dialog; links are opened only after the app validates their
  HTTPS destination.
- Every settings write (`enable`, `disable`, `config set/unset`) holds the `plugin-settings` lock across the whole read-modify-write. `enable` and `disable` then reconcile the plugin's MCP server (if its manifest declares one) in every bound provider's config, under the `plugin-mcp` lock, and report it as `mcp: {changes, problems}` (ADR-0075); `plugin install` of an already-enabled plugin reconciles the same way. `config set` refuses values over 64 KiB, oversized integers and over-deep JSON with exit 2.
- `plugin run` starts the script in its own process group and stops that group on timeout (exit 124) and when the CLI itself receives SIGTERM/SIGINT — SIGTERM first so the script's own cleanup runs, SIGKILL after a 3 s grace — so an app timeout or quit never orphans it. The app cancels only `plugin run` on quit; in-flight writes get up to 5 s to finish.

Settings are stored with `plugin_settings: 1` schema version. Hooks are dispatched by `scripts/hooks/pre-tool-use/02d-plugins.sh` and `scripts/hooks/stop/99a-plugins.sh`, receiving environment variables documented in `CLAUDE-md/hooks.md` § Plugin Hook Environment Contract.

## Layout, memory and preferences

`project.json` carries **`layout`**, distinct from `schema`: `schema` is the file's format, `layout`
is where the project's own state lives. `1` means `.dev-team-agents/user-data/` (every v2 and M1
project); `2` means the data store — portable memory in `data/projects/<project_id>/` and machine-local state
in `data/machines/<machine-id>/projects/<project_id>/`. A bind that finds no `user-data/` creates the
project on the current layout, so a new project is clean from the start. `devteam upgrade` splits the
v2 directory between the two as it copies.

**Nothing relocates memory except `devteam upgrade`.** `bind`, `sync`, `update` and `migrate` report
a stale layout and stop. The one file `bind` and `sync` do take out of `user-data/` is
`preferences.json`, because the cascade never read it there: its declared, well-typed keys are copied into
the project layer, read back, and the file is moved to quarantine (`imported-preferences`). A value the
project layer already holds wins; unknown or ill-typed keys are reported, not imported. The result is
`preferences_import` in the `bind`/`sync` payload — `null` when there was no file — with `imported`,
`unchanged`, `conflicts`, `ignored`, `quarantined` and `problem`. A file that is not a JSON object, or a
write that does not read back, is left in place with `problem` set. The upgrade is copy → verify by sha256 → retire the original to quarantine,
and it refuses a populated destination before copying anything. See
[ADR-0012](../docs/development/adrs/0012-project-layout-version-and-a-consented-structure-upgrade.md).

`bind` and `sync` also write the pre-compact checkpoint rule into each bound provider's instruction file
(`CLAUDE.md` or `AGENTS.md`) and report it as `compact_instructions` in the payload, an additive key
([ADR-0014](../docs/development/adrs/0014-store-schemas-as-the-normative-write-gate-and-the-json-contract-deprecation-policy.md)):
`{written, skipped, problems}`, from `instruction_setup.ensure_compact_rules`. `written` lists
`{path, action}` with `action` `inserted` (the rule was absent) or `migrated` (the shipped legacy block was
replaced); `skipped` lists `{path, reason}` (`preserved`) for a file that already carries the rule or holds
an override devteam leaves alone; `problems` lists `{path, error}` for a file that cannot be written (a
symlink, `rejected`; a file that changed while it was being written, `changed`; a file that is not valid
UTF-8, which is never decoded with replacement characters or re-encoded; or an I/O error). A problem in one
file never stops the others.

`.dev-team-agents/state-dir` holds the absolute path of the state directory so `scripts/lib/state.sh`
resolves it in one file read — a CLI call would put a python subprocess inside every hook. It names
the **machine-local** directory (`project.state_dir()`), because `state.json` is what reads through
it; `project.memory_dir()` is the portable sibling and has no pointer, since nothing in bash reads
it yet.

**Preferences cascade in three personal layers** (defaults → global → project) and are resolved on
write into `.dev-team-agents/resolved/preferences.json`. Agents read that one file; nothing merges at
read time. Canonical contract: `skills/shared/user-preferences/SKILL.md`. `context_paths` is **not**
a preference — it is committed topology in `project.json`, read per
`skills/shared/project-context/SKILL.md` § Context Loading Order.

## Rules for contributors

- **No-Destruction Rule** — canonical home `skills/shared/setup-health-check/SKILL.md`, including
  the one named exception this CLI has (a symlink artifact is unlinked, since `sync` regenerates
  it). Implemented by `scripts/lib/devteam/quarantine.py`; every real file or directory goes to
  `data/quarantine/<date>/<project_id>/`. `require_inside` in `bind.py` must be called before
  every write and every removal — three separate data-loss defects were one missing call to it.
- **Every store mutation takes a lock** (`scripts/lib/devteam/lock.py`) and writes through
  `jsonio.write_json_atomic` — two sessions in two bound projects mutate the same registry.
- **Standard library only**, and **python 3.9 or newer** — the floor is enforced in
  `scripts/cli/devteam` and tested as its own CI matrix leg. No third-party dependency, no
  virtualenv, no lockfile.
- **Path containment is compared component-wise on resolved paths** (`_is_inside` in `bind.py`).
  `startswith` on unresolved paths is wrong twice: `/var` vs `/private/var` on macOS, and a
  sibling named `core-backup` reading as inside `core`.
- **A provider CLI is launched through `provider_binary.resolve`** (`scripts/lib/devteam/provider_binary.py`),
  never by a bare name or `shutil.which`. On every platform it skips empty and relative PATH entries,
  the current folder and entries (or hits) inside the project, by literal and real path, so a binary
  planted in an untrusted clone is never run (the CLI's checks and workflow runs; the app's own
  first-task launcher on Windows is not covered); a provider installed only inside the project is not
  used. Entries and hits are compared by text and by `st_dev`/`st_ino`. A project that contains the home
  folder is not filtered by. The child gets `with_filtered_path` (the kept entries), so a project's own
  `.bin` is not on PATH in an unattended session; callers pass the project folder as `avoid`. On Windows
  `headless.with_git_bash` then puts the Git Bash folder first on the session's PATH (the sandbox check
  too), unless one of the exceptions in ADR-0073 § 6 applies; the program that is launched is resolved
  before that. On native Windows an npm install leaves only `.cmd` and
  `.ps1` files, and CreateProcess does not find a `.cmd` from a bare name. `resolve` reads npm's
  `.cmd` and launches its target; it never runs the `.cmd` through `cmd.exe`, which reinterprets
  `%`, `&` and `"` and limits the line to 8,191 characters. The probe, `doctor`, the sign-in check and
  the workflow run all use it, so a "does it start" check launches what the run launches. Canonical
  rule: `reuse-guidelines.md` row `provider_binary_resolution`; ADR-0073 section 6.
- **Tests are the gate.** `python3 -m unittest discover -s tests -t tests`, run by
  `.github/scripts/ci/03-python.sh` as a blocking CI step. `tests/` is stripped from the package.
