# Bash 3.2 Pattern Replacement Slows Steeply on Long Text, and a Slow Hook Can Let a Call Through

**Origin:** autopilot guard and credential guard timing, fix/autopilot-guard-linear-split | 2026-12-08
**Tags:** bash 3.2, macOS /bin/bash, pattern substitution, character class, PreToolUse timeout, fails open, shell-text.sh, parameter expansion

> Read this first: on macOS `/bin/bash` (3.2), `${VAR//[class]/x}` with a character class is slow on long text when it matches near the end: 1 to 2 s at 5,000 characters in the C locale, 7 to 12 s in UTF-8. The same replacement with a fixed string is fast, and a fixed string gets slow only with many matches. A PreToolUse guard that runs past its timeout can let the tool call through. On opencode the call is now refused instead. On text a command can make long, use `scripts/hooks/lib/shell-text.sh`.

---

## What it is

A hook that cleans a command with `${text//…}` spends its time in the replacement when a match sits far into the text. Measured on bash 3.2 at 5,000 characters with one quote at the end:

- A character-class pattern (`${text//[\"\'\\]/}`) takes 1.0 to 1.8 s in the C locale and 6.9 to 11.7 s in UTF-8.
- A fixed-string pattern (`${text//\"/}`) takes 1 to 2 ms.
- With no match, both take a few milliseconds.
- A fixed string gets slow only with many matches: 0.1 to 0.5 s at 5,000 characters.

The earlier figures, 5.8 s on 10,000 characters for the autopilot guard's quote removal and 13 s for a similar line in the credential guard, were measured on text that contained quotes.

## How it works

```bash
# Slow on bash 3.2 for long text when a match sits near its end (character class)
text="${text//[\"\'\\]/}"

# Same result, one process in the stream (the sentinel x keeps a trailing newline)
text="$(printf '%sx' "$text" | LC_ALL=C tr -d "\"'\\\\")"
text="${text%x}"
```

`shell-text.sh` runs the bash form below 300 characters (`_DT_STREAM_MIN`) and the stream form above it. If awk or tr fails, the bash form runs instead. Both forms give the same text.

## Gotchas

- A short fixed string is fine. The trap is text a command or a payload can make long: a whole command line, a JSON value, a file body.
- On opencode a PreToolUse dispatcher still running at 20 s is ended and the call is refused. On macOS and Linux the whole process group ends. On Windows `taskkill /T` ends bash, but the commands Git Bash started can keep running after it (ADR-0026).
- On Claude Code and Codex the provider owns the timeout (600 s by default, from documentation and source, not run live). A hook that outruns it still lets the call through, so a slow hook there holds the session that long first.
- The autopilot guard has a 5 s budget and refuses a call it cannot judge in time (ADR-0089 § 19).
- The credential guard (03) is judged in bash. Its awk pass only drops segments no rule can act on. The slow case is any long run of different segments that each name `credential`, `secret` or `git add`.
- Timings (bash 3.2, machine under load). At 130,000 characters, 02c, 03b and 05b take under 1 s in every shape measured; 03 is mostly under 4 s, up to 10 s with different segments that name a credential file, and 18 s to over 30 s with different `git add -f` segments. At 1 MB, 02c, 03b and 05b take 1 s to 35 s, and 03 goes over 120 s with different `git add -f` segments (the measurement was stopped there).

## References

- `scripts/hooks/lib/shell-text.sh` (the helpers and the 300-character switch)
- `docs/development/adrs/0089-an-attended-session-can-run-on-autopilot-questions-are-deferred-to-a-log-and-unsafe-work-is-parked.md` (section 19)
- `docs/development/adrs/0026-on-windows-shell-scripts-run-only-under-an-absolute-git-bash-with-a-resolved-python.md` (Windows process tree)
- `CLAUDE-md/hooks.md` § PreToolUse Hook Sub-script Convention
