# ADR-0032: Bind writes provider-native ask rules for integration writes

**Date:** 2026-10-02
**Status:** Accepted
**Deciders:** dev-team-agents maintainers
**Relates to:** [ADR-0031](0031-agents-call-integration-apis-through-a-cli-proxy-that-holds-the-token.md) (closes the gap its Threat model names), [ADR-0022](0022-delegated-provider-installers-own-files-not-directories.md), [ADR-0007](0007-global-core-and-data-store-replacing-per-project-vendored-install.md)

## Context

ADR-0031 lets agents call an integration's API through `devteam integration call`. A write needs
`--allow-write`, but that flag is passed by the agent it guards. A prompt injection in an API
response can talk the agent into skipping the `AskUserQuestion` step the skill requires, and the
write then runs.

What closes that gap is a confirmation the agent cannot give itself: the provider's own approval
prompt. A hook cannot deliver it portably. The only hook signal all three providers honour is a
block (exit 2). Codex parses `permissionDecision: "ask"` but does not support it, and a decision it
does not recognise reportedly fails open. Each provider does, however, have a native permission rule
that prompts.

| Provider | Native rule | Matching | Where |
|---|---|---|---|
| Claude Code | `permissions.ask` | `*` anywhere; deny > ask > allow, so an ask beats a broader allow; still prompts in `bypassPermissions` | `.claude/settings.json` (project rules need no trust dialog) |
| opencode | `permission.bash` → `"ask"` | `*` anywhere; **the last matching key wins** | `opencode.json` / `.opencode/opencode.json` |
| Codex | `prefix_rule(..., decision="prompt")` | **prefix only**, token alternatives, no wildcard; the strictest decision wins | `.codex/rules/*.rules`, loaded **only for a trusted project** |

## Decision

### 1. The rules are written wherever the framework already wires a provider

| Provider | Who writes it | What is written | Removed by |
|---|---|---|---|
| claude | `bind`/`sync` through `hooks.wire` (the same `settings` manifest record as the hooks); the v2 `install.sh` | Ask rules merged into `permissions.ask` | `hooks.unwire`: the exact strings only |
| opencode | `install-opencode.sh`, after the `command` merge | Ask rules as the **last** `permission.bash` keys, re-appended on every run so they stay last | `unwire_opencode_commands`: the exact keys only |
| codex | `install-codex.sh` | `.codex/rules/devteam.rules`, a whole file of ours: an owned target in the ADR-0022 ledger | `unbind`, with the other owned files |

The rule text and the merges live in one module, `scripts/lib/devteam/permissions.py`. The bash
installers reach it through `scripts/lib/permission_rules.py`. A file that is not strict JSON, or
whose `permissions` / `permission.bash` has a shape we cannot merge into, is refused with exit 4 and
left untouched. The user's own rules are never edited.

### 2. The CLI fixes the form of a write

Codex can only match a prefix, so every rule keys on the method as the fourth word:
`devteam integration call <name> <METHOD>`. `call` refuses a `POST`, `PUT`, `PATCH` or `DELETE`
whose command line does not start that way. That rules out an option before the method and a
lower-case method, which would otherwise walk past the Codex rule. Reads keep any form.

On Claude and opencode, the rules also match `--allow-write` anywhere, as a second net.

### 3. `doctor` reports when a write would not ask

`devteam doctor` adds a `permissions` finding per bound provider:

- **Claude:** our rules are missing from `.claude/settings.json`.
- **opencode:**
  - our rules are missing;
  - a key listed after ours, which would override them;
  - an agent with its own `permission.bash`, which takes precedence over the global rules.
- **Codex:**
  - the rules file is missing or out of date;
  - the project is not trusted in `~/.codex/config.toml`, so Codex ignores the file.

### 4. The agent's own confirmation stays

The skill keeps its `AskUserQuestion` step. That step shows the before → after effect, which a
provider prompt cannot. The provider prompt is now the gate that does not depend on the agent.

## Consequences

- **Claude Code:** a write prompts the user in the provider's own dialog, even in `bypassPermissions`
  mode. A non-interactive `-p` run with permissions skipped denies the call instead.
- **opencode:** a write prompts. Answering "always" approves the pattern for the rest of the session,
  which is opencode's behaviour and not ours to change.
