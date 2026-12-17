# A Matcher That Omits a Tool Hides It From the Hook Sub-Script

**Origin:** autopilot refused `not_armed` after a verbatim `Autopilot — local commits only` answer, in a repository bound `vendored` | 2026-12-05
**Tags:** PostToolUse matcher, hook matcher, settings.json, hook sub-script, hook dispatcher, devteam sync, hooks.wire, committed hook config

> Read this first: a hook sub-script's own gate cannot run for a tool the provider's matcher never sends to the dispatcher. A test that calls the sub-script directly cannot see the matcher, so it passes while the provider never runs the hook.

---

## What it is
Each provider's hook config names, per event, the tools whose calls reach the dispatcher (`scripts/hooks/post-tool-use.sh`). The dispatcher then runs its sub-scripts, and each sub-script applies its own gate to the payload. The matcher sits in front of every sub-script gate, so a gate that is correct on its own can still never see the call.

## How it works
1. Bind writes the matcher into the provider's config: for Claude Code, `hooks.wire` writes `hooks.MATCHERS` into `.claude/settings.json`; for Codex, the installer writes `codex_hooks_merge.MATCHERS` into `.codex/hooks.json`.
2. The provider compares each tool name with the matcher. A tool the matcher does not take is not sent to the dispatcher.
3. The dispatcher runs the sub-scripts for the tools it received. A sub-script that never receives the call never runs.
4. `hooks.MATCHERS` changes only when the repository changes. The committed config changes only when `devteam bind` or `devteam sync` rewrites it.

The 2026-12-05 case: `AskUserQuestion` was added to `hooks.MATCHERS`, but the committed `.claude/settings.json` still carried the matcher from before that change. The consent sub-script (`post-tool-use/06-autopilot-consent.sh`) never received a chosen answer, so the session stayed unarmed. The payload parsing and the main-checkout and linked-worktree state resolution were correct.

## Gotchas
- Both providers read a matcher of plain name characters as a list of exact names, and anything else as a regex matched **unanchored**. The character sets differ: Claude Code also allows `-`, spaces and `,` in an exact list, Codex only `[A-Za-z0-9_|]`, so Codex reads `Bash, request_user_input` as a regex that matches neither tool. Examples: Claude Code's `Edit.*` takes `NotebookEdit`, and Codex's `.*(request_user_input)` takes `request_user_input_async`. A plain `request_user_input` on Codex does not. Sources: the matcher table of the Claude Code hooks docs and `codex-rs/hooks/src/engine/matcher.rs` (same at `rust-v0.170.0`); `autopilot._routes` applies both.
- Check the matcher before reading the sub-script when a hook seems to do nothing. A sub-script gate cannot fire for a tool the matcher does not take.
- A test that runs `post-tool-use/NN-*.sh` directly bypasses the matcher. It can pass while the provider never runs the hook. Add a test that compares the committed config with what `hooks.wire` writes, such as `WiringTest.test_this_repositorys_committed_hook_config_is_what_bind_writes_on_every_provider`.
- Nothing rewrites a committed hook config on its own. A matcher change in `hooks.MATCHERS` reaches the repository only after `devteam bind` or `devteam sync` runs in that checkout.
- `devteam autopilot start` lists a stale config in `details.unrouted`, with a `devteam sync` hint. Read that list before debugging a sub-script.

## References
- `docs/wiki/hooks/autopilot-arms-only-on-the-canonical-english-label.md` (the symptom entry)
- `scripts/lib/devteam/hooks.py` (`MATCHERS`, `post_tool_use_matchers`)
- `scripts/lib/devteam/autopilot.py` (`CONSENT_ROUTES`, `unrouted_question_tools`)
- `tests/test_autopilot_hooks_run.py` (`WiringTest`, `LinkedWorktreeConsentTest`)
- `docs/development/adrs/0089-an-attended-session-can-run-on-autopilot-questions-are-deferred-to-a-log-and-unsafe-work-is-parked.md`
