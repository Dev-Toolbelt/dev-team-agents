# The Autopilot Guard Refuses a Line That Names Its Records With a Redirect

**Origin:** autopilot guard narrowing on feat/autopilot-overnight-runs | 2026-12-03
**Tags:** autopilot guard, autopilot-runs, DEVTEAM:AUTOPILOT, refused shell write, redirect, 2>&1, always-on guard, 05b-autopilot-guard.sh, false positive

> Read this first: the guard runs in every session, with or without an active run. A read-only command that names the run records and ends in `2>&1` is refused as a write.

---

## What it is
A PreToolUse check refuses a shell line that names the autopilot run records (`autopilot-runs`) together with a write indicator. The check is always on, so it blocks a plain `grep` as readily as a deliberate write.

## How it works
1. The shell line names the records directory, or a form built from it (a glob, a brace form, or a name assembled by `+`, `$`, `${…}`, `%`, a method call or quote stripping).
2. The same line contains a write indicator. `>` and `2>&1` count as write indicators, as do `rm`, `cp` and similar verbs.
3. Both present: the line is refused with `[DEVTEAM:AUTOPILOT] Refused: a shell write to the autopilot-runs records`.
4. Bare names such as `autopilot-overnight-runs` or `05b-autopilot-guard.sh` do not name the records directory and pass.

The rule and its accepted false positives are defined in ADR-0089 § 4. The hook entry is `05b-autopilot-guard.sh`, listed in `CLAUDE-md/hooks.md`.

## Gotchas
- `grep … autopilot-runs 2>&1` is refused although it only reads. The redirect alone is enough. This is an accepted false positive, not a bug to route around with a different quoting trick.
- Do not rebuild the name with shell tricks to dodge the check. A refused line that is re-spelled to pass is the case the guard exists for.

## What to do instead
- Drop the redirect. Use the agent's Read or Grep tools on the record files.
- Put the command in a script file under the scratchpad and pass the paths as arguments.
- Edit files with the edit tool, not a shell write.

## References
- `docs/development/adrs/0089-an-attended-session-can-run-on-autopilot-questions-are-deferred-to-a-log-and-unsafe-work-is-parked.md` § 4
- `CLAUDE-md/hooks.md` (row `05b-`)
- `scripts/lib/autopilot_guard.py`
