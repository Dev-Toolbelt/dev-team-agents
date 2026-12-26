# Plan — Environment catalog, remembered approval and single point for the local stack

**Status:** Approved — 2026-12-25, by the user in chat (revision 2). `/devteam:teardown` is merged into `main` (859c694, eb672c0), so the dependency is met. Step 1 (this check, spec, contract and ADRs) is done on branch `feat/environment-catalog`; steps 2 to 8 have not started.

### Context
Every `/devteam:up` and `/devteam:down` repeats the full discovery of docs, manifests and wrappers (`skills/devops/local-environment/SKILL.md:21-38`). The user wants four things:
- the first manual run catalogues how the project runs;
- later runs skip the question when this machine already approved the same thing;
- sub-agents may start a plain compose stack under strict conditions;
- everything that starts or stops the project's stack goes through one place.

Facts and line numbers below were checked again against `main` at 5d3a8f0 in step 1. The interface details are in `docs/specs/local-environment-catalog-contract.md`, which wins over this plan on shapes and names.

### Resolved decisions (user, 2026-12-25)
| # | Decision | Choice |
|---|---|---|
| 1 | Plan | Approved |
| 2 | Order relative to `/devteam:teardown` | Teardown first. Implementation starts from `main` only after it is merged. Step 1 then re-checks the ADR numbers 0126 and 0127, the routing marker version and the cited line numbers, because they may have moved |
| 3 | Provider prompt on an approved Docker start or stop | Stays. The existing ask rules are unchanged |
| 4 | Compose flags a remembered approval may cover | `reuses_volumes`, `all_interfaces_port` and `build`, after they are shown once. The approval is bound to the volume names, the ports and the Dockerfile contents, not to the files a Dockerfile copies in. Every other flag always asks |
| 5 | Sub-agent start when the preview has flags | Allowed when the user's remembered approval covers that exact start. Otherwise the `risks` list must be empty |
| 6 | Where the catalog lives | An `environment` key in the committed `project.json` |
| 7 | Question on a cached run | Skipped when this machine already approved the same catalog and wrapper files |
| 8 | Sub-agent that finds the containers stopped | May start a plain compose stack, within decision 5 |
| 9 | Plain-language requests ("start the project") | Routed to `/devteam:up` and `/devteam:down` through the routing block |

### Scope
**In scope:**
- An `environment` catalog in the committed `project.json`
- A machine-local approval record, written only by a hook
- A narrow start rule for sub-agents
- The consolidation listed below, with a regression test
- Spec, two ADRs and docs

**Out of scope:**
- Any record of what is running
- Changes to the existing provider ask rules
- Desktop app changes
- Deploy flows (`cicd-*`, `vps-linux`, `docker-prod`) and self-hosted tool setup (`skills/devops/sentry/references/configuration.md:148`)
- On-device mobile dev servers, third-party skills, and `/devteam:teardown` itself

### Approach

#### 1. Catalog (committed)
```json
"environment": {
  "modes": {
    "docker": {
      "inferred": false,
      "steps": [
        {"run": "cp .env.example .env", "phase": "setup", "source": "README.md"},
        {"run": "make up", "phase": "start", "source": "README.md"}
      ],
      "stop": [{"run": "make down", "source": "Makefile"}]
    },
    "local": {
      "inferred": true,
      "steps": [{"run": "npm run dev", "phase": "start", "service": "web", "cwd": "apps/web", "port": 5173, "source": "apps/web/package.json"}],
      "stop": []
    }
  },
  "sources": {"README.md": "sha256:…", "Makefile": "sha256:…", "apps/web/package.json": "sha256:…", "compose.yaml": null}
}
```
- It follows the `docker.compose_files` precedent (ADR-0085 § 1): additive, ignored by older CLIs, no schema bump.
- An empty `stop` means "searched, none documented", so `down` does not search again.
- It never stores approvals, preferences, PIDs, container names, compose project names, `.env` values, risk flags or wrapper bodies.
- The catalog is data, like any other repository file. `fresh` means "the sources did not change", not "this is safe".

