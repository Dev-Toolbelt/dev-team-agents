# The Autopilot Arms Only on the Canonical English Label

**Origin:** app-i18n sprint 1 under autopilot, where the consent question offered translated option labels | 2026-12-03 (suffix rule and worktree cause: 2026-12-05)
**Tags:** autopilot arm, AskUserQuestion, CHOSEN_LABELS, not_armed, option label, Recommended suffix, worktree, stale hooks, PostToolUse matcher, devteam sync

> Read this first: `devteam autopilot start` refusing `not_armed` has two known causes. The chosen label was not a canonical English `Autopilot — …` label, or the session ran a worktree's stale copy of the hooks, so nothing armed it.

---

## What it is
The autopilot consent hook arms a session when the user answers a question tool with one of the labels in `CHOSEN_LABELS` (`scripts/lib/devteam/autopilot.py`, ADR-0089 § 5). Any other answer to a question that offered an autopilot option disarms the session.

## How it works
1. `scripts/hooks/post-tool-use/06-autopilot-consent.sh` runs after every question tool. It gates on the tool name and the word `Autopilot` in the payload, then calls `devteam autopilot arm`.
2. `arm` reads only the structured answer to the exact questions in `tool_input.questions`.
3. One trailing `(Recommended)`, `(Recomendado)` or `(Recomendada)` is stripped from the offered and the chosen label.
4. The answer arms when what is left equals a `CHOSEN_LABELS` key that the same question offered:

| Canonical label (exact) | Grants |
|-------------------------|--------|
| `Autopilot — local commits only` | local commits |
| `Autopilot — push the run branch` | push |
| `Autopilot — push the run branch and open a draft PR` | push, draft PR |
| `Autopilot — resume it` | none (resume) |
| `Autopilot — resume parked steps` | none (resume parked steps) |

## Gotchas
- A translated label such as `Autopilot — só commits locais` fails the equality test, with or without a suffix. Put the user's language in the option `description`, and keep the `label` in English.
- Only one recommendation suffix is stripped. `… (Recommended) (Recommended)`, a suffix in another language, or any other added text still disarms. The autopilot skill asks for labels with no suffix at all; the strip only covers a question that added one.
- **Stale hooks in a worktree.** A `vendored` bind commits `.dev-team-agents/` into every worktree. After a `cd` into `.worktrees/<context>/<title>`, a worktree cut before the autopilot hooks existed had none: the consent hook, typed arming and the permission deny did nothing, and `start` refused `not_armed` four times in a row. From a linked worktree the hook launcher now loads the main checkout's hook scripts, still running them in the worktree (ADR-0043 amendment of 2026-12-05); an install still on the old command needs `devteam sync`.
- A `not_armed` refusal is a question-design or install fault, not a run fault. Check the label, check that the hooks ran (`diff -r` the worktree's and the main checkout's `.dev-team-agents/scripts/hooks`), then ask the consent question again with the exact labels.
- An exact label still leaves the session unarmed when the provider never runs the hook. Claude Code reads its hooks from `.claude/settings.json`, and a file written before ADR-0089 has a `PostToolUse` matcher without `AskUserQuestion`; a Codex `.codex/hooks.json` from then lacks `request_user_input`. This is what happened in this repository: app-i18n sprint 4 and the 2026-12-05 Layout Preview Gate run each refused twice after a verbatim `Autopilot — local commits only`. The repository is bound `vendored` and its committed `settings.json` had not been synced since the autopilot landed. The payload, the label match and the linked worktree were all correct. `start` now lists such a config in `details.unrouted` with a `devteam sync` hint. Sync, then ask again; asking again before that cannot arm it. Claude Code's docs say a direct edit to the hooks in a settings file is normally picked up by its file watcher; start a new session if the hook still does not fire. `devteam doctor` also reports the stale matcher.
- The same stale file also lacked the `PermissionRequest` entry, so an autopilot run in this repository did not deny and log approval prompts either. Both came back when the file was re-wired.

## References
- `scripts/hooks/post-tool-use/06-autopilot-consent.sh` (header describes the gate)
- `scripts/lib/devteam/autopilot.py` (`CHOSEN_LABELS`, `_bare_label`)
- `docs/development/adrs/0089-an-attended-session-can-run-on-autopilot-questions-are-deferred-to-a-log-and-unsafe-work-is-parked.md` (§ 5, § 18)
- `docs/development/adrs/0043-hook-launcher-refuses-hooks-from-a-nested-checkout-outside-the-project-repository.md` (amendment of 2026-12-05)
- `scripts/lib/devteam/autopilot.py` (`CHOSEN_LABELS`, `CONSENT_ROUTES`, `unrouted_question_tools`)
- `scripts/lib/devteam/hooks.py` (`MATCHERS`)
- `tests/test_autopilot_hooks_run.py` (`LinkedWorktreeConsentTest`, `WiringTest`)
