# User Preferences (detail)

> Companion to [`CLAUDE.md`](../CLAUDE.md) § User Preferences. The text below is moved verbatim from the root file; `CLAUDE.md` keeps the rule summary and the links here.

**`scripts/lib/preferences-defaults.json` is the single source of truth for the default schema.** Everything else is a mirror, and the set had already drifted five ways before it was reconciled (`qa_browser` missing from one, `telemetry` inverted in another, eight fields missing from a third). When you change a key, change every mirror in the same commit:

| Mirror | Why it cannot just read the JSON |
|--------|----------------------------------|
| `scripts/install.sh` — no-python3 fallback heredoc | No JSON parser available on that path |
| `CLAUDE-md/preferences.md` — schema block + field table | Documentation |
| `skills/shared/user-preferences/SKILL.md` — schema block + field table | Documentation read by agents |
| `docs/user-preferences.md` / `docs/user-preferences.pt-BR.md` — schema block, key table and effects table | Documentation |

`skills/shared/project-context/SKILL.md` and `skills/shared/setup-health-check/references/checks-list.md` **read the canonical file** instead of mirroring it — keep them that way.

**Defaults apply only to a file that does not exist.** `preferences.json` is created when absent and never rewritten: install merges with existing values winning, and the session-start backfill only adds missing keys. `credentials.local.json` is created from the template when absent, by `devteam bind`, `sync`, `update` and `doctor`, only when git ignores it, and never overwritten (ADR-0077); see [Credentials Reference](../docs/credentials.local.md) for creation methods. **`telemetry`, `auto_update` and `branch_overlap_active` are `CONSENT_KEYS`** — all default to `true` in a fresh file, but are backfilled as `false` into a pre-existing one, because that file's owner never saw a prompt for a field added after they installed. The lists live in `scripts/install.sh` and `scripts/hooks/session-start.sh`; keep them in sync. The v3 cascade's own list (`scripts/lib/devteam/prefs.py`) holds only `telemetry` and `auto_update`: a v3 project resolves `branch_overlap_active` to `true` unless a layer sets it (ADR-0052).
