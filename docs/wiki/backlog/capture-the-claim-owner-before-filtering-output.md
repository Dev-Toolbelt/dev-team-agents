# Capture the Claim Owner Before Filtering Output

**Origin:** app-i18n sprint 4, backlog claims during the sprint run | 2026-12-04
**Tags:** devteam backlog claim, --json, owner, --owner, backlog-claims.json, claimed by another orchestrator, take-over, head truncation

> Read this first: capture `owner` from `devteam backlog claim --json` in full, before any filter or `head`, and pass it back with `--owner` on every re-claim. Without it the CLI mints a new owner that conflicts with the run's own claims.

---

## What it is
`devteam backlog claim` returns the owner token of the claim. A later claim by the same run must reuse that token, or it reads as a different orchestrator.

## How it works
1. The success JSON has a top-level `owner`. Each claim's `owner_hint` is only a short prefix.
2. With no `--owner`, the CLI generates a new owner (`owner = owner or new_owner()`).
3. Live claims with a different owner cause `ConflictError`, which exits with code 4: "already claimed by another orchestrator".

## Gotchas
- Piping claim output through `head -30` cut off `owner`. The owner was then lost and a re-claim exited 4 against the run's own claims.
- Recover a lost owner from the machine-local claims record (`backlog-claims.json`), not from a hint.
- Parse the JSON (for example with python) and keep the full `owner`.

## References
- `scripts/lib/devteam/backlog.py` (`claim`, `_public_claim`, `new_owner`)
- `scripts/lib/devteam/errors.py` (`ConflictError`, exit 4)