| Alternative | Why rejected |
|---|---|
| Markdown document in `docs/development/` | A second copy of the README's run section; parsing and drift checks fall back to the model |
| Machine-local catalog | Not in the project; each teammate and machine starts over |

**Drift.** Only what matters is compared:

| Source | What is compared |
|---|---|
| Markdown | Fenced code blocks only |
| `package.json` | `scripts` only |
| `Makefile`, `justfile`, `Taskfile`, `Procfile` and similar | The whole file, with line endings normalised |
| Compose files | Presence only; the live preview reads their content |
| A new root run file or instruction file | Reported as `added` |

On drift, only the changed files are re-read, the difference is shown, and the catalog is recorded again. A new manifest in a nested folder is not detected; `/devteam:up refresh` covers it.

#### 2. CLI
| Leaf | Does | Writes |
|---|---|---|
| `devteam environment show --path P [--action start\|stop] [--mode M] [--service S]…` | Returns the catalog state (`absent`, `fresh`, `drifted`, `invalid`), the exact commands, a plan digest, `approved`, and `ask` (the reasons a question is required) | Nothing |
| `devteam environment record --path P --from <file\|->` | Validates the catalog from a file, or from stdin with `-`. Agents pass a file, so the command line is the plain form the ask rules match | `project.json`, under the lock `docker map` uses (`project-json-<project_id>`; `ensure` and `set_layout` do not take it, ADR-0085 § 6); never committed. Gets a provider ask rule, like `docker map --apply` (ADR-0085 § 7) |
| `devteam environment request --path P --action …` | Rebuilds the plan from the catalog and returns the exact option text | A pending request that expires in 30 minutes |
| `devteam environment forget --path P [--all]` | Revokes approvals | Removes entries only |

- No leaf grants an approval.
- `record` refuses multi-line or invisible characters, secret-looking values and paths outside the checkout. Its secret check is stricter than the shared redaction patterns, which skip very short flag values.
- Without `devteam` on `PATH`, today's flow runs: nothing is catalogued or remembered.

#### 3. Remembered approval

**What it is bound to.** One digest per action, with start and stop approved separately. It covers the checkout's real path, the mode, the service subset, the ordered commands with their `cwd`, and what each command form reaches. The supported forms are a closed list:

| Form | Bound content |
|---|---|
| `npm`, `pnpm`, `yarn` or `bun` script | The whole `scripts` block, so pre/post hooks and scripts called by name are included, plus `packageManager` and the runner config files (`.npmrc`, `.yarnrc*`, `pnpm-workspace.yaml`) |
| `make` target | The Makefile and every literal local `include`. A recipe whose only compose call is a plain `up`, `down` or `stop` also binds the compose content below |
| Compose | Project name, compose files, and for a start the preview's `config_digest`, every volume and network name behind `reuses_volumes` (the flag's `detail` is cut at 50 names and 500 characters, so the digest reads the full list), the published ports, and the contents of the Dockerfile of each `build` service |
| `preview_start` | The full `.claude/launch.json` entry that runs the same command. An entry holding only `name`, `runtimeExecutable`, `runtimeArgs` and `port`, the shape § Start writes itself, adds nothing to the digest |
| Direct command | Its literal text and arguments |

**Anything outside that list forces a question:**
- shell scripts, `just`, `task` and `Procfile`;
- shell operators or substitutions;
- in a Makefile: dynamic includes, `$(shell …)`, `!=`, `+` recipe lines or recursive `make`;
- a `build` service whose Dockerfile cannot be read inside the checkout;
- a package script or recipe that runs a shell script file or another runner;
- option text too long to show the commands in full.

**What it does not bind:** the application code, its config files, `.env` values used by native commands, installed dependencies, and the files a Dockerfile copies in. Today's confirmation does not cover those either. ADR-0127 says so.

**Compose risk flags.** `reuses_volumes`, `all_interfaces_port` and `build` are shown the first time and may then be covered by the approval. Every other flag always asks, `build_ssh`, `build_network_host` and `build_entitlements` included.

