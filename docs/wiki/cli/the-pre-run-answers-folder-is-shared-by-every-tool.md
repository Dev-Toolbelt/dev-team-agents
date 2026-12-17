# The pre-run answers folder is shared by every tool of a project

**Origin:** Pre-run check for tools (ADR-0120), review of the answers file handling | 2026-12-17
**Tags:** pre-run check, workflow clarify, answers, answers.md, pre-run-answers, client-inputs, answers=, remove_answers, stale answers, tool run

> The answers folder is `client-inputs/pre-run-answers/` under the project, not under the tool's run folder, so every tool of the project writes to and reads from the same `answers.md`.

---

## What it is

`clarify.py` keeps the user's answers in `ANSWERS_DIR = "pre-run-answers"` inside the project's client-inputs folder. The folder is per project. A tool's run folder does not contain it.

The engine handles the stale case for one tool. `workflow run` passes `answers=<path>` only when the run has answers. Otherwise `remove_answers` deletes the folder first, so an old `answers.md` never reaches a run that has none (contract § `workflow run`, ADR-0120 § 8).

## Why it matters

- The guard is per run, not per tool. A run of tool A that has answers writes `answers.md`. A later run of tool B in the same project reads that file only if B is started with answers, because B's own answers overwrite it first. A run of B with no answers clears it.
- Two tools in the same project can share the folder at the same time. Nothing in the code gives the folder a per-tool or per-run name. This is a known open gap. It is not verified whether the per-folder run lock covers this case.
- Do not assume a run's answers stay private to that run. Read the folder only through `answers_arg()`, and keep any new reader on the same rule.

## What to do

- When you add a tool with the pre-run check, use `clarify.write_answers` and `answers_arg` as they are. Do not write the folder by hand.
- If two tools of one project must run at once, namespace the answers file per tool before you rely on the folder. That change touches `clarify.py` and the contract.
