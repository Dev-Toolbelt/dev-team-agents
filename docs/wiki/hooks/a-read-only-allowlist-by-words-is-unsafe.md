# A Read-Only Allowlist by Words Is Unsafe

**Origin:** review of the autopilot fence's read-only shell allowlist (`_reads_only`) | 2026-12-28
**Tags:** read-only allowlist, _reads_only, git -C, diff --output, diff.external, fsmonitor, embedded repository, shell expansion, fence, git verb options

> Read this first: a command is "read-only" only when its words are plain and each git verb takes a fixed option list. `git diff --output=F` writes a file, `git -C <dir>` can run a program from that repository's config, and a brace word can hide either one. Refuse `-C` and every word a shell would expand.

---

## What it is
The autopilot fence lets a finished run's session make reads such as `git status` or `git diff` while the run is closed. `scripts/lib/autopilot_guard.py` decides with `_reads_only`, `_git_reads` and `_FENCE_WORD`. A word that passes as "read-only" but writes or runs code defeats the fence.

## How it works
1. `_reads_only` splits the command on spaces and requires every word to match `_FENCE_WORD`. That pattern allows no `{`, `}`, quotes, `$`, `;`, `|` or `#`.
2. `_git_reads` accepts a git verb only from `_FENCE_GIT`, and only the options listed for that verb.
3. Any other word that starts with `-` is refused, abbreviations included.
4. The repository must be the project's own. A repository nested in the worktree is refused.

## Gotchas
- Splitting words before the shell expands them is the trap. `git diff {--output=F,HEAD}` expands to `--output=F` and `HEAD` in bash and writes file `F`. A split on the typed text sees one word that looks harmless.
- `git -C {.,-c,"diff.external=<cmd> #"} diff` expands to `git -C . -c diff.external=<cmd> # diff`, which runs `<cmd>` as the diff tool. `-C` therefore has no safe form here.
- `git -C <dir>` can also load the `core.fsmonitor` of an embedded repository inside the worktree, which runs a program. The nested-repository check exists for that case.
- Allowlisting by verb is not enough: each verb's options must be listed, because `--output`, `--ext-diff` and `-c` each change what a read does.
- Accept only words made of characters that no shell expands. A word with `{`, `}`, `$`, quotes, backticks or `#` is not read-only, even when its text looks like a flag.
- Keep the tests on the refusal side as well: each case above belongs in the test table with its expected refusal.

## References
- `scripts/lib/autopilot_guard.py` (`_reads_only`, `_git_reads`, `_FENCE_WORD`, `_FENCE_GIT`)
- `docs/wiki/bash/shell-expansion-and-find-defeat-text-checks.md` (the same expansion trap for delete checks)
- `docs/wiki/hooks/the-autopilot-guard-matches-arm-inside-a-word.md` (the guard matches text, not intent)
