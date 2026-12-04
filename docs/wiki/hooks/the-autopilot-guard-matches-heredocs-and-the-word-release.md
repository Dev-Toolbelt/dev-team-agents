# The Autopilot Guard Matches Command Text, Not Intent

**Origin:** app-i18n sprint 1 under autopilot, where routine shell lines were refused during the run | 2026-12-03
**Tags:** autopilot guard, heredoc, command substitution, backlog release, PIPESTATUS, release word, autopilot note, class-null, 05b-autopilot-guard.sh

> Read this first: during a run the guard decides from the text of a command, not from what the command does. A heredoc, a `$(…)` or `${…}` inside a git or package command, a pipe after `backlog release`, and the word "release" in a note are all refused even when harmless.

---

## What it is
`scripts/hooks/pre-tool-use/05b-autopilot-guard.sh` decides with `scripts/lib/autopilot_guard.py`. Its header lists what is refused: a substitution inside a delivery command while a run is active, a release or push word in a shell line, and a chained `devteam backlog release`. The rules match text, so an innocent command with the same words is refused.

## How it works
Each refusal is logged as a class-null entry in the run record. Classify it with `devteam autopilot note`, or the log keeps an unclassified refusal.

## Gotchas
- `echo "rc=${PIPESTATUS[0]}"` run after `npm ci` is refused. The `${…}` sits in a command with a package verb. Read the exit status in a separate call.
- A test file written as `cat > file <<EOF` containing `${…}` is refused. Write the file with the Write tool.
- `devteam backlog release` passes only as one simple call. Piping it, or chaining it with `&&` or `;`, is refused. Run it alone.
- The word "release" in a note's `--taken` text is refused. Reword the note.
- `python` and `devteam autopilot` on one line are refused. Use one call for each.
- Redirecting `devteam autopilot status` output to a file is refused as a records write. See [the redirect entry](the-autopilot-guard-refuses-a-line-naming-its-records-with-a-redirect.md).

## What to do instead
- Write or edit files with the Write and Edit tools, not a heredoc.
- Split a chained command into separate calls.
- Keep the word "release" out of free text; use the command's own argument form.

## References
- `scripts/hooks/pre-tool-use/05b-autopilot-guard.sh` (header)
- `scripts/lib/autopilot_guard.py` (module docstring, decision order)
- `docs/development/adrs/0089-an-attended-session-can-run-on-autopilot-questions-are-deferred-to-a-log-and-unsafe-work-is-parked.md`