**Where it is stored.** `environment-approvals.json`, in the project's machine-local state directory, never committed, keyed by checkout. One file serves the project and its worktrees, and each worktree asks once for itself. A checkout can hold several approvals, because a stack started with kept volumes and one started without them are two different digests. The basename goes into `scripts/lib/devteam/paths.py:MACHINE_LOCAL_RECORDS`. These mirrors change in the same commit: the tuple's docstring, `CLAUDE-md/cli.md`, `CLAUDE-md/user-data.md` and `CLAUDE-md/machine-local-records.md`.

**Who writes it.** Only a PostToolUse hook, following the pattern of `scripts/hooks/post-tool-use/06-autopilot-consent.sh` and `scripts/lib/devteam/sprint_consent.py`:
1. The skill calls `request`. The CLI builds the option text from the catalog, with the commands and flags in it.
2. The user picks the fixed label `Run and remember on this machine` (or `Stop and remember on this machine`). `Run once` stays available. The label and the CLI's option text are used word for word, never translated; the question itself follows the user's language. Where a provider's options are bare strings, the option text goes in the question title, as `sprint_consent.py` already accepts.
3. The hook reads the structured answer. It stores the approval only when the label and description match the pending request exactly, and never for a sub-agent's payload (`agent_id`, or opencode's `parent_id`, which the plugin must start sending with the question answer).

| Enforced by code | Only skill prose |
|---|---|
| No CLI leaf grants an approval | The agent prints the commands |
| The hook accepts only an exact option the user picked | The agent calls `show` right before running, and runs exactly those commands |
| Any bound change makes the approval stop matching | The agent asks when `ask` is not empty |
| `docker up --apply` refuses a changed `config_digest` | The agent does not run `make up` directly |

The record skips a question; it does not block execution. The always-on part of the autopilot guard is extended to refuse direct writes to the record and direct calls to its hook entry point. Like the autopilot guard, it is best effort and not a barrier against a determined agent on the same OS account.

**What always asks, even with an approval:**
- a catalog that is absent, drifted or invalid;
- setup steps, including the `.env` copy;
- piping into a shell, `sudo`, downloads, writes outside the checkout, `rm`;
- any compose risk flag other than the three above;
- anything that removes volumes, images or data, which can never be remembered;
- stopping a native process this session did not start;
- a port or project name held by something else;
- several modes, when none is named and not exactly one is approved.

A compose stack attributed to this checkout by label may use a stop approval even when an earlier session started it.

**Provider prompts stay.** `devteam docker up --apply`, `docker down` and `docker stop` have ask rules on every provider, and these rules do not change. On those paths a remembered approval removes our question, and the provider still prompts once. The agent never switches to raw `docker compose` to avoid that prompt. Native commands and `make` have no rule of ours; the provider's own permission mode applies.

**When no question is asked,** the commands, their source and "approved on this machine on `<date>`" are still printed before running. `/devteam:up forget` revokes this checkout's approvals.

#### 4. Sub-agent start
A sub-agent that finds the containers stopped may start them only when **all** of these hold:
1. `devteam` is on `PATH` and the checkout is bound.
2. The catalog is `fresh` and its docker start is a single plain `docker compose up -d`: no wrapper, no setup step.
3. `devteam docker up --path <checkout> --json` succeeds on a local engine with a `config_digest`, and either its `risks` list is empty, or `devteam environment show --action start` reports `approved` for that exact start. A flag other than `reuses_volumes`, `all_interfaces_port` and `build` always means reporting back.
4. There is no name `conflict` and no refusal. That includes `shared_project_name`, `worktree_not_started`, `remote_include`, `config_unreadable`, `remote_context`, `config_changed`, `not_bound`, `compose_missing` and `no_compose`. `devteam docker project` reports the `conflict`; the `up` preview does not.

It then runs only `devteam docker up --apply --path … --project … --expect <digest>`. Otherwise it reports back and the main conversation handles it.

