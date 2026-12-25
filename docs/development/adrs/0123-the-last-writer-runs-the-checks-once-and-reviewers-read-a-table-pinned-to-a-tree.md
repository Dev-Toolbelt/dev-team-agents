# ADR-0123: The last writer runs the checks once, and reviewers read a table pinned to a tree hash

**Date:** 2026-12-24
**Status:** Accepted
**Deciders:** project maintainer, software-architect
**Relates to:** [ADR-0110](0110-approval-gates-end-a-sub-agent-and-the-main-session-owns-implementation-spawns.md) (the main conversation owns the spawns), [ADR-0113](0113-agents-emit-no-run-banner-and-execution-evidence-is-the-spawn-result-and-the-trace.md) (what proves that an agent ran)
**Applies to:** `scripts/tree-state.sh`, `skills/shared/scoped-test-execution/SKILL.md`, `skills/shared/review-result/SKILL.md`, `skills/architecture/orchestration/SKILL.md`

## Context

An implementer runs the tests, lint and type check on its change. Each reviewer spawned afterwards then
runs the same commands on the same files. In projects whose checks run in Docker, each run is slow, and
the repeats add time and tokens but no new information.

Reviewers had a reason to repeat them: an implementer's "tests pass" did not say which code it was about,
and a file could have changed since. A commit SHA does not solve that, because reviews usually run before
the commit.

## Decision

1. **The last agent to write in each track runs the handoff set once**: the scoped tests plus the project's
   lint and type check. The full suite still runs only when the user explicitly asks for it.
2. **It reports a `Checks` table**: command, exit status, counts, paths covered, and skips with the reason,
   with a `State` column per row: the tree hash taken before that row's latest run (the writer takes it
   before and after its run, in its track's worktree, and reruns rows whose covered paths changed between them).
3. **The hash comes from `scripts/tree-state.sh`.** The script builds a temporary git index from the tracked
   and the untracked, non-ignored content and prints its tree hash, or `unavailable`. The hash names content,
   so committing that content does not change it, and diffing two hashes lists the changed paths.
4. **A row is stale only when a changed path is in its coverage or among the dependents of what it covers.**
   Without a hash, every row is stale. Edits to lint, type or test configuration, lockfiles or CI workflows stale
   every dependent row.
5. **The main conversation carries the table.** It recomputes the hash, marks the stale rows, pastes the table
   into the reviewer prompts and names one check owner: `qa-specialist` when it is spawned, otherwise one
   reviewer.
6. **Only the owner runs missing or stale rows.** Another reviewer runs a targeted command only for a specific
   doubt, a reported failure or an uncovered path, and says why.
7. **The table is sampled.** When every row is current, the owner reruns one, on the riskiest path. A mismatch
   is a `BLOCKING` finding and voids the whole table. Every time, the owner also reruns one current row of its
   choice, on the riskiest path, whether or not rows are stale.
8. **`Verified:` separates** what was handed over from what ran in this pass.
9. **One table per track.** A fixer reruns the checks its fix affects, and the other rows carry over. Without
   an implementer, the owner runs the set. The security audit has no implementer and does not run it. For a PR
   link, CI results count when they are for the exact head commit and the PR does not edit the workflow.
10. **`/devteam:commit` does not reuse the table yet.** The hash describes the working tree, and the staged
    content can differ from it.

The rules live in `skills/shared/scoped-test-execution/SKILL.md` § Checks Handoff. Other files point there.

## Consequences

### Positive
- Each check normally runs once per track plus one sample, however many reviewers are spawned.
- A result is tied to exact content, so a later edit invalidates only the rows it affects.

### Negative
- Reviewers rely on a result they did not produce. The hash proves which content it is about, not that the
  command ran or passed; the one sampled row is the only control on that.
- Staleness depends on the declared coverage. A dependent nobody listed leaves a row wrongly current.
- The hash does not cover git-ignored files, installed dependencies, containers, databases or environment
  variables, nor submodule or nested-repo dirt and skip-worktree edits. A result can change while the hash stays
  the same; rows covering those paths are stale regardless.
- **`tree-state.sh` leaves unreferenced objects in the local git database.** They are not on any branch, are
  not pushed, and `git gc` removes them once they pass its prune age (two weeks by default). Until then they
  hold a copy of untracked, non-ignored files, including a secret in a file that should have been ignored.
- **Read-only `.git` makes every row stale.** Under `codex sandbox -P :workspace` (codex-cli 0.177.4, macOS)
  `tree-state.sh` prints `unavailable` in a normal checkout, because the git directory is read-only. Every row is
  then stale and the reviewers rerun the checks. A linked worktree was not verified outside `/tmp`. Tests pass on
  macOS and Linux (git 2.39.5 and 2.56.1). On Windows, `tree-state.sh` is verified locally under Git Bash
  (git 2.55), after the object store path written to `alternates` was converted with `cygpath -m`.

### Neutral
- CI is unchanged and still runs the full suite.
- Every provider reads the same skill text and one git script.

## Alternatives Considered

| Alternative | Why rejected |
|-------------|-------------|
| Every reviewer keeps running the checks | The repeated cost this decision removes |
| Reviewers trust the implementer's report with no hash | Nothing shows whether the code changed after the run |
| Pin the table to the commit SHA | Reviews usually run before the commit, and a dirty tree has no SHA |
| Any change invalidates the whole table | A small fix would rerun every slow check, including unaffected ones |
| No sampled rerun when all rows are current | A wrong or invented result would pass with no control |
| Let `/devteam:commit` reuse the table now | A partial stage commits content the checks never saw |
