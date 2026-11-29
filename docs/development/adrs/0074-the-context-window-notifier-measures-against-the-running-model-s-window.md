# ADR-0074: The context-window notifier measures against the running model's window

**Date:** 2026-11-29  
**Status:** Accepted  
**Deciders:** dev-team-agents maintainers  
**Relates to:** [ADR-0017](0017-notifications-are-delivered-by-the-desktop-app-through-a-machine-local-queue.md)  
**Applies to:** `scripts/hooks/stop/04-notifier.sh`, `scripts/lib/devteam/model_context.py`, `scripts/lib/model-context.json`, `opencode/plugin/dev-team-agents.ts`

## Context

`stop/04-notifier.sh` raises `context.warning` and `context.critical` when the last request
reaches a percentage of the context window. It divided by `model_max_tokens`, a single number
with a default of 200000. Every current Claude model has a 1M window, so on those sessions
"55%" fired at about 11% real use. Codex models have other windows again (258,400 for the one
observed), and opencode runs whatever its user configured.

Two more gaps showed up while measuring this:

- **Codex never had a token count.** Its rollout keeps usage under
  `payload.info.last_token_usage`, not under a `usage` key, so the notifier found nothing and
  every Codex session used the turn-count heuristic. `docs/providers.md` said the shapes matched.
- **opencode's synthetic transcript line carried no model id**, so nothing could look its
  window up.

## Decision

The divisor is resolved per Stop by `scripts/lib/devteam/model_context.py`, first match wins:

1. **Preference** — `model_max_tokens` set to a positive integer. `0` (the new default), `null`
   and an absent key mean *auto*. `200000` is an explicit value like any other.
2. **Provider** — the window the provider reports: Codex's `model_context_window`.
3. **opencode cache** — `limit.input`, else `limit.context`, from opencode's models.dev cache
   (`$XDG_CACHE_HOME/opencode/models.json`) for the `<provider>/<model>` id the plugin now
   writes into its synthetic line.
4. **Catalog** — `scripts/lib/model-context.json`, longest matching prefix. Claude Code reports
   only the model id (`message.model`), so its models live here.
5. **Fallback** — the catalog's `fallback`, 200000.

The notifier stays at one python fork per Stop. A window the opencode cache answered is kept
in the notifier's transcript cache and reused while the model does not change, because that
file is several megabytes.

No preference file is rewritten. A v3 layer holds only what the user set, so everyone who
never set `model_max_tokens` moves to auto with the new default; a stored `200000` stays.

## Consequences

### Positive
- The percentage matches the model that runs, on all three providers, with no setting.
- Codex sessions get a real token count instead of the turn heuristic.

### Negative
- The catalog goes stale when a model ships. Family prefixes (`claude-opus-5`) cover point
  releases, and an unknown model falls back to 200000, which warns early rather than late.
- The catalog gives the API's maximum input. If a client runs a model with a smaller window,
  the user has to pin it with `model_max_tokens`.

### Neutral
- The desktop app shows auto as an empty field with an `Auto` placeholder and writes `0`.

## Alternatives Considered

| Alternative | Why rejected |
|-------------|-------------|
| Query the Models API (`max_input_tokens`) from the hook | Needs a credential and the network on every Stop, and adds latency to a hook that must stay cheap |
| `null` as the auto default | `_coerce` in `prefs.py` takes a key's type from its default; with `null`, `prefs set model_max_tokens 1000000` would store a string |
| Rewrite stored `200000` values to auto on update | Rewrites user state without consent (No-Destruction Rule); a stored value is a choice the user made |
| Keep one fixed number and raise the default to 1M | Wrong for Codex, Haiku 4.5 and any opencode model, in the other direction |
