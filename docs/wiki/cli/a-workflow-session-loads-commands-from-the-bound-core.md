# A workflow session loads its commands from the bound core

**Origin:** Desktop app "New project > Static site" workflow run, where the second step ended without reporting a result | 2026-11-29
**Tags:** devteam workflow preflight, bound core, stale core, unattended_support, unattended-result, permission_denied, core read, headless contract, store install, ui-ux-designer

> A workflow session runs the commands of the core its project is bound to, not the code of the `devteam` that started it, so a bound core older than the workflow makes the step run the wrong command or end without a result.

---

## What it is

A workflow runs each command step in a headless provider session. That session loads `/devteam:<name>` from the project's bound core, a version directory under the store (`core/versions/<version>`). The `devteam` process that starts the run can be newer than that core. The run then uses the old command text.

## How it works

1. A project is bound to a core. For a `link` bind, `.claude/commands/devteam` points into `<core>/commands/`.
2. `devteam workflow preflight` runs a `core` check. It calls `unattended_support(commands, root=root)` in `scripts/lib/devteam/headless.py`.
3. `_bound_core(root)` picks the core. It uses the project's pinned version when the project is already bound and pinned. Otherwise it uses the active version, through `versions.resolve`.
4. For each command step, the check reads `<core>/commands/<name>.md`. It fails when the file is missing, or when the file has no `## Unattended run` heading.
5. A failed check reports `command: "devteam update"`. Nothing else in the preflight changes.

```text
devteam store install --from . --version <next>-dev.N --activate && devteam sync --all
```

Use this command to test a workflow from a working tree. It installs the tree as a pre-release core and re-points the projects (see `CLAUDE-md/versioning.md`).

## Symptoms

- An agent the workflow never asks for writes a document during a step. In the reported run, `ui-ux-designer` wrote `docs/design/brand-guide.md` during the briefing step.
- A command step ends with no `unattended-result` line. The step fails with "the session ended without saying whether it finished".
- A command named by the workflow does not exist in the core, for example `logo-kit`, `design-system` or `layout` in the reported core.

## Other causes of the same symptom

A step that ends "without saying whether it finished" on a current core has one of two causes, both fixed in the launch map (`scripts/lib/devteam/headless-run.json`):

- The session could not read the core. Claude Code's Read tool asks for an approval outside the project, and nobody is there to give one. The log shows `Refused: Read …`. The Claude entry carries an allow rule for `Read` on the core store. That rule alone was not enough: a read of `.claude/skills/<name>/SKILL.md` is a symlink into the store, and Claude Code judges a link's target by the session's working directories, not by the allow rule. The read stayed refused ("resolves through a symlink to …, which is outside the allowed working directories") until the store was also listed in `permissions.additionalDirectories`. An additional directory is one where `acceptEdits` approves edits, so the store carries an `Edit` deny rule and a sandbox `denyWrite` entry (`scripts/lib/devteam/headless-run.json`, `_with_store_rules` in `scripts/lib/devteam/headless.py`).
- The session never opened the rule that defines the result line. `headless.contract()` now states the line, and the launch map passes it outside the command's arguments (`--append-system-prompt` on Claude Code, `developer_instructions` on Codex).

## Gotchas

- The `devteam` that runs the workflow is not the one the session uses. A fix in `scripts/lib/devteam/` does not reach a session until the bound core carries it.
- The preflight reads the bound core only. It does not read the code that runs the workflow. Run `devteam update` and then `devteam sync --all` when the check fails.
- A command without `## Unattended run` is not missing, but it still asks its questions. The check treats it as a failure for the same reason.
- Do not patch the bound core's files by hand. Update the core through a version, then sync.

## References

- `scripts/lib/devteam/headless.py` (`unattended_support`, `_bound_core`, `_UNATTENDED_HEADING`)
- `scripts/lib/devteam/workflow.py` (the `core` check in the preflight)
- `skills/shared/interaction-patterns/SKILL.md` § Unattended Run
- `CLAUDE-md/versioning.md` (`devteam store install --from`)
