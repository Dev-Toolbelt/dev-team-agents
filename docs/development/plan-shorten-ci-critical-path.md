# Plan — Shorten the CI critical path

**Status:** Approved on 2026-12-27.

## Context

A CI run that loses no runner takes about 28 to 31 minutes. Sampled runs that lost macOS runners took
58 to 120 minutes from the first attempt to green. Two causes stand out: macOS jobs that never get a
runner are cancelled after 15 minutes and retried only when the whole run ends (`ci-retry.yml`), and
the Python legs wait 5 to 8 minutes for `app-linux`. The hosted Windows image turns Defender's
real-time scanning off, so antivirus is not a likely cause in CI.

The latest CI run of `main` (52043806914, commit `90d92d7`) is red on Windows because of six test
defects. No timing can be validated until they are fixed.

## Scope

**In scope**

- Fix the six Windows test defects (prerequisite).
- Move the Python 3.9 floor from macOS to `ubuntu-24.04` (`ubuntu-latest` has no 3.9 build, see `17bfb26`).
- Let `python` start without waiting for `app-linux`.
- Use three shards per leg, split the two largest modules, and refresh the timings.
- Update the CI shape tests, the ADRs, the wiki page and the changelog.

**Out of scope**

- Shared prebuilt test fixtures, and a separate macOS workflow for faster retries (later options).
- `release.yml`, `ci-retry.yml` and the 20-minute module timeout.
- Product code, hooks, installers, agents, skills and commands, except as decision 3 below allows.

**Provider parity:** no provider-facing behavior changes. The provider contracts still run for every
provider on macOS 3.x shard 1.

## Decisions

1. The 3.9 floor returns to Linux. This partly reverses ADR-0119.
2. After the review, push the work branch and open a draft PR. Never merge it.
3. A real product defect that CI exposes is fixed in the same PR, in its own commit, when the fix is
   small and localized. A larger one is only reported.
4. All legs use three shards, so `PY_SHARDS` keeps one value. macOS requests go from five to four.

## Windows test defects

| Test | Cause |
|---|---|
| `test_backlog`: file name ending in a newline | Windows refuses the name, and the file is created outside the `try` that skips |
| `test_backlog`: `test_branch_names_are_escaped` | Windows cannot create that branch name |
| `test_backlog`: two typed-command tests | CLI text has CRLF on Windows; the test looks for `\n` |
| `test_git_cleanup`: hostile branch names | Windows cannot create `fix/a"b` or `fix/a\|b` |
| `test_git_cleanup`: three worktree lookups | The CLI reports the path as git spells it; the test looks up `realpath` |

## Steps

| # | Action | Agent | Files / Areas Affected | Complexity | Par. |
|---|---|---|---|---|---|
| 1 | Fix the Windows tests without weakening them. Compare paths by `realpath` on both sides, normalize CRLF only in the text helper, move the file creation inside the existing `try`. Use real branches for names Windows allows, and check every hostile name directly against the escaping and safety functions on all systems | `backend-test-specialist` | `tests/test_backlog.py`, `tests/test_git_cleanup.py` | Medium | A |
| 2 | Split `test_autopilot_cli` into core, stop and parallel runs, and delivery. Move the shared base class and constants to a support file, and the one test inside the base class into a single class. Keep `ParityTest` in the original file | `backend-test-specialist` | `tests/test_autopilot_cli.py`, `tests/test_autopilot_cli_stop.py`, `tests/test_autopilot_cli_delivery.py`, `tests/autopilot_cli_support.py`, `tests/autopilot_hooks_support.py` | Medium | A |
| 3 | Split `sweep_bound` into three modules, each running every third command, with a test that the parts cover every command exactly once | `backend-test-specialist` | `tests/json_contract_support.py`, `tests/test_json_contract.py`, `tests/test_json_contract_sweep_bound_1.py` to `_3.py` | Medium | A |
| 4 | Change the workflow: floor on `ubuntu-24.04`, `python` needs only the gates, three shards, job names and comments. Update the shape tests | `devops-specialist` | `.github/workflows/ci.yml`, `tests/test_ci_runs.py`, `tests/test_python_shards.py` | Medium | A |
| 5 | Refresh the Windows and macOS timings from the artifacts of run 51794365651, with estimates for the split modules | `devops-specialist` | `.github/scripts/ci/python-timings-windows.json`, `python-timings-macos.json` | Low | B |
| 6 | Write ADR-0133. Add dated notes to ADR-0079 §7, ADR-0097, ADR-0108 §1, §4 and §5, and ADR-0119 §1, §2, §4, §5 and §6. Update the ADR index | `software-architect` | `docs/development/adrs/` | Medium | B |
| 7 | Update the Windows CI diagnosis page and the changelog | `technical-writer` | `docs/wiki/testing/diagnosing-the-windows-ci-job.md`, `CHANGELOG.md` | Low | B |
| 8 | Run the touched modules, compare the test lists before and after the splits, check the shard plan | Main session | None | Low | — |
| 9 | Scoped review: `code-reviewer` and a fresh `software-architect`; `security-specialist` if the diff touches `scripts/`, hooks, the CLI or credentials. Apply in-scope findings and re-verify | Main session | Touched files only | Medium | — |
| 10 | Push the branch and open a draft PR. Read the real timings, replace the three per-OS timing files from the PR's artifacts, and run once more | Main session, `devops-specialist` | The three `python-timings-*.json` files | Medium | — |

## Expected minutes

These are estimates. Step 10 measures them.

| Measure | Before | After | Measured by |
|---|---|---|---|
| Whole run, no loss or queue | 28–31 | 16–18 | Start of the first job to end of the last, first attempt |
| Wait before the Python legs start | 6–9 | about 1 | Creation time of the Python jobs |
| Slowest macOS 3.x test step | 23.2 | about 14 | Step times in the jobs API |
| Slowest Windows test step | 19.2 | about 12 | Same |
| macOS runners requested | 5 | 4 | Job list |

## Risks

- Newer modules may fail on Linux. Fix the defect; never skip a test to get green.
- A split may drop a test. Step 8 compares the lists, and step 3 adds a coverage test.
- Python runners start even when the desktop app fails. The run still ends red.
- macOS runner loss can continue. Fewer requests lower the exposure and do not remove it; judge it over
  at least ten runs of `main`.
- **Rollback:** revert the matching commit. Moving the floor back also reverts its shape tests and marks
  ADR-0133 superseded.

## Definition of done

- [ ] The Windows tests pass on a Windows runner, with no assertion removed
- [ ] The draft PR is green on all nine Python jobs
- [ ] Every earlier test still runs, and the sweep covers each command once
- [ ] No module takes more than 600 s on Windows
- [ ] The measured times are recorded in ADR-0133, even when they miss the estimate
- [ ] The scoped review is complete and the linters pass