| Case | Behavior |
|---|---|
| No `devteam` | Never starts; reports back |
| Stop, restart, clean, named services | Never; it starts the whole stack only |
| `build:` contexts | The preview flags them. It starts only when the user's approval covers that exact start, Dockerfile contents included; otherwise it reports back |
| Volumes kept by an earlier `down` | The preview reports `reuses_volumes`. Same rule as `build:` |
| Any other flag | Reports back, always |
| Provider prompt | The user may answer it if the provider shows it. A denial or no answer is a "no", never retried another way |
| Autopilot | The run's permission hook denies approval prompts, so the start fails and is logged. The environment must be up before the run; the autopilot pre-flight gets a line for it |
| Parallel sub-agents | `docker up --apply` has no lock today. It gains one per compose project name, so a worktree's own stack is not blocked by the main checkout's: the second caller gets `up_in_progress`, waits a bounded time on `docker status`, and reuses the stack. Orchestrators are told to start it before parallel spawns |
| Approval record | A sub-agent reads it and never creates an entry |

Its report names the stack, services, ports and checkout, and says that the stack was left running and `/devteam:down` stops it.

#### 5. Flows
| Case | Behavior |
|---|---|
| First `up` | Full discovery and confirmation. The catalog is recorded only after the health check passes, with a note that the file is not committed |
| Next `up`, approved | `show` → reuse check → pre-flight → print → run. No docs read and no question from us |
| Next `up`, not approved | The same, with one question. Several modes appear as options of that question. Setup steps are offered separately, and recommended when `.env` is missing |
| `down` first | Same discovery, covering start and stop. It records after the stop, or when nothing is running. If the sources disagree about how to start, it records nothing and leaves that question to `up` |
| Cached start fails | Show the error and offer a rediscovery |
| Named services | Checked against catalogued names, or live compose services |
| Worktree | Uses its own `project.json` and its own approvals. Isolated stack names still come from `devteam docker project` |
| Visual Check Gate, layout capture, `release-qa` | Read the catalog and honor an approval, but never record the catalog |

**The § Stop sentence** (`skills/devops/local-environment/SKILL.md:102`) becomes: the catalog records how the project runs and the approval records what the user accepted. Nothing records what is running, so `down` still re-derives its targets each time. ADR-0081 § 5 holds.

### Consolidation
| File | Change |
|---|---|
| `skills/devops/local-environment/SKILL.md` | New § Catalog, § Remembered Approval and § Sub-agent Start; § Start step 1 and § Stop updated |
| `commands/up.md`, `commands/down.md` | Read the catalog first; record step; `up` accepts `refresh` and `forget` |
| `skills/devops/docker-dev/SKILL.md:21` | "Containers not running → follow `local-environment`: § Start in the main conversation, § Sub-agent Start in a sub-agent. Never a raw `docker compose up`" |
| `skills/devops/docker-dev/SKILL.md:150-163` | Remove the raw start and `down -v` recipes; keep `exec` and the explicit rebuild |
| `agents/devops-specialist.md:64` | The trigger only fires on a root `docker-compose.yml`. New row for any start, reuse or stop, Docker or not |
| `skills/shared/interaction-patterns/SKILL.md:442,466,468` | Resolve the command from the catalog, honor an approval, drop the raw `docker compose down` hint |
| `skills/shared/autopilot/SKILL.md` § Pre-flight | Environment up before the run |
| `skills/architecture/orchestration/SKILL.md` | One line: start the environment before parallel spawns that need it |
| `skills/shared/worktree/references/docker-isolation.md` | Scope sentence: it owns only isolated worktree stacks |
| `skills/integrations/supabase/SKILL.md:137-138` | Pointer line |
| `skills/shared/auto-routing/SKILL.md` | "Start or stop the project" runs `up` or `down`. The block is at its 50-line limit, so this extends an existing line and bumps the marker from v9 to v10. The v9 block is kept as `skills/shared/setup-health-check/references/legacy-routing-v9.md`, and `tests/test_planning_routing.py` pins the marker (corrected 2026-12-26: `main` took v9 first, for sprint orchestration) |
| `CLAUDE-md/authoring-standards.md:130` | The Local environment row covers the catalog, the approval, the sub-agent rule and the teardown boundary, and forbids raw start or stop elsewhere |
| No change needed | `skills/shared/interaction-patterns/references/layout-preview.md`, `skills/shared/release-qa/SKILL.md` and `skills/shared/worktree/references/branch-flow.md:165` already delegate or only warn. `commands/teardown.md` uses only the CLI's canonical forms. Category 15 of `skills/shared/setup-health-check/references/checks-list.md` is report-only |

