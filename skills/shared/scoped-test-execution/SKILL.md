---
name: scoped-test-execution
description: Run only tests covering the touched code; full suite only on explicit user request.
---

# Scoped Test Execution

**Rule:** when finishing a task, run **only the tests that cover what you touched**. Never run the project's full suite on your own initiative. The full run belongs to CI, or to the user running it manually.

Rationale: a full suite costs wall-clock time and tokens on every task, and re-verifies code the task never touched. Scoped runs give the same signal for the work at hand.

**Who this binds:** every agent that invokes a test runner — implementer, fixer, refactorer, reviewer, QA. Not only the test specialists. `.dev-team-agents/skills/shared/project-context/SKILL.md` makes the load mandatory, so being spawned as a subagent never exempts you.

**What it does not touch: CI.** This governs runs you execute locally, in your own context. It places no constraint on a pipeline — a workflow authored by `devops-specialist` still executes 100% of the suite, and you must never narrow one to satisfy this rule.

---

## Orchestrator Rule

When you spawn a subagent, never write "run the tests" unqualified into the prompt, and never instruct a full-suite run. State the touched scope and let the subagent derive its own blast radius. Relay a full run only when the user asked for one in this session, and say so explicitly.

---

## The Only Exception

The full suite runs **only** when the user explicitly asks for it in this session — "run the whole suite", "run all the tests", "rode a suíte inteira".

No other signal authorizes it. Not a fast suite, not a wide refactor, not a change to shared code, not a scoped test that failed, not a release or a merge. When the request is ambiguous ("make sure nothing broke", "validate everything"), **do not escalate** — run the scoped set and say in your report that you can run the full suite if the user confirms.

---

## Deriving the Scope

