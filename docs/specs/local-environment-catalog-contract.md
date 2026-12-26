---
spec: local-environment-catalog.md
---

## Contract — Local environment catalog and remembered approval

Decision records: [ADR-0126](../development/adrs/0126-the-local-environment-catalog-lives-in-project-json.md) and [ADR-0127](../development/adrs/0127-remembered-environment-approvals-are-captured-by-a-hook-and-bound-to-what-runs.md).
Every `--json` body follows the envelope in `CLAUDE-md/cli.md` § The `--json` contract. Shapes are additive from the first release (ADR-0014). Docker terms, flags and refusals are those of `docker-integration-contract.md`; this file names them and does not redefine them.

### Interfaces

#### Rules for every leaf

- `--path <dir>` resolves the checkout as `devteam docker` does: a linked worktree is its own root. A path that is not a bound checkout exits 3, `not_bound`.
- Parsers use `allow_abbrev=False`.
- A command, path or detail in any output is sanitized. A refused value is never echoed; the field that held it is named instead.
- Reading executes nothing from the project except `docker compose config`, which the `devteam docker up` preview already runs.
- A path is relative with forward slashes, is not absolute on any platform (`paths.is_absolute_on_any_platform`), does not start with `~`, has no `..`, and resolves inside the checkout.

#### The `environment` key of `project.json` — covers S1, S3–S5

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
  "sources": {"README.md": "sha256:<64 hex>", "Makefile": "sha256:<64 hex>", "compose.yaml": null}
}
```

| Field | Type | Rule |
|---|---|---|
| `modes` | object, required | Keys from `docker`, `local`; at least one |
| `modes.<m>.inferred` | bool, required | `true` when the docs were silent and a manifest gave the command |
| `modes.<m>.steps` | array, required | 1 to 20 entries, in run order, at least one with `phase: "start"` |
| `modes.<m>.stop` | array, required | 0 to 20 entries. Empty means "searched, none documented" |
| `run` | string, required | One line, 1 to 500 characters, no control or invisible character, no secret-looking value |
| `phase` | string, required in `steps`, refused in `stop` | `setup` or `start` |
| `source` | string, required | A key of `sources` |
| `service` | string, optional | The Docker service pattern `^[a-zA-Z0-9][a-zA-Z0-9._-]*$` |
| `cwd` | string, optional | A path to a folder; absent means the root |
| `port` | integer, optional | 1 to 65535 |
| `sources` | object, required | Path → fingerprint, at most 50. `null` for a compose file, whose presence alone is compared |

An unknown key anywhere in the block is refused. The key is additive: `project.SCHEMA` does not change, and a CLI that does not know it keeps it.

**Never stored:** approvals, preferences, PIDs, container or compose project names, `.env` values, risk flags, script or recipe bodies.

**Fingerprints.** `sha256:` plus the hex digest of:

| Source | Bytes hashed |
|---|---|
| Markdown (`.md`) | The fenced code blocks, fence lines included, in order, with LF line endings. A closing fence is indented at most 3 columns past its opening one. In `CLAUDE.md` and `AGENTS.md`, what devteam manages is left out first: a `<!-- devteam:plugin <name> -->` block with its end marker, and a shipped rule block copied exactly. An unterminated, repeated, altered or fenced marker excludes nothing |
| `package.json` | Canonical JSON (sorted keys, no spaces) of `scripts` |
| Any other run file | The whole file with LF line endings |

**Watched root files.** `record` adds to `sources` every one of these that exists at the root, used or not, so one that appears later is `added`: `README*`, `CLAUDE.md`, `AGENTS.md`, `package.json`, `Makefile`, `makefile`, `GNUmakefile`, `justfile`, `Justfile`, `.justfile`, `Taskfile.yml`, `Taskfile.yaml`, `Procfile`, and the compose files and override of `docker.py` (`COMPOSE_FILES`, `OVERRIDE_FILE`). `docs/project.md` is watched the same way. A file that is only watched is skipped when it resolves outside the checkout, and so is a `README*` that is no text document (accepted: no extension, a language suffix such as `README.pt-BR`, or `.md`, `.markdown`, `.rst`, `.txt`, `.adoc`). A new watched Markdown file with no code block of the project's own is not `added`. A source is read up to 1 MiB; a larger or unreadable one refuses `record` and is drift for `show`.

#### `devteam environment show --path P [--action start|stop] [--mode docker|local] [--service S]…` — covers S6–S8, S11–S15, S21–S28, S33, S39, S40 — new, read-only

Without `--action` it reports only the catalog: `mode` to `preview` are `null` or empty, and `ask` holds only catalog reasons.

- **Response**:

| Field | Type | Meaning |
|---|---|---|
| `path` | string | The checkout |
| `state` | string | `absent`, `fresh`, `drifted`, `invalid` |
| `invalid_reason` | string \| null | Sanitized reason, only when `invalid` |
| `changed`, `added`, `removed` | string[] | Paths that caused `drifted`, sorted |
| `modes` | `[{mode, inferred, services, approved}]` | Every catalogued mode; `approved` is `null` without `--action` |
| `action`, `mode` | string \| null | As requested or resolved |
| `services` | string[] | The requested subset, sorted; `[]` means all |
| `commands` | `[{run, cwd, source, service, port, form, bound_files}]` | What would run, in order. `form` is `null` for an unsupported command. `bound_files` lists the paths whose contents are in the digest |
| `setup` | `[{run, cwd, source, risks}]` | Setup steps of the mode. Never part of `commands` or of an approval. `risks` is `[{reason, detail}]` with the `risky_shape` and `removes_data` found in the step |
| `flags` | `[{service, flag, detail}]` | The preview's `risks` for a compose start; for a compose stop only `provider` and `privileged_hook`; else `[]` |
| `preview` | `{project, config_digest}` \| null | The compose project the digest binds and the sha256 of its configuration: from the `devteam docker up` preview for a start, read with `compose config` for a stop |
| `plan_digest` | string \| null | 64 hex; `null` when `ask` holds a reason that prevents binding |
| `approved` | bool | A stored approval has this `plan_digest` for this checkout, action, mode and services |
| `approved_at` | string \| null | ISO-8601 UTC |
| `ask` | `[{reason, detail}]` | Every reason a question is required, in the order of the table below. Empty means none |

- **The one rule for callers**: run without a question only when `approved` is true **and** `ask` is empty. A stored approval does not remove a reason from `ask` other than `not_approved`.
- Exit 0 for every catalog state. Docker being unavailable is a reason in `ask`, not an error.
- **Mode resolution**: `--mode`; else the only mode; else the only mode approved for this action; else `mode_required`.
- **Services** are checked against the catalogued names, or the compose services of the preview. A subset narrows `commands`: the steps tagged with those services are kept, or the names are appended to a single plain `docker compose up -d` or `stop`. A command that cannot be narrowed gets `unsupported_form`.
- **Default stop.** With an empty `stop`, `commands` holds one entry with `source: null`: in `docker` mode, `docker compose down` for this checkout's compose project; in `local` mode, `run: null` and `form: "session_process"`, which covers only a process this session started and is bound to the mode's start commands.
- **Errors**: an unknown `--mode` or `--service` → 2, `unknown_mode` or `unknown_service`, with `details.valid`.

**`ask` reasons**

| Reason | When | Can be remembered |
|---|---|---|
| `catalog_absent`, `catalog_drifted`, `catalog_invalid` | The catalog is not fresh | No |
| `mode_required` | Mode resolution found no single mode | After choosing one |
| `setup_needed` | The mode has setup steps, `.env` is missing and a template is present | After setup |
| `unsupported_form` | The command, or something it reaches, is outside the closed list below | No |
| `risky_shape` | A command, script or recipe pipes into a shell, uses `sudo`, downloads, writes outside the checkout or runs `rm`; `detail` names which | No |
| `removes_data` | It removes volumes, images, databases, caches or `.env` | No |
| `risk_flag` | A compose flag other than the three coverable ones; `detail` is the flag. One entry per flag | No |
| `unreadable_dockerfile` | A `build` service's Dockerfile cannot be read inside the checkout, or its context or an additional context is not an absolute local path once Compose resolved it (it is then remote); `detail` is the service | No |
| `compose_files_differ` | The command's own `-f` files are not the Discovery files the CLI would use, or a command without `-f` runs in another folder than that of the first compose file, whose `.env` the preview read | No |
| `project_conflict` | `devteam docker project` reports a `conflict`; the command's own project name differs from that project's, or names one this checkout does not own; or a stop targets a name another checkout uses | No |
| `preview_refused` | The `up` preview, or the reading of a stop's configuration (`config_unreadable`, `remote_include`), was refused; `detail` is its `details.reason`. A compose command under a remote Docker context always carries `remote_context`, and has no `plan_digest` | No |
| `engine_unavailable` | The engine did not answer; `detail` is `engine.reason` | No |
| `not_approved` | No stored approval has this digest; omitted when `plan_digest` is `null`, because another reason is then present | Yes |

A **start** whose command names a project this checkout does not own reports `preview_refused` with `unknown_project`, because the `up` preview refuses the name; the **stop** reports `project_conflict`. Both always ask and cannot be remembered.

Checks only the skill can make are live and are not in `ask`: a port held by something else, and a native process this session did not start. They ask too (S27).

**Command forms and what the digest binds**

| `form` | Accepted shape | Bound |
|---|---|---|
| `package_script` | `npm run <s>`, `npm start`, `pnpm [run] <s>`, `yarn [run] <s>`, `bun run <s>`, with literal arguments; before `--` the only options are `--silent`, `-s`, `--quiet` and `--if-present` | The `scripts` block and `packageManager` of the `package.json` in `cwd`, and `.npmrc`, `.yarnrc`, `.yarnrc.yml`, `pnpm-workspace.yaml`, `.pnpmfile.cjs`, `bunfig.toml` and `.bunfig.toml` in every folder from `cwd` up to the root, absent ones included |
| `make_target` | `make <target>` with literal `VAR=value` arguments, reaching no Docker Compose call | The Makefile and every literal local `include` |
| `compose` | `docker compose [-p <n>] [-f <f>]… up -d [<service>…]` or `down`, or `stop [<service>…]`; no other option. Every named service, and what it depends on, is in the previewed configuration (one behind a profile is not) | Project name, compose file paths and `config_digest`, for a start and for a stop. For a start also: every volume and network name behind `reuses_volumes` in full, the published ports, and the contents of each `build` service's Dockerfile |
| `direct` | One program with literal arguments that is not a known runner (`poetry`, `composer`, `npx`, `uv run` and similar) or a shell, takes no inline code and is not given as a path. A wrapper around another program (`doppler`, `dotenv`, `strace` and similar) is not accepted, nor is an argument that names a runner, shell, package manager, `make` or `docker` | The text itself |
| `session_process` | The default local stop | The mode's start commands |

- Everything else is `unsupported_form`: a shell script file, a known runner, a shell, a wrapper around another program, a program named in the arguments, inline code, a program given as a path, `just`, `task`, `Procfile`; a shell operator or substitution in `run`; in a Makefile, a dynamic include, `$(shell …)`, `!=`, a `+` recipe line, a recursive `make` or any Docker Compose call; and a package script or recipe that runs a shell script file, another runner or compose. Operators inside a package script's own body are allowed, because the body is bound.
- **A `make` command that reaches Docker Compose is `unsupported_form`, for a start and a stop, whatever the recipe:** make gives compose an environment of its own that no preview shows. A step that reaches compose after a command that is not `echo`, `printf`, `true`, `:`, `pwd`, `ls` or `docker compose` is `unsupported_form` too.
- **Also unsupported:** `.ONESHELL`; a target that holds `$`, `*`, `?` or `[`, or a variable name that holds `$`; a rule whose target is a Makefile or include that make reads (a `%` rule whose recipe is only `:` is accepted); `SHELL` or `.SHELLFLAGS` assigned in any form; a package script whose folder is reached through a symlink; in a package script body, a package manager after a `cd` on an earlier line.
- `risky_shape` and `removes_data` are looked for in `run` and in every bound script and recipe the command reaches. `removes_data` includes `git clean` (global options before `clean` included), `supabase db reset`, `database drop` and `dropDatabase`.
- **`launch.json`.** When an entry of `.claude/launch.json` runs the same command, its full content is bound too. An entry holding only `name`, `runtimeExecutable`, `runtimeArgs` and `port`, all matching the catalogued step, binds nothing more, because that is the entry § Start creates. A matching entry whose `name` another entry also has is `unsupported_form`.
- **`plan_digest`** is the sha256 hex of the canonical JSON of `{v: 1, checkout, action, mode, services, commands}`, where `checkout` is the realpath and each command is `{run, cwd, form, bound}`.

#### `devteam environment record --path P --from <file|->` — covers S1–S3, S5, S49 — new, write

- **Canonical form**: literal argv begins `["environment", "record"]`; else 2, `non_canonical`. `--from` names a JSON file, or `-` for stdin. Agents pass a file: a pipe or heredoc would put other words in front of the prefix the ask rules match.
- **Request**: `{modes, sources}` as above, with `sources` a list of paths. The CLI computes the fingerprints and adds the watched files. At most 256 KiB.
- **Write**: replaces the whole `environment` key and keeps every other key. Atomic, under `store_lock("project-json-<project_id>")`, the lock `docker map` takes. Never committed.
- **Response**: `{path, project_file, state: "fresh", modes: [string], sources: [string], changed: bool, committed: false}`. `changed: false` when the stored catalog was already equal, and then nothing is written.
- **Errors** (2 unless noted; nothing is written; `details.field` is a path such as `modes.docker.steps[1].run`):

| `details.reason` | When |
|---|---|
| `non_canonical` | See above |
| `invalid_json` | Not a JSON object, or over the size limit |
| `invalid_catalog` | A rule of the field table is broken |
| `invalid_text` | A line break, control or invisible character |
| `secret_value` | A secret-looking value. Stricter than `tasks.redact`: any non-empty value attached to a password, token, secret or key option or variable, however short, and any `-p<value>`. A bare variable reference (`$DB_PASSWORD`) is not a secret, but makes the form unsupported |
| `invalid_path` | A path rule is broken |
| `source_unreadable` | A listed source is missing, too large or unreadable. The message names the file, as `invalid_path` does for a source that resolves outside the checkout |
| `not_bound` (3) | See above |

A lock timeout exits 4 as elsewhere.

#### `devteam environment request --path P --action start|stop [--mode M] [--service S]…` — covers S16, S18, S29 — new, writes a pending request

- Rebuilds the plan exactly as `show` does. It takes no command text from the caller.
- **Response**: `{path, action, mode, services, plan_digest, already_approved, label, option_text, expires_at}`.
  - `label`: `Run and remember on this machine` for `start`, `Stop and remember on this machine` for `stop`.
  - `option_text`: one line in English, at most 600 characters: the checkout, action, mode, the compose project name when compose is reached, every command in order with its folder, every flag with its detail, and `ref <first 12 hex of plan_digest>`.
  - With `already_approved: true`, nothing is written and `label`, `option_text` and `expires_at` are `null`.
- **Use**: the option's label is `label` and its description is `option_text`, both word for word. Where a provider's options are bare strings, `option_text` is the question's title. The plain choice next to it is `Run once` (or `Stop once`).
- A pending request expires after 30 minutes. A new one for the same checkout, action, mode and services replaces the old.
- **Errors** (4, nothing is written): `catalog_not_fresh` with `details.state`; `not_rememberable` with `details.ask`, when `ask` holds anything besides `not_approved`; `option_too_long`. `unknown_mode`, `unknown_service` → 2; `not_bound` → 3; an approval record that cannot be read → 3, `record_unreadable`.

#### `devteam environment forget --path P [--all]` — covers S32 — new, write (removes only)

- Removes the approvals and pending requests of this checkout; with `--all`, those of the project's every checkout and worktree. It works when the catalog is absent or invalid, and replaces an unreadable record with an empty one.
- **Response**: `{path, all, removed, pending_removed}`; zero is success. **Errors**: `not_bound` → 3.

#### The capture hook — covers S16–S20, S50, S51

- `scripts/hooks/post-tool-use/06c-environment-approval.sh`, run by the existing PostToolUse dispatcher on every provider. It leaves on a bash test unless the tool is a question tool and the payload holds `and remember on this machine`. It always exits 0 and prints nothing.
- It stores an approval only when all of these hold:
  1. the payload is a question tool's result with the user's final answer, read by the rules of `autopilot.chosen_consent_for`;
  2. none of `agent_id`, `agentId` and `parent_id` is present, and neither is `parent_unresolved`;
  3. the chosen label is exactly one of the two labels, after removing one trailing recommendation suffix;
  4. exactly one option of that question has that label, and its description (or the question's title, for bare-string options) equals the `option_text` of exactly one pending request that has not expired and whose label is the chosen one.
- It stores the pending request's digest, never one computed again, and removes the request (S18). Any other answer to that question removes the pending request it showed and stores nothing.
- **opencode**: the plugin sends `parent_id` with the question answer, as it does with other calls. When neither a successful `client.session.get` nor a session event with a `parentID` field told whether the session has a parent, it sends `parent_unresolved: true` instead, and nothing is stored. Autopilot consent ignores that field. On opencode 2.x (ADR-0129) a lookup that returns anything but the asked session counts as failed. For a session known to have no parent it sends `parent_known: true`. The capture treats a payload as opencode's when the dispatcher's `DEVTEAM_PROVIDER` says so or the payload has `sessionID`, and stores nothing from one without `parent_known: true`, so an older plugin's answers are never stored. Claude and Codex payloads need no statement.
- **Guard**: the always-on rules of the autopilot guard also cover this record's file name and the hook's entry point, for shell and file tools. Best effort, as ADR-0089 states.
- **Known gaps**, all ending in "ask again": no question tool in the session; a payload sent before the final answer (Codex Desktop's `request_user_input_async`); an answer that comes only as text while the option text holds a double quote.

#### `devteam docker up --apply`: `up_in_progress` — covers S38

Defined in `docker-integration-contract.md` § `devteam docker up`. The caller polls `devteam docker status --path P --json` every 10 seconds for at most 5 minutes. When the services run, it reuses the stack; otherwise it reports back. It never starts the stack another way.

#### Sub-agent start — covers S34–S37 — skill `local-environment` § Sub-agent Start

In order, stopping and reporting back at the first that fails:

1. `devteam environment show --path P --action start --mode docker --json`: `state` is `fresh`, `setup` is empty, and `commands` is one `compose` entry that is `docker compose up -d` with no service.
2. No reason in `ask` other than `not_approved`.
3. `flags` is empty, or `approved` is true.
4. `devteam docker up --path P --json`: succeeds on a local engine, its `config_digest` equals `preview.config_digest`, and its `risks` equal `flags`.
5. `devteam docker up --apply --path P --project <project> --expect <config_digest>`.

#### Classification and ask rules — covers S49

| Leaf | `compat.py` | Ask rule |
|---|---|---|
| `environment show` | `READ_ONLY` | none |
| `environment record` | `MUTATING` | `devteam environment record`, same form as `docker map --apply` on every provider |
| `environment request` | `STORE_NEUTRAL` | none |
| `environment forget` | `STORE_NEUTRAL` | none |

`show`, `request` and `forget` join `NEEDS_MACHINE_LAYOUT`. No declared store shape is added, so ADR-0118's release order does not apply. The existing Docker rules stay byte-identical.

### Schema

`environment-approvals.json` in the project's machine-local folder in the store, keyed by the main checkout's project, shared by its worktrees. Its basename joins `paths.MACHINE_LOCAL_RECORDS`. Written atomically under a lock beside it.

```json
{
  "schema": 1,
  "approvals": {
    "/abs/checkout": [
      {"action": "start", "mode": "docker", "services": [], "plan_digest": "<64 hex>",
       "flags": [{"service": "app", "flag": "build", "detail": "."}],
       "provider": "claude", "approved_at": "2026-12-25T12:00:00Z", "machine_id": "<uuid>"}
    ]
  },
  "pending": [
    {"checkout": "/abs/checkout", "action": "start", "mode": "docker", "services": [], "plan_digest": "<64 hex>",
     "flags": [], "machine_id": "<uuid>", "label": "Run and remember on this machine", "option_text": "…",
     "created_at": "2026-12-25T11:58:00Z", "expires_at": "2026-12-25T12:28:00Z"}
  ]
}
```

- A checkout keeps at most 20 approvals; the oldest goes first. Approvals do not expire. Expired pending requests are dropped on the next write.
- A record that is unreadable, or has a higher `schema`, approves nothing. Only `forget` replaces it.
- `machine_id` is `paths.machine_id()` when the entry was written. An approval or a pending request whose value is missing, malformed or not this machine's current id approves nothing. Reading never creates a machine id, and an id recorded by another host does not count as current.

### Error Format
The CLI envelope and exit codes in `CLAUDE-md/cli.md`: 2 usage, 3 environment, 4 conflict. `details.reason` is one of the values listed above for each leaf.

### Dependency Order
1. Catalog: validation, fingerprints, `show` without approvals, `record`, its ask rule and `compat.py` rows.
2. Binding and `ask`, which read the `devteam docker` preview.
3. The approval record, `request`, `forget`, the capture hook, the guard and the opencode plugin field; `up_in_progress` in `docker.py`.
4. The skill and commands. Their text can be written beside step 1, and works only once steps 1 to 3 have landed.

### Open Points
- none

### Amendment Log
- 2026-12-25 | backend-developer | § `environment show`: a `--service` subset narrows `commands` or gets `unsupported_form`; `form` is `null` for an unsupported command; `not_approved` is omitted when `plan_digest` is `null`; a make recipe may also hold a plain `stop`; `direct` excludes known runners, shells, inline code and programs given as a path | the user decided the five points step 2 found open
- 2026-12-25 | backend-developer | § `ask`: a remote Docker context gives `preview_refused` with `remote_context` and no digest; `project_conflict` covers the wider name clashes; § Command forms: wrappers and arguments that name a runner are `unsupported_form` | the user chose to ask in both cases, since the digest does not name the engine and a name clash can act on another checkout; a wrapped script would be left unbound
- 2026-12-25 | backend-developer | § Schema: the record lives in the store's machine-local project folder for every project layout | an older layout's state folder lies inside the checkout, where a clone could carry someone else's approval
- 2026-12-26 | backend-developer | § Schema: approvals and pending requests carry `machine_id` and count only while it is this machine's id | user decision
- 2026-12-26 | backend-developer | § The capture hook: opencode sends `parent_unresolved: true` when a session's parentage is unknown, and nothing is stored | review finding: a failed session lookup let a child session's answer pass as the user's
- 2026-12-26 | backend-developer | § The capture hook: the opencode 2.x adapter reports a lookup that returns no session, or another one, as failed; the routing marker is v10, since `main` took v9 | merge of `main`: the adapter read an empty lookup as a top session
- 2026-12-26 | backend-test-specialist | § `ask`: a start naming a project this checkout does not own reports `preview_refused` with `unknown_project`; the stop reports `project_conflict` | user decision
- 2026-12-26 | backend-developer | § `environment show`: a compose stop reads the configuration and binds `config_digest`, returns `preview` and the `provider`/`privileged_hook` flags; `option_text` names the compose project | user decision: any compose change asks again before a stop
- 2026-12-26 | backend-developer | § The capture hook: an opencode payload must say `parent_known: true` | user decision: the plugin states parentage
- 2026-12-26 | backend-developer | § Fingerprints and watched files: devteam's own blocks are not drift | user decision
- 2026-12-26 | backend-developer | § `environment show` and § Command forms: allowlist of package manager options; environment differences, `.ONESHELL`, remade makefiles, profiled services, remote build contexts and duplicate launch names ask; runner configs bind up to the root; setup steps carry `risks` | final review: each let a stored approval cover something else than what runs
- 2026-12-26 | backend-developer | § Command forms: a `make` command that reaches compose is never remembered; computed or wildcard targets, symlinked script folders and compose run outside its file's folder ask | user decision and re-review
- 2026-12-26 | backend-developer | § `environment show`: `env_file_outside_checkout` is a flag that always asks | user decision