### Steps
| # | Action | Files / Areas Affected | Complexity | Par. |
|---|---|---|---|---|
| 1 | `software-architect`: confirm teardown is merged into `main`; re-check the ADR numbers, the routing marker version and the cited lines, and correct this plan where they moved. Then write the spec with its contract, ADR-0126 (catalog) and ADR-0127 (remembered approval and sub-agent start) | this file, `docs/specs/local-environment-catalog.md`, `docs/specs/docker-integration-contract.md`, `docs/development/adrs/` | High | --- |
| 2 | `backend-developer`: `show`, `record`, drift, closed-form binding, ask rule for `record` | new `scripts/lib/devteam/environment.py`; `project.py`, `cli.py`, `compat.py`, `permissions.py` | High | A |
| 3 | `devops-specialist`: skill, commands and consolidation | The Consolidation table, except `CLAUDE-md/authoring-standards.md` | Medium | A |
| 4 | `backend-developer`: `request`, `forget`, approval record, hook, guard, `up_in_progress` lock | new `scripts/lib/devteam/environment_approval.py`, new `scripts/hooks/post-tool-use/06c-environment-approval.sh`; `paths.py`, `docker.py`, `cli.py`, `compat.py`, `scripts/lib/autopilot_guard.py`, `scripts/hooks/pre-tool-use/05b-autopilot-guard.sh`, `opencode/plugin/dev-team-agents.ts` (`parent_id` on the question answer) | High | --- |
| 5 | `backend-test-specialist`: tests | `tests/` | High | B |
| 6 | `technical-writer`: docs | `README.md`, `README.pt-BR.md`, `CHANGELOG.md`, `CLAUDE-md/{cli,commands,v3-store,hooks,user-data,machine-local-records,authoring-standards}.md`, `docs/wiki/security/untrusted-project-run-commands.md` | Medium | B |
| 7 | Last writer runs scoped tests, `agent-lint`, `size-limits`, `orphan-skill-scan` and `canonical-facts` | --- | Low | --- |
| 8 | **Scoped review**, with in-scope fixes and at most one re-review: `code-reviewer`, `security-specialist`, `software-architect`, `qa-specialist` | Touched hunks only | Medium | --- |

Complexity scale: Low = routine change | Medium = multiple touch points | High = architectural impact.
Par. column: steps sharing the same letter can run at the same time; `---` waits for the previous step.

**Tests in step 5:**
- **Catalog:** the round trip keeps other `project.json` keys and commits nothing; every refusal (symlink escape, `..`, Windows absolute paths, secrets, invisible characters); the drift matrix, including CRLF and README prose edits that stay `fresh`.
- **Binding:** changing each bound item alone makes the approval stop matching, with cases for volume names, ports and Dockerfile contents. Each unsupported form returns an `ask` reason. A start approval never satisfies a stop.
- **Flags:** `reuses_volumes`, `all_interfaces_port` and `build` can be covered after being shown. Every other flag returns an `ask` reason even with an approval.
- **Provenance:** a wrong label, edited description, expired request, sub-agent payload, quoted text or another tool's output stores nothing. The guard refuses direct writes.
- **Always-ask list:** one case per row.
- **Storage:** classified machine-local, excluded from the portable export, kept apart per worktree, removed by `forget`.
- **Sub-agent start:** `show` reports `approved` for a flagged start only when the approval covers that exact start; a changed Dockerfile, port or volume set, or any flag outside the three, does not. The lock and `up_in_progress` work. The skill text requires an empty `risks` list or that approval, sends every other flag back, and forbids stopping.
- **Providers:** payload shapes, ask rules and rendered commands, iterated over `ALL_PROVIDERS`. The existing Docker ask rules stay byte-identical.
- **Single point:** a scan fails on a raw local start or stop outside a named allowlist.

