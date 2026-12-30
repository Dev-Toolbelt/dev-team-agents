# opencode Refuses a Variant the Model Lacks

**Origin:** live `/devteam:qa` run on opencode 2.5.1 | 2026-12-30
**Tags:** opencode, variant, effort, tiers.json, agent_effort, provider.no-route, Variant unavailable, hy4-flash-free, opencode run, slash command

> opencode 2.x fails a turn when the `variant` in an agent or command is not one the model offers. It does not fall back.

---

## What it is
The renderer writes the effort from `scripts/lib/tiers.json` as `variant:` in each opencode agent and command. Each model offers its own set of variants, and many offer none.

## How it works
- The turn ends at once with `provider.no-route` and `Variant unavailable for <provider>/<model>: <variant>`.
- On 2026-12-30 `opencode/hy4-flash-free` offered only `none` and `high`, so every agent and command rendered with `low` failed. `variant: default` worked.
- `GET /api/model?location[directory]=<dir>` on an `opencode serve` process lists the variants of each model.

## Gotchas
- `opencode models` proves that a model exists, not that it takes a variant, so the availability probe does not catch this.
- Use `default` for opencode unless every model in the tier's list offers the level.
- `opencode run "/devteam:<name> …"` sends the text as a plain message and does not expand the command, so a green run proves nothing about it. Use the TUI, or `POST /api/session/<id>/command` with `name` and `text`.

## References
- `scripts/lib/tiers.json` (`effort`, `agent_effort`), `docs/providers.md` § Tier → model id
- `tests/test_tiers_priority.py`
