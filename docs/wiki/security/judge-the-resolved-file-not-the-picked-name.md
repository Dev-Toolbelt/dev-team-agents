# Judge the resolved file, not the picked name

**Origin:** Opening a user-chosen file from its workflow card | 2026-11-29
**Tags:** security, realpath, shell.openPath, lstat, openWorkflowInput, openFilePreview, symlink, file preview, unknown kind, app_file_open

> Decide between "preview in the app" and "hand to the operating system" from the real file after `realpath`, never from the name the user picked.

---

## What it is

A file card lets the user choose a file, and the app opens it. The first version chose the path from the picked name, but the operating system opened the resolved target. A link named like a document could therefore run a script.

## How it works

`openWorkflowInput` in `app/src/main/workflowIpc.ts` runs these steps in order:

1. Check the remembered file again (its size and extensions), because it may have been replaced since it was chosen.
2. Resolve the path with `realpath`. Use the resolved path for every later decision.
3. Check the real file name against the input's extensions and the app's known kinds. Refuse an unknown kind.
4. In `preview` mode, pick the preview kind from the real name and call `openFilePreview` (`app/src/main/filePreview.ts`).
5. In `system` mode, refuse any kind the preview can show. Such a file must not go to another program.
6. Call `lstat` on the real path and require a regular file. Then call `shell.openPath`.

## Gotchas

- Checking the picked name is not enough. A symlink named `brief.pdf` may point to a script.
- Step 5 is a refusal, not a fallback. A PDF or an SVG handed to a browser or reader runs its scripts outside the preview window's bounds.
- A swap between the checks and the open is still possible. The user chose the file a moment earlier, and the `lstat` check narrows the gap; it does not close it.
- The reuse rule for this is `app_file_open` in `docs/development/reuse-guidelines.md`. Follow it there rather than copying its logic.

## References

- `app/src/main/workflowIpc.ts` (`openWorkflowInput`)
- `app/src/main/filePreview.ts` (`openFilePreview`)
- `docs/development/reuse-guidelines.md` (`app_file_open`)