1. List what changed: `git diff --name-only` (plus `--cached` and untracked files when relevant).
2. For each changed source file, include its mirror test file (`src/foo/bar.ts` → `tests/foo/bar.test.ts`, `app/Service.php` → `tests/ServiceTest.php` — follow the project's own convention).
3. Add the tests of **direct dependents**: grep for who imports or uses the changed symbol, and include their tests. Scope means "the blast radius of this change", not "the file I edited".
4. When a changed file has no test, say so in the report — do not silently substitute a full run.

**Reduced scope is not empty scope.** If step 2 and step 3 yield nothing, you still verify the change some other way (a targeted test you write, a manual check) and report what you did.

---

## Runner Filters

| Stack | Scoped command |
|-------|----------------|
| Jest | `npx jest <paths…>` · `npx jest --findRelatedTests <changed-files…>` |
| Vitest | `npx vitest run <paths…>` · `npx vitest related <changed-files…>` |
| Playwright / Cypress | `npx playwright test <spec…>` · `npx cypress run --spec <glob>` |
| pytest | `pytest <path>` · `pytest <path>::<Class>::<test>` · `pytest -k "<expr>"` |
| PHPUnit / Pest | `vendor/bin/phpunit <path>` · `--filter '<pattern>'` |
| Go | `go test ./pkg/<changed>/...` · `-run '<Regexp>'` |
| Gradle / JUnit | `./gradlew test --tests '<FQCN>'` |
| Flutter | `flutter test test/<path>` |
| RSpec | `bundle exec rspec <path>:<line>` |
| Xcode | `xcodebuild test -only-testing:<Target>/<Class>` |
| Cargo | `cargo test <filter>` |

When the project defines its own scoped script in `CLAUDE.md`, `package.json`, or a `Makefile`, that command wins over the table.

Wrappers (`npm test`, `composer test`, `make test`) are scoped by passing a path, `--filter`, `--`, or `TESTPATH=`/`FILTER=` through. The full-suite guard (`02c-full-suite-guard.sh`) judges only the command actually invoked, so read-only commands that merely name a runner are never blocked.

---

## Run Independent Verification Commands in Parallel

Tests, linters, and static analysis are independent of each other — none depends on another's output. When a task needs more than one (e.g. a scoped test run and a lint pass), issue them as **separate Bash tool calls in the same message**, not chained in one shell with `;`/`&&`. Chaining serializes work that has no dependency, and hides per-command failures behind a single combined output. This is the same "no dependency → parallel tool calls" rule this repo already applies to agent spawning; it applies equally to your own Bash calls within one task.

---

## Checks Handoff

**Track.** One chain of writers in one worktree and branch: an implementer and its test specialist, or a single agent. A sprint task is one track. Parallel tracks each get their own table.

**Last writer.** The spawn prompt names it (`Checks: last writer`). When two agents write in one track, the main conversation names one. A test specialist that runs before the developer in a test-first flow is not the last writer. The last writer must produce the table; it never skips it.

**Handoff set.** Scoped tests plus the project's lint and type check, with commands taken from the project's own configuration (`CLAUDE.md`, `package.json`, `Makefile`, …). Never "full checks"; the full suite needs an explicit user request. Narrow runs while coding stay free. No credentials in the command column.

**Timing.** The writer runs `bash .dev-team-agents/scripts/tree-state.sh` inside its track's worktree before the first command and after the last. If the covered paths differ between the two hashes (`git diff-tree -r --no-renames --ignore-submodules=none --name-only <before> <after>`), it reruns those rows. Each row's `State` is the hash taken before the row's latest run.

**Table.** One table per track. Columns: command · exit status · counts · paths covered · skips with reason · `State`. `State` is per row, so rows from different rounds can carry different hashes.

**Staleness.** A row is stale when a changed path (from the diff above) is in its coverage or among its dependents. Edits to lint, type or test configuration, lockfiles or CI workflows stale every dependent row. A non-zero diff exit, or a hash that is not 40 or 64 hex characters, is `unavailable` and counts as stale. Different hashes with an empty path list make every row stale.

**Limits.** The hash does not see submodule or nested-repo dirt, or skip-worktree edits. Rows covering those paths are stale whatever the hash says. Where `.git` is read-only, the hash is `unavailable`.

**Owner.** The main conversation recomputes the hash, marks stale rows, pastes the table into every reviewer prompt and names one check owner: `qa-specialist` if spawned, else one reviewer. A `code-reviewer` routed to BOTH is never the owner; use `backend-reviewer` or `frontend-reviewer`. The owner runs missing or stale rows and, every time, one current row of its choice on the riskiest path. Non-owners follow their own role: a targeted command only for a specific doubt, a reported failure or an uncovered path, with the reason stated. A non-owner running in parallel with the owner does not treat the missing table as its job.

**Verification.** A handed-over result is a claim. Reviewers check that the commands cover the diff. A mismatch on the sampled row is `BLOCKING` and voids the whole table. For a PR link, CI results count only for the exact head commit, and not when the PR edits the workflow.

**Rounds.** The main conversation owns the rounds. The round-1 owner keeps the role when re-spawned; otherwise it picks the next owner by the owner rule. A voided table is rebuilt by the track's last writer, or by the owner when there is no implementer. A fix round reruns only the checks its fix affects; unaffected rows keep their own `State`.

**No implementer.** The owner runs the set. `/devteam:security` audits have no implementer and do not run the handoff set.

**Checks report.** The last writer returns its table as a `Checks:` line in its report. The economy closing line never cuts it.

**Verified line.** `Verified:` separates what was handed over from what ran in this pass (`review-result` § Clean Verdict Evidence).

**Commit.** `/devteam:commit` does not reuse the table: the staged content can differ from the hashed tree.

---

## Proof of Behavior

Before reporting a change as working, show that it works. A project with `TESTS_REQUIRED=no` skips writing tests, never this check.

- **Each scenario in `**Covers**:`, each acceptance criterion and each fixed bug has a check that ran on the finished code.** The check is a test that asserts it, or the real thing used the way a user or caller would use it: the request sent, the command run, the screen operated, the stored value read back. Compiling, lint and reading the code are not proof.
- **A bug is reproduced before the fix**, and the same steps are repeated after it. When it cannot be reproduced, say what was tried and which evidence points to the cause.
- **Report one line per item**, or one line for several that the same check covers: `Proof: <S<n>, criterion or bug> → <check> → <what was observed>`. The economy closing line never cuts these lines.
- **What could not be run is `not verified`, with the reason and how to check it.** It is never reported as passed.
- Never write a secret, a token, a session value or a real person's data in a proof line or a report. Name what was checked and replace the value with `[redacted]`. Drop credentials and query values from addresses.
- Use a local or test environment and test data, never production. Reuse a run that already covers the item; do not run it twice for the report.

A proof line is the implementer's claim. `qa-specialist` runs its own check.

---

## Coverage Runs

Coverage reports (SonarQube quality gates, LCOV artifacts) are **CI artifacts**. Generate coverage locally only when the user asks, or when a scoped run is already producing it for free. A quality-gate threshold is never a reason to trigger a full local run.

---

## Reporting

Close the task with one line naming what ran and what did not:

```
Tests: ran 12 tests across auth/session (scoped to the change). Full suite delegated to CI.
```

If the project has no CI, say so instead: `Full suite not run — no CI configured; run it locally when you want the complete check.`

---

## What This Rule Never Does

- It does not weaken a gate: a **scoped test that fails blocks the task**. Report the failure, fix it, or hand it back — never widen the run to bury it, and never skip or delete the failing test.
- It does not change what CI runs. Pipelines authored by `devops-specialist` keep executing 100% of the suite.
- It does not reduce what you **write**. Test authoring scope is governed by `.dev-team-agents/skills/testing/test-strategy/SKILL.md`; this skill governs only what you **execute**.
