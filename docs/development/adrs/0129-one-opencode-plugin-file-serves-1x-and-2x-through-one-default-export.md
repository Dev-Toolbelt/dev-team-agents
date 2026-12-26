# ADR-0129: One opencode plugin file serves opencode 1.x and 2.x through one default export

**Date:** 2026-12-25
**Status:** Accepted
**Deciders:** user, dev-team-agents maintainers
**Relates to:** [ADR-0041](0041-execution-trace-kept-beside-the-task-board-record-as-one-span-per-agent-spawn.md) (subagent report and trace span), [ADR-0080](0080-a-session-waiting-for-its-user-raises-a-notice-from-each-provider-s-ask-events.md) (permission notice), [ADR-0088](0088-costs-are-snapshot-per-model-usage-segment-and-exposed-by-additive-cli-contracts.md) (usage per segment), [ADR-0099](0099-every-interactive-compaction-records-a-structured-session-checkpoint.md) (compaction checkpoint), [ADR-0044](0044-the-sprint-backlog-is-read-as-a-graph-by-the-cli-with-machine-local-expiring-claims-and-a-post-compaction-prime.md) (opencode plugin bindings), [ADR-0089](0089-an-attended-session-can-run-on-autopilot-questions-are-deferred-to-a-log-and-unsafe-work-is-parked.md) (autopilot permission deny and stop continuation), [ADR-0128](0128-end-of-activity-messages-follow-one-standard-recalled-by-a-per-prompt-line.md) (closing format through the plugin)
**Applies to:** `opencode/plugin/dev-team-agents.ts`, `docs/providers.md`

## Context

opencode 2.x is a new major line. Its plugin loader reads only the module's `default` export, an object with an `id` and either `setup(ctx)` or `effect`. Named exports are ignored. The plugin file before this decision exported a named `DevTeamAgents` function built for the 1.x hook surface. On 2.x that export is not read, so no devteam hook ran, guards included.

opencode 1.x still receives releases (1.19.6 at the time of writing). Upstream documents an object form for 1.18.29 and later: `{ id, server }`. Its loader also reads `default`.

The bash hook scripts own the hook behavior (see the plugin header). The binding to the host differs between the two majors, and the 2.x adapter adds its own turn policies. The decision is how to bind both majors without copying that binding.

## Decision

1. **One file, one default export.** `opencode/plugin/dev-team-agents.ts` exports `default { id: "dev-team-agents", setup, server }`. opencode 1.x calls `server()`, which holds the bindings to the bash dispatchers. opencode 2.x calls `setup()`, an adapter. It builds a 1.x-shaped client over the 2.x context, runs the same `server()`, and translates 2.x hooks into the 1.x calls. Tool names are translated too: `shell` to `bash`, `subagent` to `task`, and the file tool `path` to `filePath`.
2. **Stop on 2.x uses `experimental.idle`.** The plugin needs opencode 2.3.0 or later for that hook. The `session.execution.failed` and `session.execution.interrupted` events also map to the Stop path.
3. **Minimum versions.** opencode 1.18.29 for the 1.x line, 2.3.0 for the 2.x line. Older 1.x versions are not supported.
4. **Stated limits.** 2.0 to 2.2 load the plugin, but a successful turn runs no Stop, because `experimental.idle` does not exist there. Code paths that depend on a 2.x-only hook are named in the file header.
5. **Adapter turn policies.** The 2.x adapter, which is more than translation, enforces these:
   - An interrupted turn is never continued. Its Stop may run, but no continuation is sent.
   - One Stop per turn.
   - A subagent report waits until the child session goes idle.
   - Follow-ups that joined a running child share one report. The earlier calls close with an empty result, so a review call among them reads as unread, never as passed.
6. **Provider parity.** Claude Code and Codex do not load this file. Their hook wiring is unchanged.

## Reasons

- The same bash scripts run on both majors, so one binding file keeps the behavior in one place.
- A single default export is the shape both loaders read. The 1.x and 2.x paths share one object, so a change to the bindings reaches both lines in one edit.
- The adapter adds no devteam business logic. The bash scripts remain the single source, and the adapter's turn policies (decision 5) are the only logic it holds.

## Alternatives Considered

| Alternative | Why rejected |
|---|---|
| Drop 1.x and support only 2.x | 1.x still receives releases (1.19.6). Users on 1.x would lose every devteam hook. |
| Two plugin files, one per major | The bindings would be duplicated and would drift. opencode loads every `.ts` file in `.opencode/plugins/` as a plugin, so a second file for 2.x would load on 1.x too and run every hook twice. |
| Keep the named export and add a default one for 2.x only | The 2.x loader ignores the named export, and the 1.x loader does not need a second shape. Two shapes in one file add a branch without a gain. |

## Consequences

**Positive:** one binding file and one set of tests serve both majors. Hook changes reach both lines in the same edit. The 2.x adapter translates hooks and applies the turn policies in decision 5.

**Negative:** the 2.x Stop path relies on the experimental `experimental.idle` hook. If upstream renames or removes it, the Stop hook stops firing on 2.x until the adapter is updated. `devteam doctor` does not check the opencode version, so an unsupported version is not detected.

**Accepted limits:**

- opencode 1.x below 1.18.29 is not supported or tested. Upstream documents the object form from 1.18.29.
- On opencode 2.0 to 2.2 the plugin loads, but a successful turn runs no Stop. The Stop path also runs after a failed turn, through the `session.execution.failed` event, which 2.5.1 confirmed live.
- Verified live on opencode 1.18.29: plugin load through `server()`, the language line, session start and the prompt hook, the shell post-tool-use hook with `exit_code: 0`, a guard refusal that blocked a write to an existing file, a pre-tool-use dispatcher timeout that refused the call, the subagent report with its session id, model and token usage, and Stop for the root and the child session. Not verified live on 1.x: autopilot continuation, `permission.asked`/`permission.ask`, interrupted turns, compaction, slash commands typed in the TUI, and MCP tool names. No other 1.x version was run.
- On 2.x, a config slash command reaches the prompt hook already expanded in the TUI. Review-command and request detection miss `/devteam:*` there. `opencode run "/devteam:..."` arrives as typed.
- Plugin warnings on 2.x go to the server's stderr, because 2.x has no log API.
- With opencode's experimental `full_codemode` on (off by default), a script can write files through `Bun.write` without a tool call, so the file guards do not see it.
- On 2.x `setup` rejects when the `execute.before` hook cannot be registered. The plugin fails to load and opencode reports it, and no devteam guard runs in that session. A failed `permission.evaluate` registration only logs a warning.
- On 2.x the `todowrite` tool is off by default, so the task board gets no todo list unless the user turns it on (`experimental.todo: true` in the opencode config, or `OPENCODE_FLAGS=todo`). The reviewer read this in the 2.5.1 binary. It was not tested live.
- `devteam doctor` does not check the opencode version, so an unsupported version is not detected.

**Risks:** upstream may change the `experimental.idle` name or payload before it is stable. The plugin header names each 2.x-only hook so the next change can find them.
