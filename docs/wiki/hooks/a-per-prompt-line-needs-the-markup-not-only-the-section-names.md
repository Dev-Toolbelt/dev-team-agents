# A Per-Prompt Line Needs the Literal Markup, Not Only the Section Names

**Origin:** a per-prompt closing-format line that named the sections but did not show the markup, `07-closing-format.sh` | 2026-12-25
**Tags:** UserPromptSubmit, per-prompt hook, closing format, reply format, markdown headings, localized labels, 07-closing-format.sh, claude -p

> Read this first: a hook line that only names the sections did not change the reply's format in a few Claude Code runs. A line that shows the literal markup (`## ✅`, `###`, "Read <file> before writing") and prints the section labels in the project's language did.

---

## What it is
`scripts/hooks/user-prompt-submit/07-closing-format.sh` adds one line to the model context on every prompt. The line tells the model how to format the last message of an activity. Claude Code adds the hook's stdout to the model context. Unit tests prove the line is delivered, not that the model follows it.

## How it works
In the observed runs the format depended on the line's wording:

| Line content | Reply in the runs |
|--------------|-------------------|
| Short line that named the sections only | Bold labels, no headings, a `✅` on work that was not verified |
| Line with the literal markup (`## ✅`, `## ⚠️`, `###` headings, "Read <file> before writing") | The heading format, with the section headings |
| English label names in a pt-BR project | English headings |
| Labels printed in the project's language (`devteam_msg`) | Headings in the project's language |

## Gotchas
- **Evidence limit.** Runs were a handful of `claude -p` sessions on Claude Code on 2026-12-25. This is not a benchmark. Codex and opencode were not measured.
- **Check it again after a wording change.** Use a throwaway git project:
  1. Wire the hook in `.claude/settings.json` under `UserPromptSubmit`.
  2. Symlink the core's `skills/` and `scripts/` into the project.
  3. Point `DEVTEAM_HOME` at a scratch folder.
  4. Run `claude -p` three times: a small task, a multi-part task with one part that cannot be verified, and an investigation.
  5. Check the heading form, the label language and the `✅` on unverified work.
- Keep the line short, but do not drop the markup to save tokens. The markup is what the model copies.

## References
- `scripts/hooks/user-prompt-submit/07-closing-format.sh`
- `skills/shared/output-format/references/closing-message.md` (the rule file the line points at)
- `docs/wiki/hooks/hook-stdout-never-reaches-the-user.md`