- **Codex:** a write prompts in a trusted project under `on-request`. `approval_policy = never`
  rejects it, which is the safe side. Whether `--dangerously-bypass-approvals-and-sandbox` skips
  prompt rules is **unverified**.
- **Not a sandbox.** A command spelled another way passes every provider's rule: `bash -c '…'`, the
  CLI run by path, `python3 …/devteam`. The providers' own documentation says this of every such
  rule. The CLI's form check, the forbidden endpoints of ADR-0031 and the audit line still apply.
- **Breaking change:** `call` no longer accepts a write in any form other than the canonical one. It
  shipped in no release before this one.
- **Adding a provider:** a new provider needs its own native rule. The tests key every per-provider
  map by `ALL_PROVIDERS`, so a provider added without one fails them.

## Amendments

- **2026-11-28** — `devteam workflow run` joins the ask rules on every provider (Claude `Bash(devteam workflow run)` and
  `Bash(devteam workflow run *)`, the same two keys in opencode's `permission.bash`, a second `prefix_rule(decision = "prompt")`
  on `devteam workflow run` in Codex). It creates a GitHub repository and pushes through the stored token, so it is an external
  write like the ones above ([ADR-0073](0073-the-cli-owns-project-workflows-and-runs-provider-commands-unattended-for-the-app.md)).
  `workflow list`, `preflight`, `status` and `artifact` are read-only and do not prompt; `export` writes one local file where the user said and does not prompt either. An existing install gets the rule on its
  next `devteam sync` or installer run; unbind removes it with the others. The CLI runs that one form only: a command line that does not start with `workflow run` is refused (ADR-0073 section 4), which is what keeps Codex's prefix rule reliable. Inside a workflow's own Codex session the rule file is not loaded (`--ignore-rules`, so that no allow rule of the user's can approve an unsandboxed command); a `workflow run` started from there could not create a repository or push anyway, because that sandbox has no network.
- **2026-11-30 — `devteam docker` writes.** `devteam docker stop` and `devteam docker clean --apply` join the ask rules on every provider (Claude `permissions.ask` and opencode `permission.bash` with the `X` / `X *` pair, a Codex `prefix_rule(decision = "prompt")` on `["devteam", "docker", "stop"]` and `["devteam", "docker", "clean", "--apply"]`). They stop or remove containers, networks and, for an orphan worktree stack only, volumes on the user's engine, so they are put before the user like the external writes above. The read subcommands do not prompt, and a `clean` without `--apply` only previews. The CLI refuses either write when the literal command line does not start with `docker stop` / `docker clean --apply`, and builds those parsers with `allow_abbrev=False`, which keeps Codex's prefix rule reliable ([ADR-0081](0081-devteam-docker-attributes-compose-stacks-to-bound-checkouts-by-label-and-never-acts-on-what-it-cannot-attribute.md)).
- **2026-11-30 — `devteam docker up --apply` and `devteam docker down`.** Both join the ask rules on every provider: Claude `permissions.ask` and opencode `permission.bash` with the `X` / `X *` pair for `devteam docker up --apply` and `devteam docker down`, and a Codex `prefix_rule(decision = "prompt")` on `["devteam", "docker", "up", "--apply"]` and `["devteam", "docker", "down"]`. They start or remove containers and networks of one attributed stack on the user's engine, which the user decided to allow from the CLI and the app ([ADR-0081](0081-devteam-docker-attributes-compose-stacks-to-bound-checkouts-by-label-and-never-acts-on-what-it-cannot-attribute.md) amendment of the same date). `devteam docker up` without `--apply` only previews and matches no rule. The CLI refuses either write when the literal command line does not start with `docker up --apply` (when `--apply` is parsed) or `docker down`, with `allow_abbrev=False`, so `--apply` placed later in the line or abbreviated cannot slip past Codex's prefix match. An existing install gets the rules on its next `devteam sync` or installer run; unbind removes them with the others.
- **2026-12-01 — `devteam git cleanup --apply` and `devteam docker map --apply`.** Both join the ask rules on every provider: Claude `permissions.ask` and opencode `permission.bash` with the `X` / `X *` pair, and a Codex `prefix_rule(decision = "prompt")` on `["devteam", "git", "cleanup", "--apply"]` and `["devteam", "docker", "map", "--apply"]`. The first deletes local branches and linked worktrees and, through the connected GitHub integration, merged branches on the remote; that remote deletion runs only inside the same apply form, so the one rule covers it ([ADR-0084](0084-devteam-git-cleanup-removes-stale-branches-and-worktrees-after-a-preview-and-an-explicit-confirmation.md)). The second writes the committed `project.json` ([ADR-0085](0085-compose-files-outside-the-project-root-are-mapped-in-project-json-and-stacks-are-attributed-to-the-deepest-containing-checkout.md)). A `git cleanup` or `docker map` without `--apply` only previews or reads and matches no rule. The CLI refuses either write when the literal command line does not start with `git cleanup --apply` or `docker map --apply`, with `allow_abbrev=False`. An existing install gets the rules on its next `devteam sync` or installer run; unbind removes them with the others.
- **2026-12-06 — `devteam workflow history` and `devteam workflow outputs`.** Both are read leaves ([ADR-0094](0094-the-cli-keeps-a-machine-local-run-history-and-the-app-queues-tool-runs-for-a-busy-project.md)) and match no rule on any provider. They join the workflow reads the 2026-11-28 amendment lists, and the Codex `workflow run` rule names them among its `not_match` examples. No rule is added or changed.
- **2026-12-25 — `devteam process stop`.** It joins the ask rules on every provider: Claude `permissions.ask` and opencode `permission.bash` with the `X` / `X *` pair, and a Codex `prefix_rule(decision = "prompt")` on `["devteam", "process", "stop"]`. It sends SIGTERM to local processes of a bound checkout ([ADR-0125](0125-devteam-teardown-reuses-git-cleanup-and-docker-and-adds-a-narrow-local-process.md)). `devteam process list` only reads and matches no rule. The CLI refuses a stop whose literal command line does not start with `process stop`, with `allow_abbrev=False`. The existing `devteam docker down` rule also covers its new `--volumes` form.
- **2026-12-25 — `devteam temp clean --apply`.** Same form on every provider, on `["devteam", "temp", "clean", "--apply"]`. It deletes temporary session folders (ADR-0125). `devteam temp list` matches no rule, and the CLI refuses a clean whose command line does not start with `temp clean --apply`.
- **2026-12-25 — `devteam environment record`.** It joins the ask rules on every provider: Claude `permissions.ask` and opencode `permission.bash` with the `X` / `X *` pair, and a Codex `prefix_rule(decision = "prompt")` on `["devteam", "environment", "record"]`. It writes the environment catalog into the committed `project.json` ([ADR-0126](0126-the-local-environment-catalog-lives-in-project-json.md)). `devteam environment show`, `request` and `forget` match no rule: the first reads, the second writes a pending request that authorizes nothing, and the third only removes approvals. The CLI refuses a record whose literal command line does not start with `environment record`, with `allow_abbrev=False`. The existing rules do not change.
- **2026-12-26 — `devteam docker shared` writes.** Decided in [ADR-0131](0131-isolated-worktree-stacks-share-data-services-through-a-separate-compose-project.md). `up --apply`, `recreate --apply`, `release --apply` and `down --apply` under `devteam docker shared` join the ask rules on every provider: Claude `permissions.ask` and opencode `permission.bash` with the `X` / `X *` pair, and a Codex `prefix_rule(decision = "prompt")` on `["devteam", "docker", "shared", "<leaf>", "--apply"]`. They start, recreate or stop containers that other worktrees use, or drop a database. `plan`, `status` and the previews match no rule. The CLI refuses a write whose literal command line does not start with that form, with `allow_abbrev=False`. The existing `docker` rules do not change and do not match these commands.
- **2026-12-27 — `PowerShell(...)` ask rules.** Each rule that writes `Bash(...)` also writes `PowerShell(...)` for the same command, so a provider that prompts for one tool prompts for the other (ADR-0132). Commands sent through the `PowerShell` tool on Claude Code and PowerShell commands sent through `Bash` on opencode and Codex both meet the rule. The ask rules are best effort: the PowerShell ask-rule behaviour is not confirmed live on Claude Code.
