# v3 Global Store, Project Bind and the devteam CLI

> Companion to [`CLAUDE.md`](../CLAUDE.md) § v3. The text below is moved verbatim from the root file; `CLAUDE.md` keeps the rule summary and the links here.

## v3 — Global Store, Project Bind and the `devteam` CLI

One installation per machine, many bound projects: the canonical tree lives in a versioned **core**
store, durable state lives in a separate **data** store, and each project carries only a committed
`project.json` (identity, `layout`, `context_paths`, optional `docker.compose_files`) plus excluded, regenerable bind artifacts. An
update writes one version and `devteam sync --all` re-points every project that is not pinned.

**`data/` is split by what a record says** (ADR-0013): what the user authored or decided is portable
and stays at the top of the store; what this machine observed or built — the registry, the bind
manifests, `state.json`, the environment approval record, locks, caches and credential *values* — lives under
`data/machines/<machine-id>/`. `paths.is_machine_local_record()` is the single answer to which side a
record belongs on; never re-derive that rule at a call site. No synchronisation exists or is implied.

**Credential references are portable; values are machine-local** (ADR-0010): `data/credentials/` holds the
**references** (purpose, scope, which backend holds the value — no secret data), reviewed and diffed in git;
`data/machines/<machine-id>/secrets/` or the OS keychain holds the **values** themselves, never exported or
shared. This split keeps the references reviewable while values stay on the machine that set them. Reading a
value is audited (who, when, which key) in a machine-local append-only log.

A project's memory moves into the store only when the user runs **`devteam upgrade`** — `bind`,
`sync`, `update` and `migrate` report a stale `layout` and change nothing. Preferences cascade in
three personal layers and are resolved on write into `.dev-team-agents/resolved/preferences.json`,
which is the one file agents read; `context_paths` is committed topology, not a preference.

The CLI is python3 (`scripts/cli/devteam`, implementation in `scripts/lib/devteam/`); hooks stay
bash. Contributors working in that tree are bound by the **No-Destruction Rule** — canonical home
and its one named CLI exception in `skills/shared/setup-health-check/SKILL.md` — and by the rule
that **every store mutation is locked and written atomically**.

The CLI's `--json` output is the desktop app's public API (ADR-0011); an output shape change is a
breaking change. GitHub project preparation uses the gated local-write `devteam integration prepare`
operation documented in
[`CLAUDE-md/cli.md`](cli.md) and ADR-0102. It prepares local Git before persisting a
binding, requires only read access to the existing GitHub repository, and never creates a GitHub
repository, commits, pushes, creates a merge commit, rebases or replaces an existing origin.
The contract is swept across every subcommand by `tests/test_json_contract.py`,
discovering commands from the real parser rather than a hardcoded list.

Project cost estimates, their coverage states and the bounded desktop projection are defined in
[`docs/specs/project-cost-metrics-contract.md`](../docs/specs/project-cost-metrics-contract.md) and
recorded by ADR-0088; keep provider-specific capture additive to that contract. A paired UTC trend
range filters only the chart projection; full-history KPIs and rankings retain their population.

→ See [`CLAUDE-md/cli.md`](cli.md) for the store layout, bind modes, the command table,
the `--json` contract and exit codes, and the contributor rules.
The compatibility gate classifies `backlog status` as read-only and `sprint-run manifest` as
store-neutral: the latter persists machine-local consent metadata without granting execution.
**Accounts** ([ADR-0029](../docs/development/adrs/0029-mandatory-accounts-owned-by-the-cli-licensed-through-a-signed-offline-entitlement.md)): a signed-in account gates the CLI, `warn` then `enforce`; see [`CLAUDE-md/cli.md`](cli.md) § Account.
