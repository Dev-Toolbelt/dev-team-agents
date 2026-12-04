# The Autopilot Arms Only on the Canonical English Label

**Origin:** app-i18n sprint 1 under autopilot, where the consent question offered translated option labels | 2026-12-03
**Tags:** autopilot arm, AskUserQuestion, CHOSEN_LABELS, not_armed, option label, translated label, Recommended suffix, devteam autopilot start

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
- A `not_armed` refusal is a question-design fault, not a run fault. Re-ask the consent question with the exact labels, then start again.
- An exact label can still leave the session unarmed. In app-i18n sprint 4, `devteam autopilot start` refused with `not_armed` twice after the user chose `Autopilot — local commits only` verbatim. Observed, not verified: the session had been compacted earlier, and its working directory was a linked worktree. A PreToolUse guard blocks shell lines that name autopilot with a hook-only verb, so the session could not inspect the hook. Choose `Run attended` and investigate `scripts/hooks/post-tool-use/06-autopilot-consent.sh` outside the session. Do not assume a cause.

## References
- `scripts/hooks/post-tool-use/06-autopilot-consent.sh` (header describes the gate)
- `scripts/lib/devteam/autopilot.py` (`CHOSEN_LABELS`)
- `docs/development/adrs/0089-an-attended-session-can-run-on-autopilot-questions-are-deferred-to-a-log-and-unsafe-work-is-parked.md`
