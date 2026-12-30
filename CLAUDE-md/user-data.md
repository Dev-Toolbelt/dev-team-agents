## User Data Directory

**Layout 1 (legacy)** — When a project is installed with layout 1, the installer creates two sibling directories:

| Directory | Purpose |
|-----------|---------|
| `.dev-team-agents/` | Package files — replaced entirely on every update |
| `.dev-team-agents/user-data/` | User state and config — **never touched by the installer** |

**Layout 2 (current)** — After `devteam upgrade`, user data is split into two parts stored in the global data store, accessible via pointer files:

| Pointer | Resolves to | Holds |
|---------|-------------|-------|
| `.dev-team-agents/state-dir` | `data/machines/<machine-id>/projects/<project_id>/` | Machine-local state: `state.json`, dot-markers, caches, `telemetry-queue.json`, `audit.log`, `notifications.jsonl`, `notifications-seen.json`, `task-board/`, `repair-ledger.json`, `qa-sessions/` |
| `.dev-team-agents/memory-dir` | `data/projects/<project_id>/` | Portable memory: `preferences.json`, `session-summary.md` |
| `.dev-team-agents/core-dir` | `core/` (the store's, forward-slashed) | Not a data directory: lets a hook wrapper find `scripts/hooks/lib/self-heal.sh` when the project's `scripts` link is gone |

On layout 1, both pointers resolve to `.dev-team-agents/user-data/` for backward compatibility.

A **pre-v2.1.0** project kept this directory at `.claude/user-data/`. `devteam migrate` moves it to
`.dev-team-agents/user-data/` — moved, never quarantined — so the project lands on layout 1 and
`devteam upgrade` takes it into the store from there.

**Files in `user-data/` (layout 1 only; on layout 2 they live in the store under the pointers above):**

Portable (migrated to `data/projects/<project_id>/` on upgrade):
- `preferences.json` — user preferences (language, thresholds, notifications) (**gitignored** by installer)
- `session-summary.md` — per-session notes written by agents (**gitignored** by installer)
- `graphify.json` — *Left by the retired Graphify plugin's pre-plugin config; kept and still un-ignored, nothing reads it (ADR-0075)*

Machine-local (migrated to `data/machines/<machine-id>/projects/<project_id>/` on upgrade):
- `state.json` — consolidated small scalar state markers, read/written via `scripts/lib/state.sh` (`state_get`/`state_set`). Holds `installed_version`, `installed_version_prev`, `last_health_check`, `last_update_check`, `update_check_interval`, `graphify_last_run` (left by the retired Graphify plugin; nothing reads it), `session_id`, `session_head` — one file replacing what used to be eight separate dotfiles (`.installed-version`, `.installed-version.prev`, `.last-health-check`, `.last-update-check`, `.update-check-interval`, `.graphify-last-run`, `.session-id`, `.session-head`). Existing installs are migrated automatically and silently by `state_migrate_legacy`, called from `session-start.sh` and `install.sh` on every run; the old dotfiles are renamed to `<name>.pre-migration.bak`, never deleted (**gitignored** by installer)
- `.last-releases-etag` / `.last-releases-version` — conditional-request ETag and the version string it resolved to, so a `304 Not Modified` still yields the latest tag (**gitignored** by installer)
- `.last-archive-index` — date stamp gating `stop/99b-archive-index.sh` to at most one run per day (**gitignored** by installer)
- `.notifier-state` — notifier turn counter and tip-shown flag (**gitignored** by installer)
- `.context-cache.json` — short-lived current-context detection cache, TTL 300s (**gitignored** by installer)
- `telemetry-queue.json` — anonymous telemetry buffer; contains the installation's anonymous ID, last flush timestamp, and pending events. Only written when `preferences.json` carries `"telemetry": true` — the gate in `scripts/lib/telemetry-guard.sh` fails closed (**gitignored** by installer)
- `audit.log` — append-only JSONL audit trail of credential reads (who, when, which key — never the value). Machine-local because two machines appending to one portable log would need merge semantics this design does not have (ADR-0010)
- `notifications.jsonl` — the notification queue: one JSON line per notice a hook raised through `scripts/hooks/lib/notify.sh`, capped at 200 lines by that writer. Read by `devteam notifications list|watch`, shown by the desktop app (ADR-0017). Machine-local: a context warning from this machine's session means nothing on another
- `notifications-seen.json` — which of those this machine's app has shown; written only by `devteam notifications ack`, under a lock. Separate from the queue so the CLI never rewrites a file a hook is appending to
- `integrations-status.json` — the last connection test per integration (`{"schema":1,"status":{"<name>":{state,checked_at,summary,facts}}}`), written by `devteam integration connect|test|disconnect|config set|unset` under the `integrations` lock, atomically. Lives directly in `data/machines/<machine-id>/`. Machine-local: a token that worked from this machine says nothing about another
- `entitlement.json` — the signed account entitlement (ADR-0029): `{"schema":1,"token":"v1.…","skew":<seconds>,"max_seen_at":<epoch>}`, written only by `devteam.entitlement` (`store_token`, and `check` advancing `max_seen_at`), atomically under the `entitlement` lock; removed only by sign-out. Lives directly in `data/machines/<machine-id>/`. Machine-local: it records this machine's clock skew and the latest time it observed. Not a secret — the Ed25519 signature makes it tamper-evident
- `account-session.json` — the non-secret half of the signed-in account session (ADR-0029): `{"schema":1|2,"account_id","email","display_name","provider","backend","secret_ref","signed_in_at","last_online_check","last_online_attempt"}`, written only by `devteam auth` (`auth_session.py`) atomically under the `auth-session` lock; removed only by sign-out. The refresh token itself is **not** here: it lives in the secret store under `secret_ref`: `account.session.refresh_token` in the default store, `account.session.refresh_token.<16 hex>` (a hash of the store path and seam URL, schema 2) in any other store or under the test seam, because the OS keychain is global to the user. A store touches only its own context's reference; a record bound to another context counts as signed out. A record without `secret_ref` predates this and counts as the plain reference, so it is bound only to the default store with no seam. Lives directly in `data/machines/<machine-id>/`. Machine-local: a signed-in session is a fact about this machine, and `backend` names the secret store of this machine
- `command-usage.json` — `{"<command>": {"count": n, "last_used": iso8601}}`, written only by `scripts/hooks/user-prompt-submit/03-command-usage.sh` through `devteam.command_usage.record`, under a lock, atomically, when a prompt opens with `/devteam:<name>` (Claude Code, opencode) or `$devteam-<name>` (Codex). Read by the session-start banner to reveal related commands (ADR-0030 section 5). Lives in the project's machine-local state directory. Machine-local: a count means nothing on another host
- `global-skills-lock.json` — `{"schema":1,"skills":{"<root_id>/<name>":{source,kind,link,sha256,installed_at}}}`, written only by `devteam skills install|remove` (`global_skills.py`) under the `global-skills` lock, atomically; a corrupt file is quarantined on the next write, never deleted. Read by `skills list|show` to report each skill's `provenance` and whether its content changed since install (ADR-0040). Lives directly in `data/machines/<machine-id>/`. Machine-local: source paths and hashes of this host's home mean nothing on another
- `backlog-claims.json` — `{"schema":1,"claims":[{task,sprint,owner,claimed_at,expires_at,released_at,released_reason}]}`, written only by `devteam backlog claim|release` (`backlog.py`) under the `backlog-claims` lock, atomically, in the **main checkout's** machine-local state directory, so a worktree reads the same record (ADR-0044). A file this release cannot read (corrupt, newer schema) is refused on write, never overwritten, and an entry it cannot read is carried over unchanged (the newest 50). A released claim is marked, never removed; past 200 entries the oldest released ones are dropped and a live one never is. Machine-local: an owner token minted here means nothing on another host
- `environment-approvals.json` — `{"schema":1,"approvals":{<checkout>:[…]},"pending":[…]}`, the remembered approvals of a project's local start and stop (ADR-0127), in the store's machine-local project folder for every layout and shared by its worktrees. `request` adds a pending request and `forget` removes; only the `post-tool-use/06c` hook stores an approval, from the user's own answer. Written atomically under `.environment-approvals.lock`; a file that cannot be read or has a newer schema approves nothing and only `forget` replaces it. Machine-local: consent given on one host means nothing on another. An approval or pending request counts only while its `machine_id` is this machine's current id; reading never creates one.
- `repair-ledger.json` — `{"schema":1,"repairs":[{sig,delta,kinds,count,first_seen,last_seen}]}`, written only by `scripts/lib/devteam/repairs.py` (called from `scripts/hooks/post-tool-use/03-repair-detect.sh`) under the `.repair-ledger.lock` lock, atomically, in the main checkout's machine-local state directory (ADR-0051). Deltas are redacted before they are stored; capped at 200 entries, oldest dropped; a file this release cannot read is left untouched. Its working file `.repair-window-<session>.json` is dot-prefixed and exists only while a failure awaits its retry. Machine-local: a fix specific to this host's toolchain means nothing elsewhere
- `task-board/<session-key>.json` — the task board's per-session record (ADR-0018): the todo list the session's provider tool produced, each task with its status history. One file per session so two sessions never share a lock. Written only by `devteam tasks record|mark`, under a per-session lock, atomically; never deleted by any command. Machine-local: a session id means nothing on another host
- `workflow-run.json` — `{"schema":1,"run_id","workflow","provider","repository","visibility","mode","inputs","status","started_at","finished_at","steps":[{id,title,approx_minutes,status,started_at,finished_at,message,events}]}` (`events`: what the step reported, at most 300, each string redacted again with `tasks.clean_line` and cut, cleared when the step runs again; ADR-0086 § 4), plus four fields the engine keeps for itself and `workflow status` does not return: `protected_baseline` (a hash per protected file, taken once per run), `checkout` (the absolute, resolved path of the checkout the run started in), `inputs_ignored` (whether git ignored the client's files when the run started) and `step_writes` (per step, the project files it wrote, each with its hash), written only by `devteam workflow run` (`workflow.py`) under a lock, atomically, once the project is bound (ADR-0073). No token and no file content. Lives in the project's machine-local state directory. Machine-local: a run in progress is a fact about this host only.
- `tool-runs/` — one `<tool>.json` per standalone tool run in the project (ADR-0092), the schema of `workflow-run.json` with `repository`, `visibility` and `mode` null, plus `written` and, when the pre-run check ran (ADR-0120), `clarification`: `{rounds, outcome, items:[{id, question, recommended, answer, source}]}`, where `outcome` is `clear`, `cap-reached` or `skipped`, and `answer` is the user's text, kept per run in this record (the paths the run wrote, relative to its folder: the project, or for a standalone run its run folder under `data/machines/<machine-id>/tool-outputs/`; left uncommitted either way). Written only by `devteam workflow run` for a definition of `kind: tool` (`workflow.py`), under the same lock and atomically; never replaces `workflow-run.json`. Machine-local: a directory, so everything under it is a fact about this host only.
- `workflow-runs/` — one `<run_id>.json` per finished workflow or tool run (ADR-0094): the live record as it stood at the run's last `end`, written beside `workflow-run.json` and `tool-runs/` after the live record is saved, overwritten when the same run resumes, never deleted, rotated or collected. Written only by `devteam workflow run`, atomically; read by `workflow status --run` and `artifact --run`. Machine-local: a directory, so everything under it is a fact about this host only.
- `autopilot-runs/` — one folder per autopilot run (ADR-0089): `<run-id>/run.json` (the run's state, steps, budget and authorizations), `<run-id>/decisions.jsonl` (the append-only decisions log, one entry per interruption) and `armed/` (the per-session arming markers). Written only by `devteam autopilot` (`autopilot.py`), under a lock, atomically; never edited by hand and never deleted by any command. Machine-local: a run is a fact about this host, and a decision's `revert` hint names commits that exist in this checkout
- `qa-sessions/<sha256(pointer)>.json` — a Playwright storageState per credentials group, written only by `scripts/lib/devteam/qa_auth.py` (`devteam qa auth`) atomically at mode `0600` (ADR-0054 § 3). A temporary credential, not user state: it expires at the earliest cookie expiry or after 8 hours, and `devteam qa auth clean` removes the folder's session files. Machine-local: a signed-in session belongs to this host

`global-plugin-settings/` is machine-local: explicit global plugin enablement and configuration
applies to bound projects on this machine. It is excluded from portable exports, so importing
preferences elsewhere cannot silently enable hooks or MCP servers on another host.

Other directories under `.claude/` created by agents:
- `docs/audit/` — project audit reports generated by `setup-assistant` on first run and on health checks. Versioned by default; add to `.gitignore` only if the team prefers not to track audit snapshots.

`install.sh` adds `.dev-team-agents/user-data/` (entire directory), the legacy `!.dev-team-agents/user-data/graphify.json` exception and `.dev-team-agents/.worktree-session` to `.gitignore`. Plugin settings files (e.g. `.dev-team-agents/plugin-settings/codegraph.json`) are **not** gitignored — they are committed and shared by the team. Projects with old per-file entries in `.gitignore` will be migrated automatically by the health check or next installer run.

**Rule:** any file that must survive an update must live in `.dev-team-agents/user-data/`, not inside `.dev-team-agents/`. Never store user config or state inside the package directory. Plugin settings are the exception: they live in `.dev-team-agents/plugin-settings/` and are committed (see § Plugin settings below).

**Under v3 layout 2 this directory's contents are split two ways** (ADR-0013). `devteam upgrade` copies `preferences.json` and `session-summary.md` into the portable subtree (`data/projects/<project_id>/`), and `state.json`, every dot-marker, `telemetry-queue.json`, the `tool-runs/` and `workflow-runs/` directories into the machine subtree (`data/machines/<machine-id>/projects/<project_id>/`). The `tool-outputs/` run folders of standalone tools (ADR-0092) sit under `data/machines/<machine-id>/` itself, outside any project, so no project's upgrade moves them. So does `run-history.jsonl` (ADR-0094), the append-only index of every workflow or tool run on this machine: one `start` and one `end` line per run, written under the `run-history` store lock, holding no input path, option value, answer note or file content. The `start` line carries only `clarified_questions`, a count of the questions asked before the run (ADR-0120), never their text or the user's answers. The throwaway folders of the pre-run check live under `data/machines/<machine-id>/tool-clarify/<tool>/<id>/` (`paths.tool_clarify_dir()`); each is removed when its check ends, and any left over is swept after 24 hours. `credentials.local.json` stays in the project tree at `.dev-team-agents/credentials.local.json` (ADR-0024); legacy copies are relocated there byte-for-byte by `doctor`, `sync`, `migrate`, and `upgrade`. **No graphify.json migration happens on upgrade or bind** — Graphify was removed (ADR-0075), so `user-data/graphify.json` and `plugin-settings/graphify.json` stay where they are, and `bind`, `sync` and `doctor` report a retired plugin's settings file.

`sprint-orchestrations/` belongs in the machine subtree as well. Its records associate parent and
child sessions with local worktrees, bounded grants, reviews and confirmed integrations; they are
written atomically under the CLI's locks and are excluded from portable exports.

### Integration settings

Integration bindings (GitHub, Jira, Cloudflare) live in `.dev-team-agents/integration-settings/<name>.json` — **committed**, like plugin settings (`paths.PROJECT_OWNED_RECORDS`). Shape: `{ "schema": 1, "config": { "repository": "owner/name" } }`. Only project-scope fields are stored here; the token and the account fields (API URL, site URL, email) are account-level and never enter the project.

### Plugin settings

Project-scoped plugins store configuration in `.dev-team-agents/plugin-settings/<name>.json`. These files are **committed** and shared by the team (unlike user-data, which is personal state).

```json
{ "schema": 1, "enabled": true, "config": { "targetPaths": ["src"], "auto_refresh": false } }
```

Each plugin's settings file has:
- `schema`: format version (always 1 for now)
- `enabled`: whether the plugin is active
- `config`: effective config overrides (defaults from the manifest are merged at read time, so only differing keys are stored)

**Retired plugins:** a settings file whose plugin the core no longer ships (today `graphify.json`) is never read, moved or removed; `bind`, `sync` and `doctor` warn about it and name the replacement from `plugins.RETIRED` (ADR-0075). The legacy `user-data/graphify.json` gitignore negation stays until the next major, so that file never becomes committable by accident.

The rule for adding a file therefore has three answers, not two, and `scripts/lib/devteam/paths.py` holds all of them:

| The file is… | Where it goes | How to declare it |
|---|---|---|
| something the **project** owns — committed, shared by the whole team | stays in the project | add it to `paths.PROJECT_OWNED_RECORDS` |
| something **this machine observed or built** | machine subtree | add it to `paths.MACHINE_LOCAL_RECORDS`, or give it a leading dot, which classifies it machine-local as a class |
| something the **user authored** | portable subtree | nothing — portable is the default |

A file that is none of the three is a sign it does not belong in memory at all. `credentials.local.json` is machine-local by classification because it holds values (ADR-0024), but its location is the project tree (`.dev-team-agents/credentials.local.json`), not the portable or machine-local store subtrees. The references that replace it via `devteam cred import` (ADR-0010) are portable precisely because they do not hold values.

**Package exclusions:** The following are stripped from the extracted tarball before it is placed in the project:

| Stripped path | Mechanism | Reason |
|---------------|-----------|--------|
| `CLAUDE.md` | allowlist (not in `KEEP_ROOT`) | Authoring rules for this repo — not for end-users |
| `README.md` | allowlist (not in `KEEP_ROOT`) | Replaced by the installed package's own README if present |
| `README.pt-BR.md` | allowlist (not in `KEEP_ROOT`) | Same as README.md |
| `CHANGELOG.md` | allowlist (not in `KEEP_ROOT`) | Release history for this repo — not for user projects |
| `CONTRIBUTING.md` | allowlist (not in `KEEP_ROOT`) | Contribution guide for this repo — not for user projects |
| `LICENSE` | allowlist (not in `KEEP_ROOT`) | Repo license file — not for user projects |
| `SECURITY.md` | allowlist (not in `KEEP_ROOT`) | Vulnerability disclosure policy — not for user projects |
| `PRIVACY.md` | allowlist (not in `KEEP_ROOT`) | Telemetry/privacy policy for this repo — not for user projects |
| `docs/` | allowlist (not in `KEEP_ROOT`) | Repository-level reports and internal docs irrelevant to users |
| `CLAUDE-md/` | allowlist (not in `KEEP_ROOT`) | Companion sections of this repo's `CLAUDE.md` — authoring rules, not for end-users |
| `.gitignore` | explicit `rm -f` (dotfile strip) | Repo-level gitignore — not for user projects |
| `.claude/` | explicit `rm -rf` (dotfile strip) | Repo-level Claude config, including the `agent-creator`, `repo-release-prep` and `design-reference` skills — not for user projects |
| `.github/` | explicit `rm -rf` (dotfile strip) | Repo-level GitHub config (templates, CODEOWNERS, CI scripts) — not for user projects |
| `helpers/` | explicit `rm -rf` | Root-level authoring tools for this repo (linting, scanning, archiving) — not for user projects. **Not** `scripts/helpers/`, which ships. |
| `opencode/` | explicit `rm -rf` | opencode provider-plugin source — fetched on demand by `install-opencode.sh` / `install-provider.sh` |
| `scripts/install.sh` | explicit `rm -f` | Accessed exclusively via `curl` — never bundled |

`KEEP_ROOT` (in `scripts/install.sh`) is `agents scripts skills templates commands`; everything else at the repo root is removed by the allowlist pass before `apply_strip` runs. The cross-CLI plumbing (`render-provider.sh`, `install-opencode.sh`, `install-codex.sh`, `install-provider.sh`, `scripts/lib/`) is deliberately **kept** so providers can be added offline.
