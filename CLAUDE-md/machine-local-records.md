# Machine-Local Records

> Companion to [`CLAUDE.md`](../CLAUDE.md) § User Preferences › Machine-Local Records. The text below is moved verbatim from the root file; `CLAUDE.md` keeps the rule summary and the links here.

### Machine-Local Records

**`scripts/lib/devteam/paths.py:MACHINE_LOCAL_RECORDS` is the single source of truth** for what a project's state belongs in the machine-local subtree. When adding a machine-local record, add its **basename** (case-insensitive) to that tuple and mirror it in every place it is mentioned:

| Mirror | Purpose |
|--------|---------|
| `scripts/lib/devteam/paths.py` — `MACHINE_LOCAL_RECORDS` | Canonical classifier, read by `is_machine_local_record(name)` |
| `CLAUDE-md/cli.md` — `data/machines/<machine-id>/projects/<id>/…` section | Documentation; enumerate what lives in the machine subtree |
| `CLAUDE-md/user-data.md` — § Under v3 layout 2 | Documentation; explain the migration and the rule for new files |
| `scripts/lib/devteam/paths.py` — docstring of `MACHINE_LOCAL_RECORDS` | Rationale for the list |

The set today: **`state.json`, `bind-manifest.json`, `telemetry-queue.json`** (all in the store's machine-local folder), **`audit.log`, `notifications.jsonl`, `notifications-seen.json`** (ADR-0017), the **`task-board/`** directory of per-session task records (ADR-0018), **`integrations-status.json`** (the last integration connection test), **`entitlement.json`** (the signed account entitlement, ADR-0029), **`account-session.json`** (the non-secret half of the signed-in session, ADR-0029), **`command-usage.json`** (how often each devteam command was run on this machine, ADR-0030), **`global-skills-lock.json`** (source and content hash of each skill `devteam skills install` placed, ADR-0040), **`backlog-claims.json`** (which orchestrator on this machine holds which sprint task, until when, ADR-0044), **`environment-approvals.json`** (the starts and stops this machine's user approved, per checkout, ADR-0127), **`repair-ledger.json`** (shell failures and the delta that fixed them on this machine, ADR-0051), the **`qa-sessions/`** directory of browser sessions `devteam qa auth` signed in for a release QA run (ADR-0054), **`workflow-run.json`** (the last workflow run of a project on this machine, ADR-0073), the **`tool-runs/`** directory of per-tool run records of standalone tools (ADR-0092), the **`autopilot-runs/`** directory of autopilot run records and decision logs (ADR-0089), **`run-history.jsonl`** (the append-only index of every workflow or tool run on this machine, in the store's machine folder) and the **`workflow-runs/`** directory of kept per-run records (ADR-0094), plus every dot-prefixed name (cache, ETag, marker file). **`credentials.local.json`** is a special case: machine-local by classification (ADR-0024) but lives in the project tree at `.dev-team-agents/credentials.local.json`, never in the store, and is ignored by the bind-managed `.gitignore` block. When a review or ADR discussion finds a record that should be machine-local but is not listed, add it to the tuple and update the mirrors in the same commit.

`global-plugin-settings/` is machine-local: explicit global plugin enablement and configuration
applies to bound projects on this machine. It is excluded from portable exports, so importing
preferences elsewhere cannot silently enable hooks or MCP servers on another host.

---

`sprint-orchestrations/` is part of that same machine-local set: it records native session identities,
scoped execution consent, worktree ownership and verified integration receipts. Its classifier
remains `paths.MACHINE_LOCAL_RECORDS`; never infer portability from the JSON filenames inside it.
