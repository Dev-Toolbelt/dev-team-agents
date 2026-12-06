# Editing a marked block inside a user's instruction file

**Origin:** plugin instruction blocks written into CLAUDE.md and AGENTS.md (ADR-0083) | 2026-12-01
**Tags:** fenced code block, devteam:plugin marker, CLAUDE.md, AGENTS.md, instruction file symlink, CRLF line ending, mtime_ns, atomic write

> A marker that appears inside a fenced code block is text, not the block. Match markers on whole lines outside fences, follow a symlink only when it stays inside the project, and never append to a file that ends inside an open fence.

---

## What it is

`scripts/lib/devteam/plugin_instructions.py` keeps a plugin's Markdown between
`<!-- devteam:plugin <name> -->` and `<!-- /devteam:plugin <name> -->` in a bound project's
`CLAUDE.md` and `AGENTS.md`. The user owns the rest of those files, so every write must leave their
lines, endings and permissions as they were. Tests: `tests/test_plugin_instructions.py`. Design: ADR-0083.

## How it works

1. Find the blocks: scan lines outside fenced code; a marker counts only when it is the whole line.
2. Group the instruction files by realpath, so one file reached through two names is edited once.
3. Follow a symlink only when its realpath is inside realpath(project root), it is a `.md` file, and it is not under `.git/`. Otherwise report it and leave it (see `python/path-containment-and-symlinks.md`).
4. Read bytes and decode; keep each existing line's ending.
5. Build the new content, then re-check `mtime_ns` and `size` right before the atomic write.
6. Replace the file atomically, keeping its permission bits.

## Gotchas

- **Markers quoted in code are not the block.** Matching with `line.strip()` treats a marker inside the user's own code example as the block, so disable deletes user lines. Compare the whole line, outside fences.
- **Fence rules (CommonMark).** An opening fence is three or more backticks or tildes, indented at most three spaces. The closing fence uses the same character, is at least as long, and has nothing after it.
- **An unclosed fence hides the block.** If the file ends inside an open fence, the appended block sits inside the fence, the next run cannot see it, and it appends another. Each sync adds a copy. Refuse to append in that state; `doctor` reports it as a hand fix.
- **A symlink is replaced, not followed.** Writing through a followed link with an atomic rename turns the link into a regular file holding the target's bytes. `CLAUDE.md -> ~/.ssh/id_rsa` would copy a secret into a file every agent reads. `CLAUDE.md -> AGENTS.md` becomes two drifting copies. Containment on the path does not catch this, because it resolves only the parent.
- **Group by realpath.** On macOS a temp project lives under `/var`, which is `/private/var`. Comparing an unresolved path with a resolved one splits one file into two.
- **`read_text` changes line endings.** Universal newlines turn CRLF into LF. Read bytes, decode, and write back the same endings.
- **Check before the write.** A concurrent editor can change the file between read and write. Compare `mtime_ns` and `size` immediately before the atomic replace and stop on a mismatch.
- **A failed load is not a disable.** If a plugin's text fails to load, leave its existing block in place. Removing it because the load failed deletes content the user may depend on.
- **Append only a regular template file.** An auto-fix that `cat`s a template from the project's `.dev-team-agents/templates` follows a committed symlink there, so in a vendored or copy bind any readable file (an SSH key) lands in CLAUDE.md. Append only a regular, non-symlink file that carries its own marker line.
- **The store lock is not re-entrant.** Every writer of CLAUDE.md or AGENTS.md shares one lock name, so a caller that holds it must not call `configure`, which takes the same lock.

## References

- `docs/development/adrs/0083-plugins-declare-an-instruction-block-written-into-each-provider-s-instruction-file.md`
- `docs/wiki/python/path-containment-and-symlinks.md` (containment and symlink resolution)
- `scripts/lib/devteam/plugin_instructions.py`
- `tests/test_plugin_instructions.py`