**Provider parity.** Claude, opencode and Codex are all in scope and none is excluded. They share the skill, commands and CLI. The new hook script runs under the existing PostToolUse dispatcher, which already receives the question tool's answers. Capture has known gaps, and in each one the user is asked every time: a session with no question tool; Codex Desktop's `request_user_input_async`, which can return before the user answers (`docs/specs/sprint-orchestration-contract.md`); and an answer that arrives only as text when the option text holds a double quote.

### Risks & Dependencies
- **Depends on:** `/devteam:teardown` merged into `main`. Met: the branch was cut from `main` at 5d3a8f0, after the merge.
- **Risk:** the first runs ask more than the user expects. **Mitigation:** the docs say when the question goes away. The first `up` has no catalog yet, so its question cannot be remembered; the second offers to remember it. A stack started again after its first `down` shows `reuses_volumes` for the first time, which is a new start to approve.
- **Risk:** a pulled change alters what an approved command does. **Mitigation:** a change in any bound file ends the approval; unbound application code is a documented limit.
- **Risk:** the binding parser misses an indirect path. **Mitigation:** a closed list of forms, everything else asks, and a security review.
- **Risk:** an agent forges an approval. **Mitigation:** hook-only capture plus the guard, best effort as stated.
- **Risk:** an edited catalog carries a hostile command. **Mitigation:** strict validation, the commands always printed, and an approval that no longer matches.
- **Risk:** a wrong first discovery is reused. **Mitigation:** `up` records only after a healthy start, plus `refresh` and the rediscovery offer.
- **Risk:** the user expects no prompt at all on Docker. **Mitigation:** the docs say that the provider prompt stays.
- **Assumption:** how each provider shows a sub-agent's permission prompt was not verified. The design treats silence as "no".
- **Assumption:** the slow part is reading and reasoning over the docs. It was not measured.

**Relation to teardown.** The features are complementary: `/devteam:down` stops the current checkout's environment, and `/devteam:teardown` removes what finished work left behind.
- **Files both change (teardown's edits are already in this branch):** `docker.py`, `cli.py`, `compat.py`, `permissions.py`, the Docker contract and tests, `CLAUDE-md/{cli,commands,authoring-standards}.md`, both READMEs, `CHANGELOG.md`, ADR-0032, ADR-0081 and the ADR index.
- **ADR numbers:** teardown holds 0125; this plan holds 0126 and 0127, both created in step 1.
- **Routing marker:** `main` is at v9 (sprint orchestration, merged 2026-12-26), so this plan takes v10.

### Definition of Done
- [ ] With unchanged sources, a second `up` or `down` reads no docs
- [ ] An approved native run asks nothing from us; an approved Docker run shows only the provider's prompt
- [ ] Every run prints its exact commands, asked or not
- [ ] Changing any bound item brings the question back
- [ ] Every always-ask case asks, even with an approval
- [ ] A sub-agent starts only a plain compose stack whose preview has no flags, or whose exact start the user's approval covers; it reports back on any other flag, never stops a stack, and reports what it started
- [ ] The existing provider ask rules are unchanged
- [ ] Two manual runs pass on a Docker fixture and a native fixture
- [ ] No raw local start or stop remains outside the allowlist
- [ ] ADR-0126 is accepted: refines ADR-0081 § 5, amends ADR-0032 and ADR-0085
- [ ] ADR-0127 is accepted: amends ADR-0081 (consent, `up_in_progress`) and ADR-0089 (guard)
- [ ] Machine-local mirrors and both READMEs are in sync
- [ ] Tests and linters pass, and the scoped review is closed

### Follow-ups outside this plan
- `skills/shared/worktree/references/docker-isolation.md:131` finalises worktrees with `compose down -v`. ADR-0125 rejects that form because it can also remove fixed-name volumes that another stack owns. Teardown has merged, so this can now use `devteam docker down --volumes --expect`.
- § Stop could use teardown's `devteam process list` and `devteam process stop` instead of `lsof` and `kill`.
