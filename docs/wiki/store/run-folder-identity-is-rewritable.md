# A standalone run folder's project.json is rewritable by the provider

**Origin:** standalone tool runs (ADR-0092) | 2026-12-05
**Tags:** run folder, project.json, workspace_identity, standalone run, bind manifest, identity check, record path, prepare_workspace, resume, ADR-0092

> A run folder's `project.json` is written by the AI provider's child process, so it can claim another project's identity. Check it against the bind manifest on every record read and every resume, never only at prepare or finish.

---

## What it is

A standalone tool run executes in its own run folder under the machine-local store. The folder carries a `project.json` that names the project it belongs to. The provider child process runs inside that folder and can rewrite any file there, including this one.

## How it works

1. `prepare_workspace` binds the run folder and writes its `project.json`. The record path is pinned here, before any provider runs.
2. `workspace_identity(root)` in `scripts/lib/devteam/bind.py` reads the file and validates it against the registry. It raises `ConflictError` when the identity cannot be trusted.
3. The check runs again on every record read and on every resume, because the provider may have written the file since prepare.
4. Finish reads the record through the same check. A check at finish alone misses a swap made mid-run.

## Gotchas

- An identity read only at prepare time is not enough. A provider step can rewrite `project.json` after prepare and before the record is read.
- An identity read only at finish time is not enough either. A resumed run would act on a swapped identity before finish runs.
- Pin the record path before prepare. A path resolved after prepare can point at a folder the provider has already redirected.
- A conflict stops the run. Do not repair the identity in place from the record reader.

## References

- ADR-0092 (standalone tool runs)
- `scripts/lib/devteam/bind.py` § `workspace_identity`, `prepare_workspace`
- `docs/wiki/git/enclosing-repo-claims-a-machine-local-run-folder.md` (the git side of the same folder)
