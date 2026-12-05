# The Autopilot Arms Only on the Canonical English Label

**Origin:** app-i18n sprint 1 under autopilot, where the consent question offered translated option labels | 2026-12-03
**Tags:** autopilot arm, AskUserQuestion, CHOSEN_LABELS, not_armed, option label, translated label, PostToolUse matcher, devteam sync, devteam autopilot start

> Read this first: the chosen option label must equal one of the canonical English `Autopilot — …` labels exactly. A translated label, or a `(Recommended)` suffix, leaves the session unarmed, and `devteam autopilot start` then fails with `not_armed`.

---

## What it is
The autopilot consent hook arms a session when the user answers a question tool with one of the labels in `CHOSEN_LABELS` (`scripts/lib/devteam/autopilot.py`, ADR-0089). Any other answer to a question that offered an autopilot option disarms the session.

## How it works
1. `scripts/hooks/post-tool-use/06-autopilot-consent.sh` runs after every question tool. It gates on the tool name and the word `Autopilot` in the payload, then calls `devteam autopilot arm`.
2. `arm` reads only the structured answer to the exact questions in `tool_input.questions`.
3. The answer arms when its label is equal to a `CHOSEN_LABELS` key that the same question offered:

| Canonical label (exact) | Grants |
|-------------------------|--------|
| `Autopilot — local commits only` | local commits |
| `Autopilot — push the run branch` | push |
| `Autopilot — push the run branch and open a draft PR` | push, draft PR |
| `Autopilot — resume it` | none (resume) |
| `Autopilot — resume parked steps` | none (resume parked steps) |

## Gotchas
- A translated label such as `Autopilot — só commits locais (Recomendado)` fails the equality test. Put the user's language in the option `description`, and keep the `label` in English.
- A `(Recommended)` suffix breaks the match too. Show the recommendation in the description or the question text.
- A `not_armed` refusal after a translated or suffixed label is a question-design fault, not a run fault. Re-ask the consent question with the exact labels, then start again.
- An exact label still leaves the session unarmed when the provider never runs the hook. Claude Code reads its hooks from `.claude/settings.json`, and a file written before ADR-0089 has a `PostToolUse` matcher without `AskUserQuestion`; a Codex `.codex/hooks.json` from then lacks `request_user_input`. This is what happened in this repository: app-i18n sprint 4 and the 2026-12-05 Layout Preview Gate run each refused twice after a verbatim `Autopilot — local commits only`. The repository is bound `vendored` and its committed `settings.json` had not been synced since the autopilot landed. The payload, the label match and the linked worktree were all correct. `start` now lists such a config in `details.unrouted` with a `devteam sync` hint. Sync, then ask again; asking again before that cannot arm it. Claude Code's docs say a direct edit to the hooks in a settings file is normally picked up by its file watcher; start a new session if the hook still does not fire. `devteam doctor` also reports the stale matcher.
- The same stale file also lacked the `PermissionRequest` entry, so an autopilot run in this repository did not deny and log approval prompts either. Both came back when the file was re-wired.

## References
- `scripts/hooks/post-tool-use/06-autopilot-consent.sh` (header describes the gate)
- `scripts/lib/devteam/autopilot.py` (`CHOSEN_LABELS`, `CONSENT_ROUTES`, `unrouted_question_tools`)
- `scripts/lib/devteam/hooks.py` (`MATCHERS`)
- `tests/test_autopilot_hooks.py` (`LinkedWorktreeConsentTest`, `WiringTest`)
- `docs/development/adrs/0089-an-attended-session-can-run-on-autopilot-questions-are-deferred-to-a-log-and-unsafe-work-is-parked.md`
